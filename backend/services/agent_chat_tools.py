"""对话 Agent 的工作区工具目录；每次调用都按发消息的人重新鉴权。"""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from uuid import uuid4

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.orm import Session

from auth import has_permission, is_admin
from models.agent import Agent
from models.collab import WorkItem
from models.knowledge_source import KnowledgeSource
from models.project import Project
from models.orchestration import OrchestrationInstance
from services import team_service, tool_service
from time_utils import utcnow


READ_TOOLS = {
    'get_context_checkpoint':'按平台交接中的source_sha256读取本人有权访问的压缩前上下文，参数source_sha256、可选offset消息位置和content_offset字符位置；分页返回脱敏原文，不推断省略内容。',
    'inspect_project_evidence': '只读核验平台真实追溯证据。必传project_id；view=decisions读取真实决策小模型调用、配对对照和调用链ID，含当前关联群的建项前记录（保持原归属），路由不等于专家评审；view默认overview返回L0会话计数、L2样本、真实用量与trace目录；task_chain传task_id沿真实parent_span_id返回执行至上游祖先、源消息和运行文档引用；conversation传source_id对话ID，offset消息位置、content_offset原文字符位置；memory传source_id记忆ID读取派生关系；trace传trace_id，offset分页；document传source_id为list_knowledge来源manifest中的document_id、content_offset字符位置，分页读取当前已索引文件原文和完整文件SHA256。文件版本变更或授权失效拒绝读取。候选不等于批准、未知不可填零，读取源码不等于测试已执行，不修改记录。',
    'search_project_memory': '只读检索当前用户有权读取的项目记忆及真实来源，参数project_id、可选query和limit。明确区分已批准记忆与须核对来源的候选证据；不抽取、不晋升、不写入。',
    "list_projects": "列出可见项目",
    "get_project": "读取项目详情，参数 project_id",
    "list_tasks": "列出可见任务，可传 project_id、status",
    "get_task": "读取任务详情，参数 task_id",
    "get_comment_source_context": "读取指定任务评论及其线程来源预览，参数 task_id、comment_id；该预览可用于创建带冻结来源的子任务",
    "list_agents": "列出可见 Agent",
    "list_teams": "列出可见团队",
    "list_tools": "列出可见工具与技能目录",
    "list_mcp_tools": "列出当前 Agent 授权挂载的 MCP 工具与参数定义",
    "call_mcp_tool": "调用授权 MCP，参数 server、name、arguments；写操作须人工审批，通过后使用 approval_id 重试",
    "list_knowledge": "检索并读取当前Agent已挂载知识资料，可传project_id、query。已知相对文件路径时可用单个路径作query精确查询；每次最多返回2个项目文件片段，不是全部命中。返回retrieved_context正文及source_manifest真实来源；当前任务或群默认本项目。未返回不等于未索引，sources旧目录为空不等于项目资料为空；静态文件查询不受记忆模型抽取日配额限制。",
    "list_scenes": "列出可见场景",
    "read_skill_file": "读取当前 Agent 已挂载且有权使用的技能文件，参数 skill_id、path",
    "invoke_scene": "显式调用可见场景，参数 scene_id、可选 input；结果返回当前对话",
}
WRITE_TOOLS = {
    'stop_task_run':'停止本人有权管理任务的指定运行，参数task_id、run_pk（get_task返回的运行数字id）。只请求停止该运行，不取消任务；运行中须保存检查点并等待实际终止，不把请求受理当成已停止。',
    'update_task_execution_policy':'修正已有任务的依赖和资源声明，参数task_id、execution_policy={dependencies:[],effects:[]}。沿用任务管理权限；排队或运行中的任务拒绝修改，先用stop_task_run停止其实际运行并核验终态，再修正并用start_task接续。不能改当前活动运行的冻结范围，不扩大CLI目录权限；修复前置任务验收缺陷的修复任务不能反过来等待该前置任务验收完成。',
    'begin_skill_execution':'在正式执行已挂载技能前登记本次调用边界，参数skill_id；读取技能文件不算执行，不得重复开始重置预算。结束后调用finish_skill_execution。仅正式任务可用。',
    'finish_skill_execution':'结束本次技能执行边界，参数invocation_id；用量取运行时真实上报的区间差，无法精确归属时保留未知。',
    'set_project_status': '更新本人独立协作项目状态，参数project_id、status(running/completed)。completed须已有真实任务、所有任务结束且无活动运行；不代替验收，不自动完成任务。',
    'configure_project_collaboration': '关联本人项目、已有团队及已授权协作群，参数project_id、team_id，可选group_id（默认当前群或原群）、task_ids。只设置关联，不生成资料、不改变任务状态或授予权限；所选任务须无活动运行。',
    'start_task': '按用户明确指令启动任务；参数task_id，可选assignee_kind、assignee_id。不传负责人沿用已有负责人。将未结束任务受理并进入待做，返回真实执行记录；没有负责人时先查询负责人，禁止猜编号。',
    "record_team_evaluation": "当前团队领导者任务记录评估，参数 outcome(action/no_action/failed)、reason；no_action 不发任务评论",
    "create_project": "创建项目，参数 name、可选 requirement_raw；local_workspace=true 分配全新独立可写目录并绑定当前Agent的已配置同机执行器，返回工具链和服务端口；不会生成项目代码。项目归当前用户",
    "project_runtime": "管理本人自主项目的持久本机服务，参数project_id、action(info/start/status/stop/probe/repair_permissions)，start可传backend_module默认backend.main:app。repair_permissions用于多Agent遗留文件EPERM，保留原件备份并逐文件验证字节不变，停止服务后恢复项目文件的既有权限继承，随后需Agent自己build、start和验收。代码和前端dist必须由Agent先写好构建好；probe只检查前端及健康，真实问答须在终端请求实际/api/ask。无任意shell命令参数。",
    "create_task": "创建任务，参数title、可选project_id、description、assignee_kind、assignee_id；项目先查询精确id。立即执行传execute=true并指定有权调用的负责人。只读评审也可通过此工具交给有权调用且推理通道可用的Agent；chat_only不代表不能承担对话评审，不要求先有场景或MCP。说明中提供待审资料、实际来源及问题，由目标角色返回真实意见；创建成功不等于评审完成，须读取实际运行回复，不伪造票据。需要修改文件、构建或部署则选择bound_executor。可传execution_policy={dependencies:[实际前置任务id],effects:[{kind:file|symbol|database|cache,scope:[资源层级标识],access:read|write|delete}]}，按真实依赖分工，不把全部任务串联；数据库和缓存用连接别名，禁止写密钥。声明不扩大权限，CLI未知写范围仍保守互斥。",
    "create_subtask_from_comment": "根据刚读取的评论来源预览创建子任务；必须传原 capture_token，来源变化时服务端拒绝；参数 task_id、comment_id、capture_token、title、可选 description",
    "assign_task": "指派已有任务，参数 task_id、assignee_kind、assignee_id，可选 start=false 仅登记；已受理待做任务默认入队",
    "create_agent": "根据用户要求创建私有 Agent，参数 name、description、system_prompt、可选 role_def、sop；运行时及模型沿用当前 Agent",
    "set_task_status": "修改任务状态，参数task_id、status，可选evidence数组（真实证据的label、ref）。先实际验收，再用已存在的报告/运行/来源填写引用，不生成证据。",
    "comment_task": "追加任务评论，参数 task_id、body",
}

