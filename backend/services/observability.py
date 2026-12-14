"""Transactional telemetry writes. Caller supplies already-authorized identities."""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import time
import logging
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, fields, replace

from sqlalchemy.exc import IntegrityError
from sqlalchemy import null, func
from models.metrics import SessionMetric
from models.orchestration import TraceSpan
from time_utils import utcnow


@dataclass(frozen=True)
class TraceContext:
    trace_id: str
    owner_id: str = ""
    workspace_id: int | None = None
    project_id: int | None = None
    task_id: int | None = None
    run_id: str | None = None
    conversation_id: int | None = None
    group_id: int | None = None
    agent_id: int | None = None
    runtime_registry_id: int | None = None
    parent_span_id: int | None = None
    attempt: int = 0

    def __post_init__(self):
        if not re.fullmatch(r"[0-9a-f]{32}", self.trace_id):
            raise ValueError("trace_id must be 32 lowercase hex characters")
        if len(self.owner_id) > 64 or (self.run_id is not None and len(self.run_id) > 80):
            raise ValueError("context identity too long")
        if type(self.attempt) is not int or self.attempt < 0:
            raise ValueError('invalid attempt')
        for key in ("workspace_id", "project_id", "task_id", "conversation_id", "group_id", "agent_id", "runtime_registry_id", "parent_span_id"):
            value = getattr(self, key)
            if value is not None and (type(value) is not int or value <= 0):
                raise ValueError(f"invalid {key}")

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict) or set(value) - {f.name for f in fields(cls)}:
            raise ValueError("invalid persisted trace context")
        return cls(**value)

    def child(self, span_id, **changes):
        return replace(self, parent_span_id=span_id, **changes)


_context = ContextVar("agentflow_trace_context", default=None)


def current_context() -> TraceContext | None:
    return _context.get()


@contextmanager
def bind_context(context: TraceContext):
    token = _context.set(context)
    try:
        yield context
    finally:
        _context.reset(token)


def _usage(value):
    if value is None:
        return {key: None for key in ("input_tokens", "output_tokens", "total_tokens", "cache_read_tokens", "cache_write_tokens", "cost_usd_ticks")}
    if not isinstance(value, dict):
        raise ValueError("usage must be an object or absent")
    result = {}
    for key in ("input_tokens", "output_tokens", "total_tokens", "cache_read_tokens", "cache_write_tokens", "cost_usd_ticks"):
        number = value.get(key)
        if number is not None and (type(number) is not int or not 0 <= number <= 2**63 - 1):
            raise ValueError(f"invalid {key}")
        result[key] = number
    return result


