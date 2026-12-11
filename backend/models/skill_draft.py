"""Reviewable public-document skill candidates, separate from consumable tools."""
from sqlalchemy import Integer, String, Text, JSON, UniqueConstraint, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from models import Base

class SkillDraft(Base):
    __tablename__ = 'skill_drafts'
    __table_args__ = (UniqueConstraint('document_id', 'source_version', name='uq_skill_draft_source_version'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(Integer, index=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    source_version: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), default='pending')
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default='')
    tool_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_offset: Mapped[int] = mapped_column(Integer, default=0)
    progress_json: Mapped[dict] = mapped_column(JSON, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_at: Mapped[object | None] = mapped_column(DateTime, nullable=True)
    next_attempt_at: Mapped[object | None] = mapped_column(DateTime, nullable=True)
    confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    def to_dict(self):
        return {k: getattr(self, k) for k in ('id','document_id','owner_id','source_version','status','content','error','tool_id','confirmed_by')}


