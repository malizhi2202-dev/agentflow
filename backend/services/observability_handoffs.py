"""Trace links for already-authorized, durable group collaboration handoffs."""
import uuid
from dataclasses import replace
from models.orchestration import TraceSpan
from services.observability import TraceContext, record_call


def _context(run, conversation):
    if run.trace_context_json:
        return replace(TraceContext.from_dict(run.trace_context_json), attempt=max(0, run.attempts - 1))
    context=TraceContext(trace_id=uuid.uuid5(uuid.NAMESPACE_URL,
        f'agentflow:group-request:{run.group_request_id}').hex,
        owner_id=run.caller_user_id,workspace_id=conversation.workspace_id,
        project_id=conversation.project_id,conversation_id=conversation.id,group_id=conversation.id,
        agent_id=run.agent_id,run_id=f'chat:{run.id}',attempt=max(0, run.attempts - 1))
    run.trace_context_json=context.to_dict()
    return context


def link_handoff(db, conversation, parent, handoff, child=None, *, returning=False):
    source=child if returning and child is not None else parent
    context=_context(source,conversation)
    root=db.query(TraceSpan).filter_by(source_key=f'chat-run-v2:{source.id}:attempt:{context.attempt}:agent').first()
    if root:
        context=context.child(root.id)
    elif returning:
        request=db.query(TraceSpan).filter_by(source_key=f'handoff:{handoff.id}:request').first()
        if request:
            context=context.child(request.id)
    target=parent if returning else child
    dispatch_context=replace(context,agent_id=target.agent_id if target else None)
    links=[]
    if returning and child is not None:
        parent_context=_context(parent,conversation)
        parent_root=db.query(TraceSpan).filter_by(
            source_key=f'chat-run-v2:{parent.id}:attempt:{parent_context.attempt}:agent').first()
        if parent_root:
            links=[{'trace_id':parent_root.trace_id,'span_id':parent_root.id}]
    receipt=record_call(db,context=dispatch_context,source_key=f'handoff:{handoff.id}:'+('return' if returning else 'request'),
        kind='dispatch',name='agent_help_return' if returning and child else 'member_reply' if returning else handoff.kind,
        status='success',duration_ms=0,links=links)
    span=db.get(TraceSpan,receipt['span_id'])
    span.from_agent_id=source.agent_id if child is not None or not returning else None
    span.to_agent_id=target.agent_id if target else None
    if target:
        target.trace_context_json=replace(_context(target,conversation),trace_id=context.trace_id,
            parent_span_id=span.id).to_dict()
