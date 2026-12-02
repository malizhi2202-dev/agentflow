"""Durable cleanup intents for files cloned during comment-source capture."""
import datetime

from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class SourceContextObjectIntent(Base):
    __tablename__ = "work_item_source_context_object_intents"
    __table_args__ = (
        UniqueConstraint("workspace_id", "attachment_id",
                         name="ux_source_context_object_intent_attachment"),
        Index("ix_source_context_object_intents_due", "status", "not_before", "id"),
        Index("ix_source_context_object_intents_lease", "status", "lease_expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # No foreign keys: the child row may have rolled back, but this intent must
    # survive so its already-written local file can still be reclaimed.
    workspace_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    work_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    attachment_id: Mapped[str] = mapped_column(String(36), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    not_before: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    lease_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
