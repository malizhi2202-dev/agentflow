"""Durable group request identity; permission checks belong to admission/execution."""
import datetime
from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Integer, JSON, String, UniqueConstraint, text
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from models import Base
from time_utils import utcnow


class GroupRequest(Base):
    __tablename__ = 'group_requests'
    __table_args__ = (
        UniqueConstraint('conversation_id', 'source_message_id', name='ux_group_requests_source'),
        UniqueConstraint('conversation_id', 'id', name='ux_group_requests_conversation_id'),
        UniqueConstraint('conversation_id', 'id', 'requester_user_id', name='ux_group_requests_caller'),
        ForeignKeyConstraint(['conversation_id','source_message_id','requester_user_id','source_role'],
            ['messages.conversation_id','messages.id','messages.sender_user_id','messages.role'],
            name='fk_group_requests_source_author', ondelete='RESTRICT'),
        ForeignKeyConstraint(['conversation_id','context_cutoff_message_id'],
            ['messages.conversation_id','messages.id'], name='fk_group_requests_cutoff', ondelete='RESTRICT'),
        ForeignKeyConstraint(['conversation_id','assignee_member_id'],
            ['conversation_members.conversation_id','conversation_members.id'],
            name='fk_group_requests_assignee', ondelete='RESTRICT'),
        ForeignKeyConstraint(['conversation_id','parent_request_id'],
            ['group_requests.conversation_id','group_requests.id'], name='fk_group_requests_parent', ondelete='RESTRICT'),
        ForeignKeyConstraint(['conversation_id','root_request_id'],
            ['group_requests.conversation_id','group_requests.id'], name='fk_group_requests_root', ondelete='RESTRICT'),
        CheckConstraint("source_role='user' AND LENGTH(requester_user_id)>0 AND revision>0 AND call_budget>=0",
                        name='ck_group_requests_identity'),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey('conversations.id', ondelete='RESTRICT'), nullable=False)
    source_message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    requester_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_role: Mapped[str] = mapped_column(String(16), nullable=False, default='user', server_default='user')
    status: Mapped[str] = mapped_column(String(24), nullable=False, default='pending', server_default='pending')
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default='1')
    context_cutoff_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assignee_member_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parent_request_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    root_request_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    work_item_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('work_items.id', ondelete='RESTRICT'), nullable=True, unique=True)
    route_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    deadline: Mapped[datetime.datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    call_budget: Mapped[int] = mapped_column(Integer, nullable=False, default=8, server_default='8')
    created_at: Mapped[datetime.datetime] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow, server_default=text('CURRENT_TIMESTAMP(6)'))
