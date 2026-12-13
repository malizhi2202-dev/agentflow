"""Trace metadata is private and follows current source-object ACLs."""
from fastapi import APIRouter,Depends,HTTPException,Query,Request
from sqlalchemy.orm import Session
from database import get_db
from auth import has_permission
from services.workspaces import user_in_workspace
from services import observability_queries as queries

router=APIRouter(prefix='/api/observability',tags=['observability'])


@router.get('/decisions')
def decisions(request:Request,db:Session=Depends(get_db),limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),
              minutes:int=Query(1440,ge=1,le=43200),project_id:int|None=None,task_id:int|None=None,
              conversation_id:int|None=None,agent_id:int|None=None,model_name:str|None=None,
              purpose:str|None=None,outcome:str|None=None):
    from services.decision_observability_queries import decisions as query_decisions
    return query_decisions(db,_user(request,db),limit=limit,offset=offset,model_name=model_name,purpose=purpose,
        outcome=outcome,**_filters(minutes,project_id,task_id,conversation_id,agent_id))


@router.get('/budgets/skills')
def skill_budgets(request:Request,db:Session=Depends(get_db),limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0)):
    from models.token_budget import TokenSkillInvocation,TokenBudgetReservation
    from models.collab import WorkItemRun
    from models.tool import Tool
    from routes.tasks_api import _visible
    actor=_user(request,db)
    rows=[]
    for item in db.query(TokenSkillInvocation).filter_by(owner_id=actor['id'],workspace_id=actor['workspace_id']).order_by(TokenSkillInvocation.created_at.desc()):
        run=db.query(WorkItemRun).filter_by(run_id=item.reservation_key.removeprefix('native:')).first()
        if not run:
            continue
        try:
            _visible(db,actor,run.work_item_id)
        except HTTPException as exc:
            if exc.status_code==404:
                continue
            raise
        skill=db.get(Tool,item.skill_id)
        name=skill.name if skill and (skill.owner_id==actor['id'] or skill.visibility=='public') else f'Skill #{item.skill_id}'
        reservation=db.get(TokenBudgetReservation,item.reservation_key)
        used=item.used_tokens
        if item.status=='active' and reservation:
            delta=max(0,reservation.observed_tokens-item.baseline_tokens)
            used=delta if delta else None
        rows.append({'scope':'skill','scope_id':item.id,'name':name,'limit_tokens':item.limit_tokens,
            'used_tokens':used,'remaining_tokens':max(0,item.limit_tokens-used) if used is not None else None,
            'output_tokens':item.output_tokens,'status':item.status,
            'usage_precision':'observed_runtime_interval_not_provider_skill_exact'})
    return {'items':rows[offset:offset+limit],'total':len(rows),'limit':limit,'offset':offset,
        'policy':{},'accounting':'Per invocation; overlapping task usage is not an extra charge.'}


@router.put('/budgets/policy')
def save_budget_policy(payload:dict,request:Request,db:Session=Depends(get_db)):
    from auth import is_admin
    from models.token_budget import WorkspaceTokenPolicy
    from services import token_budgets as policy
    from time_utils import utcnow
    actor=_user(request,db)
    if not is_admin(actor):
        raise HTTPException(403,'仅管理员可修改预算')
    wid=actor['workspace_id']
    policy.lock(db,wid)
    settings=policy.policy_for(db,wid)
    if not payload or set(payload)-set(settings):
        raise HTTPException(400,'预算参数无效')
    for key,value in payload.items():
        if type(value) is not int or not (0 if key=='interactive_percent' else 1)<=value<=10**12:
            raise HTTPException(400,'预算必须为有效整数')
    settings.update(payload)
    p=settings
    if not (p['agent_concurrency']<=p['concurrency']<=64 and p['interactive_percent']<=50
            and p['refill_tokens']<=p['minute_tokens'] and p['agent_refill']<=p['agent_burst']
            and policy.NATIVE_MINIMUM<=p['run_initial']<=p['run_max']
            and 1024<=p['output_tokens']<=p['compact_at_tokens']
            and p['compact_at_tokens']+p['output_tokens']<=p['context_tokens']<=2000000
            and p['output_tokens']<=p['loop_tokens']<=p['run_max']
            and p['max_loops']<=500 and p['tool_calls']<=100 and p['stall_limit']<=100):
        raise HTTPException(400,'请检查并发、补充速率、单轮预算与上下文预留，任务初始额度不能低于启动门槛')
    row=db.get(WorkspaceTokenPolicy,wid)
    if row is None:
        row=WorkspaceTokenPolicy(workspace_id=wid)
        db.add(row)
    row.settings=p
    row.updated_at=utcnow()
    row.updated_by=actor['id']
    db.commit()
    return {'policy':p}


