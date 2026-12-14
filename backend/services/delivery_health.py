"""Runtime-neutral progress signals. Never infer completion from liveness or spending."""
import hashlib
import json
from collections import Counter
import re

from models.collab import WorkItemRun
from models.token_budget import TokenBudgetReservation


def milestone(data):
    # Legacy fingerprints represent command/output activity, including read-only polls.
    kind = data.get('progress_kind')
    digest = data.get('progress_fingerprint')
    if kind in ('artifact','verification','receipt') and isinstance(digest,str) and re.fullmatch('[0-9a-f]{64}',digest):
        return digest
    return None


def workspace_change(kind, data):
    if kind == 'workspace_diff':
        value = (data.get('text') or '').strip()
    elif kind == 'workspace_checkpoint' and data.get('commit') != data.get('base_commit'):
        value = data.get('commit')
    else:
        return None
    return hashlib.sha256(value.encode()).hexdigest() if value else None


def dispatch_handoff(db, item, run):
    """Pass only the caller's direct dispatch IDs. Results require a fresh authorized read."""
    ids = direct_dispatches(db, item, run)
    if not ids:
        return ''
    return '已派发任务 ID ' + '、'.join(str(i) for i, in ids) + '。先逐项用 get_task 查询最新回执，未返回不代表失败，不要重复派发。\n'


def direct_dispatches(db, item, run, limit=6):
    if not run.originator_id or run.work_item_id != item.id:
        return []
    from sqlalchemy.orm import aliased
    from models.orchestration import TraceSpan
    from models.collab import WorkItem, WorkItemRun
    child = aliased(TraceSpan)
    ids = (db.query(child.task_id)
           .select_from(TraceSpan)
           .join(child, child.parent_span_id == TraceSpan.id)
           .join(WorkItemRun, WorkItemRun.run_id == child.run_id)
           .join(WorkItem, WorkItem.id == child.task_id)
           .filter(TraceSpan.run_id == run.run_id, TraceSpan.task_id == item.id,
                   TraceSpan.span_type == 'tool_call', TraceSpan.name == 'create_task',
                   TraceSpan.owner_id == run.originator_id, TraceSpan.workspace_id == item.workspace_id,
                   TraceSpan.project_id == item.project_id, child.trace_id == TraceSpan.trace_id,
                   child.span_type == 'dispatch', child.owner_id == run.originator_id,
                   child.workspace_id == item.workspace_id, child.project_id == item.project_id,
                   WorkItemRun.work_item_id == child.task_id, WorkItemRun.originator_id == run.originator_id,
                   WorkItem.creator_id == run.originator_id, WorkItem.archived_at.is_(None),
                   WorkItem.workspace_id == item.workspace_id, WorkItem.project_id == item.project_id,
                   WorkItem.id != item.id)
           .distinct().order_by(child.task_id.desc()).limit(limit).all())
    return ids


def read_summary(db, *runs):
    """Count platform lookups, never carry tool arguments or result data between turns."""
    from models.execution_event import ExecutionEvent
    names = {'get_task','list_tasks','list_agents','get_project','read_skill_file','list_projects','list_knowledge'}
    counts = Counter()
    for (raw,) in db.query(ExecutionEvent.payload_json).filter(
            ExecutionEvent.run_id.in_([r.run_id for r in runs]),
            ExecutionEvent.event_type == 'tool_call'):
        try:
            event = json.loads(raw)
        except (ValueError, TypeError):
            continue
        name = event.get('name') if isinstance(event,dict) else None
        if isinstance(name,str) and name in names:
            counts[name] += 1
    if not counts:
        return ''
    return '平台查询次数（含尝试）' + '、'.join(f'{k} × {v}' for k,v in counts.most_common()) + '。'


def checkpoint_reason(db, item, run, measured, reservation):
    from services.delivery import enabled
    if not enabled(db,item,run):
        return ''
    if measured is None:
        return '执行器未返回完整用量，已保留检查点，需要核实预算。'
    match = re.fullmatch(r'budget-(\d{1,18})-[0-9a-f]{32}',run.run_id)
    if not match:
        return ''
    parent = db.get(WorkItemRun,int(match[1]))
    if (not parent or parent.work_item_id != item.id or parent.agent_id != run.agent_id
            or parent.originator_id != run.originator_id or parent.project_id_snapshot != item.project_id
            or parent.cancel_reason != 'budget_checkpoint'):
        return '无法核对上一个预算检查点，已停止自动续跑。'
    current = set(reservation.progress_fingerprints or []) if reservation else set()
    old = db.get(TokenBudgetReservation,'native:'+parent.run_id)
    prior = (old.progress_fingerprints or []) if old else []
    if not current.difference(prior):
        return ('预算续跑未报告新的产物、验证结果或操作回执。' + read_summary(db,parent,run)
                + '请核对现有结果和运行时上报能力。')
    return ''


def signal_pause(db,item,run,reason):
    from models.delivery import DeliveryDecision
    from services.collab_service import notify
    from services.delivery import enabled
    if not enabled(db,item,run) or db.get(DeliveryDecision,run.id):
        return
    from services.delivery_recovery import missing_materials
    gap = ''
    metadata = {}
    next_step = '核实检查点后决定是否恢复原任务。'
    if run.cancel_reason == 'budget_checkpoint' and (materials := missing_materials(run.summary)):
        if reason.startswith('预算续跑未报告'):
            from services.delivery_reassessment import GATE_REVISION
            metadata = {'gate_revision':GATE_REVISION,'pause_code':'no_progress'}
        gap = '执行者报告可能缺少' + '、'.join(materials)
        next_step = '核对本阶段是否确需这些材料，复用已有成果，由有权角色补齐缺项并独立评审。'
        reason = gap + '。' + reason
    db.add(DeliveryDecision(run_id=run.id, project_id=item.project_id, workspace_id=item.workspace_id,
        owner=run.originator_id, task_id=item.id, agent_id=run.agent_id,action='stalled',
        report={**metadata,'state':'blocked','reason':reason,'gap':gap,'next':next_step,
                'evidence':'','lesson':'','skill_id':0},attempt=1))
    notify(db,item,'human_wait',actor=f'agent:{run.agent_id}',action_required=True,
           mentions=[run.originator_id],body=reason,title=f'运行 #{run.id} 需要处理',commit=False)


