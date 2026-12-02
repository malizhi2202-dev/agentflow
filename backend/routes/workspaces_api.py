"""Workspace directory and member management."""
import re
import secrets
import uuid
from datetime import timedelta
from datetime import datetime
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy import or_
from sqlalchemy.orm import Session

import config
from auth import get_current_user, load_users, write_audit
from database import get_db
from models.workspace import Workspace, WorkspaceMember
from models.task_view_preference import TaskViewPreference
from models.workspace_invitation import WorkspaceInvitation
from models.workspace_share_link import WorkspaceShareLink
from time_utils import utcnow
from services.task_identifiers import validate_task_identifier_prefix

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])
invitation_router = APIRouter(prefix="/api/invitations", tags=["workspace-invitations"])
share_link_router = APIRouter(prefix="/api/share-links", tags=["workspace-share-links"])


def _user(request: Request) -> dict:
    return get_current_user(request)


def _workspace_dict(workspace: Workspace, role: str) -> dict:
    return {
        "id": workspace.id,
        "name": workspace.name,
        "slug": workspace.slug,
        "description": workspace.description or "",
        "context": workspace.context or "",
        "settings": workspace.settings or {},
        "repos": workspace.repos or [],
        "avatar_url": workspace.avatar_url,
        "issue_prefix": workspace.issue_prefix,
        "issue_counter": workspace.issue_counter,
        "role": role,
    }


def _workspace_member(db: Session, workspace_id: int, user: dict, *, lock: bool = False):
    workspace_query = db.query(Workspace).filter_by(id=workspace_id)
    if lock:
        workspace_query = workspace_query.with_for_update().populate_existing()
    workspace = workspace_query.first()
    membership_query = db.query(WorkspaceMember).filter_by(
        workspace_id=workspace_id, user_id=user["id"],
    )
    if lock:
        membership_query = membership_query.with_for_update().populate_existing()
    membership = membership_query.first()
    if workspace is None or membership is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    return workspace, membership


def _require_workspace_manager(membership: WorkspaceMember) -> None:
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="只有工作区拥有者或管理员可以管理成员")


def _audit_membership(user: dict, request: Request, action: str, target: str, detail: str) -> None:
    try:
        write_audit(user, action, target, "workspace_member", detail, request=request)
    except Exception as exc:  # noqa: BLE001 — audit must not turn a committed mutation into a false failure
        print(f"[workspaces] 审计写入失败：{exc}")


def _member_target(db: Session, workspace_id: int, member_id: int) -> WorkspaceMember:
    target = db.query(WorkspaceMember).filter_by(
        id=member_id, workspace_id=workspace_id,
    ).with_for_update().first()
    if target is None:
        raise HTTPException(status_code=404, detail="成员不存在")
    return target


def _owner_count(db: Session, workspace_id: int) -> int:
    return db.query(WorkspaceMember.id).filter_by(
        workspace_id=workspace_id, role="owner",
    ).count()


def _valid_git_repo_url(value: str) -> bool:
    parsed = urlparse(value)
    if parsed.netloc and parsed.scheme in {"http", "https", "ssh", "git"}:
        return True
    if " " in value or "://" in value or ":" not in value:
        return False
    host, path = value.split(":", 1)
    if "@" in host:
        _user, host = host.split("@", 1)
    return bool(host and path)


