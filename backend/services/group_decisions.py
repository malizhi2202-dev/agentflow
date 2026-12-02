"""Explicit group decisions; active lookup is always fenced by live sources and ACL."""
import hashlib
import hmac
import re

from fastapi import HTTPException

from models.agent_grant import ConversationAgentGrant
from models.conversation_media import ConversationAttachment
from models.conversation_member import ConversationMember
from models.group_decision import GroupDecision
from models.message import Message
from models.workspace import WorkspaceMember
from services.chat_events import record_chat_event
from services.conversation_access import require_group_member
from time_utils import utcnow


def _operation(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value):
        raise HTTPException(422, '操作标识无效')
    return value


def _content(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 4096:
        raise HTTPException(422, '决定正文长度无效')
    return value.strip()


def _source(db, conversation_id, message_id, attachment_id=None):
    source = db.query(Message).filter_by(id=message_id, conversation_id=conversation_id,
        status='done').populate_existing().with_for_update().first()
    if source is None or source.role not in ('user', 'agent'):
        raise HTTPException(404, '群决定来源不存在')
    grant = source_workspace_member = None
    if source.role == 'user':
        member = db.query(ConversationMember).filter_by(conversation_id=conversation_id,
            member_kind='user', user_id=source.sender_user_id, left_at=None
            ).populate_existing().with_for_update().first()
        # Group membership removal, including workspace removal, invalidates
        # the source through its member generation below.
    else:
        member = db.query(ConversationMember).filter_by(conversation_id=conversation_id,
            member_kind='agent', agent_id=source.agent_id, left_at=None
            ).populate_existing().with_for_update().first()
        grant = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation_id,
            agent_id=source.agent_id, revoked_at=None).populate_existing().with_for_update().first()
        if grant is None:
            member = None
    if member is None:
        raise HTTPException(409, '来源成员资格已失效')
    if source.role == 'user':
        from models.conversation import Conversation
        conversation = db.query(Conversation).filter_by(id=conversation_id, kind='group').first()
        source_workspace_member = (db.query(WorkspaceMember).filter_by(
            workspace_id=conversation.workspace_id, user_id=source.sender_user_id
            ).populate_existing().with_for_update().first() if conversation else None)
        if source_workspace_member is None:
            raise HTTPException(409, '来源工作区资格已失效')
    attachments = db.query(ConversationAttachment).filter_by(conversation_id=conversation_id,
        message_id=source.id).populate_existing().with_for_update().all()
    if attachments and attachment_id is None:
        raise HTTPException(422, '含附件的来源须指定确切附件')
    attachment = next((row for row in attachments if row.id == attachment_id), None)
    if attachment_id is not None and (attachment is None or attachment.status in ('deleted', 'uploading')
            or len(attachment.sha256) != 64):
        raise HTTPException(409, '来源附件不可用')
    return source, member, attachment, source_workspace_member, grant


