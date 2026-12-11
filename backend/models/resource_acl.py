"""四主体统一权限授权模型（用户 / 项目 / 团队 / Agent · REQUIREMENTS.md §6.4）."""
import datetime

from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow

ACL_RESOURCE_TYPES = frozenset({"knowledge_source", "memory_space", "memory"})
ACL_SUBJECT_TYPES = frozenset({"user", "project", "team", "agent"})
ACL_PERMISSIONS = frozenset({"read", "mount", "manage"})


class ResourceAclGrant(Base):
    __tablename__ = "resource_acl_grants"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "resource_type", "resource_id", "subject_type", "subject_id",
            name="ux_resource_acl_grant_identity",
        ),
        Index("ix_resource_acl_resource", "workspace_id", "resource_type", "resource_id"),
        Index("ix_resource_acl_subject", "workspace_id", "subject_type", "subject_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[int] = mapped_column(Integer, nullable=False)
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False)
    permission: Mapped[str] = mapped_column(String(16), nullable=False, default="read")
    granted_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workspace_id": self.workspace_id,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "subject_type": self.subject_type,
            "subject_id": self.subject_id,
            "permission": self.permission,
            "granted_by": self.granted_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
