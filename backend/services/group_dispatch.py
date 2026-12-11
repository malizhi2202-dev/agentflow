"""Versioned group policy and explicitly saved local routing rules."""
import re
import json

from fastapi import HTTPException
from models.group_routing import GroupPolicy, GroupRoutingRule
from services.chat_events import record_chat_event
from services.conversation_access import can_invoke_group_agent, require_group_member
from time_utils import utcnow

MODES = frozenset({'mention_only', 'auto', 'suggest'})
INTENT = re.compile(r'^[a-z][a-z0-9_]{1,63}$')
MIME = re.compile(r'^[a-z0-9][a-z0-9.+-]{0,63}/[a-z0-9][a-z0-9.+-]{0,63}$')


def _policy(db, gid):
    return db.query(GroupPolicy).filter_by(conversation_id=gid
        ).populate_existing().with_for_update().first()


def _snapshot(row):
    return {'mode': row.mode if row else 'mention_only', 'revision': row.revision if row else 0}


def get_policy(db, gid, actor):
    require_group_member(db, gid, actor, lock=True)
    result = _snapshot(_policy(db, gid))
    db.rollback()
    return result


def _lock_policy(db, gid, actor, *, manage=False):
    require_group_member(db, gid, actor, manage=manage, lock=True)
    return db.query(GroupPolicy).filter_by(conversation_id=gid).populate_existing().with_for_update().first()


def _version(value, label):
    if type(value) is not int or value < 0:
        raise HTTPException(400, f'{label}必须是非负整数')
    return value


def _check_revision(row, value):
    if _version(value, '策略版本') != (row.revision if row else 0):
        raise HTTPException(409, '群策略版本已变化，请刷新后重试')


def set_policy(db, gid, actor, payload):
    row = _lock_policy(db, gid, actor, manage=True)
    _check_revision(row, payload.get('revision'))
    mode = payload.get('mode')
    if mode not in MODES:
        raise HTTPException(400, '群触发模式无效')
    if row is None:
        row = GroupPolicy(conversation_id=gid, mode=mode, revision=1, updated_by=actor['id'])
        db.add(row)
    else:
        row.mode, row.revision, row.updated_by, row.updated_at = mode, row.revision + 1, actor['id'], utcnow()
    record_chat_event(db, gid, 'group.policy.updated', {'revision': row.revision, 'mode': mode})
    db.commit()
    return _snapshot(row)


def _rule_dict(row, db, actor):
    return {'id': row.id, 'conversation_id': row.conversation_id, 'intent': row.intent,
        'mime_type': row.mime_type, 'target_agent_id': row.target_agent_id,
        'priority': row.priority, 'version': row.version, 'hit_count': row.hit_count,
        'created_by': row.created_by, 'updated_by': row.updated_by,
        'target_available': can_invoke_group_agent(db, row.conversation_id, row.target_agent_id, actor, lock=True)}


def list_rules(db, gid, actor):
    require_group_member(db, gid, actor, lock=True)
    policy = _snapshot(_policy(db, gid))
    rows = db.query(GroupRoutingRule).filter_by(conversation_id=gid, revoked_at=None).order_by(
        GroupRoutingRule.priority.desc(), GroupRoutingRule.id).populate_existing().with_for_update().all()
    result = {'policy_revision': policy['revision'], 'rules': [_rule_dict(row, db, actor) for row in rows]}
    db.rollback()
    return result


