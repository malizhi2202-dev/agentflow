"""MySQL-backed runtime update request lifecycle."""
from __future__ import annotations

import datetime
import json
import uuid

from time_utils import utcnow
from models.runtime_registry import RuntimeRegistry
from models.runtime_executor import RuntimeExecutor
from models.runtime_update import RuntimeUpdateRequest
from services import runtime_registry

PENDING_TIMEOUT_SECONDS = 120
RUNNING_TIMEOUT_SECONDS = 150
REQUEST_RETENTION_SECONDS = 300
TERMINAL = {"completed", "failed", "timeout"}


class NotFound(LookupError):
    pass


class Offline(RuntimeError):
    pass


class InvalidRequest(ValueError):
    pass


class UpdateInProgress(RuntimeError):
    pass


def _owned_runtime(db, runtime_id: int, owner_id: str) -> RuntimeRegistry:
    runtime = (db.query(RuntimeRegistry).filter_by(id=runtime_id, owner_id=owner_id)
              .populate_existing().with_for_update().first())
    if runtime is None:
        raise NotFound("运行时不存在")
    return runtime


def _requestable_runtime(db, runtime_id: int, owner_id: str) -> RuntimeRegistry:
    runtime = _owned_runtime(db, runtime_id, owner_id)
    if not runtime.executor_id:
        raise Offline("运行时没有可验证的 executor")
    executor = (db.query(RuntimeExecutor).filter_by(
        id=runtime.executor_id, owner_id=runtime.owner_id)
        .populate_existing().with_for_update().first())
    if executor is None or executor.revoked_at is not None:
        raise Offline("运行时 executor 不存在或已撤销")
    return runtime


def _executor_runtime(db, runtime_id: int, executor_id: str) -> RuntimeRegistry:
    runtime = (db.query(RuntimeRegistry).filter_by(id=runtime_id, executor_id=executor_id)
              .populate_existing().with_for_update().first())
    if runtime is None:
        raise NotFound("运行时不存在")
    executor = (db.query(RuntimeExecutor).filter_by(
        id=executor_id, owner_id=runtime.owner_id)
        .populate_existing().with_for_update().first())
    if executor is None or executor.revoked_at is not None:
        raise NotFound("运行时不存在")
    return runtime


def _payload(row: RuntimeUpdateRequest) -> dict:
    return {
        "id": row.id,
        "runtime_id": row.runtime_id,
        "target_version": row.target_version,
        "status": row.status,
        "output": row.output or "",
        "error": row.error or "",
        "created_at": row.created_at.isoformat() + "Z",
        "updated_at": row.updated_at.isoformat() + "Z",
    }


def _expire(row: RuntimeUpdateRequest, now: datetime.datetime) -> None:
    if row.status == "pending" and (now - row.created_at).total_seconds() > PENDING_TIMEOUT_SECONDS:
        row.status = "timeout"
        row.error = "daemon did not respond within 120 seconds"
        row.updated_at = now
    elif (row.status == "running" and row.run_started_at
          and (now - row.run_started_at).total_seconds() > RUNNING_TIMEOUT_SECONDS):
        row.status = "timeout"
        row.error = "update did not complete within 150 seconds; verify the runtime manually"
        row.updated_at = now


def _retained(row: RuntimeUpdateRequest, now: datetime.datetime) -> bool:
    return (now - row.created_at).total_seconds() <= REQUEST_RETENTION_SECONDS


def initiate(db, runtime_id: int, owner_id: str, target_version: object) -> dict:
    runtime = _requestable_runtime(db, runtime_id, owner_id)
    if not isinstance(target_version, str):
        raise InvalidRequest("target_version 必须是字符串")
    target = target_version.strip()
    if (not target or len(target) > 64
            or any(ord(char) < 32 or ord(char) == 127 for char in target)):
        raise InvalidRequest("target_version 不能为空、超过 64 字符或包含控制字符")

    now = utcnow()
    rows = (db.query(RuntimeUpdateRequest).filter_by(runtime_id=runtime.id)
            .with_for_update().all())
    for row in rows:
        _expire(row, now)
        if row.created_at < now - datetime.timedelta(seconds=REQUEST_RETENTION_SECONDS):
            db.delete(row)
    if any(row.status in {"pending", "running"} for row in rows):
        db.commit()
        raise UpdateInProgress("该运行时已有更新正在进行")

    row = RuntimeUpdateRequest(
        id=str(uuid.uuid4()), runtime_id=runtime.id, initiator_id=owner_id,
        target_version=target, status="pending", output="", error="",
        created_at=now, updated_at=now,
    )
    db.add(row)
    db.flush()
    db.commit()
    db.refresh(row)
    return _payload(row)


def get_request(db, runtime_id: int, owner_id: str, request_id: str) -> dict:
    _owned_runtime(db, runtime_id, owner_id)
    row = (db.query(RuntimeUpdateRequest).filter_by(id=request_id, runtime_id=runtime_id)
           .with_for_update().first())
    now = utcnow()
    if row is None or not _retained(row, now):
        raise NotFound("更新请求不存在")
    _expire(row, now)
    result = _payload(row)
    db.commit()
    return result


def claim(db, runtime_id: int, executor_id: str) -> dict | None:
    runtime = _executor_runtime(db, runtime_id, executor_id)
    if runtime_registry._runtime_status(db, runtime) != "online":
        raise Offline("运行时离线或执行器不可用")
    from services.runtime_model_discovery import _profile_current
    if not _profile_current(db, runtime):
        raise Offline("运行时配置不可用")

    now = utcnow()
    rows = (db.query(RuntimeUpdateRequest).filter_by(runtime_id=runtime_id, status="pending")
            .order_by(RuntimeUpdateRequest.created_at.asc(), RuntimeUpdateRequest.id.asc())
            .with_for_update().all())
    for row in rows:
        _expire(row, now)
        if row.status != "pending":
            continue
        row.status = "running"
        row.run_started_at = now
        row.updated_at = now
        result = _payload(row)
        db.commit()
        return result
    db.commit()
    return None


def report(db, runtime_id: int, executor_id: str, request_id: str, body: object) -> dict:
    _executor_runtime(db, runtime_id, executor_id)
    row = (db.query(RuntimeUpdateRequest).filter_by(id=request_id, runtime_id=runtime_id)
           .with_for_update().first())
    now = utcnow()
    if row is None or not _retained(row, now):
        raise NotFound("更新请求不存在")
    _expire(row, now)
    if row.status in TERMINAL:
        db.commit()
        return {"status": "ok"}
    if row.status != "running" or not isinstance(body, dict):
        raise InvalidRequest("更新回报必须对应一个运行中的请求")
    if len(json.dumps(body, ensure_ascii=False).encode("utf-8")) > 8000:
        raise InvalidRequest("更新回报超过 8 KiB")
    status = body.get("status")
    if status == "running":
        db.commit()
        return {"status": "ok"}
    if status == "completed":
        output = body.get("output", "")
        if not isinstance(output, str):
            raise InvalidRequest("output 必须是字符串")
        row.status = "completed"
        row.output = output[:4000]
        row.error = ""
    elif status == "failed":
        error = body.get("error", "")
        output = body.get("output", "")
        if not isinstance(error, str) or not isinstance(output, str):
            raise InvalidRequest("error 和 output 必须是字符串")
        row.status = "failed"
        row.error = error[:1000]
        row.output = output[:4000]
    else:
        raise InvalidRequest("更新回报状态必须是 completed 或 failed")
    row.updated_at = now
    db.commit()
    return {"status": "ok"}
