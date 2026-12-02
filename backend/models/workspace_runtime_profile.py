"""Workspace-owned launch profiles for externally installed runtimes."""
from time_utils import utcnow

import datetime
import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class WorkspaceRuntimeProfile(Base):
    __tablename__ = "workspace_runtime_profiles"
    __table_args__ = (UniqueConstraint("workspace_id", "display_name",
                                       name="ux_workspace_runtime_profile_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    protocol_family: Mapped[str] = mapped_column(String(32), nullable=False)
    runtime_type: Mapped[str] = mapped_column(String(32), nullable=False)
    command_name: Mapped[str] = mapped_column(String(256), nullable=False)
    fixed_args: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="workspace")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id, "workspace_id": self.workspace_id,
            "display_name": self.display_name, "protocol_family": self.protocol_family,
            "runtime_type": self.runtime_type, "command_name": self.command_name,
            "fixed_args": self.fixed_args or [], "description": self.description or "",
            "visibility": "workspace", "created_by": self.created_by,
            "enabled": bool(self.enabled),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
