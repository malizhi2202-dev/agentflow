"""微调批次与三指标门禁（P4 · 原型 6.24）。

HTTP 调用方只能登记批次；硬件结果、数据来源和评测指标由服务端流程写入，不能由调用方伪造。
门禁口径 AC-C2：准确率 ≥80% 且 ECE ≤0.05；完整自测还需基线一致率。
"""
from __future__ import annotations
from time_utils import utcnow

import datetime
import math

from sqlalchemy.orm import Session

from models.domain import Domain
from models.decision import FinetuneBatch
from services.finetune_dataset import (
    ConsentRevoked, DatasetAccessDenied, SourceNotOwned, build_dataset_snapshot,
    list_training_sources, set_source_consent, snapshot_sources_currently_allowed,
)
from services.finetune_runtime import preflight, validate_base_model
from time_utils import utcnow

ECE_MAX = 0.05          # 原型门槛：ECE > 0.05 拒绝切产
ACC_MIN = 80.0          # AC-C2：生产模型准确率下限（百分数）


def _now() -> datetime.datetime:
    return utcnow()


def gate(acc: float | None, ece: float | None, hw_ok: bool,
         agree: float | None = None) -> tuple[str, str]:
    """返回 (verdict, reason)。判定顺序：硬件 → 准确率 → ECE（每条都写给用户看的原因）。"""
    if not hw_ok:
        return "blocked", "硬件预检未通过：不允许开跑/切产"
    if acc is None or ece is None or agree is None:
        return "blocked", "缺三指标自测（准确率 / ECE / 与基线一致率）：机器批次不能凭训练完成就切产"
    if acc < ACC_MIN:
        return "blocked", f"准确率 {acc:.1f}% < 门槛 {ACC_MIN:.0f}% · 服务端拒绝（AC-C2）"
    if ece > ECE_MAX:
        return "blocked", f"ECE {ece:.3f} > 门槛 {ECE_MAX:.3f} · 服务端拒绝（AC-C2）"
    return "promote", "过门槛：评测通过 · 等待版本登记与晋级操作（AC-B5 未接入）"


class DomainNotFound(LookupError):
    pass


class FinetuneDisabled(PermissionError):
    pass


class DatasetEmpty(ValueError):
    pass


class TrainingUnavailable(ValueError):
    pass


def list_batches(db: Session, owner_id: str, is_admin: bool = False) -> list[dict]:
    q = db.query(FinetuneBatch)
    if not is_admin:
        q = q.filter(FinetuneBatch.owner_id == owner_id)
    return [b.to_dict() for b in q.order_by(FinetuneBatch.id.desc()).all()]


def record_evaluation(db: Session, *, owner_id: str, batch_id: int,
                      hw_ok: bool, acc: float | None, ece: float | None,
                      agree: float | None) -> FinetuneBatch:
    """Persist results produced by a trusted server-side preflight/evaluator."""
    row = db.query(FinetuneBatch).filter_by(id=batch_id, owner_id=owner_id).first()
    if row is None:
        raise LookupError("微调批次不存在")
    if not isinstance(hw_ok, bool):
        raise ValueError("hw_ok 必须是服务端硬件预检布尔结果")
    values = {"acc": (acc, 0, 100), "ece": (ece, 0, 1), "agree": (agree, 0, 100)}
    normalized: dict[str, float | None] = {}
    for name, (value, low, high) in values.items():
        if value is None:
            normalized[name] = None
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} 必须是数值") from None
        if not math.isfinite(number) or not low <= number <= high:
            raise ValueError(f"{name} 超出有效范围")
        normalized[name] = number
    row.hw_ok = hw_ok
    row.acc = normalized["acc"]
    row.ece = normalized["ece"]
    row.agree = normalized["agree"]
    row.status = "evaluated"
    row.gate_verdict, row.gate_reason = gate(
        row.acc, row.ece, row.hw_ok, row.agree,
    )
    row.created_at = row.created_at or utcnow()
    db.commit(); db.refresh(row)
    return row


