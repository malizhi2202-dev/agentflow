"""Deterministic readiness and resource conflicts; declarations never confer access."""
from models.task_execution_policy import TaskExecutionPolicy
from models.collab import WorkItem, WorkItemRun
from services.execution_resources import effects_conflict


def validate_effects(effects):
    if not isinstance(effects, list) or len(effects)>64:
        raise ValueError('effects 必须是最多64项的数组')
    result = []
    for effect in effects:
        if not isinstance(effect, dict) or set(effect)-{'kind','scope','access'}:
            raise ValueError('资源声明字段无效')
        kind, scope, access = effect.get('kind'), effect.get('scope'), effect.get('access')
        if (kind not in ('file','symbol','database','cache') or access not in ('read','write','delete')
                or not isinstance(scope,list) or not 1<=len(scope)<=8
                or any(not isinstance(v,str) or not v.strip() or len(v)>512 or '\x00' in v for v in scope)):
            raise ValueError('必须声明资源类型、非空层级标识和read/write/delete操作')
        if kind in ('file','symbol'):
            import ntpath
            path = scope[0].replace('\\','/')
            if ntpath.isabs(path) or ntpath.splitdrive(path)[0] or '..' in path.split('/'):
                raise ValueError('文件资源必须使用项目内相对路径')
            scope = [path, *scope[1:]]
        result.append({'kind':kind,'scope':scope,'access':access})
    return result


def save_policy(db, item, payload):
    if not isinstance(payload,dict):
        raise ValueError('execution_policy 必须是对象')
    if set(payload)-{'dependencies','effects'}:
        raise ValueError('execution_policy 只允许dependencies和effects，未知字段不会被静默忽略')
    if db.query(WorkItemRun.id).filter(WorkItemRun.work_item_id==item.id,
                                      WorkItemRun.status.in_(('queued','running'))).first():
        raise ValueError('已入队或执行中的任务不能改变依赖或扩大资源；先保存检查点并停止该运行')
    dependencies = payload.get('dependencies', [])
    if (not isinstance(dependencies,list) or len(dependencies)>64
            or any(type(value) is not int or value<=0 for value in dependencies)
            or item.id in dependencies):
        raise ValueError('dependencies 必须是同项目任务编号数组，不能依赖自己')
    dependencies = list(dict.fromkeys(dependencies))
    for dependency_id in dependencies:
        dependency = db.get(WorkItem, dependency_id)
        if (not dependency or dependency.workspace_id!=item.workspace_id
                or dependency.project_id!=item.project_id or dependency.archived_at is not None):
            raise ValueError('依赖任务必须存在且属于同一项目与工作区')
    pending, seen = list(dependencies), set()
    while pending:
        current = pending.pop()
        if current == item.id:
            raise ValueError('任务依赖不能形成环')
        if current in seen:
            continue
        seen.add(current)
        if len(seen)>1000:
            raise ValueError('依赖图过大，请拆分任务')
        policy = db.get(TaskExecutionPolicy,current)
        if policy:
            pending.extend(policy.dependencies_json or [])
    effects = validate_effects(payload.get('effects', []))
    policy = db.get(TaskExecutionPolicy,item.id)
    if policy is None:
        policy = TaskExecutionPolicy(work_item_id=item.id)
        db.add(policy)
    policy.dependencies_json, policy.effects_json = dependencies, effects
    db.flush()
    return {'dependencies':dependencies, 'effects':effects}


def admission_reason(db, item, run_id=None, *, current_read=True):
    from services.delivery_recovery import waiting
    if waiting(db,item,run_id):
        return 'consult_wait', '等待项目负责人只读诊断，最长两分钟'
    policy = db.get(TaskExecutionPolicy,item.id)
    if policy is None:
        return None
    for dependency_id in policy.dependencies_json or []:
        dependency_query = db.query(WorkItem).filter_by(id=dependency_id).populate_existing()
        latest_query = db.query(WorkItemRun.status).filter_by(work_item_id=dependency_id).order_by(WorkItemRun.id.desc())
        dependency = (dependency_query.with_for_update() if current_read else dependency_query).first()
        latest = (latest_query.with_for_update() if current_read else latest_query).first()
        if not dependency or dependency.status!='done' or not latest or latest[0]!='succeeded':
            return 'dependency_wait', f'等待依赖任务 {dependency_id} 的实际执行与验收通过'
    effects = policy.effects_json or []
    if not effects:
        return None
    active_query = (db.query(WorkItemRun.run_id, WorkItem.id, TaskExecutionPolicy.effects_json)
              .join(WorkItem,WorkItem.id==WorkItemRun.work_item_id)
              .join(TaskExecutionPolicy,TaskExecutionPolicy.work_item_id==WorkItem.id)
              .filter(WorkItemRun.status=='running', WorkItem.workspace_id==item.workspace_id,
                      WorkItem.project_id==item.project_id))
    active = (active_query.with_for_update() if current_read else active_query).all()
    for active_run, task_id, other_effects in active:
        if active_run == run_id:
            continue
        if any(effects_conflict(first,second) for first in effects for second in (other_effects or [])):
            return 'resource_effect_wait', f'等待任务 {task_id} 释放冲突的文件、变量、数据库或缓存资源'
    return None
