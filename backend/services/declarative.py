"""声明式 API 四件组（P2-5）的服务层。

① **ETag / If-Match → 412**：治「PUT 盲覆盖」。资源哈希 = 规范化 JSON 的 sha256；
   客户端 GET 拿 `ETag`，PUT 带 `If-Match`，不匹配即 412（RFC 7232）。
② **apiVersion / kind 入文档体**：只做语义稳定，不承诺 K8s 兼容；未知 `kind` 拒绝，
   未知 `apiVersion` 走「弃用告警」而不是硬失败（K8s 弃用政策四则的移植）。
③ **generation / conditions**：`observedGeneration` 区分「没处理」与「处理了结果未变」。
④ **change_log 单账本同事务写** + `/api/watch` SSE（应用层 cursor；游标过期 → `resync`，
   等价 410）。明示不跟 MCP 已撤的 Last-Event-ID 路线。
"""
from __future__ import annotations
from time_utils import utcnow

import hashlib
import json

from fastapi import HTTPException, Request
from sqlalchemy import Integer, String, and_, cast, func, or_
from sqlalchemy.orm import Session, aliased

from models.declarative import ChangeLog, ResourceCondition
from models.human_approval import HumanApproval
from models.collab import InboxItem, WorkItem, WorkItemRun
from models.project import Project, ProjectMember
from models.workflow import Workflow
from models.workspace import WorkspaceMember
from models.runtime_registry import RuntimeRegistry
from models.runtime_executor import RuntimeExecutor

DEFAULT_API_VERSION = "agentflow/v1"
SUPPORTED_KINDS = frozenset({"Workflow", "WorkflowConfig", "OrchestrationInstance"})
# 弃用中的 apiVersion（只告警、不拦；下一大版本才移除）
DEPRECATED_API_VERSIONS: dict[str, str] = {}


class PreconditionFailed(HTTPException):
    def __init__(self, detail: str = "If-Match 与当前资源不一致（412）"):
        super().__init__(status_code=412, detail=detail)


def canonical_hash(payload) -> str:
    """规范化 JSON 的 sha256（键排序 + 紧凑分隔符）——ETag 唯一来源。"""
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def etag_for(payload) -> str:
    """强 ETag（带引号）。前端/客户端按 HTTP 语义带 `If-Match`。"""
    return '"' + canonical_hash(payload) + '"'


def check_if_match(request: Request, payload) -> None:
    """If-Match 不匹配即 412；未带 If-Match 时不拦（兼容旧客户端），但要写 change_log。"""
    expected = request.headers.get("if-match")
    if expected is None:
        return
    current = etag_for(payload)
    # 允许 "*"（RFC 7232：只要求资源存在）
    if expected.strip() == "*":
        return
    if expected.strip() != current:
        raise PreconditionFailed(
            f"If-Match 与当前资源不一致：期望 {expected.strip()}，当前 {current}"
        )


def validate_document(body: dict, expected_kind: str | None = None) -> dict:
    """校验 apiVersion/kind；返回 {'apiVersion','kind','deprecated': bool}。"""
    api_version = body.get("apiVersion")
    kind = body.get("kind")
    if kind is not None and kind not in SUPPORTED_KINDS:
        raise HTTPException(status_code=400, detail=f"不支持的 kind: {kind}")
    if expected_kind is not None and kind is not None and kind != expected_kind:
        raise HTTPException(status_code=400, detail=f"kind 应为 {expected_kind}，收到 {kind}")
    if api_version is not None and api_version not in (DEFAULT_API_VERSION, *DEPRECATED_API_VERSIONS):
        raise HTTPException(status_code=400, detail=f"不支持的 apiVersion: {api_version}")
    return {
        "apiVersion": api_version or DEFAULT_API_VERSION,
        "kind": kind or expected_kind or "Workflow",
        "deprecated": api_version in DEPRECATED_API_VERSIONS,
        "deprecation_message": DEPRECATED_API_VERSIONS.get(api_version or ""),
    }


# ── 账本 ──────────────────────────────────────────────────

