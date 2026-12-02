"""Durable, at-most-once delivery state for replies to channel callbacks."""
from time_utils import utcnow
import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class ChannelOutboundDelivery(Base):
    __tablename__ = "channel_outbound_deliveries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("chat_runs.id", ondelete="CASCADE"), nullable=False, unique=True,
    )
    receipt_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("channel_callback_receipts.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    channel_config_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("channel_configs.id", ondelete="SET NULL"), nullable=True,
    )
    conversation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False,
    )
    agent_message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False,
    )
    channel_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_ciphertext: Mapped[str] = mapped_column(Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=False)
    route_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="waiting_for_run", index=True)
    owner_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    channel_message_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.current_timestamp(), nullable=False,
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow,
        server_default=func.current_timestamp(), nullable=False,
    )
