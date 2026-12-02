"""Explicit task-only group collaboration scope."""
from sqlalchemy import Integer, String, JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from models import Base

class TaskGroupBinding(Base):
    __tablename__ = 'task_group_bindings'
    task_id: Mapped[int] = mapped_column(Integer, ForeignKey('work_items.id', ondelete='CASCADE'), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False, index=True)
    grantor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    creator_id: Mapped[str] = mapped_column(String(64), nullable=False)
    members_json: Mapped[list] = mapped_column(JSON, nullable=False)
