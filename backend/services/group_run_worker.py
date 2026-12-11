"""Explicit group Agent queue: bounded API channel, no private-chat CLI fallback."""
import datetime
import uuid

from fastapi import HTTPException
from sqlalchemy import or_, and_

from models.chat_run import ChatRun
from models.conversation import Conversation
from models.group_request import GroupRequest
from models.message import Message
from services.chat_events import record_chat_event
from services.group_execution_scope import validate_group_execution_scope, group_runtime_available
from services.group_openai_responses import execute_group_response, validate_before_publication
from services.workspaces import lock_workspace_for_admission
from time_utils import utcnow

GROUP_LEASE_SECONDS = 900  # covers the bounded 720-second CLI tool loop; no automatic replay
_material_turn = False


def _lock_group(db, conversation_id):
    candidate = db.query(Conversation).filter_by(id=conversation_id, kind='group').first()
    if candidate is None:
        return None
    try:
        lock_workspace_for_admission(db, candidate.workspace_id)
    except ValueError:
        return None
    return db.query(Conversation).filter_by(id=conversation_id, kind='group').populate_existing().with_for_update().first()


def _request_status(db, request_id):
    db.flush()
    request = db.query(GroupRequest).filter_by(id=request_id).populate_existing().with_for_update().first()
    if request is None:
        return
    if request.status == 'cancelled':
        return
    states = [row[0] for row in db.query(ChatRun.status).filter_by(group_request_id=request_id).all()]
    if 'running' in states:
        request.status = 'running'
    elif 'queued' in states:
        request.status = 'queued'
    elif 'waiting_member' in states:
        request.status = 'waiting_member'
    elif 'waiting_help' in states:
        request.status = 'waiting_help'
    elif 'blocked' in states:
        request.status = 'awaiting_runtime'
    elif states and all(state == 'done' for state in states):
        request.status = 'done'
    elif 'done' in states:
        request.status = 'partial'
    else:
        request.status = 'failed'


def _finalize_failure(session_factory, run_id, owner, reason):
    with session_factory() as db:
        head = db.query(ChatRun).filter_by(id=run_id).first()
        if head is None:
            return
        conversation = _lock_group(db, head.conversation_id)
        if conversation is None:
            return
        row = db.query(ChatRun).filter_by(id=run_id, status='running',
            lease_owner=owner).populate_existing().with_for_update().first()
        if row is None:
            return
        row.status, row.finished_at = 'failed', utcnow()
        row.lease_owner, row.lease_expires_at = None, None
        from services.group_handoffs import fail_agent_help
        fail_agent_help(db, conversation, row, reason)
        _request_status(db, row.group_request_id)
        event = record_chat_event(db, row.conversation_id, 'request.node.failed', {
            'request_id': row.group_request_id, 'run_id': row.id, 'agent_id': row.agent_id,
            'reason_code': reason})
        db.flush()
        conversation_id, event_id = row.conversation_id, event.id
        workspace_id = db.query(Conversation.workspace_id).filter_by(id=conversation_id).scalar()
        db.commit()
    from services.group_cache import notify_committed
    notify_committed(workspace_id, conversation_id, event_id)


def _reject_unclaimable(db, conversation, run, reason, *, status='failed'):
    """Retire a stale queued head so it cannot starve later eligible nodes."""
    run.status, run.finished_at = status, utcnow() if status == 'failed' else None
    run.lease_owner, run.lease_expires_at = None, None
    from services.group_handoffs import fail_agent_help
    fail_agent_help(db, conversation, run, reason)
    _request_status(db, run.group_request_id)
    event = record_chat_event(db, conversation.id,
        'request.node.failed' if status == 'failed' else 'request.node.blocked', {
            'request_id': run.group_request_id, 'run_id': run.id, 'agent_id': run.agent_id,
            'reason_code': reason})
    db.flush(); event_id = event.id
    db.commit()
    from services.group_cache import notify_committed
    notify_committed(conversation.workspace_id, conversation.id, event_id)
    return True


