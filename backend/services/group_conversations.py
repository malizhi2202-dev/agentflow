"""Group lifecycle uses existing conversations with explicit member identities."""
from fastapi import HTTPException
from sqlalchemy import func, or_
from models.agent import Agent
from models.agent_grant import ConversationAgentGrant
from models.conversation import Conversation
from models.conversation_member import ConversationMember, ConversationMemberState
from models.workspace import WorkspaceMember
from models.chat_event import ChatEvent
from models.message import Message
from models.message_mention import MessageMention
from services.conversation_access import can_invoke_group_agent, require_group_member, require_workspace_member
from services.chat_agent_access import can_invoke_chat_agent
from time_utils import utcnow


def member_dict(row):
    return {key: getattr(row, key) for key in ('id', 'conversation_id', 'member_kind',
        'user_id', 'agent_id', 'role', 'membership_version', 'joined_at', 'left_at')}


def create_group(db, actor, title):
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
        raise HTTPException(400, '群名称必须为1到120个字符')
    actor = require_workspace_member(db, actor, lock=True)
    conversation = Conversation(kind='group', agent_id=None, owner_id=actor['id'],
        workspace_id=actor['workspace_id'], channel_type='web', title=title.strip())
    db.add(conversation)
    db.flush()
    db.add(ConversationMember(conversation_id=conversation.id, member_kind='user',
        user_id=actor['id'], role='owner'))
    db.flush()
    db.add(ConversationMemberState(conversation_id=conversation.id, user_id=actor['id']))
    db.commit()
    return conversation.to_dict()


def list_groups(db, actor):
    actor = require_workspace_member(db, actor)
    rows = (db.query(Conversation).join(ConversationMember,
        ConversationMember.conversation_id == Conversation.id).filter(
            Conversation.kind == 'group', Conversation.archived_at.is_(None),
            Conversation.workspace_id == actor['workspace_id'],
            ConversationMember.member_kind == 'user', ConversationMember.user_id == actor['id'],
            ConversationMember.left_at.is_(None)).order_by(Conversation.updated_at.desc(),
                                                          Conversation.id.desc()).all())
    return [row.to_dict() for row in rows]


def delete_group(db, conversation_id, actor):
    conversation, member = require_group_member(db, conversation_id, actor, manage=True, lock=True)
    if member.role != 'owner' or conversation.owner_id != actor['id']:
        raise HTTPException(403, '只有群主可以删除群')
    if conversation.archived_at is None:
        now = utcnow()
        conversation.archived_at = now
        conversation.updated_at = now
        # Fence queued and running workers before hiding the group.
        from models.group_request import GroupRequest
        from models.chat_run import ChatRun
        requests = db.query(GroupRequest).filter_by(conversation_id=conversation_id).with_for_update().all()
        for request in requests:
            if request.status not in ('done', 'failed', 'cancelled'):
                request.status = 'cancelled'
                request.revision += 1
        runs = db.query(ChatRun).filter_by(conversation_id=conversation_id).with_for_update().all()
        for run in runs:
            if run.status not in ('done', 'failed', 'cancelled'):
                run.generation += 1
                run.status, run.cancel_requested_at, run.finished_at = 'cancelled', now, now
                run.lease_owner, run.lease_expires_at = None, None
        db.query(ConversationAgentGrant).filter_by(conversation_id=conversation_id,
            revoked_at=None).update({'revoked_at': now, 'version': ConversationAgentGrant.version + 1},
                                    synchronize_session=False)
        from services.chat_events import record_chat_event
        # Event allocation reloads the conversation with populate_existing.
        # Session autoflush is disabled, so persist the archive before that reload.
        db.flush()
        event = record_chat_event(db, conversation_id, 'group.deleted',
                                  {'conversation_id': conversation_id})
        db.commit()
        from services import group_cache
        group_cache.notify_committed(conversation.workspace_id, conversation_id, event.id)


def list_members(db, conversation_id, actor):
    require_group_member(db, conversation_id, actor)
    return [member_dict(row) for row in db.query(ConversationMember).filter_by(
        conversation_id=conversation_id, left_at=None).order_by(ConversationMember.id).all()]


