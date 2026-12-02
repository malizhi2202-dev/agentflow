"""Workspace quick actions which can be invoked from task context."""
import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class QuickAction(Base):
    __tablename__ = "quick_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    target_agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False, index=True,
    )
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    usage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workspace_id": self.workspace_id,
            "created_by": self.created_by,
            "name": self.name,
            "prompt": self.prompt,
            "target_agent_id": self.target_agent_id,
            "visibility": self.visibility,
            "archived": bool(self.archived),
            "usage_count": int(self.usage_count or 0),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
