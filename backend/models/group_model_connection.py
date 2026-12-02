"""Application-owned model credentials, separate from an Agent's local CLI login."""
import datetime
from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from models import Base
from time_utils import utcnow


class GroupModelConnection(Base):
    __tablename__ = 'group_model_connections'
    __table_args__ = (
        CheckConstraint("provider='openai' AND auth_kind='api_key'", name='ck_group_model_connection_channel'),
        CheckConstraint('version>=1', name='ck_group_model_connection_version'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    workspace_id: Mapped[int] = mapped_column(Integer, ForeignKey('workspaces.id', ondelete='RESTRICT'), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default='openai')
    auth_kind: Mapped[str] = mapped_column(String(32), nullable=False, default='api_key')
    credential_ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default='unverified')
    verified_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6))
    revoked_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6))
    created_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), default=utcnow)


class GroupAgentModelGrant(Base):
    __tablename__ = 'group_agent_model_grants'
    __table_args__ = (
        UniqueConstraint('conversation_id', 'agent_id', name='ux_group_agent_model_grants_target'),
        ForeignKeyConstraint(['conversation_id', 'agent_id'],
            ['conversation_agent_grants.conversation_id', 'conversation_agent_grants.agent_id'],
            name='fk_group_agent_model_grants_chat', ondelete='RESTRICT'),
        CheckConstraint('version>=1 AND chat_grant_version>=1 AND connection_version>=1',
                        name='ck_group_agent_model_grants_versions'),
        CheckConstraint('budget_tokens BETWEEN 1 AND 1000000', name='ck_group_agent_model_grants_budget'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id', ondelete='RESTRICT'), nullable=False)
    agent_id: Mapped[int] = mapped_column(Integer, ForeignKey('agents.id', ondelete='RESTRICT'), nullable=False)
    connection_id: Mapped[int] = mapped_column(Integer, ForeignKey('group_model_connections.id', ondelete='RESTRICT'), nullable=False)
    model_slug: Mapped[str] = mapped_column(String(128, collation='utf8mb4_bin'), nullable=False)
    budget_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    chat_grant_version: Mapped[int] = mapped_column(Integer, nullable=False)
    connection_version: Mapped[int] = mapped_column(Integer, nullable=False)
    grantor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    revoked_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6))
    created_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), default=utcnow)
