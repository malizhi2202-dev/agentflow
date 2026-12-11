"""Bounded decision transport with provider usage and no prompt persistence."""
import hashlib
import json
import logging
import uuid
from contextlib import nullcontext
import httpx
from models.decision_runtime import DecisionInvocation
from models.metrics import SessionMetric
from services.observability import current_context, observe_call

PROBE_TIMEOUT_SECONDS=90.0
INFERENCE_TIMEOUT_SECONDS=45.0
MAX_INPUT_BYTES=32000


class DecisionPayload(dict):
    source_key=None


def mark_route_outcome(value,status,selected_ids=None,*,session_factory=None):
    if not isinstance(value,DecisionPayload) or not value.source_key:return
    from database import SessionLocal
    try:
        with (session_factory or SessionLocal)() as db:
            row=db.get(DecisionInvocation,value.source_key)
            if row:
                row.status=status[:32]
                ids=selected_ids or []
                row.selected_id=str(ids[0]) if len(ids)==1 else None
                if status=='authorization_changed':row.reason_code=status
                db.commit()
    except Exception as exc:
        logging.getLogger(__name__).warning('Decision outcome metadata unavailable: %s',type(exc).__name__)


def _count(value):
    return value if type(value) is int and 0 <= value <= 2**63-1 else None


def _metadata(factory,source_key,**values):
    try:
        with factory() as db:
            if db.query(SessionMetric.id).filter_by(source_key=source_key,event_kind='model').first():
                db.add(DecisionInvocation(source_key=source_key,**values));db.commit()
    except Exception as exc:
        logging.getLogger(__name__).warning('Decision metadata unavailable: %s',type(exc).__name__)


