"""Shared deployment-level task identifier prefix contract."""
from sqlalchemy.orm import Session

DEFAULT_TASK_IDENTIFIER_PREFIX = "TASK"


def lock_task_identifier_config(db: Session):
    """Lock config while a task is created so prefix changes cannot miss it."""
    from models.task_identifier_config import TaskIdentifierConfig

    row = (db.query(TaskIdentifierConfig).filter_by(id=1)
           .with_for_update(read=True).first())
    if row is None:
        row = TaskIdentifierConfig(id=1, prefix=DEFAULT_TASK_IDENTIFIER_PREFIX)
        db.add(row)
        db.flush()
    return row


def validate_task_identifier_prefix(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("prefix 必须是 1–10 位英文字母或数字")
    normalized = value.strip().upper()
    if not 1 <= len(normalized) <= 10 or not normalized.isascii() or not normalized.isalnum():
        raise ValueError("prefix 必须是 1–10 位英文字母或数字")
    return normalized
