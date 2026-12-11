"""Durable automatic-memory progress, separate from business execution status."""
import datetime
from sqlalchemy import Integer, String, ForeignKey, JSON
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from models import Base


class MemoryRunCheckpoint(Base):
    __tablename__ = 'memory_run_checkpoints'
    run_id: Mapped[int] = mapped_column(Integer, ForeignKey('work_item_runs.id', ondelete='CASCADE'), primary_key=True)
    next_offset: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='pending')
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_attempt_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    next_attempt_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)


class MaterializationCursor(Base):
    __tablename__ = 'materialization_cursors'
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    position_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class MemoryLineage(Base):
    __tablename__ = 'memory_lineage'
    child_id: Mapped[int] = mapped_column(Integer, ForeignKey('memories.id', ondelete='CASCADE'), primary_key=True)
    parent_id: Mapped[int] = mapped_column(Integer, ForeignKey('memories.id', ondelete='RESTRICT'), primary_key=True)