def _fields(payload, *, creating=False):
    allowed = {'intent', 'mime_type', 'target_agent_id', 'priority', 'policy_revision'}
    if not creating:
        allowed.add('version')
    if not isinstance(payload, dict) or set(payload) - allowed:
        raise HTTPException(400, '规则字段无效')
    fields = {}
    if creating or 'intent' in payload:
        value = payload.get('intent')
        if not isinstance(value, str) or not INTENT.fullmatch(value):
            raise HTTPException(400, 'intent必须为小写英文字母、数字或下划线')
        fields['intent'] = value
    if creating or 'mime_type' in payload:
        value = payload.get('mime_type')
        if value is not None and (not isinstance(value, str) or not MIME.fullmatch(value)):
            raise HTTPException(400, 'mime_type无效')
        fields['mime_type'] = value
    if creating or 'target_agent_id' in payload:
        value = payload.get('target_agent_id')
        if type(value) is not int or value < 1:
            raise HTTPException(400, '目标Agent无效')
        fields['target_agent_id'] = value
    if creating or 'priority' in payload:
        value = payload.get('priority', 50)
        if type(value) is not int or not 0 <= value <= 100:
            raise HTTPException(400, 'priority必须介于0到100')
        fields['priority'] = value
    return fields


def _authorized_target(db, gid, actor, target_agent_id):
    if not can_invoke_group_agent(db, gid, target_agent_id, actor, lock=True):
        raise HTTPException(409, '目标Agent不再是当前群可调用成员')


def _bump(db, gid, actor, policy):
    if policy is None:
        db.add(GroupPolicy(conversation_id=gid, mode='mention_only', revision=1,
            updated_by=actor['id']))
    else:
        policy.revision += 1
        policy.updated_by = actor['id']
        policy.updated_at = utcnow()


def _no_duplicate(db, gid, intent, mime_type, *, except_id=None):
    q = db.query(GroupRoutingRule.id).filter_by(conversation_id=gid, intent=intent,
        mime_type=mime_type, revoked_at=None)
    if except_id is not None:
        q = q.filter(GroupRoutingRule.id != except_id)
    if q.first():
        raise HTTPException(409, '同一意图及文件类型已有生效规则')


def create_rule(db, gid, actor, payload):
    policy = _lock_policy(db, gid, actor, manage=True)
    _check_revision(policy, payload.get('policy_revision'))
    fields = _fields(payload, creating=True)
    _authorized_target(db, gid, actor, fields['target_agent_id'])
    _no_duplicate(db, gid, fields['intent'], fields['mime_type'])
    rule = GroupRoutingRule(conversation_id=gid, **fields,
        created_by=actor['id'], updated_by=actor['id'])
    db.add(rule)
    db.flush()
    _bump(db, gid, actor, policy)
    record_chat_event(db, gid, 'group.rule.updated', {'rule_id': rule.id,
        'policy_revision': policy.revision if policy else 1})
    db.commit()
    return _rule_dict(rule, db, actor)


def change_rule(db, gid, rule_id, actor, payload, *, revoke=False):
    policy = _lock_policy(db, gid, actor, manage=True)
    _check_revision(policy, payload.get('policy_revision'))
    rule = db.query(GroupRoutingRule).filter_by(id=rule_id, conversation_id=gid,
        revoked_at=None).populate_existing().with_for_update().first()
    if rule is None:
        raise HTTPException(404, '群规则不存在')
    if _version(payload.get('version'), '规则版本') != rule.version:
        raise HTTPException(409, '规则版本已变化，请刷新后重试')
    if revoke:
        rule.revoked_at = utcnow()
    else:
        fields = _fields(payload)
        if not fields:
            raise HTTPException(400, '没有要修改的规则字段')
        target = fields.get('target_agent_id', rule.target_agent_id)
        _authorized_target(db, gid, actor, target)
        _no_duplicate(db, gid, fields.get('intent', rule.intent),
            fields.get('mime_type', rule.mime_type), except_id=rule.id)
        for key, value in fields.items():
            setattr(rule, key, value)
    rule.version += 1
    rule.updated_by = actor['id']
    rule.updated_at = utcnow()
    _bump(db, gid, actor, policy)
    record_chat_event(db, gid, 'group.rule.revoked' if revoke else 'group.rule.updated',
        {'rule_id': rule.id, 'policy_revision': policy.revision if policy else 1})
    db.commit()
    return None if revoke else _rule_dict(rule, db, actor)


