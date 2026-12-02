"""Immutable source snapshot captured when a child task comes from a comment."""
import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class WorkItemSourceContext(Base):
    __tablename__ = "work_item_source_contexts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["child_work_item_id", "workspace_id"],
            ["work_items.id", "work_items.workspace_id"],
            name="fk_work_item_source_context_child_workspace", ondelete="CASCADE",
        ),
        UniqueConstraint("child_work_item_id", name="ux_work_item_source_context_child"),
        UniqueConstraint("request_key", name="ux_work_item_source_context_request_key"),
        Index("ix_work_item_source_context_source", "workspace_id", "source_work_item_id"),
        Index("ix_work_item_source_context_requester", "workspace_id", "requester_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False,
    )
    source_work_item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    source_comment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    child_work_item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    requester_id: Mapped[str] = mapped_column(String(64), nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT(), "mysql"), nullable=False)
    attachment_copies_json: Mapped[str | None] = mapped_column(
        Text().with_variant(LONGTEXT(), "mysql"), nullable=True,
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="attached", server_default="attached")
    request_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

