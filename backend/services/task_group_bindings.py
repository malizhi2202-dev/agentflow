"""Explicit task-sharing commands, scoped to the task and current group members."""
import re
from fastapi import HTTPException
from sqlalchemy import func
from models.task_group_binding import TaskGroupBinding
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from models.collab import WorkItem
from models.teams import Team, TeamAgentMember
from services.conversation_access import require_group_member


def active_binding(db, task):
    row = db.query(TaskGroupBinding).filter_by(task_id=task.id).populate_existing().first()
    seen = {task.id}
    while row is None and task.parent_id and task.parent_id not in seen:
        seen.add(task.parent_id)
        parent = db.get(WorkItem, task.parent_id)
        if not parent or parent.workspace_id != task.workspace_id:
            return None
        task = parent
        row = db.query(TaskGroupBinding).filter_by(task_id=task.id).populate_existing().first()
    if not row or row.creator_id != task.creator_id:
        return None
    conversation = db.query(Conversation).filter_by(id=row.conversation_id).populate_existing().first()
    if not conversation or conversation.archived_at is not None or conversation.workspace_id != task.workspace_id:
        return None
    from auth import get_user
    actor = get_user(row.grantor_id)
    if not actor or not actor.get('active', True):
        return None
    if not db.query(ConversationMember.id).filter_by(conversation_id=row.conversation_id,
            member_kind='user', user_id=row.grantor_id, left_at=None).first():
        return None
    return row


def can_read_shared_task(db, task, user):
    row = active_binding(db, task)
    if row is None:
        return False
    for snapshot in row.members_json:
        if snapshot.get('member_kind') != 'user' or snapshot.get('user_id') != user.get('id'):
            continue
        return db.query(ConversationMember.id).filter_by(id=snapshot['id'],
            conversation_id=row.conversation_id, user_id=user['id'], left_at=None,
            membership_version=snapshot['membership_version']).first() is not None
    return False


def participant_agent_ids(db, task):
    row = active_binding(db, task)
    if row is None:
        return None
    ids = []
    for snapshot in row.members_json:
        if snapshot['member_kind'] == 'agent' and db.query(ConversationMember.id).filter_by(
                id=snapshot['id'], conversation_id=row.conversation_id, left_at=None,
                membership_version=snapshot['membership_version']).first():
            ids.append(snapshot['agent_id'])
    return ids


def prepare_explicit_share(db, conversation, actor, source):
    # A mere task reference never grants access. The sender must explicitly
    # request that this group's members participate in this task.
    from services.group_action_tools import action_requested
    if (not action_requested(source.content) or source.content.lstrip().startswith(('>', '```', '“', '"'))
            or not re.search(r'任务成员.{0,12}(这个群|本群|群里|群内).{0,8}成员', source.content)):
        return
    refs = re.findall(r'(?<![A-Za-z0-9])([A-Za-z0-9]{1,10})-(\d+)(?![A-Za-z0-9])', source.content)
    if len(refs) != 1:
        raise HTTPException(400, '指定群成员参与时请只引用一个任务编号')
    prefix, number = refs[0]
    task = db.query(WorkItem).filter(WorkItem.workspace_id == conversation.workspace_id,
        func.upper(WorkItem.identifier_prefix) == prefix.upper(), WorkItem.number == int(number),
        WorkItem.archived_at.is_(None)).with_for_update().first()
    from routes.tasks_api import _visible, _require_task_manager
    if not task:
        raise HTTPException(404, '任务不存在或无权操作')
    _visible(db, actor, task.id)
    _require_task_manager(db, actor, task)
    # Only the task owner may delegate new visibility from a group command.
    if task.creator_id != actor['id']:
        raise HTTPException(403, '只有任务创建者可通过群指令设置新的任务参与成员')
    members = db.query(ConversationMember).filter_by(conversation_id=conversation.id, left_at=None).all()
    from services.conversation_access import can_invoke_group_agent
    for member in members:
        if member.member_kind == 'agent' and not can_invoke_group_agent(db, conversation.id,
                member.agent_id, actor, lock=True):
            raise HTTPException(409, '群里存在当前无权调用的Agent，未设置任务成员')
    snapshots = [{key:getattr(m,key) for key in ('id','member_kind','user_id','agent_id','membership_version')}
                 for m in members]
    row = db.get(TaskGroupBinding, task.id)
    if row is None:
        row = TaskGroupBinding(task_id=task.id)
        db.add(row)
    row.conversation_id=conversation.id
    row.grantor_id=actor['id']; row.creator_id=task.creator_id; row.members_json=snapshots
    db.flush()
    from services.chat_events import record_chat_event
    record_chat_event(db, conversation.id, 'task.members.shared',
        {'task_id':task.id,'source_message_id':source.id,'member_count':len(snapshots)})
