"""消息 ORM 模型 — 单条对话消息."""
from time_utils import utcnow
import datetime
from sqlalchemy import Boolean, String, Integer, Text, ForeignKey, ForeignKeyConstraint, CheckConstraint, UniqueConstraint, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.mysql import DATETIME
from models import Base

ROLES = ["user", "agent", "system"]
MSG_STATUSES = ["pending", "processing", "done", "error", "cancelled", "stopped"]


class Message(Base):
    """对话中的单条消息记录."""
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "id", "sender_user_id", "role", name="ux_messages_group_source_author"),
        Index("ix_messages_conversation_role_created", "conversation_id", "role", "created_at"),
        UniqueConstraint("conversation_id", "id", name="ux_messages_conversation_id"),
        UniqueConstraint("conversation_id", "sender_user_id", "client_message_id",
                         name="ux_messages_client_identity"),
        Index("ix_messages_conversation_reply", "conversation_id", "reply_to_message_id"),
        ForeignKeyConstraint(
            ["conversation_id", "reply_to_message_id"], ["messages.conversation_id", "messages.id"],
            name="fk_messages_reply_same_conversation", ondelete="RESTRICT"),
        CheckConstraint(
            "client_message_id IS NULL OR (sender_user_id IS NOT NULL AND LENGTH(sender_user_id) > 0 AND "
            "role = 'user' AND LENGTH(client_message_id) > 0)", name="ck_messages_client_sender"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey("conversations.id"), nullable=False, index=True)
    # Agent that authored this turn; null for user/system and legacy rows.
    agent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("agents.id"), nullable=True, index=True)
    # 旧渠道消息可能无法确定平台发送人，保持空值，不能猜作会话 owner。
    sender_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reply_to_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    client_message_id: Mapped[str | None] = mapped_column(String(128, collation="utf8mb4_bin"), nullable=True)
    mention_all: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    group_policy_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    group_policy_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="done")
    channel_message_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    tool_calls_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    decision_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    quick_actions_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "conversation_id": self.conversation_id,
            "agent_id": self.agent_id,
            "sender_user_id": self.sender_user_id,
            "reply_to_message_id": self.reply_to_message_id,
            "client_message_id": self.client_message_id,
            "mention_all": bool(self.mention_all),
            "group_policy_mode": self.group_policy_mode,
            "group_policy_revision": self.group_policy_revision,
            "role": self.role, "content": self.content,
            "status": self.status,
            "channel_message_id": self.channel_message_id,
            "tool_calls": self.tool_calls_json or [],
            "decision": self.decision_json,
            "quick_actions": self.quick_actions_json or [],
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
