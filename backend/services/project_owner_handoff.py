"""Atomic, conservative transfer of a project and its owned memory."""
from __future__ import annotations

import json

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import is_admin, load_users
from models.agent import Agent
from models.memory_space import MemorySpace, MemorySpaceDocument, MemorySpaceEntry
from models.orchestration import OrchestrationInstance
from models.project import Project, ProjectMember
from models.project_file_operation import ProjectFileOperation
from models.project_resource import ProjectResource
from models.user import AuditLog
from models.workspace import WorkspaceMember
from services.workspaces import lock_workspace_for_admission
from time_utils import utcnow


class OwnerHandoffError(Exception):
    def __init__(self, status_code: int, detail):
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


def _active_user(user_id: str) -> dict | None:
    return next((row for row in load_users().get("users", [])
                 if row.get("id") == user_id and row.get("active", True)), None)


def _agent_accessible(agent: Agent, recipient: dict) -> bool:
    return (is_admin(recipient) or agent.owner_id == recipient.get("id")
            or agent.visibility == "public")


def _scene_accessible(scene: OrchestrationInstance, recipient: dict) -> bool:
    return (is_admin(recipient) or scene.owner_id == recipient.get("id")
            or scene.visibility == "public")


def _blockers(db: Session, project: Project, recipient: dict) -> list[dict]:
    blockers: dict[str, dict] = {}

    local_resources = (db.query(ProjectResource).filter_by(
        project_id=project.id, type="local_directory",
    ).order_by(ProjectResource.id.asc()).with_for_update().all())
    if local_resources:
        blockers["owner_bound_local_directory"] = {
            "code": "owner_bound_local_directory",
            "message": "项目仍绑定原拥有者的本地目录执行器，请先解除绑定。",
        }

    active_operations = (db.query(ProjectFileOperation.id).filter(
        ProjectFileOperation.project_id == project.id,
        ProjectFileOperation.status.in_(("queued", "running")),
    ).order_by(ProjectFileOperation.id.asc()).with_for_update().all())
    if active_operations:
        blockers["active_file_operations"] = {
            "code": "active_file_operations",
            "message": "项目仍有排队或运行中的文件操作，请等待完成后再转移。",
        }

    agent_ids: set[int] = set()
    if project.agent_id is not None:
        agent_ids.add(project.agent_id)
    if project.lead_kind == "agent" and project.lead_id:
        try:
            agent_ids.add(int(project.lead_id))
        except (TypeError, ValueError):
            blockers["unavailable_agent_reference"] = {
                "code": "unavailable_agent_reference",
                "message": "项目负责人 Agent 引用无效，请先修复项目负责人。",
            }
    for agent_id in sorted(agent_ids):
        agent = db.query(Agent).filter_by(id=agent_id).with_for_update().first()
        if agent is None:
            code = "unavailable_agent_reference"
            message = "项目引用的 Agent 已不存在，请先修复项目 Agent 配置。"
        elif not _agent_accessible(agent, recipient):
            code = "private_agent_reference"
            message = "项目引用了新拥有者无权使用的私有 Agent，请先更换或公开该 Agent。"
        else:
            continue
        blockers[code] = {"code": code, "message": message}

    if project.orchestration_id is not None:
        scene = (db.query(OrchestrationInstance).filter_by(
            id=project.orchestration_id,
        ).with_for_update().first())
        if scene is None:
            code = "unavailable_scene_reference"
            message = "项目引用的场景已不存在，请先修复项目场景配置。"
            blockers[code] = {"code": code, "message": message}
        elif not _scene_accessible(scene, recipient):
            code = "private_scene_reference"
            blockers[code] = {
                "code": code,
                "message": "项目引用了新拥有者无权使用的私有场景，请先更换或公开该场景。",
            }

    return [blockers[key] for key in sorted(blockers)]


