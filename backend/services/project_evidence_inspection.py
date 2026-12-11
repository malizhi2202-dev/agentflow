"""Read-only, project-scoped evidence inspection using existing ACL readers."""
from fastapi import HTTPException
from models.project import Project

def inspect(db, user, agent, project_id, view='overview', source_id=None, trace_id=None, offset=0, content_offset=0, task_id=None):
    from services.project_access import can_use_project
    project = db.query(Project).filter_by(id=project_id, workspace_id=user['workspace_id']).first()
    if not project or agent.owner_id != user['id'] or not can_use_project(db, project, user):
        raise HTTPException(404, '项目证据不可访问')
    if type(offset) is not int or offset < 0 or type(content_offset) is not int or content_offset < 0:
        raise ValueError('分页位置必须是非负整数')
    if view in ('conversation', 'memory', 'document') and (type(source_id) is not int or source_id <= 0):
        raise ValueError('该视图需要有效的source_id')
    if view == 'trace' and (not isinstance(trace_id, str) or not trace_id.strip()):
        raise ValueError('trace视图需要trace_id')
    if view == 'task_chain' and (type(task_id) is not int or task_id <= 0):
        raise ValueError('task_chain视图需要task_id')
    from services import observability_queries as telemetry
    from services import l0_source_browser as l0
    if view == 'decisions':
        from services.decision_observability_queries import decisions
        result=decisions(db,user,project_id=project_id,minutes=43200,limit=5,offset=offset)
        result['policy']='真实路由调用与配对对照，不是专家评审或投票。current_group_link仅表示当前关联群的建项前记录；原project_id保持不变，不回填项目消费。'
        return result
    if view == 'overview':
        from services.l0_llm_extractor import daily_budget_status
        summary = telemetry.summary(db, user, project_id=project_id, minutes=43200)
        summary.pop('series', None)
        for key in ('agents','projects','models','tools'):
            summary[key] = summary[key][:5]
        from models.rsi import Memory
        from services.memory_source_access import source_is_readable
        samples = []
        for memory in db.query(Memory).filter_by(project_id=project_id, workspace_id=user['workspace_id'], owner_id=user['id'], layer='L2').order_by(Memory.id.desc()).limit(20):
            if source_is_readable(db, user['id'], conversation_id=memory.source_conversation_id, run_id=memory.source_run_id, source_ref=memory.source_ref, actor=user):
                samples.append({'id':memory.id,'layer':memory.layer,'status':memory.status,'cue':memory.cue[:160]})
            if len(samples) == 3: break
        return {'project_id':project_id,'l0':l0.list_sources(db,user,project_id=project_id,limit=3,offset=offset),
            'extraction_budget':{**daily_budget_status(),'applies_to':'memory_model_extraction',
                'limits_static_file_indexing_or_retrieval':False},
            'memory_lineage_samples':samples,'telemetry':summary,
            'traces':telemetry.list_traces(db,user,project_id=project_id,task_id=task_id,minutes=43200,limit=3,offset=offset),
            'policy':'仅查询真实平台记录；L0为已保存原文，checkpoint仅表示后续自动抽取进度，额度等待不影响原文保存。自动抽取产物默认是待核源候选，来源核验不等于人工批准；候选不冒充规则，未知用量和历史计量范围保持未知。未覆盖测试不是自动判定完成的证据。'}
    if view == 'conversation':
        from models.conversation import Conversation
        conversation = db.get(Conversation, source_id)
        if not conversation or conversation.project_id != project_id:
            raise HTTPException(404,'对话不属于该项目')
        # Group tool admission already holds the group's membership locks. A
        # separate locking recheck would wait on our own transaction. Keep the
        # fresh READ COMMITTED check; group execution rechecks its locked scope
        # again before publishing this result.
        result = l0.source_messages(db,user,source_id,limit=1,offset=offset,recheck_lock=False)
        for item in result['items']:
            body = item['content'] or ''
            item.update(content_chars=len(body),content_offset=content_offset,
                next_content_offset=content_offset+3000 if len(body)>content_offset+3000 else None,
                content=body[content_offset:content_offset+3000])
        return result
    if view == 'memory':
        from models.rsi import Memory
        from services.memory_lineage_view import visible_lineage
        memory = db.get(Memory,source_id)
        if not memory or memory.project_id != project_id or memory.workspace_id != user['workspace_id']:
            raise HTTPException(404,'记忆不属于该项目')
        lineage = visible_lineage(db,source_id,user['id'])
        return {'memory_id':memory.id,'layer':memory.layer,'status':memory.status,
            'source_ref':memory.source_ref,'source_run_id':memory.source_run_id,'source_conversation_id':memory.source_conversation_id,
            'source_policy':'直接来源为空不等于没有来源。场景或更高层记忆须沿upstream继续核验父记忆及其原始会话/运行；仅来源可核验不等于已批准。',
            **{key:{'items':[{**row, 'cue':(row.get('cue') or '')[:160]} for row in value[offset:offset+10]],'total':len(value),'offset':offset} for key,value in lineage.items()}}
    if view == 'trace':
        return telemetry.trace_detail(db,user,trace_id,project_id=project_id,task_id=task_id,minutes=43200,limit=5,offset=offset)
    if view == 'task_chain':
        return _task_chain(db, user, project, task_id)
    if view == 'document':
        return _document_original(db, user, project, source_id, content_offset)
    raise ValueError('view支持overview/conversation/memory/trace/task_chain/document/decisions')