@router.get('/budgets')
def budgets(request:Request,db:Session=Depends(get_db),limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),
            scope:str=Query('all',pattern='^(all|workspace|background_memory|project|task|agent|conversation)$')):
    from models.token_budget import TokenBudgetAccount,TokenBudgetReservation,TokenBudgetCharge
    from auth import is_admin
    from services import token_budgets as policy
    actor=_user(request,db)
    from sqlalchemy import or_,and_
    query=db.query(TokenBudgetAccount).filter(or_(TokenBudgetAccount.workspace_id==actor['workspace_id'],
        and_(TokenBudgetAccount.scope_type=='agent',TokenBudgetAccount.owner_id==actor['id'])))
    if not is_admin(actor):
        query=query.filter(TokenBudgetAccount.owner_id==actor['id'])
    settings=policy.policy_for(db,actor['workspace_id'])
    query=query.filter(TokenBudgetAccount.key.like('v2:%:'+policy.day_id()))
    if scope!='all':
        query=query.filter(TokenBudgetAccount.scope_type==scope)
    rows=[]
    for row in query.order_by(TokenBudgetAccount.key):
        label=row.scope_id
        try:
            if row.scope_type=='project':
                from models.project import Project
                from services.project_access import can_use_project
                project=db.get(Project,int(row.scope_id))
                if not project or not can_use_project(db,project,actor):
                    continue
                label=project.name
            elif row.scope_type=='task':
                from routes.tasks_api import _visible
                task=_visible(db,actor,int(row.scope_id))
                label=task.title
            elif row.scope_type=='conversation':
                from services.l0_source_browser import _visible
                from models.conversation import Conversation
                conversation=db.get(Conversation,int(row.scope_id))
                if not _visible(db,actor,conversation):
                    continue
                label=conversation.title
            elif row.scope_type=='agent':
                from models.agent import Agent
                agent=db.get(Agent,int(row.scope_id))
                if not agent or agent.workspace_id not in (None,actor['workspace_id']) or (agent.owner_id!=actor['id'] and not is_admin(actor)):
                    continue
                label=agent.name
        except HTTPException as exc:
            if exc.status_code==404:
                continue
            raise
        cap=settings.get(row.scope_type+'_tokens',row.limit_tokens)
        if row.scope_type=='agent':
            cap=agent.token_hard_limit
        elif row.scope_type=='workspace':
            cap=settings['daily_tokens']
        elif row.scope_type=='conversation':
            cap=settings['session_tokens']
        elif row.scope_type=='task':
            cap=policy._setting('TOKEN_BUDGET_TASK_'+row.scope_id,settings['task_tokens'])
        rows.append({'scope':row.scope_type,'scope_id':row.scope_id,'name':label,'limit_tokens':cap,
            'used_tokens':row.used_tokens,'reserved_tokens':row.reserved_tokens,
            'remaining_tokens':max(0,cap-row.used_tokens-row.reserved_tokens)})
    leases=db.query(TokenBudgetReservation).filter_by(workspace_id=actor['workspace_id'])
    if not is_admin(actor):
        leases=leases.filter_by(owner_id=actor['id'])
    import datetime
    from time_utils import utcnow
    from sqlalchemy import func
    charges=db.query(func.coalesce(func.sum(TokenBudgetCharge.tokens),0)).join(TokenBudgetReservation,
        TokenBudgetReservation.key==TokenBudgetCharge.reservation_key).filter(
        TokenBudgetCharge.workspace_id==actor['workspace_id'],TokenBudgetCharge.created_at>=utcnow()-datetime.timedelta(seconds=60))
    if not is_admin(actor):
        charges=charges.filter(TokenBudgetReservation.owner_id==actor['id'])
    recent=int(charges.scalar())
    from services.context_cache import cache
    return {'items':rows[offset:offset+limit],'total':len(rows),'limit':limit,'offset':offset,
        'active_executions':leases.filter_by(status='active').count(),'usage_unknown_executions':leases.filter_by(status='unknown').count(),
        'reported_tokens_last_60s':recent,'avg_reported_tokens_per_second_60s':recent/60,
        'can_manage':is_admin(actor),'budget_date':policy.day_id(),
        'context_cache':cache.report() if is_admin(actor) else None,
        'unknown_reserved_tokens':int(leases.filter_by(status='unknown').with_entities(
            func.coalesce(func.sum(func.greatest(0,TokenBudgetReservation.allocated_tokens-TokenBudgetReservation.observed_tokens)),0)).scalar()),
        'policy':{**settings,'native_initial_tokens':settings['run_initial'],'native_minimum_tokens':policy.NATIVE_MINIMUM,
            'native_maximum_tokens':settings['run_max'],'background_memory_tokens':policy.MEMORY_DAILY_LIMIT,
            'native_output_control':'runtime_capability_dependent'},
        'accounting':'Asia/Shanghai daily accounts. Dimensions overlap, do not sum them.'}


