"""Owner-private input recovered after an asynchronously stopped chat run."""
import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class ChatDraftRestore(Base):
    __tablename__ = "chat_draft_restores"
    __table_args__ = (
        UniqueConstraint("chat_run_id", name="ux_chat_draft_restore_run"),
        Index("ix_chat_draft_restore_owner_conversation_created",
              "owner_id", "conversation_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    conversation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False,
    )
    chat_run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("chat_runs.id", ondelete="CASCADE"), nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow,
    )
