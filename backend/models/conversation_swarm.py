"""Durable parent and member records for one multi-agent chat discussion."""
import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from time_utils import utcnow
from models import Base


class ConversationSwarm(Base):
    __tablename__ = "conversation_swarms"
    __table_args__ = (
        UniqueConstraint("source_user_message_id", name="ux_conversation_swarms_source_message"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    source_user_message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False, index=True)
    coordinator_agent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued", index=True)
    # Frozen at admission: member identities, shared context cutoff and budgets.
    snapshot_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    decision_model_enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    max_parallel: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    deadline_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    budget_cost_usd_micros: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    fencing_token: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    started_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "conversation_id": self.conversation_id,
            "source_user_message_id": self.source_user_message_id,
            "coordinator_agent_id": self.coordinator_agent_id,
            "status": self.status, "decision_model_enabled": bool(self.decision_model_enabled),
            "max_parallel": self.max_parallel, "max_steps": self.max_steps,
            "summary": self.summary_text, "error": self.error,
            "deadline_at": self.deadline_at.isoformat() if self.deadline_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }


class ConversationSwarmMember(Base):
    __tablename__ = "conversation_swarm_members"
    __table_args__ = (
        UniqueConstraint("swarm_id", "agent_id", name="ux_conversation_swarm_members_agent"),
        UniqueConstraint("swarm_id", "ordinal", name="ux_conversation_swarm_members_ordinal"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    swarm_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("conversation_swarms.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id: Mapped[int] = mapped_column(Integer, ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="analyst")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    chat_run_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("chat_runs.id", ondelete="SET NULL"), nullable=True, unique=True)
    response_message_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="SET NULL"), nullable=True, unique=True)
    requested_runtime: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    actual_runtime: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    usage_input_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    usage_output_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cost_usd_micros: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    started_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "agent_id": self.agent_id, "role": self.role, "status": self.status,
            "requested_runtime": self.requested_runtime, "actual_runtime": self.actual_runtime,
            "attempts": self.attempts, "output": self.output_text, "error": self.error,
            "usage_input_tokens": self.usage_input_tokens,
            "usage_output_tokens": self.usage_output_tokens,
            "cost_usd_micros": self.cost_usd_micros,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }
