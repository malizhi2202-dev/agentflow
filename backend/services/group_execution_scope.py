"""Frozen group caller and text-only resources; never an execution qualification."""
import hashlib
import hmac
import json
import time
from fastapi import HTTPException
from models.agent import Agent, SUPPORTED_RUNTIMES
from models.agent_grant import ConversationAgentGrant
from models.conversation_member import ConversationMember
from models.group_request import GroupRequest
from models.group_model_connection import GroupAgentModelGrant, GroupModelConnection
from models.message import Message
from models.conversation_media import ConversationAttachment
from models.group_run_handoff import GroupRunHandoff
from models.workspace import WorkspaceMember
from services.conversation_access import require_group_member, can_invoke_group_agent


def scope_hash(scope):
    return hashlib.sha256(json.dumps(scope,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def group_runtime_available(runtime, model=None):
    # Hermes uses its isolated CLI for authorized task actions. Other Agent
    # runtimes use the frozen, tool-free group model connection, or the local
    # shared Codex CLI when server-shared runtimes are enabled.
    if runtime == 'hermes':
        from services.runtime_exec import enabled
        return enabled(runtime)
    if runtime == 'codex' and model is None:
        import config
        import shutil
        return bool(config.SERVER_SHARED_RUNTIMES_ENABLED and shutil.which(config.RSI_CLI_CODEX_BIN or 'codex'))
    return runtime in SUPPORTED_RUNTIMES and isinstance(model, dict)


def _handoff_resources(db, run, conversation, actor):
    result = {}
    incoming = db.query(GroupRunHandoff).filter_by(conversation_id=conversation.id,
        child_run_id=run.id).populate_existing().with_for_update().first()
    if incoming is not None:
        member = db.query(ConversationMember).filter_by(id=incoming.target_member_id,
            conversation_id=conversation.id, member_kind='agent', agent_id=run.agent_id,
            left_at=None).populate_existing().with_for_update().first()
        grant = db.query(ConversationAgentGrant).filter_by(id=incoming.target_grant_id,
            conversation_id=conversation.id, agent_id=run.agent_id,
            revoked_at=None).populate_existing().with_for_update().first()
        question = db.query(Message).filter_by(id=incoming.question_message_id,
            conversation_id=conversation.id, role='agent', status='done'
            ).populate_existing().with_for_update().first()
        parent = db.query(run.__class__).filter_by(id=incoming.parent_run_id,
            group_request_id=run.group_request_id).populate_existing().with_for_update().first()
        if (incoming.status != 'waiting_help' or member is None or grant is None
                or parent is None or parent.status != 'waiting_help'
                or member.membership_version != incoming.target_member_version
                or grant.version != incoming.target_grant_version
                or question is None or question.agent_id != parent.agent_id
                or hashlib.sha256(question.content.encode()).hexdigest() != incoming.question_hash
                or not can_invoke_group_agent(db, conversation.id, parent.agent_id, actor, lock=True)):
            raise HTTPException(409, 'Agent协作来源或目标已失效')
        result['handoff_question'] = {'id': question.id,
            'hash': incoming.question_hash, 'handoff_id': incoming.id,
            'target_member_version': incoming.target_member_version,
            'target_grant_version': incoming.target_grant_version}
    answers = db.query(GroupRunHandoff).filter_by(conversation_id=conversation.id,
        parent_run_id=run.id, status='answered').order_by(GroupRunHandoff.id
        ).populate_existing().with_for_update().all()
    if answers:
        result['handoff_answers'] = []
    for handoff in answers:
        member = db.query(ConversationMember).filter_by(id=handoff.target_member_id,
            conversation_id=conversation.id, left_at=None).populate_existing().with_for_update().first()
        answer = db.query(Message).filter_by(id=handoff.answer_message_id,
            conversation_id=conversation.id, status='done').populate_existing().with_for_update().first()
        if (member is None or member.membership_version != handoff.target_member_version
                or answer is None or hashlib.sha256(answer.content.encode()).hexdigest() != handoff.answer_hash):
            raise HTTPException(409, '协作答复已失效')
        if handoff.kind == 'agent_help':
            grant = db.query(ConversationAgentGrant).filter_by(id=handoff.target_grant_id,
                conversation_id=conversation.id, agent_id=member.agent_id,
                revoked_at=None).populate_existing().with_for_update().first()
            if (member.member_kind != 'agent' or answer.role != 'agent' or answer.agent_id != member.agent_id
                    or grant is None or grant.version != handoff.target_grant_version):
                raise HTTPException(409, 'Agent协作答复授权已失效')
        else:
            workspace_member = db.query(WorkspaceMember).filter_by(
                workspace_id=conversation.workspace_id, user_id=member.user_id
                ).populate_existing().with_for_update().first()
            if (member.member_kind != 'user' or answer.role != 'user' or answer.sender_user_id != member.user_id
                    or workspace_member is None or workspace_member.id != handoff.target_workspace_member_id):
                raise HTTPException(409, '真人协作答复授权已失效')
        result['handoff_answers'].append({'id': answer.id, 'hash': handoff.answer_hash,
            'handoff_id': handoff.id, 'kind': handoff.kind,
            'target_member_version': handoff.target_member_version,
            'target_grant_version': handoff.target_grant_version,
            'target_workspace_member_id': handoff.target_workspace_member_id})
    return result


def freeze_group_execution_scope(db, run, *, expires_at=None):
    actor={'id':run.caller_user_id,'workspace_id':None}
    from models.conversation import Conversation
    conversation=db.query(Conversation).filter_by(id=run.conversation_id,kind='group').first()
    if not conversation:
        raise HTTPException(404,'群请求不存在')
    actor['workspace_id']=conversation.workspace_id
    conversation,member=require_group_member(db,conversation.id,actor,lock=True)
    request=db.query(GroupRequest).filter_by(id=run.group_request_id,conversation_id=conversation.id,
        requester_user_id=actor['id']).populate_existing().with_for_update().first()
    if not request or run.trigger_message_id != request.source_message_id:
        raise HTTPException(404,'群请求不存在')
    source=db.query(Message).filter_by(id=request.source_message_id,conversation_id=conversation.id,
        sender_user_id=actor['id'],role='user').populate_existing().with_for_update().first()
    if not source or not can_invoke_group_agent(db,conversation.id,run.agent_id,actor,lock=True):
        raise HTTPException(404,'群请求不存在或授权已失效')
    agent=db.query(Agent).filter_by(id=run.agent_id).populate_existing().with_for_update().one()
    if agent.runtime != run.runtime_name or run.user_message_id is not None:
        raise HTTPException(409,'运行身份已变更')
    grant=db.query(ConversationAgentGrant).filter_by(conversation_id=conversation.id,agent_id=agent.id
        ).populate_existing().with_for_update().one()
    agent_member=db.query(ConversationMember).filter_by(conversation_id=conversation.id,agent_id=agent.id
        ).populate_existing().with_for_update().one()
    workspace_member=db.query(WorkspaceMember).filter_by(workspace_id=conversation.workspace_id,user_id=actor['id']
        ).populate_existing().with_for_update().one()
    model=None
    model_grant=db.query(GroupAgentModelGrant).filter_by(conversation_id=conversation.id,
        agent_id=agent.id,revoked_at=None).populate_existing().with_for_update().first()
    if model_grant:
        connection=db.query(GroupModelConnection).filter_by(id=model_grant.connection_id,
            owner_id=agent.owner_id,workspace_id=conversation.workspace_id,
            revoked_at=None,status='catalog_verified').populate_existing().with_for_update().first()
        if (connection and model_grant.chat_grant_version==grant.version
                and model_grant.connection_version==connection.version
                and model_grant.grantor_id==agent.owner_id):
            model={'grant_id':model_grant.id,'grant_version':model_grant.version,
                'connection_id':connection.id,'connection_version':connection.version,
                'model_slug':model_grant.model_slug,'budget_tokens':model_grant.budget_tokens}
    resources={'message_ids':[source.id],'tool_ids':[],
        'project_ids':[conversation.project_id] if conversation.project_id is not None else [],'paths':[]}
    from services.group_task_context import task_context
    context = task_context(db, conversation, source.content)
    if context:
        resources['task_context'] = context
    attachments=db.query(ConversationAttachment).filter_by(conversation_id=conversation.id,
        message_id=source.id).order_by(ConversationAttachment.id).populate_existing().with_for_update().all()
    if attachments:
        if any(row.status!='uploaded' for row in attachments):
            raise HTTPException(409,'附件已失效')
        resources['attachments']=[{'id':row.id,'sha256':row.sha256,'content_type':row.content_type,
            'size_bytes':row.size_bytes} for row in attachments]
    materials=(request.route_json or {}).get('materials')
    if materials is not None:
        if (not attachments or not isinstance(materials,list) or len(materials)!=len(attachments)
                or any(not isinstance(item,dict) or item.get('attachment_id')!=row.id
                    or item.get('source_sha256')!=row.sha256 or not isinstance(item.get('text'),str)
                    or len(item['text'].encode('utf-8'))>20*1024
                    for item,row in zip(materials,attachments))):
            raise HTTPException(409,'附件材料已变更')
        resources['material_hash']=scope_hash(materials)
    resources.update(_handoff_resources(db,run,conversation,actor))
    return {'version':1,'request_id':request.id,'request_revision':request.revision,'run_id':run.id,
        'conversation_id':conversation.id,'workspace_id':conversation.workspace_id,'caller_user_id':actor['id'],
        'workspace_member_id':workspace_member.id,'member_id':member.id,'member_version':member.membership_version,
        'agent_id':agent.id,'agent_member_id':agent_member.id,'agent_member_version':agent_member.membership_version,
        'grant_id':grant.id,'grant_version':grant.version,'runtime_name':run.runtime_name,
        'source_content_hash':hashlib.sha256(source.content.encode()).hexdigest(),
        'model':model,
        'agent_action_policy': (agent.model_config_json or {}).get('group_tool_allowlist'),
        'resources':resources,
        'expires_at':expires_at if expires_at is not None else int(time.time())+900}


def validate_group_execution_scope(db,run):
    """Recheck before execution AND publication; successful return grants no sandbox bypass."""
    scope=run.execution_scope_json
    if (not isinstance(scope,dict) or not isinstance(run.scope_hash,str)
            or not hmac.compare_digest(scope_hash(scope),run.scope_hash)
            or type(scope.get('expires_at')) is not int or scope['expires_at']<=int(time.time())):
        raise HTTPException(409,'执行范围已失效，请重新确认请求')
    current=freeze_group_execution_scope(db,run,expires_at=scope['expires_at'])
    if current != scope:
        raise HTTPException(409,'成员或授权范围已变更，请重新确认请求')
    return current