def list_agent_grants(db, conversation_id, actor):
    require_group_member(db, conversation_id, actor)
    rows = db.query(ConversationAgentGrant).filter_by(
        conversation_id=conversation_id, revoked_at=None).order_by(ConversationAgentGrant.id).all()
    return [{'agent_id': row.agent_id, 'capabilities': ['chat'], 'status': 'authorized',
             'version': row.version} for row in rows
            if can_invoke_group_agent(db, conversation_id, row.agent_id, actor)]


def add_member(db, conversation_id, actor, payload):
    conversation, _ = require_group_member(db, conversation_id, actor, manage=True, lock=True)
    kind = payload.get('member_kind')
    user_id, agent_id = payload.get('user_id'), payload.get('agent_id')
    if kind == 'user' and isinstance(user_id, str) and user_id and agent_id is None:
        from auth import get_user
        user = get_user(user_id)
        if (not user or not user.get('active', True) or not db.query(WorkspaceMember.id).filter_by(
                workspace_id=conversation.workspace_id, user_id=user_id).first()):
            raise HTTPException(404, '工作区成员不存在')
        identity = {'user_id': user_id}
    elif kind == 'agent' and type(agent_id) is int and agent_id > 0 and user_id is None:
        agent = db.query(Agent).filter_by(id=agent_id).populate_existing().with_for_update().first()
        if (not can_invoke_chat_agent(db, agent, actor, conversation.workspace_id)
                or agent.workspace_id not in (None, conversation.workspace_id)
                or agent.status in ('disabled', 'archived') or agent.system_key is not None):
            raise HTTPException(404, 'Agent不可用')
        if agent.owner_id != actor['id']:
            raise HTTPException(409, '请由 Agent 拥有者将其加入群；入群即开放群内调用')
        identity = {'agent_id': agent_id}
    else:
        raise HTTPException(400, '成员身份必须为一个用户或Agent')
    member = db.query(ConversationMember).filter_by(conversation_id=conversation_id,
        member_kind=kind, **identity).populate_existing().with_for_update().first()
    if member is None:
        member = ConversationMember(conversation_id=conversation_id, member_kind=kind, **identity)
        db.add(member)
        db.flush()
        if kind == 'user':
            db.add(ConversationMemberState(conversation_id=conversation_id, user_id=user_id))
    elif member.left_at is not None:
        member.left_at = None
        member.joined_at = utcnow()
        member.membership_version += 1
        member.role = 'member'
    if kind == 'agent':
        grant = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation_id,
            agent_id=agent_id).populate_existing().with_for_update().first()
        if grant is None:
            grant = ConversationAgentGrant(conversation_id=conversation_id, agent_id=agent_id,
                grantor_id=actor['id'], agent_owner_id=actor['id'],
                member_version=member.membership_version)
            db.add(grant)
        else:
            grant.grantor_id = actor['id']
            grant.agent_owner_id = actor['id']
            grant.member_version = member.membership_version
            grant.version += 1
            grant.revoked_at = None
            grant.granted_at = utcnow()
        grant.capabilities = ['chat']
        grant.resource_scope = {}
    db.commit()
    return member_dict(member)


def remove_member(db, conversation_id, actor, member_id=None, *, leave=False):
    _, caller = require_group_member(db, conversation_id, actor, manage=not leave, lock=True)
    member = caller if leave else db.query(ConversationMember).filter_by(
        conversation_id=conversation_id, id=member_id, left_at=None).with_for_update().first()
    if member is None:
        raise HTTPException(404, '成员不存在')
    # Owner transfer is a distinct operation; never leave an ownerless group.
    if member.role == 'owner':
        raise HTTPException(409, '群主须先转移群管理归属才能退出或移除')
    member.left_at = utcnow()
    member.membership_version += 1
    grants = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation_id,
                                                       revoked_at=None)
    if member.member_kind == 'agent':
        grants = grants.filter_by(agent_id=member.agent_id)
    else:
        grants = grants.filter_by(grantor_id=member.user_id)
    for grant in grants.all():
        grant.revoked_at = utcnow()
        grant.version += 1
    db.commit()


