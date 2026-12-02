"""Deployment-level task identifier settings (one workspace per deployment)."""
import datetime

from time_utils import utcnow

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class TaskIdentifierConfig(Base):
    __tablename__ = "task_identifier_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prefix: Mapped[str] = mapped_column(String(10), nullable=False, default="TASK", server_default="TASK")
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system", server_default="system")
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