def transfer_project_owner(db: Session, *, project_id: int, workspace_id: int,
                           actor: dict, new_owner_id: object, ip: str) -> dict:
    """Transfer project plus project memory or leave every row unchanged."""
    if not isinstance(new_owner_id, str) or not new_owner_id.strip():
        raise OwnerHandoffError(400, "请选择新的项目拥有者")
    new_owner_id = new_owner_id.strip()
    try:
        # Match workspace membership mutations' lock order. This serializes the
        # recipient membership check with workspace member removal/invitation.
        try:
            lock_workspace_for_admission(db, workspace_id)
        except ValueError:
            raise OwnerHandoffError(404, "项目不存在") from None

        project = (db.query(Project).filter_by(
            id=project_id, workspace_id=workspace_id,
        ).with_for_update().first())
        if project is None or (project.owner_id != actor.get("id") and not is_admin(actor)):
            raise OwnerHandoffError(404, "项目不存在")
        if new_owner_id == project.owner_id:
            raise OwnerHandoffError(409, "新拥有者必须与当前拥有者不同")

        recipient = _active_user(new_owner_id)
        if recipient is None:
            raise OwnerHandoffError(400, "所选用户不存在或已停用")
        membership = (db.query(WorkspaceMember).filter_by(
            workspace_id=project.workspace_id, user_id=new_owner_id,
        ).with_for_update().first())
        if membership is None:
            raise OwnerHandoffError(400, "新拥有者必须是项目所属工作区的有效成员")

        blockers = _blockers(db, project, recipient)
        if blockers:
            raise OwnerHandoffError(409, {
                "code": "project_owner_handoff_blocked",
                "blockers": blockers,
            })

        space = (db.query(MemorySpace).filter_by(
            project_id=project.id,
        ).with_for_update().first())
        old_owner_id = project.owner_id
        now = utcnow()

        if space is not None:
            # Lock child memory rows after the space. Memory write endpoints also
            # lock the space first, so handoff and edits serialize without loss.
            db.query(MemorySpaceEntry).filter_by(memory_space_id=space.id).with_for_update().all()
            db.query(MemorySpaceDocument).filter_by(memory_space_id=space.id).with_for_update().all()
            space.owner_id = new_owner_id
            space.updated_at = now
            db.query(MemorySpaceEntry).filter_by(memory_space_id=space.id).update(
                {MemorySpaceEntry.owner_id: new_owner_id}, synchronize_session=False,
            )
            db.query(MemorySpaceDocument).filter_by(memory_space_id=space.id).update(
                {MemorySpaceDocument.owner_id: new_owner_id}, synchronize_session=False,
            )

        members = (db.query(ProjectMember).filter_by(
            project_id=project.id,
        ).with_for_update().all())
        recipient_row = next((row for row in members if row.user_id == new_owner_id), None)
        former_owner_row = next((row for row in members if row.user_id == old_owner_id), None)
        if recipient_row is not None:
            db.delete(recipient_row)
        if former_owner_row is None:
            db.add(ProjectMember(
                project_id=project.id, user_id=old_owner_id,
                added_by=new_owner_id, created_at=now,
            ))

        project.owner_id = new_owner_id
        project.updated_at = now
        db.add(AuditLog(
            timestamp=now.isoformat(), user_id=actor["id"],
            user_name=actor.get("name", actor["id"]), action="project.owner.transfer",
            target=f"{project.name} (#{project.id})", target_type="project",
            detail=json.dumps({
                "project_id": project.id,
                "previous_owner_id": old_owner_id,
                "new_owner_id": new_owner_id,
            }, ensure_ascii=False, separators=(",", ":")),
            ip=ip or "127.0.0.1", result="success",
        ))
        db.commit()
        db.refresh(project)
        return {"project_id": project.id, "previous_owner_id": old_owner_id,
                "new_owner_id": new_owner_id}
    except OwnerHandoffError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise OwnerHandoffError(409, "项目拥有者已变更，请刷新后重试") from exc
    except Exception:
        db.rollback()
        raise
