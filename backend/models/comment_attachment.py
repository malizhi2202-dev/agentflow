"""Task-comment upload metadata; comment_id stays null until a comment is committed."""
import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class WorkItemCommentAttachment(Base):
    __tablename__ = "work_item_comment_attachments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["work_item_id", "workspace_id"],
            ["work_items.id", "work_items.workspace_id"],
            name="fk_comment_attachments_work_item_workspace", ondelete="CASCADE",
        ),
        Index("ix_comment_attachments_task_created", "work_item_id", "created_at", "id"),
        Index("ix_comment_attachments_comment", "comment_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    comment_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("work_item_comments.id", ondelete="SET NULL"), nullable=True, index=True,
    )
    uploader_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(255), nullable=False, default="application/octet-stream")
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
