"""Resume a verified supervisor pause after a material change in coordination support."""
import datetime
from uuid import uuid4

import yaml

from models.collab import WorkItem, WorkItemRun, WorkItemStatusEvent
from models.delivery import DeliveryDecision
from models.orchestration import OrchestrationInstance, SceneNodeRun, SceneRun
from models.project import Project
from services.delivery import MAX_RETRIES, review_targets
from services.delivery_recovery import missing_materials, category, LEAD_GATE_STRATEGY, PLANS


# Increment only when a new strategy can resolve this specific cause.
GATE_REVISION = 1


def _supervisor_gate_pause(db, item, previous, decision):
    """A historical self-referral is eligible only with its exact agent-authored transition."""
    plan = decision.report.get('recovery') or {}
    if (previous.status != 'succeeded' or previous.cancel_reason
            or decision.report.get('state') not in ('partial','retry')
            or category(decision.report) != 'gate_gap' or plan.get('category') != 'gate_gap'
            or plan.get('strategy') != PLANS['gate_gap'][1] or plan.get('strategy') == LEAD_GATE_STRATEGY
            or decision.report.get('access') or decision.report.get('dependencies')):
        return False
    return machine_pause(db,item,previous,decision)


def machine_pause(db,item,previous,decision):
    event = db.query(WorkItemStatusEvent).filter_by(work_item_id=item.id).order_by(
        WorkItemStatusEvent.id.desc()).first()
    return bool(event and event.from_status == 'in_progress' and event.to_status == 'blocked'
                and event.actor_id == f'agent:{previous.agent_id}'
                and decision.created_at <= event.created_at <= decision.created_at+datetime.timedelta(seconds=2)
                and item.updated_at <= event.created_at)


