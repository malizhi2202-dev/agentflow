"""Caller-scoped association of existing projects, teams, groups and tasks."""
from models.project import Project
from models.teams import Team, TeamAgentMember
from models.collab import WorkItem, WorkItemRun
from models.conversation_member import ConversationMember


def set_status(db, user, project_id, status):
    """Lifecycle for independent owned projects; never completes their tasks."""
    if status not in ('running', 'completed'):
        raise ValueError('项目状态仅支持 running/completed')
    from services.workspaces import lock_workspace_for_admission
    lock_workspace_for_admission(db,user['workspace_id'])
    project = db.query(Project).filter_by(id=project_id, workspace_id=user['workspace_id'],
        owner_id=user['id']).with_for_update().first()
    if not project or project.workflow_id or project.orchestration_id:
        raise ValueError('仅支持本人独立协作项目；流程项目由流程引擎管理')
    tasks = db.query(WorkItem).filter_by(project_id=project.id, workspace_id=project.workspace_id).all()
    if status == 'completed':
        if not tasks or any(t.archived_at is None and t.status not in ('done','cancelled') for t in tasks) or not any(
                t.archived_at is None and t.status == 'done' for t in tasks):
            raise ValueError('项目完成前须有已验收完成任务，其他未归档任务须已验收完成或取消')
        if db.query(WorkItemRun.id).filter(WorkItemRun.work_item_id.in_([t.id for t in tasks]),
                WorkItemRun.status.in_(('queued', 'running'))).first():
            raise ValueError('项目仍有排队或活动运行')
    from services import declarative
    from time_utils import utcnow
    project.status, project.updated_at = status, utcnow()
    declarative.append_change(db, 'project', str(project.id), user['id'], 'update', payload={'id':project.id})
    db.commit()
    return {'project_id':project.id, 'status':project.status}


def configure(db, user, *, project_id, team_id, group_id, task_ids=()):
    from services.conversation_access import require_group_member, can_invoke_group_agent
    from services.project_access import can_use_project
    from auth import get_user
    conversation, _ = require_group_member(db, group_id, user, manage=True, lock=True)
    project = db.query(Project).filter_by(id=project_id, workspace_id=user['workspace_id']).with_for_update().first()
    team = db.query(Team).filter_by(id=team_id, owner_user_id=user['id'], status='active').with_for_update().first()
    if not project or project.owner_id != user['id'] or not team or not team.leader_agent_id:
        raise ValueError('需要本人项目与已有活跃团队，且团队已配置负责人')
    if conversation.project_id not in (None, project.id):
        raise ValueError('该群已关联其他项目，不能隐式改绑')
    members = db.query(ConversationMember).filter_by(conversation_id=group_id, left_at=None).all()
    for member in members:
        if member.member_kind == 'user':
            actor = get_user(member.user_id)
            if not actor or not actor.get('active', True) or not can_use_project(db, project,
                    {**actor, 'workspace_id': project.workspace_id}):
                raise ValueError('群成员尚无项目读取权限；关联不会授予新权限')
    roster = db.query(TeamAgentMember.agent_id).filter_by(team_id=team.id).all()
    if not roster or any(not can_invoke_group_agent(db, group_id, agent_id, user, lock=True)
                         for (agent_id,) in roster):
        raise ValueError('团队成员必须已在本群并有当前调用权限')
    if not isinstance(task_ids, (list, tuple)) or len(task_ids) > 50 or any(type(i) is not int or i <= 0 for i in task_ids):
        raise ValueError('task_ids 必须为最多50个正整数')
    ids = sorted(set(task_ids))
    tasks = db.query(WorkItem).filter(WorkItem.id.in_(ids), WorkItem.project_id == project.id,
        WorkItem.workspace_id == project.workspace_id, WorkItem.archived_at.is_(None)).order_by(WorkItem.id).with_for_update().all() if ids else []
    if len(tasks) != len(ids) or any(t.team_id not in (None, '', str(team.id)) for t in tasks):
        raise ValueError('只能关联本项目任务，不能隐式转移其他团队任务')
    if ids and db.query(WorkItemRun.id).filter(WorkItemRun.work_item_id.in_(ids),
            WorkItemRun.status.in_(('queued', 'running'))).first():
        raise ValueError('所选任务仍有排队或活动运行，待本轮返回后再关联团队')
    for task in tasks:
        if task.parent_id and task.parent_id not in ids:
            parent = db.get(WorkItem, task.parent_id)
            if not parent or parent.team_id != str(team.id):
                raise ValueError('父子任务必须保持同一团队')
    from services import declarative
    from time_utils import utcnow
    project.lead_kind, project.lead_id, project.agent_id = 'team', str(team.id), team.leader_agent_id
    project.updated_at = utcnow()
    conversation.project_id, conversation.updated_at = project.id, utcnow()
    declarative.append_change(db, 'project', str(project.id), user['id'], 'update', payload={'id': project.id})
    for task in tasks:
        if task.team_id != str(team.id):
            task.team_id = str(team.id)
            task.revision = (task.revision or 0) + 1
            task.updated_at = utcnow()
            declarative.append_change(db, 'task', str(task.id), user['id'], 'update', payload={'id': task.id})
    from services.chat_events import record_chat_event
    record_chat_event(db, group_id, 'project.linked', {'project_id': project.id, 'team_id': team.id, 'task_ids': ids})
    db.commit()
    return {'project_id': project.id, 'team_id': team.id, 'group_id': group_id, 'task_ids': ids}
