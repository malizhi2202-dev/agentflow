"""Group-local purpose grants; private model bindings are never consulted."""
import hashlib
import json
from fastapi import HTTPException
from models.agent import Agent
from models.decision import DecisionModel
from models.decision_runtime import GroupDecisionBinding
from models.group_routing import GroupPolicy
from models.conversation_member import ConversationMember
from models.workspace import WorkspaceMember
from services.conversation_access import require_group_member,can_invoke_group_agent
from time_utils import utcnow


def _public(db,row,gid):
    model=db.get(DecisionModel,row.model_id) if row and row.model_id else None
    return {'conversation_id':gid,'revision':row.version if row else 0,
        'model_id':row.model_id if row else None,'model_name':model.name if model else None,
        'router_agent_id':row.router_agent_id if row else None,
        'pair_limit':row.pair_limit if row else 0,'pairs_used':row.pairs_used if row else 0,
        'purpose':'route'}


def get_binding(db,gid,actor):
    require_group_member(db,gid,actor,lock=True)
    row=db.query(GroupDecisionBinding).filter_by(conversation_id=gid).populate_existing().with_for_update().first()
    result=_public(db,row,gid);db.rollback();return result


def _commit_binding(db,row,gid):
    from services.chat_events import record_chat_event
    record_chat_event(db,gid,'group.decision_binding.updated',{
        'revision':row.version,'model_id':row.model_id,'purpose':'route','pair_limit':row.pair_limit})
    db.flush();result=_public(db,row,gid);db.commit();return result


def set_binding(db,gid,actor,payload):
    conversation,_=require_group_member(db,gid,actor,manage=True,lock=True)
    if not isinstance(payload,dict) or set(payload)!={'revision','model_id','pair_limit'}:
        raise HTTPException(400,'群决策绑定字段无效')
    revision,mid,limit=payload['revision'],payload['model_id'],payload['pair_limit']
    if (type(revision) is not int or revision<0 or type(limit) is not int or not 0<=limit<=10
            or (mid is not None and (type(mid) is not int or mid<1))):
        raise HTTPException(400,'模型、版本或配对上限无效（最多10对）')
    if mid is None:
        # Revocation must work even when the old router/model is unavailable.
        row=db.query(GroupDecisionBinding).filter_by(conversation_id=gid).populate_existing().with_for_update().first()
        if revision!=(row.version if row else 0):raise HTTPException(409,'群决策绑定版本已变化')
        if row is None:
            db.rollback();return _public(db,None,gid)
        row.model_id,row.pair_limit=None,limit
        row.version+=1;row.updated_at=utcnow()
        return _commit_binding(db,row,gid)
    policy=db.query(GroupPolicy).filter_by(conversation_id=gid).populate_existing().with_for_update().first()
    if not policy or not policy.routing_agent_id:
        raise HTTPException(409,'请先配置当前群路由Agent')
    agent=db.query(Agent).filter_by(id=policy.routing_agent_id).populate_existing().with_for_update().first()
    from services.group_auto_routing import _router_eligible
    if not agent or not _router_eligible(db,conversation,actor,agent.id,policy.max_route_tokens):
        raise HTTPException(409,'群路由Agent当前不可调用')
    row=db.query(GroupDecisionBinding).filter_by(conversation_id=gid).populate_existing().with_for_update().first()
    if revision!=(row.version if row else 0):raise HTTPException(409,'群决策绑定版本已变化')
    used=row.pairs_used if row else 0
    if mid is not None:
        model=db.query(DecisionModel).filter_by(id=mid,owner_id=actor['id']).populate_existing().with_for_update().first()
        if not model or agent.owner_id!=actor['id']:
            raise HTTPException(404,'模型不存在或无同群授权资格')
        if not model.enabled or model.health!='healthy' or not model.base_url:
            raise HTTPException(409,'模型须启用并通过真实健康探测')
        if limit<used:raise HTTPException(409,'已消耗配对次数不可重置')
    if row is None:
        row=GroupDecisionBinding(conversation_id=gid,router_agent_id=agent.id,
            grantor_id=actor['id'],version=1,pairs_used=0);db.add(row)
    else:row.version+=1
    row.model_id,row.pair_limit,row.router_agent_id=mid,limit,agent.id
    row.grantor_id,row.updated_at=actor['id'],utcnow()
    return _commit_binding(db,row,gid)


def routing_binding_snapshot(db,conversation,actor,router_id):
    row=db.query(GroupDecisionBinding).filter_by(conversation_id=conversation.id
        ).populate_existing().with_for_update().first()
    if row is None:return None,None
    fence={'version':row.version,'model_id':row.model_id,'router_agent_id':row.router_agent_id,
        'grantor_id':row.grantor_id,'pair_limit':row.pair_limit}
    model=db.query(DecisionModel).filter_by(id=row.model_id).populate_existing().with_for_update().first() if row.model_id else None
    values={key:getattr(model,key) for key in ('id','owner_id','name','kind','base_url','api_key_encrypted',
        'enabled','health')} if model else None
    fingerprint=hashlib.sha256(json.dumps(values,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    fence['model_fingerprint']=fingerprint
    agent=db.get(Agent,router_id)
    from auth import get_user
    grantor=get_user(row.grantor_id)
    authorized=bool(model and agent and row.router_agent_id==router_id
        and model.owner_id==row.grantor_id==agent.owner_id and model.enabled
        and model.health=='healthy' and model.base_url and grantor and grantor.get('active',True)
        and db.query(WorkspaceMember.id).filter_by(workspace_id=conversation.workspace_id,user_id=row.grantor_id).first()
        and db.query(ConversationMember.id).filter_by(conversation_id=conversation.id,member_kind='user',
            user_id=row.grantor_id,left_at=None).first()
        and can_invoke_group_agent(db,conversation.id,router_id,actor,lock=True))
    fence['authorized']=authorized
    if not authorized:return None,fence
    return {'conversation_id':conversation.id,'revision':row.version,'model_id':model.id,
        'name':model.name,'kind':model.kind,'base_url':model.base_url,
        'api_key_encrypted':model.api_key_encrypted,'pair_limit':row.pair_limit,
        'model_fingerprint':fingerprint},fence
