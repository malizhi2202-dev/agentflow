"""Atomic hierarchical reservations; unknown usage is held, never counted as zero."""
import datetime
import hashlib
import os
from contextvars import ContextVar
from sqlalchemy import func
from models.token_budget import TokenBudgetAccount as Account, TokenBudgetReservation as Reservation, TokenBudgetCharge as Charge
from time_utils import utcnow
from fastapi import HTTPException

def _setting(name,default,maximum=10**12):
    value=int(os.environ.get(name,str(default)))
    if not 1<=value<=maximum:
        raise ValueError(f'{name} 必须是1至{maximum}的整数')
    return value


DAILY_LIMIT = _setting('TOKEN_BUDGET_DAILY',50_000_000)
MEMORY_DAILY_LIMIT = _setting('TOKEN_BUDGET_MEMORY_DAILY',2_000_000)
HOUR_LIMIT = _setting('TOKEN_BUDGET_HOURLY',20_000_000)
MINUTE_LIMIT = _setting('TOKEN_BUDGET_MINUTE',4_000_000)
MAX_CONCURRENCY = _setting('TOKEN_BUDGET_CONCURRENCY',4,64)
ADMISSION_WAIT_SECONDS = 30
PROJECT_LIMIT = _setting('TOKEN_BUDGET_PROJECT',30_000_000)
TASK_LIMIT = _setting('TOKEN_BUDGET_TASK',6_000_000)
SESSION_LIMIT = _setting('TOKEN_BUDGET_SESSION',15_000_000)
NATIVE_MINIMUM = _setting('TOKEN_BUDGET_NATIVE_MINIMUM',256_000,400_000)
_execution_budget = ContextVar('execution_budget', default=None)


class BudgetDenied(HTTPException):
    def __init__(self,message,reason='cumulative'):
        self.reason=reason
        super().__init__(429,detail=str(message),headers={'Retry-After':'30'})


def current_budget():
    return _execution_budget.get()


def lock(db, workspace_id):
    from models.token_budget import TokenBudgetMutex
    from sqlalchemy.dialects.mysql import insert
    stmt=insert(TokenBudgetMutex).values(workspace_id=workspace_id)
    db.execute(stmt.on_duplicate_key_update(workspace_id=stmt.inserted.workspace_id))
    db.query(TokenBudgetMutex).filter_by(workspace_id=workspace_id).with_for_update().one()


def _account(db,key):
    return db.query(Account).filter_by(key=key).populate_existing().with_for_update().one()


def _task_limit(task_id):
    return _setting(f'TOKEN_BUDGET_TASK_{int(task_id)}',TASK_LIMIT)


def _accounts(db, context,kind='model'):
    from models.agent import Agent
    day = utcnow().strftime('%Y%m%d')
    scopes = [('workspace',day,DAILY_LIMIT,'*',0)]
    if kind=='memory':
        scopes.append(('background_memory',day,MEMORY_DAILY_LIMIT,'*',0))
    for kind, identity, limit in [('project',context.project_id,PROJECT_LIMIT),
            ('task',context.task_id,_task_limit(context.task_id) if context.task_id else TASK_LIMIT),('conversation',context.conversation_id,SESSION_LIMIT)]:
        if identity:
            from models.project import Project
            from models.collab import WorkItem
            from models.conversation import Conversation
            resource=db.get({'project':Project,'task':WorkItem,'conversation':Conversation}[kind],identity)
            owner=(resource.creator_id if kind=='task' else resource.owner_id) if resource else context.owner_id
            scopes.append((kind,str(identity),limit,owner,0))
    if context.task_id:
        from models.collab import WorkItem
        task = db.get(WorkItem,context.task_id)
        seen = {context.task_id}
        while task and task.parent_id:
            if task.parent_id in seen or len(seen) >= 16:
                raise BudgetDenied('任务父链异常，未分配预算')
            task = db.get(WorkItem,task.parent_id)
            if not task or task.workspace_id != context.workspace_id or task.project_id != context.project_id:
                raise BudgetDenied('任务父链跨越预算范围')
            seen.add(task.id)
            scopes.append(('task',str(task.id),_task_limit(task.id),task.creator_id,0))
    agent = db.get(Agent,context.agent_id) if context.agent_id else None
    if agent:
        scopes.append(('agent',str(agent.id),agent.token_hard_limit,agent.owner_id,agent.total_tokens_used))
    rows=[]
    for kind,identity,limit,owner,baseline in scopes:
        key=f'agent:{identity}:lifetime' if kind=='agent' else f'w:{context.workspace_id}:{kind}:{identity}'
        from sqlalchemy.dialects.mysql import insert
        stmt=insert(Account).values(key=key,workspace_id=context.workspace_id,owner_id=owner,scope_type=kind,
            scope_id=identity,limit_tokens=limit,used_tokens=baseline,reserved_tokens=0)
        db.execute(stmt.on_duplicate_key_update(key=stmt.inserted.key))
        row=_account(db,key)
        row.limit_tokens=limit
        rows.append(row)
    return rows


