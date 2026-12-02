"""Agent API 路由 — CRUD + 执行."""
from time_utils import utcnow
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import and_, exists, select, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from database import get_db
from models.agent import Agent
from models.workspace import WorkspaceMember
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


def _filter_visible(q, user: dict):
    if not user:
        return q
    ordinary = (Agent.system_key.is_(None) if user.get("role") == "admin"
                else and_(Agent.system_key.is_(None),
                          or_(Agent.owner_id == user["id"], Agent.visibility == "public")))
    mika_member = exists().where(and_(WorkspaceMember.workspace_id == Agent.workspace_id,
                                      WorkspaceMember.user_id == user["id"]))
    return q.filter(or_(ordinary, and_(Agent.system_key == "mika", mika_member)))


def _visible_agent_dict(agent: Agent, user: dict) -> dict:
    data = agent.to_dict()
    from services import runtime_exec
    if agent.runtime in CLI_RUNTIMES:
        # Report the effective channel for legacy rows whose provider column
        # predates the runtime-authoritative CLI rule.
        data["model_provider"] = provider_for_runtime(agent.runtime)
    data["execution_mode"] = "cli" if runtime_exec.enabled(agent.runtime) else "provider"
    if agent.owner_id != user["id"] and user.get("role") != "admin":
        data["runtime_registry_id"] = None
        for key in ("custom_env", "custom_args", "mcp_config", "api_key"):
            data[key] = None
        # Public Agent access allows chat, not inspection of its owner-only
        # instructions or enforcement policy. Keep these keys present for the
        # existing detail form/API shape while making the public view fail-closed.
        for key in (
            "system_prompt", "role_def", "sop", "gate_pre_check",
            "gate_post_check", "io_filter",
        ):
            data[key] = None
        cfg = agent.model_config_json or {}
        data["model_config_json"] = {"capabilities": cfg.get("capabilities", [])}
        data["has_custom_env"] = bool(agent.custom_env)
        data["mcp_config_redacted"] = bool(agent.mcp_config)
    return data


def _runtime_binding(db: Session, owner_id: str, runtime: str, runtime_id,
                     *, allow_existing_offline: bool = False,
                     runtime_profile_id: str | None = None) -> int | None:
    if runtime_id in (None, "", 0, "0"):
        return None
    try:
        runtime_id = int(runtime_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="执行器运行时编号无效")
    from models.runtime_registry import RuntimeRegistry
    from services import runtime_registry
    row = db.query(RuntimeRegistry).filter_by(id=runtime_id, owner_id=owner_id).first()
    ready = bool(row and runtime_registry._task_execution_ready(db, row))
    supported_offline = False
    if row and allow_existing_offline:
        from models.runtime_executor import RuntimeExecutor
        executor = db.query(RuntimeExecutor).filter_by(id=row.executor_id, owner_id=owner_id).first()
        try:
            capabilities = json.loads(row.capabilities_json or "[]")
        except (TypeError, ValueError):
            capabilities = []
        supported_offline = bool(executor and executor.revoked_at is None and
                                 isinstance(capabilities, list) and "task_execute_v1" in capabilities)
    if (row is None or row.cli != runtime or row.profile_id != runtime_profile_id
            or not (ready or supported_offline)):
        raise HTTPException(status_code=400, detail="所选执行器未就绪、不可用或与 Agent 运行时不匹配")
    return row.id


