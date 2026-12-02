"""Explicit, revocable group Agent delegation; never inherits owner resources."""
import datetime
from sqlalchemy import ForeignKeyConstraint, Integer, JSON, String, UniqueConstraint, text
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from models import Base
from time_utils import utcnow


class ConversationAgentGrant(Base):
    __tablename__ = 'conversation_agent_grants'
    __table_args__ = (
        UniqueConstraint('conversation_id', 'agent_id', name='ux_conversation_agent_grants_agent'),
        ForeignKeyConstraint(['conversation_id', 'agent_id'],
            ['conversation_members.conversation_id', 'conversation_members.agent_id'],
            name='fk_conversation_agent_grants_member', ondelete='RESTRICT'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, nullable=False)
    agent_id: Mapped[int] = mapped_column(Integer, nullable=False)
    grantor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    member_version: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default='1')
    capabilities: Mapped[list | None] = mapped_column(JSON, nullable=True, default=lambda: ['chat'])
    resource_scope: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    granted_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), nullable=False,
        default=utcnow, server_default=text('CURRENT_TIMESTAMP(6)'))
    revoked_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)

    def to_dict(self):
        return {name: getattr(self, name) for name in (
            'id', 'conversation_id', 'agent_id', 'grantor_id', 'agent_owner_id',
            'member_version', 'version', 'capabilities', 'resource_scope', 'granted_at', 'revoked_at')}
