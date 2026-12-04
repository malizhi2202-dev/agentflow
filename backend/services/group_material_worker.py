"""Durably prepare bounded group document text before any Agent model call."""
import time
import uuid

from fastapi import HTTPException
from sqlalchemy import or_

from models.chat_run import ChatRun
from models.conversation import Conversation
from models.conversation_media import ConversationAttachment
from models.group_request import GroupRequest
from models.message import Message
from services.chat_events import record_chat_event
from services.conversation_media import parse_group_attachment
from services.group_execution_scope import freeze_group_execution_scope, scope_hash, validate_group_execution_scope
from services.group_material_prompt import MaterialError, build_document_material
from time_utils import utcnow


_DOCUMENT_MIMES = {'application/pdf', 'text/plain', 'text/markdown'}


def _reason(content_type, filename):
    if content_type in _DOCUMENT_MIMES:
        return None
    if content_type == 'application/octet-stream' and filename.lower().endswith(
            ('.docx', '.xlsx', '.csv', '.json', '.md', '.txt')):
        return None
    if content_type.startswith('image/'):
        return 'visual_understanding_required'
    if content_type.startswith('audio/'):
        return 'speech_unqualified'
    if content_type.startswith('video/'):
        return 'video_understanding_required'
    return 'unsupported_material'


def _notify(workspace_id, conversation_id, event_id):
    from services.group_cache import notify_committed
    notify_committed(workspace_id, conversation_id, event_id)


