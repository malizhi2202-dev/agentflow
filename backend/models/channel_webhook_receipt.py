"""Durable, payload-free deduplication receipts for channel webhook events."""
from time_utils import utcnow
import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class CallbackReceiptClaimLost(RuntimeError):
    """A stale callback worker lost the receipt's fenced admission claim."""


class ChannelWebhookReceipt(Base):
    __tablename__ = "channel_callback_receipts"
    __table_args__ = (
        UniqueConstraint("channel_config_id", "event_fingerprint",
                         name="ux_channel_callback_receipt_config_event"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    channel_config_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("channel_configs.id", ondelete="CASCADE"), nullable=False,
    )
    # Only the provider event id hash is stored. Never retain the webhook body.
    event_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="processing", index=True)
    # New receipts are reclaimable only while they have no ChatRun admission.
    # Null legacy claims remain fail-closed because old rows cannot prove whether
    # a message or Agent run was already persisted before a crash.
    owner_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.current_timestamp(), nullable=False,
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow,
        server_default=func.current_timestamp(), nullable=False,
    )
