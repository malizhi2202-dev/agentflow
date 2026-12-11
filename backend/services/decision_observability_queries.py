"""Decision views reuse current telemetry ACLs; metadata never adds charges."""
import math
import statistics
from sqlalchemy import func, or_, and_
from models.metrics import SessionMetric
from models.decision_runtime import DecisionInvocation, DecisionPair
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from services.observability_queries import visible_query, _iso
from services.decision_pairs import summarize_pair


def decisions(db,user,*,limit=20,offset=0,model_name=None,purpose=None,outcome=None,**filters):
    project_id=filters.pop('project_id',None)
    visible=visible_query(db,SessionMetric,user,**filters).filter(SessionMetric.event_kind=='model')
    if project_id is not None:
        from models.project import Project
        from services.project_access import can_read_project
        project=db.get(Project,project_id)
        readable=bool(project and can_read_project(db,project,user))
        groups=db.query(Conversation.id).filter(Conversation.project_id==project_id,
            Conversation.workspace_id==user['workspace_id'],Conversation.kind=='group')
        # Keep original attribution intact. A currently linked, currently visible
        # group can supply pre-creation context, never retroactive project charges.
        visible=visible.filter(or_(SessionMetric.project_id==project_id,
            and_(SessionMetric.project_id.is_(None),SessionMetric.conversation_id.in_(groups)))
            if readable else SessionMetric.id<0)
    query=visible.join(DecisionInvocation,DecisionInvocation.source_key==SessionMetric.source_key)
    if model_name:query=query.filter(SessionMetric.model_name==model_name)
    if purpose:query=query.filter(DecisionInvocation.purpose==purpose)
    if outcome:query=query.filter(DecisionInvocation.status==outcome)
    total=query.count()
    sums=query.with_entities(func.sum(SessionMetric.total_tokens),func.sum(SessionMetric.prompt_tokens),
        func.sum(SessionMetric.completion_tokens),func.sum(SessionMetric.duration_ms),
        func.count(SessionMetric.total_tokens)).one()
    durations=[r[0] for r in query.with_entities(SessionMetric.duration_ms) if r[0] is not None]
    durations.sort()
    summary={'calls':total,'total_tokens':int(sums[0]) if sums[0] is not None else None,
        'input_tokens':int(sums[1]) if sums[1] is not None else None,
        'output_tokens':int(sums[2]) if sums[2] is not None else None,
        'total_ms':int(sums[3]) if sums[3] is not None else None,'unknown_usage':total-int(sums[4]),
        'median_ms':statistics.median(durations) if durations else None,
        'p95_ms':durations[math.ceil(.95*len(durations))-1] if durations else None}
    rows=query.add_entity(DecisionInvocation).order_by(SessionMetric.timestamp.desc(),SessionMetric.id.desc()).offset(offset).limit(limit)
    items=[]
    for metric,inv in rows:
        item=metric.to_dict()
        # No prompts, error bodies, endpoint credentials or free-form reasoning.
        item.pop('error_msg',None)
        item.update(purpose=inv.purpose,provider=inv.provider,stage=inv.stage,outcome=inv.status,
            reason_code=inv.reason_code,selected_id=inv.selected_id,load_ms=inv.load_ms,pair_id=inv.pair_id)
        if project_id is not None:
            item.update(related_project_id=project_id,project_association=(
                'recorded' if metric.project_id==project_id else 'current_group_link'))
        items.append(item)
    model_options=[r[0] for r in visible.join(DecisionInvocation,
        DecisionInvocation.source_key==SessionMetric.source_key).with_entities(SessionMetric.model_name).distinct().order_by(SessionMetric.model_name)]
    # A pair is shown only when every referenced call remains visible, and all
    # calls satisfy the requested scope. Never publish partially visible costs.
    keys=query.with_entities(SessionMetric.source_key).subquery()
    pair_ids=db.query(DecisionInvocation.pair_id).filter(DecisionInvocation.source_key.in_(db.query(keys.c.source_key)),
        DecisionInvocation.pair_id.is_not(None)).distinct()
    groups=db.query(Conversation.id).join(ConversationMember,ConversationMember.conversation_id==Conversation.id).filter(
        Conversation.workspace_id==user['workspace_id'],Conversation.kind=='group',Conversation.archived_at.is_(None),
        ConversationMember.member_kind=='user',ConversationMember.user_id==str(user['id']),ConversationMember.left_at.is_(None))
    pairs=db.query(DecisionPair).filter(DecisionPair.workspace_id==user['workspace_id'],DecisionPair.id.in_(pair_ids),
        DecisionPair.conversation_id.in_(groups))
    pair_items=[]
    for pair in pairs.order_by(DecisionPair.created_at.desc(),DecisionPair.id):
        referenced=set(pair.candidate_keys or [])
        if pair.baseline_key:referenced.add(pair.baseline_key)
        if not referenced:continue
        metrics={m.source_key:{'total_tokens':m.total_tokens,'duration_ms':m.duration_ms}
            for m in visible.filter(SessionMetric.source_key.in_(referenced))}
        if set(metrics)!=referenced:continue
        # A model/purpose/outcome selection must not let the baseline disappear
        # from accounting, but the pair must have at least one matching call.
        pair_items.append({'id':pair.id,'conversation_id':pair.conversation_id,'status':pair.status,
            'created_at':_iso(pair.created_at),**summarize_pair(pair,metrics)})
    token_deltas=[p['token_delta'] for p in pair_items if p['token_delta'] is not None]
    time_deltas=[p['latency_delta_ms'] for p in pair_items if p['latency_delta_ms'] is not None]
    known_agreement=[p['agreement'] for p in pair_items if p['agreement'] is not None]
    pair_summary={'count':len(pair_items),'known_token_pairs':len(token_deltas),
        'token_delta':sum(token_deltas) if token_deltas else None,
        'known_latency_pairs':len(time_deltas),'latency_delta_ms':sum(time_deltas) if time_deltas else None,
        'median_latency_delta_ms':statistics.median(time_deltas) if time_deltas else None,
        'agreement_samples':len(known_agreement),'agreement_rate':sum(known_agreement)/len(known_agreement) if known_agreement else None,
        'correctness':None,'quality_label':'未标注正确率'}
    return {'items':items,'total':total,'limit':limit,'offset':offset,'summary':summary,'model_options':model_options,
        'pairs':{'items':pair_items[offset:offset+limit],'total':len(pair_items),'summary':pair_summary},
        'accounting':'Actual model calls counted once. Pair deltas include fallback cost; agreement is not correctness.'}