def _route_result(status, reason_code=None, *, candidate_ids=None, needs_confirmation=False, **extra):
    # 此子合同只判断，不证明执行资格，更不排队或调用负责人。
    return {'status': status, 'reason_code': reason_code or status, 'candidate_ids': candidate_ids or [],
            'needs_confirmation': needs_confirmation, 'executable': False, **extra}


def _routing_snapshot(db, gid, message_id, actor, router_id, routing_budget_tokens=None):
    from models.agent import Agent
    from models.agent_grant import ConversationAgentGrant
    from models.conversation_member import ConversationMember
    from models.conversation_media import ConversationAttachment
    from models.group_model_connection import GroupAgentModelGrant, GroupModelConnection
    from models.group_request import GroupRequest
    from models.message import Message
    from models.message_mention import MessageMention
    from models.workspace import WorkspaceMember
    from services.group_policy import dispatch_policy
    conversation, caller = require_group_member(db, gid, actor, lock=True)
    source = db.query(Message).filter_by(id=message_id, conversation_id=gid).populate_existing().with_for_update().first()
    if source is None:
        raise HTTPException(404, '来源消息不存在')
    if source.role != 'user':
        return _route_result('no_action', 'non_human_source'), None
    if source.sender_user_id != actor['id']:
        raise HTTPException(404, '来源消息不存在')
    if source.status != 'done':
        return _route_result('waiting_source'), None
    policy_row = _policy(db, gid)
    policy = _snapshot(policy_row)
    if (source.group_policy_mode != policy['mode'] or source.group_policy_revision != policy['revision']):
        return _route_result('policy_changed'), None
    if routing_budget_tokens is not None and (type(routing_budget_tokens) is not int
            or not 1 <= routing_budget_tokens <= 1024 or policy_row is None
            or policy_row.routing_agent_id != router_id
            or policy_row.max_route_tokens != routing_budget_tokens):
        return _route_result('policy_changed'), None
    if source.mention_all:
        # Expanded notification recipients are not individually selected owners.
        # Bounded broadcast dispatch needs its own confirmation/budget contract.
        return _route_result('no_action', 'all_mention_pending'), None
    targets = db.query(ConversationMember).join(MessageMention,
        MessageMention.target_member_id == ConversationMember.id).filter(
        MessageMention.message_id == source.id, MessageMention.conversation_id == gid,
        ConversationMember.conversation_id == gid).populate_existing().with_for_update().all()
    explicit = [member.agent_id for member in targets if member.member_kind == 'agent']
    linked = None
    if source.reply_to_message_id:
        linked = db.query(GroupRequest).filter_by(conversation_id=gid,
            source_message_id=source.reply_to_message_id).populate_existing().with_for_update().first()
    trigger = dispatch_policy(policy['mode'], agent_mentioned=bool(explicit),
        human_mentioned=any(member.member_kind == 'user' for member in targets), linked_request=linked is not None)
    if trigger.source == 'none':
        return _route_result('no_action', 'human_mention' if targets else 'mention_only'), None
    if db.query(ConversationAttachment.id).filter_by(conversation_id=gid, message_id=source.id).with_for_update().first():
        return _route_result('waiting_material', 'attachment_scope_pending'), None
    if trigger.source == 'followup':
        return _route_result('followup_pending', request_id=linked.id,
            needs_confirmation=trigger.needs_confirmation), None

    members = db.query(ConversationMember).filter_by(conversation_id=gid, member_kind='agent', left_at=None
        ).order_by(ConversationMember.agent_id).limit(101).populate_existing().with_for_update().all()
    if len(members) > 100:
        return _route_result('routing_limit', 'too_many_group_agents'), None
    candidates, fences, models = [], [], {}
    router = db.get(Agent, router_id) if router_id is not None else None
    for member in members:
        if not can_invoke_group_agent(db, gid, member.agent_id, actor, lock=True):
            continue
        agent = db.query(Agent).filter_by(id=member.agent_id).populate_existing().with_for_update().one()
        if agent.status not in ('standby', 'running'):
            continue
        chat = db.query(ConversationAgentGrant).filter_by(conversation_id=gid, agent_id=agent.id,
            revoked_at=None).populate_existing().with_for_update().one()
        grant = db.query(GroupAgentModelGrant).filter_by(conversation_id=gid, agent_id=agent.id,
            revoked_at=None).populate_existing().with_for_update().first()
        from services.group_execution_scope import group_runtime_available
        if grant is None and agent.runtime == 'codex' and group_runtime_available('codex'):
            models[agent.id] = (None, {'model_slug': agent.model_name or '',
                                      'budget_tokens': 1024, 'runtime': 'codex'})
            candidates.append({'agent_id': agent.id, 'input_modalities': ['text'],
                'output_types': ['text'], 'tools': [], 'resources': [],
                'qualification': 'server_shared_codex'})
            if router is not None and router.owner_id == agent.owner_id == actor['id']:
                from services.agent_chat_tools import capabilities
                from services.group_action_tools import SUPPORTED
                allowlist = (agent.model_config_json or {}).get('group_tool_allowlist')
                candidates[-1].update(name=agent.name,
                    role=str(agent.role_def or agent.description or '')[:1000])
                if allowlist is None or (isinstance(allowlist, list)
                        and all(isinstance(name, str) for name in allowlist)):
                    candidates[-1]['tools'] = [row['name'] for row in capabilities(actor)
                        if row['name'] in SUPPORTED
                        and (allowlist is None or row['name'] in allowlist)]
            fences.append([agent.id, member.id, member.membership_version, chat.id,
                           chat.version, 'server_shared_codex', agent.model_name])
            continue
        if not grant:
            continue
        connection = db.query(GroupModelConnection).filter_by(id=grant.connection_id,
            owner_id=agent.owner_id, workspace_id=conversation.workspace_id,
            revoked_at=None, status='catalog_verified').populate_existing().with_for_update().first()
        if (not connection or grant.grantor_id != agent.owner_id or grant.chat_grant_version != chat.version
                or grant.connection_version != connection.version):
            continue
        models[agent.id] = (connection, {'model_slug': grant.model_slug, 'budget_tokens': grant.budget_tokens})
        # A chat grant does not authorize exporting owner-authored Agent metadata
        # to another owner's routing connection. Shared capability profiles are
        # a separate future contract; only fixed, implemented capabilities leave.
        candidates.append({'agent_id': agent.id,
            'input_modalities': ['text'], 'output_types': ['text'], 'tools': [], 'resources': [],
            'qualification': 'catalog_eligible_only'})
        fences.append([agent.id, member.id, member.membership_version, chat.id, chat.version,
                       grant.id, grant.version, connection.id, connection.version, grant.model_slug, grant.budget_tokens])
    if not candidates:
        return _route_result('no_candidates'), None
    if len(candidates) > 26:
        return _route_result('routing_limit', 'too_many_candidates'), None
    if explicit:
        if not set(explicit).issubset(models):
            return _route_result('target_unavailable'), None
        return _route_result('awaiting_confirmation' if trigger.needs_confirmation else 'explicit',
            candidate_ids=sorted(set(explicit)), needs_confirmation=trigger.needs_confirmation), None
    if router_id is None:
        return _route_result('routing_not_configured'), None
    if type(router_id) is not int or router_id not in models:
        return _route_result('router_unavailable'), None
    rules = db.query(GroupRoutingRule).filter_by(conversation_id=gid, revoked_at=None).order_by(
        GroupRoutingRule.priority.desc(), GroupRoutingRule.id).limit(101).populate_existing().with_for_update().all()
    if len(rules) > 100:
        return _route_result('routing_limit', 'too_many_rules'), None
    usable_rules = [{'id': row.id, 'version': row.version, 'intent': row.intent,
        'mime_type': row.mime_type, 'priority': row.priority, 'target_agent_id': row.target_agent_id}
        for row in rules if row.target_agent_id in models and row.mime_type in (None, 'text/plain')]
    workspace_member_id = db.query(WorkspaceMember.id).filter_by(workspace_id=conversation.workspace_id,
        user_id=actor['id']).with_for_update().scalar()
    payload = {'source': {'message_id': source.id, 'content': source.content, 'mime_type': 'text/plain'},
        'candidates': candidates, 'rules': usable_rules, 'request_ids': [linked.id] if linked else []}
    # Follow-ups such as "continue the previous goal" need the actual same-group
    # evidence, not guessed files. This bounded context is part of the fence, so
    # a changed/deleted source invalidates the inference before dispatch.
    history = []
    remaining = min(6000, max(0, 24000 - len(json.dumps(payload, ensure_ascii=False).encode('utf-8'))))
    for previous in db.query(Message).filter(Message.conversation_id == gid,
            Message.id < source.id, Message.status == 'done',
            Message.role.in_(['user', 'agent', 'assistant'])).order_by(Message.id.desc()).limit(6):
        if remaining <= 0:
            break
        content = previous.content.encode('utf-8')[:min(remaining, 4500)].decode('utf-8', 'ignore')
        history.append({'message_id': previous.id, 'role': previous.role, 'content': content})
        remaining -= len(content.encode('utf-8'))
    payload['recent_group_messages'] = list(reversed(history))
    fence = {'policy': policy, 'caller': [caller.id, caller.membership_version, workspace_member_id],
        'candidates': fences, 'payload': payload, 'router_id': router_id,
        'routing_budget_tokens': routing_budget_tokens,
        'reply_to_message_id': source.reply_to_message_id,
        'mentions': sorted(member.id for member in targets)}
    connection, model = models[router_id]
    from services.group_decision_binding import routing_binding_snapshot
    decision_binding,decision_fence=routing_binding_snapshot(db,conversation,actor,router_id)
    if decision_fence is not None:
        fence['decision_binding']=decision_fence
    if decision_binding is not None:
        model={**model,'decision_binding':decision_binding}
    import hashlib
    model={**model,'candidate_version':hashlib.sha256(json.dumps(
        {'candidates':fences,'rules':usable_rules},sort_keys=True,ensure_ascii=False).encode()).hexdigest()}
    if routing_budget_tokens is not None:
        model = {**model, 'budget_tokens': min(model['budget_tokens'], routing_budget_tokens)}
    return None, {'payload': payload, 'fence': fence, 'connection': connection, 'model': model,
                  'needs_confirmation': trigger.needs_confirmation,
                  'context':{'owner_id':actor['id'],'workspace_id':conversation.workspace_id,
                    'project_id':conversation.project_id,'conversation_id':gid,'group_id':gid,'agent_id':router_id}}


