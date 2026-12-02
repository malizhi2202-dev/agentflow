"""Group access always requires current workspace and human membership."""
from fastapi import HTTPException
from models.agent import Agent
from models.agent_grant import ConversationAgentGrant
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from models.workspace import WorkspaceMember
from services.workspaces import lock_workspace_for_admission


def require_workspace_member(db, actor, *, lock=False):
    from auth import get_user
    current = get_user(actor.get('id', ''))
    workspace_id = actor.get('workspace_id')
    if not current or not current.get('active', True) or not workspace_id:
        raise HTTPException(404, '工作区不存在')
    if lock:
        try:
            lock_workspace_for_admission(db, workspace_id)
        except ValueError as exc:
            raise HTTPException(404, '工作区不存在') from exc
    query = db.query(WorkspaceMember).filter_by(workspace_id=workspace_id, user_id=current['id'])
    if lock:
        query = query.populate_existing().with_for_update()
    if query.first() is None:
        raise HTTPException(404, '工作区不存在')
    return {**current, 'workspace_id': workspace_id}


def require_group_member(db, conversation_id, actor, *, manage=False, lock=False):
    actor = require_workspace_member(db, actor, lock=lock)
    query = db.query(Conversation).filter_by(
        id=conversation_id, workspace_id=actor['workspace_id'], kind='group', archived_at=None)
    if lock:
        query = query.populate_existing().with_for_update()
    conversation = query.first()
    query = db.query(ConversationMember).filter_by(conversation_id=conversation_id,
        member_kind='user', user_id=actor['id'], left_at=None)
    if lock:
        query = query.populate_existing().with_for_update()
    member = query.first()
    if conversation is None or member is None:
        raise HTTPException(404, '群不存在')
    if manage and member.role not in ('owner', 'admin'):
        raise HTTPException(403, '需要群管理权限')
    return conversation, member


def can_invoke_group_agent(db, conversation_id, agent_id, actor, capability='chat', *, lock=False):
    """Only a bounded chat grant; tool/project resource execution remains separate."""
    try:
        conversation, _ = require_group_member(db, conversation_id, actor, lock=lock)
    except HTTPException:
        return False
    member_query = db.query(ConversationMember).filter_by(conversation_id=conversation_id,
        member_kind='agent', agent_id=agent_id, left_at=None)
    grant_query = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation_id,
        agent_id=agent_id, revoked_at=None)
    agent_query = db.query(Agent).filter_by(id=agent_id)
    if lock:
        member_query = member_query.populate_existing().with_for_update()
        grant_query = grant_query.populate_existing().with_for_update()
        agent_query = agent_query.populate_existing().with_for_update()
    member, grant, agent = member_query.first(), grant_query.first(), agent_query.first()
    if (not member or not grant or not agent or agent.status in ('disabled', 'archived')
            or agent.system_key is not None
            or agent.workspace_id not in (None, conversation.workspace_id)
            or agent.owner_id != grant.agent_owner_id or grant.grantor_id != agent.owner_id
            or member.membership_version != grant.member_version
            or capability != 'chat' or capability not in (grant.capabilities or [])
            or grant.resource_scope != {}):
        return False
    # Revocation, owner transfer, workspace removal and account disabling all
    # invalidate delegation; public visibility never bypasses the group gate.
    try:
        require_group_member(db, conversation.id, {
            'id': grant.grantor_id, 'workspace_id': conversation.workspace_id}, lock=lock)
    except HTTPException:
        return False
    return True
