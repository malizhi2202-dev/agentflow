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


def day_start(now=None):
    offset = datetime.timedelta(hours=8)
    return ((now or utcnow()) + offset).replace(hour=0, minute=0, second=0, microsecond=0) - offset


def day_id(now=None):
    return ((now or utcnow()) + datetime.timedelta(hours=8)).strftime('%Y%m%d')


def policy_for(db,wid):
    from models.token_budget import WorkspaceTokenPolicy
    settings=dict(daily_tokens=DAILY_LIMIT, hour_tokens=HOUR_LIMIT, minute_tokens=MINUTE_LIMIT,
        refill_tokens=min(4000000,MINUTE_LIMIT), agent_hour=4000000, agent_burst=1000000,
        agent_refill=500000, agent_concurrency=2, concurrency=MAX_CONCURRENCY,
        project_tokens=PROJECT_LIMIT, task_tokens=TASK_LIMIT, session_tokens=SESSION_LIMIT,
        run_initial=400000, run_max=1600000, loop_tokens=128000, max_loops=40,
        context_tokens=65536, compact_at_tokens=45000, output_tokens=6000,
        interactive_percent=15, tool_calls=15, stall_limit=5)
    record=db.get(WorkspaceTokenPolicy,wid)
    if record:
        settings.update(record.settings)
    return settings


def daily_key(wid,scope,identity,day=None):
    if scope=='agent':
        return f'v2:agent:{identity}:{day or day_id()}'
    return f'v2:{wid}:{scope}:{identity}:{day or day_id()}'


def _legacy_match(keys,scope,identity,wid):
    if scope in ('workspace','background_memory'):
        return any(k.startswith(f'w:{wid}:{scope}:') for k in keys)
    key=f'agent:{identity}:lifetime' if scope=='agent' else f'w:{wid}:{scope}:{identity}'
    return key in keys


def _today(db,wid,scope,identity,limit,owner):
    # First use after the upgrade carries today's measured usage, never the lifetime baseline.
    day=day_id()
    key=daily_key(wid,scope,identity,day)
    if scope=='agent':
        from models.agent import Agent
        db.query(Agent.id).filter_by(id=int(identity)).with_for_update().first()
    account=db.query(Account).filter_by(key=key).populate_existing().with_for_update().first()
    if not account:
        charges=db.query(Charge.tokens,Reservation.account_keys).join(Reservation,Reservation.key==Charge.reservation_key).filter(
            (Charge.workspace_id==wid) if scope!='agent' else True,Charge.created_at>=day_start()).all()
        used=sum(count for count,keys in charges if _legacy_match(keys,scope,identity,wid))
        account=Account(key=key,workspace_id=wid,owner_id=owner,scope_type=scope,
            scope_id=day if scope in ('workspace','background_memory') else identity,
            limit_tokens=limit,used_tokens=used,reserved_tokens=0)
        db.add(account)
        db.flush()
    account.limit_tokens=limit
    return account


def agent_today(db,agent,wid=None):
    wid=wid or agent.workspace_id
    account=db.get(Account,daily_key(wid,'agent',agent.id),populate_existing=True)
    return (account.used_tokens,account.reserved_tokens) if account else (0,0)


def agent_room(db,agent):
    used,held=agent_today(db,agent)
    return max(0,agent.token_hard_limit-used-held)


def _accounts(db, context,kind='model'):
    from models.agent import Agent
    p=policy_for(db,context.workspace_id)
    scopes = [('workspace','all',p['daily_tokens'],'*',0)]
    if kind=='memory':
        scopes.append(('background_memory','all',MEMORY_DAILY_LIMIT,'*',0))
    for kind,identity,limit in [('project',context.project_id,p['project_tokens']),
            ('task',context.task_id,_setting(f'TOKEN_BUDGET_TASK_{context.task_id}',p['task_tokens'])),
            ('conversation',context.conversation_id,p['session_tokens'])]:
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
            scopes.append(('task',str(task.id),_setting(f'TOKEN_BUDGET_TASK_{task.id}',p['task_tokens']),task.creator_id,0))
    agent = db.get(Agent,context.agent_id) if context.agent_id else None
    if agent:
        scopes.append(('agent',str(agent.id),agent.token_hard_limit,agent.owner_id,0))
    return [_today(db,context.workspace_id,scope,identity,limit,owner)
            for scope,identity,limit,owner,_ in scopes]


