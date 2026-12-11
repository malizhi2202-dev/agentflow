"""Current-ACL telemetry queries. Apply visibility before totals and pagination."""
from __future__ import annotations

import datetime
import json
from sqlalchemy import func, or_
from fastapi import HTTPException
from auth import is_admin
from models.metrics import SessionMetric
from models.orchestration import TraceSpan
from models.project import Project, ProjectMember
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from time_utils import utcnow


def _iso(value):
    return value.isoformat()+'Z' if value else None


def visible_query(db, model, user, *, minutes=1440, project_id=None, task_id=None,
                  conversation_id=None, trace_id=None, agent_id=None):
    q=db.query(model).filter(model.workspace_id==user['workspace_id'],model.source_key.is_not(None),
        model.timestamp>=utcnow()-datetime.timedelta(minutes=minutes))
    if not is_admin(user):
        q=q.filter(model.owner_id==str(user['id']))
    for column,value in ((model.project_id,project_id),(model.task_id,task_id),
                         (model.conversation_id,conversation_id),(model.agent_id,agent_id)):
        if value is not None:
            q=q.filter(column==value)
    if trace_id:
        q=q.filter(model.trace_id==trace_id)

    member_projects=db.query(ProjectMember.project_id).filter(ProjectMember.user_id==str(user['id']))
    projects=db.query(Project.id).filter(Project.workspace_id==user['workspace_id'])
    if not is_admin(user):
        projects=projects.filter(or_(Project.owner_id==str(user['id']),Project.visibility=='public',
                                    Project.id.in_(member_projects)))
    q=q.filter(or_(model.project_id.is_(None),model.project_id.in_(projects)))

    # Reuse the task gate, including legacy teams and live group-sharing snapshots.
    from routes.tasks_api import _visible
    task_ids=[row[0] for row in q.with_entities(model.task_id).filter(model.task_id.is_not(None)).distinct()]
    allowed=[]
    for identifier in task_ids:
        try:
            _visible(db,user,identifier)
            allowed.append(identifier)
        except HTTPException as exc:
            if exc.status_code!=404:
                raise
    if task_ids:
        q=q.filter(or_(model.task_id.is_(None),model.task_id.in_(allowed)))

    group_ids=db.query(Conversation.id).join(ConversationMember,
        ConversationMember.conversation_id==Conversation.id).filter(
        Conversation.workspace_id==user['workspace_id'],Conversation.kind=='group',
        Conversation.archived_at.is_(None),ConversationMember.member_kind=='user',
        ConversationMember.user_id==str(user['id']),ConversationMember.left_at.is_(None))
    owned_direct=db.query(Conversation.id).filter(Conversation.workspace_id==user['workspace_id'],
        Conversation.kind=='direct',Conversation.owner_id==str(user['id']),Conversation.channel_type!='task')
    task_convs=[row[0] for row in q.with_entities(model.conversation_id).filter(model.conversation_id.is_not(None)).distinct()]
    from routes.chat_api import _visible_task_conversation_ids
    allowed_task_convs=_visible_task_conversation_ids(db,task_convs,user) if task_convs else set()
    q=q.filter(or_(model.conversation_id.is_(None),model.conversation_id.in_(owned_direct),
                   model.conversation_id.in_(group_ids),model.conversation_id.in_(allowed_task_convs)))
    return q.filter(or_(model.group_id.is_(None),model.group_id.in_(group_ids)))


def list_traces(db,user,*,limit=20,offset=0,**filters):
    q=visible_query(db,TraceSpan,user,**filters)
    grouped=q.with_entities(TraceSpan.trace_id.label('trace_id'),func.min(TraceSpan.started_at).label('started_at'),
        func.max(TraceSpan.timestamp).label('latest_at'),func.count(TraceSpan.id).label('span_count'))
    grouped=grouped.group_by(TraceSpan.trace_id)
    total=grouped.count()
    rows=grouped.order_by(func.max(TraceSpan.timestamp).desc(),TraceSpan.trace_id.asc()).offset(offset).limit(limit).all()
    items=[]
    for row in rows:
        context=q.filter(TraceSpan.trace_id==row.trace_id).with_entities(
            TraceSpan.project_id,TraceSpan.task_id,TraceSpan.agent_id,TraceSpan.conversation_id).distinct().all()
        items.append({'trace_id':row.trace_id,'started_at':_iso(row.started_at),'latest_at':_iso(row.latest_at),
            'span_count':row.span_count,**{name:sorted({r[index] for r in context if r[index] is not None})
                for index,name in enumerate(('project_ids','task_ids','agent_ids','conversation_ids'))}})
    return {'items':items,'total':total,'limit':limit,'offset':offset}


