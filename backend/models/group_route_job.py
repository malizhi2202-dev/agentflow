"""Durable one-message routing decision, separate from executable GroupRequest."""
import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class GroupRouteJob(Base):
    __tablename__ = 'group_route_jobs'
    __table_args__ = (
        UniqueConstraint('conversation_id', 'source_message_id', name='ux_group_route_jobs_source'),
        ForeignKeyConstraint(['conversation_id', 'source_message_id', 'requester_user_id', 'source_role'],
            ['messages.conversation_id', 'messages.id', 'messages.sender_user_id', 'messages.role'],
            name='fk_group_route_jobs_source_author', ondelete='RESTRICT'),
        Index('ix_group_route_jobs_claim', 'status', 'id'),
        CheckConstraint("source_role='user' AND max_route_tokens BETWEEN 0 AND 1024 AND attempts>=0 AND "
                        "((routing_agent_id IS NULL AND max_route_tokens=0) OR "
                        "(routing_agent_id IS NOT NULL AND max_route_tokens>=1))",
                        name='ck_group_route_jobs_identity'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id', ondelete='RESTRICT'), nullable=False)
    source_message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    requester_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_role: Mapped[str] = mapped_column(String(16), nullable=False, default='user', server_default='user')
    source_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    routing_agent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_route_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default='queued')
    decision_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow)
