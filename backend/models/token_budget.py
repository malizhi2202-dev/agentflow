"""Independent quota ledger. Observability remains the source for historical usage."""
from sqlalchemy import String, Integer, BigInteger, JSON, DateTime, Index
from sqlalchemy.orm import Mapped, mapped_column
from models import Base
from time_utils import utcnow


class WorkspaceTokenPolicy(Base):
    __tablename__ = 'workspace_token_policies'
    workspace_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[object] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(64))


class TokenBudgetMutex(Base):
    __tablename__ = 'token_budget_mutexes'
    workspace_id: Mapped[int] = mapped_column(Integer, primary_key=True)


class TokenBudgetAccount(Base):
    __tablename__ = 'token_budget_accounts'
    key: Mapped[str] = mapped_column(String(191), primary_key=True)
    workspace_id: Mapped[int] = mapped_column(Integer, index=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    scope_type: Mapped[str] = mapped_column(String(24))
    scope_id: Mapped[str] = mapped_column(String(64))
    limit_tokens: Mapped[int] = mapped_column(BigInteger)
    used_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    reserved_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow)


class TokenBudgetReservation(Base):
    __tablename__ = 'token_budget_reservations'
    __table_args__ = (Index('ix_budget_workspace_status', 'workspace_id','status'),)
    key: Mapped[str] = mapped_column(String(191), primary_key=True)
    workspace_id: Mapped[int] = mapped_column(Integer)
    owner_id: Mapped[str] = mapped_column(String(64))
    account_keys: Mapped[list] = mapped_column(JSON)
    kind: Mapped[str] = mapped_column(String(24), default='model')
    status: Mapped[str] = mapped_column(String(24), default='active')
    allocated_tokens: Mapped[int] = mapped_column(BigInteger)
    maximum_tokens: Mapped[int] = mapped_column(BigInteger)
    observed_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    progress_count: Mapped[int] = mapped_column(Integer, default=0)
    granted_progress: Mapped[int] = mapped_column(Integer, default=0)
    progress_fingerprints: Mapped[list] = mapped_column(JSON,default=list)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[object] = mapped_column(DateTime, default=utcnow)


class TokenBudgetCharge(Base):
    __tablename__ = 'token_budget_charges'
    __table_args__ = (Index('ix_budget_charge_window','workspace_id','created_at'),)
    key: Mapped[str] = mapped_column(String(191), primary_key=True)
    workspace_id: Mapped[int] = mapped_column(Integer)
    reservation_key: Mapped[str] = mapped_column(String(191), index=True)
    tokens: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow)


class TokenContextCheckpoint(Base):
    __tablename__ = 'token_context_checkpoints'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[int] = mapped_column(Integer, index=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    task_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_sha256: Mapped[str] = mapped_column(String(64))
    messages_json: Mapped[list] = mapped_column(JSON)
    summary: Mapped[str] = mapped_column(String(10000))
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow,index=True)


class TokenSkillInvocation(Base):
    __tablename__ = 'token_skill_invocations'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    reservation_key: Mapped[str] = mapped_column(String(191),index=True)
    workspace_id: Mapped[int] = mapped_column(Integer,index=True)
    owner_id: Mapped[str] = mapped_column(String(64))
    skill_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24),default='active')
    baseline_tokens: Mapped[int] = mapped_column(BigInteger)
    used_tokens: Mapped[int | None] = mapped_column(BigInteger,nullable=True)
    limit_tokens: Mapped[int] = mapped_column(BigInteger)
    output_tokens: Mapped[int] = mapped_column(Integer)
    maximum_tokens: Mapped[int] = mapped_column(BigInteger)
    granted_progress: Mapped[int] = mapped_column(Integer,default=0)
    created_at: Mapped[object] = mapped_column(DateTime,default=utcnow)
    finished_at: Mapped[object | None] = mapped_column(DateTime,nullable=True)
