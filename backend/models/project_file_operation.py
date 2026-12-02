"""Persistent, caller-authorized project file creation handled by a bound executor."""
from time_utils import utcnow
import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class ProjectFileOperation(Base):
    __tablename__ = "project_file_operations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_message_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    resource_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("project_resources.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    requester_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    executor_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    relative_path: Mapped[str] = mapped_column(String(512), nullable=False)
    content_encrypted: Mapped[str] = mapped_column(LONGTEXT, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_token_digest: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    lease_expires_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    result_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "source_message_id": self.source_message_id,
            "project_id": self.project_id, "resource_id": self.resource_id,
            "requester_id": self.requester_id, "relative_path": self.relative_path,
            "status": self.status, "attempts": self.attempts,
            "result": self.result_json, "error": self.error,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }
