"""Workspace scoped task status catalog and lifecycle projection."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from models.collab import TASK_STATUSES
from models.task_status import TaskStatusCatalog

BUILTIN_STATUSES = (
    ("backlog", "Backlog", "unstarted"),
    ("todo", "Todo", "unstarted"),
    ("in_progress", "In Progress", "started"),
    ("in_review", "In Review", "started"),
    ("blocked", "Blocked", "started"),
    ("done", "Done", "done"),
    ("cancelled", "Cancelled", "closed"),
)
STATUS_CATEGORIES = ("unstarted", "started", "done", "closed")
_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,31}$")
_COLOR_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")
STATUS_ICONS = {"", "dotted", "circle", "half", "three_quarters", "check", "slash", "cross"}


class TaskStatusError(ValueError):
    pass


def ensure_workspace_statuses(db: Session, workspace_id: int) -> bool:
    """Idempotently seed the immutable seven built-in keys for one workspace."""
    existing = {row[0] for row in db.query(TaskStatusCatalog.status_key).filter_by(
        workspace_id=workspace_id).all()}
    added = False
    for position, (key, name, category) in enumerate(BUILTIN_STATUSES):
        if key not in existing:
            db.add(TaskStatusCatalog(
                workspace_id=workspace_id, status_key=key, name=name, category=category,
                is_system=True, position=position,
            ))
            added = True
    if added:
        db.flush()
    return added


def active_status(db: Session, workspace_id: int, key: str) -> TaskStatusCatalog | None:
    ensure_workspace_statuses(db, workspace_id)
    return db.query(TaskStatusCatalog).filter_by(
        workspace_id=workspace_id, status_key=key, archived_at=None,
    ).first()


def require_active_status(db: Session, workspace_id: int, key: str, *, lock_workspace: bool = False) -> TaskStatusCatalog:
    if not isinstance(key, str) or not key.strip():
        raise TaskStatusError("任务状态无效")
    if lock_workspace:
        from models.workspace import Workspace
        if db.query(Workspace.id).filter_by(id=workspace_id).with_for_update().first() is None:
            raise TaskStatusError("工作区不存在")
    row = active_status(db, workspace_id, key.strip())
    if row is None:
        raise TaskStatusError("任务状态无效")
    return row


def active_keys(db: Session, workspace_id: int) -> list[str]:
    ensure_workspace_statuses(db, workspace_id)
    return [row[0] for row in db.query(TaskStatusCatalog.status_key).filter_by(
        workspace_id=workspace_id, archived_at=None,
    ).order_by(TaskStatusCatalog.position, TaskStatusCatalog.id).all()]


def validate_custom_key(key: object) -> str:
    if not isinstance(key, str):
        raise TaskStatusError("状态 key 必须是字符串")
    value = key.strip().lower()
    if not _KEY_RE.fullmatch(value):
        raise TaskStatusError("状态 key 只能含 1-32 位小写字母、数字和下划线")
    if value in TASK_STATUSES or value in STATUS_CATEGORIES:
        raise TaskStatusError("该状态 key 为系统保留值")
    return value


def derive_custom_key(name: str, category: str, taken: set[str]) -> str:
    """Derive a stable, unique ASCII key from a status name like Mutica does."""
    slug_parts: list[str] = []
    underscore = False
    for char in name.strip().lower():
        if "a" <= char <= "z" or "0" <= char <= "9":
            slug_parts.append(char)
            underscore = False
        elif slug_parts and not underscore:
            slug_parts.append("_")
            underscore = True
    base = "".join(slug_parts).strip("_")[:32].strip("_")
    if base and (base in TASK_STATUSES or base in STATUS_CATEGORIES):
        raise TaskStatusError("状态名称生成了系统保留 key，请修改名称或显式填写 key")
    if not base:
        base = category
    # Include archived keys: they remain owned by their old status row.
    limit = len(taken) + len(TASK_STATUSES) + len(STATUS_CATEGORIES) + 2
    for ordinal in range(1, limit + 1):
        suffix = "" if ordinal == 1 else f"_{ordinal}"
        candidate = f"{base[:32 - len(suffix)]}{suffix}"
        if candidate not in taken and candidate not in TASK_STATUSES and candidate not in STATUS_CATEGORIES:
            return validate_custom_key(candidate)
    raise TaskStatusError("无法为状态名称生成唯一 key")


def validate_category(value: object) -> str:
    category = str(value or "").strip()
    if category not in STATUS_CATEGORIES:
        raise TaskStatusError("状态分类无效")
    return category


def validate_color(value: object) -> str:
    if value is None:
        color = "#64748b"
    elif isinstance(value, str):
        color = value.strip()
    else:
        raise TaskStatusError("颜色必须是 #RRGGBB 格式")
    if not _COLOR_RE.fullmatch(color):
        raise TaskStatusError("颜色必须是 #RRGGBB 格式")
    return (color if color.startswith("#") else f"#{color}").lower()


def validate_icon(value: object) -> str | None:
    icon = "" if value is None else value
    if not isinstance(icon, str) or icon not in STATUS_ICONS:
        raise TaskStatusError("状态图标无效")
    return icon or None


def effective_status(db: Session, workspace_id: int, key: str) -> str:
    """Project custom terminal categories onto existing terminal behavior only."""
    return effective_status_map(db, workspace_id, (key,)).get(key, key)


def effective_status_map(db: Session, workspace_id: int, keys) -> dict[str, str]:
    """Resolve several keys with one catalog read; unknown keys gain no behavior."""
    unique = {str(key) for key in keys}
    result = {key: key for key in unique}
    custom = unique - set(TASK_STATUSES)
    if not custom:
        return result
    rows = db.query(TaskStatusCatalog.status_key, TaskStatusCatalog.category).filter(
        TaskStatusCatalog.workspace_id == workspace_id,
        TaskStatusCatalog.status_key.in_(custom),
        TaskStatusCatalog.archived_at.is_(None),
    ).all()
    for key, category in rows:
        if category == "done":
            result[key] = "done"
        elif category == "closed":
            result[key] = "cancelled"
    return result


def terminal_status_keys(db: Session, workspace_id: int) -> tuple[str, ...]:
    ensure_workspace_statuses(db, workspace_id)
    rows = db.query(TaskStatusCatalog.status_key).filter(
        TaskStatusCatalog.workspace_id == workspace_id,
        TaskStatusCatalog.archived_at.is_(None),
        TaskStatusCatalog.category.in_(("done", "closed")),
    ).all()
    return tuple(row[0] for row in rows)
