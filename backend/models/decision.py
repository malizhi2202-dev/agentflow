"""决策模型 / 微调批次的 ORM 模型（P4：小模型决策面，先落表再谈能力）。

命名口径（原型 6.23）：轨道 = `local`（本机/llama.cpp/MLX）或 `cloud`（云 API 备轨）；
用途绑定三档独立开关（route / chat_triage / simple_task），**默认全关**——未绑定即直通。
健康态只有探测得出的三种：`healthy` / `degraded` / `unprobed`（没探测过就写 unprobed，不假装健康）。
"""
from time_utils import utcnow
import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models import Base

BINDINGS = ("route", "chat_triage", "simple_task")
HEALTH_STATES = ("healthy", "degraded", "unprobed")
GATE_VERDICTS = ("promote", "blocked")


class DecisionModel(Base):
    __tablename__ = "decision_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    domain_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    track: Mapped[str] = mapped_column(String(16), default="local")
    kind: Mapped[str] = mapped_column(String(64), default="")
    base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    api_key_encrypted: Mapped[str] = mapped_column(String(2048), default="", nullable=False)
    health: Mapped[str] = mapped_column(String(16), default="unprobed")
    latency_p95_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    probe_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    threshold: Mapped[float] = mapped_column(Float, default=0.6)
    escalated: Mapped[int] = mapped_column(Integer, default=0)
    fallback: Mapped[int] = mapped_column(Integer, default=0)
    bindings: Mapped[list] = mapped_column(JSON, default=list)   # 已开启的用途
    purpose: Mapped[str] = mapped_column(Text, default="", nullable=False)
    scene_tags: Mapped[list] = mapped_column(JSON, default=list)
    auto_selectable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "owner_id": self.owner_id, "domain_id": self.domain_id,
            "name": self.name, "track": self.track, "kind": self.kind,
            "base_url": self.base_url,
            "api_key_configured": bool(self.api_key_encrypted),
            "health": self.health, "latency_p95_ms": self.latency_p95_ms,
            "probe_latency_ms": self.probe_latency_ms,
            "threshold": self.threshold, "escalated": self.escalated, "fallback": self.fallback,
            "bindings": list(self.bindings or []),
            "purpose": self.purpose or "",
            "scene_tags": list(self.scene_tags or []),
            "auto_selectable": bool(self.auto_selectable),
            "enabled": bool(self.enabled),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class FinetuneBatch(Base):
    __tablename__ = "finetune_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    domain_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    task_name: Mapped[str] = mapped_column(String(128), nullable=False)
    base_model: Mapped[str] = mapped_column(String(128), default="")
    train_method: Mapped[str] = mapped_column(String(24), default="lora", nullable=False)
    recipe_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    data_sessions: Mapped[int] = mapped_column(Integer, default=0)
    data_memories: Mapped[int] = mapped_column(Integer, default=0)
    data_capabilities: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    data_knowledge: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), default="")
    # Sensitive, already-redacted snapshot and source IDs stay in the owner-only table.
    # Deliberately omitted from to_dict(); callers use dedicated owner-scoped APIs.
    dataset_jsonl: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_manifest_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    engine: Mapped[str] = mapped_column(String(128), default="")
    hw_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(24), default="draft")
    acc: Mapped[float | None] = mapped_column(Float, nullable=True)
    ece: Mapped[float | None] = mapped_column(Float, nullable=True)
    agree: Mapped[float | None] = mapped_column(Float, nullable=True)
    training_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    training_started_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    training_finished_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    training_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cancel_requested_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    # Local path is private runtime metadata: never include it in the API serializer.
    training_artifact_dir: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluation_status: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    evaluation_set_ids_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    evaluation_report_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    evaluation_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    gate_verdict: Mapped[str] = mapped_column(String(16), default="blocked")
    gate_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "domain_id": self.domain_id,
            "task_name": self.task_name, "base_model": self.base_model,
            "train_method": self.train_method or "lora",
            "recipe": self.recipe_json or {},
            "data_sessions": self.data_sessions, "data_memories": self.data_memories,
            "data_capabilities": int(self.data_capabilities or 0),
            "data_knowledge": int(self.data_knowledge or 0),
            "fingerprint": self.fingerprint, "engine": self.engine, "hw_ok": bool(self.hw_ok),
            "status": self.status, "acc": self.acc, "ece": self.ece, "agree": self.agree,
            "training_attempts": self.training_attempts,
            "training_started_at": self.training_started_at.isoformat() if self.training_started_at else None,
            "training_finished_at": self.training_finished_at.isoformat() if self.training_finished_at else None,
            "training_error": self.training_error,
            "training_artifact_ready": bool(self.training_artifact_dir),
            "evaluation_status": self.evaluation_status,
            "evaluation_set_ids": list(self.evaluation_set_ids_json or []),
            "evaluation_report": self.evaluation_report_json,
            "evaluation_error": self.evaluation_error,
            "evaluated_at": self.evaluated_at.isoformat() if self.evaluated_at else None,
            "gate_verdict": self.gate_verdict, "gate_reason": self.gate_reason,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class DecisionModelVersion(Base):
    """Immutable deployment configuration and lineage for one served decision model."""
    __tablename__ = "decision_model_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    decision_model_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    domain_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="finetuned")
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    # Contains encrypted credentials and must never be exposed by the API serializer.
    model_config_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    base_model: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    recipe_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    metrics_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="candidate")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    promoted_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        recipe = self.recipe_json or {}
        return {
            "id": self.id, "decision_model_id": self.decision_model_id,
            "domain_id": self.domain_id, "owner_id": self.owner_id,
            "source_batch_id": self.source_batch_id, "kind": self.kind,
            "model_name": self.model_name, "base_model": self.base_model,
            "recipe": recipe, "fingerprint": self.fingerprint,
            "metrics": self.metrics_json, "state": self.state,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "promoted_at": self.promoted_at.isoformat() if self.promoted_at else None,
        }


class DecisionAuditLog(Base):
    """决策模型推理与回退的数据库审计账本（不存任务私密正文，仅存摘要哈希与概率决策）."""

    __tablename__ = "decision_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    model_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    binding: Mapped[str] = mapped_column(String(32), nullable=False, default="route", index=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="selected")
    fallback_reason: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    selected_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    escalated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    probabilities_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    input_sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "owner_id": self.owner_id,
            "model_id": self.model_id,
            "model_name": self.model_name,
            "binding": self.binding,
            "outcome": self.outcome,
            "fallback_reason": self.fallback_reason,
            "selected_id": self.selected_id,
            "confidence": self.confidence,
            "latency_ms": self.latency_ms,
            "escalated": bool(self.escalated),
            "candidate_count": self.candidate_count,
            "probabilities": self.probabilities_json or {},
            "input_sha256": self.input_sha256,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
