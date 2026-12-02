"""Authenticated, per-install daily activity records for the web client."""
import datetime

from sqlalchemy import Date, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class ClientUsageDaily(Base):
    __tablename__ = "client_usage_daily"
    __table_args__ = (
        UniqueConstraint("user_id", "client_type", "install_id", "activity_date",
                         name="uq_client_usage_user_client_install_day"),
        Index("ix_client_usage_activity_date", "activity_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    client_type: Mapped[str] = mapped_column(String(16), nullable=False, default="web")
    install_id: Mapped[str] = mapped_column(String(36), nullable=False)
    activity_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    first_active_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    last_active_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
