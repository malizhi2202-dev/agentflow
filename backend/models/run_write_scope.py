from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from models import Base


class RunWriteScope(Base):
    __tablename__ = 'run_write_scopes'
    run_id: Mapped[str] = mapped_column(String(128), ForeignKey('work_item_runs.run_id', ondelete='CASCADE'), primary_key=True)
    subdirectory: Mapped[str] = mapped_column(String(512), nullable=False)