_INPUTS = {
    'stop_task_run':{'task_id':'integer','run_pk':'integer'},
    'update_task_execution_policy':{'task_id':'integer','execution_policy':'object'},
    'get_context_checkpoint':{'source_sha256':'string','offset':'integer','content_offset':'integer'},
    'begin_skill_execution': {'skill_id':'integer'},
    'finish_skill_execution': {'invocation_id':'string'},
    'inspect_project_evidence': {'project_id':'integer','view':'string','source_id':'integer','trace_id':'string','offset':'integer','content_offset':'integer','task_id':'integer'},
    'set_project_status': {'project_id': 'integer', 'status': 'string'},
    'list_knowledge': {'project_id': 'integer', 'query': 'string'},
    'search_project_memory': {'project_id': 'integer', 'query': 'string', 'limit': 'integer'},
    'configure_project_collaboration': {'project_id': 'integer', 'team_id': 'integer', 'group_id': 'integer', 'task_ids': 'array'},
    'start_task': {'task_id': 'integer', 'assignee_kind': 'string', 'assignee_id': 'string'},
    "record_team_evaluation": {"outcome": "string", "reason": "string"},
    "get_project": {"project_id": "integer"}, "get_task": {"task_id": "integer"},
    "get_comment_source_context": {"task_id": "integer", "comment_id": "integer"},
    "list_tasks": {"project_id": "integer", "status": "string"},
    "read_skill_file": {"skill_id": "integer", "path": "string"},
    "invoke_scene": {"scene_id": "integer", "input": "object"},
    "list_mcp_tools": {"server": "string"},
    "call_mcp_tool": {"server": "string", "name": "string", "arguments": "object", "approval_id": "integer"},
    "create_project": {"name": "string", "requirement_raw": "string", "local_workspace": "boolean"},
    "project_runtime": {"project_id": "integer", "action": "string", "backend_module": "string"},
    "create_task": {"title": "string", "project_id": "integer", "description": "string",
                    "assignee_kind": "string", "assignee_id": "string", "execute": "boolean", "execution_policy":"object"},
    "create_subtask_from_comment": {"task_id": "integer", "comment_id": "integer",
                                    "capture_token": "string", "title": "string", "description": "string"},
    "assign_task": {"task_id": "integer", "assignee_kind": "string", "assignee_id": "string", "start": "boolean"},
    "create_agent": {"name": "string", "description": "string", "system_prompt": "string", "role_def": "string", "sop": "string"},
    "set_task_status": {"task_id": "integer", "status": "string", "evidence": "array"},
    "comment_task": {"task_id": "integer", "body": "string"},
}

_REQUIRED = {
    'stop_task_run':['task_id','run_pk'],
    'update_task_execution_policy':['task_id','execution_policy'],
    'get_context_checkpoint':['source_sha256'],
    'begin_skill_execution':['skill_id'],
    'finish_skill_execution':['invocation_id'],
    'inspect_project_evidence': ['project_id'],
    'set_project_status': ['project_id', 'status'],
    'search_project_memory': ['project_id'],
    'configure_project_collaboration': ['project_id', 'team_id'],
    'start_task': ['task_id'],
    "record_team_evaluation": ["outcome", "reason"],
    "get_project": ["project_id"], "get_task": ["task_id"],
    "get_comment_source_context": ["task_id", "comment_id"],
    "read_skill_file": ["skill_id", "path"], "invoke_scene": ["scene_id"],
    "call_mcp_tool": ["server", "name", "arguments"], "create_project": ["name"],
    "project_runtime": ["project_id", "action"],
    "create_task": ["title"], "assign_task": ["task_id", "assignee_kind", "assignee_id"],
    "create_subtask_from_comment": ["task_id", "comment_id", "capture_token", "title"],
    "create_agent": ["name", "system_prompt"], "set_task_status": ["task_id", "status"],
    "comment_task": ["task_id", "body"],
}


class ToolDenied(ValueError):
    pass


def _queue_feedback(db, latest):
    """Explain self-blocking delegation without changing either task's state."""
    from services.execution_control import current_task_run
    from models.collab import WorkItemRun
    from models.runtime_registry import RuntimeRegistry
    current_id = current_task_run()
    if not latest or latest.status != 'queued':
        return None
    target = db.get(Agent, latest.agent_id) if latest.agent_id else None
    from services.token_budgets import agent_room,NATIVE_MINIMUM
    # A different claim may reserve the remaining budget after this run was
    # blocked. Prefer the scheduler's recorded reason over that later estimate.
    summary = latest.summary or ''
    recorded_wait = None
    for line in summary.splitlines():
        for marker, state in (('[write_scope_wait]','waiting_write_scope'),
                              ('[dependency_wait]','dependency_wait'),
                              ('[resource_effect_wait]','resource_effect_wait')):
            if line.startswith(marker):
                recorded_wait = {'state':state, 'message':line[len(marker):].strip()}
    if recorded_wait and '[agent_token_budget_exhausted]' not in summary:
        return recorded_wait
    if target and agent_room(db,target)<NATIVE_MINIMUM:
        return {'state':'agent_token_budget_exhausted', 'agent_id':target.id,
            'message':'负责人今日剩余额度不足以启动任务，额度释放或北京时间零点恢复后自动继续。'}
    if recorded_wait:
        return recorded_wait
    if not current_id:
        return None
    current = db.query(WorkItemRun).filter_by(run_id=current_id, status='running').first()
    runtime = db.get(RuntimeRegistry, target.runtime_registry_id) if target and target.runtime_registry_id else None
    if not current or not current.executor_id or not runtime or runtime.executor_id != current.executor_id:
        return None
    same_task = latest.work_item_id == current.work_item_id
    return {'state': 'waiting_for_current_executor' if same_task else 'admitted_for_execution',
        'current_task_id': current.work_item_id,
        'message': ('同一任务与Agent已有运行，本次接续等待当前运行释放租约。' if same_task else
            '目标任务已持久派发，执行器可并发领取；是否等待取决于实际写入冲突、执行槽和预算，不能仅因共用执行器认定阻塞。')}


class SceneToolOutcomeUnknown(RuntimeError):
    """A scene tool may have committed a side effect, so automatic replay is unsafe."""


def _canonical_tool_arguments(name: str, arguments: dict) -> tuple[str, str]:
    encoded = json.dumps([name, arguments], ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), default=str)
    arguments_sha256 = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    execution_key = hashlib.sha256(f"{name}:{arguments_sha256}".encode("utf-8")).hexdigest()
    return execution_key, arguments_sha256


def _scene_tool_lock(db: Session, context: dict):
    """Lock run then node in the same order as scene checkpoint writes."""
    from sqlalchemy import select
    from models.orchestration import SceneNodeRun, SceneRun
    from services.orchestration_executor import SceneLeaseLost, SceneRunCancelled

    lease_owner = context.get("lease_owner")
    if lease_owner is not None:
        with db.no_autoflush:
            run = db.execute(select(SceneRun.status, SceneRun.lease_owner,
                                   SceneRun.lease_expires_at, SceneRun.cancel_requested_at).where(
                SceneRun.id == int(context["scene_run_id"]),
            ).with_for_update()).one_or_none()
        if (run is None or run.status != "running" or run.lease_owner != lease_owner
                or run.lease_expires_at is None or run.lease_expires_at <= utcnow()):
            db.rollback()
            raise SceneLeaseLost("场景运行租约已转交给其他 worker")
        if run.cancel_requested_at is not None:
            db.rollback()
            raise SceneRunCancelled("场景运行已取消")
    node = (db.query(SceneNodeRun).filter_by(
        id=int(context["scene_node_run_id"]),
    ).with_for_update().first())
    if (node is None or node.agent_message_id != int(context["agent_message_id"])):
        db.rollback()
        raise SceneToolOutcomeUnknown("场景节点工具记录已失效，未执行工具")
    return node


