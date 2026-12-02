"""Durable self-host instance telemetry identity and pending delivery state."""
import datetime

from sqlalchemy import Date, DateTime, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class InstanceTelemetryState(Base):
    __tablename__ = "instance_telemetry_state"

    singleton: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    instance_id: Mapped[str] = mapped_column(String(36), nullable=False)
    last_successful_day: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    pending_day: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    pending_body: Mapped[bytes | None] = mapped_column(LargeBinary(16384), nullable=True)
    next_attempt_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow,
                                                            onupdate=utcnow)
