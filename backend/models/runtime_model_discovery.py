"""Durable on-demand runtime model requests and last known good catalogs."""
import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class RuntimeModelRequest(Base):
    __tablename__ = "runtime_model_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    runtime_id: Mapped[int] = mapped_column(Integer, ForeignKey("runtime_registry.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True, default="pending")
    models_json: Mapped[str] = mapped_column(Text, default="[]")
    unavailable_models_json: Mapped[str] = mapped_column(Text, default="[]")
    supported: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    run_started_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)


class RuntimeModelCatalog(Base):
    __tablename__ = "runtime_model_catalogs"

    runtime_id: Mapped[int] = mapped_column(Integer, ForeignKey("runtime_registry.id", ondelete="CASCADE"), primary_key=True)
    models_json: Mapped[str] = mapped_column(Text, default="[]")
    unavailable_models_json: Mapped[str] = mapped_column(Text, default="[]")
    supported: Mapped[bool] = mapped_column(Boolean, default=True)
    stored_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