def next_generation(db: Session, resource_type: str, resource_id: str) -> int:
    current = db.query(func.max(ChangeLog.generation)).filter(
        ChangeLog.resource_type == resource_type,
        ChangeLog.resource_id == resource_id,
    ).scalar()
    return int(current or 0) + 1


def append_change(db: Session, resource_type: str, resource_id: str, actor: str,
                  action: str, before_hash: str = "", after_hash: str = "",
                  payload: dict | None = None) -> ChangeLog:
    """写一条账本行。**不 commit**——由业务方与资源变更同一事务提交。"""
    row = ChangeLog(
        resource_type=resource_type, resource_id=str(resource_id),
        generation=next_generation(db, resource_type, str(resource_id)),
        actor=actor, action=action, before_hash=before_hash, after_hash=after_hash,
        payload_json=json.dumps(payload or {}, ensure_ascii=False),
    )
    db.add(row)
    db.flush()
    return row


def project_delete_acl_snapshot(db: Session, project: Project) -> dict:
    """Capture project readers before cascade deletion removes ProjectMember rows."""
    workspace_id = int(project.workspace_id)
    if project.visibility == "public":
        readers = db.query(WorkspaceMember.user_id).filter_by(
            workspace_id=workspace_id,
        ).all()
    else:
        readers = db.query(ProjectMember.user_id).filter_by(project_id=project.id).all()
    reader_ids = {str(project.owner_id)}
    reader_ids.update(str(row[0]) for row in readers)
    return {"workspace_id": workspace_id, "reader_ids": sorted(reader_ids)}


def list_changes(db: Session, since: int = 0, limit: int = 100) -> tuple[list[dict], bool]:
    """返回 (events, resync_needed)。游标早于账本最早一行时要求客户端 resync。"""
    row = db.query(func.min(ChangeLog.id)).scalar()
    min_id = int(row or 0)
    resync = bool(min_id and since and since + 1 < min_id)
    q = db.query(ChangeLog)
    if since:
        q = q.filter(ChangeLog.id > since)
    rows = q.order_by(ChangeLog.id.asc()).limit(limit).all()
    return [r.to_event() for r in rows], resync