def _set_scene_node_outcome_unknown(db: Session, context: dict, receipt_id: int | None,
                                    error: str) -> None:
    from models.orchestration import SceneNodeToolReceipt

    node = _scene_tool_lock(db, context)
    if receipt_id is not None:
        receipt = db.query(SceneNodeToolReceipt).filter_by(id=receipt_id).with_for_update().first()
        if receipt is not None and receipt.status == "started":
            receipt.status = "outcome_unknown"
            receipt.error = error[:4000]
    node.status = "outcome_unknown"
    node.error = error[:4000]
    node.updated_at = utcnow()
    db.commit()


def _execute_scene_node_tool(name: str, arguments: dict, *, user: dict, agent: Agent,
                             db: Session, source_message_id: int,
                             implementation) -> dict:
    """Persist a stable per-node tool key before a side effect and dedupe recovery."""
    from models.orchestration import SceneNodeToolReceipt
    from services.execution_control import current_scene_node, mark_scene_node_replayed_receipt
    context = current_scene_node()
    if context is None:
        return implementation(name, arguments, user=user, agent=agent, db=db,
                              source_message_id=source_message_id)
    if (type(source_message_id) is not int
            or source_message_id != int(context.get("agent_message_id", -1))):
        raise SceneToolOutcomeUnknown("场景节点工具与持久消息编号不匹配，未执行工具")

    execution_key, arguments_sha256 = _canonical_tool_arguments(name, arguments)
    node = _scene_tool_lock(db, context)
    receipt = (db.query(SceneNodeToolReceipt).filter_by(
        scene_node_run_id=node.id, execution_key=execution_key,
    ).with_for_update().first())
    if receipt is not None:
        if receipt.status == "completed":
            if context.get("recovery"):
                mark_scene_node_replayed_receipt()
            return receipt.result_json if isinstance(receipt.result_json, dict) else {}
        error = receipt.error or (
            f"工具「{name}」执行结果不明：进程在保存结果前中断，副作用可能已经发生。"
            "为避免重复操作，本节点已停止自动重放，请人工检查后重新调用。"
        )
        _set_scene_node_outcome_unknown(db, context, receipt.id, error)
        raise SceneToolOutcomeUnknown(error)

    from models.orchestration import SceneRun, SceneNodeRun
    scene_run = db.get(SceneRun,context['scene_run_id'])
    resume = (scene_run.input_json or {}).get('resume_existing') if scene_run else None
    if isinstance(resume,dict) and name not in ('get_task','get_project','list_tasks'):
        from models.collab import WorkItem, WorkItemRun
        task_id = resume.get('task_id')
        if (name != 'start_task' or type(task_id) is not int or set(arguments) != {'task_id'}
                or _id(arguments,'task_id') != task_id or type(resume.get('run_id')) is not int):
            raise ToolDenied('只允许使用原执行者启动指定任务，参数仅限 task_id')
        task = db.query(WorkItem).filter_by(id=task_id,project_id=scene_run.project_id,
            workspace_id=scene_run.workspace_id).with_for_update().first()
        previous = db.query(WorkItemRun).filter_by(work_item_id=task_id).order_by(WorkItemRun.id.desc()).first()
        if (not task or task.status!='blocked' or task.assignee_kind!='agent' or not previous
                or previous.id!=resume['run_id'] or str(previous.agent_id)!=task.assignee_id
                or previous.originator_id!=scene_run.caller_id or previous.status!='succeeded'):
            raise ToolDenied('原任务或执行者已变化，不重复派发')
    restriction = (scene_run.input_json or {}).get('single_replacement') if scene_run else None
    if isinstance(restriction,dict) and name not in ('list_agents','get_task','get_project','list_tasks'):
        from models.collab import WorkItem
        task_id = restriction.get('task_id')
        target = str(arguments.get('assignee_id',''))
        if (name != 'start_task' or type(task_id) is not int or _id(arguments,'task_id') != task_id
                or arguments.get('assignee_kind') != 'agent' or not target.isascii() or not target.isdigit()
                or int(target) in restriction.get('excluded',[]) or int(target)==agent.id):
            raise ToolDenied('本次只允许查询或通过 start_task 在原任务上换一名新执行者')
        task = db.get(WorkItem,task_id)
        if (not task or task.project_id != scene_run.project_id or task.workspace_id != scene_run.workspace_id
                or task.status != 'blocked' or str(task.assignee_id) != str(restriction.get('previous_agent_id'))
                or db.query(SceneNodeToolReceipt.id).join(SceneNodeRun,SceneNodeRun.id==SceneNodeToolReceipt.scene_node_run_id
                ).filter(SceneNodeRun.scene_run_id==scene_run.id,SceneNodeToolReceipt.tool_name=='start_task').first()):
            raise ToolDenied('原任务已变化或已执行本次换人，禁止再次派发')
    prior_receipt = db.query(SceneNodeToolReceipt.id).filter_by(
        scene_node_run_id=node.id,
    ).first()
    if context.get("recovery") and prior_receipt and not context.get("replayed_receipt"):
        error = (
            f"工具「{name}」与进程中断前的持久工具记录不匹配，原副作用可能已经发生。"
            "为避免重复操作，本节点已停止自动重放，请人工检查后重新调用。"
        )
        node.status = "outcome_unknown"
        node.error = error[:4000]
        node.updated_at = utcnow()
        db.commit()
        raise SceneToolOutcomeUnknown(error)

    receipt = SceneNodeToolReceipt(
        scene_node_run_id=node.id, execution_key=execution_key, tool_name=name,
        arguments_sha256=arguments_sha256, status="started", result_json=None, error="",
        created_at=utcnow(), updated_at=utcnow(),
    )
    db.add(receipt)
    try:
        db.commit()
    except Exception:
        db.rollback()
        # Unique(node, key) is the final cross-worker fence. Never perform the
        # side effect if another worker already owns or completed this key.
        winner = db.query(SceneNodeToolReceipt).filter_by(
            scene_node_run_id=node.id, execution_key=execution_key,
        ).first()
        if winner is not None and winner.status == "completed":
            if context.get("recovery"):
                mark_scene_node_replayed_receipt()
            return winner.result_json if isinstance(winner.result_json, dict) else {}
        error = (winner.error if winner is not None and winner.error else
                 f"工具「{name}」已有执行记录但结果未确认，可能已产生副作用；为避免重复操作，未重放。")
        if winner is not None:
            _set_scene_node_outcome_unknown(db, context, winner.id, error)
        raise SceneToolOutcomeUnknown(error)

    db.refresh(receipt)
    receipt_id = receipt.id
    try:
        result = implementation(name, arguments, user=user, agent=agent, db=db,
                                source_message_id=source_message_id)
        from services.execution_control import check_dynamic_context_guards
        check_dynamic_context_guards()
    except ToolDenied as exc:
        # Permission/schema denials are known non-executions; keep the denial as
        # a completed result so a replay returns the same answer without retrying.
        node = _scene_tool_lock(db, context)
        saved = db.query(SceneNodeToolReceipt).filter_by(id=receipt_id).with_for_update().first()
        if saved is not None:
            saved.status = "completed"
            saved.result_json = {"error": str(exc)[:1000]}
            saved.error = ""
            saved.updated_at = utcnow()
        db.commit()
        raise
    except Exception as exc:
        from services.execution_control import ExecutionCancelled
        if isinstance(exc, ExecutionCancelled):
            # A guard may reject a tool result after the external call has
            # completed. Keep only an outcome-unknown receipt, then let the
            # regular cancellation path stop the node without forwarding data.
            error = "执行权限已撤回；工具结果已丢弃，外部副作用状态需要人工核实。"
            try:
                _set_scene_node_outcome_unknown(db, context, receipt_id, error)
            except Exception:
                db.rollback()
            raise
        error = (
            f"工具「{name}」执行时遇到 {exc.__class__.__name__}，结果不明；副作用可能已经发生。"
            "为避免重复操作，本节点已停止自动重放，请人工检查后重新调用。"
        )
        try:
            _set_scene_node_outcome_unknown(db, context, receipt_id, error)
        except Exception:
            db.rollback()
        raise SceneToolOutcomeUnknown(error) from exc

    try:
        node = _scene_tool_lock(db, context)
        saved = db.query(SceneNodeToolReceipt).filter_by(id=receipt_id).with_for_update().first()
        if (node.status == "outcome_unknown" or saved is None
                or saved.status != "started"):
            db.rollback()
            raise SceneToolOutcomeUnknown(
                f"工具「{name}」执行后场景节点租约或收据已变化；副作用可能已发生，未自动重放。"
            )
        if name in ("call_mcp_tool", "list_mcp_tools"):
            # MCP output can contain arbitrary private remote data. Keep it only
            # in this live ChatService call; a process restart must never replay
            # an unredacted MCP result from the durable scene receipt.
            result_bytes = json.dumps(result, ensure_ascii=False, sort_keys=True,
                                      default=str, separators=(",", ":")).encode("utf-8")
            saved.status = "outcome_unknown"
            saved.result_json = {
                "result_sha256": hashlib.sha256(result_bytes).hexdigest(),
                "result_redacted": True,
            }
            saved.error = (
                "MCP 返回已提供给当前运行；原文未持久化。若进程中断，结果不可恢复且不会自动重放；"
                "外部副作用可能已经发生。"
            )
        else:
            saved.status = "completed"
            saved.result_json = json.loads(json.dumps(result, ensure_ascii=False, default=str))
            saved.error = ""
        saved.updated_at = utcnow()
        db.commit()
    except SceneToolOutcomeUnknown:
        raise
    except Exception as exc:
        db.rollback()
        raise SceneToolOutcomeUnknown(
            f"工具「{name}」已返回但结果收据未能持久化；副作用可能已经发生，未自动重放。"
        ) from exc
    return result