def _document_original(db, user, project, document_id, content_offset):
    """Read bounded original bytes of an indexed file, never an arbitrary path."""
    import json
    from models.memory_space import MemorySpace, MemorySpaceDocument
    from services.project_file_knowledge import read_source
    from services.project_knowledge_pipeline import PREFIX
    doc=(db.query(MemorySpaceDocument).join(MemorySpace,
        MemorySpace.id == MemorySpaceDocument.memory_space_id).filter(
        MemorySpaceDocument.id == document_id, MemorySpace.project_id == project.id,
        MemorySpace.owner_id == project.owner_id,
        MemorySpaceDocument.owner_id == project.owner_id,
        MemorySpaceDocument.status == 'indexed').first())
    if not doc:
        raise HTTPException(404,'项目文件资料不可访问')
    try:
        meta=json.loads(doc.description)
        relative=meta['path']
        if meta['kind'] != 'file' or doc.file_path != f'{PREFIX}{project.id}/file/{relative}':
            raise ValueError('not a file source')
        source=read_source(db,project,relative)
        if not source or source['sha256'] != meta['sha256']:
            raise ValueError('source changed or is no longer authorized')
    except (ValueError,TypeError,KeyError):
        raise HTTPException(409,'文件来源不再有效或索引版本已变化，请等待自动索引后重查')
    text=source['text']
    return {'project_id':project.id,'document_id':doc.id,'filename':relative,
        'content':text[content_offset:content_offset+3000],
        'content_offset':content_offset,'total_chars':len(text),
        'next_content_offset':content_offset+3000 if len(text)>content_offset+3000 else None,
        'file_sha256':source['sha256'],'source_kind':'current_indexed_file_original',
        'policy':'当前已索引版本的文件原文分页；静态声明索引和摘要不能代替源码断言。读取不代表测试已执行或文件内容可信。'}


def _task_chain(db, user, project, task_id):
    """Follow stored parent IDs, never infer causal edges from time or names."""
    import json
    import re
    from models.collab import WorkItemRun
    from models.orchestration import TraceSpan
    from models.metrics import SessionMetric
    from models.chat_run import ChatRun
    from models.group_route_job import GroupRouteJob
    from models.memory_space import MemorySpaceDocument, MemorySpace
    from services.observability_queries import visible_query
    from services.project_knowledge_pipeline import source_is_current
    from services.l0_source_browser import _visible
    from models.conversation import Conversation

    visible = visible_query(db, TraceSpan, user, minutes=43200)
    node = visible.filter(TraceSpan.project_id == project.id, TraceSpan.task_id == task_id,
        TraceSpan.name == 'task_execution').order_by(TraceSpan.id.desc()).first()
    if node is None:
        raise HTTPException(404, '没有可访问的任务执行链')
    nodes, messages, run_keys, visited = [], [], set(), set()
    while node is not None and node.id not in visited and len(nodes) < 24:
        visited.add(node.id)
        metric = visible_query(db, SessionMetric, user, minutes=43200).filter(SessionMetric.span_id == node.id).first()
        nodes.append({key:getattr(node,key) for key in ('id','trace_id','parent_span_id','span_type','name',
            'status','project_id','task_id','run_id','conversation_id','group_id','agent_id','duration_ms')})
        nodes[-1]['usage'] = metric.to_dict() if metric else None
        if node.run_id:
            run_keys.add(node.run_id)
        match = re.match(r'chat-run(?:-v2)?:(\d+):', node.source_key or '')
        route_match = re.fullmatch(r'group-route-job:(\d+)', node.source_key or '')
        source = db.get(ChatRun, int(match[1])) if match else db.get(GroupRouteJob, int(route_match[1])) if route_match else None
        if source and _visible(db, user, db.get(Conversation, source.conversation_id)):
            message_id = source.trigger_message_id if match else source.source_message_id
            item = {'conversation_id':source.conversation_id, 'message_id':message_id}
            if item not in messages:
                messages.append(item)
        node = visible.filter(TraceSpan.id == node.parent_span_id, TraceSpan.trace_id == node.trace_id).first() if node.parent_span_id else None
    runs = db.query(WorkItemRun).filter(WorkItemRun.run_id.in_(run_keys)).all() if run_keys else []
    # Native usage is a child of execution, not an ancestor. Return the stored
    # child metrics separately; do not attach them to or sum them into parents.
    execution_usage = []
    for entry in nodes:
        metrics = (visible_query(db, SessionMetric, user, minutes=43200)
            .join(TraceSpan, TraceSpan.id == SessionMetric.span_id)
            .filter(SessionMetric.project_id == project.id, SessionMetric.task_id == task_id,
                SessionMetric.run_id == entry['run_id'], SessionMetric.event_kind == 'run',
                TraceSpan.parent_span_id == entry['id'], TraceSpan.trace_id == entry['trace_id'])
            .order_by(SessionMetric.id).limit(2).all())
        execution_usage.extend(metric.to_dict() for metric in metrics)
    run_ids = {run.id for run in runs}
    documents = []
    for doc in db.query(MemorySpaceDocument).join(MemorySpace, MemorySpace.id == MemorySpaceDocument.memory_space_id).filter(MemorySpace.project_id == project.id):
        try:
            meta = json.loads(doc.description)
        except (ValueError, TypeError):
            continue
        if isinstance(meta,dict) and meta.get('kind') == 'run' and meta.get('id') in run_ids and source_is_current(db,doc,project,user['id']):
            documents.append({'document_id':doc.id,'name':doc.name,'source_run_id':meta['id'],'status':doc.status})
    return {'task_id':task_id,'ancestry':nodes,'execution_usage':execution_usage,'source_messages':messages,'indexed_run_documents':documents[:10],
        'documents_total':len(documents),'ancestry_truncated':node is not None,
        'policy':'仅按已保存的parent_span_id与文档来源外键关联。未记录的历史边和CLI内部命令不推断；此视图不代表全量调用覆盖。'}
