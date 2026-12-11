"""需求解析规格与一键任务派发持久化模型（Wave 2 · 工作台闭环）."""
import datetime
import json

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class RequirementSpec(Base):
    __tablename__ = "requirement_specs"
    __table_args__ = (
        Index("ix_requirement_specs_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    team_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    creator_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    raw_input: Mapped[str] = mapped_column(Text, nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    subtasks_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", index=True)
    root_work_item_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    dispatched_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        try:
            subtasks = json.loads(self.subtasks_json or "[]")
            if not isinstance(subtasks, list):
                subtasks = []
        except (TypeError, ValueError):
            subtasks = []
        return {
            "id": self.id,
            "workspace_id": self.workspace_id,
            "project_id": self.project_id,
            "team_id": self.team_id,
            "creator_id": self.creator_id,
            "title": self.title,
            "raw_input": self.raw_input,
            "summary": self.summary,
            "subtasks": subtasks,
            "status": self.status,
            "root_work_item_id": self.root_work_item_id,
            "dispatched_at": self.dispatched_at.isoformat() if self.dispatched_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
