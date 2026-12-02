"""Run one durable, owner-scoped LLaMA-Factory LoRA training job."""
from __future__ import annotations

from time_utils import utcnow
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import uuid

from sqlalchemy import update

from database import SessionLocal
from models.decision import FinetuneBatch
from models.domain import Domain
from services.finetune_runtime import llamafactory_cli_path, preflight, validate_base_model
from services.finetune_dataset import snapshot_sources_currently_allowed


def pending_training_batch_ids(db, limit: int = 1) -> list[int]:
    if int(limit) <= 0:
        return []
    return [int(row.id) for row in db.query(FinetuneBatch.id)
            .filter(FinetuneBatch.status == "queued")
            .order_by(FinetuneBatch.id.asc()).limit(int(limit)).all()]


def recover_interrupted_training_jobs(db) -> int:
    """Fail jobs left running by a service restart; preserve their local logs."""
    rows = db.query(FinetuneBatch).filter(FinetuneBatch.status == "running").all()
    for row in rows:
        row.status = "failed"
        row.training_error = "AgentFlow 在训练进程结束前重启；本机日志和检查点已保留，可重新启动批次"
        row.training_finished_at = utcnow()
        row.gate_verdict = "blocked"
        row.gate_reason = row.training_error
    if rows:
        db.commit()
    return len(rows)


def _yaml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _job_root(owner_id: str, batch_id: int, attempt: int) -> Path:
    root = Path(os.environ.get("AGENTFLOW_FINETUNE_ROOT") or "~/.agentflow/finetune").expanduser()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    owner_key = hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:24]
    owner_dir = root / owner_key
    owner_dir.mkdir(mode=0o700, exist_ok=True)
    owner_dir.chmod(0o700)
    job = owner_dir / f"batch-{int(batch_id)}-attempt-{int(attempt)}-{uuid.uuid4().hex[:8]}"
    job.mkdir(mode=0o700, exist_ok=False)
    job.chmod(0o700)
    return job


def _write_job_files(job: Path, row: FinetuneBatch) -> Path:
    if not row.dataset_jsonl:
        raise ValueError("训练批次没有域内数据快照")
    base_model = validate_base_model(row.base_model)
    if not base_model:
        raise ValueError("基座必须是有效模型 ID；本机模型路径需位于 AGENTFLOW_MODEL_ROOT 内")
    dataset_file = job / "train.jsonl"
    dataset_file.write_text(row.dataset_jsonl, encoding="utf-8")
    dataset_file.chmod(0o600)
    dataset_name = "agentflow_domain_train"
    dataset_info = {
        dataset_name: {
            "file_name": dataset_file.name,
            "formatting": "sharegpt",
            "columns": {"messages": "messages"},
            "tags": {"role_tag": "role", "content_tag": "content",
                     "user_tag": "user", "assistant_tag": "assistant"},
        },
    }
    info_path = job / "dataset_info.json"
    info_path.write_text(json.dumps(dataset_info, ensure_ascii=False), encoding="utf-8")
    info_path.chmod(0o600)
    output_dir = job / "adapter"
    config = {
        "model_name_or_path": base_model,
        "stage": "sft",
        "do_train": True,
        "finetuning_type": "lora",
        "lora_rank": 16,
        "lora_alpha": 32,
        "dataset": dataset_name,
        "dataset_dir": str(job),
        "template": "qwen",
        "cutoff_len": 2048,
        "learning_rate": 5e-5,
        "num_train_epochs": 1.0,
        "per_device_train_batch_size": 1,
        "gradient_accumulation_steps": 8,
        "logging_steps": 10,
        "save_steps": 100,
        "save_total_limit": 2,
        "overwrite_output_dir": True,
        "report_to": "none",
        "output_dir": str(output_dir),
    }
    config_path = job / "train.yaml"
    config_path.write_text("".join(f"{key}: {_yaml_string(value) if isinstance(value, str) else str(value).lower() if isinstance(value, bool) else value}\n"
                                     for key, value in config.items()), encoding="utf-8")
    config_path.chmod(0o600)
    return config_path


def _stop_process_tree(process: subprocess.Popen, timeout: float = 5) -> None:
    """Stop the CLI and any workers it spawned before releasing revoked source data."""
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass
        process.wait()
    except ProcessLookupError:
        pass


