"""Workspace task status catalog management."""
from time_utils import utcnow

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from fastapi import Depends
from models.collab import WorkItem
from models.task_status import TaskStatusCatalog
from models.workspace import Workspace, WorkspaceMember
from services.task_status_catalog import (
    STATUS_CATEGORIES,
    TaskStatusError,
    active_keys,
    derive_custom_key,
    ensure_workspace_statuses,
    validate_category,
    validate_color,
    validate_custom_key,
    validate_icon,
)
from services.workspaces import user_in_workspace

router = APIRouter(prefix="/api/task-statuses", tags=["task-statuses"])


def _context(request: Request, db: Session):
    user = get_current_user(request)
    scoped = user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))
    membership = db.query(WorkspaceMember).filter_by(
        workspace_id=scoped["workspace_id"], user_id=user["id"],
    ).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    return scoped, membership, int(scoped["workspace_id"])


def _manager(membership: WorkspaceMember) -> None:
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="只有工作区拥有者或管理员可以管理任务状态")


def _dict(row: TaskStatusCatalog) -> dict:
    return {
        "key": row.status_key, "name": row.name, "category": row.category,
        "description": row.description or "", "color": row.color,
        "icon": row.icon, "is_system": bool(row.is_system), "position": row.position,
    }


@router.get("")
def list_task_statuses(request: Request, db: Session = Depends(get_db)):
    _user, _membership, workspace_id = _context(request, db)
    added = ensure_workspace_statuses(db, workspace_id)
    if added:
        db.commit()
    rows = db.query(TaskStatusCatalog).filter_by(
        workspace_id=workspace_id, archived_at=None,
    ).order_by(TaskStatusCatalog.position, TaskStatusCatalog.id).all()
    return {"statuses": [_dict(row) for row in rows], "categories": list(STATUS_CATEGORIES)}


@router.post("", status_code=201)
def create_task_status(payload: dict, request: Request, db: Session = Depends(get_db)):
    _user, membership, workspace_id = _context(request, db)
    _manager(membership)
    body = payload if isinstance(payload, dict) else {}
    try:
        category = validate_category(body.get("category"))
        color = validate_color(body.get("color"))
    except TaskStatusError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    name = body.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 64:
        raise HTTPException(status_code=400, detail="状态名称必须为 1 到 64 个字符")
    description = body.get("description") or ""
    if not isinstance(description, str) or len(description) > 256:
        raise HTTPException(status_code=400, detail="状态说明不能超过 256 个字符")
    try:
        icon = validate_icon(body.get("icon"))
    except TaskStatusError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    workspace = db.query(Workspace).filter_by(id=workspace_id).with_for_update().first()
    if workspace is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    ensure_workspace_statuses(db, workspace_id)
    try:
        if isinstance(body.get("key"), str) and body.get("key").strip():
            key = validate_custom_key(body.get("key"))
        elif "key" in body and not isinstance(body.get("key"), str):
            raise TaskStatusError("状态 key 必须是字符串")
        else:
            taken = {value for (value,) in db.query(TaskStatusCatalog.status_key).filter_by(
                workspace_id=workspace_id,
            ).all()}
            key = derive_custom_key(name.strip(), category, taken)
        existing = db.query(TaskStatusCatalog).filter_by(
            workspace_id=workspace_id, status_key=key,
        ).first()
    except TaskStatusError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if existing is not None:
        raise HTTPException(status_code=409, detail="该状态 key 已使用")
    position = (db.query(func.max(TaskStatusCatalog.position)).filter_by(
        workspace_id=workspace_id, archived_at=None,
    ).scalar() or -1) + 1
    row = TaskStatusCatalog(
        workspace_id=workspace_id, status_key=key, name=name.strip(), category=category,
        description=description, color=color,
        icon=icon,
        is_system=False, position=position,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该状态 key 已使用") from exc
    db.refresh(row)
    return {"status": _dict(row)}


@router.patch("/order")
def reorder_task_statuses(payload: dict, request: Request, db: Session = Depends(get_db)):
    _user, membership, workspace_id = _context(request, db)
    _manager(membership)
    keys = (payload or {}).get("keys") if isinstance(payload, dict) else None
    if not isinstance(keys, list) or any(not isinstance(key, str) for key in keys):
        raise HTTPException(status_code=400, detail="keys 必须是状态 key 数组")
    workspace = db.query(Workspace).filter_by(id=workspace_id).with_for_update().first()
    if workspace is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    ensure_workspace_statuses(db, workspace_id)
    rows = db.query(TaskStatusCatalog).filter_by(
        workspace_id=workspace_id, archived_at=None,
    ).order_by(TaskStatusCatalog.position, TaskStatusCatalog.id).with_for_update().all()
    current = {row.status_key for row in rows}
    if len(keys) != len(set(keys)) or set(keys) != current:
        raise HTTPException(status_code=400, detail="排序必须包含且仅包含当前全部状态")
    by_key = {row.status_key: row for row in rows}
    for position, key in enumerate(keys):
        by_key[key].position = position
    db.commit()
    return {"statuses": [_dict(by_key[key]) for key in keys]}


@router.patch("/{status_key}")
def update_task_status(status_key: str, payload: dict, request: Request,
                       db: Session = Depends(get_db)):
    _user, membership, workspace_id = _context(request, db)
    _manager(membership)
    ensure_workspace_statuses(db, workspace_id)
    row = db.query(TaskStatusCatalog).filter_by(
        workspace_id=workspace_id, status_key=status_key, archived_at=None,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="任务状态不存在")
    if row.is_system:
        raise HTTPException(status_code=400, detail="系统状态不可修改")
    body = payload if isinstance(payload, dict) else {}
    allowed = {"name", "description", "color", "icon"}
    if set(body) - allowed:
        raise HTTPException(status_code=400, detail="状态 key 和分类不可修改")
    if "name" in body:
        value = body["name"]
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 64:
            raise HTTPException(status_code=400, detail="状态名称必须为 1 到 64 个字符")
        row.name = value.strip()
    if "description" in body:
        value = body["description"]
        if not isinstance(value, str) or len(value) > 256:
            raise HTTPException(status_code=400, detail="状态说明不能超过 256 个字符")
        row.description = value
    if "color" in body:
        try:
            row.color = validate_color(body["color"])
        except TaskStatusError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if "icon" in body:
        try:
            row.icon = validate_icon(body["icon"])
        except TaskStatusError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return {"status": _dict(row)}


@router.delete("/{status_key}", status_code=204)
def archive_task_status(status_key: str, request: Request, db: Session = Depends(get_db)):
    _user, membership, workspace_id = _context(request, db)
    _manager(membership)
    workspace = db.query(Workspace).filter_by(id=workspace_id).with_for_update().first()
    if workspace is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    ensure_workspace_statuses(db, workspace_id)
    row = db.query(TaskStatusCatalog).filter_by(
        workspace_id=workspace_id, status_key=status_key, archived_at=None,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="任务状态不存在")
    if row.is_system:
        raise HTTPException(status_code=400, detail="系统状态不可归档")
    if db.query(WorkItem.id).filter_by(workspace_id=workspace_id, status=status_key).first():
        raise HTTPException(status_code=409, detail="该状态仍有任务使用，需先移走任务")
    row.archived_at = utcnow()
    db.commit()
    return Response(status_code=204)

