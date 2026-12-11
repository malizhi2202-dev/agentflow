"""One durable auto-routing decision per unmentioned human message."""
import datetime
import hashlib
import hmac
import uuid

from fastapi import HTTPException
from sqlalchemy import and_, or_

from models.chat_run import ChatRun
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from models.group_request import GroupRequest
from models.group_route_job import GroupRouteJob
from models.group_routing import GroupPolicy
from models.message import Message
from services.chat_events import record_chat_event
from services.conversation_access import can_invoke_group_agent, require_group_member
from services.group_auto_routing import _router_eligible
from services.group_requests import create_request_for_message
from services.workspaces import lock_workspace_for_admission
from time_utils import utcnow

ROUTE_LEASE_SECONDS = 180


def _lock_group(db, conversation_id):
    candidate = db.query(Conversation).filter_by(id=conversation_id, kind='group').first()
    if candidate is None:
        return None
    try:
        lock_workspace_for_admission(db, candidate.workspace_id)
    except ValueError:
        return None
    return db.query(Conversation).filter_by(id=conversation_id, kind='group').populate_existing().with_for_update().first()


def _finish(db, conversation, job, status, result=None):
    job.status, job.decision_json = status, result
    job.lease_owner, job.lease_expires_at = None, None
    job.updated_at = utcnow()
    event = record_chat_event(db, conversation.id, 'route.decided', {
        'job_id': job.id, 'source_message_id': job.source_message_id,
        'status': status, 'candidate_ids': (result or {}).get('candidate_ids', [])})
    db.flush(); event_id = event.id
    db.commit()
    from services.group_cache import notify_committed
    notify_committed(conversation.workspace_id, conversation.id, event_id)