def list_visible_changes(db: Session, user: dict, since: int = 0,
                         limit: int = 100) -> tuple[list[dict], bool]:
    """Return only events for resources the current user can read.

    The change ledger is global, so visibility must be applied before serializing
    payloads. Unknown resource kinds fail closed until they have an explicit ACL.
    """
    row = db.query(func.min(ChangeLog.id)).scalar()
    min_id = int(row or 0)
    resync = bool(min_id and since and since + 1 < min_id)
    workflow_join = (
        cast(Workflow.id, String).collate("utf8mb4_unicode_ci")
        == ChangeLog.resource_id.collate("utf8mb4_unicode_ci")
    )
    project_join = (
        cast(Project.id, String).collate("utf8mb4_unicode_ci")
        == ChangeLog.resource_id.collate("utf8mb4_unicode_ci")
    )
    approval_join = (
        cast(HumanApproval.id, String).collate("utf8mb4_unicode_ci")
        == ChangeLog.resource_id.collate("utf8mb4_unicode_ci")
    )
    task_join = (
        cast(WorkItem.id, String).collate("utf8mb4_unicode_ci")
        == ChangeLog.resource_id.collate("utf8mb4_unicode_ci")
    )
    run_join = (
        cast(WorkItemRun.id, String).collate("utf8mb4_unicode_ci")
        == ChangeLog.resource_id.collate("utf8mb4_unicode_ci")
    )
    inbox_join = (
        cast(InboxItem.id, String).collate("utf8mb4_unicode_ci")
        == ChangeLog.resource_id.collate("utf8mb4_unicode_ci")
    )
    runtime_join = (
        cast(RuntimeRegistry.id, String).collate("utf8mb4_unicode_ci")
        == ChangeLog.resource_id.collate("utf8mb4_unicode_ci")
    )
    executor_join = (
        RuntimeExecutor.id.collate("utf8mb4_unicode_ci")
        == ChangeLog.resource_id.collate("utf8mb4_unicode_ci")
    )
    q = (db.query(ChangeLog).outerjoin(Workflow, workflow_join)
         .outerjoin(Project, project_join).outerjoin(HumanApproval, approval_join)
         .outerjoin(WorkItem, task_join).outerjoin(WorkItemRun, run_join)
         .outerjoin(InboxItem, inbox_join).outerjoin(RuntimeRegistry, runtime_join)
         .outerjoin(RuntimeExecutor, executor_join))
    user_id = str(user.get("id") or "")
    workflow_readable = ChangeLog.resource_type == "workflow"
    if user.get("role") != "admin":
        workflow_readable = and_(workflow_readable, Workflow.owner_id == user_id)
    workspace_ids = db.query(WorkspaceMember.workspace_id).filter(
        WorkspaceMember.user_id == user_id,
    )
    project_member_ids = db.query(ProjectMember.project_id).filter(
        ProjectMember.user_id == user_id,
    )
    project_readable = and_(
        ChangeLog.resource_type == "project",
        Project.workspace_id.in_(workspace_ids),
        or_(
            Project.owner_id == user_id,
            Project.visibility == "public",
            Project.id.in_(project_member_ids),
            # Global admin rights are still constrained to workspaces where
            # this identity has a live membership, like the Projects API.
            user.get("role") == "admin",
        ),
    )
    snapshot_workspace_id = cast(func.json_unquote(func.json_extract(
        ChangeLog.payload_json, "$._acl.workspace_id",
    )), Integer)
    current_snapshot_workspace_member = db.query(WorkspaceMember.id).filter(
        WorkspaceMember.user_id == user_id,
        WorkspaceMember.workspace_id == snapshot_workspace_id,
    ).exists()
    snapshot_reader = func.json_contains(
        ChangeLog.payload_json, json.dumps(user_id), "$._acl.reader_ids",
    ) == 1
    deleted_project_readable = and_(
        ChangeLog.resource_type == "project",
        ChangeLog.action == "delete",
        current_snapshot_workspace_member,
        or_(snapshot_reader, user.get("role") == "admin"),
    )
    approval_readable = and_(
        ChangeLog.resource_type == "approval",
        HumanApproval.owner_id == user_id,
        HumanApproval.workspace_id.in_(workspace_ids),
    )
    task_readable = and_(
        ChangeLog.resource_type == "task",
        WorkItem.workspace_id.in_(workspace_ids),
    )
    deleted_task_readable = and_(
        ChangeLog.resource_type == "task",
        ChangeLog.action == "delete",
        current_snapshot_workspace_member,
        snapshot_reader,
    )
    run_task = aliased(WorkItem)
    run_task_ids = db.query(run_task.id).filter(
        run_task.id == WorkItemRun.work_item_id,
        run_task.workspace_id.in_(workspace_ids),
    )
    run_readable = and_(ChangeLog.resource_type == "run", WorkItemRun.work_item_id.in_(run_task_ids))
    inbox_readable = and_(ChangeLog.resource_type == "inbox", InboxItem.user_id == user_id)
    runtime_readable = and_(
        ChangeLog.resource_type == "runtime",
        or_(RuntimeRegistry.owner_id == user_id,
            RuntimeRegistry.visibility == "public",
            RuntimeRegistry.host_kind == "server_shared",
            and_(ChangeLog.action == "update",
                 func.json_unquote(func.json_extract(
                     ChangeLog.payload_json, "$._acl.was_public")) == "true")),
    )
    executor_readable = and_(ChangeLog.resource_type == "executor",
                             RuntimeExecutor.owner_id == user_id)
    q = q.filter(or_(workflow_readable, project_readable, deleted_project_readable,
                     approval_readable, task_readable, deleted_task_readable,
                     run_readable, inbox_readable, runtime_readable,
                     executor_readable))
    if since:
        q = q.filter(ChangeLog.id > since)
    rows = q.order_by(ChangeLog.id.asc()).limit(limit).all()
    return [r.to_event() for r in rows], resync