def _resolve_group_decision(value, snapshot):
    from services.decision_inference import validate_group_route
    validate_group_route(value)
    payload = snapshot['payload']
    allowed = {row['agent_id'] for row in payload['candidates']}
    if not set(value['candidate_ids']).issubset(allowed):
        raise ValueError('unknown candidate')
    if value['request_id'] is not None and value['request_id'] not in payload['request_ids']:
        raise ValueError('unknown request')
    intent = value['intent']
    common = {'intent': intent, 'reason': value['reason'], 'required_resources': value['required_resources']}
    if intent in ('no_action', 'material'):
        if value['candidate_ids'] or value['rule_intent'] or value['request_id'] or value['required_resources']:
            raise ValueError('non-action cannot assign work')
        return _route_result(intent, **common)
    if intent == 'clarify':
        return _route_result('clarify', **common)
    if intent == 'followup':
        if value['request_id'] is None:
            raise ValueError('missing request')
        return _route_result('followup_pending', request_id=value['request_id'], **common)
    selected, rule_id = value['candidate_ids'], None
    if value['rule_intent'] is not None:
        rules = [row for row in payload['rules'] if row['intent'] == value['rule_intent']]
        if not rules:
            raise ValueError('unknown rule intent')
        top = [row for row in rules if row['priority'] == rules[0]['priority']]
        selected = sorted({row['target_agent_id'] for row in top})
        if len(selected) == 1:
            rule_id = top[0]['id']
    if len(selected) != 1:
        return _route_result('clarify', 'ambiguous_target' if selected else 'missing_target', **common)
    if value['required_resources']:
        return _route_result('needs_resources', **common)
    confirmed = snapshot['needs_confirmation']
    return _route_result('awaiting_confirmation' if confirmed else 'selected',
        candidate_ids=selected, needs_confirmation=confirmed, rule_id=rule_id, **common)


