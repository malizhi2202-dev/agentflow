"""对话会话 ORM 模型 — Agent × 用户 × 渠道的对话."""
from time_utils import utcnow
import datetime
from sqlalchemy import (String, Integer, DateTime, Boolean, ForeignKey, ForeignKeyConstraint, CheckConstraint,
                        UniqueConstraint, Index, func)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.mysql import DATETIME
from models import Base


class Conversation(Base):
    """一个 Agent 与一个用户在一个渠道下的对话会话."""
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint("kind='group' OR (kind='direct' AND agent_id IS NOT NULL)",
                        name="ck_conversations_kind_agent"),
        UniqueConstraint(
            "agent_id", "owner_id", "channel_type", "channel_conversation_id",
            name="ux_conversations_channel_identity",
        ),
        ForeignKeyConstraint(
            ["project_id", "workspace_id"], ["projects.id", "projects.workspace_id"],
            name="fk_conversations_project_workspace", ondelete="RESTRICT",
        ),
        Index("ix_conversations_owner_workspace_pinned_updated",
              "owner_id", "workspace_id", "pinned_at", "updated_at"),
        Index("ix_conversations_owner_workspace_read", "owner_id", "workspace_id", "last_read_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="direct", server_default="direct")
    agent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("agents.id"), nullable=True, index=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False, default=1, server_default="1", index=True,
    )
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    decision_model_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0",
    )
    channel_type: Mapped[str] = mapped_column(String(32), nullable=False, default="web")
    channel_conversation_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    title: Mapped[str] = mapped_column(String(256), default="新对话")
    archived_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    pinned_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    last_read_at: Mapped[datetime.datetime] = mapped_column(
        DATETIME(fsp=6), nullable=False, default=utcnow,
        server_default=func.utc_timestamp(6),
    )
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "agent_id": self.agent_id, "owner_id": self.owner_id,
            "kind": self.kind,
            "project_id": self.project_id,
            "decision_model_enabled": bool(self.decision_model_enabled),
            "workspace_id": self.workspace_id,
            "channel_type": self.channel_type,
            "channel_conversation_id": self.channel_conversation_id,
            "title": self.title,
            "archived_at": self.archived_at.isoformat() if self.archived_at else None,
            "pinned_at": self.pinned_at.isoformat() if self.pinned_at else None,
            "pinned": self.pinned_at is not None,
            "last_read_at": self.last_read_at.isoformat() if self.last_read_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
