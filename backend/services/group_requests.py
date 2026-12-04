"""Explicit group admission only. Isolated execution is a separate gate."""
import re
from fastapi import HTTPException
from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation_member import ConversationMember
from models.group_request import GroupRequest
from models.message import Message
from models.message_mention import MessageMention
from services.conversation_access import require_group_member,can_invoke_group_agent
from services.group_execution_scope import (freeze_group_execution_scope, scope_hash,
    validate_group_execution_scope, group_runtime_available)
from services.chat_events import record_chat_event
from time_utils import utcnow


def _serialize(db,request):
    from models.conversation_media import ConversationAttachment
    material_pending=bool(db.query(ConversationAttachment.id).filter_by(message_id=request.source_message_id).first()) \
        and not (request.route_json or {}).get('materials')
    material_failure=(request.route_json or {}).get('_material_failure')
    nodes=db.query(ChatRun).filter_by(group_request_id=request.id).order_by(ChatRun.id
        ).populate_existing().with_for_update().all()
    return {'id':request.id,'conversation_id':request.conversation_id,'source_message_id':request.source_message_id,
        'requester_user_id':request.requester_user_id,'status':request.status,'revision':request.revision,
        'nodes':[{'id':row.id,'agent_id':row.agent_id,'status':row.status,
                  'reason_code':(material_failure or 'attachment_parse_required' if material_pending else
                                 'model_connection_required' if row.runtime_name != 'hermes' and not (row.execution_scope_json or {}).get('model')
                                 else 'runtime_unavailable' if not group_runtime_available((row.execution_scope_json or {}).get('runtime_name'), (row.execution_scope_json or {}).get('model'))
                                 else 'confirmation_required' if request.status=='awaiting_confirmation'
                                 else 'runtime_qualification_required') if row.status=='blocked' else None}
                 for row in nodes]}


def create_request_for_message(db,conversation,actor,source,targets,*,material_pending=False,confirmed=False):
    """Create durable explicit @Agent nodes inside the caller's message transaction."""
    if not targets or len(targets)>8:
        raise HTTPException(422,'需要1到8个结构化Agent提及')
    for member in targets:
        if not can_invoke_group_agent(db,conversation.id,member.agent_id,actor,lock=True):
            raise HTTPException(404,'目标Agent不存在或调用授权已失效')
    request=GroupRequest(conversation_id=conversation.id,source_message_id=source.id,requester_user_id=actor['id'],
        context_cutoff_message_id=source.id,status='awaiting_material' if material_pending else 'awaiting_runtime')
    db.add(request);db.flush()
    has_queued=has_confirmation=False
    for member in targets:
        agent=db.query(Agent).filter_by(id=member.agent_id).populate_existing().with_for_update().one()
        run=ChatRun(conversation_id=conversation.id,group_request_id=request.id,trigger_message_id=source.id,
            caller_user_id=actor['id'],node_key=f'agent:{agent.id}',agent_id=agent.id,runtime_name=agent.runtime,
            execution_mode='group',status='blocked')
        db.add(run);db.flush()
        run.execution_scope_json=freeze_group_execution_scope(db,run)
        run.scope_hash=scope_hash(run.execution_scope_json)
        if group_runtime_available(run.runtime_name, run.execution_scope_json.get('model')) and not material_pending:
            if source.group_policy_mode=='suggest' and not confirmed:
                has_confirmation=True
            else:
                run.status='queued';has_queued=True
    if has_queued:request.status='queued'
    elif has_confirmation:request.status='awaiting_confirmation'
    db.flush()
    result=_serialize(db,request)
    event=record_chat_event(db,conversation.id,'request.created',{'request':result})
    db.flush()
    return result,event


def admit_group_request(db,conversation_id,actor,payload):
    conversation,_=require_group_member(db,conversation_id,actor,lock=True)
    if (set(payload)!={'source_message_id'} or type(payload.get('source_message_id')) is not int
            or payload['source_message_id']<1):
        raise HTTPException(422,'只接受已发送来源消息；身份和资源范围由服务端确定')
    source=db.query(Message).filter_by(id=payload['source_message_id'],conversation_id=conversation.id,
        sender_user_id=actor['id'],role='user',status='done').populate_existing().with_for_update().first()
    if source is None:
        raise HTTPException(404,'来源消息不存在')
    from models.conversation_media import ConversationAttachment
    if db.query(ConversationAttachment.id).filter_by(message_id=source.id).with_for_update().first():
        raise HTTPException(409,'附件材料尚未完成受控解析，不能作为纯文本请求执行')
    targets=db.query(ConversationMember).join(MessageMention,
        MessageMention.target_member_id==ConversationMember.id).filter(
        MessageMention.message_id==source.id,MessageMention.conversation_id==conversation.id,
        ConversationMember.conversation_id==conversation.id,ConversationMember.member_kind=='agent'
        ).order_by(ConversationMember.agent_id).populate_existing().with_for_update().all()
    if not targets or len(targets)>8:
        raise HTTPException(422,'需要1到8个结构化Agent提及')
    existing=db.query(GroupRequest).filter_by(conversation_id=conversation.id,source_message_id=source.id
        ).populate_existing().with_for_update().first()
    if existing:
        # A replay must not silently renew a revoked/expired scope or imply that
        # an old admission can execute under a newly granted delegation.
        nodes=db.query(ChatRun).filter_by(group_request_id=existing.id).populate_existing().with_for_update().all()
        for node in nodes:
            validate_group_execution_scope(db,node)
        return _serialize(db,existing),False
    result,event=create_request_for_message(db,conversation,actor,source,targets)
    workspace_id,event_id=conversation.workspace_id,event.id
    db.commit()
    from services.group_cache import notify_committed
    notify_committed(workspace_id,conversation_id,event_id)
    return result,True


