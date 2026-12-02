"""Append-only human-confirmed labels for conversation-derived training samples."""
from time_utils import utcnow

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class FinetuneTrainingLabel(Base):
    __tablename__ = "finetune_training_labels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    domain_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    source_message_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    intent_label: Mapped[str] = mapped_column(String(48), nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow, nullable=False)
