"""Reconcile delayed review replies for supervised projects without granting access."""
from datetime import timedelta
import logging
import re

from models.collab import WorkItem, WorkItemRun
from models.delivery import DeliveryDecision, DeliveryPolicy
from models.orchestration import SceneRun
from services.delivery import enabled, MAX_RETRIES
from services.delivery_health import direct_dispatches
from services.delivery_reassessment import machine_pause, reassess
from services.delivery_recovery import category, HARD
from time_utils import utcnow


def waiting_for_reviews(db, item, run, decision):
    report = decision.report
    return (run.status == 'succeeded' and not run.cancel_reason
            and report.get('state') in ('partial', 'retry')
            and not any(report.get(k) for k in ('access','dependencies','approval_id'))
            and category(report) not in HARD
            and re.search(r'评审(?:记录|意见|回执).{0,6}(?:缺失|尚未收到|未返回|未核实)|(?:缺少|尚无|未取得|未收到).{0,18}评审(?:记录|意见|回执)',report.get('gap',''))
            and machine_pause(db,item,run,decision))


def _review_ids(db, item, run):
    # Budget continuation can start before a sibling has returned. Only follow
    # the server's predecessor link, never IDs mentioned in an agent reply.
    ids = direct_dispatches(db,item,run,7)
    match = re.fullmatch(r'budget-(\d+)-[a-f0-9]{32}',run.run_id)
    if match:
        source = db.get(WorkItemRun,int(match[1]))
        if (source and source.work_item_id == item.id and source.agent_id == run.agent_id
                and source.originator_id == run.originator_id and enabled(db,item,source)
                and source.cancel_reason == 'budget_checkpoint' and source.status == 'cancelled'
                and run.action_scope_id == (source.action_scope_id or source.run_id)):
            ids += direct_dispatches(db,item,source,7)
    return sorted({task for task, in ids})


def _new_material(db, task, run, row, actor):
    from services.chat_service import _project_context
    from services.project_file_knowledge import FILES
    from services.project_knowledge_pipeline import PREFIX
    from models.memory_space import MemorySpaceDocument as Doc, MemorySpaceDocumentChunk as Chunk
    operation = (row.report.get('access') or {}).get('operation','')
    names = [name for name in FILES if name.endswith('.md') and name in (task.description or '')
             and operation in ('只读访问 '+name, '读取 '+name, '只读 '+name)]
    if len(names)!=1 or not run.finished_at:
        return False
    manifest = []
    _project_context(db,task.project_id,actor['id'],source_manifest=manifest,actor=actor,
                     query=task.description,require_current_files=True)
    chunks = [i for source in manifest for i in source.get('document_chunk_ids',[])]
    return bool(chunks and db.query(Doc.id).join(Chunk,Chunk.document_id==Doc.id).filter(
        Doc.owner_id==actor['id'],Doc.file_path==f'{PREFIX}{task.project_id}/file/{names[0]}',
        Doc.updated_at>run.finished_at,Chunk.id.in_(chunks)).first())


def _retry_read(db, task, run, row, preview):
    from routes.tasks_api import _require_task_manager
    from services.collab_service import resolve_auto_dispatch, record_run
    from services.executor_queue import _caller_and_task
    if (row.action!='blocked' or row.attempt>MAX_RETRIES or row.report.get('resumed_run')
            or not machine_pause(db,task,run,row) or not run.run_id.startswith('task-')
            or '只读' not in (task.description or '')):
        return False
    target = resolve_auto_dispatch(db,task)
    if not target['ready'] or target['agent_id']!=run.agent_id or target['item'].id!=task.id:
        return False
    actor = _caller_and_task(db,run,task,target['agent'])[0]
    if not actor or not _new_material(db,task,run,row,actor):
        return False
    _require_task_manager(db,actor,task)
    if not preview:
        retry = record_run(db,task,f'retry-material-{run.id}',agent_id=run.agent_id,
                           originator_id=run.originator_id,defer_commit=True)
        retry.action_scope_id = run.action_scope_id or run.run_id
        row.action = 'rework'
        row.report = {**row.report,'resumed_run':retry.id,'coordination':'原权限内已检索到新增文档，重新只读评审'}
    return True