class AmbiguousSceneMention(ValueError):
    """An explicit scene mention did not identify exactly one visible scene."""


def prompt_catalog(catalog):
    """Text transports need signatures, not a second wire-format JSON Schema."""
    lines = ['参数格式：名称:类型，? 表示可选，| 表示可选值。']
    for tool in catalog:
        schema = tool.get('parameters') or {}
        required = schema.get('required', [])
        args = []
        for key, field in schema.get('properties', {}).items():
            kind = '|'.join(map(str, field.get('enum', []))) or field.get('type', 'any')
            args.append(f"{key}{'' if key in required else '?'}:{kind}")
        lines.append(f"{tool['name']}({','.join(args)}) [{tool.get('mode','')}] {tool.get('description','')}")
    return '\n'.join(lines)


def capabilities(user: dict) -> list[dict]:
    if not has_permission(user, "project:read"):
        return []
    result = [{"name": name, "description": description, "mode": "read"}
              for name, description in READ_TOOLS.items()]
    if has_permission(user, "project:write"):
        result.extend({"name": name, "description": description, "mode": "write"}
                      for name, description in WRITE_TOOLS.items())
    for item in result:
        item["parameters"] = {"type": "object", "properties": {
            key: {"type": kind} for key, kind in _INPUTS.get(item["name"], {}).items()}}
        item["parameters"]["required"] = _REQUIRED.get(item["name"], [])
        if "status" in item["parameters"]["properties"]:
            from models.collab import TASK_STATUSES
            item["parameters"]["properties"]["status"]["enum"] = (
                ['running', 'completed'] if item['name'] == 'set_project_status' else list(TASK_STATUSES))
        if "assignee_kind" in item["parameters"]["properties"]:
            item["parameters"]["properties"]["assignee_kind"]["enum"] = ["agent", "team", "member"]
    return result


def _id(arguments: dict, key: str) -> int:
    try:
        raw = arguments[key]
        if type(raw) is not int and not (isinstance(raw, str) and raw.isascii() and raw.isdigit()):
            raise ValueError("资源编号不是整数")
        value = int(raw)
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolDenied(f"{key} 必须是有效编号") from exc
    if value <= 0:
        raise ToolDenied(f"{key} 必须是有效编号")
    return value


def _request(user: dict, db: Session, *, headers: dict | None = None):
    workspace_user = None
    workspace_id = user.get("workspace_id")
    if workspace_id is not None:
        from services.workspaces import user_in_workspace
        workspace_user = user_in_workspace(db, user, workspace_id)
    return SimpleNamespace(state=SimpleNamespace(user=user, workspace_user=workspace_user),
                           client=None, headers=headers or {})


def resolve_scene_mention(content: str, user: dict, db: Session) -> OrchestrationInstance | None:
    """Resolve one exact @scene mention in caller-visible, unquoted user text.

    Mentions inside quoted prose or code are references, not dispatch requests.
    Only a single unambiguous scene name resolves; duplicate names fail closed.
    """
    if not isinstance(content, str) or not has_permission(user, "project:read"):
        return None

    from sqlalchemy import or_
    scenes = db.query(OrchestrationInstance).filter(or_(
        OrchestrationInstance.owner_id == user["id"],
        OrchestrationInstance.visibility == "public",
    )).all()
    if not scenes:
        return None

    # Mark only the text outside quotes and inline/fenced code as eligible for
    # dispatch. The scan is over the raw input for this send_message call, so a
    # scene name generated in a prior assistant reply can never trigger one.
    eligible = [False] * len(content)
    quote_end = None
    in_fence = False
    index = 0
    quote_pairs = {"\"": "\"", "'": "'", "“": "”", "‘": "’",
                   "「": "」", "『": "』", "《": "》", "`": "`"}
    while index < len(content):
        if quote_end is None and content.startswith("```", index):
            in_fence = not in_fence
            index += 3
            continue
        if in_fence:
            index += 1
            continue

        char = content[index]
        if quote_end is not None:
            if char == quote_end and (index == 0 or content[index - 1] != "\\"):
                quote_end = None
            index += 1
            continue
        if char in quote_pairs:
            # Do not treat the apostrophe in an ordinary contraction as a quote.
            if (char == "'" and index > 0 and index + 1 < len(content)
                    and content[index - 1].isalnum() and content[index + 1].isalnum()):
                eligible[index] = True
                index += 1
                continue
            quote_end = quote_pairs[char]
            index += 1
            continue
        eligible[index] = True
        index += 1

    scene_rows = sorted(
        ((scene.name, scene) for scene in scenes if scene.name),
        key=lambda row: len(row[0]), reverse=True,
    )
    mentions: list[tuple[int, OrchestrationInstance]] = []
    for position, char in enumerate(content):
        if char != "@" or not eligible[position]:
            continue
        line_start = content.rfind("\n", 0, position) + 1
        if content[line_start:position].lstrip().startswith(">"):
            continue  # Markdown block quotes are references, not dispatch requests.
        if position > 0 and (content[position - 1].isalnum() or content[position - 1] in "_@"):
            continue
        suffix = content[position + 1:]
        candidates = []
        for name, scene in scene_rows:
            if not suffix.startswith(name):
                continue
            following = suffix[len(name):]
            if following and (following[0].isalnum() or following[0] in "_@"):
                continue
            candidates.append((name, scene))
        if candidates:
            longest = len(candidates[0][0])
            candidates = [row for row in candidates if len(row[0]) == longest]
            if len({scene.id for _, scene in candidates}) != 1:
                raise AmbiguousSceneMention("场景提及对应多个可见场景，请使用唯一名称。")
            selected_name, selected_scene = candidates[0]
            if any(other.name == selected_name and other.id != selected_scene.id for other in scenes):
                raise AmbiguousSceneMention("场景提及对应多个可见场景，请使用唯一名称。")
            mentions.append((position, selected_scene))

    if not mentions:
        return None
    distinct_scene_ids = {scene.id for _, scene in mentions}
    if len(distinct_scene_ids) != 1:
        raise AmbiguousSceneMention("消息中包含多个可见场景，请一次指定一个场景。")
    scene_id = next(iter(distinct_scene_ids))
    return next(scene for _, scene in mentions if scene.id == scene_id)


