"""Workspace-owned task status catalog, including immutable built-in keys."""
from time_utils import utcnow

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class TaskStatusCatalog(Base):
    __tablename__ = "task_status_catalog"
    __table_args__ = (
        UniqueConstraint("workspace_id", "status_key", name="ux_task_status_workspace_key"),
        Index("ix_task_status_workspace_order", "workspace_id", "archived_at", "position"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE",
                             name="fk_task_status_catalog_workspace"), nullable=False,
    )
    status_key: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(String(256), nullable=False, default="", server_default="")
    color: Mapped[str] = mapped_column(String(16), nullable=False, default="#64748b", server_default="#64748b")
    icon: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    archived_at: Mapped[object | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[object] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[object] = mapped_column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

