"""Append-only, owner-granted permission to use a conversation or memory for training."""
import datetime
from time_utils import utcnow
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class FinetuneSourceConsent(Base):
    __tablename__ = "finetune_source_consents"
    __table_args__ = (
        Index("ix_finetune_source_consent_lookup",
              "owner_id", "domain_id", "source_type", "source_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    domain_id: Mapped[int] = mapped_column(Integer, ForeignKey("domains.id", ondelete="CASCADE"),
                                            nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_id: Mapped[int] = mapped_column(Integer, nullable=False)
    allowed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
