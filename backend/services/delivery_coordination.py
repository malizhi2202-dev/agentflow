"""Project-scoped scheduling and explicitly selected, read-only expert reviewers."""
from collections import defaultdict
from fastapi import HTTPException
from models.agent import Agent
from models.collab import WorkItem
from models.delivery import DeliveryCoordination, DeliveryPolicy
from models.task_execution_policy import TaskExecutionPolicy


DISCOVERY = frozenset(('get_task','list_tasks','list_agents','get_project','read_skill_file',
                       'list_knowledge','list_projects'))


def lead_checkpoint(db, item, run, name, calls, remaining, can_create):
    """One bounded reminder during discovery. Never selects a worker or performs a write."""
    if name not in DISCOVERY or calls != 2 or remaining <= 0:
        return None
    from services.delivery import enabled
    from models.project import Project
    from models.execution_event import ExecutionEvent
    from sqlalchemy import func
    if not enabled(db,item,run):
        return None
    project = db.get(Project,item.project_id)
    if project.lead_kind != 'agent' or project.lead_id != str(run.agent_id):
        return None
    # Count successful lookups only, excluding unrelated accounting calls.
    event = ExecutionEvent.payload_json
    successful = db.query(ExecutionEvent.id).filter(
        ExecutionEvent.run_id == run.run_id, ExecutionEvent.event_type == 'tool_result',
        func.json_unquote(func.json_extract(event,'$.name')).in_(DISCOVERY),
        func.json_unquote(func.json_extract(event,'$.is_error')) == 'false').count()
    if successful != 2:
        return None
    note = ('你是本项目负责人。已连续完成三次查询，先判断已有信息能否推进本轮交付。'
            '仅核实仍未知的事实，不重复遍历。材料确为当前阶段必需且缺失时，'
            '区分待编制内容与待评审内容，复用已存在的任务和成果。')
    if can_create:
        note += (f'在本轮授权允许协作且无同类在途任务时，可通过 create_task 在 project_id={item.project_id} '
                 '交由适合的角色补齐缺项或独立评审。注明目标、已有依据和交付物，凭真实回执判断结果。')
    return {'remaining_tool_calls':remaining, 'guidance':note +
            '不得自批、跳过门禁或扩大权限。受限时明确反馈缺项、所需角色及限制。'}


def choices(db,scope):
    return db.query(Agent).filter(Agent.owner_id==scope['owner'],Agent.system_key.is_(None),
        (Agent.workspace_id==scope['workspace_id']) | Agent.workspace_id.is_(None),
        Agent.status.notin_(('disabled','archived'))).order_by(Agent.id)


def settings(db,scope):
    row = db.query(DeliveryCoordination).filter_by(**scope).first()
    options = [dict(id=aid,name=name) for aid,name in choices(db,scope).with_entities(Agent.id,Agent.name)]
    available = {a['id'] for a in options}
    return dict(options=options,experts=[i for i in row.experts if i in available] if row else [],
                prioritize=bool(row and row.prioritize))


def configure(db,scope,body):
    ids = body.get('experts')
    if (not isinstance(ids,list) or len(ids)>2 or any(type(i) is not int for i in ids)
            or len(set(ids))!=len(ids) or type(body.get('prioritize')) is not bool):
        raise HTTPException(422,'最多选择两位不同的专家')
    if ids and choices(db,scope).filter(Agent.id.in_(ids)).count()!=len(ids):
        raise HTTPException(403,'专家不可用或无权调用')
    row = db.get(DeliveryCoordination,scope['project_id'])
    if not row:
        row = DeliveryCoordination(**scope)
        db.add(row)
    row.owner,row.workspace_id = scope['owner'],scope['workspace_id']
    row.experts,row.prioritize = ids,body['prioritize']


def rank_queue(db,queued,*,native=False):
    """Recompute the critical path in the current queue without changing any dependencies."""
    if len(queued)<2:
        return queued
    groups = defaultdict(list)
    for index,entry in enumerate(queued):
        run = entry[0] if native else entry
        if run.project_id_snapshot:
            groups[(run.project_id_snapshot,run.originator_id)].append((index,run.work_item_id))
    projects = {key[0] for key,group in groups.items() if len(group)>1}
    if not projects:
        return queued
    active = db.query(DeliveryCoordination).join(DeliveryPolicy,
        DeliveryPolicy.project_id==DeliveryCoordination.project_id).filter(
        DeliveryCoordination.project_id.in_(projects),DeliveryCoordination.prioritize.is_(True),
        DeliveryPolicy.enabled.is_(True),DeliveryPolicy.owner==DeliveryCoordination.owner,
        DeliveryPolicy.workspace_id==DeliveryCoordination.workspace_id)
    out = list(queued)
    for cfg in active:
        slots = groups.get((cfg.project_id,cfg.owner),[])
        if len(slots)<2:
            continue
        edges = defaultdict(set)
        rows = db.query(WorkItem.id,TaskExecutionPolicy.dependencies_json).join(
            TaskExecutionPolicy,TaskExecutionPolicy.work_item_id==WorkItem.id).filter(
            WorkItem.project_id==cfg.project_id,WorkItem.workspace_id==cfg.workspace_id,
            WorkItem.archived_at.is_(None),WorkItem.status.notin_(('done','cancelled'))).limit(1001).all()
        if not rows or len(rows)>1000:
            continue
        for task,deps in rows:
            for dep in deps or ():
                edges[dep].add(task)
        def impact(slot):
            seen,stack = set(),[slot[1]]
            while stack:
                task = stack.pop()
                if task not in seen:
                    seen.add(task)
                    stack.extend(edges.get(task,()))
            return len(seen)
        for (dest,_),(source,_) in zip(slots,sorted(slots,key=impact,reverse=True)):
            out[dest] = queued[source]
    return out