def record_call(db, *, context: TraceContext, source_key: str, kind: str, name: str,
                status: str, duration_ms: int, usage=None, model_name=None,
                error_code=None, usage_source="provider", model_source=None, links=None) -> dict:
    """Flush into the caller's transaction; never commit business data here."""
    if kind not in {"model", "run", "tool", "agent", "dispatch", "http", "retry", "queue"}:
        raise ValueError("invalid telemetry kind")
    if not source_key or len(source_key) > 191 or not re.fullmatch(r"[\w.:/\-]+", source_key):
        raise ValueError("invalid source_key")
    if status not in {"success", "error", "cancelled", "running", "queued"}:
        raise ValueError("invalid telemetry status")
    if type(duration_ms) is not int or not 0 <= duration_ms <= 2**31-1:
        raise ValueError("invalid duration")
    if error_code is not None and not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", error_code):
        raise ValueError("error_code must be a category, never raw error text")
    if context.parent_span_id is not None:
        parent = db.query(TraceSpan).filter_by(id=context.parent_span_id).with_for_update().first()
        if parent is None:
            # Original business evidence survives telemetry retention. A resumed
            # call starts a visible fragment instead of inventing an expired parent.
            context = replace(context, parent_span_id=None)
        elif parent.trace_id != context.trace_id or parent.owner_id != context.owner_id:
            raise ValueError("parent span does not belong to this trace")
    values = context.to_dict()
    fingerprint = hashlib.sha256(json.dumps({**values, "kind": kind}, sort_keys=True).encode()).hexdigest()

    def existing_result(span):
        if span.context_fingerprint != fingerprint:
            raise ValueError("source_key belongs to another execution identity")
        metric = db.query(SessionMetric.id).filter_by(source_key=source_key).first()
        return {"span_id": span.id, "metric_id": metric[0] if metric else None, "idempotent": True}

    existing = db.query(TraceSpan).filter_by(source_key=source_key).first()
    if existing:
        return existing_result(existing)

    counts = _usage(usage)
    now = utcnow()
    business = {key: value for key, value in values.items() if key not in {"trace_id", "owner_id", "parent_span_id", "attempt"}}
    total = counts['total_tokens'] if counts['total_tokens'] is not None else (counts['input_tokens'] + counts['output_tokens']
             if counts['input_tokens'] is not None and counts['output_tokens'] is not None else None)
    if total is not None and total > 2**63-1:
        raise ValueError("total tokens overflow")
    try:
        with db.begin_nested():
            span = TraceSpan(**business, trace_id=context.trace_id, parent_span_id=context.parent_span_id,
                source_key=source_key, context_fingerprint=fingerprint, owner_id=context.owner_id, attempt=context.attempt,
                name=str(name)[:128], span_type={"model": "model_call", "tool": "tool_call", "agent": "agent_call", "queue": "queue_wait"}.get(kind, kind),
                status={"success": "ok"}.get(status, status), duration_ms=duration_ms,
                tokens=total or 0 if kind in {"model", "run"} else 0,
                started_at=now-datetime.timedelta(milliseconds=duration_ms), finished_at=now,
                timestamp=now, to_agent_id=context.agent_id, error_code=error_code,
                links_json=json.dumps(links or []))
            db.add(span)
            db.flush()
            metric = None
            if kind in {"model", "run"}:
                metric = SessionMetric(**business, session_id=f"conversation:{context.conversation_id}" if context.conversation_id else context.trace_id,
                    entity_type="agent" if context.agent_id else "project" if context.project_id else "unknown",
                    entity_id=context.agent_id or context.project_id or 0, owner_id=context.owner_id,
                    trace_id=context.trace_id, span_id=span.id, source_key=source_key, event_kind=kind,
                    usage_source=usage_source, model_name=str(model_name or "")[:128],
                    model_source=(model_source if model_source in {'response','runtime','requested'} else 'response') if model_name else None,
                    prompt_tokens=counts['input_tokens'] if counts['input_tokens'] is not None else null(),
                    completion_tokens=counts['output_tokens'] if counts['output_tokens'] is not None else null(),
                    total_tokens=total if total is not None else null(),
                    cache_read_tokens=counts['cache_read_tokens'], cache_write_tokens=counts['cache_write_tokens'],
                    cost_usd_ticks=counts['cost_usd_ticks'], duration_ms=duration_ms,
                    status=status, tool_name="chat" if kind == "model" and name == "chat" else "", timestamp=now)
                db.add(metric)
                db.flush()
            result = {"span_id": span.id, "metric_id": metric.id if metric else None, "idempotent": False}
        return result
    except IntegrityError:
        existing = db.query(TraceSpan).filter_by(source_key=source_key).first()
        if existing is None:
            raise
        return existing_result(existing)