def _window_room(db, workspace_id):
    now=utcnow()
    pending_rows=db.query(Reservation).filter(
        Reservation.workspace_id==workspace_id,Reservation.status.in_(('active','unknown')),
        Reservation.allocated_tokens>Reservation.observed_tokens).populate_existing().with_for_update().all()
    pending=sum(r.allocated_tokens-r.observed_tokens for r in pending_rows)
    rooms=[]
    for seconds,limit in ((60,MINUTE_LIMIT),(3600,HOUR_LIMIT)):
        charges=db.query(Charge).filter(Charge.workspace_id==workspace_id,
            Charge.created_at>=now-datetime.timedelta(seconds=seconds)).with_for_update().all()
        used=sum(c.tokens for c in charges)
        rooms.append(limit-int(used)-int(pending))
    return min(rooms)


def reserve(db, context, key, *, initial=64000, maximum=None, kind='model', minimum=None):
    if minimum is not None and (type(minimum) is not int or not 1<=minimum<=initial):
        raise ValueError('minimum must fit within the initial reservation')
    floor=min(8192,initial) if minimum is None else minimum
    if not context.workspace_id or not context.owner_id or not isinstance(key,str) or len(key)>191:
        raise BudgetDenied('预算归属缺失')
    if type(initial) is not int or initial<=0:
        raise ValueError('预算必须为正整数')
    maximum=initial if maximum is None else maximum
    if type(maximum) is not int or maximum<initial:
        raise ValueError('执行上限不能低于初始预算')
    lock(db,context.workspace_id)
    stale=db.query(Reservation).filter(Reservation.workspace_id==context.workspace_id,
        Reservation.status=='active',Reservation.kind!='native',
        Reservation.updated_at<utcnow()-datetime.timedelta(minutes=15)).with_for_update().all()
    for abandoned in stale:
        abandoned.status='unknown'  # Release the execution slot, retain its funds.
    db.flush()
    previous=db.get(Reservation,key)
    if previous:
        raise BudgetDenied('该执行预算已有回执，禁止自动重放')
    active=len(db.query(Reservation).filter_by(workspace_id=context.workspace_id,status='active').with_for_update().all())
    background_active=len(db.query(Reservation).filter(
        Reservation.workspace_id==context.workspace_id,Reservation.status=='active',
        Reservation.kind.in_(('native','memory'))).with_for_update().all())
    memory_active=len(db.query(Reservation).filter_by(workspace_id=context.workspace_id,status='active',kind='memory').with_for_update().all())
    if (active>=MAX_CONCURRENCY
            or (kind in ('native','memory') and background_active>=max(1,MAX_CONCURRENCY-1))
            or (kind=='memory' and memory_active>=1)):
        raise BudgetDenied('预算并发已满，等待执行槽',reason='concurrency')
    accounts=_accounts(db,context,kind)
    cumulative_room=min(a.limit_tokens-a.used_tokens-a.reserved_tokens for a in accounts)
    window_room=_window_room(db,context.workspace_id)
    room=min(cumulative_room,window_room)
    if room<initial:
        if kind in ('model','memory') and room>=floor:
            initial=int(room)
        else:
            raise BudgetDenied('累计额度或滑动窗口余量不足，等待预算，不清零用量',reason='window' if window_room<cumulative_room else 'cumulative')
    row=Reservation(key=key,workspace_id=context.workspace_id,owner_id=context.owner_id,
        account_keys=[a.key for a in accounts],kind=kind,status='active',allocated_tokens=initial,
        maximum_tokens=maximum,observed_tokens=0,progress_count=0,granted_progress=0)
    db.add(row)
    for account in accounts:
        account.reserved_tokens+=initial
    db.flush()
    return row


