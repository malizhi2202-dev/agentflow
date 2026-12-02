"""One explicit Agent collaboration action, linked to a durable group run."""
import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class GroupRunHandoff(Base):
    __tablename__ = 'group_run_handoffs'
    __table_args__ = (
        UniqueConstraint('parent_run_id', 'action_id', name='ux_group_run_handoffs_action'),
        UniqueConstraint('question_message_id', name='ux_group_run_handoffs_question'),
        UniqueConstraint('answer_message_id', name='ux_group_run_handoffs_answer'),
        UniqueConstraint('child_run_id', name='ux_group_run_handoffs_child'),
        ForeignKeyConstraint(['conversation_id', 'target_member_id'],
            ['conversation_members.conversation_id', 'conversation_members.id'],
            name='fk_group_run_handoffs_target', ondelete='RESTRICT'),
        ForeignKeyConstraint(['conversation_id', 'question_message_id'],
            ['messages.conversation_id', 'messages.id'],
            name='fk_group_run_handoffs_question', ondelete='RESTRICT'),
        ForeignKeyConstraint(['conversation_id', 'answer_message_id'],
            ['messages.conversation_id', 'messages.id'],
            name='fk_group_run_handoffs_answer', ondelete='RESTRICT'),
        CheckConstraint("kind IN ('agent_help','member_ask') AND "
            "status IN ('waiting_help','waiting_member','answered','failed','cancelled') AND "
            "depth BETWEEN 1 AND 2 AND target_member_version>0 AND LENGTH(question_hash)=64 AND "
            "((kind='agent_help' AND target_grant_id IS NOT NULL AND "
            "target_grant_version IS NOT NULL AND target_grant_version>0) OR "
            "(kind='member_ask' AND target_workspace_member_id IS NOT NULL)) AND "
            "((answer_message_id IS NULL AND answer_hash IS NULL) OR "
            "(answer_message_id IS NOT NULL AND answer_hash IS NOT NULL AND LENGTH(answer_hash)=64))",
            name='ck_group_run_handoffs_identity'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id', ondelete='RESTRICT'), nullable=False)
    group_request_id: Mapped[int] = mapped_column(Integer, ForeignKey('group_requests.id', ondelete='RESTRICT'), nullable=False)
    parent_run_id: Mapped[int] = mapped_column(Integer, ForeignKey('chat_runs.id', ondelete='RESTRICT'), nullable=False)
    child_run_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('chat_runs.id', ondelete='RESTRICT'), nullable=True)
    action_id: Mapped[str] = mapped_column(String(64, collation='utf8mb4_bin'), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    depth: Mapped[int] = mapped_column(Integer, nullable=False)
    target_member_id: Mapped[int] = mapped_column(Integer, nullable=False)
    target_member_version: Mapped[int] = mapped_column(Integer, nullable=False)
    target_workspace_member_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_grant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_grant_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question_message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    answer_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    answer_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), nullable=False,
        default=utcnow, server_default=text('CURRENT_TIMESTAMP(6)'))
    answered_at: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
