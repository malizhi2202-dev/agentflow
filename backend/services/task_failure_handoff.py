"""A failed worker wakes an authorized leader; it never replays worker actions."""
from models.collab import WorkItem, WorkItemRun


def queue_failed_worker(db, run_id):
    source=db.query(WorkItemRun).filter_by(run_id=run_id).first()
    if not source or source.status!='failed' or source.is_leader_run or not source.agent_id:
        return None
    item=db.get(WorkItem,source.work_item_id)
    if (not item or item.archived_at or item.status in ('done','cancelled')
            or item.triage_state!='triaged' or not str(item.team_id or '').isdigit()):
        return None
    from services.workspaces import lock_workspace_for_admission
    lock_workspace_for_admission(db,item.workspace_id)
    from models.teams import Team,TeamMember,TeamAgentMember
    from models.agent import Agent
    from services.team_service import can_invoke
    from services.collab_service import _human_wait_owner_can_read_task,record_run
    team=db.get(Team,int(item.team_id))
    owner=source.originator_id or item.originator_id or item.creator_id
    from services.memory_run_snapshots import _current_actor
    actor=_current_actor(str(owner),db.get_bind())
    if not actor or not actor.get('active',True):
        return None
    if (not team or team.status!='active' or not team.leader_agent_id
            or team.leader_agent_id==source.agent_id
            or not db.query(TeamMember.id).filter_by(team_id=team.id,user_id=owner).first()
            or not _human_wait_owner_can_read_task(db,item,owner,lock=False)):
        return None
    for agent_id in (source.agent_id,team.leader_agent_id):
        if not db.query(TeamAgentMember.id).filter_by(team_id=team.id,agent_id=agent_id).first():
            return None
    leader=db.get(Agent,team.leader_agent_id)
    if not leader or leader.status in ('archived','disabled') or not can_invoke(db,actor,leader):
        return None
    key=f'leader-failure-{source.id}-{leader.id}'
    existing=db.query(WorkItemRun).filter_by(run_id=key).populate_existing().with_for_update().first()
    if existing:
        return existing
    if db.query(WorkItemRun.id).filter(WorkItemRun.work_item_id==item.id,
            WorkItemRun.run_id.startswith('leader-failure-')).count()>=3:
        return None
    from services.observability import bind_context,run_context
    with bind_context(run_context(db,source,item)):
        return record_run(db,item,key,agent_id=leader.id,originator_id=owner,
            leader_team_id_override=team.id,
            summary=f'平台失败交接：运行 {source.run_id} 已失败，结果可能不完整。'
                '请先核查现有产物、实际进程与副作用，再依据原任务目标决定续办或修复；'
                '这不是原动作的自动重放，也不是人类追加的新指令。\n'+(source.summary or '')[-1000:])
