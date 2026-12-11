"""Pure comparison arithmetic. A difference is not a causal project gain."""


def run_decision_path(primary,baseline,validate,*,paired):
    """Invoke only pure decisions. There is deliberately no execution callback."""
    report={'candidate_keys':[],'baseline_key':None,'agreement':None,
        'primary_status':'unknown','baseline_status':None,'status':'not_requested'}
    selected=None
    try:
        selected=primary()
        key=getattr(selected,'source_key',None)
        if key:report['candidate_keys'].append(key)
        validate(selected)
        report['primary_status']='valid'
    except Exception as exc:
        key=getattr(exc,'decision_source_key',None)
        if key and key not in report['candidate_keys']:report['candidate_keys'].append(key)
        import httpx
        from fastapi import HTTPException
        if isinstance(exc,HTTPException) and exc.status_code in (403,404,409):
            report.update(primary_status='authorization_changed',status='authorization_changed')
            exc.decision_report=report
            raise
        report['primary_status']='timeout' if isinstance(exc,httpx.TimeoutException) else 'invalid_decision' if isinstance(exc,ValueError) else 'inference_error'
        selected=None
    if selected is not None and not paired:return selected,report
    try:
        reference=baseline()
        report['baseline_key']=getattr(reference,'source_key',None)
        validate(reference)
        report['baseline_status']='valid'
    except Exception as exc:
        report['baseline_key']=report['baseline_key'] or getattr(exc,'decision_source_key',None)
        from fastapi import HTTPException
        if isinstance(exc,HTTPException) and exc.status_code in (403,404,409):
            report.update(baseline_status='authorization_changed',status='authorization_changed')
            exc.decision_report=report
            raise
        report['baseline_status']='inference_error'
        report['status']='incomplete'
        if selected is not None:return selected,report
        if report['baseline_key'] and report['baseline_key'] not in report['candidate_keys']:
            report['candidate_keys'].append(report['baseline_key'])
        exc.decision_report=report
        raise
    report['status']='complete' if paired else 'not_requested'
    if selected is None:
        if report['baseline_key']:report['candidate_keys'].append(report['baseline_key'])
        return reference,report
    fields=('intent','candidate_ids','rule_intent','request_id','required_resources')
    report['agreement']=all(selected.get(field)==reference.get(field) for field in fields)
    return selected,report


def claim_pair(session_factory,binding,actor,source_message_id,input_sha256,candidate_version):
    """Recheck the group grant, then reserve at most ten non-replayed samples."""
    import re
    import uuid
    from models.decision_runtime import GroupDecisionBinding,DecisionPair
    from models.group_routing import GroupPolicy
    from models.message import Message
    from services.conversation_access import require_group_member
    from services.group_decision_binding import routing_binding_snapshot
    if (not re.fullmatch('[0-9a-f]{64}',input_sha256)
            or not re.fullmatch('[0-9a-f]{64}',candidate_version)):
        raise ValueError('invalid comparison fingerprint')
    with session_factory() as db:
        conversation,_=require_group_member(db,binding['conversation_id'],actor,lock=True)
        policy=db.query(GroupPolicy).filter_by(conversation_id=conversation.id).populate_existing().with_for_update().first()
        row=db.query(GroupDecisionBinding).filter_by(conversation_id=conversation.id).populate_existing().with_for_update().first()
        source=db.query(Message).filter_by(id=source_message_id,conversation_id=conversation.id,
            sender_user_id=actor['id'],role='user',status='done').first()
        if (not row or row.version!=binding['revision'] or row.model_id!=binding['model_id']
                or not policy or policy.routing_agent_id!=row.router_agent_id
                or not source or source.group_policy_revision!=policy.revision):
            return False,None
        current,_=routing_binding_snapshot(db,conversation,actor,row.router_agent_id)
        if (not current or (binding.get('model_fingerprint') is not None
                and current['model_fingerprint']!=binding['model_fingerprint'])):
            return False,None
        if (db.query(DecisionPair.id).filter_by(conversation_id=conversation.id,
                source_message_id=source_message_id).first() or row.pairs_used>=row.pair_limit):
            return True,None
        pair_id=str(uuid.uuid4())
        db.add(DecisionPair(id=pair_id,conversation_id=conversation.id,source_message_id=source_message_id,
            owner_id=actor['id'],workspace_id=conversation.workspace_id,binding_revision=row.version,
            input_sha256=input_sha256,candidate_version=candidate_version,status='started',candidate_keys=[]))
        row.pairs_used+=1
        db.commit()
        return True,pair_id