def _bucket_room(events,now,capacity,rate):
    # Replay the recent debits in order. Do not discard overages reported by a provider.
    balance=capacity
    previous=None
    for when,tokens in events:
        if previous is not None:
            balance=min(capacity,balance+max(0,(when-previous).total_seconds())*rate/60)
        balance-=tokens
        previous=when
    if previous is not None:
        balance=min(capacity,balance+max(0,(now-previous).total_seconds())*rate/60)
    return int(balance)


def _window_room(db,workspace_id,agent_id=None,kind='model',*,extending=False):
    now=utcnow()
    p=policy_for(db,workspace_id)
    cutoff=now-datetime.timedelta(hours=1)
    rows=db.query(Reservation).filter(Reservation.workspace_id==workspace_id,
        ((Reservation.status=='active') | ((Reservation.status=='unknown') & (Reservation.updated_at>cutoff)))
        ).populate_existing().with_for_update().all()
    charges=db.query(Charge.created_at,Charge.tokens,Reservation.account_keys).join(
        Reservation,Reservation.key==Charge.reservation_key).filter(Charge.workspace_id==workspace_id,
        Charge.created_at>cutoff).order_by(Charge.created_at).all()
    def belongs(keys):
        return any(k.startswith(f'v2:agent:{agent_id}:') or k==f'agent:{agent_id}:lifetime' for k in keys)
    def room(agent=False):
        events=[(t,n) for t,n,keys in charges if not agent or belongs(keys)]
        hourly=p['agent_hour' if agent else 'hour_tokens']
        burst=p['agent_burst' if agent else 'minute_tokens']
        refill=p['agent_refill' if agent else 'refill_tokens']
        held=0
        for r in rows:
            if agent and not belongs(r.account_keys):
                continue
            remaining=max(0,r.allocated_tokens-r.observed_tokens)
            if r.status=='active':
                held+=remaining
            elif remaining:
                events.append((r.updated_at,remaining))
        events.sort()
        if kind in ('native','memory'):
            hourly-=hourly*p['interactive_percent']//100
            burst-=burst*p['interactive_percent']//100
        return min(hourly-sum(n for _,n in events),_bucket_room(events,now,burst,refill))-held
    if agent_id and sum(r.status=='active' and belongs(r.account_keys) for r in rows)>=p['agent_concurrency'] and not extending:
        raise BudgetDenied('该 Agent 并发已满，等待执行槽',reason='concurrency')
    return min(room(),room(True)) if agent_id else room()


def _prepare_day(db,wid):
    # Import today's legacy holds once. Never renew the age of an unknown hold.
    rows = db.query(Reservation).filter(Reservation.workspace_id == wid,
        (Reservation.status == 'active') | ((Reservation.status == 'unknown') &
        (Reservation.updated_at >= day_start()))).populate_existing().with_for_update()
    now = utcnow()
    for row in rows:
        if (row.status == 'active' and row.kind != 'native'
                and row.updated_at < now - datetime.timedelta(minutes=15)):
            row.status = 'unknown'
        if row.status == 'active' or (row.updated_at >= day_start(now)
                                      and any(not k.startswith('v2:') for k in row.account_keys)):
            _roll_day(db,row)
    db.flush()


def _daily_room(accounts,kind,p):
    def available(a):
        protected=a.limit_tokens*p['interactive_percent']//100 if kind in ('native','memory') and a.scope_type=='workspace' else 0
        return a.limit_tokens-protected-a.used_tokens-a.reserved_tokens
    return min(available(a) for a in accounts)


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
    p=policy_for(db,context.workspace_id)
    _prepare_day(db,context.workspace_id)
    previous=db.get(Reservation,key)
    if previous:
        raise BudgetDenied('该执行预算已有回执，禁止自动重放')
    active=len(db.query(Reservation).filter_by(workspace_id=context.workspace_id,status='active').with_for_update().all())
    background_active=len(db.query(Reservation).filter(
        Reservation.workspace_id==context.workspace_id,Reservation.status=='active',
        Reservation.kind.in_(('native','memory'))).with_for_update().all())
    memory_active=len(db.query(Reservation).filter_by(workspace_id=context.workspace_id,status='active',kind='memory').with_for_update().all())
    if (active>=p['concurrency']
            or (kind in ('native','memory') and background_active>=max(1,p['concurrency']-1))
            or (kind=='memory' and memory_active>=1)):
        raise BudgetDenied('预算并发已满，等待执行槽',reason='concurrency')
    accounts=_accounts(db,context,kind)
    cumulative_room=_daily_room(accounts,kind,p)
    window_room=_window_room(db,context.workspace_id,context.agent_id,kind)
    room=min(cumulative_room,window_room)
    if room<initial:
        if kind in ('model','memory') and room>=floor:
            initial=int(room)
        else:
            raise BudgetDenied('短时额度不足，等待令牌补充或小时窗口恢复' if window_room<cumulative_room else '今日可分配额度不足，北京时间次日零点恢复',reason='window' if window_room<cumulative_room else 'cumulative')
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
    db.add(Charge(created_at=utcnow(),key=charge_key,workspace_id=row.workspace_id,reservation_key=row.key,tokens=delta))
    row.observed_tokens=total
    row.updated_at=utcnow()
    db.flush()


