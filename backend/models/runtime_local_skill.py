"""Durable requests for discovery/import of skills on a runtime host."""
import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class RuntimeLocalSkillRequest(Base):
    __tablename__ = "runtime_local_skill_requests"
    __table_args__ = (
        Index("ix_runtime_local_skill_runtime_status", "runtime_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    runtime_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("runtime_registry.id", ondelete="CASCADE"), nullable=False, index=True)
    requester_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # discover | import
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    skill_key: Mapped[str] = mapped_column(String(255), default="")
    requested_name: Mapped[str] = mapped_column(String(128), default="")
    action: Mapped[str] = mapped_column(String(16), default="create")
    target_tool_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str] = mapped_column(String(500), default="")
    tool_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    run_started_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
