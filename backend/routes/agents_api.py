"""Agent API 路由 — CRUD + 执行."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from database import get_db
from models.agent import Agent
from services.audit_service import log_audit
from services.agent_channel import CLI_RUNTIMES, checked_provider, provider_for_runtime
from services.agent_trigger import AgentRunError, trigger_agent_run
from models.orchestration import OrchestrationInstance
from models.agent import SUPPORTED_RUNTIMES

router = APIRouter(prefix="/api/agents", tags=["agents"])


def _checked_provider(runtime: str, explicit) -> str:
    """provider 推导/校验的唯一实现在 `services/agent_channel.py`（导入脚本共用同一口径）。"""
    try:
        return checked_provider(runtime, explicit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _user(request: Request) -> dict:
    # P0-1：身份只由中间件注入（cookie > Bearer > debug 三重 opt-in）；缺省即 401
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _filter_owner(q, user: dict):
    if user.get("role") != "admin":
        q = q.filter(Agent.owner_id == user["id"])
    return q


def _parse_scene_id(value) -> int | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="scene_id 必须是有效场景编号")


@router.get("")
def api_list_agents(status: str | None = None, domain_id: int | None = None, capability: str | None = None, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_owner(db.query(Agent), _user(request))
    if status:
        q = q.filter(Agent.status == status)
    if domain_id is not None:
        if domain_id == 0:
            # domain_id=0 表示查询无域 Agent（domain_id IS NULL）
            q = q.filter(Agent.domain_id.is_(None))
        else:
            q = q.filter(Agent.domain_id == domain_id)
    if capability:
        # 过滤 capability: 匹配 model_config_json 中的 capabilities 数组
        q = q.filter(Agent.model_config_json.contains(f'"{capability}"'))
    agents = q.order_by(Agent.updated_at.desc()).all()
    return {"agents": [a.to_dict() for a in agents], "total": len(agents)}


@router.post("")
def api_create_agent(payload: dict, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    # 验证 runtime（D8：必填，不再默认 langgraph——§6.28 已清除运行时旧宇宙）
    runtime = str(payload.get("runtime") or "").strip()
    if not runtime:
        raise HTTPException(status_code=400,
                            detail="runtime 必填（取值来自运行时发现注册表 /api/runtimes）")
    if runtime not in SUPPORTED_RUNTIMES:
        raise HTTPException(status_code=400, detail=f"不支持的 runtime: '{runtime}'。支持: {sorted(SUPPORTED_RUNTIMES)}")
    # provider 不再由表单提交：按运行时推导（显式传入仍校验）。凭据不再收（api_key 字段已裁撤）。
    model_provider = _checked_provider(runtime, payload.get("model_provider"))
    scene_id = _parse_scene_id(payload.get("scene_id"))
    if scene_id:
        scene = db.query(OrchestrationInstance).filter(
            OrchestrationInstance.id == scene_id, OrchestrationInstance.owner_id == user["id"]
        ).first()
        if scene is None:
            raise HTTPException(status_code=400, detail="绑定场景不存在或不属于当前工作区")
    agent = Agent(owner_id=user["id"], name=payload["name"], description=payload.get("description", ""), runtime=runtime, model_provider=model_provider, model_name=payload.get("model_name", ""), model_config_json=payload.get("model_config_json", {}), api_key_encrypted="", workflow_id=payload.get("workflow_id"), token_soft_limit=payload.get("token_soft_limit", 800000), token_hard_limit=payload.get("token_hard_limit", 1000000), domain_id=payload.get("domain_id"),
                  scene_id=scene_id,
                  # T-05：人设三件落库（此前只收不存）
                  system_prompt=payload.get("system_prompt"), role_def=payload.get("role_def"), sop=payload.get("sop"),
                  # v23（multica 迁移）：展示与配置块
                  avatar_url=payload.get("avatar_url"),
                  custom_env=payload.get("custom_env"),
                  custom_args=payload.get("custom_args"),
                  mcp_config=payload.get("mcp_config"),
                  thinking_level=payload.get("thinking_level"),
                  service_tier=payload.get("service_tier"),
                  composio_toolkit_allowlist=payload.get("composio_toolkit_allowlist"))
    db.add(agent)
    db.commit()
    db.refresh(agent)
    log_audit(user["id"], user.get("name", user["id"]), "agent.create", agent.name, "agent", "created", request.client.host if request.client else "127.0.0.1")
    return agent.to_dict()


@router.get("/{agent_id}")
def api_get_agent(agent_id: int, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), _user(request))
    a = q.first()
    if not a:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    d = a.to_dict()
    if a.workflow_id:
        from models.workflow import Workflow
        wf = db.query(Workflow).filter(Workflow.id == a.workflow_id).first()
        if wf:
            d["workflow_summary"] = {"name": wf.name, "node_count": len((wf.spec_json or {}).get("nodes", [])), "status": wf.status}
    return d


@router.put("/{agent_id}")
def api_update_agent(agent_id: int, payload: dict, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    q = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user)
    a = q.first()
    if not a:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    # T-05：人设三件也是可编辑字段（以前漏在这里 → 编辑后不落库）
    runtime_changed = "runtime" in payload
    if "scene_id" in payload:
        scene_id = _parse_scene_id(payload.get("scene_id"))
        if scene_id:
            scene = db.query(OrchestrationInstance).filter(
                OrchestrationInstance.id == scene_id, OrchestrationInstance.owner_id == user["id"]
            ).first()
            if scene is None:
                raise HTTPException(status_code=400, detail="绑定场景不存在或不属于当前工作区")
        a.scene_id = scene_id
    for f in ("name", "description", "model_name", "model_config_json",
              "system_prompt", "role_def", "sop",
              "workflow_id", "token_soft_limit", "token_hard_limit", "domain_id",
              # v23（multica 迁移）：展示与配置块也可编辑
              "avatar_url", "custom_env", "custom_args", "mcp_config",
              "thinking_level", "service_tier", "composio_toolkit_allowlist"):
        if f in payload:
            setattr(a, f, payload[f])
    if runtime_changed:
        if payload["runtime"] not in SUPPORTED_RUNTIMES:
            raise HTTPException(status_code=400, detail=f"不支持的 runtime: '{payload['runtime']}'。支持: {sorted(SUPPORTED_RUNTIMES)}")
        a.runtime = payload["runtime"]
    # provider：显式给就校验；否则**仅在运行时变了时**跟随新运行时推导。
    # 不无条件改写旧行——一次改名顺手把存量 Agent 的模型通道换掉，是静默换通道。
    if "model_provider" in payload:
        a.model_provider = _checked_provider(a.runtime, payload["model_provider"])
    elif runtime_changed:
        a.model_provider = provider_for_runtime(a.runtime)
    db.commit()
    db.refresh(a)
    log_audit(user["id"], user.get("name", user["id"]), "agent.update", a.name, "agent", "updated", request.client.host if request.client else "127.0.0.1")
    return a.to_dict()


@router.delete("/{agent_id}")
def api_delete_agent(agent_id: int, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    q = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user)
    a = q.first()
    if not a:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    if a.status == "running":
        raise HTTPException(status_code=400, detail="运行中 Agent 不可删除")
    # Teams/Squads deliberately use RESTRICT for their leaders; report the
    # relationship as a user-facing conflict instead of leaking a DB 500.
    from models.teams import Squad, Team
    team = db.query(Team).filter(Team.leader_agent_id == agent_id).first()
    if team:
        raise HTTPException(status_code=409, detail=f"该 Agent 是团队「{team.name}」的负责人，请先更换团队负责人")
    squad = db.query(Squad).filter(Squad.leader_agent_id == agent_id).first()
    if squad:
        raise HTTPException(status_code=409, detail=f"该 Agent 是小队「{squad.name}」的 Leader，请先更换小队 Leader")
    for scene in db.query(OrchestrationInstance).filter(OrchestrationInstance.owner_id == a.owner_id).all():
        scene_agent_ids = scene.agent_ids if isinstance(scene.agent_ids, list) else []
        if str(agent_id) in {str(value) for value in scene_agent_ids}:
            raise HTTPException(status_code=409, detail=f"该 Agent 仍在场景「{scene.name}」中使用，请先从场景移除后再删除")

    agent_name = a.name  # Cache before commit; committed deletes detach/expire the ORM instance.
    # Clean owned configuration and conversation rows explicitly. Several deployed
    # databases predate ON DELETE CASCADE on these foreign keys.
    from models.agent_memory import AgentMemory
    from models.agent_probe import AgentProbe
    from models.agent_probe_latest import AgentProbeLatest
    from models.agent_tool import AgentTool
    from models.channel_config import ChannelConfig
    from models.conversation import Conversation
    from models.knowledge_source import KnowledgeSource
    from models.knowledge_tag import KnowledgeSourceTag
    from models.message import Message
    from models.project import Project
    from models.rsi import Memory as RsiMemory
    from models.scheduler_queue import SchedulerQueue
    from models.scheduled_task import ScheduledTask
    from models.teams import SquadMember, TeamAgentMember
    try:
        conversation_ids = [row[0] for row in db.query(Conversation.id).filter(Conversation.agent_id == agent_id).all()]
        if conversation_ids:
            db.query(RsiMemory).filter(RsiMemory.source_conversation_id.in_(conversation_ids)).update(
                {RsiMemory.source_conversation_id: None}, synchronize_session=False
            )
            db.query(Message).filter(Message.conversation_id.in_(conversation_ids)).delete(synchronize_session=False)
            db.query(Conversation).filter(Conversation.id.in_(conversation_ids)).delete(synchronize_session=False)

        source_ids = select(KnowledgeSource.id).where(KnowledgeSource.agent_id == agent_id)
        db.query(KnowledgeSourceTag).filter(KnowledgeSourceTag.source_id.in_(source_ids)).delete(synchronize_session=False)
        db.query(KnowledgeSource).filter(KnowledgeSource.agent_id == agent_id).delete(synchronize_session=False)
        db.query(AgentMemory).filter(AgentMemory.agent_id == agent_id).delete(synchronize_session=False)
        db.query(ChannelConfig).filter(ChannelConfig.agent_id == agent_id).delete(synchronize_session=False)
        db.query(AgentProbeLatest).filter(AgentProbeLatest.agent_id == agent_id).delete(synchronize_session=False)
        db.query(AgentProbe).filter(AgentProbe.agent_id == agent_id).delete(synchronize_session=False)
        db.query(AgentTool).filter(AgentTool.agent_id == agent_id).delete(synchronize_session=False)
        db.query(ScheduledTask).filter(ScheduledTask.agent_id == agent_id).delete(synchronize_session=False)
        db.query(SquadMember).filter(
            SquadMember.member_kind == "agent", SquadMember.member_id == str(agent_id)
        ).delete(synchronize_session=False)
        db.query(TeamAgentMember).filter(TeamAgentMember.agent_id == agent_id).delete(synchronize_session=False)

        # Projects remain valid without a default Agent; keep queue rows as
        # history but clear their deleted runtime reference.
        db.query(Project).filter(Project.agent_id == agent_id).update(
            {Project.agent_id: None}, synchronize_session=False
        )
        db.query(Project).filter(
            Project.lead_kind == "agent", Project.lead_id == str(agent_id)
        ).update({Project.lead_kind: None, Project.lead_id: None}, synchronize_session=False)
        db.query(SchedulerQueue).filter(SchedulerQueue.agent_id == agent_id).update(
            {SchedulerQueue.agent_id: None}, synchronize_session=False
        )
        db.delete(a)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该 Agent 仍被其他关联数据引用，暂时无法删除；请先解除关联") from exc
    log_audit(user["id"], user.get("name", user["id"]), "agent.delete", agent_name, "agent", "deleted", request.client.host if request.client else "127.0.0.1")
    return {"status": "deleted"}


@router.post("/{agent_id}/run")
def api_run_agent(agent_id: int, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        result = trigger_agent_run(
            agent_id, user["id"], is_admin=(user.get("role") == "admin"), db=db,
        )
    except AgentRunError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if result is None:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    log_audit(user["id"], user.get("name", user["id"]), "agent.run", result["agent_name"], "agent", "started",
              request.client.host if request.client else "127.0.0.1")
    return result


@router.post("/{agent_id}/invoke-scene")
def api_agent_invoke_scene(agent_id: int, payload: dict, request: Request = None,
                           db: Session = Depends(get_db)):
    """Invoke the optional Scene bound to this Agent and return its END output."""
    from services.orchestration_executor import SceneExecutionError, execute_scene
    user = _user(request)
    agent = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    if agent.owner_id != user["id"]:
        raise HTTPException(status_code=403, detail="只能以自己的工作区权限调用 Agent 场景")
    if not agent.scene_id:
        raise HTTPException(status_code=400, detail="该 Agent 尚未绑定场景")
    scene = db.query(OrchestrationInstance).filter(
        OrchestrationInstance.id == agent.scene_id,
        OrchestrationInstance.owner_id == agent.owner_id,
    ).first()
    if scene is None:
        raise HTTPException(status_code=404, detail="绑定场景不存在")
    try:
        return {"ok": True, **execute_scene(db, scene, user["id"], payload.get("input", {}))}
    except SceneExecutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{agent_id}/stop")
def api_stop_agent(agent_id: int, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    q = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user)
    a = q.first()
    if not a:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    a.status = "standby"
    db.commit()

    # ── A3: 自动写入决策记忆 ──
    import json as _json
    from datetime import datetime
    from models.agent_memory import AgentMemory
    memory = AgentMemory(
        agent_id=a.id,
        owner_id=user["id"],
        domain_id=a.domain_id,
        channel="web",
        key=f"decision_{a.id}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}",
        value=_json.dumps({
            "action": "agent_stopped",
            "agent_name": a.name,
            "tokens_used": a.total_tokens_used,
            "timestamp": datetime.utcnow().isoformat(),
        }),
        memory_type="decision",
        priority=7,
    )
    db.add(memory)
    db.commit()

    log_audit(user["id"], user.get("name", user["id"]), "agent.stop", a.name, "agent", "stopped", request.client.host if request.client else "127.0.0.1")
    return {"status": "stopped"}


# ═══════════════════════════════════════════
# 定时任务 CRUD
# ═══════════════════════════════════════════

@router.get("/{agent_id}/scheduled-tasks")
def api_list_scheduled_tasks(agent_id: int, request: Request = None, db: Session = Depends(get_db)):
    """获取 Agent 的所有定时任务."""
    from models.scheduled_task import ScheduledTask
    user = _user(request)
    tasks = db.query(ScheduledTask).filter(
        ScheduledTask.agent_id == agent_id,
        ScheduledTask.owner_id == user["id"],
    ).order_by(ScheduledTask.created_at.desc()).all()
    return [t.to_dict() for t in tasks]


@router.post("/{agent_id}/scheduled-tasks")
def api_create_scheduled_task(agent_id: int, payload: dict, request: Request = None, db: Session = Depends(get_db)):
    """为 Agent 创建定时任务."""
    from models.scheduled_task import ScheduledTask
    import datetime as dt
    user = _user(request)
    task = ScheduledTask(
        agent_id=agent_id,
        name=payload.get("name", ""),
        cron_expr=payload.get("cron_expr", ""),
        capability=payload.get("capability", ""),
        enabled=payload.get("enabled", True),
        owner_id=user["id"],
        last_run=None,
        created_at=dt.datetime.utcnow(),
        updated_at=dt.datetime.utcnow(),
    )
    if not task.cron_expr:
        raise HTTPException(status_code=400, detail="cron_expr 不能为空")
    if not task.capability:
        raise HTTPException(status_code=400, detail="capability 不能为空")
    db.add(task)
    db.commit()
    db.refresh(task)
    log_audit(user["id"], user.get("name", user["id"]), "scheduled_task.create", task.name or task.capability, "scheduled_task", "created", request.client.host if request.client else "127.0.0.1")
    return {"ok": True, "task": task.to_dict()}


@router.put("/{agent_id}/scheduled-tasks/{task_id}")
def api_update_scheduled_task(agent_id: int, task_id: int, payload: dict, request: Request = None, db: Session = Depends(get_db)):
    """更新定时任务."""
    from models.scheduled_task import ScheduledTask
    import datetime as dt
    user = _user(request)
    task = db.query(ScheduledTask).filter(
        ScheduledTask.id == task_id,
        ScheduledTask.agent_id == agent_id,
        ScheduledTask.owner_id == user["id"],
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="定时任务不存在")
    for field in ["name", "cron_expr", "capability"]:
        if field in payload:
            setattr(task, field, payload[field])
    if "enabled" in payload:
        task.enabled = bool(payload["enabled"])
    task.updated_at = dt.datetime.utcnow()
    db.commit()
    db.refresh(task)
    return {"ok": True, "task": task.to_dict()}


@router.delete("/{agent_id}/scheduled-tasks/{task_id}")
def api_delete_scheduled_task(agent_id: int, task_id: int, request: Request = None, db: Session = Depends(get_db)):
    """删除定时任务."""
    from models.scheduled_task import ScheduledTask
    user = _user(request)
    task = db.query(ScheduledTask).filter(
        ScheduledTask.id == task_id,
        ScheduledTask.agent_id == agent_id,
        ScheduledTask.owner_id == user["id"],
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="定时任务不存在")
    db.delete(task)
    db.commit()
    log_audit(user["id"], user.get("name", user["id"]), "scheduled_task.delete", task.name or task.capability, "scheduled_task", "deleted", request.client.host if request.client else "127.0.0.1")
    return {"ok": True}


# ── Agent ↔ 工具/技能 绑定（v23 · multica agent_skill 迁移的落点）──────────

@router.get("/{agent_id}/tools")
def api_list_agent_tools(agent_id: int, request: Request = None, db: Session = Depends(get_db)):
    """该 Agent 绑定的技能/工具（只读聚合；绑定 ≠ 授权）。"""
    from models.agent_tool import AgentTool
    from models.tool import Tool

    user = _user(request)
    if not _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user).first():
        raise HTTPException(status_code=404, detail="Agent 不存在")
    rows = db.query(AgentTool).filter(AgentTool.agent_id == agent_id).all()
    tool_ids = [r.tool_id for r in rows]
    tools = db.query(Tool).filter(Tool.id.in_(tool_ids)).all() if tool_ids else []
    return {"tools": [{"id": t.id, "name": t.name, "type": t.type,
                       "description": t.description or ""} for t in tools]}


@router.post("/{agent_id}/tools")
def api_bind_agent_tool(agent_id: int, payload: dict, request: Request = None, db: Session = Depends(get_db)):
    """绑定一个技能/工具（幂等：已绑定不重复插入）。"""
    from models.agent_tool import AgentTool
    from models.tool import Tool

    user = _user(request)
    agent = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    try:
        tool_id = int(payload.get("tool_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="缺 tool_id 或不是整数")
    tool = db.query(Tool).filter(Tool.id == tool_id).first()
    if tool is None:
        raise HTTPException(status_code=404, detail="工具不存在")
    if user.get("role") != "admin" and tool.owner_id != user["id"]:
        raise HTTPException(status_code=404, detail="工具不存在")
    already = db.query(AgentTool).filter(
        AgentTool.agent_id == agent_id, AgentTool.tool_id == tool_id).first()
    if already is None:
        db.add(AgentTool(agent_id=agent_id, tool_id=tool_id))
        db.commit()
    log_audit(user["id"], user.get("name", user["id"]), "agent.tool_bind",
              f"{agent.name} → {tool.name}", "agent", "bound",
              request.client.host if request.client else "127.0.0.1")
    return {"ok": True, "tool_id": tool_id}


@router.delete("/{agent_id}/tools/{tool_id}")
def api_unbind_agent_tool(agent_id: int, tool_id: int, request: Request = None, db: Session = Depends(get_db)):
    """解绑（只解关系，不删工具本身）。"""
    from models.agent_tool import AgentTool

    user = _user(request)
    agent = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    row = db.query(AgentTool).filter(
        AgentTool.agent_id == agent_id, AgentTool.tool_id == tool_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="未绑定该工具")
    db.delete(row)
    db.commit()
    log_audit(user["id"], user.get("name", user["id"]), "agent.tool_unbind",
              f"{agent.name} → #{tool_id}", "agent", "unbound",
              request.client.host if request.client else "127.0.0.1")
    return {"ok": True}
