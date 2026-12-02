"""Persistent file creation queue bound to a project's registered local executor."""
from __future__ import annotations

from time_utils import utcnow
import datetime
import hashlib
import os
import re
import secrets
import uuid

from sqlalchemy import or_
from sqlalchemy.orm import Session

from models.project import Project
from models.project_file_operation import ProjectFileOperation
from models.project_resource import ProjectResource
from models.runtime_executor import RuntimeExecutor
from models.runtime_registry import RuntimeRegistry
from services.encryption_service import decrypt, encrypt

LEASE_SECONDS = 90
MAX_CONTENT_CHARS = 30000
MAX_CONTENT_BYTES = 120000
ALLOWED_EXTENSIONS = {".txt", ".md", ".json", ".csv", ".html", ".css", ".js", ".ts",
                      ".py", ".yaml", ".yml", ".xml", ".sql", ".sh"}


class FileOperationDenied(PermissionError):
    pass


class FileOperationUnavailable(RuntimeError):
    pass


class LeaseConflict(RuntimeError):
    pass


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def validate_relative_path(value: str) -> str:
    if (not isinstance(value, str) or not value or len(value) > 512
            or value.startswith(("/", "\\")) or "\\" in value
            or any(ord(char) < 32 for char in value)):
        raise ValueError("文件路径必须是项目目录内的相对路径")
    parts = value.split("/")
    if any(part in ("", ".", "..") or ":" in part for part in parts):
        raise ValueError("文件路径包含无效目录段")
    if not re.fullmatch(r"[\w.\- ]+", parts[-1]) or ".." in parts[-1]:
        raise ValueError("文件名包含无效字符")
    if os.path.splitext(parts[-1])[1].lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("仅支持 UTF-8 文本文件扩展名")
    return "/".join(parts)


def _validate_content(content: str) -> str:
    if not isinstance(content, str) or not content or len(content) > MAX_CONTENT_CHARS or "\x00" in content:
        raise ValueError("文件内容为空、过长或包含 NUL 字符")
    try:
        encoded = content.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError("文件内容不是有效 UTF-8 文本") from exc
    if len(encoded) > MAX_CONTENT_BYTES:
        raise ValueError("文件内容超过 120 KB")
    return content


def _project_resource(db: Session, project: Project) -> tuple[ProjectResource, RuntimeExecutor]:
    rows = db.query(ProjectResource).filter_by(project_id=project.id, type="local_directory").all()
    if len(rows) != 1 or rows[0].execution_mode != "in_place" or not rows[0].executor_id:
        raise FileOperationUnavailable("项目必须绑定一个 in-place 本地目录执行器才能写入文件")
    resource = rows[0]
    executor = db.query(RuntimeExecutor).filter_by(
        id=resource.executor_id, owner_id=project.owner_id, revoked_at=None,
    ).first()
    if executor is None:
        raise FileOperationUnavailable("项目本地执行器不存在或已撤销")
    from services import runtime_registry
    runtimes = db.query(RuntimeRegistry).filter_by(
        executor_id=executor.id, owner_id=executor.owner_id,
    ).all()
    if not any(row.cli in ("codex", "dsh")
               and runtime_registry._runtime_status(db, row) == "online"
               and runtime_registry._has_capability(row, "local_directory_v1")
               for row in runtimes):
        raise FileOperationUnavailable("项目本地执行器离线或未声明文件写入能力")
    return resource, executor


def _requester_can_write_project(db: Session, requester_id: str, project: Project) -> bool:
    """Recheck the original requester's live workspace/project access for async work."""
    from auth import has_permission, load_users
    from services.project_access import can_use_project
    from services.workspaces import user_in_workspace

    users = load_users().get("users", [])
    user = next((item for item in users if item.get("id") == requester_id
                 and item.get("active", True)), None)
    if user is None or not has_permission(user, "project:write"):
        return False
    try:
        user = user_in_workspace(db, user, project.workspace_id)
    except Exception:
        return False
    return can_use_project(db, project, user)


