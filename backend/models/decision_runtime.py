"""Decision metadata references one real model metric; it is not another charge."""
from sqlalchemy import String, Integer, DateTime, ForeignKey, CheckConstraint, UniqueConstraint, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from models import Base
from time_utils import utcnow


class DecisionInvocation(Base):
    __tablename__='decision_invocations'
    source_key: Mapped[str]=mapped_column(String(191,collation='utf8mb4_bin'),
        ForeignKey('session_metrics.source_key',ondelete='CASCADE'),primary_key=True)
    model_id: Mapped[int | None]=mapped_column(Integer,nullable=True,index=True)
    purpose: Mapped[str]=mapped_column(String(32),nullable=False,index=True)
    provider: Mapped[str]=mapped_column(String(24),nullable=False)
    input_sha256: Mapped[str]=mapped_column(String(64),nullable=False)
    candidate_version: Mapped[str | None]=mapped_column(String(64),nullable=True)
    stage: Mapped[str]=mapped_column(String(24),default='primary')
    pair_id: Mapped[str | None]=mapped_column(String(36),nullable=True,index=True)
    status: Mapped[str]=mapped_column(String(32),nullable=False)
    reason_code: Mapped[str | None]=mapped_column(String(64),nullable=True)
    selected_id: Mapped[str | None]=mapped_column(String(64),nullable=True)
    load_ms: Mapped[int | None]=mapped_column(Integer,nullable=True)
    created_at: Mapped[object]=mapped_column(DateTime,default=utcnow)


class GroupDecisionBinding(Base):
    __tablename__='group_decision_bindings'
    __table_args__=(CheckConstraint('version >= 1 AND pair_limit BETWEEN 0 AND 10 AND pairs_used BETWEEN 0 AND 10',
        name='ck_group_decision_binding_bounds'),)
    conversation_id: Mapped[int]=mapped_column(Integer,
        ForeignKey('conversations.id',ondelete='CASCADE'),primary_key=True)
    model_id: Mapped[int | None]=mapped_column(Integer,
        ForeignKey('decision_models.id',ondelete='SET NULL'),nullable=True)
    router_agent_id: Mapped[int]=mapped_column(Integer,nullable=False)
    grantor_id: Mapped[str]=mapped_column(String(64),nullable=False)
    version: Mapped[int]=mapped_column(Integer,default=1)
    pair_limit: Mapped[int]=mapped_column(Integer,default=0)
    pairs_used: Mapped[int]=mapped_column(Integer,default=0)
    updated_at: Mapped[object]=mapped_column(DateTime,default=utcnow)


class DecisionPair(Base):
    __tablename__='decision_pairs'
    __table_args__=(UniqueConstraint('conversation_id','source_message_id',name='ux_decision_pair_source'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True)
    conversation_id: Mapped[int]=mapped_column(Integer,ForeignKey('conversations.id',ondelete='CASCADE'),index=True)
    source_message_id: Mapped[int]=mapped_column(Integer,ForeignKey('messages.id',ondelete='CASCADE'))
    owner_id: Mapped[str]=mapped_column(String(64),nullable=False)
    workspace_id: Mapped[int]=mapped_column(Integer,nullable=False,index=True)
    binding_revision: Mapped[int]=mapped_column(Integer,nullable=False)
    input_sha256: Mapped[str]=mapped_column(String(64),nullable=False)
    candidate_version: Mapped[str]=mapped_column(String(64),nullable=False)
    status: Mapped[str]=mapped_column(String(32),default='started')
    candidate_keys: Mapped[list]=mapped_column(JSON,default=list)
    baseline_key: Mapped[str | None]=mapped_column(String(191,collation='utf8mb4_bin'),nullable=True)
    agreement: Mapped[bool | None]=mapped_column(Boolean,nullable=True)
    created_at: Mapped[object]=mapped_column(DateTime,default=utcnow,index=True)