def can_view_change(db: Session, event: dict, user: dict) -> bool:
    """Re-check current resource ACL immediately before an SSE event is sent."""
    resource_type = event.get("resource_type")
    resource_id = str(event.get("resource_id", ""))
    if resource_type == "executor":
        row = db.query(RuntimeExecutor).filter(RuntimeExecutor.id == resource_id).first()
        return bool(row and row.owner_id == user.get("id"))
    if not resource_id.isascii() or not resource_id.isdecimal():
        return False
    if resource_type == "workflow":
        workflow = db.query(Workflow).filter(Workflow.id == int(resource_id)).first()
        if not workflow or str(workflow.id) != resource_id:
            return False
        return user.get("role") == "admin" or workflow.owner_id == user.get("id")
    if resource_type == "project":
        if event.get("action") == "delete":
            payload = event.get("payload")
            acl = payload.get("_acl") if isinstance(payload, dict) else None
            if not isinstance(acl, dict) or str(payload.get("project_id")) != resource_id:
                return False
            workspace_id = acl.get("workspace_id")
            if isinstance(workspace_id, bool):
                return False
            try:
                workspace_id = int(workspace_id)
            except (TypeError, ValueError):
                return False
            if workspace_id <= 0:
                return False
            user_id = str(user.get("id") or "")
            if not user_id or not db.query(WorkspaceMember.id).filter_by(
                workspace_id=workspace_id, user_id=user_id,
            ).first():
                return False
            reader_ids = acl.get("reader_ids")
            if not isinstance(reader_ids, list) or any(not isinstance(item, str) for item in reader_ids):
                return False
            return user_id in reader_ids or user.get("role") == "admin"
        project = db.query(Project).filter(Project.id == int(resource_id)).first()
        if not project or str(project.id) != resource_id:
            return False
        from services.project_access import can_read_project
        project_viewer = {**user, "workspace_id": project.workspace_id}
        return can_read_project(db, project, project_viewer)
    if resource_type == "approval":
        approval = db.query(HumanApproval).filter(HumanApproval.id == int(resource_id)).first()
        if not approval or str(approval.id) != resource_id or approval.owner_id != user.get("id"):
            return False
        if not db.query(WorkspaceMember.id).filter_by(
            workspace_id=approval.workspace_id, user_id=user.get("id"),
        ).first():
            return False
        if approval.task_id:
            from routes.tasks_api import _visible
            try:
                _visible(db, {**user, "workspace_id": approval.workspace_id}, int(approval.task_id))
            except (HTTPException, TypeError, ValueError):
                return False
        return True
    if resource_type == "task":
        if event.get("action") == "delete":
            payload = event.get("payload")
            acl = payload.get("_acl") if isinstance(payload, dict) else None
            if not isinstance(acl, dict) or str(payload.get("id")) != resource_id:
                return False
            workspace_id = acl.get("workspace_id")
            if type(workspace_id) is not int or workspace_id <= 0:
                return False
            user_id = str(user.get("id") or "")
            reader_ids = acl.get("reader_ids")
            if (not user_id or not isinstance(reader_ids, list)
                    or any(not isinstance(reader, str) for reader in reader_ids)
                    or user_id not in reader_ids):
                return False
            return db.query(WorkspaceMember.id).filter_by(
                workspace_id=workspace_id, user_id=user_id,
            ).first() is not None
        task = db.query(WorkItem).filter(WorkItem.id == int(resource_id)).first()
        if not task or str(task.id) != resource_id:
            return False
        if not db.query(WorkspaceMember.id).filter_by(
            workspace_id=task.workspace_id, user_id=user.get("id"),
        ).first():
            return False
        from routes.tasks_api import _visible
        try:
            _visible(db, {**user, "workspace_id": task.workspace_id}, task.id)
        except HTTPException:
            return False
        return True
    if resource_type == "run":
        run = db.query(WorkItemRun).filter(WorkItemRun.id == int(resource_id)).first()
        if not run or str(run.id) != resource_id:
            return False
        task = db.query(WorkItem).filter(WorkItem.id == run.work_item_id).first()
        if not task or not db.query(WorkspaceMember.id).filter_by(
            workspace_id=task.workspace_id, user_id=user.get("id"),
        ).first():
            return False
        from routes.tasks_api import _visible
        try:
            _visible(db, {**user, "workspace_id": task.workspace_id}, task.id)
        except HTTPException:
            return False
        return True
    if resource_type == "inbox":
        row = db.query(InboxItem).filter(InboxItem.id == int(resource_id)).first()
        if not row or str(row.id) != resource_id or row.user_id != user.get("id"):
            return False
        if row.work_item_id is not None:
            task = db.query(WorkItem).filter(WorkItem.id == row.work_item_id).first()
            workspace_id = task.workspace_id if task else None
        elif row.automation_id is not None:
            from models.automation import AutomationRun
            automation_run = db.query(AutomationRun).filter(
                AutomationRun.automation_id == row.automation_id,
            ).first()
            workspace_id = automation_run.workspace_id if automation_run else None
        else:
            return False
        if workspace_id is None or not db.query(WorkspaceMember.id).filter_by(
            workspace_id=workspace_id, user_id=row.user_id,
        ).first():
            return False
        from services.collab_service import _inbox_query
        return _inbox_query(db, row.user_id, workspace_id,
                            {**user, "workspace_id": workspace_id}).filter(
            InboxItem.id == row.id,
        ).first() is not None
    if resource_type == "runtime":
        row = db.query(RuntimeRegistry).filter(RuntimeRegistry.id == int(resource_id)).first()
        if not row or str(row.id) != resource_id:
            return False
        payload = event.get("payload")
        acl = payload.get("_acl") if isinstance(payload, dict) else None
        was_public = isinstance(acl, dict) and acl.get("was_public") is True
        return (row.owner_id == user.get("id") or row.visibility == "public"
                or row.host_kind == "server_shared" or was_public)
    return False