def _validate_call(name: str, arguments: dict, user: dict) -> dict:
    definition = next((item for item in capabilities(user) if item["name"] == name), None)
    if definition is None:
        raise ToolDenied("当前用户没有此功能的使用权限")
    if not isinstance(arguments, dict):
        raise ToolDenied("工具参数必须是对象")
    from jsonschema import Draft202012Validator
    schema = {**definition["parameters"], "additionalProperties": False}
    error = next(Draft202012Validator(schema).iter_errors(arguments), None)
    if error:
        # Do not echo arbitrary argument values or connection credentials.
        field = ".".join(str(part) for part in error.path) or "arguments"
        raise ToolDenied(f"工具参数 {field} 不符合功能定义（{error.validator}）")
    return definition


def _check_delivery_delegation(db, name, arguments):
    if name not in ('create_task','assign_task','start_task','create_subtask_from_comment'):
        return
    from services.execution_control import current_task_run
    from services.delivery import enabled
    from models.collab import WorkItem, WorkItemRun
    from models.orchestration import SceneRun, SceneNodeRun, SceneNodeToolReceipt
    rid = current_task_run()
    if not rid:
        return
    run = db.query(WorkItemRun).filter_by(run_id=rid).first()
    item = db.get(WorkItem, run.work_item_id) if run else None
    if not item or not enabled(db, item, run):
        return
    root = db.query(WorkItemRun).filter(
        WorkItemRun.work_item_id == item.id, WorkItemRun.id <= run.id,
        ~WorkItemRun.run_id.startswith('recovery-'), ~WorkItemRun.run_id.startswith('budget-'),
        ~WorkItemRun.run_id.startswith('retry-access-')
    ).order_by(WorkItemRun.id.desc()).first()
    receipts = db.query(SceneRun.input_json, SceneNodeToolReceipt.result_json).join(
        SceneNodeRun, SceneNodeRun.scene_run_id == SceneRun.id).join(
        SceneNodeToolReceipt, SceneNodeToolReceipt.scene_node_run_id == SceneNodeRun.id).filter(
        SceneRun.project_id == item.project_id, SceneRun.workspace_id == item.workspace_id,
        SceneRun.caller_id == run.originator_id, SceneNodeToolReceipt.tool_name == 'start_task',
        SceneNodeToolReceipt.status == 'completed')
    if root and any(isinstance((data or {}).get('single_replacement'), dict)
                    and data['single_replacement'].get('task_id') == item.id
                    and ((result or {}).get('run') or {}).get('id') == root.id
                    for data, result in receipts):
        raise ToolDenied('替补执行者仅可执行原任务，不能再派发或改派。需要上游处理时以 blocked 返回具体缺项。')
    if name == 'create_task' and (arguments.get('project_id') is None
                                  or _id(arguments, 'project_id') != item.project_id):
        raise ToolDenied(f'自主交付派发必须明确传入原项目 project_id={item.project_id}，未创建任务')


