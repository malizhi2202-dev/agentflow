"""RSI 产物治理 API（R6/R7）— 记忆四层 / 提案 / 可改面 / 熔断。

门禁全部在 `services/rsi_service.py`（状态转换层）；本文件只做参数映射与 401/403：
- 记忆写入、提案创建、探针/影子记录：登录用户即可；
- **发布必须人类管理员**（`is_admin`），否则 403；
- 可改面判定失败 → 409（不是 400：语义是「当前治理状态不允许」）。
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from auth import is_admin, write_audit
from services.audit_service import log_audit
from database import get_db
from models.rsi import RSI_CATEGORIES, Proposal, SurfaceManifest
from services import judge_adapter, l0_extractor, rsi_service as rsi, shadow_runner

router = APIRouter(prefix="/api/rsi", tags=["rsi"])


def _user(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _audit(user: dict, request: Request, action: str, target: str, detail: str) -> None:
    """手动熔断/复位是有后果的动作：落审计（失败不阻断业务，但会打印）。"""
    try:
        log_audit(user["id"], user.get("name", user["id"]), action, target,
                  "rsi_breaker", detail,
                  request.client.host if request and request.client else "127.0.0.1")
    except Exception as e:  # noqa: BLE001 — 可观测性不参与业务成败
        print(f"[rsi] 审计写入失败（{action} {target}）: {e}")


def _map(exc: Exception):
    # 本模块新增的三类业务错（runner / judge / 抽取）都映射 400：是"调用方给错了"，
    # 不是服务端 500；Gate 类仍是 409（治理状态不允许）。
    for err_type in (shadow_runner.RunnerError, judge_adapter.JudgeError,
                     l0_extractor.ExtractorError):
        if isinstance(exc, err_type):
            raise HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, rsi.GateError):
        raise HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, rsi.RsiError):
        raise HTTPException(status_code=400, detail=str(exc))
    raise exc


def _proposal(db: Session, proposal_id: int) -> Proposal:
    row = db.query(Proposal).filter(Proposal.id == proposal_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="提案不存在")
    return row


# ── 记忆 ──────────────────────────────────────────────────

@router.get('/automatic-status')
def automatic_status(request: Request, db: Session = Depends(get_db)):
    import config
    from sqlalchemy import func
    from services.workspaces import user_in_workspace
    from services.l0_llm_extractor import configured, daily_budget_status
    from models.rsi import Memory
    from models.conversation import Conversation
    from models.l0_checkpoint import L0Checkpoint
    from services.memory_source_access import source_is_readable
    user = user_in_workspace(db, _user(request), request.headers.get('X-Workspace-ID'))
    from collections import Counter
    counts = dict(Counter(row.layer for row in rsi.visible_memories(db, owner_id=user['id'], limit=None)))
    from services.l0_source_browser import list_sources
    counts['L0'] = list_sources(db, user, limit=1)['total']
    recent = []
    from services.memory_source_access import SourceReadBatch
    checkpoints = db.query(L0Checkpoint, Conversation).join(
            Conversation, Conversation.id == L0Checkpoint.conversation_id).filter(
            Conversation.owner_id == user['id'], Conversation.workspace_id == user['workspace_id']).order_by(
            L0Checkpoint.last_attempt_at.desc()).limit(50).all()
    batch = SourceReadBatch(db, conversations=[conv for _, conv in checkpoints])
    for checkpoint, conv in checkpoints:
        if source_is_readable(db, user['id'], conversation_id=conv.id, _batch=batch):
            recent.append({'conversation_id':conv.id, 'kind':conv.kind,
                'last_message_id':checkpoint.last_message_id, 'next_message_offset':checkpoint.next_message_offset,
                'last_attempt_at':checkpoint.last_attempt_at, 'next_attempt_at':checkpoint.next_attempt_at,
                'error_code':checkpoint.last_error_code})
    from auth import is_admin
    budget = daily_budget_status()
    if not is_admin(user):
        budget['used'] = None
    paused_reasons = []
    if config.L0_EXTRACT_INTERVAL_SECONDS <= 0:
        paused_reasons.append('scheduler_disabled')
    if not configured():
        paused_reasons.append('extractor_unconfigured')
    try:
        rsi.assert_category_running(db, 'memory')
    except rsi.GateError:
        paused_reasons.append('memory_switch_paused')
    if budget.get('paused_reason'):
        paused_reasons.append(budget['paused_reason'])
    return {'mode':'automatic', 'configured':configured(), 'budget':budget,
        'running':not paused_reasons,'paused_reasons':paused_reasons,
        'enabled':config.L0_EXTRACT_INTERVAL_SECONDS > 0,
        'interval_seconds':config.L0_EXTRACT_INTERVAL_SECONDS,
        'coverage':['direct','group','task_run'], 'memory_counts':counts,
        'recent_conversations':recent, 'daily_call_limit':config.RSI_EXTRACTOR_MAX_CALLS_PER_DAY}


@router.post('/memories/{memory_id}/approve')
def approve_automatic_memory(memory_id: int, request: Request, db: Session = Depends(get_db)):
    from models.rsi import Memory
    from services.memory_consolidation import approve_memory
    user = _user(request)
    memory = db.query(Memory).filter_by(id=memory_id, owner_id=user['id']).first()
    if memory is None:
        raise HTTPException(404, '记忆不存在')
    try:
        approve_memory(db, memory, user)
    except Exception as exc:
        _map(exc)
    return {'memory':memory.to_dict()}

@router.get("/memories")
def list_memories(request: Request, layer: str | None = Query(default=None),
                  status: str | None = Query(default=None),
                  domain: str | None = Query(default=None),
                  life_status: str | None = Query(default=None),
                  limit: int | None = Query(default=None, ge=1, le=100),
                  offset: int = Query(default=0, ge=0),
                  project_id: int | None = Query(default=None, ge=1),
                  agent_id: int | None = Query(default=None, ge=1),
                  db: Session = Depends(get_db)):
    user = _user(request)
    rows = rsi.visible_memories(db, layer=layer, status=status,
                            domain=domain, life_status=life_status,
                            owner_id=user["id"], limit=None if limit is not None else 100,
                            project_id=project_id, agent_id=agent_id)
    page = rows if limit is None else rows[offset:offset + limit]
    items = [rsi.memory_dict_for_user(row, user["id"], db=db) for row in page]
    if limit is None:
        return {"memories": items}
    return {"memories": items, "total": len(rows), "limit": limit, "offset": offset}


@router.put("/memories/{memory_id}/visibility")
def set_memory_visibility(memory_id: int, payload: dict, request: Request,
                          db: Session = Depends(get_db)):
    from models.rsi import Memory
    user = _user(request)
    row = db.query(Memory).filter(Memory.id == memory_id, Memory.owner_id == user["id"]).first()
    if not row:
        raise HTTPException(status_code=404, detail="记忆不存在")
    from services.memory_source_access import source_is_readable
    if not source_is_readable(db, user["id"], conversation_id=row.source_conversation_id,
                              run_id=row.source_run_id, source_ref=row.source_ref, actor=user):
        raise HTTPException(status_code=404, detail="记忆不存在")
    visibility = payload.get("visibility")
    if visibility not in ("private", "public"):
        raise HTTPException(status_code=400, detail="公开范围只能是 private 或 public")
    row.visibility = visibility
    db.commit()
    return {"memory": row.to_dict()}


@router.post("/memories")
def propose_memory(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        result = rsi.propose_memory(
            db, actor=user, layer=payload.get("layer", "L1"), cue=payload.get("cue", ""),
            lesson=payload.get("lesson", ""), evidence=payload.get("evidence"),
            kind=payload.get("kind", "positive"), scope=payload.get("scope", "agent"),
            owner_id=user["id"], source_ref=payload.get("source_ref", ""),
            confounded=payload.get("confounded"),
            evidence_is_strong=bool(payload.get("evidence_is_strong", True)),
            source_seq=int(payload.get("source_seq", 0) or 0),
            cites_seq=int(payload.get("cites_seq", 0) or 0),
            reviewer=user["id"],
            # v24-doc-refresh D1/D2：内容域（与层级正交）/ 正文 / 置信度 / 来源链真外键
            domain=payload.get("domain", "semantic"),
            content=payload.get("content", ""),
            confidence=payload.get("confidence"),
            source_run_id=payload.get("source_run_id"),
            source_conversation_id=payload.get("source_conversation_id"),
        )
    except Exception as e:  # noqa: BLE001
        _map(e)
    return result


@router.post("/memories/quarantine")
def quarantine(payload: dict, request: Request, db: Session = Depends(get_db)):
    _user(request)
    source_ref = (payload.get("source_ref") or "").strip()
    if not source_ref:
        raise HTTPException(status_code=400, detail="source_ref 不能为空")
    return {"ok": True, "quarantined": rsi.quarantine_source(db, source_ref)}


@router.get("/memories/decay")
def decay(days: int = Query(default=90, ge=1, le=3650),
          request: Request = None, db: Session = Depends(get_db)):
    _user(request)
    return {"candidates": rsi.decay_candidates(db, days=days)}


# ── 金标集（D10：终身门的平台可校验落点）──────────────────

@router.get("/golden-sets")
def list_golden_sets(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    from models.rsi import GoldenSet
    rows = db.query(GoldenSet).order_by(GoldenSet.id.asc()).all()
    visible = [row.to_dict() for row in rows
               if row.kind != "decision_eval" or row.owner_id == user["id"] or is_admin(user)]
    return {"golden_sets": visible}


@router.post("/golden-sets")
def create_golden_set(payload: dict, request: Request, db: Session = Depends(get_db)):
    """建金标集（管理员）。cases 非空；produced_by 记产出厂牌（异厂判定基准）。"""
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以登记金标集")
    try:
        row = rsi.create_golden_set(
            db, name=payload.get("name", ""), cases=payload.get("cases") or [],
            produced_by=payload.get("produced_by", ""),
            kind=payload.get("kind", "eval_set"), owner_id=user["id"])
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "golden_set": row.to_dict()}


@router.post("/golden-sets/{golden_set_id}/freeze")
def freeze_golden_set(golden_set_id: int, request: Request, db: Session = Depends(get_db)):
    """冻结 = 管理员的状态转换动作（幂等；记 frozen_at/frozen_by）。冻结后金标才可当终身门用。"""
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以冻结金标集")
    try:
        row = rsi.freeze_golden_set(db, golden_set_id, actor=user["id"])
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "golden_set": row.to_dict()}


# ── 可改面 ────────────────────────────────────────────────

@router.get("/surfaces")
def list_surfaces(request: Request, db: Session = Depends(get_db)):
    _user(request)
    return {"surfaces": [s.to_dict() for s in db.query(SurfaceManifest).all()],
            "immutable_prefixes": list(rsi.IMMUTABLE_PREFIXES)}


@router.post("/surfaces")
def create_surface(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以声明可改面")
    try:
        row = rsi.create_surface(db, payload.get("name", ""),
                                 payload.get("allow_edit") or [], user["id"],
                                 path_pattern=payload.get("path_pattern", ""),
                                 cap_bytes=payload.get("cap_bytes"),
                                 structure_rules=payload.get("structure_rules"),
                                 exclusions=payload.get("exclusions"))
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "surface": row.to_dict()}


@router.put("/surfaces/{surface_id}")
def update_surface(surface_id: int, payload: dict, request: Request,
                   db: Session = Depends(get_db)):
    """改白名单路径（管理员）。声明式口径：白名单可以扩/缩，但禁改前缀永远不可写。"""
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以修改可改面")
    if db.query(SurfaceManifest).filter(SurfaceManifest.id == surface_id).first() is None:
        raise HTTPException(status_code=404, detail="surface 不存在")
    try:
        row = rsi.update_surface(db, surface_id, payload.get("allow_edit"), user["id"],
                                 path_pattern=payload.get("path_pattern"),
                                 cap_bytes=payload.get("cap_bytes"),
                                 structure_rules=payload.get("structure_rules"),
                                 exclusions=payload.get("exclusions"))
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "surface": row.to_dict()}


@router.delete("/surfaces/{surface_id}")
def delete_surface(surface_id: int, request: Request, db: Session = Depends(get_db)):
    """撤掉一个可改面（管理员）。已有提案仍各自留档，不级联删除。"""
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以删除可改面")
    if db.query(SurfaceManifest).filter(SurfaceManifest.id == surface_id).first() is None:
        raise HTTPException(status_code=404, detail="surface 不存在")
    try:
        rsi.delete_surface(db, surface_id)
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True}


# ── 自动化类目开关（R6-4）────────────────────────────────

@router.get("/switches")
def list_switches(request: Request, db: Session = Depends(get_db)):
    _user(request)
    return {"switches": rsi.switches(db), "categories": list(RSI_CATEGORIES)}


@router.post("/switches/{category}")
def set_switch(category: str, payload: dict, request: Request,
               db: Session = Depends(get_db)):
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以暂停/恢复自动体")
    enabled = bool(payload.get("enabled", False))
    reason = str(payload.get("reason") or "").strip()
    # D11 双入口校验（入口一处、服务一处，不假设另一处覆盖了）：
    # 停用无原因 → 400（同 RULINGS「同一不变量应在两处独立校验」）
    if not enabled and not reason:
        raise HTTPException(status_code=400, detail="停用必须给原因（人批动作留痕）")
    try:
        row = rsi.set_switch(db, category, enabled, user["id"], reason=reason)
    except Exception as e:  # noqa: BLE001
        _map(e)
    # 双入口校验：服务层已判一次类目合法性，这里再按白名单判一次（不假设前一处覆盖）
    # v25（R25-7）：全局总闸行是第五个合法 category（服务层 SWITCH_GLOBAL 同判）
    if category not in RSI_CATEGORIES and category != rsi.SWITCH_GLOBAL:
        raise HTTPException(status_code=400, detail="不是可开关的四类产物，也不是全局总闸")
    write_audit(user, "rsi:switch", category, "rsi_switch",
                ("自动体已暂停" if not row.enabled else "自动体已恢复")
                + (f"（原因：{reason}）" if reason else ""),
                request=request)
    return {"ok": True, "switch": row.to_dict()}


# ── 晋升评审账（R7-4/R7-5）───────────────────────────────

@router.get("/reviews")
def list_reviews(memory_id: int | None = Query(default=None),
                 request: Request = None, db: Session = Depends(get_db)):
    _user(request)
    return {"reviews": rsi.list_reviews(db, memory_id=memory_id)}


@router.post("/proposals/{proposal_id}/shadow/run")
def run_shadow(proposal_id: int, payload: dict, request: Request,
               db: Session = Depends(get_db)):
    """影子重放 runner：用金标用例算 pass_rate，再走既有影子门（不新开门禁）。"""
    _user(request)
    try:
        cases = payload.get("cases") or []
        mode = (payload.get("judge") or "exact_match").strip()
        if mode == "llm":
            scorer = lambda cs: judge_adapter.judge_cases(cs)   # noqa: E731 — 真实 judge（需显式配置）
        elif mode == "exact_match":
            scorer = None
        else:
            raise HTTPException(status_code=400, detail="judge 只能是 exact_match 或 llm")
        result = shadow_runner.run_shadow(
            db, _proposal(db, proposal_id),
            cases=cases,
            judge_model=payload.get("judge_model", ""),
            golden_set_frozen=bool(payload.get("golden_set_frozen", False)),
            cross_vendor=bool(payload.get("cross_vendor", False)),
            baseline=float(payload.get("baseline", 0.0) or 0.0),
            golden_set_id=payload.get("golden_set_id"),
            # 响应口径：exact_match（确定性）或 llm_judge（真实评审），不暴露内部 mode 简称
            scorer=scorer, judge_kind="llm_judge" if mode == "llm" else "exact_match",
        )
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, **result}


# ── L0 → L1 抽取（默认 dry_run）──────────────────────────

@router.post("/l0/extract")
def l0_extract(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    conversation_id = int(payload.get("conversation_id") or 0)
    if not conversation_id:
        raise HTTPException(status_code=400, detail="conversation_id 必填")
    from models.conversation import Conversation

    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id, Conversation.kind == "direct",
    ).first()
    if conv is None or conv.owner_id != user["id"]:
        # 越权与不存在统一 404（不给探测面）
        raise HTTPException(status_code=404, detail="会话不存在")
    try:
        result = l0_extractor.extract(
            db, conv, extractor=None,        # 端点上永远 dry_run：真实抽取需服务层注入适配器
            limit=int(payload.get("limit", 50) or 50),
        )
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, **result}


# ── 提案（三权分离）───────────────────────────────────────

@router.get("/proposals")
def list_proposals(request: Request, status: str | None = Query(default=None),
                   db: Session = Depends(get_db)):
    _user(request)
    return {"proposals": rsi.list_proposals(db, status=status)}


@router.post("/proposals")
def create_proposal(payload: dict, request: Request, db: Session = Depends(get_db)):
    _user(request)
    try:
        row = rsi.create_proposal(
            db, title=payload.get("title", ""),
            dimension=payload.get("dimension", "invariant"),
            surface_name=payload.get("surface_name", ""),
            target=payload.get("target", ""),
            budget_steps=int(payload.get("budget_steps", 10)),
            budget_tokens=int(payload.get("budget_tokens", 20000)),
        )
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "proposal": row.to_dict()}


@router.post("/proposals/{proposal_id}/probe")
def record_probe(proposal_id: int, payload: dict, request: Request,
                 db: Session = Depends(get_db)):
    _user(request)
    try:
        row = rsi.record_probe(db, _proposal(db, proposal_id), payload)
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "proposal": row.to_dict()}


@router.post("/proposals/{proposal_id}/shadow")
def record_shadow(proposal_id: int, payload: dict, request: Request,
                  db: Session = Depends(get_db)):
    _user(request)
    try:
        row = rsi.record_shadow(
            db, _proposal(db, proposal_id),
            judge_model=payload.get("judge_model", ""),
            golden_set_frozen=bool(payload.get("golden_set_frozen", False)),
            cross_vendor=bool(payload.get("cross_vendor", False)),
            pass_rate=float(payload.get("pass_rate", 0.0)),
            baseline=float(payload.get("baseline", 0.0)),
            golden_set_id=payload.get("golden_set_id"),
        )
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "proposal": row.to_dict()}


@router.post("/proposals/{proposal_id}/signoff")
def signoff(proposal_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = rsi.domain_signoff(db, _proposal(db, proposal_id), user["id"])
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "proposal": row.to_dict()}


@router.post("/proposals/{proposal_id}/publish")
def publish(proposal_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = rsi.publish(db, _proposal(db, proposal_id), user["id"], is_admin(user))
    except Exception as e:  # noqa: BLE001
        _map(e)
    return {"ok": True, "proposal": row.to_dict()}


# ── 熔断 ──────────────────────────────────────────────────

@router.get("/breakers")
def list_breakers(request: Request, db: Session = Depends(get_db)):
    _user(request)
    return {"breakers": rsi.breakers(db), "noise_floor": rsi.NOISE_FLOOR}


@router.post("/breakers/{name}/trip")
def trip_breaker(name: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以手动熔断")
    try:
        row = rsi.trip(db, name, payload.get("reason", "manual"))
    except Exception as e:  # noqa: BLE001
        _map(e)
    _audit(user, request, "rsi.breaker.trip", name, payload.get("reason", "manual"))
    return {"ok": True, "breaker": row.to_dict()}


@router.post("/breakers/{name}/reset")
def reset_breaker(name: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以复位熔断")
    try:
        row = rsi.reset_breaker(db, name)
    except Exception as e:  # noqa: BLE001
        _map(e)
    _audit(user, request, "rsi.breaker.reset", name, "reset")
    return {"ok": True, "breaker": row.to_dict()}



@router.get("/memories/{memory_id}/lineage")
def memory_lineage(memory_id: int, request: Request, db: Session = Depends(get_db)):
    from services.memory_lineage_view import visible_lineage
    return visible_lineage(db, memory_id, _user(request)["id"])


@router.get('/l0-sources')
def l0_sources(request: Request, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), project_id: int | None = None, agent_id: int | None = None, kind: str | None = Query(None, pattern="^(direct|group)$"), q: str | None = Query(None, max_length=200), db: Session = Depends(get_db)):
    from services.workspaces import user_in_workspace
    from services.l0_source_browser import list_sources
    actor = user_in_workspace(db, _user(request), request.headers.get('X-Workspace-ID'))
    return list_sources(db, actor, limit, offset, project_id, agent_id, kind, q)


@router.get('/l0-sources/{conversation_id}/messages')
def l0_source_messages(conversation_id: int, request: Request, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    from services.workspaces import user_in_workspace
    from services.l0_source_browser import source_messages
    actor = user_in_workspace(db, _user(request), request.headers.get('X-Workspace-ID'))
    return source_messages(db, actor, conversation_id, limit, offset)