def consume_one_queued_group(session_factory=None):
    """Claim one group node and publish its reply if its frozen scope remains valid.

    A process crash leaves the run leased. Once expired, it is marked failed
    without another paid call; retry requires a new user request.
    """
    if session_factory is None:
        from database import SessionLocal
        session_factory = SessionLocal
    from services.group_material_worker import consume_one_pending_group_material
    global _material_turn
    _material_turn = not _material_turn
    if _material_turn and consume_one_pending_group_material(session_factory):
        return True
    owner = str(uuid.uuid4())
    claimed_id = claimed_generation = None
    with session_factory() as db:
        now = utcnow()
        candidates = (db.query(ChatRun.id, ChatRun.conversation_id).join(Conversation,
            Conversation.id == ChatRun.conversation_id).filter(
            Conversation.kind == 'group', ChatRun.execution_mode == 'group',
            or_(ChatRun.status == 'queued', and_(ChatRun.status == 'running',
                ChatRun.lease_expires_at <= now)))
            .order_by(ChatRun.id).limit(20).all())
        db.rollback()
        for run_id, conversation_id in candidates:
            conversation = _lock_group(db, conversation_id)
            if conversation is None:
                db.rollback(); continue
            run = db.query(ChatRun).filter_by(id=run_id).populate_existing().with_for_update().first()
            if run is None or run.execution_mode != 'group':
                db.rollback(); continue
            if run.status == 'running' and run.lease_expires_at and run.lease_expires_at <= utcnow():
                return _reject_unclaimable(db, conversation, run, 'run_interrupted_no_replay')
            if run.status != 'queued' or db.query(ChatRun.id).filter(
                    ChatRun.conversation_id == conversation.id, ChatRun.id != run.id,
                    ChatRun.agent_id == run.agent_id,
                    ChatRun.status == 'running').first():
                db.rollback(); continue
            request = db.query(GroupRequest).filter_by(id=run.group_request_id
                ).populate_existing().with_for_update().first()
            if request is None or request.status == 'cancelled':
                return _reject_unclaimable(db, conversation, run, 'request_cancelled', status='cancelled')
            spent = sum(value for (value,) in db.query(ChatRun.attempts).filter_by(
                group_request_id=request.id).all())
            if spent >= request.call_budget:
                return _reject_unclaimable(db, conversation, run, 'call_budget_exhausted')
            try:
                scope = validate_group_execution_scope(db, run)
                if not group_runtime_available(scope.get('runtime_name'), scope.get('model')):
                    return _reject_unclaimable(db, conversation, run, 'runtime_unavailable', status='blocked')
            except HTTPException:
                return _reject_unclaimable(db, conversation, run, 'scope_changed')
            run.status, run.lease_owner = 'running', owner
            run.lease_expires_at = utcnow() + datetime.timedelta(seconds=GROUP_LEASE_SECONDS)
            run.attempts += 1
            _request_status(db, run.group_request_id)
            event = record_chat_event(db, conversation.id, 'request.node.running', {
                'request_id': run.group_request_id, 'run_id': run.id, 'agent_id': run.agent_id})
            db.flush(); event_id = event.id
            claimed_id, claimed_generation = run.id, run.generation
            db.commit()
            from services.group_cache import notify_committed
            notify_committed(conversation.workspace_id, conversation.id, event_id)
            break
    if claimed_id is None:
        return consume_one_pending_group_material(session_factory)
    try:
        answer = execute_group_response(session_factory, claimed_id)
        from services.group_handoffs import parse_collaboration_action
        action = parse_collaboration_action(answer)
        with session_factory() as db:
            head = db.query(ChatRun).filter_by(id=claimed_id).first()
            conversation = _lock_group(db, head.conversation_id)
            if conversation is None:
                raise HTTPException(409, '群不存在')
            scope = validate_before_publication(db, claimed_id, head.scope_hash)
            run = db.query(ChatRun).filter_by(id=claimed_id,
                status='running', lease_owner=owner).populate_existing().with_for_update().first()
            if (run is None or run.generation != claimed_generation
                    or run.cancel_requested_at is not None or run.lease_expires_at <= utcnow()):
                raise HTTPException(409, '群运行租约已失效')
            if action is not None:
                from services.group_handoffs import apply_collaboration_action
                _, event = apply_collaboration_action(db, conversation, run, scope, action)
                _request_status(db, run.group_request_id)
                db.flush(); event_id = event.id
                db.commit()
                from services.group_cache import notify_committed
                notify_committed(conversation.workspace_id, conversation.id, event_id)
                return True
            reply_source = scope['resources']['message_ids'][0]
            if scope['resources'].get('handoff_question'):
                reply_source = scope['resources']['handoff_question']['id']
            if scope['resources'].get('handoff_answers'):
                reply_source = scope['resources']['handoff_answers'][-1]['id']
            message = Message(conversation_id=conversation.id, role='agent', agent_id=run.agent_id,
                sender_user_id=None, reply_to_message_id=reply_source,
                content=answer, status='done')
            db.add(message); db.flush()
            run.agent_message_id, run.status, run.finished_at = message.id, 'done', utcnow()
            run.lease_owner, run.lease_expires_at = None, None
            conversation.updated_at = utcnow()
            from services.group_handoffs import complete_agent_help
            complete_agent_help(db, conversation, run, message)
            _request_status(db, run.group_request_id)
            record_chat_event(db, conversation.id, 'message.created', {
                'message_id': message.id, 'sender_user_id': None, 'agent_id': run.agent_id})
            event = record_chat_event(db, conversation.id, 'request.node.done', {
                'request_id': run.group_request_id, 'run_id': run.id, 'agent_id': run.agent_id,
                'message_id': message.id})
            db.flush(); event_id = event.id
            db.commit()
        from services.group_cache import notify_committed
        notify_committed(conversation.workspace_id, conversation.id, event_id)
    except HTTPException as exc:
        _finalize_failure(session_factory, claimed_id, owner,
            'scope_changed' if exc.status_code == 409 else 'model_unavailable')
    except Exception:
        _finalize_failure(session_factory, claimed_id, owner, 'model_unavailable')
    return True
