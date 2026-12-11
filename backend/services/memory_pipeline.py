"""Automatic, source-authorized task-memory extraction with durable progress."""
import datetime
import uuid
from sqlalchemy import or_, text
from models.collab import WorkItem, WorkItemRun
from models.memory_pipeline import MemoryRunCheckpoint
from models.rsi import Memory
from services import l0_llm_extractor, rsi_service
from services.memory_source_access import source_is_readable
from services.observability import TraceContext, bind_context
from time_utils import utcnow


def extract_runs(db, *, extractor=None, max_sources=5):
    try:
        rsi_service.assert_category_running(db, 'memory')
    except rsi_service.GateError:
        return dict(processed=0,created=0,failed=0,dry_run=False,paused=True)
    extractor = extractor or l0_llm_extractor.build_extractor()
    counts = dict(processed=0, created=0, failed=0, dry_run=extractor is None)
    if extractor is None:
        return counts
    with db.get_bind().connect() as lock:
        key = "CONCAT('af:memory-runs:',LEFT(SHA2(DATABASE(),256),40))"
        if lock.execute(text(f'SELECT GET_LOCK({key},0)')).scalar() != 1:
            return counts
        try:
            budget_available=not l0_llm_extractor.daily_budget_status()['paused_reason']
            runs = (db.query(WorkItemRun).outerjoin(MemoryRunCheckpoint,
                MemoryRunCheckpoint.run_id == WorkItemRun.id)
                .filter(WorkItemRun.status.in_(('succeeded','failed')),
                    or_(MemoryRunCheckpoint.status.is_(None), MemoryRunCheckpoint.status != 'completed'),
                    or_(MemoryRunCheckpoint.next_attempt_at.is_(None), MemoryRunCheckpoint.next_attempt_at <= utcnow(),
                        (MemoryRunCheckpoint.last_error_code=='daily_budget_exhausted') if budget_available else False))
                .order_by(MemoryRunCheckpoint.last_attempt_at, WorkItemRun.id.desc())
                .limit(max(1, min(int(max_sources), 100))).all())
            for run in runs:
                run_id = run.id
                state = db.get(MemoryRunCheckpoint, run_id)
                if state is None:
                    state = MemoryRunCheckpoint(run_id=run_id, next_offset=0, attempts=0)
                    db.add(state)
                offset = state.next_offset
                attempts = state.attempts + 1
                counts['processed'] += 1
                try:
                    item = db.get(WorkItem, run.work_item_id)
                    owner = str(run.originator_id or (item.creator_id if item else ''))
                    if not item or item.archived_at or not source_is_readable(db, owner, run_id=run_id):
                        raise PermissionError('source_unavailable')
                    content = run.summary or ''
                    segment = content[offset:offset + l0_llm_extractor.MAX_INPUT_CHARS]
                    context = TraceContext(trace_id=uuid.uuid4().hex, owner_id=owner,
                        workspace_id=item.workspace_id, project_id=item.project_id,
                        task_id=item.id, run_id=run.run_id, agent_id=run.agent_id,
                        runtime_registry_id=run.runtime_registry_id, attempt=attempts-1)
                    with bind_context(context):
                        candidates = extractor([segment]) if segment else []
                    # Recheck after inference. Cancellation/revocation cannot admit derived content.
                    if not source_is_readable(db, owner, run_id=run_id):
                        raise PermissionError('source_unavailable')
                    for candidate in candidates or []:
                        if not isinstance(candidate, dict):
                            raise ValueError('invalid_candidate')
                        result = rsi_service.propose_memory(db, layer='L1',
                            kind=candidate.get('kind','positive'), cue=candidate.get('cue',''),
                            lesson=candidate.get('lesson',''), evidence=candidate.get('evidence') or [],
                            owner_id=owner, source_run_id=run_id, source_ref=f'run:{run_id}',
                            scope='project' if item.project_id else 'agent', confounded=True, commit=False)
                        memory = db.get(Memory, result['memory']['id'])
                        memory.workspace_id = item.workspace_id
                        memory.project_id = item.project_id
                        memory.agent_id = run.agent_id
                        memory.source_context_json = {'kind':'run', 'run_id':run_id,
                            'offset_start':offset, 'offset_end':offset + len(segment), 'task_id':item.id}
                    state.next_offset = offset + len(segment)
                    state.status = 'completed' if state.next_offset >= len(content) else 'pending'
                    state.attempts = attempts
                    state.last_attempt_at = utcnow()
                    state.last_error_code = None
                    state.next_attempt_at = None
                    db.commit()
                    counts['created'] += sum(bool(c.get('cue') and c.get('lesson') and c.get('evidence')) for c in candidates or [])
                except Exception as error:
                    db.rollback()
                    state = db.get(MemoryRunCheckpoint, run_id)
                    if state is None:
                        state = MemoryRunCheckpoint(run_id=run_id, next_offset=offset)
                        db.add(state)
                    state.attempts = attempts
                    state.status = 'pending' if l0_llm_extractor.is_budget_exhausted(error) else 'failed'
                    state.last_attempt_at = utcnow()
                    state.last_error_code = (l0_llm_extractor.budget_pause_code(error) if l0_llm_extractor.is_budget_exhausted(error) else 'source_unavailable' if isinstance(error, PermissionError)
                        else 'model_timeout' if '超时' in str(error) else 'extraction_failed')
                    state.next_attempt_at = (l0_llm_extractor.next_budget_window(error=error) if l0_llm_extractor.is_budget_exhausted(error) else utcnow() + datetime.timedelta(seconds=min(3600, 60 * 2**min(attempts-1, 6))))
                    db.commit()
                    counts['failed'] += int(not l0_llm_extractor.is_budget_exhausted(error))
            return counts
        finally:
            lock.execute(text(f'SELECT RELEASE_LOCK({key})'))