def _workspace_repos(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        raise HTTPException(status_code=400, detail="repos 必须是仓库对象数组")
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise HTTPException(status_code=400, detail=f"repos[{index}] 必须是对象")
        url = entry.get("url")
        description = entry.get("description", "")
        if not isinstance(url, str) or not url.strip():
            raise HTTPException(status_code=400, detail=f"repos[{index}].url 不能为空")
        url = url.strip()
        if not _valid_git_repo_url(url):
            raise HTTPException(status_code=400, detail=f"repos[{index}].url 必须为有效的 HTTP(S) 或 SSH Git URL")
        if not isinstance(description, str):
            raise HTTPException(status_code=400, detail=f"repos[{index}].description 必须是字符串")
        description = description.strip()
        if url not in seen:
            seen.add(url)
            normalized.append({"url": url, "description": description})
    return normalized


def _valid_email(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 320 and bool(re.fullmatch(
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+",
        value,
    ))


def _invitation_dict(row: WorkspaceInvitation, *, workspace_name: str = "",
                     inviter_name: str = "") -> dict:
    def stamp(value: datetime) -> str:
        return value.isoformat(timespec="seconds") + "Z"
    return {
        "id": row.id, "workspace_id": row.workspace_id, "inviter_id": row.inviter_id,
        "invitee_email": row.invitee_email, "invitee_user_id": row.invitee_user_id,
        "role": row.role, "status": row.status,
        "created_at": stamp(row.created_at), "updated_at": stamp(row.updated_at),
        "expires_at": stamp(row.expires_at),
        **({"workspace_name": workspace_name} if workspace_name else {}),
        **({"inviter_name": inviter_name} if inviter_name else {}),
    }


def _require_invitee(invitation: WorkspaceInvitation, user: dict) -> None:
    email = str(user.get("email") or "").strip().lower()
    if (not email or email != invitation.invitee_email) and invitation.invitee_user_id != user.get("id"):
        raise HTTPException(status_code=403, detail="邀请不属于当前用户")


def _expire_invitation(invitation: WorkspaceInvitation) -> None:
    invitation.status = "expired"
    invitation.pending_email = None
    invitation.updated_at = utcnow()


def _share_link_dict(row: WorkspaceShareLink, *, creator_name: str = "") -> dict:
    def stamp(value: datetime | None) -> str | None:
        return value.isoformat(timespec="seconds") + "Z" if value else None
    return {
        "id": row.id, "workspace_id": row.workspace_id, "code": row.code,
        "created_by": row.created_by, "role": row.role,
        "expires_at": stamp(row.expires_at), "max_uses": row.max_uses,
        "use_count": row.use_count, "is_active": row.is_active,
        "created_at": stamp(row.created_at), "creator_name": creator_name,
    }


def _share_link_expired(row: WorkspaceShareLink, now: datetime | None = None) -> bool:
    now = now or utcnow()
    return (not row.is_active or (row.expires_at is not None and row.expires_at <= now)
            or (row.max_uses is not None and row.use_count >= row.max_uses))


@router.get("")
def list_workspaces(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    # A missing membership is not repaired here: revoked users stay revoked,
    # while new users can create their first workspace from the empty list.
    rows = db.query(Workspace, WorkspaceMember.role).join(
        WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id,
    ).filter(WorkspaceMember.user_id == user["id"]).order_by(
        Workspace.slug.asc(), Workspace.id.asc(),
    ).all()
    current_id = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    try:
        current_id = int(current_id) if current_id is not None else None
    except (TypeError, ValueError):
        current_id = None
    member_ids = {row.id for row, _role in rows}
    return {"workspaces": [_workspace_dict(row, role) for row, role in rows],
            "current_workspace_id": current_id if current_id in member_ids else None}


@router.post("", status_code=201)
def create_workspace(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    if config.DISABLE_WORKSPACE_CREATION:
        raise HTTPException(status_code=403, detail="当前部署已关闭工作区创建")
    body = payload if isinstance(payload, dict) else {}
    name = body.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
        raise HTTPException(status_code=400, detail="工作区名称必须为 1 到 128 个字符")
    try:
        prefix = validate_task_identifier_prefix(body.get("issue_prefix", "WS"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    base_slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")[:48] or "workspace"
    workspace = Workspace(
        name=name.strip(), slug=f"{base_slug}-{secrets.token_hex(3)}",
        description=(body.get("description") or "").strip() if isinstance(body.get("description", ""), str) else "",
        context=(body.get("context") or "").strip() if isinstance(body.get("context", ""), str) else "",
        issue_prefix=prefix, issue_counter=0, created_by=user["id"],
    )
    db.add(workspace)
    try:
        db.flush()
        from services.task_status_catalog import ensure_workspace_statuses
        ensure_workspace_statuses(db, workspace.id)
        membership = WorkspaceMember(workspace_id=workspace.id, user_id=user["id"], role="owner")
        db.add(membership)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="工作区创建冲突，请重试") from exc
    db.refresh(workspace)
    return {"workspace": _workspace_dict(workspace, "owner")}


@router.get("/{workspace_id}")
def get_workspace(workspace_id: int, request: Request, db: Session = Depends(get_db)):
    workspace, membership = _workspace_member(db, workspace_id, _user(request))
    return {"workspace": _workspace_dict(workspace, membership.role)}


@router.delete("/{workspace_id}", status_code=204, response_class=Response)
def delete_workspace(workspace_id: int, request: Request, db: Session = Depends(get_db)):
    """Delete a workspace and its private graph; shared Agent/source entities survive.

    The workspace row lock serializes allocation and all FK-backed inserts. We
    explicitly remove legacy non-FK references before deleting their roots.
    Files owned by project memory spaces are removed only after the DB commit.
    """
    user = _user(request)
    workspace, membership = _workspace_member(db, workspace_id, user, lock=True)
    if workspace.slug == "default":
        raise HTTPException(status_code=400, detail="默认工作区不能删除")
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="只有工作区拥有者可以删除工作区")

    from sqlalchemy import bindparam, text

    def delete_ids(table: str, column: str, values: list[int]) -> None:
        if not values:
            return
        statement = text(f"DELETE FROM {table} WHERE {column} IN :ids").bindparams(
            bindparam("ids", expanding=True),
        )
        db.execute(statement, {"ids": values})
    from models.conversation import Conversation
    from models.chat_run import ChatRun
    from models.collab import WorkItem, WorkItemRun, WorkItemRunLease
    from models.task_attachment import TaskAttachment
    from models.project import Project
    from models.project_file_operation import ProjectFileOperation
    from models.memory_space import MemorySpace, MemorySpaceDocument
    from models.orchestration import SceneRun

    # Queued runs are deleted with their workspace below. Chat and scene
    # workers have their own cancellation signals; WorkItemRun is cancelled
    # below while preserving any live lease for cooperative executor shutdown.
    # AutomationRun is a durable trigger ledger, not an independently executing
    # worker: task and chat side effects each pass their workspace admission
    # fence, so the ledger can be deleted with the workspace like Mutica's run
    # history without allowing downstream work to outlive the workspace.
    active_chat_runs = db.query(ChatRun).join(
        Conversation, ChatRun.conversation_id == Conversation.id,
    ).filter(
        Conversation.workspace_id == workspace_id,
        ChatRun.status == "running",
    ).with_for_update().populate_existing().all()
    active_scene_runs = db.query(SceneRun).filter(
        SceneRun.workspace_id == workspace_id, SceneRun.status == "running",
    ).with_for_update().populate_existing().all()
    if active_chat_runs or active_scene_runs:
        now = utcnow()
        from services.chat_events import record_chat_event
        for run in active_chat_runs:
            if run.cancel_requested_at is None:
                run.cancel_requested_at = now
                record_chat_event(db, run.conversation_id, "chat:stopping", {
                    "user_message_id": run.user_message_id,
                    "agent_message_id": run.agent_message_id,
                })
        for run in active_scene_runs:
            # Use the same persistent cancellation contract as an explicit stop.
            # The worker fences its next checkpoint and records a terminal result;
            # workspace teardown can be retried after that durable transition.
            from services.orchestration_executor import request_scene_run_cancel
            request_scene_run_cancel(db, run.id, run.caller_id)
        if not active_scene_runs:
            db.commit()
        raise HTTPException(status_code=409,
                            detail="已请求停止工作区中的对话或场景运行；运行结束后请重试删除工作区")

    # A local-directory write is already executing on the user's machine and
    # has no remote cancellation protocol. Keep its project/workspace roots
    # until the executor reports completion; queued operations can be deleted
    # with the rest of the workspace graph below.
    active_file_operation = (db.query(ProjectFileOperation.id)
        .join(Project, Project.id == ProjectFileOperation.project_id)
        .filter(Project.workspace_id == workspace_id,
                ProjectFileOperation.status == "running")
        .with_for_update().first())
    if active_file_operation:
        raise HTTPException(status_code=409,
                            detail="工作区仍有本地文件写入运行中；完成后请重试删除工作区")

    project_ids = [row[0] for row in db.query(Project.id).filter_by(workspace_id=workspace_id).all()]
    task_ids = [row[0] for row in db.execute(text(
        "SELECT id FROM work_items WHERE workspace_id=:workspace_id"),
        {"workspace_id": workspace_id}).all()]
    conversation_ids = [row[0] for row in db.query(Conversation.id).filter_by(workspace_id=workspace_id).all()]
    automation_ids = [row[0] for row in db.execute(text(
        "SELECT id FROM automations WHERE workspace_id=:workspace_id"),
        {"workspace_id": workspace_id}).all()]
    # Running local workers observe the missing task on heartbeat. Remote
    # workers retain their lease, receive cancel_requested on heartbeat, and
    # acknowledge it. Preserve those run/lease tombstones until they stop.
    # Queued and terminal runs are removed with the task graph below.
    running_task_run_ids: list[str] = []
    if task_ids:
        task_runs = (db.query(WorkItemRun).filter(WorkItemRun.work_item_id.in_(task_ids))
                     .with_for_update().populate_existing().all())
        now = utcnow()
        for run in task_runs:
            if run.status == "running":
                run.cancel_requested_at = run.cancel_requested_at or now
                run.cancel_reason = run.cancel_reason or "workspace_deleted"
                running_task_run_ids.append(run.run_id)
    scene_run_ids = [row[0] for row in db.query(SceneRun.id).filter_by(workspace_id=workspace_id).all()]
    memory_spaces = db.query(MemorySpace).filter(MemorySpace.project_id.in_(project_ids)).all() if project_ids else []
    memory_space_ids = [space.id for space in memory_spaces]
    document_paths = [(space.id, row.file_path) for space in memory_spaces for row in db.query(
        MemorySpaceDocument).filter_by(memory_space_id=space.id).all()]
    from services.workspace_file_cleanup import enqueue_cleanup
    enqueued_file_cleanups = enqueue_cleanup(db, document_paths)
    if task_ids:
        task_attachment_paths = [(row.workspace_id, row.work_item_id, row.file_path)
                                 for row in db.query(TaskAttachment).filter(
                                     TaskAttachment.work_item_id.in_(task_ids)).all()]
        from services.task_attachments import enqueue_cleanup as enqueue_task_attachment_cleanup
        enqueue_task_attachment_cleanup(db, task_attachment_paths)

    if conversation_ids:
        # Decisions pin their source messages; remove them before attachment
        # and message teardown in this workspace only.
        delete_ids("group_decisions", "conversation_id", conversation_ids)
        delete_ids("group_run_handoffs", "conversation_id", conversation_ids)
        from models.conversation_media import ConversationAttachment
        from services.conversation_media import enqueue_cleanup as enqueue_group_attachment_cleanup
        attachments=db.query(ConversationAttachment).filter(ConversationAttachment.conversation_id.in_(conversation_ids)
            ).with_for_update().populate_existing().all()
        enqueue_group_attachment_cleanup(db,workspace_id,attachments)
        delete_ids("conversation_attachments","conversation_id",conversation_ids)
        # Group requests reference task/member/message roots. Remove their runs
        # first, then break request self-links before deleting any of those roots.
        delete_ids("chat_runs", "conversation_id", conversation_ids)
        db.execute(text("UPDATE group_requests SET parent_request_id=NULL, root_request_id=NULL "
                        "WHERE conversation_id IN :ids")
                   .bindparams(bindparam("ids", expanding=True)), {"ids": conversation_ids})
        delete_ids("group_requests", "conversation_id", conversation_ids)

    # Workspace-only automations are disabled and queued work is made terminal
    # before their records are removed. Active automations were fenced above.
    if automation_ids:
        for table in ("rule_versions", "automation_triggers", "automation_collaborators",
                      "automation_runs", "automation_deliveries"):
            delete_ids(table, "automation_id", automation_ids)
        db.execute(text("DELETE FROM automations WHERE workspace_id=:workspace_id"),
                   {"workspace_id": workspace_id})

    if task_ids:
        for table in ("inbox_items", "work_item_action_receipts", "work_item_label_links",
                      "work_item_property_values", "work_item_comments",
                      "work_item_status_events", "work_item_subscriptions"):
            delete_ids(table, "work_item_id", task_ids)
        lease_query = db.query(WorkItemRunLease).filter(WorkItemRunLease.work_item_id.in_(task_ids))
        run_query = db.query(WorkItemRun).filter(WorkItemRun.work_item_id.in_(task_ids))
        if running_task_run_ids:
            lease_query = lease_query.filter(WorkItemRunLease.run_id.notin_(running_task_run_ids))
            run_query = run_query.filter(WorkItemRun.run_id.notin_(running_task_run_ids))
        lease_query.delete(synchronize_session=False)
        run_query.delete(synchronize_session=False)
        string_ids = tuple(str(value) for value in task_ids)
        db.execute(text("DELETE FROM scheduler_queue WHERE task_id IN :ids").bindparams(
            bindparam("ids", expanding=True)), {"ids": string_ids})
        db.execute(text("DELETE FROM work_items WHERE workspace_id=:workspace_id"),
                   {"workspace_id": workspace_id})

    if conversation_ids:
        # Runs/requests are already removed; now remove workspace transcripts.
        message_ids = [row[0] for row in db.execute(text(
            "SELECT id FROM messages WHERE conversation_id IN :ids").bindparams(
                bindparam("ids", expanding=True)), {"ids": conversation_ids}).all()]
        for table, column in (
            ("channel_outbound_deliveries", "conversation_id"),
            ("chat_events", "conversation_id"),
            ("memories", "source_conversation_id"),
        ):
            delete_ids(table, column, conversation_ids)
        delete_ids("rsi_memory_run_snapshots", "agent_message_id", message_ids)
        # Group member/grant references and same-conversation replies are
        # restrictive. Remove only this workspace's graph in this transaction.
        delete_ids("message_mentions", "conversation_id", conversation_ids)
        delete_ids("group_routing_rules", "conversation_id", conversation_ids)
        delete_ids("group_route_jobs", "conversation_id", conversation_ids)
        delete_ids("group_policies", "conversation_id", conversation_ids)
        delete_ids("group_agent_model_grants", "conversation_id", conversation_ids)
        delete_ids("conversation_agent_grants", "conversation_id", conversation_ids)
        delete_ids("conversation_member_states", "conversation_id", conversation_ids)
        delete_ids("conversation_members", "conversation_id", conversation_ids)
        db.execute(text("UPDATE messages SET reply_to_message_id=NULL WHERE conversation_id IN :ids")
                   .bindparams(bindparam("ids", expanding=True)), {"ids": conversation_ids})
        delete_ids("messages", "conversation_id", conversation_ids)
        db.execute(text("DELETE FROM conversations WHERE workspace_id=:workspace_id"),
                   {"workspace_id": workspace_id})

    # Credentials belong to one workspace and must be removed only after its
    # model grants have been removed; other workspace connections survive.
    db.execute(text("DELETE FROM group_model_connections WHERE workspace_id=:workspace_id"),
               {"workspace_id": workspace_id})

    if scene_run_ids:
        node_ids = [row[0] for row in db.execute(text(
            "SELECT id FROM scene_node_runs WHERE scene_run_id IN :ids").bindparams(
                bindparam("ids", expanding=True)), {"ids": scene_run_ids}).all()]
        delete_ids("scene_node_tool_receipts", "scene_node_run_id", node_ids)
        delete_ids("scene_node_runs", "scene_run_id", scene_run_ids)
        db.execute(text("DELETE FROM scene_runs WHERE workspace_id=:workspace_id"),
                   {"workspace_id": workspace_id})

    # Project-owned code and memory references are removed, but the Agent,
    # KnowledgeSource, Team and runtime entities they may point to are shared
    # workspace-independent resources and deliberately remain intact.
    if project_ids:
        for table in ("project_file_operations", "project_knowledge_source_mounts",
                      "project_members", "project_resources"):
            delete_ids(table, "project_id", project_ids)
        if memory_space_ids:
            for table in ("agent_memory_space_mounts", "memory_space_document_chunks",
                          "memory_space_entries", "memory_space_documents", "memory_spaces"):
                delete_ids(table, "memory_space_id" if table != "memory_spaces" else "id", memory_space_ids)
        db.execute(text("DELETE FROM projects WHERE workspace_id=:workspace_id"),
                   {"workspace_id": workspace_id})

    db.execute(text("DELETE FROM human_approvals WHERE workspace_id=:workspace_id"),
               {"workspace_id": workspace_id})
    db.execute(text("DELETE FROM notification_preferences WHERE workspace_id=:workspace_id"),
               {"workspace_id": workspace_id})
    db.execute(text("DELETE FROM task_status_catalog WHERE workspace_id=:workspace_id"),
               {"workspace_id": workspace_id})
    # ImBinding.workspace_id is the external chat provider's workspace/tenant
    # identity (for example channel:<config-id>), not the AgentFlow workspace.
    # It is owner/channel scoped today; comparing this value to our numeric ID
    # could delete an unrelated external identity with the same string.
    db.execute(text("DELETE FROM workspace_invitations WHERE workspace_id=:workspace_id"),
               {"workspace_id": workspace_id})
    db.execute(text("DELETE FROM workspace_share_links WHERE workspace_id=:workspace_id"),
               {"workspace_id": workspace_id})
    db.query(TaskViewPreference).filter_by(workspace_id=workspace_id).delete(synchronize_session=False)
    db.execute(text("DELETE FROM workspace_members WHERE workspace_id=:workspace_id"),
               {"workspace_id": workspace_id})
    db.delete(workspace)
    db.commit()

    if enqueued_file_cleanups:
        from services.workspace_file_cleanup import process_pending_cleanup
        try:
            process_pending_cleanup(db, limit=enqueued_file_cleanups)
        except Exception as exc:  # noqa: BLE001 — durable rows remain for the worker
            db.rollback()
            print(f"[workspaces] 私有文件清理已入账，将由后台重试: {exc}")
    _audit_membership(user, request, "workspace.deleted", str(workspace_id),
                      f"workspace={workspace.name}")
    return Response(status_code=204)


@router.patch("/{workspace_id}")
@router.put("/{workspace_id}")
def update_workspace(workspace_id: int, payload: dict, request: Request,
                     db: Session = Depends(get_db)):
    user = _user(request)
    workspace, membership = _workspace_member(db, workspace_id, user, lock=True)
    _require_workspace_manager(membership)
    body = payload if isinstance(payload, dict) else {}
    updates: dict = {}
    if "name" in body:
        name = body["name"]
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
            raise HTTPException(status_code=400, detail="工作区名称必须为 1 到 128 个字符")
        updates["name"] = name.strip()
    for field in ("description", "context"):
        if field in body:
            value = body[field]
            if value is not None and not isinstance(value, str):
                raise HTTPException(status_code=400, detail=f"{field} 必须是字符串")
            updates[field] = value or ""
    if "issue_prefix" in body:
        try:
            updates["issue_prefix"] = validate_task_identifier_prefix(body["issue_prefix"])
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if "settings" in body:
        if not isinstance(body["settings"], dict):
            raise HTTPException(status_code=400, detail="settings 必须是对象")
        updates["settings"] = body["settings"]
    if "repos" in body:
        updates["repos"] = _workspace_repos(body["repos"])
    if "avatar_url" in body:
        avatar = body["avatar_url"]
        if avatar is not None and (not isinstance(avatar, str) or len(avatar) > 2048):
            raise HTTPException(status_code=400, detail="avatar_url 无效")
        avatar = avatar.strip() if isinstance(avatar, str) else ""
        if avatar and not avatar.startswith("emoji:"):
            parsed_avatar = urlparse(avatar)
            if parsed_avatar.scheme not in {"http", "https"} or not parsed_avatar.netloc:
                raise HTTPException(status_code=400, detail="头像须使用 HTTP(S) 地址或 emoji: 标记")
        updates["avatar_url"] = avatar or None

    for field, value in updates.items():
        setattr(workspace, field, value)
    workspace.updated_at = utcnow()
    db.commit()
    db.refresh(workspace)
    _audit_membership(user, request, "workspace.updated", str(workspace_id),
                      f"fields={','.join(sorted(updates))}")
    return {"workspace": _workspace_dict(workspace, membership.role)}


@router.get("/{workspace_id}/members")
def list_workspace_members(workspace_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    workspace, _membership = _workspace_member(db, workspace_id, user)
    users = {row.get("id"): row for row in load_users().get("users", [])}
    members = db.query(WorkspaceMember).filter_by(workspace_id=workspace_id).order_by(
        WorkspaceMember.id.asc(),
    ).all()
    return {"workspace": _workspace_dict(workspace, _membership.role if _membership else "admin"),
            "members": [{"id": row.id, "user_id": row.user_id,
                         "name": users.get(row.user_id, {}).get("name", row.user_id),
                         "role": row.role} for row in members]}


@router.get("/{workspace_id}/member-candidates")
def list_workspace_member_candidates(workspace_id: int, request: Request,
                                     db: Session = Depends(get_db)):
    user = _user(request)
    _workspace, membership = _workspace_member(db, workspace_id, user)
    _require_workspace_manager(membership)
    current_ids = {row[0] for row in db.query(WorkspaceMember.user_id).filter_by(
        workspace_id=workspace_id,
    ).all()}
    candidates = [row for row in load_users().get("users", [])
                  if row.get("active", True) and row.get("id") not in current_ids]
    candidates.sort(key=lambda row: (str(row.get("name") or row.get("id") or "").casefold(),
                                    str(row.get("id") or "")))
    return {"candidates": [{"user_id": row["id"],
                             "name": row.get("name") or row["id"]}
                            for row in candidates if row.get("id")]}


@router.post("/{workspace_id}/members", status_code=201)
def add_workspace_member(workspace_id: int, payload: dict, request: Request,
                         db: Session = Depends(get_db)):
    user = _user(request)
    workspace, membership = _workspace_member(db, workspace_id, user)
    _require_workspace_manager(membership)
    body = payload if isinstance(payload, dict) else {}
    if "email" in body:
        email = str(body.get("email") or "").strip().lower()
        if not _valid_email(email):
            raise HTTPException(status_code=400, detail="请输入有效的邮箱地址")
        role = body.get("role", "member")
        if role not in {"member", "admin"}:
            raise HTTPException(status_code=400, detail="邀请角色必须是 admin 或 member")

        users = [row for row in load_users().get("users", [])
                 if str(row.get("email") or "").strip().lower() == email]
        if len(users) > 1:
            raise HTTPException(status_code=409, detail="该邮箱关联多个用户，请先整理账号邮箱")
        invitee = users[0] if users else None
        invitee_id = invitee.get("id") if invitee else None
        if invitee_id and db.query(WorkspaceMember.id).filter_by(
                workspace_id=workspace_id, user_id=invitee_id).first():
            raise HTTPException(status_code=409, detail="该用户已经是工作区成员")

        now = utcnow()
        stale = db.query(WorkspaceInvitation).filter(
            WorkspaceInvitation.workspace_id == workspace_id,
            WorkspaceInvitation.invitee_email == email,
            WorkspaceInvitation.status == "pending",
            WorkspaceInvitation.expires_at <= now,
        ).with_for_update().all()
        for old in stale:
            _expire_invitation(old)
        db.flush()
        active = db.query(WorkspaceInvitation.id).filter_by(
            workspace_id=workspace_id, pending_email=email,
        ).first()
        if active:
            raise HTTPException(status_code=409, detail="该邮箱已有待处理邀请")

        invitation = WorkspaceInvitation(
            id=str(uuid.uuid4()), workspace_id=workspace_id, inviter_id=user["id"],
            invitee_email=email, invitee_user_id=invitee_id, role=role,
            status="pending", pending_email=email, created_at=now,
            updated_at=now, expires_at=now + timedelta(days=7),
        )
        db.add(invitation)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="该邮箱已有待处理邀请") from exc
        db.refresh(invitation)
        _audit_membership(user, request, "workspace.invitation.create", email,
                          f"workspace_id={workspace_id} role={role}")
        return {"invitation": _invitation_dict(invitation)}

    user_id = payload.get("user_id") if isinstance(payload, dict) else None
    target = next((row for row in load_users().get("users", [])
                   if row.get("id") == user_id and row.get("active", True)), None)
    if not target:
        raise HTTPException(status_code=400, detail="请选择有效的用户")
    if db.query(WorkspaceMember.id).filter_by(workspace_id=workspace_id, user_id=user_id).first():
        raise HTTPException(status_code=409, detail="该用户已经是工作区成员")
    member = WorkspaceMember(workspace_id=workspace.id, user_id=user_id, role="member")
    db.add(member)
    db.commit()
    _audit_membership(user, request, "workspace.member.add", user_id,
                      f"workspace_id={workspace_id} role=member")
    return {"member": {"id": member.id, "user_id": member.user_id,
                        "name": target.get("name", member.user_id), "role": member.role}}


@router.get("/{workspace_id}/invitations")
def list_workspace_invitations(workspace_id: int, request: Request,
                               db: Session = Depends(get_db)):
    _workspace, membership = _workspace_member(db, workspace_id, _user(request))
    _require_workspace_manager(membership)
    now = utcnow()
    rows = db.query(WorkspaceInvitation).filter_by(
        workspace_id=workspace_id, status="pending",
    ).order_by(WorkspaceInvitation.created_at.desc()).all()
    for row in rows:
        if row.expires_at <= now:
            _expire_invitation(row)
    db.commit()
    rows = [row for row in rows if row.status == "pending"]
    users = {row.get("id"): row for row in load_users().get("users", [])}
    return {"invitations": [_invitation_dict(row,
            inviter_name=str(users.get(row.inviter_id, {}).get("name") or row.inviter_id))
            for row in rows]}


@router.delete("/{workspace_id}/invitations/{invitation_id}", status_code=204)
def revoke_workspace_invitation(workspace_id: int, invitation_id: str, request: Request,
                                db: Session = Depends(get_db)):
    user = _user(request)
    _workspace, membership = _workspace_member(db, workspace_id, user, lock=True)
    _require_workspace_manager(membership)
    row = db.query(WorkspaceInvitation).filter_by(
        id=invitation_id, workspace_id=workspace_id,
    ).with_for_update().first()
    if row is None or row.status != "pending":
        raise HTTPException(status_code=404, detail="邀请不存在")
    _expire_invitation(row)
    row.status = "revoked"
    db.commit()
    _audit_membership(user, request, "workspace.invitation.revoke", row.invitee_email,
                      f"workspace_id={workspace_id} invitation_id={row.id}")
    return Response(status_code=204)


@router.patch("/{workspace_id}/members/{member_id}")
def update_workspace_member(workspace_id: int, member_id: int, payload: dict,
                            request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _workspace, requester = _workspace_member(db, workspace_id, user, lock=True)
    _require_workspace_manager(requester)
    target = _member_target(db, workspace_id, member_id)
    body = payload if isinstance(payload, dict) else {}
    role = body.get("role")
    if not isinstance(role, str) or role.strip() not in {"owner", "admin", "member"}:
        raise HTTPException(status_code=400, detail="成员角色必须是 owner、admin 或 member")
    role = role.strip()
    if (target.role == "owner" or role == "owner") and requester.role != "owner":
        raise HTTPException(status_code=403, detail="只有工作区拥有者可以变更拥有者")
    if target.role == "owner" and role != "owner" and _owner_count(db, workspace_id) <= 1:
        raise HTTPException(status_code=400, detail="工作区至少需要一位拥有者")
    target.role = role
    db.commit()
    db.refresh(target)
    _audit_membership(user, request, "workspace.member.role", target.user_id,
                      f"workspace_id={workspace_id} role={role}")
    users = {row.get("id"): row for row in load_users().get("users", [])}
    return {"member": {"id": target.id, "user_id": target.user_id,
                        "name": users.get(target.user_id, {}).get("name", target.user_id),
                        "role": target.role}}


@router.delete("/{workspace_id}/members/{member_id}", status_code=204)
def remove_workspace_member(workspace_id: int, member_id: int, request: Request,
                            db: Session = Depends(get_db)):
    user = _user(request)
    _workspace, requester = _workspace_member(db, workspace_id, user, lock=True)
    _require_workspace_manager(requester)
    target = _member_target(db, workspace_id, member_id)
    if target.role == "owner" and requester.role != "owner":
        raise HTTPException(status_code=403, detail="只有工作区拥有者可以移除拥有者")
    if target.role == "owner" and _owner_count(db, workspace_id) <= 1:
        raise HTTPException(status_code=400, detail="工作区至少需要一位拥有者")
    target_user_id = target.user_id
    from services.group_conversations import revoke_workspace_grants
    revoke_workspace_grants(db, workspace_id, target_user_id)
    db.query(TaskViewPreference).filter_by(workspace_id=workspace_id,
                                            user_id=target_user_id).delete(synchronize_session=False)
    db.delete(target)
    db.commit()
    _audit_membership(user, request, "workspace.member.remove", target_user_id,
                      f"workspace_id={workspace_id}")
    return Response(status_code=204)


@router.post("/{workspace_id}/leave", status_code=204)
def leave_workspace(workspace_id: int, request: Request,
                    db: Session = Depends(get_db)):
    user = _user(request)
    _workspace, membership = _workspace_member(db, workspace_id, user, lock=True)
    if membership.role == "owner" and _owner_count(db, workspace_id) <= 1:
        raise HTTPException(status_code=400, detail="工作区至少需要一位拥有者")
    from services.group_conversations import revoke_workspace_grants
    revoke_workspace_grants(db, workspace_id, user["id"])
    db.query(TaskViewPreference).filter_by(workspace_id=workspace_id,
                                            user_id=user["id"]).delete(synchronize_session=False)
    db.delete(membership)
    db.commit()
    _audit_membership(user, request, "workspace.member.leave", user["id"],
                      f"workspace_id={workspace_id}")
    return Response(status_code=204)


@invitation_router.get("")
def list_my_invitations(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    email = str(user.get("email") or "").strip().lower()
    query = db.query(WorkspaceInvitation).filter(
        WorkspaceInvitation.status == "pending",
        ((WorkspaceInvitation.invitee_user_id == user["id"]) |
         (WorkspaceInvitation.invitee_email == email if email else False)),
    ).order_by(WorkspaceInvitation.created_at.desc())
    rows = query.all()
    now = utcnow()
    for row in rows:
        if row.expires_at <= now:
            _expire_invitation(row)
    db.commit()
    workspaces = {row.id: row for row in db.query(Workspace).filter(
        Workspace.id.in_([row.workspace_id for row in rows] or [-1])).all()}
    users = {row.get("id"): row for row in load_users().get("users", [])}
    active = [row for row in rows if row.status == "pending"]
    return {"invitations": [_invitation_dict(
        row, workspace_name=workspaces[row.workspace_id].name if row.workspace_id in workspaces else "",
        inviter_name=str(users.get(row.inviter_id, {}).get("name") or row.inviter_id))
        for row in active]}


@invitation_router.get("/{invitation_id}")
def get_my_invitation(invitation_id: str, request: Request, db: Session = Depends(get_db)):
    row = db.query(WorkspaceInvitation).filter_by(id=invitation_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="邀请不存在")
    user = _user(request)
    _require_invitee(row, user)
    workspace = db.query(Workspace).filter_by(id=row.workspace_id).first()
    users = {item.get("id"): item for item in load_users().get("users", [])}
    return {"invitation": _invitation_dict(
        row, workspace_name=workspace.name if workspace else "",
        inviter_name=str(users.get(row.inviter_id, {}).get("name") or row.inviter_id))}


def _settle_invitation(invitation_id: str, request: Request, db: Session,
                       action: str):
    user = _user(request)
    candidate = db.query(WorkspaceInvitation).filter_by(id=invitation_id).first()
    if candidate is None:
        raise HTTPException(status_code=404, detail="邀请不存在")
    # Revocation locks workspace → invitation. Use the same order here so
    # accepting and revoking the same invitation cannot deadlock.
    workspace = db.query(Workspace).filter_by(id=candidate.workspace_id).with_for_update().first()
    if workspace is None:
        raise HTTPException(status_code=404, detail="邀请不存在")
    row = db.query(WorkspaceInvitation).filter_by(
        id=invitation_id, workspace_id=workspace.id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="邀请不存在")
    _require_invitee(row, user)
    if row.status != "pending":
        if action == "decline":
            return Response(status_code=204)
        if row.status == "accepted":
            membership = db.query(WorkspaceMember).filter_by(
                workspace_id=row.workspace_id, user_id=user["id"],
            ).first()
            if membership:
                return {"member": {"id": membership.id, "user_id": membership.user_id,
                                   "name": user.get("name") or user["id"], "role": membership.role}}
        raise HTTPException(status_code=400, detail="邀请当前不可处理")
    if row.expires_at <= utcnow():
        _expire_invitation(row)
        db.commit()
        raise HTTPException(status_code=410, detail="邀请已过期")
    if action == "accept":
        if db.query(WorkspaceMember.id).filter_by(
                workspace_id=row.workspace_id, user_id=user["id"]).first():
            raise HTTPException(status_code=409, detail="你已经是此工作区成员")
        member = WorkspaceMember(workspace_id=row.workspace_id,
                                 user_id=user["id"], role=row.role)
        db.add(member)
        row.status = "accepted"
        row.pending_email = None
    else:
        row.status = "declined"
        row.pending_email = None
        member = None
    row.updated_at = utcnow()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="工作区成员关系已发生变化") from exc
    if member is None:
        return Response(status_code=204)
    db.refresh(member)
    _audit_membership(user, request, "workspace.invitation.accept", row.invitee_email,
                      f"workspace_id={row.workspace_id} invitation_id={row.id}")
    return {"member": {"id": member.id, "user_id": member.user_id,
                        "name": user.get("name") or user["id"], "role": member.role}}


@invitation_router.post("/{invitation_id}/accept")
def accept_invitation(invitation_id: str, request: Request,
                      db: Session = Depends(get_db)):
    return _settle_invitation(invitation_id, request, db, "accept")


@invitation_router.post("/{invitation_id}/decline", status_code=204)
def decline_invitation(invitation_id: str, request: Request,
                       db: Session = Depends(get_db)):
    return _settle_invitation(invitation_id, request, db, "decline")


@router.post("/{workspace_id}/share-links", status_code=201)
def create_workspace_share_link(workspace_id: int, payload: dict, request: Request,
                                db: Session = Depends(get_db)):
    user = _user(request)
    workspace, membership = _workspace_member(db, workspace_id, user, lock=True)
    _require_workspace_manager(membership)
    body = payload if isinstance(payload, dict) else {}
    role = str(body.get("role", "member")).strip().lower()
    if role not in {"member", "admin"}:
        raise HTTPException(status_code=400, detail="role 必须是 member 或 admin")

    expires_in = body.get("expires_in")
    expires_at = None
    if expires_in is not None:
        if type(expires_in) is not int or expires_in <= 0:
            raise HTTPException(status_code=400, detail="expires_in 必须为正整数小时数")
        try:
            expires_at = utcnow() + timedelta(hours=expires_in)
        except OverflowError as exc:
            raise HTTPException(status_code=400, detail="expires_in 超出数据库时间范围") from exc

    max_uses = body.get("max_uses")
    if max_uses is not None and (type(max_uses) is not int or not 1 <= max_uses <= 2**31 - 1):
        raise HTTPException(status_code=400, detail="max_uses 必须在 1 到 2147483647 之间")

    # Workspace row lock serializes rotations, so only one active link can
    # remain even on MySQL versions without partial unique indexes.
    db.query(WorkspaceShareLink).filter_by(
        workspace_id=workspace_id, is_active=True,
    ).update({WorkspaceShareLink.is_active: False}, synchronize_session=False)
    row = WorkspaceShareLink(
        workspace_id=workspace_id, code=secrets.token_hex(12), created_by=user["id"],
        role=role, expires_at=expires_at, max_uses=max_uses, use_count=0,
        is_active=True, created_at=utcnow(),
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="分享链接创建冲突，请重试") from exc
    db.refresh(row)
    _audit_membership(user, request, "workspace.share_link.create", str(row.id),
                      f"workspace_id={workspace_id} role={role}")
    return _share_link_dict(row, creator_name=str(user.get("name") or user["id"]))


@router.get("/{workspace_id}/share-links")
def list_workspace_share_links(workspace_id: int, request: Request,
                               db: Session = Depends(get_db)):
    _workspace, membership = _workspace_member(db, workspace_id, _user(request))
    _require_workspace_manager(membership)
    rows = db.query(WorkspaceShareLink).filter_by(
        workspace_id=workspace_id, is_active=True,
    ).order_by(WorkspaceShareLink.id.desc()).all()
    users = {row.get("id"): row for row in load_users().get("users", [])}
    return {"share_links": [_share_link_dict(
        row, creator_name=str(users.get(row.created_by, {}).get("name") or row.created_by))
        for row in rows]}


@router.delete("/{workspace_id}/share-links/{link_id}", status_code=204)
def revoke_workspace_share_link(workspace_id: int, link_id: int, request: Request,
                                db: Session = Depends(get_db)):
    user = _user(request)
    _workspace, membership = _workspace_member(db, workspace_id, user, lock=True)
    _require_workspace_manager(membership)
    row = db.query(WorkspaceShareLink).filter_by(
        id=link_id, workspace_id=workspace_id,
    ).with_for_update().first()
    if row is None or not row.is_active:
        raise HTTPException(status_code=404, detail="分享链接不存在")
    row.is_active = False
    db.commit()
    _audit_membership(user, request, "workspace.share_link.revoke", str(link_id),
                      f"workspace_id={workspace_id}")
    return Response(status_code=204)


@share_link_router.get("/{code}")
def get_workspace_share_link_preview(code: str, db: Session = Depends(get_db)):
    row = db.query(WorkspaceShareLink).filter_by(code=code).first()
    if row is None or _share_link_expired(row):
        raise HTTPException(status_code=404, detail="分享链接不存在或已过期")
    workspace = db.query(Workspace).filter_by(id=row.workspace_id).first()
    if workspace is None:
        raise HTTPException(status_code=404, detail="分享链接不存在或已过期")
    inviter = next((item for item in load_users().get("users", [])
                    if item.get("id") == row.created_by), {})
    return {"workspace_name": workspace.name, "workspace_slug": workspace.slug,
            "creator_name": str(inviter.get("name") or ""), "role": row.role}


@share_link_router.post("/join")
def join_workspace_by_share_link(payload: dict, request: Request,
                                 db: Session = Depends(get_db)):
    user = _user(request)
    body = payload if isinstance(payload, dict) else {}
    code = body.get("code")
    if not isinstance(code, str) or not re.fullmatch(r"[0-9a-f]{24}", code):
        raise HTTPException(status_code=400, detail="code 无效")
    candidate = db.query(WorkspaceShareLink).filter_by(code=code).first()
    if candidate is None:
        raise HTTPException(status_code=404, detail="分享链接不存在或已过期")

    # All membership admission paths use workspace first, then dependent
    # invitation rows. This serializes the last available use and matches the
    # accept/revoke lock order.
    workspace = db.query(Workspace).filter_by(
        id=candidate.workspace_id,
    ).with_for_update().first()
    if workspace is None:
        raise HTTPException(status_code=404, detail="分享链接不存在或已过期")
    row = db.query(WorkspaceShareLink).filter_by(
        id=candidate.id, workspace_id=workspace.id,
    ).with_for_update().populate_existing().first()
    if row is None or _share_link_expired(row):
        raise HTTPException(status_code=404, detail="分享链接不存在或已过期")
    if db.query(WorkspaceMember.id).filter_by(
            workspace_id=workspace.id, user_id=user["id"]).first():
        raise HTTPException(status_code=409, detail="你已经是此工作区成员")

    email = str(user.get("email") or "").strip().lower()
    invitation_query = db.query(WorkspaceInvitation).filter(
        WorkspaceInvitation.workspace_id == workspace.id,
        WorkspaceInvitation.status == "pending",
        or_(WorkspaceInvitation.invitee_user_id == user["id"],
            WorkspaceInvitation.pending_email == email) if email else
            WorkspaceInvitation.invitee_user_id == user["id"],
    ).with_for_update()
    invitation = invitation_query.first()
    now = utcnow()
    if invitation is not None:
        if invitation.expires_at <= now:
            _expire_invitation(invitation)
        else:
            invitation.status = "accepted"
            invitation.pending_email = None
            invitation.updated_at = now

    member = WorkspaceMember(workspace_id=workspace.id, user_id=user["id"], role=row.role)
    db.add(member)
    row.use_count += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="工作区成员关系已发生变化") from exc
    db.refresh(member)
    _audit_membership(user, request, "workspace.share_link.join", user["id"],
                      f"workspace_id={workspace.id} share_link_id={row.id}")
    return {"workspace_id": workspace.id, "workspace_slug": workspace.slug,
            "member": {"id": member.id, "user_id": member.user_id,
                       "name": user.get("name") or user["id"], "role": member.role}}
