"""L0 is existing conversation evidence, never synthetic Memory rows."""
from fastapi import HTTPException
from models.conversation import Conversation
from models.message import Message
from models.l0_checkpoint import L0Checkpoint
from services.memory_source_access import SourceReadBatch, source_is_readable


def _visible(db, actor, row):
    if row is None or row.workspace_id != actor['workspace_id'] or not source_is_readable(db, actor['id'], conversation_id=row.id, actor=actor):
        return False
    if row.kind == 'direct' and row.channel_type == 'task':
        from routes.chat_api import _require_task_conversation_access
        try:
            _require_task_conversation_access(db, row.id, actor)
        except HTTPException as exc:
            if exc.status_code == 404:
                return False
            raise
    return True


def list_sources(db, actor, limit=20, offset=0, project_id=None, agent_id=None, kind=None, q=None):
    query = db.query(Conversation).filter(Conversation.workspace_id == actor['workspace_id'], Conversation.kind.in_(['direct', 'group']))
    if project_id is not None:
        query = query.filter(Conversation.project_id == project_id)
    if agent_id is not None:
        query = query.filter((Conversation.agent_id == agent_id) | Conversation.id.in_(db.query(Message.conversation_id).filter(Message.agent_id == agent_id)))
    if kind:
        query = query.filter(Conversation.kind == kind)
    if q and q.strip():
        query = query.filter(Conversation.title.contains(q.strip(), autoescape=True))
    from routes.chat_api import _visible_task_conversation_ids
    rows = query.order_by(Conversation.updated_at.desc(), Conversation.id.desc()).populate_existing().all()
    batch = SourceReadBatch(db, conversations=rows)
    tasks = {row.id for row in rows if row.kind == 'direct' and row.channel_type == 'task'}
    granted = _visible_task_conversation_ids(db, list(tasks), actor)
    visible = [row for row in rows if (row.id not in tasks or row.id in granted)
               and source_is_readable(db, actor['id'], conversation_id=row.id, actor=actor, _batch=batch)]
    items = []
    for row in visible[offset:offset + limit]:
        cp = db.get(L0Checkpoint, row.id)
        items.append({'id': row.id, 'title': row.title, 'kind': row.kind, 'project_id': row.project_id, 'agent_id': row.agent_id, 'updated_at': row.updated_at, 'message_count': db.query(Message).filter_by(conversation_id=row.id).count(), 'checkpoint': {'last_message_id': cp.last_message_id, 'next_message_offset': cp.next_message_offset, 'last_attempt_at': cp.last_attempt_at, 'next_attempt_at': cp.next_attempt_at, 'error_code': cp.last_error_code} if cp else None})
    from sqlalchemy import func
    ids = [row.id for row in visible]
    message_total = db.query(func.count(Message.id)).filter(Message.conversation_id.in_(ids)).scalar() if ids else 0
    return {'items': items, 'total': len(visible), 'message_total': message_total, 'limit': limit, 'offset': offset}


def source_messages(db, actor, conversation_id, limit=20, offset=0, *, recheck_lock=True):
    row = db.get(Conversation, conversation_id)
    if not _visible(db, actor, row):
        raise HTTPException(404, '来源对话不存在或不可访问')
    query = db.query(Message).filter_by(conversation_id=row.id)
    items = [{key: getattr(message, key) for key in ('id', 'role', 'content', 'created_at', 'agent_id')} for message in query.order_by(Message.id).offset(offset).limit(limit)]
    total = query.count()
    # Authorize after reading the payload in a fresh transaction: the caller's
    # repeatable-read snapshot must not retain a revoked task/project grant.
    from sqlalchemy.orm import Session
    with Session(bind=db.get_bind().execution_options(isolation_level='READ COMMITTED')) as fresh:
        current = fresh.get(Conversation, conversation_id)
        if not _visible(fresh, actor, current):
            raise HTTPException(404, '来源对话不存在或不可访问')
        if current.kind == 'group':
            from services.conversation_access import require_group_member
            require_group_member(fresh, conversation_id, actor, lock=recheck_lock)
        return {'items': items, 'total': total, 'limit': limit, 'offset': offset, 'conversation_id': conversation_id}
