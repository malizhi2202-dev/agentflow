"""Code repositories and other execution resources attached to a project."""
from time_utils import utcnow
import datetime

import hashlib
import json

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class ProjectResource(Base):
    __tablename__ = "project_resources"
    __table_args__ = (UniqueConstraint(
        "project_id", "type", "identity_key", name="uq_project_resources_project_type_identity"
    ), Index("ux_project_resources_project_type_executor", "project_id", "type",
             "executor_id", unique=True),
        Index("ix_project_resources_project_position", "project_id", "position", "id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False, default="github_repo")
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    ref: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    identity_key: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    default_branch_hint: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    executor_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    execution_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="in_place")
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self, *, include_local_path: bool = False) -> dict:
        is_local_directory = self.type == "local_directory"
        return {
            "id": self.id, "project_id": self.project_id, "type": self.type,
            "url": self.url if not is_local_directory or include_local_path else "",
            "path_configured": bool(self.url) if is_local_directory else None,
            "executor_id": self.executor_id, "execution_mode": self.execution_mode,
            "ref": self.ref, "default_branch_hint": self.default_branch_hint,
            "label": self.label, "position": self.position,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def _identity_key(project_id: int, resource_type: str, url: str, ref: str) -> str:
    identity = json.dumps([project_id, resource_type, url, ref], ensure_ascii=False,
                          separators=(",", ":"))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


@event.listens_for(ProjectResource, "before_insert")
@event.listens_for(ProjectResource, "before_update")
def _sync_identity_key(_mapper, _connection, target: ProjectResource) -> None:
    target.identity_key = _identity_key(
        target.project_id, target.type, target.url, target.ref,
    )