def _execute_impl(name: str, arguments: dict, *, user: dict, agent: Agent, db: Session,
                  source_message_id: int | None = None) -> dict:
    """固定白名单调用；不接收任意 URL、SQL、代码或提权目标。"""
    _validate_call(name, arguments, user)
    _check_delivery_delegation(db, name, arguments)
    try:
        if name=='stop_task_run':
            from routes.tasks_api import stop_task_run
            return stop_task_run(_id(arguments,'task_id'),_id(arguments,'run_pk'),_request(user,db),db)
        if name=='update_task_execution_policy':
            from routes.tasks_api import update_task_execution_policy
            return update_task_execution_policy(_id(arguments,'task_id'),arguments['execution_policy'],_request(user,db),db)
        if name=='get_context_checkpoint':
            from services.context_compaction import read_checkpoint
            return read_checkpoint(db,user,**arguments)
        if name in ('begin_skill_execution','finish_skill_execution'):
            from services.skill_execution_budget import begin,finish
            try:
                return begin(db,user,agent,_id(arguments,'skill_id')) if name=='begin_skill_execution' else finish(db,user,arguments['invocation_id'])
            except ValueError as exc:
                raise ToolDenied(str(exc)) from exc
        if name == 'inspect_project_evidence':
            from services.project_evidence_inspection import inspect
            try:
                return inspect(db,user,agent,_id(arguments,'project_id'),**{k:v for k,v in arguments.items() if k!='project_id'})
            except ValueError as exc:
                raise ToolDenied(str(exc)) from exc
        if name == 'set_project_status':
            from services.project_collaboration import set_status
            try:
                return set_status(db, user, _id(arguments, 'project_id'), arguments.get('status'))
            except ValueError as exc:
                raise ToolDenied(str(exc)) from exc
        if name == 'search_project_memory':
            from services.project_memory_search import search
            try:
                return search(db, user, agent, _id(arguments, 'project_id'), arguments.get('query', ''), arguments.get('limit', 5))
            except ValueError as exc:
                raise ToolDenied(str(exc)) from exc
        if name == 'configure_project_collaboration':
            from services.project_collaboration import configure
            from services.observability import current_context
            context = current_context()
            group_id = arguments.get('group_id') or (context.group_id if context else None)
            if type(group_id) is not int or group_id <= 0:
                raise ToolDenied('没有原群上下文，请提供有权管理的group_id')
            try:
                return configure(db, user, project_id=_id(arguments, 'project_id'),
                    team_id=_id(arguments, 'team_id'), group_id=group_id, task_ids=arguments.get('task_ids', []))
            except ValueError as exc:
                raise ToolDenied(str(exc)) from exc
        if name == "record_team_evaluation":
            from services.team_activity import record_leader_evaluation
            try:
                return {"evaluation": record_leader_evaluation(db, user, agent,
                    arguments["outcome"], arguments["reason"])}
            except ValueError as exc:
                raise ToolDenied(str(exc)) from exc
        if name in ("list_mcp_tools", "call_mcp_tool"):
            from services.mcp_execution import servers, execute_mcp, McpDenied
            try:
                if name == "list_mcp_tools":
                    available = servers(db, agent, user)
                    selected = str(arguments.get("server") or "")
                    if selected:
                        if selected not in available:
                            raise McpDenied("MCP 未挂载或当前用户无权调用")
                        return {"servers": [execute_mcp(db, agent, user, selected)]}
                    return {"servers": [execute_mcp(db, agent, user, server)
                                         for server in available]}
                return execute_mcp(db, agent, user, str(arguments.get("server") or ""),
                                   str(arguments.get("name") or "") or None,
                                   arguments.get("arguments", {}),
                                   arguments.get("approval_id"))
            except McpDenied as exc:
                raise ToolDenied(str(exc)) from None
        if name == "list_projects":
            from routes.projects_api import _filter_visible
            rows = _filter_visible(db.query(Project), user).order_by(Project.updated_at.desc()).limit(30).all()
            return {"projects": [{"id": row.id, "name": row.name, "status": row.status} for row in rows]}
        if name == "get_project":
            from routes.projects_api import _filter_visible
            row = _filter_visible(db.query(Project).filter(Project.id == _id(arguments, "project_id")), user).first()
            if not row:
                raise ToolDenied("项目不存在或不可访问")
            return {"project": {"id": row.id, "name": row.name, "status": row.status,
                                "lead_kind": row.lead_kind, "lead_id": row.lead_id, "agent_id": row.agent_id,
                                "summary": (row.parsed_summary or row.requirement_raw or "")[:4000]}}
        if name == "list_tasks":
            from routes.tasks_api import _visible
            query = db.query(WorkItem).filter(
                WorkItem.archived_at.is_(None),
                WorkItem.workspace_id == user.get("workspace_id"),
            )
            if arguments.get("project_id") is not None:
                project_id = _id(arguments, "project_id")
                project = db.query(Project).filter(Project.id == project_id).first()
                from services.project_access import can_use_project
                if not project or not can_use_project(db, project, user):
                    raise ToolDenied("项目不存在或不可访问")
                query = query.filter(WorkItem.project_id == project_id)
            if arguments.get("status"):
                from models.collab import TASK_STATUSES
                if arguments["status"] not in TASK_STATUSES:
                    raise ToolDenied("任务状态无效")
                query = query.filter(WorkItem.status == arguments["status"])
            rows = query.order_by(WorkItem.updated_at.desc()).limit(100).all()
            visible = []
            for row in rows:
                try:
                    _visible(db, user, row.id)
                except HTTPException:
                    continue
                visible.append({"id": row.id, "title": row.title, "status": row.status,
                                "project_id": row.project_id, "parent_id": row.parent_id})
                if len(visible) >= 30:
                    break
            return {"tasks": visible}
        if name == "get_task":
            from routes.tasks_api import _visible
            row = _visible(db, user, _id(arguments, "task_id"))
            from models.collab import WorkItemRun
            latest = db.query(WorkItemRun).filter_by(work_item_id=row.id).order_by(WorkItemRun.id.desc()).first()
            result = {"task": row.to_dict(), "latest_run": ({
                "id": latest.id, "run_id": latest.run_id, "agent_id": latest.agent_id,
                "status": latest.status, "summary": (latest.summary or '')[:3000],
            } if latest else None)}
            from models.task_execution_policy import TaskExecutionPolicy
            policy = db.get(TaskExecutionPolicy, row.id)
            result['execution_policy'] = {'dependencies':policy.dependencies_json if policy else [],
                                          'effects':policy.effects_json if policy else []}
            from models.collab import WorkItemComment
            result['recent_comments'] = [{'id': comment.id, 'task_id': row.id,
                'source_run_id': comment.source_run_id, 'author_kind': comment.author_kind,
                'author_id': comment.author_id, 'body': comment.body[:800]}
                for comment in db.query(WorkItemComment).filter_by(work_item_id=row.id, deleted_at=None)
                    .order_by(WorkItemComment.id.desc()).limit(5)]
            feedback = _queue_feedback(db, latest)
            if feedback:
                result['queue_state'] = feedback
            return result
        if name == "get_comment_source_context":
            from routes.tasks_api import preview_comment_subtask
            source = preview_comment_subtask(
                _id(arguments, "task_id"), _id(arguments, "comment_id"),
                _request(user, db), db,
            )
            if len(json.dumps(source, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > 16_000:
                raise ToolDenied("评论来源预览超过 Agent 工具上下文预算；请拆分来源内容或人工创建子任务")
            return {"source_context": source}
        if name == "list_agents":
            from routes.agents_api import _filter_visible
            query = _filter_visible(db.query(Agent), user)
            rows = query.order_by(Agent.updated_at.desc()).limit(30).all()
            return {"agents": [{"id": row.id, "name": row.name, "status": row.status,
                                "description": (row.description or "")[:1000],
                                "role_def": (row.role_def or "")[:1000],
                                "runtime": row.runtime,
                                "task_execution": ('bound_executor' if row.owner_id == user['id']
                                    and row.runtime in ('codex', 'dsh')
                                    and (row.runtime_registry_id or row.runtime_profile_id) else 'chat_only'),
                                "execution_note": ('已配置任务执行器，实际接单仍校验在线状态与权限' if
                                    row.owner_id == user['id'] and row.runtime in ('codex', 'dsh')
                                    and (row.runtime_registry_id or row.runtime_profile_id) else
                                    '仅对话推理；只读分析/评审可用create_task execute=true按现有授权发起，实际运行仍校验推理通道；需要写文件、构建或部署时委派给已绑定执行器的成员')}
                               for row in rows]}
        if name == "list_teams":
            rows = team_service.list_for_user(db, user)[:30]
            return {"teams": [{"id": row["id"], "name": row["name"], "status": row["status"]} for row in rows]}
        if name == "list_tools":
            rows = tool_service.list_tools(db, user)[:30]
            return {"tools": [{"id": row.id, "name": row.name, "type": row.type,
                               "description": row.description[:300]} for row in rows]}
        if name == "list_knowledge":
            query_text = arguments.get('query', '')
            if not isinstance(query_text, str) or len(query_text) > 200:
                raise ToolDenied('资料检索query最长200字')
            query = db.query(KnowledgeSource).filter(KnowledgeSource.agent_id == agent.id,
                                                      KnowledgeSource.enabled.is_(True))
            if not is_admin(user):
                query = query.filter(KnowledgeSource.owner_id == user["id"])
            rows = query.order_by(KnowledgeSource.updated_at.desc()).limit(30).all()
            from services.agent_execution_context import memory_knowledge_context
            from services.execution_control import current_task_run
            from models.collab import WorkItemRun
            active = db.query(WorkItemRun).filter_by(run_id=current_task_run()).first() if current_task_run() else None
            task = db.get(WorkItem, active.work_item_id) if active else None
            project_id = task.project_id if task else None
            if arguments.get('project_id') is not None:
                project_id = _id(arguments, 'project_id')
                from services.project_access import can_use_project
                project = db.query(Project).filter_by(id=project_id, workspace_id=user.get('workspace_id')).first()
                if not project or not can_use_project(db, project, user):
                    raise ToolDenied('项目资料不可访问')
            if project_id is None:
                from services.observability import current_context
                context = current_context()
                if context and context.group_id:
                    from models.conversation import Conversation
                    group = db.query(Conversation).filter_by(id=context.group_id, kind='group',
                        workspace_id=user.get('workspace_id'), archived_at=None).first()
                    project_id = group.project_id if group else None
            sources, memories = [], []
            context = memory_knowledge_context(db, agent, user['id'], query_text, actor=user,
                source_manifest=memories, memory_source_manifest=sources,
                active_project_id=project_id, compact_project=True)
            response = {"sources": [{"id": row.id, "name": row.name, "description": row.description[:300]}
                                for row in rows], "retrieved_context": context,
                    "source_manifest": sources, "governed_memory_sources": memories,
                    'retrieval_policy':'项目资料每次最多2个片段，且全文与来源共用大小上限；已知文件可用单个相对路径作query。未返回的文件不代表未索引；记忆模型抽取日配额不限制静态文件查询。'}
            # Executor responses have a 20KB UTF-8 bound. Chinese context and
            # provenance must share that budget, rather than being discarded.
            response['context_truncated'] = False
            while len(json.dumps(response, ensure_ascii=False).encode('utf-8')) > 18500:
                response['context_truncated'] = True
                value = response['retrieved_context']
                if len(value) > 500:
                    response['retrieved_context'] = value[:max(500, len(value)//2)]
                elif len(response['sources']) > 1:
                    response['sources'].pop()
                elif len(response['governed_memory_sources']) > 1:
                    response['governed_memory_sources'].pop()
                elif len(response['source_manifest']) > 1:
                    response['source_manifest'].pop()
                else:
                    break
            if response['context_truncated']:
                response['retrieval_note'] = '仅返回受大小限制的正文摘录；来源清单用于核对，不代表已完整阅读原文。请用更具体query继续检索。'
            return response
        if name == "list_scenes":
            from sqlalchemy import or_
            rows = db.query(OrchestrationInstance).filter(or_(
                OrchestrationInstance.owner_id == user["id"],
                OrchestrationInstance.visibility == "public",
            )).order_by(OrchestrationInstance.updated_at.desc()).limit(30).all()
            return {"scenes": [{"id": row.id, "name": row.name, "visibility": row.visibility} for row in rows]}
        if name == "read_skill_file":
            from services.agent_execution_context import mounted_skills
            skill_id = _id(arguments, "skill_id")
            skill = next((row for row in mounted_skills(db, agent.id, user["id"])
                          if row.id == skill_id), None)
            if skill is None:
                raise ToolDenied("技能未挂载或当前用户无权读取")
            path = str(arguments.get("path") or "SKILL.md")
            if path == "SKILL.md" and skill.content_md:
                return {"path": path, "content": skill.content_md}
            for file in skill.files_json or []:
                if file.get("path") == path:
                    return {"path": path, "content": file.get("content", "")}
            raise ToolDenied("技能文件不存在")
        if name == "invoke_scene":
            from services.orchestration_executor import SceneExecutionError, execute_scene
            scene = db.query(OrchestrationInstance).filter(
                OrchestrationInstance.id == _id(arguments, "scene_id")
            ).first()
            if scene is None or (scene.owner_id != user["id"] and scene.visibility != "public"):
                raise ToolDenied("场景不存在或不可访问")
            try:
                return execute_scene(db, scene, user["id"], arguments.get("input", {}),
                                     trigger_source="agent_tool",
                                     source_message_id=source_message_id)
            except SceneExecutionError as exc:
                raise ToolDenied(str(exc)) from exc
        if name == "create_project":
            from routes.projects_api import api_create_project
            project_name = str(arguments.get("name") or "").strip()
            if not project_name or len(project_name) > 128:
                raise ToolDenied("项目名称不能为空且不能超过 128 字")
            payload = {"name": project_name,
                "requirement_raw": str(arguments.get("requirement_raw") or "")[:10000]}
            if arguments.get('local_workspace') is True:
                from services.local_project_runtime import allocate_workspace
                payload['code_resource'] = allocate_workspace(db, user, agent)
            result = api_create_project(payload, _request(user, db), db)
            response = {"project": {"id": result["id"], "name": result["name"]}}
            if arguments.get('local_workspace') is True:
                from services.local_project_runtime import project_info, execution_contract
                info = project_info(db, user, result['id'])
                response.update(workspace=info, execution_contract=execution_contract(info))
            return response
        if name == 'project_runtime':
            from services import local_project_runtime as local
            project_id = _id(arguments, 'project_id')
            info = local.project_info(db, user, project_id)
            action = arguments.get('action')
            if action == 'info':
                return {'workspace': info, 'execution_contract': local.execution_contract(info)}
            if action == 'start':
                return local.start(info, arguments.get('backend_module') or 'backend.main:app')
            if action == 'repair_permissions':
                return local.repair_permissions(info)
            if action == 'stop':
                local.stop(project_id)
                return local.public_status(project_id)
            if action == 'status':
                return local.public_status(project_id)
            if action == 'probe':
                return local.probe(info)
            raise ToolDenied('不支持的项目托管动作')
        if name == "create_agent":
            from routes.agents_api import api_create_agent
            agent_name = str(arguments.get("name") or "").strip()
            prompt = str(arguments.get("system_prompt") or "").strip()
            if not agent_name or len(agent_name) > 128 or not prompt or len(prompt) > 12000:
                raise ToolDenied("Agent 名称或系统提示词无效")
            if not agent.runtime:
                raise ToolDenied("当前 Agent 未配置可复用的运行时")
            result = api_create_agent({"name": agent_name,
                "description": str(arguments.get("description") or "")[:1000],
                "system_prompt": prompt,
                "role_def": str(arguments.get("role_def") or "")[:4000],
                "sop": str(arguments.get("sop") or "")[:4000],
                "runtime": agent.runtime, "model_name": agent.model_name,
                "runtime_registry_id": agent.runtime_registry_id,
                "runtime_profile_id": agent.runtime_profile_id},
                _request(user, db), db)
            return {"agent": {"id": result["id"], "name": result["name"],
                              "visibility": result["visibility"]}}
        if name == "create_task":
            from routes.tasks_api import create_task
            title = str(arguments.get("title") or "").strip()
            if not title or len(title) > 255:
                raise ToolDenied("任务标题不能为空且不能超过 255 字")
            payload = {"title": title, "description": str(arguments.get("description") or "")[:10000]}
            if arguments.get("project_id") is not None:
                payload["project_id"] = _id(arguments, "project_id")
                project = db.get(Project, payload['project_id'])
                if project and project.owner_id == user['id'] and project.lead_kind == 'team' and project.lead_id:
                    payload['team_id'] = project.lead_id
            if arguments.get('execution_policy') is not None:
                payload['execution_policy'] = arguments['execution_policy']
            kind = arguments.get("assignee_kind")
            target = arguments.get("assignee_id")
            if bool(kind) != bool(target):
                raise ToolDenied("负责人类型和编号必须同时提供")
            if kind:
                payload.update(assignee_kind=kind, assignee_id=str(target))
            if arguments.get("execute") is True:
                if not kind:
                    raise ToolDenied("立即执行必须指定负责人；请先查询有权调用的 Agent 或团队")
                payload.update(status="todo", triage_state="triaged")
            result = create_task(payload, _request(user, db), BackgroundTasks(), db)
            return {"task": result["task"], "run": result.get("run")}
        if name == "create_subtask_from_comment":
            from routes.tasks_api import create_comment_subtask
            from services.execution_control import current_task_run
            task_run_id = current_task_run()
            if not ((type(source_message_id) is int and source_message_id > 0)
                    or (isinstance(task_run_id, str) and task_run_id)):
                raise ToolDenied("评论来源子任务必须由持久化对话消息或任务运行发起")
            title = str(arguments.get("title") or "").strip()
            if not title or len(title) > 255:
                raise ToolDenied("子任务标题不能为空且不能超过 255 字")
            description = arguments.get("description", "")
            if not isinstance(description, str) or len(description) > 10000:
                raise ToolDenied("子任务说明必须是 10000 字以内的字符串")
            task_id = _id(arguments, "task_id")
            comment_id = _id(arguments, "comment_id")
            capture_token = arguments.get("capture_token")
            if not isinstance(capture_token, str) or not capture_token:
                raise ToolDenied("必须提供评论来源预览返回的 capture_token")
            task_run_scope_id = task_run_id if isinstance(task_run_id, str) else None
            if task_run_scope_id:
                from models.collab import WorkItemRun
                source_run = db.query(WorkItemRun).filter_by(run_id=task_run_scope_id).first()
                if source_run is not None:
                    task_run_scope_id = source_run.action_scope_id or source_run.run_id
            # A chat message or durable task run can be retried after the child
            # insert commits but before its tool receipt is saved. Explicit retries
            # share the original run's action scope, so an uncertain result cannot
            # create another child. Bind the key to the actor, Agent, exact source
            # token and task draft as well.
            canonical = json.dumps({
                "user_id": user["id"], "agent_id": agent.id,
                "source_message_id": source_message_id,
                "task_run_id": task_run_scope_id,
                "task_id": task_id,
                "comment_id": comment_id, "capture_token": capture_token,
                "title": title, "description": description,
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            idempotency_key = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            try:
                result = create_comment_subtask(
                    task_id, comment_id,
                    {"capture_token": capture_token, "title": title, "description": description},
                    _request(user, db, headers={"Idempotency-Key": idempotency_key}), db,
                )
            except HTTPException as exc:
                raise ToolDenied(str(exc.detail)) from exc
            return {"task": result["task"],
                    "source_context": result["source_context"],
                    "idempotent_replay": bool(result.get("idempotent_replay"))}
        if name == 'start_task':
            from routes.tasks_api import (_visible, _require_task_manager, assign_task,
                                          triage_task, change_task_status)
            task_id = _id(arguments, 'task_id')
            item = _visible(db, user, task_id)
            _require_task_manager(db, user, item)
            if item.archived_at is not None or item.status in ('done', 'cancelled'):
                raise ToolDenied('已结束或归档的任务不能直接启动')
            kind = arguments.get('assignee_kind') or item.assignee_kind
            target = arguments.get('assignee_id') or item.assignee_id
            if not kind or not target or kind == 'member':
                raise ToolDenied('启动任务需要可运行的Agent或团队负责人，请先指定负责人')
            req = _request(user, db)
            result = assign_task(task_id, {'assignee_kind': kind, 'assignee_id': str(target),
                'start': False}, req, BackgroundTasks(), db)
            if result.get('run'):
                return result
            from services.collab_service import task_status_allows_dispatch
            if not task_status_allows_dispatch(db, item.workspace_id, item.status):
                result = change_task_status(task_id, {'status': 'todo'}, req, BackgroundTasks(), db)
                if result.get('run'):
                    return result
            if item.triage_state != 'triaged':
                result = triage_task(task_id, {'triage_state': 'triaged'}, req, BackgroundTasks(), db)
                if result.get('run'):
                    return result
            return assign_task(task_id, {'assignee_kind': kind, 'assignee_id': str(target),
                'start': True}, req, BackgroundTasks(), db)
        if name == "assign_task":
            from routes.tasks_api import assign_task
            payload = {"assignee_kind": str(arguments.get("assignee_kind") or ""),
                       "assignee_id": str(arguments.get("assignee_id") or "")}
            if "start" in arguments:
                payload["start"] = arguments["start"]
            return assign_task(_id(arguments, "task_id"), payload,
                               _request(user, db), BackgroundTasks(), db)
        if name == "set_task_status":
            from routes.tasks_api import change_task_status
            payload = {"status": str(arguments.get("status") or "")}
            if 'evidence' in arguments:
                payload['evidence'] = arguments['evidence']
            result = change_task_status(_id(arguments, "task_id"),
                payload, _request(user, db), BackgroundTasks(), db)
            return {"task": result["task"], "warnings": result.get("warnings", [])}
        if name == "comment_task":
            from routes.tasks_api import _visible
            body = str(arguments.get("body") or "").strip()
            if not body or len(body) > 10000:
                raise ToolDenied("评论不能为空且不能超过 10000 字")
            item = _visible(db, user, _id(arguments, "task_id"))
            if item.team_id and str(item.team_id).isdigit():
                from models.teams import Team
                team = db.query(Team).filter(Team.id == int(item.team_id)).first()
                if team and team.status == "archived":
                    raise ToolDenied("团队已归档：历史可读但不能追加评论")
            from services import collab_service
            source_run_id = (f"agent-tool-comment-{source_message_id}-{agent.id}-{item.id}"
                             if type(source_message_id) is int and source_message_id > 0 else None)
            comment = collab_service.add_comment(
                db, item, str(agent.id), body, author_kind="agent",
                originator_id=str(user["id"]), source_run_id=source_run_id,
            )["comment"]
            collab_service.queue_team_leader_after_agent_comment(
                db, item, agent.id, comment, str(user["id"]),
            )
            return {"comment": comment}
    except (ValueError, OSError) as exc:
        if name in ('create_project', 'project_runtime'):
            raise ToolDenied(str(exc)[:500]) from exc
        raise
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            raise ToolDenied("资源不存在或当前用户无权操作") from exc
        raise ToolDenied(str(exc.detail)) from exc
    raise ToolDenied("未知工具")


def execute(name: str, arguments: dict, *, user: dict, agent: Agent, db: Session,
            source_message_id: int | None = None) -> dict:
    """Fence run writes against no_action and persist an attempt before side effects."""
    workspace_id = user.get("workspace_id")
    if workspace_id is not None:
        from services.workspaces import user_in_workspace
        try:
            user = user_in_workspace(db, user, workspace_id)
        except HTTPException as exc:
            raise ToolDenied("工作区不存在或当前用户无权访问") from exc
    definition = _validate_call(name, arguments, user)
    from services.execution_control import current_task_run
    run_id = current_task_run()
    is_run_action = bool(run_id and name in {*WRITE_TOOLS, "invoke_scene", "call_mcp_tool"}
                         and name != "record_team_evaluation")
    if not is_run_action:
        return _execute_scene_node_tool(
            name, arguments, user=user, agent=agent, db=db,
            source_message_id=source_message_id, implementation=_execute_impl,
        )

    from models.collab import WorkItemActionReceipt, WorkItemRun
    from services.team_activity import has_no_action_evaluation, serialize_run_actions

    with serialize_run_actions(run_id):
        current_run = db.query(WorkItemRun).filter_by(run_id=run_id).first()
        if current_run and has_no_action_evaluation(db, current_run):
            raise ToolDenied("当前运行已记录无需行动，不能再执行写操作")

        receipt = None
        if current_run:
            receipt = WorkItemActionReceipt(
                action_key=f"{run_id}:{uuid4().hex}",
                work_item_id=current_run.work_item_id,
                agent_id=agent.id,
                action_type="tool_attempt",
                result_ref=name,
            )
            db.add(receipt)
            # Commit the fail-closed marker before calling any route/MCP/scene,
            # several of which commit their own work as part of execution.
            db.commit()
            db.refresh(receipt)

        result = _execute_scene_node_tool(
            name, arguments, user=user, agent=agent, db=db,
            source_message_id=source_message_id, implementation=_execute_impl,
        )
        if receipt is not None:
            receipt.action_type = "approval_pending" if (
                isinstance(result, dict) and result.get("approval_required") is True
            ) else name
            if isinstance(result, dict):
                ref = result.get("id") or result.get("approval_id")
                if ref is None:
                    for key in ("project", "task", "agent", "comment", "evaluation"):
                        value = result.get(key)
                        if isinstance(value, dict) and value.get("id") is not None:
                            ref = value["id"]
                            break
                if ref is not None:
                    receipt.result_ref = str(ref)[:80]
            db.commit()
        return result
