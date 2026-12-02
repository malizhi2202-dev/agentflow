"""Owner-scoped deployment versions for evaluated decision-model adapters."""
from __future__ import annotations

import copy
import os
import re

from sqlalchemy.orm import Session

from models.decision import DecisionModel, DecisionModelVersion, FinetuneBatch
from models.domain import Domain
from services import finetune
from time_utils import utcnow


class VersionNotFound(LookupError):
    pass


class VersionInvalid(ValueError):
    pass


def _model_config(model: DecisionModel) -> dict:
    return {
        "name": model.name, "track": model.track, "kind": model.kind,
        "base_url": model.base_url, "api_key_encrypted": model.api_key_encrypted,
        "bindings": list(model.bindings or []), "threshold": model.threshold,
        "enabled": bool(model.enabled),
    }


def _apply_model_config(model: DecisionModel, config: dict) -> None:
    model.name = config["name"]
    model.track = config["track"]
    model.kind = config.get("kind") or ""
    model.base_url = config.get("base_url")
    model.api_key_encrypted = config.get("api_key_encrypted") or ""
    model.bindings = list(config.get("bindings") or [])
    model.threshold = float(config.get("threshold", 0.6))
    model.enabled = bool(config.get("enabled", True))
    model.health = "healthy"
    model.updated_at = utcnow()


def _probe_served_model(model: DecisionModel, served_model_name: str) -> bool:
    """Confirm that the configured compatible endpoint accepts the candidate name."""
    from types import SimpleNamespace
    from services.decision_inference import _client, _completion

    candidate = SimpleNamespace(
        name=served_model_name, base_url=model.base_url,
        api_key_encrypted=model.api_key_encrypted, health="unprobed",
        latency_p95_ms=None, updated_at=None,
    )
    try:
        with _client() as client:
            result = _completion(client, candidate, [
                {"role": "system", "content": "Reply with a JSON object only."},
                {"role": "user", "content": "Return exactly {\"ok\":true}."},
            ], max_tokens=16)
        return result.get("ok") is True
    except Exception:
        return False


def _owned_model(db: Session, decision_model_id: int, owner_id: str) -> DecisionModel:
    row = db.query(DecisionModel).filter_by(
        id=int(decision_model_id), owner_id=owner_id,
    ).with_for_update().first()
    if row is None:
        raise VersionNotFound("决策模型不存在")
    return row


def list_versions(db: Session, decision_model_id: int, owner_id: str,
                  is_admin: bool = False) -> list[dict]:
    model = db.query(DecisionModel).filter_by(id=int(decision_model_id)).first()
    if model is None or (not is_admin and model.owner_id != owner_id):
        raise VersionNotFound("决策模型不存在")
    rows = db.query(DecisionModelVersion).filter_by(
        decision_model_id=model.id,
    ).order_by(DecisionModelVersion.id.asc()).all()
    return [row.to_dict() for row in rows]


