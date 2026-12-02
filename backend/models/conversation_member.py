"""持久群成员与逐人阅读状态；不改变旧私聊的 owner 边界。"""
import datetime

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class ConversationMember(Base):
    __tablename__ = "conversation_members"
    __table_args__ = (
        UniqueConstraint("conversation_id", "id", name="ux_conversation_members_conversation_id"),
        UniqueConstraint("conversation_id", "user_id", name="ux_conversation_members_user"),
        UniqueConstraint("conversation_id", "agent_id", name="ux_conversation_members_agent"),
        CheckConstraint(
            "(member_kind = 'user' AND user_id IS NOT NULL AND agent_id IS NULL) OR "
            "(member_kind = 'agent' AND agent_id IS NOT NULL AND user_id IS NULL)",
            name="ck_conversation_members_identity",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False)
    member_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("agents.id", ondelete="RESTRICT"), nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="member", server_default="member")
    membership_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    joined_at: Mapped[datetime.datetime] = mapped_column(
        DATETIME(fsp=6), nullable=False, default=utcnow, server_default=text("CURRENT_TIMESTAMP(6)"))
    left_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)


class ConversationMemberState(Base):
    __tablename__ = "conversation_member_states"
    __table_args__ = (
        UniqueConstraint("conversation_id", "user_id", name="ux_conversation_member_states_user"),
        ForeignKeyConstraint(
            ["conversation_id", "user_id"], ["conversation_members.conversation_id", "conversation_members.user_id"],
            name="fk_conversation_member_states_member", ondelete="RESTRICT"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    last_read_message_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    pinned_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    muted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    archived_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
