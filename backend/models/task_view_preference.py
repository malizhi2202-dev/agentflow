"""Per-user, per-workspace task view-bar presentation preferences."""
import datetime
import json

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class TaskViewPreference(Base):
    __tablename__ = "task_view_preferences"

    workspace_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    scope_type: Mapped[str] = mapped_column(String(16), primary_key=True)
    scope_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    prefs_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "scope_type": self.scope_type,
            "scope_id": self.scope_id,
            "prefs": json.loads(self.prefs_json),
            "updated_at": self.updated_at.isoformat() if self.updated_at else "",
        }