def _validate_model_options(db: Session, runtime: str, runtime_id: int | None,
                            model_name: str, thinking_level: str | None,
                            service_tier: str | None) -> None:
    """Reject per-model settings that the bound runtime has not advertised."""
    thinking = (thinking_level or "").strip()
    tier = (service_tier or "").strip()
    if not thinking and not tier:
        return
    if tier and runtime != "codex":
        raise HTTPException(status_code=400, detail="当前运行时不支持 Codex 服务档位")
    if not runtime_id:
        raise HTTPException(status_code=409, detail="先选择具体 Codex 运行时并刷新模型目录，再设置模型档位")
    from models.runtime_model_discovery import RuntimeModelCatalog
    catalog = db.get(RuntimeModelCatalog, runtime_id)
    if catalog is None:
        raise HTTPException(status_code=409, detail="Codex 模型目录尚未发现；先刷新模型列表后重试")
    from services.runtime_model_discovery import CATALOG_SERVE_SECONDS
    if (utcnow() - catalog.stored_at).total_seconds() > CATALOG_SERVE_SECONDS:
        raise HTTPException(status_code=409, detail="Codex 模型目录已过期；刷新模型列表后重试")
    try:
        models = json.loads(catalog.models_json or "[]")
    except (TypeError, ValueError):
        models = []
    selected = next((item for item in models
                     if isinstance(item, dict) and item.get("id") == model_name), None)
    if selected is None:
        raise HTTPException(status_code=400, detail="所选模型不在该运行时当前可选目录中")
    thinking_meta = selected.get("thinking")
    allowed_thinking = (thinking_meta.get("supported", [])
                        if isinstance(thinking_meta, dict) else [])
    if thinking and thinking not in allowed_thinking:
        raise HTTPException(status_code=400, detail="所选模型不支持该思考档位")
    tiers = selected.get("service_tiers", [])
    if selected.get("supports_explicit_standard_service_tier") and "standard" not in tiers:
        tiers = [*tiers, "standard"]
    if tier and tier not in tiers:
        raise HTTPException(status_code=400, detail="所选模型不支持该服务档位")


def _runtime_profile_binding(db: Session, user: dict, runtime: str,
                             profile_id, workspace_id) -> tuple[int | None, str | None]:
    """Resolve a profile only inside a workspace the acting user currently belongs to."""
    from models.workspace_runtime_profile import WorkspaceRuntimeProfile
    from services.workspaces import user_in_workspace

    if profile_id in (None, "", 0, "0"):
        if workspace_id in (None, "", 0, "0"):
            return None, None
        workspace_user = user_in_workspace(db, user, workspace_id)
        return workspace_user["workspace_id"], None
    # A profile id alone uses the user's default workspace, never a global lookup.
    # An explicitly supplied but unauthorized workspace must fail closed.
    workspace_user = user_in_workspace(db, user, workspace_id)
    profile = db.query(WorkspaceRuntimeProfile).filter_by(
        id=str(profile_id), workspace_id=workspace_user["workspace_id"],
    ).with_for_update().first()
    if profile is None:
        raise HTTPException(status_code=404, detail="工作区运行时配置不存在")
    if not profile.enabled:
        raise HTTPException(status_code=409, detail="运行时配置已停用，不能绑定到新 Agent")
    if profile.runtime_type != runtime:
        raise HTTPException(status_code=400, detail="Agent runtime 与所选运行时配置不匹配")
    return workspace_user["workspace_id"], profile.id


def _parse_scene_id(value) -> int | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="scene_id 必须是有效场景编号")