def _fail_revoked_operation(row: ProjectFileOperation, now, message: str) -> None:
    row.status = "failed"
    row.error = message
    row.result_json = None
    row.lease_token_digest = ""
    row.lease_expires_at = None
    row.finished_at = row.updated_at = now


def create(db: Session, *, user: dict, project_id: int, relative_path: str,
           content: str, source_message_id: int) -> dict:
    from auth import has_permission
    from services.project_access import can_use_project

    path = validate_relative_path(relative_path)
    body = _validate_content(content)
    if type(source_message_id) is not int or source_message_id <= 0:
        raise ValueError("源消息编号无效")
    project = db.query(Project).filter_by(id=int(project_id)).first()
    if project is None:
        raise FileOperationDenied("项目不存在或当前用户无权使用")
    if not has_permission(user, "project:write"):
        raise FileOperationDenied("当前用户没有项目写入权限")
    from services.workspaces import lock_workspace_for_admission
    try:
        lock_workspace_for_admission(db, project.workspace_id)
    except ValueError as exc:
        db.rollback()
        raise FileOperationDenied("项目工作区已删除或不可用") from exc
    # Serialize queue insertion with owner handoff. The project row is the
    # shared admission lock for changes to its owner-bound executor binding.
    project = db.query(Project).filter_by(
        id=int(project_id), workspace_id=project.workspace_id,
    ).with_for_update().first()
    if project is None or not can_use_project(db, project, user):
        db.rollback()
        raise FileOperationDenied("项目不存在或当前用户无权使用")
    resource, executor = _project_resource(db, project)
    previous = db.query(ProjectFileOperation).filter_by(source_message_id=source_message_id).first()
    if previous:
        if (previous.project_id != project.id or previous.requester_id != user["id"]
                or previous.relative_path != path):
            raise FileOperationDenied("源消息已关联其他文件操作")
        return previous.to_dict()
    row = ProjectFileOperation(
        id=str(uuid.uuid4()), source_message_id=source_message_id,
        project_id=project.id, resource_id=resource.id, owner_id=project.owner_id,
        requester_id=user["id"], executor_id=executor.id, relative_path=path,
        content_encrypted=encrypt(body), status="queued", attempts=0,
        lease_token_digest="", error="", created_at=utcnow(), updated_at=utcnow(),
    )
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        # A concurrent replay of the same chat message converges on its unique row.
        previous = db.query(ProjectFileOperation).filter_by(source_message_id=source_message_id).first()
        if previous and previous.project_id == project.id and previous.requester_id == user["id"]:
            return previous.to_dict()
        raise
    db.refresh(row)
    return row.to_dict()