def transfer_owner(db, conversation_id, actor, member_id):
    conversation, caller = require_group_member(db, conversation_id, actor, lock=True)
    if caller.role != 'owner' or conversation.owner_id != actor['id']:
        raise HTTPException(403, '只有当前群主可转让群归属')
    if type(member_id) is not int or member_id < 1:
        raise HTTPException(400, 'member_id必须为有效成员ID')
    target = db.query(ConversationMember).filter_by(id=member_id,
        conversation_id=conversation_id, member_kind='user', left_at=None
        ).populate_existing().with_for_update().first()
    if target is None:
        raise HTTPException(404, '当前群成员不存在')
    require_workspace_member(db, {'id': target.user_id, 'workspace_id': conversation.workspace_id}, lock=True)
    if target.id != caller.id:
        caller.role = 'member'
        caller.membership_version += 1
        target.role = 'owner'
        target.membership_version += 1
        conversation.owner_id = target.user_id
        conversation.updated_at = utcnow()
    db.commit()
    return conversation.to_dict()


def set_agent_grant(db, conversation_id, agent_id, actor, *, revoke=False):
    conversation, caller = require_group_member(db, conversation_id, actor, lock=True)
    agent = db.query(Agent).filter_by(id=agent_id).populate_existing().with_for_update().first()
    member = db.query(ConversationMember).filter_by(conversation_id=conversation_id,
        member_kind='agent', agent_id=agent_id, left_at=None).first()
    if not agent or not member:
        raise HTTPException(404, '群Agent不存在')
    if actor['id'] != agent.owner_id and not (revoke and caller.role in ('owner', 'admin')):
        raise HTTPException(403, '只有Agent拥有者可授予群调用权限')
    grant = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation_id,
                                                     agent_id=agent_id).with_for_update().first()
    if revoke:
        if grant and grant.revoked_at is None:
            grant.revoked_at = utcnow()
            grant.version += 1
    else:
        if (agent.status in ('disabled', 'archived') or agent.system_key is not None
                or agent.workspace_id not in (None, conversation.workspace_id)):
            raise HTTPException(409, 'Agent当前不可用')
        if grant is None:
            grant = ConversationAgentGrant(conversation_id=conversation_id, agent_id=agent_id,
                grantor_id=actor['id'], agent_owner_id=agent.owner_id,
                member_version=member.membership_version)
            db.add(grant)
        else:
            grant.grantor_id = actor['id']
            grant.agent_owner_id = agent.owner_id
            grant.member_version = member.membership_version
            grant.version += 1
            grant.granted_at = utcnow()
        grant.revoked_at = None
        grant.capabilities = ['chat']
        grant.resource_scope = {}  # No project/tools/private resources are delegated here.
    db.commit()
    return grant.to_dict() if grant else None


def revoke_workspace_grants(db, workspace_id, grantor_id):
    """Called under the workspace lock, committed with membership removal."""
    grants = (db.query(ConversationAgentGrant).join(Conversation,
        Conversation.id == ConversationAgentGrant.conversation_id).filter(
            Conversation.workspace_id == workspace_id, Conversation.kind == 'group',
            ConversationAgentGrant.grantor_id == grantor_id,
            ConversationAgentGrant.revoked_at.is_(None)).populate_existing().with_for_update().all())
    for grant in grants:
        grant.revoked_at = utcnow()
        grant.version += 1


def _event_watermark(db, conversation_id):
    # Current read, including under a caller's older REPEATABLE READ snapshot.
    row = db.query(ChatEvent.id).filter(ChatEvent.conversation_id == conversation_id).order_by(
        ChatEvent.id.desc()).with_for_update().first()
    return row[0] if row else 0


def _cache_scope(db, conversation, member, actor, watermark):
    state = db.query(ConversationMemberState).filter_by(conversation_id=conversation.id,
        user_id=actor['id']).populate_existing().with_for_update().first()
    workspace_member_id = db.query(WorkspaceMember.id).filter_by(
        workspace_id=conversation.workspace_id, user_id=actor['id']).with_for_update().scalar()
    return {'workspace_id': conversation.workspace_id, 'conversation_id': conversation.id,
            'user_id': actor['id'], 'member_id': member.id, 'membership_version': member.membership_version,
            'workspace_member_id': workspace_member_id, 'event_watermark': watermark,
            'read_cursor': state.last_read_message_id if state else 0}