def consume_one_pending_group_material(session_factory=None):
    """Claim one request, parse outside locks, then recheck every source/version."""
    if session_factory is None:
        from database import SessionLocal
        session_factory = SessionLocal
    from services.group_run_worker import _lock_group
    owner = str(uuid.uuid4())
    selected = None
    with session_factory() as db:
        now = time.time()
        candidates = db.query(GroupRequest.id, GroupRequest.conversation_id).join(Conversation,
            Conversation.id == GroupRequest.conversation_id).filter(
            Conversation.kind == 'group', GroupRequest.status.in_(('awaiting_material', 'preprocessing'))
        ).order_by(GroupRequest.id).limit(20).all()
        db.rollback()
        for request_id, conversation_id in candidates:
            conversation = _lock_group(db, conversation_id)
            if conversation is None:
                db.rollback(); continue
            request = db.query(GroupRequest).filter_by(id=request_id,
                conversation_id=conversation_id).populate_existing().with_for_update().first()
            if request is None or request.status not in ('awaiting_material', 'preprocessing'):
                db.rollback(); continue
            current_claim = (request.route_json or {}).get('_material_claim') or {}
            if (request.status == 'preprocessing' and isinstance(current_claim.get('expires_at'), (int, float))
                    and current_claim['expires_at'] > now):
                db.rollback(); continue
            source = db.query(Message).filter_by(id=request.source_message_id,
                conversation_id=conversation_id, sender_user_id=request.requester_user_id,
                role='user').populate_existing().with_for_update().first()
            attachments = db.query(ConversationAttachment).filter_by(conversation_id=conversation_id,
                message_id=request.source_message_id).order_by(ConversationAttachment.id
                ).populate_existing().with_for_update().all()
            if source is None or not attachments or len(attachments) > 10:
                db.rollback(); continue
            request.status = 'preprocessing'
            request.route_json = {**(request.route_json or {}), '_material_claim': {
                'owner': owner, 'expires_at': now + 180}}
            event = record_chat_event(db, conversation_id, 'request.material.processing', {
                'request_id': request.id})
            db.flush(); event_id = event.id
            selected = (request.id, conversation_id, conversation.workspace_id,
                request.requester_user_id, source.content,
                [(row.id, row.sha256, row.content_type, row.filename, row.status) for row in attachments])
            db.commit(); _notify(conversation.workspace_id, conversation_id, event_id)
            break
    if selected is None:
        return False
    request_id, conversation_id, workspace_id, requester_id, source_text, frozen = selected
    failure = None
    materials = []
    try:
        if any(status != 'uploaded' for _id, _sha, _mime, _name, status in frozen):
            raise MaterialError('attachment_deleted')
        from services.group_openai_responses import MAX_INPUT_BYTES
        allowance = MAX_INPUT_BYTES - len(source_text.encode('utf-8')) - 1024
        per_file = min(8192, (allowance - 2 * (len(frozen) - 1)) // len(frozen))
        if per_file < 512:
            raise MaterialError('material_limit')
        actor = {'id': requester_id, 'workspace_id': workspace_id}
        for attachment_id, digest, mime, filename, _status in frozen:
            reason = _reason(mime, filename)
            if reason:
                raise MaterialError(reason)
            parsed = parse_group_attachment(session_factory, conversation_id, attachment_id, actor)
            material = build_document_material(parsed, max_bytes=per_file)
            if material['source_sha256'] != digest or not material['executable_text']:
                raise MaterialError('visual_understanding_required' if material['coverage'] == 'requires_vision'
                    else 'document_has_no_text')
            materials.append(material)
    except HTTPException:
        failure = 'source_or_permission_changed'
    except MaterialError as exc:
        failure = str(exc) if str(exc) in {'attachment_deleted', 'material_limit', 'visual_understanding_required',
            'speech_unqualified', 'video_understanding_required', 'unsupported_material', 'document_has_no_text'} \
            else 'document_parse_failed'
    except Exception:
        failure = 'document_parse_failed'
    with session_factory() as db:
        conversation = _lock_group(db, conversation_id)
        if conversation is None:
            return True
        request = db.query(GroupRequest).filter_by(id=request_id,
            conversation_id=conversation_id).populate_existing().with_for_update().first()
        claim = (request.route_json or {}).get('_material_claim') if request else None
        if (request is None or request.status != 'preprocessing' or not isinstance(claim, dict)
                or claim.get('owner') != owner):
            db.rollback(); return True
        current = db.query(ConversationAttachment).filter_by(conversation_id=conversation_id,
            message_id=request.source_message_id).order_by(ConversationAttachment.id
            ).populate_existing().with_for_update().all()
        if [(row.id, row.sha256, row.content_type, row.filename, row.status) for row in current] != frozen:
            failure = 'source_or_permission_changed'
        nodes = db.query(ChatRun).filter_by(group_request_id=request.id).order_by(ChatRun.id
            ).populate_existing().with_for_update().all()
        if not nodes or any(row.status != 'blocked' for row in nodes):
            failure = 'request_changed'
        if failure is None:
            try:
                for row in nodes:
                    validate_group_execution_scope(db, row)
            except HTTPException:
                failure = 'source_or_permission_changed'
        request.revision += 1
        route = {key: value for key, value in (request.route_json or {}).items()
            if key not in ('_material_claim', '_material_failure', 'materials')}
        if failure:
            request.status = 'needs_attention'
            route['_material_failure'] = failure
        else:
            route['materials'] = materials
            request.route_json = route
            db.flush()
            queued = False
            for row in nodes:
                old_scope = row.execution_scope_json or {}
                row.execution_scope_json = freeze_group_execution_scope(db, row,
                    expires_at=old_scope.get('expires_at'))
                row.scope_hash = scope_hash(row.execution_scope_json)
                from services.group_execution_scope import group_runtime_available
                if group_runtime_available(row.runtime_name, (row.execution_scope_json or {}).get('model')) and not (db.get(Message, request.source_message_id).group_policy_mode == 'suggest'):
                    row.status = 'queued'; queued = True
            request.status = 'queued' if queued else ('awaiting_confirmation' if
                db.get(Message, request.source_message_id).group_policy_mode == 'suggest'
                and any(group_runtime_available(row.runtime_name, (row.execution_scope_json or {}).get('model')) for row in nodes) else 'awaiting_runtime')
        request.route_json = route
        event = record_chat_event(db, conversation_id,
            'request.material.failed' if failure else 'request.material.ready', {
            'request_id': request.id, 'revision': request.revision,
            'reason_code': failure if failure else None})
        db.flush(); event_id = event.id
        db.commit()
    _notify(workspace_id, conversation_id, event_id)
    return True
