"""内置决策调度 Agent（system_key='decision_orchestrator'）与多模型用途匹配服务.

设计原则（REQUIREMENTS.md §6.4 · resource-relationships.md §5）：
- AC-0 零调用底线：当调度器关闭或无合格健康绑定模型时，零外部 LLM 调用，直接回退原确定性路径。
- 每个工作区维护唯一内置 Agent（system_key='decision_orchestrator'），承载 SOP、策略与调度记录；
- 在已启用、auto_selectable 且探测健康的决策小模型中按用途与场景标签确定性匹配最优候选。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from models.agent import Agent
from models.decision import BINDINGS, DecisionAuditLog, DecisionModel
from time_utils import utcnow

SYSTEM_KEY = "decision_orchestrator"
DEFAULT_SOP = (
    "1. 仅在规则已筛出的授权候选范围内执行路由决策（route）、对话分诊（chat_triage）或受限简单任务（simple_task）；\n"
    "2. 优先匹配同域健康（healthy）且开启自动调度的本地小模型，低置信度时按阈值升级已绑定的云备轨模型；\n"
    "3. 无合格健康模型或调度总开关关闭时零调用直通，不伪造推理结果。"
)

BASE_MODEL_CATALOG = [
    {"id": "Qwen/Qwen2.5-1.5B-Instruct", "label": "Qwen2.5 1.5B Instruct", "track": "local", "vram_gb": 4, "recommended": True},
    {"id": "Qwen/Qwen2.5-3B-Instruct", "label": "Qwen2.5 3B Instruct", "track": "local", "vram_gb": 8, "recommended": True},
    {"id": "Qwen/Qwen2.5-7B-Instruct", "label": "Qwen2.5 7B Instruct", "track": "local", "vram_gb": 16, "recommended": False},
    {"id": "meta-llama/Llama-3.2-3B-Instruct", "label": "Llama 3.2 3B Instruct", "track": "local", "vram_gb": 8, "recommended": False},
]

TRAIN_METHODS = [
    {"id": "lora", "label": "LoRA 轻量适配器", "desc": "低显存高性价比，适合路由与分诊微调"},
    {"id": "qlora", "label": "QLoRA 4-bit 量化微调", "desc": "适合 4–8GB 消费级显存环境"},
    {"id": "sft", "label": "全参监督微调 (SFT)", "desc": "高算力全量参数更新"},
    {"id": "dpo", "label": "偏好对齐 (DPO)", "desc": "基于正负反馈对比优化决策偏好"},
]


def get_or_init_orchestrator_state(db: Session, workspace_id: int | None, owner_id: str) -> dict:
    ws_id = int(workspace_id or 1)
    agent = db.query(Agent).filter_by(workspace_id=ws_id, system_key=SYSTEM_KEY).first()
    cfg = dict((agent.model_config_json if agent else None) or {})
    enabled = bool(cfg.get("orchestrator_enabled", False))
    strategy = str(cfg.get("default_strategy") or "local_first")
    return {
        "agent_id": agent.id if agent else None,
        "system_key": SYSTEM_KEY,
        "name": agent.name if agent else "决策调度 Agent",
        "workspace_id": ws_id,
        "enabled": enabled,
        "default_strategy": strategy,
        "sop": (agent.sop if agent and agent.sop else DEFAULT_SOP),
        "zero_call_when_disabled": True,
        "updated_at": agent.updated_at.isoformat() if agent and agent.updated_at else None,
    }


def save_orchestrator_state(db: Session, workspace_id: int | None, owner_id: str, payload: dict) -> dict:
    ws_id = int(workspace_id or 1)
    agent = db.query(Agent).filter_by(workspace_id=ws_id, system_key=SYSTEM_KEY).first()
    enabled = bool(payload.get("enabled", False))
    strategy = str(payload.get("default_strategy") or "local_first")
    if strategy not in ("local_first", "latency_first", "accuracy_first"):
        strategy = "local_first"
    sop = str(payload.get("sop") or DEFAULT_SOP).strip() or DEFAULT_SOP
    name = str(payload.get("name") or "决策调度 Agent").strip()[:128] or "决策调度 Agent"

    now = utcnow()
    if agent is None:
        agent = Agent(
            owner_id=owner_id,
            owner_kind="platform",
            workspace_id=ws_id,
            system_key=SYSTEM_KEY,
            name=name,
            description="工作区内置决策调度 Agent：按用途说明与场景标签匹配健康小模型，关闭时严格零调用。",
            runtime="hermes",
            model_provider="decision_router",
            model_name="decision-orchestrator-v1",
            model_config_json={"orchestrator_enabled": enabled, "default_strategy": strategy},
            api_key_encrypted="",
            status="standby" if enabled else "disabled",
            sop=sop,
            avatar_url="emoji:🧠",
            created_at=now,
            updated_at=now,
        )
        db.add(agent)
    else:
        cfg = dict(agent.model_config_json or {})
        cfg["orchestrator_enabled"] = enabled
        cfg["default_strategy"] = strategy
        agent.name = name
        agent.sop = sop
        agent.model_config_json = cfg
        agent.status = "standby" if enabled else "disabled"
        agent.updated_at = now
    db.commit()
    db.refresh(agent)
    return get_or_init_orchestrator_state(db, ws_id, owner_id)


def preview_model_selection(db: Session, workspace_id: int | None, owner_id: str, payload: dict, *, is_admin: bool = False) -> dict:
    binding = str(payload.get("binding") or "route").strip()
    if binding not in BINDINGS:
        binding = "route"
    scene_hint = str(payload.get("scene_hint") or "").strip().lower()
    state = get_or_init_orchestrator_state(db, workspace_id, owner_id)
    if not state["enabled"]:
        return {
            "selected_model": None,
            "zero_call": True,
            "reason": "内置决策调度 Agent 当前处于关闭态（零调用直通既有确定性规则）",
            "candidates": [],
        }

    q = db.query(DecisionModel).filter(DecisionModel.enabled.is_(True))
    if not is_admin:
        q = q.filter(DecisionModel.owner_id == owner_id)
    rows = q.order_by(DecisionModel.id.asc()).all()

    scored: list[tuple[int, DecisionModel, str]] = []
    for row in rows:
        bindings = list(row.bindings or [])
        if binding not in bindings and not row.auto_selectable:
            continue
        if row.health != "healthy":
            continue
        score = 10
        reasons = ["健康探测通过"]
        if binding in bindings:
            score += 20
            reasons.append(f"已绑定 {binding}")
        if row.auto_selectable:
            score += 10
            reasons.append("允许自动调度")
        if state["default_strategy"] == "local_first" and row.track == "local":
            score += 8
            reasons.append("本地轨道优先")
        tags = [str(t).lower() for t in (row.scene_tags or [])]
        purpose_text = str(row.purpose or "").lower()
        if scene_hint and (any(scene_hint in t or t in scene_hint for t in tags) or scene_hint in purpose_text):
            score += 25
            reasons.append("命中用途/场景标签")
        scored.append((score, row, " · ".join(reasons)))

    scored.sort(key=lambda item: (-item[0], item[1].probe_latency_ms or 999999, item[1].id))
    if not scored:
        return {
            "selected_model": None,
            "zero_call": True,
            "reason": f"未找到健康且支持 {binding} 的小模型，自动零调用回退原确定性路径",
            "candidates": [],
        }

    best_score, best_row, best_reason = scored[0]
    return {
        "selected_model": best_row.to_dict(),
        "zero_call": False,
        "reason": f"选中 {best_row.name}（得分 {best_score}：{best_reason}）",
        "candidates": [
            {"model_id": r.id, "name": r.name, "track": r.track, "score": s, "reason": why}
            for s, r, why in scored[:5]
        ],
    }


def list_audit_logs(db: Session, owner_id: str, *, is_admin: bool = False, binding: str | None = None, limit: int = 40) -> list[dict]:
    q = db.query(DecisionAuditLog)
    if not is_admin:
        q = q.filter(DecisionAuditLog.owner_id == owner_id)
    if binding:
        q = q.filter(DecisionAuditLog.binding == binding)
    rows = q.order_by(DecisionAuditLog.id.desc()).limit(max(1, min(int(limit), 100))).all()
    return [row.to_dict() for row in rows]
