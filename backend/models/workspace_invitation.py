"""Pending and completed email invitations to join a workspace."""
from time_utils import utcnow

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class WorkspaceInvitation(Base):
    __tablename__ = "workspace_invitations"
    __table_args__ = (UniqueConstraint(
        "workspace_id", "pending_email", name="ux_workspace_invitations_pending_email"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    inviter_id: Mapped[str] = mapped_column(String(64), nullable=False)
    invitee_email: Mapped[str] = mapped_column(String(320), nullable=False)
    invitee_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="member")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    pending_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[object] = mapped_column(DateTime, default=utcnow, nullable=False)
    expires_at: Mapped[object] = mapped_column(DateTime, nullable=False)
