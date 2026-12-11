"""Durable progress for the opt-in direct-chat memory extractor."""
import datetime
from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from models import Base

class L0Checkpoint(Base):
    __tablename__ = "l0_extraction_checkpoints"
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True)
    last_message_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_message_offset: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_attempt_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    next_attempt_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