def observe_call(session_factory, *, context, source_key, kind, name, call, minimum_budget_tokens=None):
    """Observe external execution without persisting its input or output body."""
    started = time.monotonic()
    result = None
    failure = None
    parent_id = None
    body_context = context
    budget_token = None
    budget_key = None
    if kind == 'model' and context and context.workspace_id and context.owner_id:
        from services import token_budgets
        budget_key = 'model:' + hashlib.sha256(source_key.encode()).hexdigest()
        wait_deadline=time.monotonic()+token_budgets.ADMISSION_WAIT_SECONDS
        while True:
            try:
                with session_factory() as db:
                    workload='memory' if name in ('memory_extraction','public_skill_extraction','delivery_reflection') else 'model'
                    reservation = token_budgets.reserve(db, context, budget_key,initial=32000 if workload=='memory' else 64000,
                        kind=workload,minimum=minimum_budget_tokens)
                    policy = token_budgets.execution_policy(reservation,db)
                    db.commit()
                break
            except token_budgets.BudgetDenied as exc:
                if exc.reason not in ('concurrency','window') or time.monotonic()>=wait_deadline:
                    raise
                from services.execution_control import check_cancelled
                check_cancelled()
                time.sleep(min(1,max(0,wait_deadline-time.monotonic())))
        budget_token = token_budgets._execution_budget.set(policy)
    if kind != 'model':
        try:
            with session_factory() as db:
                receipt = record_call(db, context=context, source_key=source_key, kind=kind,
                    name=name, status='running', duration_ms=0)
                parent_id = receipt['span_id']
                db.commit()
            body_context = context.child(parent_id)
        except Exception as exc:
            logging.getLogger(__name__).warning('Telemetry start failed: %s', type(exc).__name__)
    try:
        with bind_context(body_context):
            result = call()
        return result
    except BaseException as exc:
        failure = exc
        raise
    finally:
        if budget_token is not None:
            token_budgets._execution_budget.reset(budget_token)
        if budget_key:
            measured = None
            if isinstance(failure, token_budgets.BudgetDenied):
                measured=0  # Explicit preflight refusal: provider was not started.
            stats = getattr(failure, 'provider_usage', None)
            if isinstance(result,tuple) and len(result)==2 and isinstance(result[1],dict):
                stats=result[1]
            if isinstance(stats, dict):
                incoming=stats.get('prompt_tokens',stats.get('input_tokens'))
                outgoing=stats.get('completion_tokens',stats.get('output_tokens'))
                if type(incoming) is int and incoming>=0 and type(outgoing) is int and outgoing>=0:
                    measured=incoming+outgoing
            try:
                with session_factory() as db:
                    token_budgets.settle(db,budget_key,measured)
                    db.commit()
            except Exception as exc:
                logging.getLogger(__name__).error('Budget settlement retained reservation: %s',type(exc).__name__)
        try:
            usage = None
            model_name = None
            status = 'error' if failure is not None else 'success'
            if kind == 'model' and isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
                reported = result[1]
                usage = {"input_tokens": reported.get('prompt_tokens', reported.get('input_tokens')),
                         "output_tokens": reported.get('completion_tokens', reported.get('output_tokens')),
                         "total_tokens": reported.get('total_tokens'),
                         "cache_read_tokens": reported.get('cache_read_tokens'),
                         "cache_write_tokens": reported.get('cache_write_tokens'),
                         "cost_usd_ticks": reported.get('cost_usd_ticks')}
                model_name = reported.get('model') or reported.get('model_name')
            if kind == 'tool' and isinstance(result, dict) and result.get('error'):
                status = 'error'
            with session_factory() as db:
                duration = min(2**31-1, int((time.monotonic()-started)*1000))
                error = type(failure).__name__[:64] if failure else 'tool_error' if status == 'error' else None
                if parent_id is not None:
                    span = db.query(TraceSpan).filter_by(id=parent_id).with_for_update().one()
                    if span.status == 'running':
                        span.status = 'ok' if status == 'success' else status
                        span.duration_ms = duration
                        span.finished_at = utcnow()
                        span.timestamp = span.finished_at
                        span.error_code = error
                else:
                    preflight_refused=budget_key and isinstance(failure,token_budgets.BudgetDenied)
                    record_call(db, context=context, source_key=source_key, kind='dispatch' if preflight_refused else kind, name='budget_wait' if preflight_refused else name,
                        status=status, duration_ms=duration, usage=usage, model_name=model_name,
                        model_source=reported.get('model_source') if kind == 'model' and isinstance(result, tuple) and isinstance(result[1], dict) else None,
                        error_code=error)
                db.commit()
        except Exception as exc:
            logging.getLogger(__name__).warning('Telemetry write failed: %s', type(exc).__name__)


def start_scope(session_factory, *, context, source_key, name):
    started=time.monotonic()
    try:
        with session_factory() as db:
            receipt=record_call(db,context=context,source_key=source_key,kind='agent',
                name=name,status='running',duration_ms=0)
            db.commit()
        return context.child(receipt['span_id']),(receipt['span_id'],started)
    except Exception as exc:
        logging.getLogger(__name__).warning('Telemetry scope start failed: %s',type(exc).__name__)
        return context,None


def finish_scope(session_factory, handle, *, status):
    if handle is None:
        return
    try:
        with session_factory() as db:
            span=db.query(TraceSpan).filter_by(id=handle[0]).with_for_update().first()
            if span and span.status=='running':
                span.status='ok' if status=='success' else status
                span.finished_at=utcnow();span.timestamp=span.finished_at
                span.duration_ms=min(2**31-1,int((time.monotonic()-handle[1])*1000))
            db.commit()
    except Exception as exc:
        logging.getLogger(__name__).warning('Telemetry scope finish failed: %s',type(exc).__name__)


