"""Strict model-proposed collaboration actions; no arbitrary model tools."""
import hashlib
import json
import re

from fastapi import HTTPException

from models.agent import Agent
from models.agent_grant import ConversationAgentGrant
from models.chat_run import ChatRun
from models.conversation_member import ConversationMember
from models.group_request import GroupRequest
from models.group_run_handoff import GroupRunHandoff
from models.message import Message
from models.message_mention import MessageMention
from models.workspace import WorkspaceMember
from services.chat_events import record_chat_event
from services.conversation_access import can_invoke_group_agent
from services.group_execution_scope import freeze_group_execution_scope, scope_hash, validate_group_execution_scope
from time_utils import utcnow


def parse_collaboration_action(answer):
    """Return None for ordinary prose; malformed action envelopes fail closed."""
    if not isinstance(answer, str):
        raise HTTPException(502, '群模型响应格式不可用')
    raw = answer.strip()
    if not raw.startswith('{'):
        return None
    try:
        value = json.loads(raw)
    except (ValueError, TypeError) as exc:
        if 'agentflow_action' in raw:
            raise HTTPException(502, '群协作动作格式无效') from exc
        return None
    if not isinstance(value, dict) or 'agentflow_action' not in value:
        return None
    kind = value['agentflow_action']
    common = {'agentflow_action', 'action_id', 'question'}
    if kind == 'request_agent_help':
        expected = common | {'target_agent_id'}
        valid_target = type(value.get('target_agent_id')) is int and value['target_agent_id'] > 0
    elif kind == 'ask_member':
        expected = common | {'target_user_id'}
        valid_target = isinstance(value.get('target_user_id'), str) and 1 <= len(value['target_user_id']) <= 64
    else:
        raise HTTPException(502, '群协作动作类型无效')
    if (set(value) != expected or not valid_target
            or not isinstance(value.get('action_id'), str)
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value['action_id'])
            or not isinstance(value.get('question'), str)
            or not 1 <= len(value['question'].strip()) <= 1000):
        raise HTTPException(502, '群协作动作字段无效')
    value['question'] = value['question'].strip()
    return value


def _target(db, conversation, caller, action):
    grant = workspace_member = None
    if action['agentflow_action'] == 'request_agent_help':
        target_id = action['target_agent_id']
        member = db.query(ConversationMember).filter_by(conversation_id=conversation.id,
            member_kind='agent', agent_id=target_id, left_at=None
            ).populate_existing().with_for_update().first()
        if member is None or not can_invoke_group_agent(db, conversation.id, target_id, caller, lock=True):
            raise HTTPException(409, '协作目标Agent当前不可调用')
        grant = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation.id,
            agent_id=target_id, revoked_at=None).populate_existing().with_for_update().first()
        if grant is None:
            raise HTTPException(409, '协作目标Agent授权已失效')
    else:
        from auth import get_user
        member = db.query(ConversationMember).filter_by(conversation_id=conversation.id,
            member_kind='user', user_id=action['target_user_id'], left_at=None
            ).populate_existing().with_for_update().first()
        workspace_member = (db.query(WorkspaceMember).filter_by(
            workspace_id=conversation.workspace_id, user_id=member.user_id
            ).populate_existing().with_for_update().first() if member else None)
        user = get_user(action['target_user_id'])
        if member is None or workspace_member is None or not user or not user.get('active', True):
            raise HTTPException(409, '协作目标成员当前不可用')
    return member, workspace_member, grant