def claim_next(db: Session, executor: RuntimeExecutor) -> dict | None:
    if executor.revoked_at is not None:
        return None
    now = utcnow()
    candidate = (db.query(ProjectFileOperation.id, Project.workspace_id)
        .join(Project, Project.id == ProjectFileOperation.project_id)
        .filter(
        ProjectFileOperation.executor_id == executor.id,
        or_(ProjectFileOperation.status == "queued",
            (ProjectFileOperation.status == "running") &
            (ProjectFileOperation.lease_expires_at < now)),
    ).order_by(ProjectFileOperation.created_at.asc(), ProjectFileOperation.id.asc()).first())
    if candidate is None:
        db.rollback()
        return None
    from services.workspaces import lock_workspace_for_admission
    try:
        lock_workspace_for_admission(db, candidate.workspace_id)
    except ValueError:
        db.rollback()
        return None
    row = (db.query(ProjectFileOperation).filter(
        ProjectFileOperation.id == candidate.id,
        ProjectFileOperation.executor_id == executor.id,
        or_(ProjectFileOperation.status == "queued",
            (ProjectFileOperation.status == "running") &
            (ProjectFileOperation.lease_expires_at < now)),
    ).with_for_update(skip_locked=True).first())
    if row is None:
        db.rollback()
        return None
    resource = db.query(ProjectResource).filter_by(
        id=row.resource_id, project_id=row.project_id, executor_id=executor.id,
        type="local_directory", execution_mode="in_place",
    ).first()
    project = db.query(Project).filter_by(id=row.project_id, owner_id=executor.owner_id).first()
    if resource is None or project is None:
        row.status = "failed"
        row.error = "项目目录或执行器绑定已变更"
        row.finished_at = row.updated_at = now
        db.commit()
        return None
    if not _requester_can_write_project(db, row.requester_id, project):
        _fail_revoked_operation(row, now, "请求者的工作区或项目写入权限已撤销，未向执行器提供文件内容")
        db.commit()
        return None
    token = secrets.token_urlsafe(40)
    row.status = "running"
    row.attempts = int(row.attempts or 0) + 1
    row.lease_token_digest = _digest(token)
    row.lease_expires_at = now + datetime.timedelta(seconds=LEASE_SECONDS)
    row.updated_at = now
    content = decrypt(row.content_encrypted)
    result = {
        "id": row.id, "project_id": row.project_id, "resource_id": resource.id,
        "local_path": resource.url, "relative_path": row.relative_path,
        "content": content, "lease_token": token,
    }
    db.commit()
    return result


def complete(db: Session, executor: RuntimeExecutor, operation_id: str,
             lease_token: str, result: dict | None = None,
             error: str | None = None) -> dict:
    row = db.query(ProjectFileOperation).filter_by(id=operation_id).with_for_update().first()
    if row is None or row.executor_id != executor.id:
        raise LeaseConflict("文件操作不存在或不属于该执行器")
    digest = _digest(lease_token or "")
    if row.status == "succeeded" and secrets.compare_digest(row.lease_token_digest, digest):
        if row.result_json == result:
            return row.to_dict()
        raise LeaseConflict("已完成的文件操作不能更改结果")
    if (row.status != "running" or not row.lease_expires_at
            or row.lease_expires_at <= utcnow()
            or not secrets.compare_digest(row.lease_token_digest, digest)):
        raise LeaseConflict("文件操作租约已失效")
    project = db.query(Project).filter_by(id=row.project_id, owner_id=executor.owner_id).first()
    if project is None or not _requester_can_write_project(db, row.requester_id, project):
        _fail_revoked_operation(row, utcnow(), "请求者权限已撤销，未采纳执行结果；请人工核对执行器上的实际文件")
        db.commit()
        db.refresh(row)
        return row.to_dict()
    row.updated_at = utcnow()
    row.finished_at = utcnow()
    row.lease_expires_at = None
    if error:
        row.status = "failed"
        row.error = str(error)[:512]
        row.result_json = None
    else:
        if (not isinstance(result, dict) or result.get("path") != row.relative_path
                or type(result.get("bytes")) is not int or result["bytes"] <= 0
                or not re.fullmatch(r"[a-f0-9]{64}", str(result.get("sha256") or ""))):
            raise ValueError("执行器返回的文件校验结果无效")
        row.status = "succeeded"
        row.error = ""
        row.result_json = {"path": row.relative_path, "bytes": result["bytes"],
                           "sha256": result["sha256"]}
    db.commit()
    db.refresh(row)
    return row.to_dict()


def get_model(db: Session, operation_id: str) -> ProjectFileOperation:
    row = db.query(ProjectFileOperation).filter_by(id=operation_id).first()
    if row is None:
        raise LookupError("文件操作不存在")
    return row


def get_for_user(db: Session, source_message_id: int, user_id: str) -> dict:
    row = db.query(ProjectFileOperation).filter_by(
        source_message_id=int(source_message_id), requester_id=user_id,
    ).first()
    if row is None:
        raise LookupError("文件操作不存在")
    return row.to_dict()