def list_group_requests(db,conversation_id,actor,*,before_id=None,limit=50):
    require_group_member(db,conversation_id,actor,lock=True)
    query=db.query(GroupRequest).filter_by(conversation_id=conversation_id)
    if before_id is not None:
        query=query.filter(GroupRequest.id<before_id)
    requests=query.order_by(GroupRequest.id.desc()).limit(limit).populate_existing().with_for_update().all()
    return {'items':[_serialize(db,row) for row in requests],
            'next_before_id':requests[-1].id if len(requests)==limit else None}


def control_group_request(db, conversation_id, request_id, actor, payload, *, action):
    """Author-only CAS control. A repeated operation is read-only and side-effect free."""
    if (not isinstance(payload, dict) or set(payload) != {'revision', 'operation_id'}
            or type(payload['revision']) is not int or payload['revision'] < 1
            or not isinstance(payload['operation_id'], str)
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', payload['operation_id'])):
        raise HTTPException(422, '请求操作参数无效')
    conversation, _ = require_group_member(db, conversation_id, actor, lock=True)
    request = db.query(GroupRequest).filter_by(id=request_id, conversation_id=conversation.id
        ).populate_existing().with_for_update().first()
    if request is None:
        raise HTTPException(404, '群请求不存在')
    if request.requester_user_id != actor['id']:
        raise HTTPException(403, '只有原消息作者可操作请求')
    operation = {'action': action, 'id': payload['operation_id'], 'from_revision': payload['revision']}
    if (request.route_json or {}).get('_last_control') == operation:
        return _serialize(db, request)
    if request.revision != payload['revision']:
        raise HTTPException(409, '群请求版本已变化')
    nodes = db.query(ChatRun).filter_by(group_request_id=request.id).order_by(ChatRun.id
        ).populate_existing().with_for_update().all()
    if action == 'confirm':
        if request.status != 'awaiting_confirmation' or not nodes or any(row.status != 'blocked' for row in nodes):
            raise HTTPException(409, '群请求当前不可确认')
        # Current ACL/model and frozen 15-minute admission must still be valid.
        for row in nodes:
            scope = validate_group_execution_scope(db, row)
            if not group_runtime_available(scope.get('runtime_name'), scope.get('model')):
                raise HTTPException(409, '群内回复要求Agent具有可用的群聊模型连接')
        request.revision += 1
        db.flush()
        for row in nodes:
            previous = row.execution_scope_json
            row.execution_scope_json = freeze_group_execution_scope(db, row,
                expires_at=previous['expires_at'])
            row.scope_hash = scope_hash(row.execution_scope_json)
            row.status = 'queued'
        request.status = 'queued'
    elif action == 'cancel':
        if request.status in ('cancelled', 'done', 'failed'):
            raise HTTPException(409, '群请求当前不可取消')
        request.revision += 1
        db.flush()
        now = utcnow()
        for row in nodes:
            if row.status in ('done', 'failed', 'cancelled'):
                continue
            row.generation += 1
            row.status, row.cancel_requested_at, row.finished_at = 'cancelled', now, now
            row.lease_owner, row.lease_expires_at = None, None
        from models.group_run_handoff import GroupRunHandoff
        handoffs = db.query(GroupRunHandoff).filter_by(group_request_id=request.id
            ).populate_existing().with_for_update().all()
        for handoff in handoffs:
            if handoff.status in ('waiting_help', 'waiting_member'):
                handoff.status = 'cancelled'
        request.status = 'cancelled'
    else:
        raise ValueError('unknown group request control')
    request.route_json = {**(request.route_json or {}), '_last_control': operation}
    db.flush()
    result = _serialize(db, request)
    event = record_chat_event(db, conversation.id, f'request.{action}ed', {
        'request_id': request.id, 'revision': request.revision,
        'run_ids': [row.id for row in nodes]})
    db.flush(); event_id = event.id
    db.commit()
    from services.group_cache import notify_committed
    notify_committed(conversation.workspace_id, conversation.id, event_id)
    return result