def _effective(db, row):
    if row.status != 'active':
        return 'revoked'
    source = db.query(Message).filter_by(id=row.source_message_id,
        conversation_id=row.conversation_id, status='done').populate_existing().with_for_update().first()
    if source is None or not hmac.compare_digest(
            hashlib.sha256(source.content.encode()).hexdigest(), row.source_content_hash):
        return 'invalidated'
    if source.role == 'user':
        source_member = db.query(ConversationMember).filter_by(id=row.source_member_id,
            conversation_id=row.conversation_id, member_kind='user', user_id=source.sender_user_id,
            left_at=None).populate_existing().with_for_update().first()
    elif source.role == 'agent':
        source_member = db.query(ConversationMember).filter_by(id=row.source_member_id,
            conversation_id=row.conversation_id, member_kind='agent', agent_id=source.agent_id,
            left_at=None).populate_existing().with_for_update().first()
        grant = db.query(ConversationAgentGrant).filter_by(conversation_id=row.conversation_id,
            agent_id=source.agent_id, revoked_at=None).populate_existing().with_for_update().first()
        if (grant is None or grant.id != row.source_grant_id
                or grant.version != row.source_grant_version):
            return 'invalidated'
    else:
        return 'invalidated'
    if source_member is None or source_member.membership_version != row.source_member_version:
        return 'invalidated'
    confirmer = db.query(ConversationMember).filter_by(id=row.confirmer_member_id,
        conversation_id=row.conversation_id, member_kind='user',
        user_id=row.confirmed_by_user_id, left_at=None).populate_existing().with_for_update().first()
    if (confirmer is None or confirmer.membership_version != row.confirmer_member_version
            or confirmer.role not in ('owner', 'admin')):
        return 'invalidated'
    from models.conversation import Conversation
    conversation = db.query(Conversation).filter_by(id=row.conversation_id, kind='group').first()
    confirmer_workspace_member = (db.query(WorkspaceMember).filter_by(
            workspace_id=conversation.workspace_id, user_id=row.confirmed_by_user_id
            ).populate_existing().with_for_update().first() if conversation else None)
    if (conversation is None or confirmer_workspace_member is None
            or confirmer_workspace_member.id != row.confirmer_workspace_member_id):
        return 'invalidated'
    if source.role == 'user':
        source_workspace_member = db.query(WorkspaceMember).filter_by(
            workspace_id=conversation.workspace_id, user_id=source.sender_user_id
            ).populate_existing().with_for_update().first()
        if (source_workspace_member is None or
                source_workspace_member.id != row.source_workspace_member_id):
            return 'invalidated'
    if row.source_attachment_id is not None:
        attachment = db.query(ConversationAttachment).filter_by(id=row.source_attachment_id,
            conversation_id=row.conversation_id, message_id=row.source_message_id
            ).populate_existing().with_for_update().first()
        if (attachment is None or attachment.status in ('deleted', 'uploading')
                or not hmac.compare_digest(attachment.sha256, row.source_attachment_sha256 or '')):
            return 'invalidated'
    return 'active'


def _public(row, status):
    return {'id': row.id, 'conversation_id': row.conversation_id,
        'source_message_id': row.source_message_id, 'source_attachment_id': row.source_attachment_id,
        'created_by_user_id': row.created_by_user_id,
        'confirmed_by_user_id': row.confirmed_by_user_id, 'content': row.content,
        'status': status, 'revision': row.revision,
        'created_at': row.created_at.isoformat(), 'updated_at': row.updated_at.isoformat()}


def _commit(db, conversation, row, event_type):
    event = record_chat_event(db, conversation.id, event_type, {
        'decision_id': row.id, 'revision': row.revision, 'status': row.status,
        'source_message_id': row.source_message_id})
    db.flush(); event_id = event.id
    db.commit()
    from services.group_cache import notify_committed
    notify_committed(conversation.workspace_id, conversation.id, event_id)


def create_decision(db, conversation_id, actor, payload):
    conversation, confirmer = require_group_member(db, conversation_id, actor, manage=True, lock=True)
    if (not isinstance(payload, dict) or not {'source_message_id', 'content', 'operation_id'}.issubset(payload)
            or set(payload) - {'source_message_id', 'source_attachment_id', 'content', 'operation_id'}
            or type(payload['source_message_id']) is not int or payload['source_message_id'] < 1
            or (payload.get('source_attachment_id') is not None
                and (not isinstance(payload['source_attachment_id'], str)
                    or len(payload['source_attachment_id']) != 36))):
        raise HTTPException(422, '群决定参数无效')
    operation_id, content = _operation(payload['operation_id']), _content(payload['content'])
    existing = db.query(GroupDecision).filter_by(conversation_id=conversation.id,
        created_by_user_id=actor['id'], client_decision_id=operation_id
        ).populate_existing().with_for_update().first()
    if existing is not None:
        if (existing.source_message_id != payload['source_message_id']
                or existing.source_attachment_id != payload.get('source_attachment_id')
                or existing.content != content):
            raise HTTPException(409, '决定操作标识已用于其他内容')
        return _public(existing, _effective(db, existing)), False
    source, source_member, attachment, source_workspace_member, source_grant = _source(db, conversation.id,
        payload['source_message_id'], payload.get('source_attachment_id'))
    confirmer_workspace_member = db.query(WorkspaceMember).filter_by(
        workspace_id=conversation.workspace_id, user_id=actor['id']
        ).populate_existing().with_for_update().one()
    row = GroupDecision(conversation_id=conversation.id, source_message_id=source.id,
        source_member_id=source_member.id, source_member_version=source_member.membership_version,
        source_workspace_member_id=source_workspace_member.id if source_workspace_member else None,
        source_grant_id=source_grant.id if source_grant else None,
        source_grant_version=source_grant.version if source_grant else None,
        source_content_hash=hashlib.sha256(source.content.encode()).hexdigest(),
        source_attachment_id=attachment.id if attachment else None,
        source_attachment_sha256=attachment.sha256 if attachment else None,
        created_by_user_id=actor['id'], confirmed_by_user_id=actor['id'], confirmer_member_id=confirmer.id,
        confirmer_member_version=confirmer.membership_version,
        confirmer_workspace_member_id=confirmer_workspace_member.id,
        client_decision_id=operation_id, content=content, status='active')
    db.add(row); db.flush()
    result = _public(row, 'active')
    _commit(db, conversation, row, 'decision.created')
    return result, True