def create_batch(db: Session, owner_id: str, payload: dict) -> FinetuneBatch:
    """Register a draft only. Client data cannot claim preflight, provenance or evaluation."""
    allowed = {"task_name", "domain_id", "base_model", "train_method", "recipe"}
    forged_fields = set(payload) - allowed
    if forged_fields:
        raise ValueError("数据来源、硬件预检和评测结果只能由服务端流程生成")
    name = (payload.get("task_name") or "").strip()
    if not name:
        raise ValueError("task_name 不能为空")
    train_method = str(payload.get("train_method") or "lora").strip().lower()
    if train_method not in ("lora", "qlora", "sft", "dpo"):
        raise ValueError("train_method 必须是 lora / qlora / sft / dpo 之一")
    raw_recipe = payload.get("recipe")
    recipe: dict | None = None
    cap_count = 0
    kb_count = 0
    if raw_recipe is not None:
        if not isinstance(raw_recipe, dict):
            raise ValueError("recipe 必须是对象")
        caps = [int(x) for x in (raw_recipe.get("capability_ids") or []) if str(x).isdigit()]
        kbs = [int(x) for x in (raw_recipe.get("knowledge_source_ids") or []) if str(x).isdigit()]
        mems = [int(x) for x in (raw_recipe.get("memory_ids") or []) if str(x).isdigit()]
        weights = raw_recipe.get("weights") if isinstance(raw_recipe.get("weights"), dict) else {"capabilities": 30, "knowledge": 35, "memories": 35}
        recipe = {"capability_ids": caps, "knowledge_source_ids": kbs, "memory_ids": mems, "weights": weights}
        cap_count = len(caps)
        kb_count = len(kbs)
    try:
        domain_id = int(payload.get("domain_id"))
    except (TypeError, ValueError):
        raise ValueError("domain_id 必须指定训练数据所属域") from None
    domain = db.query(Domain).filter(
        Domain.id == domain_id, Domain.owner_id == owner_id,
    ).first()
    if domain is None:
        raise DomainNotFound("域不存在")
    if not domain.finetune_enabled:
        raise FinetuneDisabled("该域尚未显式开启微调，请由域 Owner 在域策略中开启")
    verdict, reason = gate(None, None, False, None)
    row = FinetuneBatch(
        owner_id=owner_id, domain_id=domain_id, task_name=name,
        base_model=(payload.get("base_model") or "").strip(),
        train_method=train_method,
        recipe_json=recipe,
        data_sessions=0, data_memories=0,
        data_capabilities=cap_count, data_knowledge=kb_count,
        fingerprint="", engine="", hw_ok=False, status="registered",
        acc=None, ece=None, agree=None,
        gate_verdict=verdict, gate_reason=reason,
        created_at=_now(),
    )
    db.add(row); db.commit(); db.refresh(row)
    return row


def create_dataset(db: Session, owner_id: str, batch_id: int) -> FinetuneBatch:
    """Create one immutable, redacted training snapshot for an owned batch."""
    row = db.query(FinetuneBatch).filter_by(id=int(batch_id), owner_id=owner_id).first()
    if row is None:
        raise LookupError("微调批次不存在")
    domain = db.query(Domain).filter_by(id=row.domain_id, owner_id=owner_id).first()
    if domain is None:
        raise LookupError("微调批次不存在")
    if not domain.finetune_enabled:
        raise FinetuneDisabled("该域微调授权已关闭")
    if row.cancel_requested_at is not None and row.status in ("queued", "running"):
        raise ConsentRevoked("旧训练仍在停止；结束后再生成新数据集")
    if row.dataset_jsonl is not None:
        if snapshot_sources_currently_allowed(
                db, owner_id, int(row.domain_id), row.source_manifest_json):
            return row
        row.dataset_jsonl = None
        row.source_manifest_json = None
        row.data_sessions = 0
        row.data_memories = 0
        row.fingerprint = ""
        row.cancel_requested_at = None
        if row.status not in ("queued", "running"):
            row.status = "registered"
        db.commit()
    try:
        snapshot = build_dataset_snapshot(db, int(row.domain_id), owner_id)
    except DatasetAccessDenied as exc:
        if db.query(Domain).filter_by(id=row.domain_id, owner_id=owner_id).first() is None:
            raise LookupError("微调批次不存在") from exc
        raise FinetuneDisabled(str(exc)) from exc
    if snapshot["data_sessions"] == 0:
        raise DatasetEmpty("当前域没有已授权且经人工标注意图的历史样本；先授权来源并保存训练标签")
    row.dataset_jsonl = snapshot["jsonl"]
    row.source_manifest_json = snapshot["manifest"]
    row.data_sessions = snapshot["data_sessions"]
    row.data_memories = snapshot["data_memories"]
    row.fingerprint = snapshot["fingerprint"]
    if row.status not in ("queued", "running"):
        row.cancel_requested_at = None
        row.training_error = ""
    db.commit()
    db.refresh(row)
    return row


