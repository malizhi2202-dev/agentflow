"""Durable auto-routing configuration and admission; inference runs in a worker."""
import hashlib
from fastapi import HTTPException

from models.agent import Agent
from models.agent_grant import ConversationAgentGrant
from models.conversation_member import ConversationMember
from models.group_model_connection import GroupAgentModelGrant, GroupModelConnection
from models.group_route_job import GroupRouteJob
from models.group_routing import GroupPolicy
from services.chat_events import record_chat_event
from services.conversation_access import can_invoke_group_agent, require_group_member
from time_utils import utcnow


def _router_eligible(db, conversation, actor, agent_id, budget):
    if not can_invoke_group_agent(db, conversation.id, agent_id, actor, lock=True):
        return False
    agent = db.query(Agent).filter_by(id=agent_id).populate_existing().with_for_update().first()
    chat = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation.id,
        agent_id=agent_id, revoked_at=None).populate_existing().with_for_update().first()
    grant = db.query(GroupAgentModelGrant).filter_by(conversation_id=conversation.id,
        agent_id=agent_id, revoked_at=None).populate_existing().with_for_update().first()
    from services.group_execution_scope import group_runtime_available
    if grant is None and agent and chat and agent.runtime == 'codex' and group_runtime_available('codex'):
        return 1 <= budget <= 1024
    connection = (db.query(GroupModelConnection).filter_by(id=grant.connection_id,
        owner_id=agent.owner_id, workspace_id=conversation.workspace_id,
        status='catalog_verified', revoked_at=None).populate_existing().with_for_update().first()
        if grant and agent else None)
    return bool(agent and chat and grant and connection and budget <= grant.budget_tokens
        and grant.chat_grant_version == chat.version and grant.connection_version == connection.version
        and grant.grantor_id == agent.owner_id)


def get_routing_config(db, conversation_id, actor):
    conversation, _ = require_group_member(db, conversation_id, actor, lock=True)
    row = db.query(GroupPolicy).filter_by(conversation_id=conversation.id).populate_existing().with_for_update().first()
    result = {'conversation_id': conversation.id, 'mode': row.mode if row else 'mention_only',
        'revision': row.revision if row else 0,
        'routing_agent_id': row.routing_agent_id if row else None,
        'max_route_tokens': row.max_route_tokens if row else 0}
    result['target_available'] = bool(row and row.routing_agent_id and row.max_route_tokens
        and _router_eligible(db, conversation, actor, row.routing_agent_id, row.max_route_tokens))
    db.rollback()
    return result


def set_routing_config(db, conversation_id, actor, payload):
    conversation, _ = require_group_member(db, conversation_id, actor, manage=True, lock=True)
    if not isinstance(payload, dict) or set(payload) != {'policy_revision', 'routing_agent_id', 'max_route_tokens'}:
        raise HTTPException(400, '路由配置字段无效')
    row = db.query(GroupPolicy).filter_by(conversation_id=conversation.id).populate_existing().with_for_update().first()
    revision = row.revision if row else 0
    if type(payload['policy_revision']) is not int or payload['policy_revision'] != revision:
        raise HTTPException(409, '群策略版本已变化')
    agent_id, budget = payload['routing_agent_id'], payload['max_route_tokens']
    if agent_id is None:
        if budget != 0:
            raise HTTPException(400, '关闭路由时预算须为0')
    elif (type(agent_id) is not int or agent_id < 1 or type(budget) is not int
          or not 1 <= budget <= 1024):
        raise HTTPException(400, '路由 Agent 或预算无效')
    elif not _router_eligible(db, conversation, actor, agent_id, budget):
        raise HTTPException(409, '路由 Agent 当前无群模型授权或预算不足')
    if row is None:
        row = GroupPolicy(conversation_id=conversation.id, mode='mention_only',
            revision=1, updated_by=actor['id'], routing_agent_id=agent_id,
            max_route_tokens=budget)
        db.add(row)
    else:
        row.routing_agent_id, row.max_route_tokens = agent_id, budget
        row.revision += 1
        row.updated_by, row.updated_at = actor['id'], utcnow()
    event = record_chat_event(db, conversation.id, 'group.routing.updated', {
        'revision': row.revision, 'routing_agent_id': agent_id, 'max_route_tokens': budget})
    db.flush(); result = {'conversation_id': conversation.id, 'mode': row.mode,
        'revision': row.revision, 'routing_agent_id': agent_id,
        'max_route_tokens': budget, 'target_available': agent_id is not None}
    event_id, workspace_id = event.id, conversation.workspace_id
    db.commit()
    from services.group_cache import notify_committed
    notify_committed(workspace_id, conversation.id, event_id)
    return result


def enqueue_auto_route(db, conversation, actor, message, policy):
    """Called only after a no-mention human message is inserted in this transaction."""
    if not policy or policy.mode not in ('auto', 'suggest'):
        return None
    configured = policy.routing_agent_id is not None and 1 <= policy.max_route_tokens <= 1024
    job = GroupRouteJob(conversation_id=conversation.id, source_message_id=message.id,
        requester_user_id=actor['id'], source_content_hash=hashlib.sha256(message.content.encode()).hexdigest(),
        policy_revision=policy.revision,
        routing_agent_id=policy.routing_agent_id, max_route_tokens=policy.max_route_tokens,
        status='queued' if configured else 'awaiting_config')
    db.add(job); db.flush()
    event = record_chat_event(db, conversation.id, 'route.queued' if configured else 'route.awaiting_config', {
        'job_id': job.id, 'source_message_id': message.id})
    db.flush()
    return {'id': job.id, 'status': job.status, 'event_id': event.id}