def trace_detail(db,user,trace_id,*,limit=200,offset=0,**filters):
    q=visible_query(db,TraceSpan,user,trace_id=trace_id,**filters)
    total=q.count()
    if not total:
        raise HTTPException(404,'调用链不存在')
    spans=q.order_by(TraceSpan.id).offset(offset).limit(limit).all()
    ids=[s.id for s in spans]
    parents={s.parent_span_id for s in spans if s.parent_span_id}
    allowed_parents={row[0] for row in q.with_entities(TraceSpan.id).filter(TraceSpan.id.in_(parents))} if parents else set()
    raw_links={s.id:json.loads(s.links_json or '[]') for s in spans}
    linked_ids={link['span_id'] for links in raw_links.values() for link in links
                if isinstance(link,dict) and type(link.get('span_id')) is int}
    visible_links={row.id:row.trace_id for row in visible_query(db,TraceSpan,user,**filters)
                   .filter(TraceSpan.id.in_(linked_ids))} if linked_ids else {}
    metrics={m.span_id:m for m in visible_query(db,SessionMetric,user,trace_id=trace_id,**filters).filter(SessionMetric.span_id.in_(ids))}
    nodes=[]
    for span in spans:
        node=span.to_dict()
        node.update({key:getattr(span,key) for key in ('workspace_id','project_id','task_id','run_id',
            'conversation_id','group_id','agent_id','runtime_registry_id','error_code','attempt')})
        node.update(timestamp=_iso(span.timestamp),started_at=_iso(span.started_at),finished_at=_iso(span.finished_at),
            parent_span_id=span.parent_span_id if span.parent_span_id in allowed_parents else None)
        metric=metrics.get(span.id)
        node['usage']=metric.to_dict() if metric else None
        node['tokens']=metric.total_tokens if metric else None
        # Never expose links to nodes whose current ACL cannot be verified here.
        links=raw_links[span.id]
        node['links']=[link for link in links if isinstance(link,dict) and link.get('span_id') in visible_links
                       and visible_links[link['span_id']]==link.get('trace_id')]
        nodes.append(node)
    bounds=q.with_entities(func.min(TraceSpan.started_at),func.max(TraceSpan.finished_at)).one()
    return {'trace_id':trace_id,'nodes':nodes,'total':total,'limit':limit,'offset':offset,
            'time_range':{'start':_iso(bounds[0]),'end':_iso(bounds[1])},
            'coverage':{'legacy_included':False,'unknown_usage':sum(n['usage'] is not None and n['tokens'] is None for n in nodes)}}


_USAGE_FIELDS = {'input_tokens':'prompt_tokens', 'output_tokens':'completion_tokens',
                 'total_tokens':'total_tokens', 'cache_read_tokens':'cache_read_tokens',
                 'cache_write_tokens':'cache_write_tokens'}


def _usage_add(target, metric):
    target.setdefault('unknown_fields', {key: 0 for key in _USAGE_FIELDS})
    for key, column in _USAGE_FIELDS.items():
        target.setdefault(key, None)
        value = getattr(metric, column)
        if value is None:
            target['unknown_fields'][key] += 1
        else:
            target[key] = (target[key] or 0) + value