def get_decision(db, conversation_id, decision_id, actor):
    require_group_member(db, conversation_id, actor, lock=True)
    row = db.query(GroupDecision).filter_by(id=decision_id, conversation_id=conversation_id
        ).populate_existing().with_for_update().first()
    if row is None:
        raise HTTPException(404, '群决定不存在')
    result = _public(row, _effective(db, row))
    db.rollback()
    return result


def list_decisions(db, conversation_id, actor, *, before_id=None, limit=50, include_inactive=False):
    require_group_member(db, conversation_id, actor, lock=True)
    query = db.query(GroupDecision).filter_by(conversation_id=conversation_id)
    if before_id is not None:
        query = query.filter(GroupDecision.id < before_id)
    rows = query.order_by(GroupDecision.id.desc()).limit(limit).populate_existing().with_for_update().all()
    items = []
    for row in rows:
        status = _effective(db, row)
        if include_inactive or status == 'active':
            items.append(_public(row, status))
    result = {'items': items, 'next_before_id': rows[-1].id if len(rows) == limit else None}
    db.rollback()
    return result


def change_decision(db, conversation_id, decision_id, actor, payload, *, revoke=False):
    conversation, confirmer = require_group_member(db, conversation_id, actor, manage=True, lock=True)
    required = {'revision', 'operation_id'} if revoke else {'revision', 'operation_id', 'content'}
    if (not isinstance(payload, dict) or set(payload) != required
            or type(payload['revision']) is not int or payload['revision'] < 1):
        raise HTTPException(422, '群决定修订参数无效')
    operation_id = _operation(payload['operation_id'])
    content = None if revoke else _content(payload['content'])
    row = db.query(GroupDecision).filter_by(id=decision_id, conversation_id=conversation.id
        ).populate_existing().with_for_update().first()
    if row is None:
        raise HTTPException(404, '群决定不存在')
    operation_type = 'revoke' if revoke else 'modify'
    if (row.last_operation_id == operation_id and row.last_operation_revision == payload['revision']
            and row.last_operation_type == operation_type
            and row.last_operation_by_user_id == actor['id']):
        if not revoke and row.content != content:
            raise HTTPException(409, '决定操作标识已用于其他内容')
        return _public(row, _effective(db, row))
    if row.revision != payload['revision'] or row.status != 'active':
        raise HTTPException(409, '群决定版本已变化')
    if revoke:
        row.status, row.revoked_by_user_id = 'revoked', actor['id']
    else:
        if _effective(db, row) != 'active':
            raise HTTPException(409, '来源或确认人资格已失效，请重新确认')
        row.content = content
        confirmer_workspace_member = db.query(WorkspaceMember).filter_by(
            workspace_id=conversation.workspace_id, user_id=actor['id']
            ).populate_existing().with_for_update().one()
        row.confirmed_by_user_id, row.confirmer_member_id = actor['id'], confirmer.id
        row.confirmer_member_version = confirmer.membership_version
        row.confirmer_workspace_member_id = confirmer_workspace_member.id
    row.revision += 1
    row.last_operation_id, row.last_operation_revision = operation_id, payload['revision']
    row.last_operation_type, row.last_operation_by_user_id = operation_type, actor['id']
    row.updated_at = utcnow()
    db.flush(); result = _public(row, _effective(db, row))
    _commit(db, conversation, row, 'decision.revoked' if revoke else 'decision.updated')
    return result