def route_group_message(session_factory, conversation_id, message_id, actor, *, routing_agent_id=None,
                        routing_budget_tokens=None, inference=None):
    """只读判定服务。routing_agent_id须由未来显式群配置提供，绝不默认选代理。"""
    from services.decision_inference import infer_group_route
    from services.token_budgets import BudgetDenied
    from jsonschema import ValidationError
    from services.group_model_connections import _decrypt
    with session_factory() as db:
        result, snapshot = _routing_snapshot(db, conversation_id, message_id, actor, routing_agent_id,
            routing_budget_tokens)
        if result is not None:
            return result
        try:
            credential = (_decrypt(snapshot['connection'])
                          if snapshot['connection'] is not None else None)
        except HTTPException:
            return _route_result('routing_unavailable', 'credential_unavailable')
        # 不把ORM对象或锁带到推断阶段，也不把凭据写进候选/结果。
        snapshot.pop('connection')
    try:
        from services.observability import current_context,bind_context,TraceContext
        import uuid
        context=current_context() or TraceContext(trace_id=uuid.uuid4().hex,**snapshot['context'])
        def verify_before_call():
            with session_factory() as check_db:
                stopped,fresh=_routing_snapshot(check_db,conversation_id,message_id,actor,
                    routing_agent_id,routing_budget_tokens)
                if stopped is not None or fresh['fence']!=snapshot['fence']:
                    raise HTTPException(409,'群决策授权已变化')
        with bind_context(context):
            value = (inference(credential,snapshot['model'],snapshot['payload']) if inference
                else infer_group_route(credential,snapshot['model'],snapshot['payload'],verify=verify_before_call))
    except (ValueError, ValidationError):
        return _route_result('invalid_decision')
    except BudgetDenied as exc:
        reason = exc.reason if exc.reason in ('cumulative', 'concurrency', 'window') else 'unavailable'
        return _route_result('routing_unavailable', 'budget_' + reason)
    except HTTPException as exc:
        if exc.status_code in (403,404,409):
            return _route_result('authorization_changed')
        return _route_result('routing_unavailable','inference_failed')
    except Exception:
        return _route_result('routing_unavailable', 'inference_failed')
    with session_factory() as db:
        result, current = _routing_snapshot(db, conversation_id, message_id, actor, routing_agent_id,
            routing_budget_tokens)
        if result is not None or current['fence'] != snapshot['fence']:
            from services.decision_runtime import mark_route_outcome
            mark_route_outcome(value,'authorization_changed',session_factory=session_factory)
            return _route_result('authorization_changed')
        try:
            resolved=_resolve_group_decision(value, snapshot)
            from services.decision_runtime import mark_route_outcome
            mark_route_outcome(value,resolved['status'],resolved.get('candidate_ids'),session_factory=session_factory)
            return resolved
        except Exception:
            from services.decision_runtime import mark_route_outcome
            mark_route_outcome(value,'invalid_decision',session_factory=session_factory)
            return _route_result('invalid_decision')
