"""UTC timestamps in the project's existing naive-UTC database convention."""
from datetime import datetime, timezone


def utcnow() -> datetime:
    """Return current UTC as a naive datetime for SQLAlchemy DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