def run_group_decision(credential,model,payload,request,*,session_factory=None,verify=None):
    import hashlib
    import json
    from types import SimpleNamespace
    from database import SessionLocal
    from models.decision_runtime import DecisionPair,DecisionInvocation
    from services.decision_runtime import complete_decision,complete_baseline
    from services.observability import current_context
    from services.group_dispatch import _resolve_group_decision
    from fastapi import HTTPException
    context=current_context()
    if not context or not context.workspace_id:raise ValueError('authorized group context required')
    binding=model['decision_binding'];factory=session_factory or SessionLocal
    from services.arch_router_adapter import KIND,PROTOCOL,build_request,normalize
    labels=None
    version=model['candidate_version']
    if binding['kind'].lower()==KIND:
        request,labels=build_request(payload)
        version=hashlib.sha256((version+':'+PROTOCOL).encode()).hexdigest()
    messages=[{'role':'user','content':request}]
    input_hash=hashlib.sha256(json.dumps(messages,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    authorized,pair_id=claim_pair(factory,binding,{'id':context.owner_id,'workspace_id':context.workspace_id},
        payload['source']['message_id'],input_hash,version)
    if not authorized:raise HTTPException(409,'群决策授权已变化')
    row=SimpleNamespace(id=binding['model_id'],name=binding['name'],kind=binding['kind'],
        base_url=binding['base_url'],api_key_encrypted=binding['api_key_encrypted'])
    def adapted(value):
        if labels is None:return value
        from services.decision_runtime import DecisionPayload
        try:
            result=DecisionPayload(normalize(value,labels));result.source_key=value.source_key
            return result
        except ValueError as exc:
            exc.decision_source_key=getattr(value,'source_key',None)
            raise
    output_bound=min(model['budget_tokens'],128 if labels is not None else 1024)
    def primary():
        if verify:verify()
        return adapted(complete_decision(row,messages,purpose='route',max_tokens=output_bound,
            session_factory=factory,pair_id=pair_id,candidate_version=version))
    def baseline():
        if verify:verify()
        return adapted(complete_baseline(credential,{**model,'budget_tokens':output_bound},request,session_factory=factory,
            pair_id=pair_id,candidate_version=version))
    def validate(value):
        _resolve_group_decision(value,{'payload':payload,'needs_confirmation':False})
        return value
    failure=None
    try:
        value,report=run_decision_path(primary,baseline,validate,paired=pair_id is not None)
    except Exception as exc:
        report=getattr(exc,'decision_report',None)
        if not report:raise
        failure=exc;value=None
    try:
        _save_report(factory,pair_id,report)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Decision comparison metadata unavailable: %s',type(exc).__name__)
    if failure is not None:raise failure
    return value


def _save_report(factory,pair_id,report):
    from models.decision_runtime import DecisionPair,DecisionInvocation
    with factory() as db:
        for key in report['candidate_keys']:
            invocation=db.get(DecisionInvocation,key)
            if invocation and key!=report['baseline_key']:
                if report['status']=='authorization_changed':
                    invocation.status=invocation.reason_code='authorization_changed'
                else:
                    invocation.status='valid_decision' if report['primary_status']=='valid' else report['primary_status']
        if report['baseline_key']:
            invocation=db.get(DecisionInvocation,report['baseline_key'])
            if invocation:
                fallback=report['primary_status']!='valid'
                invocation.stage='fallback' if fallback else 'baseline'
                invocation.status=('valid_fallback' if fallback else 'comparison_valid') if report['baseline_status']=='valid' else 'inference_error'
                invocation.reason_code='primary_failed' if fallback else None
        if pair_id:
            pair=db.get(DecisionPair,pair_id)
            if pair is not None:
                pair.candidate_keys=list(dict.fromkeys(report['candidate_keys']))
                pair.baseline_key=report['baseline_key'];pair.agreement=report['agreement']
                pair.status=report['status']
        db.commit()


def summarize_pair(pair,metrics):
    keys=list(dict.fromkeys(pair.candidate_keys or []))
    def total(field):
        values=[metrics.get(key,{}).get(field) for key in keys]
        return sum(values) if values and all(type(value) is int and value>=0 for value in values) else None
    candidate_tokens=total('total_tokens')
    candidate_ms=total('duration_ms')
    baseline=metrics.get(pair.baseline_key,{})
    def known(value):return value if type(value) is int and value>=0 else None
    baseline_tokens=known(baseline.get('total_tokens'))
    baseline_ms=known(baseline.get('duration_ms'))
    token_delta=baseline_tokens-candidate_tokens if baseline_tokens is not None and candidate_tokens is not None else None
    latency_delta=baseline_ms-candidate_ms if baseline_ms is not None and candidate_ms is not None else None
    return {'candidate_tokens':candidate_tokens,'baseline_tokens':baseline_tokens,
        'token_delta':token_delta,'candidate_ms':candidate_ms,'baseline_ms':baseline_ms,
        'latency_delta_ms':latency_delta,
        'speedup_rate':latency_delta/baseline_ms if latency_delta is not None and baseline_ms else None,
        'agreement':pair.agreement,'correct':None,'quality_label':'未标注正确率'}