def _user(request,db):
    user=getattr(request.state,'user',None)
    if not user:
        raise HTTPException(401,'未认证')
    if not has_permission(user,'project:read'):
        raise HTTPException(403,'需要 project:read 权限')
    return user_in_workspace(db,user,request.headers.get('X-Workspace-ID') or request.query_params.get('workspace_id'))


def _filters(minutes,project_id,task_id,conversation_id,agent_id):
    return dict(minutes=minutes,project_id=project_id,task_id=task_id,conversation_id=conversation_id,agent_id=agent_id)


@router.get('/traces')
def traces(request:Request,db:Session=Depends(get_db),limit:int=Query(20,ge=1,le=100),
           offset:int=Query(0,ge=0),minutes:int=Query(1440,ge=1,le=43200),
           project_id:int|None=Query(None,ge=1),agent_id:int|None=Query(None,ge=1),task_id:int|None=Query(None,ge=1),conversation_id:int|None=Query(None,ge=1)):
    return queries.list_traces(db,_user(request,db),limit=limit,offset=offset,
        **_filters(minutes,project_id,task_id,conversation_id,agent_id))


@router.get('/traces/{trace_id}')
def trace(trace_id:str,request:Request,db:Session=Depends(get_db),limit:int=Query(200,ge=1,le=500),offset:int=Query(0,ge=0)):
    return queries.trace_detail(db,_user(request,db),trace_id,minutes=43200,limit=limit,offset=offset)


@router.get('/summary')
def summary(request:Request,db:Session=Depends(get_db),minutes:int=Query(1440,ge=1,le=43200),
            project_id:int|None=Query(None,ge=1),agent_id:int|None=Query(None,ge=1),task_id:int|None=Query(None,ge=1),conversation_id:int|None=Query(None,ge=1)):
    return queries.summary(db,_user(request,db),**_filters(minutes,project_id,task_id,conversation_id,agent_id))


@router.get('/rankings')
def rankings(request:Request,dimension:str=Query('agents',pattern='^(agents|projects|models|tools)$'),
             limit:int=Query(10,ge=1,le=100),offset:int=Query(0,ge=0),db:Session=Depends(get_db),
             minutes:int=Query(1440,ge=1,le=43200),project_id:int|None=Query(None,ge=1),agent_id:int|None=Query(None,ge=1),task_id:int|None=Query(None,ge=1)):
    rows=queries.summary(db,_user(request,db),minutes=minutes,project_id=project_id,task_id=task_id,agent_id=agent_id)[dimension]
    return {'items':rows[offset:offset+limit],'total':len(rows),'limit':limit,'offset':offset,
            'total_tokens':None if dimension=='tools' or (rows and all(row.get('total_tokens') is None for row in rows)) else sum(row.get('total_tokens') or 0 for row in rows),'total_calls':sum(row['calls'] for row in rows)}


@router.get('/sessions')
def sessions(request:Request,db:Session=Depends(get_db),limit:int=Query(20,ge=1,le=200),offset:int=Query(0,ge=0),
             status:str|None=Query(None,pattern='^(success|error|cancelled)$'),minutes:int=Query(1440,ge=1,le=43200),
             project_id:int|None=Query(None,ge=1),agent_id:int|None=Query(None,ge=1),task_id:int|None=Query(None,ge=1)):
    return queries.sessions(db,_user(request,db),limit=limit,offset=offset,status=status,minutes=minutes,
                            project_id=project_id,task_id=task_id,agent_id=agent_id)
