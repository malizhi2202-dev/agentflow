"""Durable update requests for one registered local runtime."""
import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class RuntimeUpdateRequest(Base):
    __tablename__ = "runtime_update_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    runtime_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("runtime_registry.id", ondelete="CASCADE"), index=True)
    initiator_id: Mapped[str] = mapped_column(String(64), index=True)
    target_version: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), index=True, default="pending")
    output: Mapped[str] = mapped_column(String(4000), default="")
    error: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    run_started_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