def _messages_dict(db, messages, workspace_id):
    mentions = {row.id: [] for row in messages}
    if mentions:
        for message_id, member_id in db.query(MessageMention.message_id, MessageMention.target_member_id).filter(
                MessageMention.message_id.in_(mentions)).order_by(MessageMention.target_member_id).with_for_update().all():
            mentions[message_id].append(member_id)
    from services.conversation_media import message_attachments
    attachments = message_attachments(db, mentions, workspace_id)
    return [{**row.to_dict(), 'mentions': mentions[row.id], 'attachments': attachments[row.id]} for row in messages]


def _message_input(payload):
    allowed = {'content', 'client_message_id', 'reply_to_message_id', 'mentions', 'mention_all', 'attachment_ids'}
    if set(payload) - allowed:
        raise HTTPException(400, '消息包含不支持或不可自报的字段')
    from services.conversation_media import normalize_attachment_ids
    attachment_ids = normalize_attachment_ids(payload.get('attachment_ids', []))
    content, key = payload.get('content', ''), payload.get('client_message_id')
    if not isinstance(content, str) or (not content.strip() and not attachment_ids) or len(content) > 4000:
        raise HTTPException(400, '消息须包含正文或附件，正文最多4000个字符')
    if not isinstance(key, str) or not key.strip() or len(key) > 128 or key != key.strip():
        raise HTTPException(400, 'client_message_id必须为1到128个非空字符')
    reply = payload.get('reply_to_message_id')
    if reply is not None and (type(reply) is not int or reply < 1):
        raise HTTPException(400, 'reply_to_message_id必须为正整数')
    mentions = payload.get('mentions', [])
    if (not isinstance(mentions, list) or len(mentions) > 1000
            or any(type(value) is not int or value < 1 for value in mentions)):
        raise HTTPException(400, 'mentions必须为有效成员ID数组，最多1000项')
    mention_all = payload.get('mention_all', False)
    if type(mention_all) is not bool or (mention_all and mentions):
        raise HTTPException(400, 'mention_all必须为布尔值，不能与指定成员提及混用')
    return content, key, reply, sorted(set(mentions)), mention_all, attachment_ids


def _mention_targets(db, conversation, sender_id, selected, mention_all):
    from auth import get_user
    query = db.query(ConversationMember).filter_by(conversation_id=conversation.id, left_at=None)
    if not mention_all:
        if not selected:
            return []
        query = query.filter(ConversationMember.id.in_(selected))
    targets = []
    for member in query.order_by(ConversationMember.id).populate_existing().with_for_update().all():
        if member.member_kind == 'user':
            if member.user_id == sender_id:
                if mention_all:
                    continue
                raise HTTPException(400, '不能@自己')
            user = get_user(member.user_id)
            valid = bool(user and user.get('active', True) and db.query(WorkspaceMember.id).filter_by(
                workspace_id=conversation.workspace_id, user_id=member.user_id).with_for_update().first())
        else:
            valid = can_invoke_group_agent(db, conversation.id, member.agent_id,
                {'id': sender_id, 'workspace_id': conversation.workspace_id}, lock=True)
        if valid:
            targets.append(member.id)
        elif not mention_all:
            raise HTTPException(404, '提及目标不是当前有效群成员')
    if not mention_all and len(targets) != len(selected):
        raise HTTPException(404, '提及目标不是当前有效群成员')
    return targets