def _row(db,key):
    row=db.get(Reservation,key)
    if row:
        lock(db,row.workspace_id)
        db.refresh(row,with_for_update=True)
    return row


def _observe(db,row,total):
    if type(total) is not int or not 0<=total<=10**12:
        raise ValueError('用量必须是非负累计整数')
    if total<=row.observed_tokens:
        return
    delta=total-row.observed_tokens
    released=min(delta,max(0,row.allocated_tokens-row.observed_tokens))
    for key in row.account_keys:
        account=_account(db,key)
        account.used_tokens+=delta
        account.reserved_tokens=max(0,account.reserved_tokens-released)
    charge_key=hashlib.sha256(f'{row.key}:{total}'.encode()).hexdigest()
    db.add(Charge(key=charge_key,workspace_id=row.workspace_id,reservation_key=row.key,tokens=delta))
    row.observed_tokens=total
    row.updated_at=utcnow()
    db.flush()


def _roll_day(db,row):
    for scope,limit in (('workspace',DAILY_LIMIT),('background_memory',MEMORY_DAILY_LIMIT)):
        current=f'w:{row.workspace_id}:{scope}:{utcnow().strftime("%Y%m%d")}'
        old=next((k for k in row.account_keys if f':{scope}:' in k),None)
        if not old or old==current:
            continue
        remaining=max(0,row.allocated_tokens-row.observed_tokens)
        previous_remaining=remaining
        previous=_account(db,old)
        previous.reserved_tokens=max(0,previous.reserved_tokens-remaining)
        account=db.query(Account).filter_by(key=current).populate_existing().with_for_update().first()
        if not account:
            account=Account(key=current,workspace_id=row.workspace_id,owner_id='*',scope_type=scope,
                scope_id=utcnow().strftime('%Y%m%d'),limit_tokens=limit,used_tokens=0,reserved_tokens=0)
            db.add(account);db.flush()
        remaining=min(remaining,max(0,account.limit_tokens-account.used_tokens-account.reserved_tokens))
        row.allocated_tokens=row.observed_tokens+remaining
        for account_key in row.account_keys:
            if account_key!=old:
                existing=_account(db,account_key)
                existing.reserved_tokens=max(0,existing.reserved_tokens-(previous_remaining-remaining))
        account.reserved_tokens+=remaining
        row.account_keys=[current if k==old else k for k in row.account_keys]
        db.flush()


