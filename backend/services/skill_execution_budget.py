"""Explicit per-invocation boundaries, not fabricated charges for reading SKILL.md."""
import uuid
from models.token_budget import TokenSkillInvocation as Invocation
from services import token_budgets
from time_utils import utcnow


def begin(db,user,agent,skill_id):
    from services.agent_execution_context import mounted_skills
    from services.execution_control import current_task_run
    skill=next((s for s in mounted_skills(db,agent.id,user['id']) if s.id==skill_id),None)
    if skill is None:
        raise ValueError('技能未挂载或不可执行')
    run_id=current_task_run()
    row=token_budgets._row(db,'native:'+str(run_id)) if run_id else None
    if row is None or row.owner_id!=user['id'] or row.workspace_id!=user['workspace_id'] or row.status!='active':
        raise ValueError('需在已授权且有执行预算的正式任务中调用技能')
    active=db.query(Invocation).filter_by(reservation_key=row.key,status='active').first()
    if active:
        return {'error':'请先结束当前技能调用，不能重置其预算',
            'code':'active_skill_execution','active_invocation_id':active.id,
            'active_skill_id':active.skill_id,'requested_skill_id':skill.id,
            'execution_registered':False}
    complex_skill=any(term in (skill.name+' '+(skill.description or '')).lower()
        for term in ('开发','测试','审查','架构','任务拆分','排期','规划','需求','门禁',
                     '总控','设计','集成','评审','建模','迁移','立项',
                     'code','test','review','design','planning'))
    initial=token_budgets._setting(f'TOKEN_BUDGET_SKILL_{skill.id}_INITIAL',256000 if complex_skill else 64000)
    maximum=token_budgets._setting(f'TOKEN_BUDGET_SKILL_{skill.id}_MAXIMUM',512000 if complex_skill else 192000)
    if maximum<initial:
        raise ValueError('技能单次最大额度不得低于初始额度')
    limit=min(initial,max(0,row.allocated_tokens-row.observed_tokens))
    if limit<8000:
        raise ValueError('剩余执行预算不足，先保存交接')
    invocation=Invocation(id=str(uuid.uuid4()),reservation_key=row.key,workspace_id=row.workspace_id,
        owner_id=user['id'],skill_id=skill.id,baseline_tokens=row.observed_tokens,limit_tokens=limit,
        output_tokens=6000 if complex_skill else 2000,
        maximum_tokens=max(limit,min(maximum,row.maximum_tokens-row.observed_tokens)),granted_progress=row.progress_count)
    db.add(invocation);db.commit()
    return {'invocation_id':invocation.id,'skill_id':skill.id,'execution_registered':True,
        'usage_precision':'observed_runtime_interval_not_provider_skill_exact'}


def finish(db,user,invocation_id):
    from services.execution_control import current_task_run
    item=db.get(Invocation,invocation_id)
    if not item or item.owner_id!=user['id'] or item.workspace_id!=user['workspace_id'] or item.reservation_key!='native:'+str(current_task_run()):
        raise ValueError('技能执行不存在或不可访问')
    row=token_budgets._row(db,item.reservation_key)
    if item.status=='active':
        used=max(0,row.observed_tokens-item.baseline_tokens)
        item.used_tokens=used if used>0 else None
        item.status='finished' if used>0 else 'usage_unknown'
        item.finished_at=utcnow();db.commit()
    return {'invocation_id':item.id,'status':item.status,'used_tokens':item.used_tokens,
        'limit_tokens':item.limit_tokens,'usage_precision':'observed_runtime_interval_not_provider_skill_exact'}


def apply_active(db,row,policy):
    item=db.query(Invocation).filter_by(reservation_key=row.key,status='active').first()
    if item:
        used=max(0,row.observed_tokens-item.baseline_tokens)
        if used>=item.limit_tokens*.8 and row.progress_count>item.granted_progress:
            extra=min(item.limit_tokens//2,item.maximum_tokens-item.limit_tokens,
                max(0,row.allocated_tokens-item.baseline_tokens-item.limit_tokens))
            if extra>0:
                item.limit_tokens+=extra
                item.granted_progress=row.progress_count
        policy['skill_invocation_id']=item.id
        policy['skill_remaining_tokens']=max(0,item.limit_tokens-used)
        policy['output_tokens']=min(policy['output_tokens'],item.output_tokens)
        if used>=item.limit_tokens:
            policy['action']='stop'
        elif used>=item.limit_tokens*.8:
            policy['action']='checkpoint'
    return policy