def chat_context(session_factory, *, run_id=None, conversation_id=None,
                 agent_id=None, owner_id=None, message_id=None):
    """Recover persisted context only from server-selected chat identities."""
    from models.chat_run import ChatRun
    from models.conversation import Conversation
    with session_factory() as db:
        run = db.get(ChatRun, run_id) if run_id is not None else (
            db.query(ChatRun).filter_by(agent_message_id=message_id).first() if message_id else None)
        conversation = db.get(Conversation, run.conversation_id if run else conversation_id)
        if conversation is None:
            raise ValueError('trace conversation missing')
        inherited = current_context()
        if (inherited and inherited.workspace_id == conversation.workspace_id
                and inherited.owner_id == str(owner_id or conversation.owner_id) and run is None):
            return replace(inherited, conversation_id=conversation.id,
                           agent_id=agent_id or conversation.agent_id)
        if run and run.trace_context_json:
            saved = run.trace_context_json
            if isinstance(saved, str):
                saved = json.loads(saved)
            return replace(TraceContext.from_dict(saved), attempt=max(0, run.attempts - 1))
        owner = (run.caller_user_id or conversation.owner_id) if run else owner_id or conversation.owner_id
        key = (f'group-request:{run.group_request_id}' if run and run.group_request_id else
               f'chat-run:{run.id}' if run else f'chat-message:{message_id}')
        context = TraceContext(trace_id=uuid.uuid5(uuid.NAMESPACE_URL, 'agentflow:'+key).hex,
            owner_id=str(owner), workspace_id=conversation.workspace_id,
            project_id=conversation.project_id, conversation_id=conversation.id,
            group_id=conversation.id if conversation.kind == 'group' else None,
            agent_id=(run.agent_id or conversation.agent_id) if run else agent_id or conversation.agent_id,
            run_id=f'chat:{run.id}' if run else f'message:{message_id}', attempt=max(0, run.attempts - 1) if run else 0)
        if run:
            run.trace_context_json=context.to_dict()
            db.commit()
        return context


def run_context(db, run, item):
    """Freeze a task admission's authorized scope before asynchronous execution."""
    saved = TraceContext.from_dict(json.loads(run.trace_context_json)) if run.trace_context_json else None
    inherited = saved or current_context()
    owner = str(run.originator_id or item.creator_id)
    if inherited and inherited.workspace_id == item.workspace_id and inherited.owner_id == owner:
        context = replace(inherited, task_id=item.id, run_id=run.run_id, agent_id=run.agent_id,
            project_id=run.project_id_snapshot if run.project_snapshot_recorded else item.project_id,
            runtime_registry_id=run.runtime_registry_id,
            conversation_id=run.conversation_id or inherited.conversation_id)
    else:
        context = TraceContext(trace_id=uuid.uuid5(uuid.NAMESPACE_URL,
            'agentflow:task-run:'+(run.action_scope_id or run.run_id)).hex,
            owner_id=owner, workspace_id=item.workspace_id, task_id=item.id,
            project_id=run.project_id_snapshot if run.project_snapshot_recorded else None,
            run_id=run.run_id, agent_id=run.agent_id, conversation_id=run.conversation_id,
            runtime_registry_id=run.runtime_registry_id)
    run.trace_context_json = json.dumps(context.to_dict(), separators=(',', ':'))
    return context


def start_run_span(db, run, item):
    db.flush()
    db.refresh(run)
    context = run_context(db, run, item)
    source_key = 'execution:'+run.run_id
    root = db.query(TraceSpan).filter_by(source_key=source_key).first()
    if root is None:
        began=run.started_at or utcnow()
        wait=max(0,min(2**31-1,int((began-run.created_at).total_seconds()*1000)))
        queued=record_call(db,context=context,source_key='queue:'+run.run_id,kind='queue',
            name='waiting_for_executor',status='success',duration_ms=wait)
        queue_span=db.get(TraceSpan,queued['span_id'])
        queue_span.started_at=run.created_at
        queue_span.finished_at=began
        queue_span.timestamp=began
        context=context.child(queue_span.id)
        receipt = record_call(db, context=context, source_key=source_key, kind='agent',
            name='task_execution', status='running', duration_ms=0)
        root_id = receipt['span_id']
    else:
        if root.trace_id != context.trace_id or root.owner_id != context.owner_id:
            raise ValueError('run telemetry identity mismatch')
        root_id = root.id
    context = context.child(root_id)
    run.trace_context_json = json.dumps(context.to_dict(), separators=(',', ':'))
    return context


def record_run_usage(db, run, item, *, usage_source='executor_run'):
    context = run_context(db, run, item)
    duration = max(0, min(2**31-1, int(((run.finished_at or utcnow())-
        (run.started_at or run.created_at)).total_seconds()*1000)))
    status = 'success' if run.status == 'succeeded' else 'cancelled' if run.status == 'cancelled' else 'error'
    values = {"input_tokens": run.usage_input_tokens, "output_tokens": run.usage_output_tokens,
        "cache_read_tokens": run.usage_cache_read_tokens, "cache_write_tokens": run.usage_cache_write_tokens,
        "cost_usd_ticks": run.usage_cost_usd_ticks}
    receipt = record_call(db, context=context, source_key='executor-run:'+run.run_id,
        kind='run', name='executor_usage', status=status, duration_ms=duration,
        usage=values, model_name=run.usage_model, model_source=run.usage_model_source, usage_source=usage_source)
    finish_run_span(db, run)
    return receipt


