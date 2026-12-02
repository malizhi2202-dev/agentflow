"""Workspace membership and per-workspace task numbering primitives."""
from __future__ import annotations

from sqlalchemy import func, text
from sqlalchemy.orm import Session


DEFAULT_WORKSPACE_SLUG = "default"


def lock_workspace_for_admission(db: Session, workspace_id: int) -> int:
    """Serialize new workspace-owned work with workspace teardown.

    Call this before locking a child row or admitting a run. Workspace deletion
    takes the same parent-row lock before checking active work and removing its
    graph, so admission either commits first (and is observed by deletion) or
    waits until deletion commits and is rejected.
    """
    from models.workspace import Workspace

    try:
        workspace_id = int(workspace_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("工作区不存在") from exc
    workspace = (db.query(Workspace.id).filter_by(id=workspace_id)
                 .with_for_update().first())
    if workspace is None:
        raise ValueError("工作区不存在或已删除")
    return workspace_id


def lock_default_workspace(db: Session):
    """Resolve the backwards-compatible default workspace and serialize its counter."""
    from models.collab import WorkItem
    from models.workspace import Workspace
    from services.task_identifiers import DEFAULT_TASK_IDENTIFIER_PREFIX, lock_task_identifier_config

    legacy_config = lock_task_identifier_config(db)
    db.execute(text(
        "INSERT IGNORE INTO workspaces "
        "(name, slug, description, issue_prefix, issue_counter, created_by) "
        "VALUES (:name, :slug, '', :prefix, 0, 'system')"
    ), {"name": "默认工作区", "slug": DEFAULT_WORKSPACE_SLUG,
        "prefix": legacy_config.prefix or DEFAULT_TASK_IDENTIFIER_PREFIX})
    workspace = (db.query(Workspace).filter_by(slug=DEFAULT_WORKSPACE_SLUG)
                 .with_for_update().one())
    # Keep deployments which skipped migration 121 safe during rolling startup.
    maximum = db.query(func.max(WorkItem.number)).filter(
        WorkItem.workspace_id == workspace.id).scalar() or 0
    workspace.issue_counter = max(int(workspace.issue_counter or 0), int(maximum))
    return workspace


def allocate_task_identity(db: Session, workspace_id: int | None = None) -> tuple[int, int, str]:
    """Reserve the next stable number under the workspace row lock."""
    from models.collab import WorkItem
    from models.workspace import Workspace

    if workspace_id is None:
        workspace = lock_default_workspace(db)
    else:
        workspace = (db.query(Workspace).filter_by(id=workspace_id)
                     .with_for_update().first())
        if workspace is None:
            raise ValueError("workspace 不存在")
        maximum = db.query(WorkItem.number).filter(
            WorkItem.workspace_id == workspace.id).order_by(WorkItem.number.desc()).limit(1).scalar() or 0
        workspace.issue_counter = max(int(workspace.issue_counter or 0), int(maximum))
    workspace.issue_counter = int(workspace.issue_counter or 0) + 1
    db.flush()
    return workspace.id, workspace.issue_counter, workspace.issue_prefix


def resolve_workspace_for_user(db: Session, user: dict, requested: object | None = None):
    """Resolve an explicit workspace or the legacy default and require membership."""
    from fastapi import HTTPException
    from models.workspace import Workspace, WorkspaceMember

    if requested in (None, ""):
        workspace = db.query(Workspace).filter_by(slug=DEFAULT_WORKSPACE_SLUG).first()
        if workspace is None:
            workspace = lock_default_workspace(db)
        membership = db.query(WorkspaceMember).filter_by(
            workspace_id=workspace.id, user_id=user["id"],
        ).first()
        if membership is None:
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="工作区不存在")
        return workspace

    try:
        workspace_id = int(requested)
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="工作区不存在")
    if workspace_id < 1:
        raise HTTPException(status_code=404, detail="工作区不存在")
    workspace = db.query(Workspace).filter_by(id=workspace_id).first()
    if workspace is None or not db.query(WorkspaceMember.id).filter_by(
            workspace_id=workspace_id, user_id=user["id"]).first():
        raise HTTPException(status_code=404, detail="工作区不存在")
    return workspace


def user_in_workspace(db: Session, user: dict, requested: object | None = None) -> dict:
    """Return the caller identity with a membership-checked workspace context."""
    workspace = resolve_workspace_for_user(db, user, requested)
    return {**user, "workspace_id": workspace.id}
