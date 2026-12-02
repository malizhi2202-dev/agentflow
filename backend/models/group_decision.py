"""Explicitly confirmed group decisions with immutable source identity snapshots."""
import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class GroupDecision(Base):
    __tablename__ = 'group_decisions'
    __table_args__ = (
        UniqueConstraint('conversation_id', 'created_by_user_id', 'client_decision_id',
            name='ux_group_decisions_client'),
        ForeignKeyConstraint(['conversation_id', 'source_message_id'],
            ['messages.conversation_id', 'messages.id'],
            name='fk_group_decisions_source', ondelete='RESTRICT'),
        CheckConstraint("revision>0 AND status IN ('active','revoked') AND "
            "LENGTH(content)>0 AND LENGTH(source_content_hash)=64 AND "
            "source_member_version>0 AND confirmer_member_version>0 AND "
            "confirmer_workspace_member_id>0 AND "
            "((source_grant_id IS NULL AND source_grant_version IS NULL) OR "
            "(source_grant_id IS NOT NULL AND source_grant_version>0))",
            name='ck_group_decisions_identity'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id', ondelete='RESTRICT'), nullable=False)
    source_message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    source_member_id: Mapped[int] = mapped_column(Integer, nullable=False)
    source_member_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source_workspace_member_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_grant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_grant_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_attachment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_attachment_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    confirmed_by_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    confirmer_member_id: Mapped[int] = mapped_column(Integer, nullable=False)
    confirmer_member_version: Mapped[int] = mapped_column(Integer, nullable=False)
    confirmer_workspace_member_id: Mapped[int] = mapped_column(Integer, nullable=False)
    client_decision_id: Mapped[str] = mapped_column(String(64, collation='utf8mb4_bin'), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='active', server_default='active')
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default='1')
    last_operation_id: Mapped[str | None] = mapped_column(String(64, collation='utf8mb4_bin'), nullable=True)
    last_operation_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_operation_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_operation_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    revoked_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), nullable=False,
        default=utcnow, server_default=text('CURRENT_TIMESTAMP(6)'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), nullable=False,
        default=utcnow, server_default=text('CURRENT_TIMESTAMP(6)'))