def _roll_day(db,row):
    today=day_id()
    if all(k.startswith('v2:') and k.endswith(':'+today) for k in row.account_keys):
        return
    remaining=max(0,row.allocated_tokens-row.observed_tokens)
    keys=[]
    for key in row.account_keys:
        old=_account(db,key)
        scope=old.scope_type
        identity='all' if scope in ('workspace','background_memory') else old.scope_id
        current=_today(db,row.workspace_id,scope,identity,old.limit_tokens,old.owner_id)
        if current.key!=old.key:
            old.reserved_tokens=max(0,old.reserved_tokens-remaining)
            current.reserved_tokens+=remaining
        keys.append(current.key)
    row.account_keys=keys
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
        p=policy_for(db,row.workspace_id)
        aid=next((int(a.scope_id) for a in accounts if a.scope_type=='agent'),None)
        room=min(_daily_room(accounts,row.kind,p),_window_room(db,row.workspace_id,aid,row.kind,extending=True))
        extra=min(max(1,row.allocated_tokens//2),row.maximum_tokens-row.allocated_tokens,max(0,room))
        if extra>0:
            row.allocated_tokens+=extra
            row.granted_progress=row.progress_count
            for account in accounts:
                account.reserved_tokens+=extra
    db.flush()
    from services.skill_execution_budget import apply_active
    return apply_active(db,row,execution_policy(row,db))


def settle(db,key,total):
    row=_row(db,key)
    if row is None or row.status=='settled' or (row.status=='unknown' and total is None):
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


def execution_policy(row,db):
    p=policy_for(db,row.workspace_id)
    return {'reservation_key':row.key,'allocated_tokens':row.allocated_tokens,
        'used_tokens':row.observed_tokens,'maximum_tokens':row.maximum_tokens,
        'remaining_tokens':max(0,row.allocated_tokens-row.observed_tokens),
        'context_tokens':p['context_tokens'],'compact_at_tokens':p['compact_at_tokens'],
        'loop_tokens':p['loop_tokens'],'max_loops':p['max_loops'],'tool_calls':p['tool_calls'],'stall_limit':p['stall_limit'],
        'output_tokens':min(p['output_tokens'],max(1024,(row.allocated_tokens-row.observed_tokens)//4)),
        'action':'stop' if row.observed_tokens>=row.allocated_tokens else 'checkpoint' if row.observed_tokens>=row.allocated_tokens*.8 else 'continue',
        'control_precision':'provider_usage_events_not_per_token_hard_cutoff'}


def reserve_native(db,run,item,agent):
    from services.observability import run_context
    context=run_context(db,run,item)
    lock(db,context.workspace_id)
    _prepare_day(db,context.workspace_id)
    p=policy_for(db,context.workspace_id)
    accounts=_accounts(db,context,'native')
    cumulative_room=_daily_room(accounts,'native',p)
    window_room=_window_room(db,context.workspace_id,context.agent_id,'native')
    room=min(cumulative_room,window_room)
    initial=p['run_initial']
    initial=min(initial,max(0,room))
    if initial<NATIVE_MINIMUM:
        reason='window' if window_room<NATIVE_MINIMUM and cumulative_room>=NATIVE_MINIMUM else 'daily'
        scope = '短时窗口' if reason == 'window' else '当日额度'
        raise BudgetDenied(f'{scope}可分配 {initial:,} Token，启动至少需要 {NATIVE_MINIMUM:,}，额度恢复后自动重试',reason=reason)
    row=reserve(db,context,'native:'+run.run_id,initial=initial,
        maximum=p['run_max'],kind='native')
    return execution_policy(row,db)