def summary(db,user,**filters):
    metrics=visible_query(db,SessionMetric,user,**filters).filter(SessionMetric.event_kind.in_(('model','run')))
    buckets={dimension:{} for dimension in ('agents','projects','models')}
    total_tokens=total_ms=total_records=unknown_usage=model_calls=run_aggregates=0
    durations=[]
    usage={}
    series={}
    success_count=failure_count=cancelled_count=0
    unconfirmed_run_usage=0
    bucket_minutes=max(1,(filters.get('minutes',1440)+23)//24)
    for metric in metrics.yield_per(1000):
        total_records+=1
        _usage_add(usage,metric)
        total_tokens+=metric.total_tokens or 0
        total_ms+=metric.duration_ms or 0
        durations.append(metric.duration_ms or 0)
        unknown_usage+=int(metric.total_tokens is None)
        unconfirmed = metric.event_kind == 'run' and metric.usage_source != 'executor_run_total'
        unconfirmed_run_usage += int(unconfirmed)
        model_calls+=int(metric.event_kind=='model')
        run_aggregates+=int(metric.event_kind=='run')
        success_count+=int(metric.status=='success')
        failure_count+=int(metric.status=='error')
        cancelled_count+=int(metric.status=='cancelled')
        stamp=metric.timestamp
        bucket_epoch=int(stamp.replace(tzinfo=datetime.timezone.utc).timestamp())//(bucket_minutes*60)*(bucket_minutes*60)
        point=series.setdefault(bucket_epoch,{'timestamp':_iso(datetime.datetime.fromtimestamp(bucket_epoch,datetime.timezone.utc).replace(tzinfo=None)),
            'records':0,'successes':0,'errors':0})
        point['records']+=1
        point['successes']+=int(metric.status=='success')
        point['errors']+=int(metric.status=='error')
        _usage_add(point,metric)
        for dimension,key in (('agents',metric.agent_id),('projects',metric.project_id),('models',metric.model_name or '未上报模型')):
            if key is None:
                continue
            item=buckets[dimension].setdefault(key,{'id':key,'name':str(key),'tokens':0,'calls':0,
                'model_calls':0,'run_aggregates':0,'total_ms':0,'unknown_usage':0,'unconfirmed_run_usage':0})
            _usage_add(item,metric)
            item['tokens']+=metric.total_tokens or 0
            item['calls']+=1
            item['total_ms']+=metric.duration_ms or 0
            item['model_calls']+=int(metric.event_kind=='model')
            item['run_aggregates']+=int(metric.event_kind=='run')
            item['unknown_usage']+=int(metric.total_tokens is None)
            item['unconfirmed_run_usage']+=int(unconfirmed)
    from models.agent import Agent
    for dimension,model in (('agents',Agent),('projects',Project)):
        keys=list(buckets[dimension])
        names=db.query(model.id,model.name).filter(model.id.in_(keys))
        if model is Agent and not is_admin(user):
            names=names.filter(or_(Agent.owner_id==str(user['id']),Agent.visibility=='public'))
        mapping=dict(names.all()) if keys else {}
        for key,item in buckets[dimension].items():
            item['name']=mapping.get(key,('Agent' if dimension=='agents' else '项目')+f' #{key}')
    tools=[]
    tool_q=visible_query(db,TraceSpan,user,**filters).filter(TraceSpan.span_type=='tool_call')
    for row in tool_q.with_entities(TraceSpan.name,func.count(TraceSpan.id).label('calls'),
            func.sum(TraceSpan.duration_ms).label('ms'),func.sum(func.if_(TraceSpan.status=='ok',1,0)).label('successes'),
            func.sum(func.if_(TraceSpan.status=='error',1,0)).label('errors')).group_by(TraceSpan.name):
        tools.append({'name':row.name,'tokens':None,'calls':row.calls,'total_ms':int(row.ms or 0),
                      'successes':int(row.successes or 0),'errors':int(row.errors or 0)})
    result={'total_tokens':total_tokens,'total_ms':total_ms,'total_sessions':total_records,
        'model_calls':model_calls,'run_aggregates':run_aggregates,'unknown_usage':unknown_usage,
        'tools':sorted(tools,key=lambda r:(-r['calls'],r['name'])),'minutes':filters.get('minutes',1440)}
    result.update(usage or {**{key:0 for key in _USAGE_FIELDS}, 'unknown_fields':{key:0 for key in _USAGE_FIELDS}})
    result.update(series=[series[key] for key in sorted(series)],bucket_minutes=bucket_minutes,
        unconfirmed_run_usage=unconfirmed_run_usage,
        success_count=success_count,failure_count=failure_count,cancelled_count=cancelled_count,
        failure_rate=failure_count/total_records if total_records else None)
    result.update({dimension:sorted(items.values(),key=lambda r:(-r['tokens'],str(r['id']))) for dimension,items in buckets.items()})
    durations.sort()
    result['latency']={'sample_count':len(durations),'avg_ms':total_ms//len(durations) if durations else None,
        'min_ms':durations[0] if durations else None,'max_ms':durations[-1] if durations else None,
        **{f'p{p}_ms':durations[(len(durations)*p+99)//100-1] if durations else None for p in (50,95,99)}}
    return result


def sessions(db,user,*,limit=20,offset=0,status=None,**filters):
    q=visible_query(db,SessionMetric,user,**filters)
    if status:
        q=q.filter(SessionMetric.status==status)
    total=q.count()
    rows=q.order_by(SessionMetric.timestamp.desc(),SessionMetric.id.desc()).offset(offset).limit(limit)
    return {'sessions':[{**row.to_dict(),'timestamp':_iso(row.timestamp)} for row in rows],
            'total':total,'limit':limit,'offset':offset}
