"""Workspace scoped notification preference rules."""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.dialects.mysql import insert as mysql_insert

from models.notification_preference import NotificationPreference
from time_utils import utcnow


GROUPS = frozenset({
    "assignments", "status_changes", "comments", "mentions", "updates",
    "agent_activity", "system_notifications",
})
VALUES = frozenset({"all", "muted"})
EVENT_GROUPS = {
    "assigned": "assignments", "unassigned": "assignments",
    "status": "status_changes", "comment": "comments", "mentioned": "mentions",
    "priority": "updates", "date": "updates",
    "task_failed": "agent_activity", "run_failed": "agent_activity",
    "human_wait": "system_notifications",
}


class PreferenceError(ValueError):
    pass


def validate_preferences(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise PreferenceError("preferences must be an object")
    out: dict[str, str] = {}
    for group, setting in value.items():
        if group not in GROUPS:
            raise PreferenceError(f"invalid preference group: {group}")
        if not isinstance(setting, str) or setting not in VALUES:
            raise PreferenceError(f"invalid preference value for {group}")
        out[group] = setting
    return out


def read(db, workspace_id: int, user_id: str) -> dict[str, str]:
    row = db.query(NotificationPreference).filter_by(
        workspace_id=workspace_id, user_id=user_id).first()
    return dict(row.preferences or {}) if row else {}


def replace(db, workspace_id: int, user_id: str, preferences: object) -> dict[str, str]:
    value = validate_preferences(preferences)
    stmt = mysql_insert(NotificationPreference).values(
        workspace_id=workspace_id, user_id=user_id, preferences=value, updated_at=utcnow())
    db.execute(stmt.on_duplicate_key_update(
        preferences=stmt.inserted.preferences, updated_at=utcnow()))
    db.commit()
    return read(db, workspace_id, user_id)


def patch(db, workspace_id: int, user_id: str, preferences: object) -> dict[str, str]:
    value = validate_preferences(preferences)
    stmt = mysql_insert(NotificationPreference).values(
        workspace_id=workspace_id, user_id=user_id, preferences=value, updated_at=utcnow())
    db.execute(stmt.on_duplicate_key_update(
        preferences=func.JSON_MERGE_PATCH(NotificationPreference.preferences,
                                          stmt.inserted.preferences),
        updated_at=utcnow()))
    db.commit()
    return read(db, workspace_id, user_id)


def muted_users(db, workspace_id: int, user_ids, group: str | None) -> set[str]:
    if not group or not user_ids:
        return set()
    rows = db.query(NotificationPreference.user_id, NotificationPreference.preferences).filter(
        NotificationPreference.workspace_id == workspace_id,
        NotificationPreference.user_id.in_(list(user_ids)),
    ).all()
    return {user_id for user_id, preferences in rows
            if (preferences or {}).get(group) == "muted"}