def apply_collaboration_action(db, conversation, run, scope, action):
    """Called after publication fence while the group lock is held."""
    request = db.query(GroupRequest).filter_by(id=run.group_request_id,
        conversation_id=conversation.id).populate_existing().with_for_update().first()
    if request is None or request.status == 'cancelled' or run.status != 'running':
        raise HTTPException(409, '群协作请求已停止')
    incoming = db.query(GroupRunHandoff).filter_by(child_run_id=run.id
        ).populate_existing().with_for_update().first()
    depth = incoming.depth if incoming else 0
    if depth >= 2:
        raise HTTPException(409, '群协作深度已达上限')
    count = len(db.query(GroupRunHandoff.id).filter_by(group_request_id=request.id).with_for_update().all())
    if count >= request.call_budget:
        raise HTTPException(409, '群协作次数预算已耗尽')
    spent = sum(value for (value,) in db.query(ChatRun.attempts).filter_by(
        group_request_id=request.id).all())
    needed = 2 if action['agentflow_action'] == 'request_agent_help' else 1
    if spent + needed > request.call_budget:
        raise HTTPException(409, '群协作剩余模型调用预算不足')
    existing = db.query(GroupRunHandoff).filter_by(parent_run_id=run.id,
        action_id=action['action_id']).populate_existing().with_for_update().first()
    if existing is not None:
        raise HTTPException(409, '群协作动作已提交')
    caller = {'id': scope['caller_user_id'], 'workspace_id': conversation.workspace_id}
    member, target_workspace_member, target_grant = _target(db, conversation, caller, action)
    if member.member_kind == 'agent' and member.agent_id == run.agent_id:
        raise HTTPException(409, 'Agent不能请求自身接力')
    question = Message(conversation_id=conversation.id, role='agent', agent_id=run.agent_id,
        sender_user_id=None, reply_to_message_id=scope['resources']['message_ids'][0],
        content=action['question'], status='done')
    db.add(question); db.flush()
    db.add(MessageMention(conversation_id=conversation.id, message_id=question.id,
        target_member_id=member.id))
    kind = 'agent_help' if member.member_kind == 'agent' else 'member_ask'
    handoff = GroupRunHandoff(conversation_id=conversation.id, group_request_id=request.id,
        parent_run_id=run.id, action_id=action['action_id'], kind=kind,
        status='waiting_help' if kind == 'agent_help' else 'waiting_member',
        depth=depth+1, target_member_id=member.id,
        target_member_version=member.membership_version,
        target_workspace_member_id=target_workspace_member.id if target_workspace_member else None,
        target_grant_id=target_grant.id if target_grant else None,
        target_grant_version=target_grant.version if target_grant else None,
        question_message_id=question.id,
        question_hash=hashlib.sha256(question.content.encode()).hexdigest())
    db.add(handoff); db.flush()
    run.status = handoff.status
    run.lease_owner, run.lease_expires_at = None, None
    db.flush()
    if kind == 'agent_help':
        agent = db.query(Agent).filter_by(id=member.agent_id).populate_existing().with_for_update().one()
        child = ChatRun(conversation_id=conversation.id, group_request_id=request.id,
            trigger_message_id=request.source_message_id, caller_user_id=scope['caller_user_id'],
            node_key=f'help:{run.id}:{action["action_id"]}', agent_id=agent.id,
            runtime_name=agent.runtime, execution_mode='group', status='blocked')
        db.add(child); db.flush()
        handoff.child_run_id = child.id
        db.flush()
        child.execution_scope_json = freeze_group_execution_scope(db, child,
            expires_at=scope['expires_at'])
        child.scope_hash = scope_hash(child.execution_scope_json)
        from services.group_execution_scope import group_runtime_available
        if not group_runtime_available(child.runtime_name, child.execution_scope_json.get('model')):
            raise HTTPException(409, '协作目标Agent没有可用的群聊模型连接')
        child.status = 'queued'
    from services.observability_handoffs import link_handoff
    link_handoff(db, conversation, run, handoff, child if kind == 'agent_help' else None)
    conversation.updated_at = utcnow()
    db.flush()
    record_chat_event(db, conversation.id, 'message.created', {
        'message_id': question.id, 'sender_user_id': None, 'agent_id': run.agent_id})
    event = record_chat_event(db, conversation.id, 'request.handoff.created', {
        'request_id': request.id, 'parent_run_id': run.id, 'handoff_id': handoff.id,
        'kind': kind, 'target_member_id': member.id,
        'question_message_id': question.id, 'child_run_id': handoff.child_run_id})
    db.flush()
    return handoff, event


def complete_agent_help(db, conversation, child, answer_message):
    handoff = db.query(GroupRunHandoff).filter_by(child_run_id=child.id,
        conversation_id=conversation.id, status='waiting_help'
        ).populate_existing().with_for_update().first()
    if handoff is None:
        return None
    parent = db.query(ChatRun).filter_by(id=handoff.parent_run_id,
        group_request_id=child.group_request_id, status='waiting_help'
        ).populate_existing().with_for_update().first()
    request = db.query(GroupRequest).filter_by(id=child.group_request_id
        ).populate_existing().with_for_update().first()
    if parent is None or request is None or request.status == 'cancelled':
        raise HTTPException(409, '父请求已停止')
    handoff.answer_message_id = answer_message.id
    handoff.answer_hash = hashlib.sha256(answer_message.content.encode()).hexdigest()
    handoff.status, handoff.answered_at = 'answered', utcnow()
    db.flush()
    parent.generation += 1
    parent.execution_scope_json = freeze_group_execution_scope(db, parent,
        expires_at=parent.execution_scope_json['expires_at'])
    parent.scope_hash = scope_hash(parent.execution_scope_json)
    parent.status = 'queued'
    from services.observability_handoffs import link_handoff
    link_handoff(db, conversation, parent, handoff, child, returning=True)
    event = record_chat_event(db, conversation.id, 'request.handoff.answered', {
        'request_id': request.id, 'handoff_id': handoff.id,
        'answer_message_id': answer_message.id, 'parent_run_id': parent.id})
    db.flush()
    return event


