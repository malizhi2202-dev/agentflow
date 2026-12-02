"""Replayable events; group authorization uses membership, never owner_id."""
from time_utils import utcnow
import datetime
from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from models import Base


class ChatEvent(Base):
    __tablename__ = "chat_events"
    __table_args__ = (
        Index("ix_chat_events_conversation_id_id", "conversation_id", "id"),
        Index("ix_chat_events_owner_id_id", "owner_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False,
    )
    # Legacy storage compatibility for groups; not their access-control key.
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