def review_status(db, item, previous, actor, preview):
    from routes.tasks_api import _visible
    ids = _review_ids(db,item,previous)
    if not ids or len(ids)>6:
        return 'manual','需要人工核对评审任务关联'
    replies, pending, reads = [], [], []
    for tid in ids:
        task = db.query(WorkItem).filter_by(id=tid,project_id=item.project_id,
            workspace_id=item.workspace_id,creator_id=actor['id'],archived_at=None).with_for_update().populate_existing().first()
        if not task or '评审' not in (task.title + (task.description or '')):
            return 'manual','需要人工核对协作任务类型'
        _visible(db,actor,tid)
        run = db.query(WorkItemRun).filter_by(work_item_id=tid).order_by(WorkItemRun.id.desc()).first()
        if not run or not enabled(db,task,run) or run.cancel_requested_at or run.cancel_reason:
            return 'manual',f'需要人工核对 #{tid} 的执行状态'
        if run.status in ('queued','running'):
            pending.append(f'#{tid} 等待评审完成')
            continue
        row = db.query(DeliveryDecision).filter_by(run_id=run.id,task_id=tid,owner=actor['id'],
            workspace_id=item.workspace_id,project_id=item.project_id,agent_id=run.agent_id).with_for_update().first()
        if not row or run.status!='succeeded' or task.status not in ('blocked','in_review','done'):
            return 'manual',f'需要人工核对 #{tid} 的评审回执'
        report = row.report
        if (category(report) in HARD or report.get('approval_id') or report.get('dependencies')
                or row.action=='limit'):
            return 'manual',f'需要人工处理 #{tid} 的权限、依赖或额度限制'
        if report.get('access'):
            reads.append((task,run,row))
        elif row.action=='review' and report.get('evidence'):
            replies.append(f'#{tid} 已回复，待核实')
        elif (report.get('state') in ('partial','retry') and report.get('evidence') and report.get('next')
              and ((row.action=='feedback' and task.status=='in_review')
                   or (row.action=='stalled' and machine_pause(db,task,run,row)))):
            replies.append(f'#{tid} 需修改')
        else:
            return 'manual',f'需要人工核对 #{tid} 的缺失证据'
    if reads:
        task,run,row = reads[0]
        if not _retry_read(db,task,run,row,preview):
            return 'manual',f'需要人工确认 #{task.id} 的资料访问范围'
        pending.append(f'#{task.id} 资料已更新，等待重新评审')
    return ('waiting' if pending else 'feedback'), '，'.join(pending + replies)


def scan_receipts(db):
    """Only live supervision policies, recent failed gates and recorded missing replies."""
    cutoff = utcnow()-timedelta(hours=24)
    rows = (db.query(SceneRun.id,DeliveryDecision.task_id,DeliveryDecision.run_id)
            .join(DeliveryPolicy,DeliveryPolicy.project_id==SceneRun.project_id)
            .join(DeliveryDecision,DeliveryDecision.project_id==SceneRun.project_id)
            .filter(DeliveryPolicy.enabled.is_(True),DeliveryPolicy.owner==SceneRun.caller_id,
                    DeliveryPolicy.workspace_id==SceneRun.workspace_id,SceneRun.status=='failed',
                    SceneRun.finished_at>=cutoff,SceneRun.workspace_id==DeliveryDecision.workspace_id,
                    SceneRun.caller_id==DeliveryDecision.owner,DeliveryDecision.action=='stalled',
                    # Reclaiming a queued scene refreshes started_at after the lead finished.
                    # reassess validates membership against the original tool receipt and run chain.
                    DeliveryDecision.created_at>=cutoff,DeliveryDecision.created_at<=SceneRun.finished_at,
                    DeliveryDecision.report['gap'].as_string().contains('评审'))
            .order_by(DeliveryDecision.run_id.desc()).limit(30).all())
    for scene_id,task_id,run_id in rows:
        try:
            result = reassess(db,scene_id,task_id,run_id,receipts=True)
            if result in ('waiting','manual','resumed'):
                db.commit()
            else:
                db.rollback()
        except Exception:
            db.rollback()
            logging.getLogger(__name__).exception('Review reconciliation failed for scene %s',scene_id)
