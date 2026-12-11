"""Declared dependencies/effects, separate from evidence and business memory."""
from sqlalchemy import ForeignKey, Integer, JSON
from sqlalchemy.orm import Mapped, mapped_column
from models import Base


class TaskExecutionPolicy(Base):
    __tablename__ = 'task_execution_policies'
    work_item_id: Mapped[int] = mapped_column(Integer, ForeignKey('work_items.id', ondelete='CASCADE'), primary_key=True)
    dependencies_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    effects_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