# ── conditions ────────────────────────────────────────────

def set_condition(db: Session, resource_type: str, resource_id: str,
                  status: str, reason: str = "", message: str = "",
                  observed_generation: int = 0,
                  condition_type: str = "Ready") -> ResourceCondition:
    row = db.query(ResourceCondition).filter(
        ResourceCondition.resource_type == resource_type,
        ResourceCondition.resource_id == str(resource_id),
        ResourceCondition.condition_type == condition_type,
    ).first()
    generation = db.query(func.max(ChangeLog.generation)).filter(
        ChangeLog.resource_type == resource_type,
        ChangeLog.resource_id == str(resource_id),
    ).scalar() or 1
    if row is None:
        row = ResourceCondition(
            resource_type=resource_type, resource_id=str(resource_id),
            condition_type=condition_type, status=status, reason=reason,
            message=message, generation=int(generation),
            observed_generation=observed_generation,
        )
        db.add(row)
    else:
        if row.status != status:
            import datetime

            row.last_transition_at = utcnow()
        row.status = status
        row.reason = reason
        row.message = message
        row.generation = int(generation)
        row.observed_generation = observed_generation
    db.flush()
    return row


def conditions(db: Session, resource_type: str, resource_id: str) -> list[dict]:
    rows = db.query(ResourceCondition).filter(
        ResourceCondition.resource_type == resource_type,
        ResourceCondition.resource_id == str(resource_id),
    ).order_by(ResourceCondition.id.asc()).all()
    return [r.to_dict() for r in rows]


def envelope(data: dict, resource_type: str, resource_id: str, db: Session) -> dict:
    """给 GET 响应加 `apiVersion/kind/status{generation,observedGeneration,conditions}`。"""
    generation = db.query(func.max(ChangeLog.generation)).filter(
        ChangeLog.resource_type == resource_type,
        ChangeLog.resource_id == str(resource_id),
    ).scalar() or 1
    conds = conditions(db, resource_type, str(resource_id))
    observed = max([c["observedGeneration"] for c in conds], default=0)
    return {
        "apiVersion": DEFAULT_API_VERSION,
        "kind": kind_for(resource_type),
        "spec": data,
        "status": {
            "generation": int(generation),
            "observedGeneration": int(observed),
            "conditions": conds,
        },
    }


_KIND_BY_TYPE = {
    "workflow_config": "WorkflowConfig",
    "workflow": "Workflow",
    "orchestration_instance": "OrchestrationInstance",
}


def kind_for(resource_type: str) -> str:
    return _KIND_BY_TYPE.get(resource_type, "Workflow")
