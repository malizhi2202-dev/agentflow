"""Versioned group dispatch settings and explicit, group-local routing rules."""
from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.mysql import DATETIME
from models import Base
from time_utils import utcnow
import datetime


class GroupPolicy(Base):
    __tablename__ = 'group_policies'
    __table_args__ = (
        CheckConstraint("mode IN ('mention_only','auto','suggest')", name='ck_group_policies_mode'),
        CheckConstraint('revision >= 1', name='ck_group_policies_revision'),
        CheckConstraint('max_route_tokens BETWEEN 0 AND 1024', name='ck_group_policies_route_budget'),
    )

    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id'), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default='mention_only')
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    routing_agent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_route_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default='0')
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), default=utcnow)


class GroupRoutingRule(Base):
    __tablename__ = 'group_routing_rules'
    __table_args__ = (
        UniqueConstraint('conversation_id', 'id', name='ux_group_routing_rules_group_id'),
        Index('ix_group_routing_rules_target', 'conversation_id', 'target_agent_id', 'revoked_at'),
        Index('ix_group_routing_rules_match', 'conversation_id', 'intent', 'mime_type', 'revoked_at', 'priority'),
        CheckConstraint('priority BETWEEN 0 AND 100', name='ck_group_routing_rules_priority'),
        CheckConstraint('version >= 1', name='ck_group_routing_rules_version'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id'), nullable=False)
    intent: Mapped[str] = mapped_column(String(64), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(128))
    target_agent_id: Mapped[int] = mapped_column(Integer, ForeignKey('agents.id'), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), default=utcnow)
    revoked_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6))