def _batch_for_registration(db: Session, batch_id: int, owner_id: str) -> FinetuneBatch:
    batch = db.query(FinetuneBatch).filter_by(
        id=int(batch_id), owner_id=owner_id,
    ).with_for_update().first()
    if batch is None:
        raise VersionNotFound("微调批次不存在")
    domain = db.query(Domain).filter_by(
        id=batch.domain_id, owner_id=owner_id,
    ).with_for_update().first()
    if domain is None:
        raise VersionNotFound("微调批次不存在")
    if not domain.finetune_enabled:
        raise VersionInvalid("该域微调授权已关闭")
    manifest = batch.source_manifest_json or {}
    from services.finetune_dataset import snapshot_sources_currently_allowed
    if (batch.cancel_requested_at is not None
            or int(manifest.get("sample_count", 0) or 0) <= 0
            or not manifest.get("training_label_ids")
            or not snapshot_sources_currently_allowed(
                db, owner_id, int(batch.domain_id), manifest)):
        raise VersionInvalid("训练来源授权或人工标签已失效，不能登记该模型版本")
    artifact = (batch.training_artifact_dir or "").strip()
    if not artifact or not os.path.isdir(artifact):
        raise VersionInvalid("微调产物目录不存在")
    if (not os.path.isfile(os.path.join(artifact, "adapter_config.json"))
            or not any(name.startswith("adapter_model.") for name in os.listdir(artifact))):
        raise VersionInvalid("微调产物缺少有效 adapter 配置或权重")
    if batch.status not in ("trained", "evaluated") or batch.evaluation_status != "completed":
        raise VersionInvalid("必须先完成真实模型评测才能登记版本")
    verdict, reason = finetune.gate(batch.acc, batch.ece, batch.hw_ok, batch.agree)
    if verdict != "promote" or batch.gate_verdict != "promote":
        raise VersionInvalid(reason)
    if not batch.evaluation_report_json:
        raise VersionInvalid("评测报告缺失，不能登记版本")
    if not re.fullmatch(r"[0-9a-f]{64}", batch.fingerprint or ""):
        raise VersionInvalid("数据集指纹缺失或格式无效，不能登记版本")
    return batch