def fail_agent_help(db, conversation, child, reason):
    handoff = db.query(GroupRunHandoff).filter_by(child_run_id=child.id,
        conversation_id=conversation.id, status='waiting_help'
        ).populate_existing().with_for_update().first()
    if handoff is None:
        return None
    parent = db.query(ChatRun).filter_by(id=handoff.parent_run_id,
        group_request_id=child.group_request_id, status='waiting_help'
        ).populate_existing().with_for_update().first()
    handoff.status = 'failed'
    if parent is not None:
        parent.status, parent.finished_at = 'failed', utcnow()
        # A grandchild failure must release every ancestor, not strand the
        # original requester behind a failed intermediate Agent.
        fail_agent_help(db, conversation, parent, 'child_failed')
    event = record_chat_event(db, conversation.id, 'request.handoff.failed', {
        'request_id': child.group_request_id, 'handoff_id': handoff.id,
        'child_run_id': child.id, 'reason_code': reason})
    db.flush()
    return event


def resume_member_reply(db, conversation, actor, reply_to_message_id, answer_message,
                        *, mentions, mention_all, attachments):
    """A normal group reply is still sent; only its exact target may resume work."""
    if reply_to_message_id is None or mentions or mention_all or attachments:
        return None
    handoff = db.query(GroupRunHandoff).filter_by(conversation_id=conversation.id,
        question_message_id=reply_to_message_id, kind='member_ask', status='waiting_member'
        ).populate_existing().with_for_update().first()
    if handoff is None:
        return None
    target = db.query(ConversationMember).filter_by(id=handoff.target_member_id,
        conversation_id=conversation.id, member_kind='user', user_id=actor['id'], left_at=None
        ).populate_existing().with_for_update().first()
    if target is None or target.membership_version != handoff.target_member_version:
        return None
    current_workspace_member = db.query(WorkspaceMember).filter_by(
        workspace_id=conversation.workspace_id, user_id=actor['id']
        ).populate_existing().with_for_update().first()
    if (current_workspace_member is None
            or current_workspace_member.id != handoff.target_workspace_member_id):
        return None
    parent = db.query(ChatRun).filter_by(id=handoff.parent_run_id, status='waiting_member'
        ).populate_existing().with_for_update().first()
    request = db.query(GroupRequest).filter_by(id=handoff.group_request_id
        ).populate_existing().with_for_update().first()
    if parent is None or request is None or request.status == 'cancelled':
        return None
    question = db.query(Message).filter_by(id=handoff.question_message_id,
        conversation_id=conversation.id, role='agent', agent_id=parent.agent_id,
        status='done').populate_existing().with_for_update().first()
    if (question is None or hashlib.sha256(question.content.encode()).hexdigest()
            != handoff.question_hash):
        handoff.status = 'failed'
        parent.status, parent.finished_at = 'failed', utcnow()
        from services.group_run_worker import _request_status
        _request_status(db, request.id)
        event = record_chat_event(db, conversation.id, 'request.handoff.failed', {
            'request_id': request.id, 'handoff_id': handoff.id,
            'reason_code': 'question_changed'})
        db.flush()
        return event
    try:
        validate_group_execution_scope(db, parent)
    except HTTPException:
        handoff.status = 'failed'
        parent.status, parent.finished_at = 'failed', utcnow()
        from services.group_run_worker import _request_status
        _request_status(db, request.id)
        event = record_chat_event(db, conversation.id, 'request.handoff.failed', {
            'request_id': request.id, 'handoff_id': handoff.id,
            'reason_code': 'scope_changed'})
        db.flush()
        return event
    handoff.answer_message_id = answer_message.id
    handoff.answer_hash = hashlib.sha256(answer_message.content.encode()).hexdigest()
    handoff.status, handoff.answered_at = 'answered', utcnow()
    db.flush()
    parent.generation += 1
    parent.execution_scope_json = freeze_group_execution_scope(db, parent,
        expires_at=parent.execution_scope_json['expires_at'])
    parent.scope_hash = scope_hash(parent.execution_scope_json)
    parent.status = 'queued'
    from services.group_run_worker import _request_status
    from services.observability_handoffs import link_handoff
    link_handoff(db, conversation, parent, handoff, returning=True)
    _request_status(db, request.id)
    event = record_chat_event(db, conversation.id, 'request.handoff.answered', {
        'request_id': request.id, 'handoff_id': handoff.id,
        'answer_message_id': answer_message.id, 'parent_run_id': parent.id})
    db.flush()
    return event