def consume_one_auto_route(session_factory=None, *, inference=None):
    """Claim, classify once, persist result; a crashed paid call is not replayed."""
    if session_factory is None:
        from database import SessionLocal
        session_factory = SessionLocal
    owner, claimed = str(uuid.uuid4()), None
    with session_factory() as db:
        now = utcnow()
        candidates = (db.query(GroupRouteJob.id, GroupRouteJob.conversation_id)
            .filter(or_(GroupRouteJob.status == 'queued',
                and_(GroupRouteJob.status == 'running', GroupRouteJob.lease_expires_at <= now)))
            .order_by(GroupRouteJob.id).limit(20).all())
        db.rollback()
        for job_id, conversation_id in candidates:
            conversation = _lock_group(db, conversation_id)
            if conversation is None:
                db.rollback(); continue
            job = db.query(GroupRouteJob).filter_by(id=job_id, conversation_id=conversation_id
                ).populate_existing().with_for_update().first()
            if job is None:
                db.rollback(); continue
            if job.status == 'running' and job.lease_expires_at and job.lease_expires_at <= utcnow():
                _finish(db, conversation, job, 'interrupted_no_replay')
                return True
            if job.status != 'queued':
                db.rollback(); continue
            actor = {'id': job.requester_user_id, 'workspace_id': conversation.workspace_id}
            policy = db.query(GroupPolicy).filter_by(conversation_id=conversation.id
                ).populate_existing().with_for_update().first()
            try:
                require_group_member(db, conversation.id, actor, lock=True)
                current = bool(policy and policy.mode in ('auto', 'suggest')
                    and policy.revision == job.policy_revision
                    and policy.routing_agent_id == job.routing_agent_id
                    and policy.max_route_tokens == job.max_route_tokens
                    and _router_eligible(db, conversation, actor,
                        job.routing_agent_id, job.max_route_tokens))
            except HTTPException:
                current = False
            if not current:
                _finish(db, conversation, job, 'authorization_changed')
                return True
            job.status, job.lease_owner = 'running', owner
            job.lease_expires_at = utcnow() + datetime.timedelta(seconds=ROUTE_LEASE_SECONDS)
            job.attempts += 1
            job.updated_at = utcnow()
            db.commit()
            claimed = (job.id, conversation.id, conversation.workspace_id,
                job.source_message_id, job.requester_user_id,
                job.routing_agent_id, job.max_route_tokens, job.policy_revision, conversation.project_id)
            break
    if claimed is None:
        return False
    job_id, conversation_id, workspace_id, source_id, requester_id, router_id, budget, revision, project_id = claimed
    from services.group_dispatch import route_group_message
    from services.observability import TraceContext, current_context, observe_call
    route_context = TraceContext(trace_id=uuid.uuid5(uuid.NAMESPACE_URL, f'agentflow:group-route-job:{job_id}').hex,
        owner_id=requester_id, workspace_id=workspace_id, conversation_id=conversation_id,
        project_id=project_id, group_id=conversation_id, agent_id=router_id, run_id=f'route:{job_id}')
    captured = {}
    def decide():
        captured['context'] = current_context()
        return route_group_message(session_factory, conversation_id, source_id,
            {'id': requester_id, 'workspace_id': workspace_id},
            routing_agent_id=router_id, routing_budget_tokens=budget, inference=inference)
    try:
        result = observe_call(session_factory, context=route_context,
            source_key=f'group-route-job:{job_id}', kind='dispatch', name='group_route', call=decide)
    except HTTPException:
        result = {'status': 'authorization_changed', 'candidate_ids': [], 'executable': False}
    except Exception:
        result = {'status': 'routing_unavailable', 'candidate_ids': [], 'executable': False}
    with session_factory() as db:
        conversation = _lock_group(db, conversation_id)
        if conversation is None:
            return True
        job = db.query(GroupRouteJob).filter_by(id=job_id, status='running', lease_owner=owner
            ).populate_existing().with_for_update().first()
        if job is None:
            return True
        actor = {'id': requester_id, 'workspace_id': workspace_id}
        policy = db.query(GroupPolicy).filter_by(conversation_id=conversation_id
            ).populate_existing().with_for_update().first()
        source = db.query(Message).filter_by(id=source_id, conversation_id=conversation_id,
            sender_user_id=requester_id, role='user', status='done').populate_existing().with_for_update().first()
        try:
            require_group_member(db, conversation_id, actor, lock=True)
            current = bool(policy and policy.mode in ('auto', 'suggest') and policy.revision == revision
                and policy.routing_agent_id == router_id and policy.max_route_tokens == budget
                and source and source.group_policy_revision == revision
                and hmac.compare_digest(hashlib.sha256(source.content.encode()).hexdigest(),
                    job.source_content_hash)
                and _router_eligible(db, conversation, actor, router_id, budget))
        except HTTPException:
            current = False
        if not current or result.get('status') in ('authorization_changed', 'policy_changed'):
            _finish(db, conversation, job, 'authorization_changed')
            return True
        status = result.get('status', 'routing_unavailable')
        selected = result.get('candidate_ids') or []
        if status == 'selected' and policy.mode == 'auto' and len(selected) == 1:
            target_id = selected[0]
            member = db.query(ConversationMember).filter_by(conversation_id=conversation_id,
                member_kind='agent', agent_id=target_id, left_at=None
                ).populate_existing().with_for_update().first()
            if (member is None or not can_invoke_group_agent(db, conversation_id, target_id, actor, lock=True)
                    or not _router_eligible(db, conversation, actor, target_id, 1)):
                _finish(db, conversation, job, 'authorization_changed')
                return True
            request_result, request_event = create_request_for_message(db, conversation, actor,
                source, [member])
            request = db.query(GroupRequest).filter_by(id=request_result['id']).one()
            if captured.get('context'):
                from dataclasses import replace
                for child in db.query(ChatRun).filter_by(group_request_id=request.id):
                    context = replace(captured['context'], agent_id=child.agent_id, run_id=f'chat:{child.id}')
                    child.trace_context_json = context.to_dict()
            request.route_json = {'job_id': job.id, 'intent': result.get('intent'),
                'rule_id': result.get('rule_id'), 'candidate_ids': selected}
            if any(row.status != 'queued' for row in db.query(ChatRun).filter_by(group_request_id=request.id).all()):
                raise HTTPException(409, '自动路由目标运行资格已变化')
            status = 'dispatched'
        elif status == 'awaiting_confirmation':
            status = 'awaiting_confirmation'
        _finish(db, conversation, job, status, result)
    return True