def complete_decision(row,messages,*,purpose,max_tokens,client_factory=None,
                      session_factory=None,client=None,stage='primary',pair_id=None,
                      candidate_version=None):
    if purpose not in ('route','chat_triage','simple_task','probe'):
        raise ValueError('unsupported decision purpose')
    if type(max_tokens) is not int or not 1 <= max_tokens <= 4096:
        raise ValueError('invalid output bound')
    encoded=json.dumps(messages,ensure_ascii=False,sort_keys=True).encode('utf-8')
    if len(encoded)>MAX_INPUT_BYTES:
        raise ValueError('decision input exceeds bound')
    from database import SessionLocal
    factory=session_factory or SessionLocal
    context=current_context()
    source_key='decision:'+uuid.uuid4().hex
    native=str(row.kind or '').lower() in ('ollama','ollama_arch_router')
    provider='ollama' if native else 'openai'
    load_ms=None
    status='inference_error'
    def generate():
        nonlocal load_ms
        from services.encryption_service import decrypt
        headers={'Content-Type':'application/json'}
        if row.api_key_encrypted:
            headers['Authorization']='Bearer '+decrypt(row.api_key_encrypted)
        base=(row.base_url or '').rstrip('/')
        if native:
            endpoint=base.removesuffix('/api')+'/api/chat'
            payload={'model':row.name,'messages':messages,'stream':False,'format':'json','think':False,
                'options':{'temperature':0,'num_predict':max_tokens,'num_ctx':16384}}
        else:
            endpoint=base+'/chat/completions'
            payload={'model':row.name,'messages':messages,'temperature':0,
                'max_tokens':max_tokens,'response_format':{'type':'json_object'}}
        timeout=PROBE_TIMEOUT_SECONDS if purpose=='probe' else INFERENCE_TIMEOUT_SECONDS
        manager=nullcontext(client) if client is not None else (client_factory or httpx.Client)(timeout=timeout)
        with manager as transport:
            response=transport.post(endpoint,headers=headers,json=payload)
            response.raise_for_status()
            body=response.json()
        if not isinstance(body,dict):
            raise ValueError('invalid provider response')
        if native:
            stats={'prompt_tokens':_count(body.get('prompt_eval_count')),
                'completion_tokens':_count(body.get('eval_count')),
                'cache_read_tokens':_count(body.get('prompt_eval_cached_count'))}
            nanos=_count(body.get('load_duration'))
            load_ms=min(2**31-1,nanos//1000000) if nanos is not None else None
        else:
            usage=body.get('usage') if isinstance(body.get('usage'),dict) else {}
            details=usage.get('prompt_tokens_details') or {}
            stats={'prompt_tokens':_count(usage.get('prompt_tokens')),
                'completion_tokens':_count(usage.get('completion_tokens')),
                'cache_read_tokens':_count(details.get('cached_tokens')) if isinstance(details,dict) else None}
        reported=body.get('model')
        stats.update(model=reported if isinstance(reported,str) and reported else row.name,
            model_source='runtime' if isinstance(reported,str) and reported else 'requested')
        return body,stats
    try:
        body,_=observe_call(factory,context=context,source_key=source_key,
            kind='model',name='decision_'+purpose,call=generate) if context else generate()
        try:
            content=(body['message']['content'] if native else body['choices'][0]['message']['content'])
            value=json.loads(content) if isinstance(content,str) else content
            if not isinstance(value,dict):raise ValueError('decision must be an object')
        except (KeyError,IndexError,TypeError,ValueError):
            status='invalid_response'
            raise ValueError('invalid decision response') from None
        status='json_valid'
        result=DecisionPayload(value); result.source_key=source_key if context else None
        return result
    except Exception as exc:
        if isinstance(exc,httpx.TimeoutException):status='timeout'
        exc.decision_source_key=source_key if context else None
        raise
    finally:
        if context:
            # observe_call owns charging. Metadata is written only if the actual
            # model metric exists, never for a pre-provider budget refusal.
            _metadata(factory,source_key,model_id=row.id,purpose=purpose,provider=provider,
                input_sha256=hashlib.sha256(encoded).hexdigest(),candidate_version=candidate_version,
                stage=stage,pair_id=pair_id,status=status,load_ms=load_ms)


def complete_baseline(credential,model,request,*,session_factory=None,stage='baseline',
                      pair_id=None,candidate_version=None):
    from database import SessionLocal
    factory=session_factory or SessionLocal
    context=current_context();source_key='decision:'+uuid.uuid4().hex
    messages=[{'role':'user','content':request}]
    encoded=json.dumps(messages,ensure_ascii=False,sort_keys=True).encode('utf-8')
    status='inference_error'
    def generate():
        if model.get('runtime')=='codex':
            from services.cli_provider import CliProvider
            from services.token_budgets import current_budget,_execution_budget
            policy=current_budget();token=None
            if policy:
                token=_execution_budget.set({**policy,
                    'output_tokens':min(policy['output_tokens'],model['budget_tokens'],1024),
                    'compact_at_tokens':max(policy['compact_at_tokens'],(len(encoded)+2)//3+1024)})
            try:
                text,usage=CliProvider('codex',inference_only=True).chat(messages,'',
                    model.get('model_slug',''),timeout_seconds=60,thinking_level='low')
            finally:
                if token is not None:_execution_budget.reset(token)
        else:
            from services.group_openai_responses import _invoke
            text,usage=_invoke(credential,{**model,'budget_tokens':min(model['budget_tokens'],1024)},request)
        stats=dict(usage or {})
        if not stats.get('model'):
            stats.update(model=model.get('model_slug'),model_source='requested')
        elif not stats.get('model_source'):stats['model_source']='runtime'
        return text,stats
    try:
        minimum=max(8192,min(64000,(len(encoded)+2)//3+min(model['budget_tokens'],1024)+1024))
        answer,_=observe_call(factory,context=context,source_key=source_key,kind='model',
            name='decision_route_baseline',call=generate,minimum_budget_tokens=minimum) if context else generate()
        try:
            value=json.loads(answer)
            if not isinstance(value,dict):raise ValueError('not an object')
        except (ValueError,TypeError):
            status='invalid_response';raise ValueError('invalid baseline response') from None
        status='json_valid'
        result=DecisionPayload(value);result.source_key=source_key if context else None
        return result
    except Exception as exc:
        if isinstance(exc,httpx.TimeoutException):status='timeout'
        exc.decision_source_key=source_key if context else None
        raise
    finally:
        if context:
            _metadata(factory,source_key,model_id=None,purpose='route',
                provider='codex' if model.get('runtime')=='codex' else 'openai_responses',
                input_sha256=hashlib.sha256(encoded).hexdigest(),candidate_version=candidate_version,
                stage=stage,pair_id=pair_id,status=status,load_ms=None)