def queue_training(db: Session, owner_id: str, batch_id: int) -> FinetuneBatch:
    """Queue a local LoRA run only after fresh owner/domain and machine checks."""
    row = db.query(FinetuneBatch).filter_by(id=int(batch_id), owner_id=owner_id).with_for_update().first()
    if row is None:
        raise LookupError("微调批次不存在")
    domain = db.query(Domain).filter_by(id=row.domain_id, owner_id=owner_id).first()
    if domain is None:
        raise LookupError("微调批次不存在")
    if not domain.finetune_enabled:
        raise FinetuneDisabled("该域微调授权已关闭")
    if row.status in ("queued", "running"):
        return row
    if row.status == "trained" or row.status == "evaluated":
        raise ValueError("该批次已训练完成；请创建新批次以保留版本血缘")
    if not row.dataset_jsonl or int((row.source_manifest_json or {}).get("sample_count", 0)) <= 0:
        raise DatasetEmpty("请先构造并检查当前批次的域内数据集")
    if row.cancel_requested_at is not None or not snapshot_sources_currently_allowed(
            db, owner_id, int(row.domain_id), row.source_manifest_json):
        raise ConsentRevoked("训练来源授权已撤回；请重新生成数据集")
    if not validate_base_model(row.base_model):
        raise ValueError("基座必须是有效模型 ID；本机模型路径需位于 AGENTFLOW_MODEL_ROOT 内")
    environment = preflight()
    if not environment.get("prerequisites_met"):
        raise TrainingUnavailable("本机训练前置检查未通过：" + "；".join(environment.get("reasons") or []))
    row.status = "queued"
    row.training_error = ""
    row.training_finished_at = None
    row.gate_verdict = "blocked"
    row.gate_reason = "训练排队中；完成真实评测前不能切生产"
    db.commit()
    db.refresh(row)
    return row


def grant_source_consent(db: Session, owner_id: str, payload: dict):
    try:
        source_id = int(payload.get("source_id"))
    except (TypeError, ValueError):
        raise ValueError("source_id 必须是有效 ID") from None
    if not isinstance(payload.get("allowed"), bool):
        raise ValueError("allowed 必须是布尔值")
    return set_source_consent(db, owner_id, str(payload.get("source_type") or ""),
                              source_id, payload["allowed"])


def training_sources(db: Session, owner_id: str, domain_id: int) -> dict:
    return list_training_sources(db, owner_id, domain_id)


def get_dataset(db: Session, owner_id: str, batch_id: int) -> dict:
    """Return an existing redacted snapshot only to the batch owner."""
    row = db.query(FinetuneBatch).filter_by(id=int(batch_id), owner_id=owner_id).first()
    if row is None:
        raise LookupError("微调批次或数据集不存在")
    if row.dataset_jsonl is None:
        if row.cancel_requested_at is not None:
            raise ConsentRevoked("训练授权已撤回；原数据快照已清除")
        raise LookupError("微调批次或数据集不存在")
    domain = db.query(Domain).filter_by(id=row.domain_id, owner_id=owner_id).first()
    if domain is None:
        raise LookupError("微调批次或数据集不存在")
    if not domain.finetune_enabled:
        raise ConsentRevoked("训练域授权已关闭；数据集不可导出")
    if not snapshot_sources_currently_allowed(
            db, owner_id, int(row.domain_id), row.source_manifest_json):
        raise ConsentRevoked("训练来源授权已撤回；数据集不可导出")
    return {
        "jsonl": row.dataset_jsonl,
        "manifest": row.source_manifest_json or {},
        "fingerprint": row.fingerprint,
        "data_sessions": row.data_sessions,
        "data_memories": row.data_memories,
    }