def register_candidate(db: Session, decision_model_id: int, owner_id: str,
                       payload: dict) -> DecisionModelVersion:
    unknown = set(payload) - {"batch_id", "served_model_name"}
    if unknown:
        raise VersionInvalid("只接受批次编号和已部署模型名称")
    try:
        batch_id = int(payload.get("batch_id"))
    except (TypeError, ValueError):
        raise VersionInvalid("batch_id 必须是有效编号") from None
    if batch_id <= 0:
        raise VersionInvalid("batch_id 必须是正整数")
    served_name = payload.get("served_model_name")
    if (not isinstance(served_name, str) or not served_name.strip()
            or len(served_name.strip()) > 128):
        raise VersionInvalid("served_model_name 须为 1 到 128 个字符")
    served_name = served_name.strip()

    model = _owned_model(db, decision_model_id, owner_id)
    batch = _batch_for_registration(db, batch_id, owner_id)
    if model.domain_id != batch.domain_id:
        raise VersionInvalid("决策模型与微调批次必须属于同一域")
    if (not model.base_url or model.health != "healthy" or not model.enabled
            or "route" not in (model.bindings or [])):
        raise VersionInvalid("目标必须是已启用并通过探测的路由决策模型")
    from services.decision_inference import _eligible_model
    selected = _eligible_model(db, owner_id, model.domain_id, "route")
    if selected is None or selected.id != model.id:
        raise VersionInvalid("目标模型当前没有被路由实际选中；请先调整路由绑定")
    if served_name == model.name:
        raise VersionInvalid("新版本名称必须与当前生产版本不同")
    if db.query(DecisionModelVersion).filter_by(
            decision_model_id=model.id, source_batch_id=batch.id).first():
        raise VersionInvalid("该微调批次已为此决策模型登记版本")
    if db.query(DecisionModelVersion).filter_by(
            decision_model_id=model.id, model_name=served_name).first():
        raise VersionInvalid("该服务模型名称已在此模型版本历史中使用")
    if not _probe_served_model(model, served_name):
        raise VersionInvalid("端点未能以该模型名称完成探测；请先部署 LoRA 并确认服务可用")

    current_config = _model_config(model)
    current_config["name"] = served_name
    report = copy.deepcopy(batch.evaluation_report_json or {})
    report.update({"accuracy": batch.acc, "ece": batch.ece, "agreement": batch.agree})
    version = DecisionModelVersion(
        decision_model_id=model.id, domain_id=int(batch.domain_id), owner_id=owner_id,
        source_batch_id=batch.id, kind="finetuned", model_name=served_name,
        model_config_json=current_config, base_model=batch.base_model,
        recipe_json={"engine": batch.engine, "finetuning_type": "lora",
                     "rank": 16, "alpha": 32, "epochs": 1},
        fingerprint=batch.fingerprint, metrics_json=report,
        state="candidate", created_at=utcnow(),
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


def _locked_version(db: Session, decision_model_id: int, version_id: int,
                    owner_id: str) -> tuple[DecisionModel, DecisionModelVersion]:
    model = db.query(DecisionModel).filter_by(
        id=int(decision_model_id), owner_id=owner_id,
    ).with_for_update().first()
    version = db.query(DecisionModelVersion).filter_by(
        id=int(version_id), decision_model_id=int(decision_model_id), owner_id=owner_id,
    ).with_for_update().first()
    if model is None or version is None:
        raise VersionNotFound("决策模型版本不存在")
    if version.domain_id != model.domain_id:
        raise VersionInvalid("模型版本与目标域不一致")
    return model, version


def _probe_version(version: DecisionModelVersion) -> bool:
    from types import SimpleNamespace
    from services.decision_inference import _client, _completion

    config = version.model_config_json or {}
    candidate = SimpleNamespace(
        name=version.model_name, base_url=config.get("base_url"),
        api_key_encrypted=config.get("api_key_encrypted") or "",
        health="unprobed", latency_p95_ms=None, updated_at=None,
    )
    try:
        with _client() as client:
            result = _completion(client, candidate, [
                {"role": "system", "content": "Reply with a JSON object only."},
                {"role": "user", "content": "Return exactly {\"ok\":true}."},
            ], max_tokens=16)
        return result.get("ok") is True
    except Exception:
        return False


def promote(db: Session, decision_model_id: int, version_id: int,
            owner_id: str) -> DecisionModelVersion:
    model, version = _locked_version(db, decision_model_id, version_id, owner_id)
    if version.kind != "finetuned" or version.state != "candidate":
        raise VersionInvalid("只能晋级尚未上线的微调候选版本")
    batch = _batch_for_registration(db, int(version.source_batch_id or 0), owner_id)
    if batch.domain_id != model.domain_id:
        raise VersionInvalid("微调批次与决策模型不属于同一域")
    if not _probe_version(version):
        raise VersionInvalid("候选版本当前无法通过生产端点探测，未执行切换")

    versions = db.query(DecisionModelVersion).filter_by(
        decision_model_id=model.id,
    ).with_for_update().all()
    production = next((item for item in versions if item.state == "production"), None)
    if production is None:
        baseline = DecisionModelVersion(
            decision_model_id=model.id, domain_id=int(model.domain_id), owner_id=owner_id,
            source_batch_id=None, kind="baseline", model_name=model.name,
            model_config_json=_model_config(model), base_model=model.kind or "",
            recipe_json={"kind": "preexisting_production"}, fingerprint="",
            metrics_json=None, state="retired", created_at=utcnow(), promoted_at=utcnow(),
        )
        db.add(baseline)
    elif production.id != version.id:
        production.state = "retired"
    now = utcnow()
    _apply_model_config(model, version.model_config_json or {})
    version.state = "production"
    version.promoted_at = now
    for item in versions:
        if item.id != version.id and item.state == "production":
            item.state = "retired"
    db.commit()
    db.refresh(version)
    return version


def rollback(db: Session, decision_model_id: int, version_id: int,
             owner_id: str) -> DecisionModelVersion:
    model, version = _locked_version(db, decision_model_id, version_id, owner_id)
    if version.state != "retired":
        raise VersionInvalid("回滚目标必须是曾经上线的历史版本")
    if not _probe_version(version):
        raise VersionInvalid("历史版本当前无法通过端点探测，未执行回滚")
    versions = db.query(DecisionModelVersion).filter_by(
        decision_model_id=model.id,
    ).with_for_update().all()
    for item in versions:
        if item.state == "production":
            item.state = "retired"
    _apply_model_config(model, version.model_config_json or {})
    version.state = "production"
    version.promoted_at = utcnow()
    db.commit()
    db.refresh(version)
    return version