def reassess(db, scene_run_id, task_id, expected_run, *, legacy=False, preview=False, receipts=False):
    """Caller owns the transaction. Reuse the original dispatch and independent reviewer."""
    from auth import has_permission
    from routes.tasks_api import _require_task_manager
    from services.collab_service import record_run, resolve_auto_dispatch
    from services.executor_queue import _caller_and_task
    from services.orchestration_executor import _TASK_WAIT
    from services.workspaces import lock_workspace_for_admission

    source = db.get(SceneRun, scene_run_id)
    if not source or not source.project_id:
        return 'missing_scene'
    lock_workspace_for_admission(db, source.workspace_id)
    scene = db.query(SceneRun).filter_by(id=scene_run_id).with_for_update().populate_existing().one()
    definition = db.get(OrchestrationInstance, scene.scene_id)
    inputs = scene.input_json or {}
    if (scene.status != 'failed' or not scene.finished_at or scene.cancel_requested_at or scene.lease_owner
            or not scene.error.startswith('交付复核未通过') or not definition
            or definition.owner_id != scene.caller_id or definition.visibility != 'private'
            or definition.yaml_raw != scene.scene_yaml_snapshot or not isinstance(inputs,dict)
            or inputs.get('wait_for_dispatched_tasks') is not True or inputs.get('single_replacement')
            or inputs.get('resume_existing') or (not legacy and not receipts and inputs.get('reassess_on_upgrade') is not True)
            or db.query(SceneRun.id).filter(SceneRun.project_id == scene.project_id,
                                            SceneRun.id > scene.id).first()):
        return 'scene_not_eligible'
    spec = yaml.safe_load(scene.scene_yaml_snapshot)['spec']
    routes = spec.get('routes',[])
    if len(routes)!=1 or len(spec.get('agents',[]))!=2 or spec.get('outputs') != [routes[0]['to']]:
        return 'unsupported_graph'
    sender, reviewer = routes[0]['from'], routes[0]['to']
    node = db.query(SceneNodeRun).filter_by(scene_run_id=scene.id,node_name=reviewer,status='succeeded').first()
    outputs = dict(scene.node_outputs_json or {})
    verdict = (node.output_text or '').strip().splitlines() if node else []
    if (not verdict or sender not in outputs or reviewer not in outputs or
            'AF_BLOCKED' not in (verdict[0].strip(),verdict[-1].strip())
            or any(line.strip().startswith(('AF_ACCEPT','AF_REJECT')) for line in verdict)):
        return 'review_not_blocked'
    item = db.query(WorkItem).filter_by(id=task_id,project_id=scene.project_id,
        workspace_id=scene.workspace_id).with_for_update().populate_existing().first()
    targets = review_targets(db,scene,[sender])
    previous = targets.get(task_id)
    if not item or len(targets)!=1 or not previous or previous.id!=expected_run:
        return 'dispatch_changed'
    decision = db.query(DeliveryDecision).filter_by(run_id=expected_run,task_id=task_id,
        workspace_id=scene.workspace_id,project_id=scene.project_id,owner=scene.caller_id,
        agent_id=previous.agent_id,action='stalled').with_for_update().first()
    project = db.get(Project,scene.project_id)
    if (not decision or decision.report.get('resumed_run') or decision.attempt>MAX_RETRIES
            or previous.cancel_requested_at or previous.agent_id==node.agent_id
            or not previous.finished_at or item.status!='blocked'
            or project.lead_kind!='agent' or project.lead_id!=str(previous.agent_id)):
        return 'pause_changed'
    budget_pause = (previous.status=='cancelled' and previous.cancel_reason=='budget_checkpoint'
                    and item.updated_at<=previous.finished_at
                    and (decision.report.get('pause_code')=='no_progress'
                         or (legacy and decision.report.get('reason','').startswith('预算续跑未报告'))))
    if receipts:
        from services.delivery_receipts import waiting_for_reviews
        if not waiting_for_reviews(db,item,previous,decision):
            return 'pause_changed'
    elif not budget_pause and not (legacy and _supervisor_gate_pause(db,item,previous,decision)):
        return 'pause_changed'
    old = decision.report.get('gate_revision',0 if legacy else None)
    materials = missing_materials(previous.summary)
    if not receipts and (type(old) is not int or old>=GATE_REVISION or not materials):
        return 'no_new_strategy'
    chain = db.query(WorkItemRun).filter_by(work_item_id=item.id)
    if (chain.filter(WorkItemRun.status.in_(('running','queued'))).first()
            or chain.filter(WorkItemRun.cancel_reason=='budget_checkpoint').count()>=6
            or db.query(DeliveryDecision).filter_by(task_id=item.id,agent_id=previous.agent_id).filter(
                DeliveryDecision.action.in_(('continue','rework'))).count()>=MAX_RETRIES):
        return 'active_or_limit'
    target = resolve_auto_dispatch(db,item)
    if not target['ready'] or target['agent_id']!=previous.agent_id or target['item'].id!=item.id:
        return 'dispatch_not_ready'
    actor = _caller_and_task(db,previous,item,target['agent'])[0]
    if not actor or not has_permission(actor,'project:write'):
        return 'access_changed'
    _require_task_manager(db,actor,item)
    if receipts:
        from services.delivery_receipts import review_status
        state, message = review_status(db,item,previous,actor,preview)
        if not preview and decision.report.get('coordination') != message:
            decision.report = {**decision.report,'coordination':message}
        if state != 'feedback':
            return state
    if preview:
        return 'eligible'
    handoff = (previous.summary[-2400:] if budget_pause else
               LEAD_GATE_STRATEGY + '\n上轮核对结果（历史数据）' + decision.report.get('evidence','')[:240])
    if receipts:
        handoff = message + '。先用 get_task 核实上述任务的最新意见，按反馈返工，复用原评审任务。不得把回复视为通过。'
        decision.action = 'rework'
    else:
        handoff = '协调策略已更新，历史缺项：'+'、'.join(materials)+'。核对原任务新增要求和已确认事实，不重复遍历。\n'+handoff
    child = record_run(db,item,f'recovery-{previous.id}',agent_id=previous.agent_id,
        originator_id=scene.caller_id,summary='[budget_handoff]\n'+handoff,
        defer_commit=True)
    child.action_scope_id = previous.action_scope_id or previous.run_id
    decision.report = {**decision.report,'resumed_run':child.id,'gate_revision':GATE_REVISION,
                       'resume_scene':scene.id,'prior_review':node.id}
    node.node_name = f'__review_{node.id}_{uuid4().hex}'
    outputs.pop(reviewer)
    scene.node_outputs_json = outputs
    scene.pending_node = reviewer
    scene.pending_agent_message_id = None
    scene.status,scene.finished_at,scene.error = 'queued',None,_TASK_WAIT
    db.flush()
    return 'resumed'


def scan_upgrades(db):
    """Only recent, opted-in scenes with an older, recorded coordination revision."""
    from time_utils import utcnow
    from sqlalchemy import func
    cutoff = utcnow() - datetime.timedelta(hours=24)
    rows = (db.query(SceneRun.id, DeliveryDecision.task_id, DeliveryDecision.run_id)
            .join(DeliveryDecision,DeliveryDecision.project_id == SceneRun.project_id)
            .filter(SceneRun.status=='failed',SceneRun.finished_at>=cutoff,
                    SceneRun.workspace_id==DeliveryDecision.workspace_id,
                    SceneRun.caller_id==DeliveryDecision.owner,DeliveryDecision.action=='stalled',
                    DeliveryDecision.created_at>=cutoff,
                    DeliveryDecision.created_at<=SceneRun.finished_at,
                    func.json_unquote(func.json_extract(SceneRun.input_json,'$.reassess_on_upgrade'))=='true',
                    DeliveryDecision.report['gate_revision'].as_integer()<GATE_REVISION)
            .order_by(DeliveryDecision.run_id.desc()).limit(20).all())
    for scene_id,task_id,run_id in rows:
        if reassess(db,scene_id,task_id,run_id)=='resumed':
            db.commit()
        else:
            db.rollback()
