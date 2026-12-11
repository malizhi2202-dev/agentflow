"""一条聊天输入对应一个持久运行；不创建项目任务。"""
from time_utils import utcnow
import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class ChatRun(Base):
    __tablename__ = 'chat_runs'
    trace_context_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    __table_args__ = (
        UniqueConstraint('group_request_id', 'node_key', name='ux_chat_runs_group_node'),
        ForeignKeyConstraint(['conversation_id','group_request_id','caller_user_id'],
            ['group_requests.conversation_id','group_requests.id','group_requests.requester_user_id'],
            name='fk_chat_runs_group_caller', ondelete='RESTRICT'),
        ForeignKeyConstraint(['conversation_id','trigger_message_id'],
            ['messages.conversation_id','messages.id'], name='fk_chat_runs_group_trigger', ondelete='RESTRICT'),
        CheckConstraint("(group_request_id IS NULL AND trigger_message_id IS NULL AND caller_user_id IS NULL AND node_key IS NULL) OR "
                        "(group_request_id IS NOT NULL AND trigger_message_id IS NOT NULL AND caller_user_id IS NOT NULL "
                        "AND node_key IS NOT NULL AND LENGTH(node_key)>0 AND user_message_id IS NULL)",
                        name='ck_chat_runs_group_identity'),
        CheckConstraint('generation>=0', name='ck_chat_runs_generation'),
        CheckConstraint('(execution_scope_json IS NULL AND scope_hash IS NULL) OR '
                        '(execution_scope_json IS NOT NULL AND scope_hash IS NOT NULL AND LENGTH(scope_hash)=64 '
                        'AND group_request_id IS NOT NULL)', name='ck_chat_runs_scope_pair'),
    )
    execution_scope_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    scope_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Group nodes retain the root caller; legacy user_message_id stays unique and is NULL here.
    group_request_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trigger_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    caller_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    node_key: Mapped[str | None] = mapped_column(String(128, collation='utf8mb4_bin'), nullable=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default='0')

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id'), nullable=False, index=True)
    # Immutable Agent selection for this turn; legacy runs fall back to conversation.agent_id.
    agent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('agents.id'), nullable=True, index=True)
    user_message_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('messages.id'), nullable=True, unique=True)
    agent_message_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('messages.id'), nullable=True, unique=True)
    # Unique, durable admission anchor for authenticated external callbacks.
    # NULL for web and other chat entry points.
    channel_callback_receipt_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey('channel_callback_receipts.id', ondelete='SET NULL'),
        nullable=True, unique=True,
    )
    runtime_name: Mapped[str] = mapped_column(String(32), nullable=False)
    # Requested runtime is immutable at admission; these fields record the
    # executor that produced the answer and a safe fallback diagnostic.
    actual_runtime_name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    runtime_fallback_from: Mapped[str | None] = mapped_column(String(32), nullable=True)
    runtime_fallback_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    execution_mode: Mapped[str] = mapped_column(String(16), nullable=False, default='runtime_exec')
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='queued', index=True)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    cancel_requested_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    restore_prompt_on_cancel: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Frozen at admission so queue retries/restarts preserve the user's choice.
    decision_model_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