def progress(db,key,total=None,*,useful_progress=False,fingerprint=None):
    row=_row(db,key)
    if row is None or row.status!='active':
        return None
    _roll_day(db,row)
    if total is not None:
        _observe(db,row,total)
    fingerprints=list(row.progress_fingerprints or [])
    if useful_progress and (not fingerprint or fingerprint not in fingerprints):
        row.progress_count+=1
        if fingerprint:
            row.progress_fingerprints=(fingerprints+[fingerprint])[-128:]
    if row.observed_tokens>=int(row.allocated_tokens*.8) and row.progress_count>row.granted_progress:
        accounts=[_account(db,k) for k in row.account_keys]
        room=min([a.limit_tokens-a.used_tokens-a.reserved_tokens for a in accounts]+[_window_room(db,row.workspace_id)])
        extra=min(max(1,row.allocated_tokens//2),row.maximum_tokens-row.allocated_tokens,max(0,room))
        if extra>0:
            row.allocated_tokens+=extra
            row.granted_progress=row.progress_count
            for account in accounts:
                account.reserved_tokens+=extra
    db.flush()
    from services.skill_execution_budget import apply_active
    return apply_active(db,row,execution_policy(row))


def settle(db,key,total):
    row=_row(db,key)
    if row is None or row.status=='settled':
        return
    _roll_day(db,row)
    if total is not None:
        _observe(db,row,total)
        remaining=max(0,row.allocated_tokens-row.observed_tokens)
        for account_key in row.account_keys:
            account=_account(db,account_key)
            account.reserved_tokens=max(0,account.reserved_tokens-remaining)
        row.status='settled'
    else:
        row.status='unknown'
    row.updated_at=utcnow()
    from models.token_budget import TokenSkillInvocation
    for item in db.query(TokenSkillInvocation).filter_by(reservation_key=key,status='active'):
        observed=max(0,row.observed_tokens-item.baseline_tokens)
        item.used_tokens=observed if total is not None or observed else None
        item.status='finished' if total is not None else 'usage_unknown'
        item.finished_at=utcnow()
    db.flush()


def reconcile_finished_native(db):
    """Release terminal runs' slots; unreported usage keeps reserved funds."""
    from models.collab import WorkItemRun
    from sqlalchemy import func
    rows=(db.query(Reservation.key,WorkItemRun.usage_input_tokens,WorkItemRun.usage_output_tokens)
        .join(WorkItemRun,Reservation.key==func.concat('native:',WorkItemRun.run_id))
        .filter(Reservation.kind=='native',Reservation.status=='active',
            WorkItemRun.status.in_(('succeeded','failed','cancelled')))
        .order_by(Reservation.workspace_id,Reservation.key).limit(100).all())
    db.commit()  # Never carry one workspace's locks into another workspace.
    for key,input_tokens,output_tokens in rows:
        total=(input_tokens+output_tokens if input_tokens is not None and output_tokens is not None else None)
        settle(db,key,total)
        db.commit()
    return len(rows)


def execution_policy(row):
    return {'reservation_key':row.key,'allocated_tokens':row.allocated_tokens,
        'used_tokens':row.observed_tokens,'maximum_tokens':row.maximum_tokens,
        'remaining_tokens':max(0,row.allocated_tokens-row.observed_tokens),
        'context_tokens':65536,'compact_at_tokens':45000,'output_tokens':min(6000,max(1024,(row.allocated_tokens-row.observed_tokens)//4)),
        'action':'stop' if row.observed_tokens>=row.allocated_tokens else 'checkpoint' if row.observed_tokens>=row.allocated_tokens*.8 else 'continue',
        'control_precision':'provider_usage_events_not_per_token_hard_cutoff'}


def reserve_native(db,run,item,agent):
    from services.observability import run_context
    context=run_context(db,run,item)
    lock(db,context.workspace_id)
    accounts=_accounts(db,context,'native')
    cumulative_room=min(a.limit_tokens-a.used_tokens-a.reserved_tokens for a in accounts)
    window_room=_window_room(db,context.workspace_id)
    room=min(cumulative_room,window_room)
    initial=min(400000,max(0,agent.token_hard_limit-agent.total_tokens_used))
    initial=min(initial,max(0,room))
    if initial<NATIVE_MINIMUM:
        reason='window' if window_room<NATIVE_MINIMUM and cumulative_room>=NATIVE_MINIMUM else 'cumulative'
        raise BudgetDenied('剩余额度不足以完成任务上下文准备；等待足够执行额度，避免反复空转交接',reason=reason)
    row=reserve(db,context,'native:'+run.run_id,initial=initial,
        maximum=min(1600000,max(initial,agent.token_hard_limit-agent.total_tokens_used)),kind='native')
    return execution_policy(row)
