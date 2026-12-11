from sqlalchemy import ForeignKey, String, Integer, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from models import Base
from time_utils import utcnow


class ExecutionProgressOutbox(Base):
    __tablename__ = 'execution_progress_outbox'
    run_id: Mapped[str] = mapped_column(String(128), ForeignKey('work_item_runs.run_id', ondelete='CASCADE'), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[object] = mapped_column(DateTime, default=utcnow)