def send_group_message(db, conversation_id, actor, payload):
    conversation, _ = require_group_member(db, conversation_id, actor, lock=True)
    content, key, reply, mentions, mention_all, attachment_ids = _message_input(payload)
    existing = db.query(Message).filter_by(conversation_id=conversation_id,
        sender_user_id=actor['id'], client_message_id=key).populate_existing().with_for_update().first()
    if existing is not None:
        original = _messages_dict(db, [existing], conversation.workspace_id)[0]
        if (existing.content != content or existing.reply_to_message_id != reply
                or bool(existing.mention_all) != mention_all
                or [row['id'] for row in original['attachments']] != attachment_ids
                or (not mention_all and original['mentions'] != mentions)):
            raise HTTPException(409, '同一client_message_id已用于不同消息内容')
        result = {'message': original, 'event_watermark': _event_watermark(db, conversation_id)}
        from models.group_request import GroupRequest
        request = db.query(GroupRequest).filter_by(conversation_id=conversation_id,
            source_message_id=existing.id).first()
        if request is not None:
            from services.group_requests import _serialize
            result['request'] = _serialize(db, request)
        from models.group_route_job import GroupRouteJob
        route_job = db.query(GroupRouteJob).filter_by(conversation_id=conversation_id,
            source_message_id=existing.id).first()
        if route_job is not None:
            result['route_job'] = {'id': route_job.id, 'status': route_job.status}
        db.rollback()  # Read-only replay must release the admission lock.
        return result, False
    if reply is not None and db.query(Message.id).filter_by(
            id=reply, conversation_id=conversation_id).with_for_update().first() is None:
        raise HTTPException(404, '引用消息不属于当前群')
    targets = _mention_targets(db, conversation, actor['id'], mentions, mention_all)
    agent_targets = []
    # @all includes every currently authorized Agent member as a real dispatch
    # target; human mentions remain notifications only.
    if targets:
        agent_targets = db.query(ConversationMember).filter(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.id.in_(targets), ConversationMember.member_kind == 'agent'
            ).order_by(ConversationMember.agent_id).populate_existing().with_for_update().all()
        if len(agent_targets) > 8:
            raise HTTPException(422, '单条消息最多明确交办8个Agent')
    from services.conversation_media import attachments_for_binding, metadata
    attachments = attachments_for_binding(db, conversation_id, actor['id'], attachment_ids)
    from models.group_routing import GroupPolicy
    policy = db.query(GroupPolicy).filter_by(conversation_id=conversation_id
        ).populate_existing().with_for_update().first()
    message = Message(conversation_id=conversation_id, sender_user_id=actor['id'],
        role='user', agent_id=None, content=content, client_message_id=key,
        reply_to_message_id=reply, mention_all=mention_all, status='done',
        group_policy_mode=policy.mode if policy else 'mention_only',
        group_policy_revision=policy.revision if policy else 0)
    db.add(message)
    db.flush()
    from services.task_group_bindings import prepare_explicit_share
    prepare_explicit_share(db, conversation, actor, message)
    for attachment in attachments:
        attachment.message_id = message.id
    db.add_all(MessageMention(conversation_id=conversation_id, message_id=message.id,
                             target_member_id=target) for target in targets)
    conversation.updated_at = utcnow()
    from services.chat_events import record_chat_event
    event = record_chat_event(db, conversation_id, 'message.created', {
        'message_id': message.id, 'sender_user_id': actor['id']})
    if event is None:
        raise RuntimeError('群消息事件无法创建')
    db.flush()
    event_watermark = event.id
    request_result = None
    if agent_targets:
        from services.group_requests import create_request_for_message
        request_result, request_event = create_request_for_message(db, conversation, actor,
            message, agent_targets, material_pending=bool(attachments))
        event_watermark = request_event.id
    from services.group_handoffs import resume_member_reply
    resumed_event = resume_member_reply(db, conversation, actor, reply, message,
        mentions=targets, mention_all=mention_all, attachments=attachments)
    if resumed_event is not None:
        event_watermark = resumed_event.id
    from models.group_run_handoff import GroupRunHandoff
    handoff_reply = bool(reply is not None and db.query(GroupRunHandoff.id).filter_by(
        conversation_id=conversation.id, question_message_id=reply).first())
    route_job_result = None
    if not targets and not mention_all and not agent_targets and not handoff_reply:
        from services.group_auto_routing import enqueue_auto_route
        route_job_result = enqueue_auto_route(db, conversation, actor, message, policy)
        if route_job_result is not None:
            event_watermark = route_job_result['event_id']
    result = {'message': {**message.to_dict(), 'mentions': targets,
        'attachments': [metadata(row, conversation.workspace_id) for row in attachments]}, 'event_watermark': event_watermark}
    if request_result is not None:
        result['request'] = request_result
    if route_job_result is not None:
        result['route_job'] = {key: route_job_result[key] for key in ('id', 'status')}
    if mention_all and not agent_targets:
        result['dispatch_notice'] = '消息已发送；群里没有当前获得调用授权的 Agent，请在成员管理中授权后重新发送。'
    elif request_result is not None and request_result.get('status') == 'awaiting_runtime':
        result['dispatch_notice'] = '消息已发送，但群 Agent 当前没有可用的Hermes运行时，任务未执行。'
    workspace_id = conversation.workspace_id
    db.commit()
    from services.group_cache import notify_committed
    notify_committed(workspace_id, conversation_id, result['event_watermark'])
    return result, True