def reconcile_failures(db):
    """Recover orphaned task status regardless of how the worker reached failure."""
    from datetime import timedelta
    from models.collab import WorkItem
    from models.delivery import DeliveryPolicy, DeliveryDecision
    from services.delivery import enabled
    from services.collab_service import change_status
    from services.workspaces import lock_workspace_for_admission
    from sqlalchemy.orm import aliased
    from time_utils import utcnow
    later = aliased(WorkItemRun)
    candidates = db.query(WorkItemRun.id,WorkItem.id,WorkItem.workspace_id).join(
        WorkItem,WorkItem.id==WorkItemRun.work_item_id).join(
        DeliveryPolicy,DeliveryPolicy.project_id==WorkItem.project_id).outerjoin(
        DeliveryDecision,DeliveryDecision.run_id==WorkItemRun.id).filter(
        DeliveryPolicy.enabled.is_(True),DeliveryPolicy.owner==WorkItemRun.originator_id,
        DeliveryPolicy.workspace_id==WorkItem.workspace_id,WorkItem.status=='in_progress',
        WorkItemRun.status=='failed',WorkItemRun.cancel_requested_at.is_(None),
        WorkItemRun.finished_at>=utcnow()-timedelta(hours=1),DeliveryDecision.run_id.is_(None),
        ~db.query(later.id).filter(later.work_item_id==WorkItem.id,later.id>WorkItemRun.id).exists()
    ).order_by(WorkItemRun.id.desc()).limit(25).all()
    for rid,tid,wid in candidates:
        lock_workspace_for_admission(db,wid)
        item=db.query(WorkItem).filter_by(id=tid,workspace_id=wid).with_for_update().populate_existing().first()
        run=db.query(WorkItemRun).filter_by(work_item_id=tid).order_by(
            WorkItemRun.id.desc()).with_for_update().populate_existing().first()
        if (not item or not run or run.id!=rid or run.status!='failed' or run.cancel_requested_at
                or item.status!='in_progress' or not enabled(db,item,run) or db.get(DeliveryDecision,rid)
                or not run.finished_at or item.updated_at>run.finished_at
                or db.query(WorkItemRun.id).filter(WorkItemRun.work_item_id==tid,
                    WorkItemRun.status.in_(('queued','running'))).first()):
            db.rollback()
            continue
        label = '执行器失联' if re.search('租约过期|心跳|失联|进程中断',run.summary or '') else '运行失败'
        reason = f'运行 #{rid} {label}，没有后续执行。请检查执行记录和外部操作结果，避免重复写入。'
        next_step = '核实外部操作结果'
        if not run.started_at and (run.summary or '').startswith('任务必需指令共 '):
            reason = f'运行 #{rid} {run.summary}'
            next_step = '缩短任务或 Agent 指令后重试'
        db.add(DeliveryDecision(run_id=rid,project_id=item.project_id,workspace_id=wid,
            owner=run.originator_id,task_id=tid,agent_id=run.agent_id,action='blocked',attempt=1,
            report={'state':'blocked','reason':reason,'next':next_step,'evidence':'','lesson':'','skill_id':0}))
        change_status(db,item,f'agent:{run.agent_id}','blocked',delivery_help={'owner':run.originator_id,'body':reason})


def live(db,scope,actor):
    from models.collab import WorkItem
    from routes.tasks_api import _visible
    from fastapi import HTTPException
    from sqlalchemy import func
    from time_utils import utcnow
    rows = db.query(WorkItemRun,TokenBudgetReservation).join(
        WorkItem,WorkItem.id==WorkItemRun.work_item_id).outerjoin(TokenBudgetReservation,
        TokenBudgetReservation.key==func.concat('native:',WorkItemRun.run_id)).filter(
        WorkItem.workspace_id==scope['workspace_id'],WorkItem.project_id==scope['project_id'],
        WorkItemRun.originator_id==scope['owner'],WorkItemRun.status.in_(('queued','running'))
    ).order_by(WorkItemRun.id.desc()).limit(20)
    result = []
    for run,budget in rows:
        try:
            _visible(db,actor,run.work_item_id)
        except HTTPException:
            continue
        age = max(0,int((utcnow()-run.heartbeat_at).total_seconds())) if run.heartbeat_at else None
        if run.status == 'queued':
            label = '排队中'
            for marker,desc in [('dependency_wait','等待前置验收'),('resource_effect_wait','等待共享资源'),
                    ('write_scope_wait','等待写入锁'),('consult_wait','等待诊断'),
                    ('hierarchical_budget_wait','等待预算'),('agent_token_budget_exhausted','等待额度恢复')]:
                if '['+marker+']' in (run.summary or ''):
                    label=desc
                    break
        elif age is not None and age>120:
            label='心跳延迟，等待运行时确认'
        elif budget and budget.observed_tokens >= budget.allocated_tokens*.8 and not budget.progress_count:
            label='预算接近上限，未报告进展'
        else:
            label='运行中'
        result.append(dict(task=run.work_item_id,run=run.id,agent=run.agent_id,status=label,
                           heartbeat=age if run.status=='running' else None,
                           tokens=budget.observed_tokens if budget else None,
                           milestones=budget.progress_count if budget else None))
    return result
