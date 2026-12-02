"""Durable events; private chat uses owner ACL, groups use current membership."""
from fastapi import HTTPException
from models.chat_event import ChatEvent
from models.conversation import Conversation
from models.workspace import WorkspaceMember


def record_chat_event(db, conversation_id: int, event_type: str,
                      payload: dict | None = None) -> ChatEvent | None:
    conversation = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if conversation is None:
        return None
    if conversation.kind == 'group':
        # Allocate the event ID only after acquiring this group's admission
        # lock, retained until commit. A later writer cannot commit a higher
        # ID before this transaction and make SSE/cache cursors skip it.
        conversation = db.query(Conversation).filter_by(id=conversation_id, kind='group'
            ).populate_existing().with_for_update().first()
        if conversation is None:
            return None
    event = ChatEvent(conversation_id=conversation.id, owner_id=conversation.owner_id,
                      event_type=event_type, payload=payload or {})
    db.add(event)
    return event


def group_event_tail(db, conversation_id, actor):
    from services.conversation_access import require_group_member
    _, member = require_group_member(db, conversation_id, actor, lock=True)
    workspace_member_id = db.query(WorkspaceMember.id).filter_by(
        workspace_id=actor['workspace_id'], user_id=actor['id']).with_for_update().scalar()
    row = db.query(ChatEvent.id).filter_by(conversation_id=conversation_id).order_by(
        ChatEvent.id.desc()).with_for_update().first()
    return (row[0] if row else 0), {
        'group_member_id': member.id, 'group_member_version': member.membership_version,
        'workspace_member_id': workspace_member_id}


def _require_stream_membership(db, conversation_id, actor):
    from services.conversation_access import require_group_member
    _, member = require_group_member(db, conversation_id, actor, lock=True)
    workspace_member_id = db.query(WorkspaceMember.id).filter_by(
        workspace_id=actor['workspace_id'], user_id=actor['id']).with_for_update().scalar()
    if (member.id != actor.get('group_member_id')
            or member.membership_version != actor.get('group_member_version')
            or workspace_member_id != actor.get('workspace_member_id')):
        raise HTTPException(404, '订阅成员关系已变更，请重新连接')


def read_group_event_ids(db, conversation_id, actor, cursor, limit=200):
    """Current authorization and IDs only; caller closes this short transaction."""
    try:
        _require_stream_membership(db, conversation_id, actor)
    except HTTPException:
        return None
    rows = db.query(ChatEvent.id).filter(ChatEvent.conversation_id == conversation_id,
        ChatEvent.id > cursor).order_by(ChatEvent.id).limit(limit).with_for_update().all()
    return [row[0] for row in rows]


def read_group_event(db, conversation_id, actor, event_id):
    """None means revoked; False means invisible/deleted, but advance the cursor."""
    try:
        _require_stream_membership(db, conversation_id, actor)
    except HTTPException:
        return None
    event = db.query(ChatEvent).filter_by(id=event_id, conversation_id=conversation_id
        ).populate_existing().with_for_update().first()
    if event is None:
        return False
    payload = event.payload or {}
    if event.event_type == 'read.updated' and payload.get('user_id') != actor['id']:
        return False
    return {'id': event.id, 'event': event.event_type,
            'data': {**payload, 'conversation_id': conversation_id}}


def read_next_group_event(db, conversation_id, actor, cursor):
    """Current membership and the next durable event in one short transaction.

    None means membership revoked; False means no newer event. A hidden event
    returns its ID with ``visible=False`` so the stream can advance safely.
    """
    try:
        _require_stream_membership(db, conversation_id, actor)
    except HTTPException:
        return None
    event = (db.query(ChatEvent).filter(ChatEvent.conversation_id == conversation_id,
        ChatEvent.id > cursor).order_by(ChatEvent.id).limit(1).populate_existing()
        .with_for_update().first())
    if event is None:
        return False
    payload = event.payload or {}
    if event.event_type == 'read.updated' and payload.get('user_id') != actor['id']:
        return {'id': event.id, 'visible': False}
    return {'id': event.id, 'visible': True, 'event': event.event_type,
            'data': {**payload, 'conversation_id': conversation_id}}