@router.get("")
def api_list_agents(status: str | None = None, domain_id: int | None = None, capability: str | None = None, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_visible(db.query(Agent), _user(request))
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
    return {"agents": [_visible_agent_dict(a, _user(request)) for a in agents], "total": len(agents)}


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
    workspace_id, runtime_profile_id = _runtime_profile_binding(
        db, user, runtime, payload.get("runtime_profile_id"),
        payload.get("workspace_id") or request.headers.get("X-Workspace-ID"),
    )
    # provider 不再由表单提交：按运行时推导（显式传入仍校验）。凭据不再收（api_key 字段已裁撤）。
    model_provider = _checked_provider(runtime, payload.get("model_provider"))
    scene_id = _parse_scene_id(payload.get("scene_id"))
    if scene_id:
        scene = db.query(OrchestrationInstance).filter(
            OrchestrationInstance.id == scene_id,
            or_(OrchestrationInstance.owner_id == user["id"],
                OrchestrationInstance.visibility == "public"),
        ).first()
        if scene is None:
            raise HTTPException(status_code=400, detail="绑定场景不存在或不可见")
    runtime_registry_id = _runtime_binding(
        db, user["id"], runtime, payload.get("runtime_registry_id"),
        runtime_profile_id=runtime_profile_id,
    )
    catalog_runtime_id = runtime_registry_id
    if catalog_runtime_id is None and runtime_profile_id:
        from models.runtime_registry import RuntimeRegistry
        registered = (db.query(RuntimeRegistry).filter_by(
            owner_id=user["id"], profile_id=runtime_profile_id, cli=runtime,
        ).order_by(RuntimeRegistry.last_seen.desc()).first())
        catalog_runtime_id = registered.id if registered else None
    _validate_model_options(db, runtime, catalog_runtime_id, str(payload.get("model_name") or ""),
                            payload.get("thinking_level"), payload.get("service_tier"))
    agent = Agent(owner_id=user["id"], name=payload["name"], description=payload.get("description", ""), runtime=runtime, model_provider=model_provider, model_name=payload.get("model_name", ""), model_config_json=payload.get("model_config_json", {}), api_key_encrypted="", workflow_id=payload.get("workflow_id"), token_soft_limit=payload.get("token_soft_limit", 800000), token_hard_limit=payload.get("token_hard_limit", 1000000), domain_id=payload.get("domain_id"),
                  runtime_registry_id=runtime_registry_id,
                  workspace_id=workspace_id,
                  runtime_profile_id=runtime_profile_id,
                  scene_id=scene_id,
                  visibility="private",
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
    return _visible_agent_dict(agent, user)


@router.get("/{agent_id}")
def api_get_agent(agent_id: int, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_visible(db.query(Agent).filter(Agent.id == agent_id), _user(request))
    a = q.first()
    if not a:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    d = _visible_agent_dict(a, _user(request))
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
    if "runtime_profile_id" in payload or "workspace_id" in payload or runtime_changed:
        previous_profile_id = a.runtime_profile_id
        profile_value = payload.get("runtime_profile_id", a.runtime_profile_id)
        workspace_value = payload.get(
            "workspace_id", a.workspace_id or request.headers.get("X-Workspace-ID"),
        )
        a.workspace_id, a.runtime_profile_id = _runtime_profile_binding(
            db, user, payload.get("runtime", a.runtime), profile_value, workspace_value,
        )
        if previous_profile_id != a.runtime_profile_id and "runtime_registry_id" not in payload:
            a.runtime_registry_id = None
    if "scene_id" in payload:
        scene_id = _parse_scene_id(payload.get("scene_id"))
        if scene_id:
            scene = db.query(OrchestrationInstance).filter(
                OrchestrationInstance.id == scene_id,
                or_(OrchestrationInstance.owner_id == user["id"],
                    OrchestrationInstance.visibility == "public"),
            ).first()
            if scene is None:
                raise HTTPException(status_code=400, detail="绑定场景不存在或不可见")
        a.scene_id = scene_id
    if "visibility" in payload:
        if payload["visibility"] not in ("private", "public"):
            raise HTTPException(status_code=400, detail="visibility 必须是 private 或 public")
        a.visibility = payload["visibility"]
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
    if "runtime_registry_id" in payload:
        a.runtime_registry_id = _runtime_binding(db, a.owner_id, a.runtime,
                                                 payload.get("runtime_registry_id"),
                                                 allow_existing_offline=str(payload.get("runtime_registry_id")) == str(a.runtime_registry_id),
                                                 runtime_profile_id=a.runtime_profile_id)
    elif runtime_changed and a.runtime_registry_id:
        a.runtime_registry_id = None
    # provider：显式给就校验；否则**仅在运行时变了时**跟随新运行时推导。
    # 不无条件改写旧行——一次改名顺手把存量 Agent 的模型通道换掉，是静默换通道。
    if "model_provider" in payload:
        a.model_provider = _checked_provider(a.runtime, payload["model_provider"])
    elif a.runtime in CLI_RUNTIMES:
        # Canonicalize old CLI agents even when this edit only changes an
        # unrelated field. New and legacy rows then converge on one channel.
        a.model_provider = provider_for_runtime(a.runtime)
    elif runtime_changed:
        a.model_provider = provider_for_runtime(a.runtime)
    if any(key in payload for key in ("model_name", "thinking_level", "service_tier")) or runtime_changed or "runtime_registry_id" in payload or "runtime_profile_id" in payload:
        catalog_runtime_id = a.runtime_registry_id
        if catalog_runtime_id is None and a.runtime_profile_id:
            from models.runtime_registry import RuntimeRegistry
            registered = (db.query(RuntimeRegistry).filter_by(
                owner_id=a.owner_id, profile_id=a.runtime_profile_id, cli=a.runtime,
            ).order_by(RuntimeRegistry.last_seen.desc()).first())
            catalog_runtime_id = registered.id if registered else None
        _validate_model_options(
            db, a.runtime, catalog_runtime_id,
            str(payload.get("model_name", a.model_name) or ""),
            payload.get("thinking_level", a.thinking_level),
            payload.get("service_tier", a.service_tier),
        )
    db.commit()
    db.refresh(a)
    log_audit(user["id"], user.get("name", user["id"]), "agent.update", a.name, "agent", "updated", request.client.host if request.client else "127.0.0.1")
    return _visible_agent_dict(a, user)


@router.delete("/{agent_id}")
def api_delete_agent(agent_id: int, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    q = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user)
    a = q.with_for_update().first()
    if not a:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    if a.system_key == "mika":
        raise HTTPException(status_code=409, detail="工作区内置 Mika 不可删除")
    if a.status == "running":
        raise HTTPException(status_code=400, detail="运行中 Agent 不可删除")
    # Team leadership is a canonical permission/lifecycle relation. A retained
    # Squad alias is checked only because legacy MySQL schemas keep an actual
    # RESTRICT foreign key on squads.leader_agent_id; it grants no Team access.
    from models.teams import Squad, Team
    team = db.query(Team).filter(Team.leader_agent_id == agent_id).first()
    if team:
        raise HTTPException(status_code=409, detail=f"该 Agent 是团队「{team.name}」的负责人，请先更换团队负责人")
    squad = db.query(Squad).filter(Squad.leader_agent_id == agent_id).first()
    if squad:
        mapped_team = db.query(Team).filter(Team.legacy_squad_id == squad.id).first()
        if mapped_team:
            detail = (f"旧小队兼容记录 #{squad.id} 仍通过外键引用该 Agent"
                      f"（映射团队「{mapped_team.name}」）；请先更新兼容记录 Leader")
        else:
            detail = f"未映射的旧小队记录 #{squad.id} 仍通过外键引用该 Agent，需先解决迁移冲突"
        raise HTTPException(status_code=409, detail=detail)
    for scene in db.query(OrchestrationInstance).filter(OrchestrationInstance.owner_id == a.owner_id).all():
        scene_agent_ids = scene.agent_ids if isinstance(scene.agent_ids, list) else []
        if str(agent_id) in {str(value) for value in scene_agent_ids}:
            raise HTTPException(status_code=409, detail=f"该 Agent 仍在场景「{scene.name}」中使用，请先从场景移除后再删除")

    from models.conversation import Conversation
    from models.conversation_member import ConversationMember
    from models.agent_grant import ConversationAgentGrant
    active_group_member = db.query(ConversationMember.id).filter_by(
        agent_id=agent_id, left_at=None).first()
    active_group_grant = db.query(ConversationAgentGrant.id).filter_by(
        agent_id=agent_id, revoked_at=None).first()
    if active_group_member or active_group_grant:
        raise HTTPException(409, "该Agent仍有活跃群成员或调用授权引用，请先移除或撤销")
    historical_group_member = db.query(ConversationMember.id).filter_by(agent_id=agent_id).first()
    historical_group_grant = db.query(ConversationAgentGrant.id).filter_by(agent_id=agent_id).first()
    group_default = db.query(Conversation.id).filter_by(kind="group", agent_id=agent_id).first()
    if historical_group_member or historical_group_grant or group_default:
        raise HTTPException(409, "该Agent仍被群历史引用；保留Agent以保护群历史，可改为归档")
    foreign_private_conversation = db.query(Conversation.id).filter(
        Conversation.kind == "direct",
        Conversation.agent_id == agent_id,
        Conversation.owner_id != user["id"],
    ).first()
    if foreign_private_conversation:
        raise HTTPException(
            status_code=409,
            detail="该 Agent 仍被其他用户的私密会话引用；为保护会话历史，暂不能删除 Agent",
        )

    agent_name = a.name  # Cache before commit; committed deletes detach/expire the ORM instance.
    # Clean owned configuration and conversation rows explicitly. Several deployed
    # databases predate ON DELETE CASCADE on these foreign keys.
    from models.agent_memory import AgentMemory
    from models.agent_probe import AgentProbe
    from models.agent_probe_latest import AgentProbeLatest
    from models.agent_tool import AgentTool
    from models.channel_config import ChannelConfig
    from models.knowledge_source import KnowledgeSource
    from models.knowledge_tag import KnowledgeSourceTag
    from models.message import Message
    from models.project import Project
    from models.rsi import Memory as RsiMemory
    from models.scheduler_queue import SchedulerQueue
    from models.scheduled_task import ScheduledTask
    from models.teams import TeamAgentMember
    try:
        conversation_ids = [row[0] for row in db.query(Conversation.id).filter(
            Conversation.kind == "direct", Conversation.agent_id == agent_id).all()]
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
    from services.workspaces import user_in_workspace
    try:
        workspace_user = user_in_workspace(
            db, user, request.headers.get("X-Workspace-ID"),
        )
    except HTTPException as exc:
        raise HTTPException(status_code=404, detail="工作区不存在") from exc
    agent = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    if agent.owner_id != user["id"]:
        raise HTTPException(status_code=403, detail="只能以自己的工作区权限调用 Agent 场景")
    if not agent.scene_id:
        raise HTTPException(status_code=400, detail="该 Agent 尚未绑定场景")
    scene = db.query(OrchestrationInstance).filter(
        OrchestrationInstance.id == agent.scene_id,
        or_(OrchestrationInstance.owner_id == agent.owner_id,
            OrchestrationInstance.visibility == "public"),
    ).first()
    if scene is None:
        raise HTTPException(status_code=404, detail="绑定场景不存在")
    try:
        return {"ok": True, **execute_scene(
            db, scene, user["id"], payload.get("input", {}),
            workspace_id=workspace_user["workspace_id"],
        )}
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
        key=f"decision_{a.id}_{utcnow().strftime('%Y%m%d_%H%M%S')}",
        value=_json.dumps({
            "action": "agent_stopped",
            "agent_name": a.name,
            "tokens_used": a.total_tokens_used,
            "timestamp": utcnow().isoformat(),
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
        created_at=dt.utcnow(),
        updated_at=dt.utcnow(),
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
    task.updated_at = dt.utcnow()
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
    tools_by_id = {tool.id: tool for tool in tools}
    if tool_ids:
        from services.agent_execution_context import tool_access_filter
        available_ids = {row[0] for row in db.query(Tool.id).filter(
            Tool.id.in_(tool_ids), Tool.status == "active",
            tool_access_filter(db, user["id"]),
        ).all()}
    else:
        available_ids = set()
    result = []
    for mount in rows:
        tool = tools_by_id.get(mount.tool_id)
        if tool is None or tool.id not in available_ids:
            # Keep the relation visible so the Agent owner can remove legacy
            # mounts, but do not leak source identity or configuration after revoke.
            result.append({"id": mount.tool_id, "name": "不可用的工具", "available": False})
        else:
            result.append({"id": tool.id, "name": tool.name, "type": tool.type,
                           "description": tool.description or "", "available": True,
                           "enabled": bool(mount.enabled)})
    return {"tools": result}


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
    if tool.status != "active":
        raise HTTPException(status_code=404, detail="工具不存在")
    if user.get("role") != "admin":
        from services.agent_execution_context import tool_access_filter
        readable = db.query(Tool.id).filter(
            Tool.id == tool_id, tool_access_filter(db, user["id"]),
        ).first()
        if readable is None:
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


@router.put("/{agent_id}/tools/{tool_id}/enabled")
def api_set_agent_tool_enabled(agent_id: int, tool_id: int, payload: dict,
                               request: Request = None, db: Session = Depends(get_db)):
    """暂停/恢复 Agent 的技能或 MCP 绑定；停用保留关系，但执行时不注入。"""
    from models.agent_tool import AgentTool
    from models.tool import Tool

    user = _user(request)
    agent = _filter_owner(db.query(Agent).filter(Agent.id == agent_id), user).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    enabled = payload.get("enabled")
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=400, detail="enabled 必须是布尔值")
    mount = db.query(AgentTool).filter_by(agent_id=agent_id, tool_id=tool_id).with_for_update().first()
    if mount is None:
        raise HTTPException(status_code=404, detail="未绑定该技能")
    tool = db.query(Tool).filter(
        Tool.id == tool_id, Tool.type.in_(("skill", "mcp")),
    ).first()
    if tool is None:
        raise HTTPException(status_code=404, detail="未绑定该技能或 MCP 工具")
    mount.enabled = enabled
    db.commit()
    log_audit(user["id"], user.get("name", user["id"]), f"agent.{tool.type}_toggle",
              f"{agent.name} → {tool.name}: {'enabled' if enabled else 'disabled'}",
              "agent", "updated",
              request.client.host if request.client else "127.0.0.1")
    return {"ok": True, "tool_id": tool_id, "enabled": enabled}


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
