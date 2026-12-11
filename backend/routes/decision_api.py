"""决策模型 / 微调批次 / 环境参谋（P4 · 原型 6.23/6.24/6.25）。

路由只做鉴权与参数校验，业务在 services/。可见性 = owner 或平台管理员；
越权与不存在统一 404（不用状态码探测他人资源）。
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from auth import is_admin
from database import get_db
from services import decision_models as dm, env_advisor, finetune
from services.audit_service import log_audit

router = APIRouter(prefix="/api/decision-models", tags=["decision-models"])


def _user(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _admin(user: dict) -> bool:
    return bool(is_admin(user))


def _audit(user: dict, request: Request, action: str, target: str, detail: str = "") -> None:
    try:
        log_audit(user["id"], user.get("name", user["id"]), action, target,
                  "decision_model", detail,
                  request.client.host if request and request.client else "127.0.0.1")
    except Exception as e:  # noqa: BLE001 — 审计不参与业务成败
        print(f"[decision] 审计写入失败：{e}")


# ── 决策模型 ──────────────────────────────────────────────

@router.get("")
def list_models(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    return {"models": dm.list_models(db, user["id"], _admin(user))}


@router.get('/groups/{conversation_id}/route-binding')
def get_group_route_binding(conversation_id:int,request:Request,db:Session=Depends(get_db)):
    from services.group_decision_binding import get_binding
    from services.workspaces import user_in_workspace
    actor=user_in_workspace(db,_user(request),request.headers.get('X-Workspace-ID',request.query_params.get('workspace_id')))
    return get_binding(db,conversation_id,actor)


@router.put('/groups/{conversation_id}/route-binding')
def set_group_route_binding(conversation_id:int,payload:dict,request:Request,db:Session=Depends(get_db)):
    from services.group_decision_binding import set_binding
    from services.workspaces import user_in_workspace
    user=user_in_workspace(db,_user(request),request.headers.get('X-Workspace-ID',request.query_params.get('workspace_id')))
    result=set_binding(db,conversation_id,user,payload)
    _audit(user,request,'decision_model.group_binding',str(conversation_id),str(result['model_id']))
    return result


@router.get("/orchestrator")
def get_decision_orchestrator(request: Request, db: Session = Depends(get_db)):
    from services import decision_orchestrator as orch
    user = _user(request)
    ws_id = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id") or 1
    return {"orchestrator": orch.get_or_init_orchestrator_state(db, int(ws_id), user["id"])}


@router.put("/orchestrator")
def update_decision_orchestrator(payload: dict, request: Request, db: Session = Depends(get_db)):
    from services import decision_orchestrator as orch
    user = _user(request)
    ws_id = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id") or 1
    state = orch.save_orchestrator_state(db, int(ws_id), user["id"], payload or {})
    _audit(user, request, "decision_orchestrator.update", "decision_orchestrator",
           "on" if state.get("enabled") else "off")
    return {"ok": True, "orchestrator": state}


@router.post("/orchestrator/preview")
def preview_decision_orchestrator(payload: dict, request: Request, db: Session = Depends(get_db)):
    from services import decision_orchestrator as orch
    user = _user(request)
    ws_id = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id") or 1
    return orch.preview_model_selection(db, int(ws_id), user["id"], payload or {}, is_admin=_admin(user))


@router.get("/audit-logs")
def get_decision_audit_logs(
    binding: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    request: Request = None,
    db: Session = Depends(get_db),
):
    from services import decision_orchestrator as orch
    user = _user(request)
    return {"logs": orch.list_audit_logs(db, user["id"], is_admin=_admin(user), binding=binding, limit=limit)}


@router.get("/finetune/base-models")
def list_finetune_base_models(request: Request, db: Session = Depends(get_db)):
    from models.knowledge_source import KnowledgeSource
    from models.tool import Tool
    from services import decision_orchestrator as orch
    user = _user(request)
    tools = db.query(Tool).order_by(Tool.id.asc()).limit(30).all()
    kb_q = db.query(KnowledgeSource)
    if not _admin(user):
        kb_q = kb_q.filter(or_(KnowledgeSource.owner_id == user["id"], KnowledgeSource.visibility == "public"))
    kbs = kb_q.order_by(KnowledgeSource.id.desc()).limit(30).all()
    return {
        "base_models": orch.BASE_MODEL_CATALOG,
        "train_methods": orch.TRAIN_METHODS,
        "capabilities": [{"id": t.id, "name": t.name, "category": getattr(t, "category", "")} for t in tools],
        "knowledge_sources": [{"id": k.id, "name": k.name, "source_type": k.source_type} for k in kbs],
    }


@router.patch("/{model_id}")
def patch_decision_model(model_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = dm.get_visible(db, model_id, user["id"], _admin(user))
        row = dm.update_metadata(db, row, payload or {})
    except dm.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except dm.DecisionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _audit(user, request, "decision_model.metadata", row.name)
    return {"ok": True, "model": row.to_dict()}


@router.post("")
def register_model(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = dm.register(db, user["id"], payload)
    except dm.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except dm.DecisionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _audit(user, request, "decision_model.register", row.name)
    return {"ok": True, "model": row.to_dict()}


@router.post("/{model_id}/bindings")
def set_binding(model_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = dm.get_visible(db, model_id, user["id"], _admin(user))
        row = dm.set_binding(db, row, (payload.get("binding") or "").strip(),
                             bool(payload.get("enabled", False)))
    except dm.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except dm.DecisionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _audit(user, request, "decision_model.binding",
           f"{row.name}:{payload.get('binding')}", "on" if payload.get("enabled") else "off")
    return {"ok": True, "model": row.to_dict()}


@router.post("/{model_id}/toggle")
def toggle_model(model_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = dm.get_visible(db, model_id, user["id"], _admin(user))
        row = dm.set_enabled(db, row, bool(payload.get("enabled", False)))
    except dm.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    _audit(user, request, "decision_model.toggle", row.name, "on" if row.enabled else "off")
    return {"ok": True, "model": row.to_dict()}


@router.post("/{model_id}/threshold")
def update_threshold(model_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = dm.get_visible(db, model_id, user["id"], _admin(user))
        row = dm.set_threshold(db, row, payload.get("threshold"))
    except dm.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except dm.DecisionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _audit(user, request, "decision_model.threshold", row.name, str(row.threshold))
    return {"ok": True, "model": row.to_dict()}


@router.post("/{model_id}/reprobe")
def reprobe(model_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = dm.get_visible(db, model_id, user["id"], _admin(user))
        out = dm.reprobe(db, row)
    except dm.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True, "model": row.to_dict(), **out}


@router.get("/{model_id}/versions")
def list_model_versions(model_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    from services import finetune_versions
    try:
        versions = finetune_versions.list_versions(
            db, model_id, user["id"], _admin(user))
    except finetune_versions.VersionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"versions": versions}


@router.post("/{model_id}/versions", status_code=201)
def register_model_version(model_id: int, payload: dict, request: Request,
                           db: Session = Depends(get_db)):
    user = _user(request)
    from services import finetune_versions
    try:
        version = finetune_versions.register_candidate(db, model_id, user["id"], payload)
    except finetune_versions.VersionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except finetune_versions.VersionInvalid as e:
        raise HTTPException(status_code=409, detail=str(e))
    _audit(user, request, "decision_model.version.register", str(version.id),
           f"model={model_id};batch={version.source_batch_id}")
    return {"ok": True, "version": version.to_dict()}


@router.post("/{model_id}/versions/{version_id}/promote")
def promote_model_version(model_id: int, version_id: int, request: Request,
                          db: Session = Depends(get_db)):
    user = _user(request)
    from services import finetune_versions
    try:
        version = finetune_versions.promote(db, model_id, version_id, user["id"])
    except finetune_versions.VersionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except finetune_versions.VersionInvalid as e:
        raise HTTPException(status_code=409, detail=str(e))
    _audit(user, request, "decision_model.version.promote", str(version.id),
           f"model={model_id};name={version.model_name}")
    return {"ok": True, "version": version.to_dict()}


@router.post("/{model_id}/versions/{version_id}/rollback")
def rollback_model_version(model_id: int, version_id: int, request: Request,
                           db: Session = Depends(get_db)):
    user = _user(request)
    from services import finetune_versions
    try:
        version = finetune_versions.rollback(db, model_id, version_id, user["id"])
    except finetune_versions.VersionNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except finetune_versions.VersionInvalid as e:
        raise HTTPException(status_code=409, detail=str(e))
    _audit(user, request, "decision_model.version.rollback", str(version.id),
           f"model={model_id};name={version.model_name}")
    return {"ok": True, "version": version.to_dict()}


# ── 微调批次（含三指标门禁）────────────────────────────────

@router.post("/finetune/consents")
def set_finetune_source_consent(payload: dict, request: Request,
                                db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = finetune.grant_source_consent(db, user["id"], payload)
    except finetune.SourceNotOwned as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _audit(user, request, "finetune.source_consent", f"{row.source_type}:{row.source_id}",
           "allowed" if row.allowed else "revoked")
    return {"ok": True, "consent": {
        "source_type": row.source_type, "source_id": row.source_id,
        "allowed": bool(row.allowed), "created_at": row.created_at.isoformat(),
    }}


@router.get("/finetune/sources")
def list_finetune_sources(domain_id: int, request: Request,
                          db: Session = Depends(get_db)):
    user = _user(request)
    try:
        return finetune.training_sources(db, user["id"], domain_id)
    except finetune.SourceNotOwned as e:
        raise HTTPException(status_code=404, detail=str(e))

@router.get("/finetune/batches")
def list_batches(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    return {"batches": finetune.list_batches(db, user["id"], _admin(user))}


@router.get("/finetune/preflight")
def finetune_preflight(request: Request):
    _user(request)
    from services.finetune_runtime import preflight
    return {"preflight": preflight()}


@router.post("/finetune/batches")
def create_batch(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = finetune.create_batch(db, user["id"], payload)
    except finetune.DomainNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except finetune.FinetuneDisabled as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _audit(user, request, "finetune.create", row.task_name, row.gate_verdict)
    return {"ok": True, "batch": row.to_dict()}


@router.post("/finetune/batches/{batch_id}/dataset")
def create_batch_dataset(batch_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        row = finetune.create_dataset(db, user["id"], batch_id)
        dataset = finetune.get_dataset(db, user["id"], batch_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except finetune.FinetuneDisabled as e:
        raise HTTPException(status_code=403, detail=str(e))
    except finetune.DatasetEmpty as e:
        raise HTTPException(status_code=400, detail=str(e))
    except finetune.ConsentRevoked as e:
        raise HTTPException(status_code=409, detail=str(e))
    _audit(user, request, "finetune.dataset.create", str(batch_id),
           f"samples={dataset['manifest'].get('sample_count', 0)}")
    return {"ok": True, "batch_id": row.id, "dataset": dataset}


@router.post("/finetune/batches/{batch_id}/train", status_code=202)
def queue_training(batch_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        # Snapshot creation and preflight are repeated at the execution boundary;
        # client-supplied provenance, hardware, and metric values are never trusted.
        finetune.create_dataset(db, user["id"], batch_id)
        row = finetune.queue_training(db, user["id"], batch_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except finetune.FinetuneDisabled as e:
        raise HTTPException(status_code=403, detail=str(e))
    except finetune.DatasetEmpty as e:
        raise HTTPException(status_code=400, detail=str(e))
    except finetune.TrainingUnavailable as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except finetune.ConsentRevoked as e:
        raise HTTPException(status_code=409, detail=str(e))
    _audit(user, request, "finetune.training.queue", str(batch_id), row.status)
    return {"ok": True, "batch": row.to_dict()}


@router.post("/finetune/batches/{batch_id}/evaluate", status_code=202)
def queue_finetune_evaluation(batch_id: int, payload: dict, request: Request,
                              db: Session = Depends(get_db)):
    user = _user(request)
    unknown = set(payload) - {"evaluation_set_ids"}
    if unknown:
        raise HTTPException(status_code=400, detail="只能选择冻结回放集；模型与指标均由服务端确定")
    try:
        from services import finetune_evaluation
        row = finetune_evaluation.queue_evaluation(
            db, user["id"], batch_id, payload.get("evaluation_set_ids", []))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except finetune.ConsentRevoked as e:
        raise HTTPException(status_code=409, detail=str(e))
    except finetune_evaluation.EvaluationInvalid as e:
        raise HTTPException(status_code=409, detail=str(e))
    _audit(user, request, "finetune.evaluation.queue", str(batch_id),
           row.base_model)
    return {"ok": True, "batch": row.to_dict()}


@router.get("/finetune/evaluation-sets")
def list_finetune_evaluation_sets(domain_id: int, request: Request,
                                 db: Session = Depends(get_db)):
    user = _user(request)
    from models.rsi import GoldenSet
    rows = db.query(GoldenSet).filter(
        GoldenSet.owner_id == user["id"],
        or_(GoldenSet.domain_id == domain_id, GoldenSet.domain_id.is_(None)),
        GoldenSet.kind == "decision_eval",
    ).order_by(GoldenSet.id.desc()).all()
    prefix = f"decision-eval:{user['id']}:"
    return {"evaluation_sets": [{**row.to_dict(), "domain_id": row.domain_id,
                                  "unbound": row.domain_id is None,
                                  "name": row.name.removeprefix(prefix)}
                                for row in rows]}


@router.post("/finetune/evaluation-sets", status_code=201)
def create_finetune_evaluation_set(payload: dict, request: Request,
                                   db: Session = Depends(get_db)):
    user = _user(request)
    from services import finetune_evaluation
    from services import rsi_service
    unknown = set(payload) - {"name", "cases", "domain_id"}
    if unknown:
        raise HTTPException(status_code=400, detail="只接受域、评测集名称和分类样例")
    name = payload.get("name")
    try:
        try:
            domain_id = int(payload.get("domain_id"))
        except (TypeError, ValueError):
            raise finetune_evaluation.EvaluationInvalid("必须选择微调评测所属域") from None
        from models.domain import Domain
        domain = db.query(Domain).filter_by(id=domain_id, owner_id=user["id"]).first()
        if domain is None:
            raise HTTPException(status_code=404, detail="域不存在")
        if not domain.finetune_enabled:
            raise HTTPException(status_code=403, detail="该域尚未显式开启微调评测")
        max_name_length = 128 - len(f"decision-eval:{user['id']}:")
        if (not isinstance(name, str) or not name.strip()
                or len(name.strip()) > max_name_length):
            raise finetune_evaluation.EvaluationInvalid(
                f"评测集名称须为 1 到 {max_name_length} 个字符")
        finetune_evaluation.validate_replay_cases(payload.get("cases"), 0)
        row = rsi_service.create_golden_set(
            db, name=f"decision-eval:{user['id']}:{name.strip()}",
            cases=payload["cases"], kind="decision_eval", owner_id=user["id"],
            domain_id=domain.id)
        row = rsi_service.freeze_golden_set(db, row.id, actor=user["id"])
    except finetune_evaluation.EvaluationInvalid as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 — map uniqueness/data validation safely
        db.rollback()
        raise HTTPException(status_code=400, detail="评测集无法保存；请更换名称后重试") from e
    _audit(user, request, "finetune.evaluation_set.create", str(row.id),
           f"cases={len(payload['cases'])}")
    return {"ok": True, "evaluation_set": {**row.to_dict(),
                                              "domain_id": row.domain_id,
                                              "unbound": False,
                                              "name": name.strip()}}


@router.post("/finetune/evaluation-sets/{set_id}/assign-domain")
def assign_legacy_finetune_evaluation_set(set_id: int, payload: dict, request: Request,
                                          db: Session = Depends(get_db)):
    user = _user(request)
    if set(payload) != {"domain_id"}:
        raise HTTPException(status_code=400, detail="只接受目标域编号")
    try:
        domain_id = int(payload.get("domain_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="domain_id 必须为正整数") from None
    from models.domain import Domain
    from models.rsi import GoldenSet
    domain = db.query(Domain).filter_by(id=domain_id, owner_id=user["id"]).first()
    if domain is None:
        raise HTTPException(status_code=404, detail="域不存在")
    if not domain.finetune_enabled:
        raise HTTPException(status_code=403, detail="该域尚未显式开启微调评测")
    row = db.query(GoldenSet).filter_by(
        id=set_id, owner_id=user["id"], kind="decision_eval", domain_id=None,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="未绑定域的旧版评测集不存在或已归属其他域")
    row.domain_id = domain.id
    db.commit()
    _audit(user, request, "finetune.evaluation_set.assign_domain", str(row.id),
           f"domain_id={domain.id}")
    prefix = f"decision-eval:{user['id']}:"
    return {"ok": True, "evaluation_set": {**row.to_dict(), "domain_id": row.domain_id,
                                              "unbound": False,
                                              "name": row.name.removeprefix(prefix)}}


@router.get("/finetune/evaluation-candidates")
def list_finetune_evaluation_candidates(
        domain_id: int, request: Request, limit: int = Query(default=50, ge=1, le=100),
        before_id: int | None = Query(default=None, ge=1), db: Session = Depends(get_db)):
    user = _user(request)
    from models.domain import Domain
    domain = db.query(Domain).filter_by(id=domain_id, owner_id=user["id"]).first()
    if domain is None:
        raise HTTPException(status_code=404, detail="域不存在")
    if not domain.finetune_enabled:
        raise HTTPException(status_code=403, detail="该域尚未显式开启微调评测")
    from services.finetune_history import list_candidates
    return list_candidates(db, owner_id=user["id"], domain_id=domain.id,
                           limit=limit, before_id=before_id)


@router.post("/finetune/training-labels")
def save_finetune_training_label(payload: dict, request: Request,
                                 db: Session = Depends(get_db)):
    user = _user(request)
    if set(payload) != {"domain_id", "source_message_id", "intent_label"}:
        raise HTTPException(status_code=400, detail="必须提供训练域、来源消息和人工决策标签")
    try:
        domain_id = int(payload["domain_id"])
        source_message_id = int(payload["source_message_id"])
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="训练域和来源消息编号必须是正整数") from None
    if domain_id <= 0 or source_message_id <= 0:
        raise HTTPException(status_code=400, detail="训练域和来源消息编号必须是正整数")
    from services.finetune_history import save_training_label
    try:
        label = save_training_label(
            db, owner_id=user["id"], domain_id=domain_id,
            source_message_id=source_message_id,
            intent_label=str(payload["intent_label"] or ""),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    _audit(user, request, "finetune.training_label.create", str(label.id),
           f"domain_id={domain_id};source_message_id={source_message_id};label={label.intent_label}")
    return {"ok": True, "training_label": {
        "id": label.id, "domain_id": label.domain_id,
        "source_message_id": label.source_message_id,
        "intent_label": label.intent_label,
    }}


@router.get("/finetune/batches/{batch_id}/dataset")
def read_batch_dataset(batch_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        dataset = finetune.get_dataset(db, user["id"], batch_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except finetune.ConsentRevoked as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"batch_id": int(batch_id), "dataset": dataset}


# ── 环境参谋（只读画像 + 方案）─────────────────────────────

@router.get("/advisor")
def advisor(request: Request):
    _user(request)
    profile = env_advisor.probe()
    return {"profile": profile, "plans": env_advisor.plans(profile)}