def finish_run_span(db, run):
    root = db.query(TraceSpan).filter_by(source_key='execution:'+run.run_id).first()
    if root and root.status == 'running':
        root.status = 'ok' if run.status == 'succeeded' else 'cancelled' if run.status == 'cancelled' else 'error'
        root.finished_at = run.finished_at
        root.timestamp = run.finished_at or utcnow()
        root.duration_ms = max(0, min(2**31-1, int(((run.finished_at or utcnow())-
            (run.started_at or run.created_at)).total_seconds()*1000)))


def reconcile_terminal_run_spans(db, *, batch_size=100):
    """Repair missed telemetry finalization solely from persisted terminal runs."""
    from models.collab import WorkItemRun
    pairs = (db.query(TraceSpan, WorkItemRun).join(WorkItemRun,
        TraceSpan.source_key == func.concat('execution:', WorkItemRun.run_id))
        .filter(TraceSpan.status == 'running', TraceSpan.run_id == WorkItemRun.run_id,
            TraceSpan.task_id == WorkItemRun.work_item_id,
            WorkItemRun.status.in_(('succeeded', 'failed', 'cancelled')),
            WorkItemRun.finished_at.is_not(None))
        .order_by(TraceSpan.id).limit(max(1, min(batch_size, 100))).all())
    for span, run in pairs:
        span.status = 'ok' if run.status == 'succeeded' else 'cancelled' if run.status == 'cancelled' else 'error'
        span.finished_at = span.timestamp = run.finished_at
        span.duration_ms = max(0, min(2**31-1, int((run.finished_at -
            (run.started_at or run.created_at)).total_seconds()*1000)))
    db.commit()
    return len(pairs)


def cleanup_traces(db, *, days=30, batch_size=100, now=None):
    """Delete only complete, inactive telemetry traces; never business records."""
    if days <= 0:
        return {'traces':0,'spans':0,'metrics':0,'skipped_oversize':0,'decision_pairs':0}
    cutoff=(now or utcnow())-datetime.timedelta(days=days)
    candidates=(db.query(TraceSpan.trace_id).filter(TraceSpan.source_key.is_not(None))
        .group_by(TraceSpan.trace_id).having(func.max(TraceSpan.timestamp)<cutoff)
        .order_by(func.max(TraceSpan.timestamp),TraceSpan.trace_id).limit(max(1,min(batch_size,100))).all())
    result={'traces':0,'spans':0,'metrics':0,'skipped_oversize':0,'decision_pairs':0}
    from models.decision_runtime import DecisionPair
    pair_ids=[row[0] for row in db.query(DecisionPair.id).filter(DecisionPair.created_at<cutoff)
        .order_by(DecisionPair.created_at).limit(max(1,min(batch_size,100))).all()]
    if pair_ids:
        result['decision_pairs']=db.query(DecisionPair).filter(DecisionPair.id.in_(pair_ids),
            DecisionPair.created_at<cutoff).delete(synchronize_session=False)
    from models.token_budget import TokenContextCheckpoint
    checkpoint_ids=[row[0] for row in db.query(TokenContextCheckpoint.id).filter(TokenContextCheckpoint.created_at<cutoff).limit(100).all()]
    if checkpoint_ids:
        db.query(TokenContextCheckpoint).filter(TokenContextCheckpoint.id.in_(checkpoint_ids)).delete(synchronize_session=False)
    for (trace_id,) in candidates:
        # Current locking reads fence a fresh child insert against the parent.
        rows=(db.query(TraceSpan).filter_by(trace_id=trace_id).order_by(TraceSpan.id)
              .with_for_update().limit(10001).all())
        if len(rows)>10000:
            result['skipped_oversize']+=1
            continue
        if not rows or any(row.source_key is None or row.timestamp>=cutoff or
                           row.status in ('running','queued') for row in rows):
            continue
        result['metrics']+=db.query(SessionMetric).filter(SessionMetric.trace_id==trace_id,
            SessionMetric.source_key.is_not(None)).delete(synchronize_session=False)
        result['spans']+=db.query(TraceSpan).filter(TraceSpan.id.in_([r.id for r in rows])).delete(synchronize_session=False)
        result['traces']+=1
    db.commit()
    return result