def list_group_messages(db, conversation_id, actor, *, before_id=None, after_id=None, limit=50):
    # Hold authorization through serialization; membership removal takes the
    # same workspace/conversation locks and cannot overtake this response.
    conversation, member = require_group_member(db, conversation_id, actor, lock=True)
    if before_id is not None and after_id is not None:
        raise HTTPException(400, 'before_id与after_id不能同时使用')
    from services import group_cache
    watermark = _event_watermark(db, conversation_id)
    scope = _cache_scope(db, conversation, member, actor, watermark)
    key = group_cache.cache_key('messages', scope, {'limit': limit, 'before_id': before_id,
        'after_id': after_id, 'message_format': 2, 'direction': 'after' if after_id is not None else 'before'})
    cached = group_cache.get_json(key)
    if cached is not None:
        return cached
    query = db.query(Message).filter_by(conversation_id=conversation_id)
    if before_id is not None:
        query = query.filter(Message.id < before_id)
    if after_id is not None:
        query = query.filter(Message.id > after_id).order_by(Message.id.asc())
    else:
        query = query.order_by(Message.id.desc())
    rows = query.limit(limit + 1).populate_existing().with_for_update().all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    if after_id is None:
        rows.reverse()
    result = {'messages': _messages_dict(db, rows, conversation.workspace_id), 'has_more': has_more,
            'next_before_id': rows[0].id if rows else None,
            'next_after_id': rows[-1].id if rows else None,
            'event_watermark': watermark}
    group_cache.put_json(key, result)
    return result


def group_unread(db, conversation_id, actor):
    conversation, member = require_group_member(db, conversation_id, actor, lock=True)
    from services import group_cache
    watermark = _event_watermark(db, conversation_id)
    scope = _cache_scope(db, conversation, member, actor, watermark)
    cursor = scope['read_cursor']
    key = group_cache.cache_key('unread', scope)
    cached = group_cache.get_json(key)
    if cached is not None:
        return cached
    count = db.query(func.count(Message.id)).filter(
        Message.conversation_id == conversation_id, Message.id > cursor,
        Message.role.in_(('user', 'agent')), Message.status.notin_(('cancelled', 'pending', 'processing', 'stopped')),
        or_(Message.sender_user_id.is_(None), Message.sender_user_id != actor['id'])).with_for_update().scalar() or 0
    result = {'last_read_message_id': cursor, 'unread_count': count, 'event_watermark': watermark}
    group_cache.put_json(key, result)
    return result


def mark_group_read(db, conversation_id, actor, message_id):
    conversation, _ = require_group_member(db, conversation_id, actor, lock=True)
    if type(message_id) is not int or message_id < 0:
        raise HTTPException(400, 'last_read_message_id必须为非负整数')
    if message_id and db.query(Message.id).filter_by(
            id=message_id, conversation_id=conversation_id).with_for_update().first() is None:
        raise HTTPException(404, '已读消息不属于当前群')
    state = db.query(ConversationMemberState).filter_by(conversation_id=conversation_id,
        user_id=actor['id']).populate_existing().with_for_update().first()
    if state is None:
        state = ConversationMemberState(conversation_id=conversation_id, user_id=actor['id'], last_read_message_id=0)
        db.add(state)
    event_id = None
    if message_id > state.last_read_message_id:
        state.last_read_message_id = message_id
        from services.chat_events import record_chat_event
        event = record_chat_event(db, conversation_id, 'read.updated', {
            'user_id': actor['id'], 'last_read_message_id': message_id})
        db.flush()
        event_id = event.id
    workspace_id = conversation.workspace_id
    db.commit()
    if event_id is not None:
        from services.group_cache import notify_committed
        notify_committed(workspace_id, conversation_id, event_id)
    return group_unread(db, conversation_id, actor)