def get_route_job(db, conversation_id, job_id, actor):
    conversation, _ = require_group_member(db, conversation_id, actor, lock=True)
    job = db.query(GroupRouteJob).filter_by(id=job_id, conversation_id=conversation.id
        ).populate_existing().with_for_update().first()
    if job is None:
        raise HTTPException(404, '路由任务不存在')
    result = _public_job(job)
    db.rollback()
    return result


def _public_job(job):
    return {'id': job.id, 'conversation_id': job.conversation_id,
        'source_message_id': job.source_message_id, 'requester_user_id': job.requester_user_id,
        'policy_revision': job.policy_revision, 'status': job.status,
        'candidate_ids': (job.decision_json or {}).get('candidate_ids', []),
        'reason_code': (job.decision_json or {}).get('reason_code', job.status),
        'needs_confirmation': job.status == 'awaiting_confirmation'}


def list_route_jobs(db, conversation_id, actor, *, before_id=None, limit=50, status=None):
    require_group_member(db, conversation_id, actor, lock=True)
    if status is not None and status not in ('queued', 'running', 'awaiting_config',
            'awaiting_confirmation', 'dispatched', 'no_action', 'clarify',
            'authorization_changed', 'interrupted_no_replay', 'routing_unavailable'):
        raise HTTPException(422, '路由状态无效')
    query = db.query(GroupRouteJob).filter_by(conversation_id=conversation_id)
    if before_id is not None:
        query = query.filter(GroupRouteJob.id < before_id)
    if status is not None:
        query = query.filter(GroupRouteJob.status == status)
    rows = query.order_by(GroupRouteJob.id.desc()).limit(limit).all()
    result = {'items': [_public_job(row) for row in rows],
        'next_before_id': rows[-1].id if len(rows) == limit else None}
    db.rollback()
    return result


def confirm_route_job(db, conversation_id, job_id, actor, payload):
    """Only the root human author can approve a suggested, still-current target."""
    import hashlib
    import hmac
    from models.conversation_member import ConversationMember
    from models.group_request import GroupRequest
    from models.message import Message
    from services.group_requests import create_request_for_message, _serialize
    conversation, _ = require_group_member(db, conversation_id, actor, lock=True)
    job = db.query(GroupRouteJob).filter_by(id=job_id, conversation_id=conversation.id
        ).populate_existing().with_for_update().first()
    if job is None:
        raise HTTPException(404, '路由任务不存在')
    if job.requester_user_id != actor['id']:
        raise HTTPException(403, '只有原消息作者可确认自动路由')
    if (not isinstance(payload, dict) or set(payload) != {'policy_revision'}
            or type(payload['policy_revision']) is not int
            or payload['policy_revision'] != job.policy_revision):
        raise HTTPException(409, '路由建议版本已变化')
    if job.status == 'dispatched':
        request = db.query(GroupRequest).filter_by(conversation_id=conversation.id,
            source_message_id=job.source_message_id).first()
        if request is not None and (request.route_json or {}).get('job_id') == job.id:
            return {'route_job_id': job.id, 'request': _serialize(db, request)}
    if job.status != 'awaiting_confirmation':
        raise HTTPException(409, '路由任务当前不可确认')
    policy = db.query(GroupPolicy).filter_by(conversation_id=conversation.id
        ).populate_existing().with_for_update().first()
    source = db.query(Message).filter_by(id=job.source_message_id, conversation_id=conversation.id,
        sender_user_id=actor['id'], role='user', status='done').populate_existing().with_for_update().first()
    if (policy is None or policy.mode != 'suggest' or policy.revision != job.policy_revision
            or policy.routing_agent_id != job.routing_agent_id or policy.max_route_tokens != job.max_route_tokens
            or source is None or not hmac.compare_digest(hashlib.sha256(source.content.encode()).hexdigest(),
                job.source_content_hash)):
        raise HTTPException(409, '路由配置或来源已变化，请重新发送')
    selected = (job.decision_json or {}).get('candidate_ids') or []
    if len(selected) != 1 or type(selected[0]) is not int:
        raise HTTPException(409, '路由结果需要澄清')
    target_id = selected[0]
    member = db.query(ConversationMember).filter_by(conversation_id=conversation.id,
        member_kind='agent', agent_id=target_id, left_at=None
        ).populate_existing().with_for_update().first()
    if (member is None or not _router_eligible(db, conversation, actor, job.routing_agent_id, job.max_route_tokens)
            or not _router_eligible(db, conversation, actor, target_id, 1)):
        raise HTTPException(409, '路由目标授权已失效')
    request_result, request_event = create_request_for_message(db, conversation, actor,
        source, [member], confirmed=True)
    request = db.query(GroupRequest).filter_by(id=request_result['id']).one()
    request.route_json = {'job_id': job.id, 'confirmed_by': actor['id'],
        'intent': (job.decision_json or {}).get('intent'), 'candidate_ids': selected}
    job.status, job.updated_at = 'dispatched', utcnow()
    event = record_chat_event(db, conversation.id, 'route.confirmed', {
        'job_id': job.id, 'request_id': request.id, 'confirmed_by': actor['id']})
    db.flush(); event_id = event.id
    db.commit()
    from services.group_cache import notify_committed
    notify_committed(conversation.workspace_id, conversation.id, event_id)
    return {'route_job_id': job.id, 'request': request_result}