def execute_training_batch(batch_id: int, session_factory=None) -> bool:
    """Atomically claim and run one job; raw logs/data stay in mode-0700 local storage."""
    if session_factory is None:
        session_factory = SessionLocal
    db = session_factory()
    job = None
    revoked_during_run = False
    try:
        claimed = db.execute(update(FinetuneBatch).where(
            FinetuneBatch.id == int(batch_id), FinetuneBatch.status == "queued",
            FinetuneBatch.cancel_requested_at.is_(None),
        ).values(status="running", training_started_at=utcnow(), training_finished_at=None,
                 training_error="", training_attempts=FinetuneBatch.training_attempts + 1))
        db.commit()
        if claimed.rowcount != 1:
            return False
        row = db.query(FinetuneBatch).filter_by(id=int(batch_id)).first()
        if row is None:
            return False
        domain = db.query(Domain).filter_by(id=row.domain_id, owner_id=row.owner_id).first()
        if domain is None or not domain.finetune_enabled:
            raise ValueError("微调授权已关闭或训练域已失效")
        if not row.dataset_jsonl or not snapshot_sources_currently_allowed(
                db, row.owner_id, int(row.domain_id), row.source_manifest_json):
            raise ValueError("训练来源授权已撤回或数据快照无有效来源")
        environment = preflight()
        if not environment.get("prerequisites_met"):
            raise ValueError("训练前置检查未通过：" + "；".join(environment.get("reasons") or []))
        cli = llamafactory_cli_path()
        if not cli:
            raise ValueError("LLaMA-Factory CLI 已不可用")
        job = _job_root(row.owner_id, row.id, row.training_attempts)
        config_path = _write_job_files(job, row)
        log_path = job / "training.log"
        log_path.touch(mode=0o600, exist_ok=True)
        child_env = {
            key: value for key, value in os.environ.items()
            if key in {
                "PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP",
                "SYSTEMROOT", "WINDIR", "VIRTUAL_ENV", "PYTHONNOUSERSITE",
                "CUDA_HOME", "CUDA_VISIBLE_DEVICES", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH",
                "ROCR_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES", "HF_HOME", "HF_HUB_CACHE",
                "HUGGINGFACE_HUB_CACHE", "HF_ENDPOINT", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN",
            }
        }
        with log_path.open("ab") as log_file:
            process = subprocess.Popen(
                [cli, "train", str(config_path)], cwd=str(job),
                stdin=subprocess.DEVNULL, stdout=log_file, stderr=subprocess.STDOUT,
                close_fds=True, env=child_env, start_new_session=(os.name == "posix"),
            )
            started = time.monotonic()
            while process.poll() is None:
                # End the previous read transaction so revocations committed by another
                # request become visible under MySQL's repeatable-read default.
                db.rollback()
                db.expire_all()
                current = db.query(FinetuneBatch).filter_by(id=int(batch_id)).first()
                active_domain = db.query(Domain).filter_by(
                    id=row.domain_id, owner_id=row.owner_id,
                ).first()
                consent_valid = current is not None and snapshot_sources_currently_allowed(
                    db, row.owner_id, int(row.domain_id),
                    current.source_manifest_json if current else None,
                )
                if (current is None or current.cancel_requested_at is not None
                        or active_domain is None or not active_domain.finetune_enabled
                        or not consent_valid):
                    revoked_during_run = True
                    _stop_process_tree(process)
                    raise ValueError("训练期间域授权或来源授权已撤回，训练进程已停止")
                if time.monotonic() - started >= 24 * 60 * 60:
                    _stop_process_tree(process)
                    raise ValueError("本地训练超过 24 小时，执行已停止")
                time.sleep(0.25)
            return_code = process.returncode
        db.rollback()
        row = db.query(FinetuneBatch).filter_by(id=int(batch_id)).with_for_update().first()
        active_domain = db.query(Domain).filter_by(
            id=row.domain_id, owner_id=row.owner_id,
        ).first() if row is not None else None
        consent_valid = row is not None and snapshot_sources_currently_allowed(
            db, row.owner_id, int(row.domain_id), row.source_manifest_json,
        )
        if (row is None or row.cancel_requested_at is not None
                or active_domain is None or not active_domain.finetune_enabled
                or not consent_valid):
            revoked_during_run = True
            raise ValueError("训练结束前域授权或来源授权已撤回，训练结果已丢弃")
        if return_code != 0:
            raise ValueError(f"LLaMA-Factory 退出状态码 {return_code}；本机训练日志已保存在受限目录")
        artifact = job / "adapter"
        adapter_config = artifact / "adapter_config.json"
        adapter_weights = list(artifact.glob("adapter_model.*")) if artifact.exists() else []
        if not adapter_config.is_file() or not adapter_weights:
            raise ValueError("训练命令退出成功，但没有生成有效 LoRA adapter 产物")
        row.engine = "llamafactory-cli"
        row.hw_ok = True
        row.training_artifact_dir = str(artifact)
        row.status = "trained"
        row.training_error = ""
        row.training_finished_at = utcnow()
        row.gate_verdict = "blocked"
        row.gate_reason = "训练完成但尚无真实三指标评测，不允许切生产（AC-C1/C2）"
        db.commit()
        return True
    except Exception as exc:  # noqa: BLE001 — persist a terminal state for every claimed job
        db.rollback()
        row = db.query(FinetuneBatch).filter_by(id=int(batch_id)).first()
        cleanup_id = None
        if revoked_during_run and job is not None and row is not None:
            from services.finetune_artifact_cleanup import enqueue_cleanup
            cleanup_id = enqueue_cleanup(db, row.owner_id, int(batch_id), job)
        if row is not None and row.status == "running":
            row.status = "failed"
            row.training_error = str(exc)[:1000] or exc.__class__.__name__
            row.training_finished_at = utcnow()
            row.gate_verdict = "blocked"
            row.gate_reason = row.training_error
            db.commit()
        elif cleanup_id is not None:
            db.commit()
        if cleanup_id is not None:
            from services.finetune_artifact_cleanup import process_pending_cleanup
            process_pending_cleanup(db, cleanup_ids=[cleanup_id])
        return True
    finally:
        db.close()
