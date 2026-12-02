"""Runtime-scoped on-demand model discovery, backed by MySQL."""
from __future__ import annotations

import datetime
import json
import uuid

from time_utils import utcnow
from models.runtime_model_discovery import RuntimeModelCatalog, RuntimeModelRequest
from models.runtime_registry import RuntimeRegistry
from services import runtime_registry

PENDING_TIMEOUT_SECONDS = 30
RUNNING_TIMEOUT_SECONDS = 60
REQUEST_RETENTION_SECONDS = 120
CATALOG_REVALIDATE_SECONDS = 60
CATALOG_SERVE_SECONDS = 24 * 60 * 60
TERMINAL = {"completed", "failed", "timeout"}


class NotFound(LookupError):
    pass


class Offline(RuntimeError):
    pass


class InvalidReport(ValueError):
    pass


def _visible_runtime(db, runtime_id: int, viewer_id: str) -> RuntimeRegistry:
    row = (db.query(RuntimeRegistry).filter_by(id=runtime_id)
           .populate_existing().with_for_update().first())
    if row is None or (row.owner_id != viewer_id and row.visibility != "public"):
        raise NotFound("运行时不存在")
    return row


def _executor_runtime(db, runtime_id: int, executor_id: str) -> RuntimeRegistry:
    row = (db.query(RuntimeRegistry).filter_by(id=runtime_id, executor_id=executor_id)
           .populate_existing().with_for_update().first())
    if row is None:
        raise NotFound("运行时不存在")
    return row


def _profile_current(db, runtime: RuntimeRegistry) -> bool:
    if not runtime.profile_id:
        return True
    from models.workspace import WorkspaceMember
    from models.workspace_runtime_profile import WorkspaceRuntimeProfile

    profile = (db.query(WorkspaceRuntimeProfile).filter_by(id=runtime.profile_id)
               .populate_existing().with_for_update().first())
    if (profile is None or not profile.enabled or profile.runtime_type != runtime.cli
            or profile.protocol_family != runtime.protocol_family):
        return False
    member = (db.query(WorkspaceMember).filter_by(workspace_id=profile.workspace_id,
                                                  user_id=runtime.owner_id)
              .with_for_update().first())
    return member is not None


def _payload(row: RuntimeModelRequest) -> dict:
    return {
        "id": row.id, "runtime_id": row.runtime_id, "status": row.status,
        "models": json.loads(row.models_json or "[]"),
        "unavailable_models": json.loads(row.unavailable_models_json or "[]"),
        "supported": bool(row.supported), "error": row.error or "",
        "created_at": row.created_at.isoformat() + "Z",
        "updated_at": row.updated_at.isoformat() + "Z",
    }


def _new_request(db, runtime_id: int, now: datetime.datetime) -> RuntimeModelRequest:
    row = RuntimeModelRequest(id=str(uuid.uuid4()), runtime_id=runtime_id,
                              status="pending", created_at=now, updated_at=now,
                              models_json="[]", unavailable_models_json="[]",
                              supported=True, error="")
    db.add(row)
    db.flush()
    return row


def _expire(row: RuntimeModelRequest, now: datetime.datetime) -> None:
    if row.status == "pending" and (now - row.created_at).total_seconds() > PENDING_TIMEOUT_SECONDS:
        row.status = "timeout"
        row.error = "daemon did not respond within 30 seconds"
        row.updated_at = now
    elif (row.status == "running" and row.run_started_at
          and (now - row.run_started_at).total_seconds() > RUNNING_TIMEOUT_SECONDS):
        row.status = "timeout"
        row.error = "daemon did not finish within 60 seconds"
        row.updated_at = now


def _retained(row: RuntimeModelRequest, now: datetime.datetime) -> bool:
    return (now - row.created_at).total_seconds() <= REQUEST_RETENTION_SECONDS


def initiate(db, runtime_id: int, viewer_id: str, *, force: bool = False) -> dict:
    runtime = _visible_runtime(db, runtime_id, viewer_id)
    if (runtime_registry._runtime_status(db, runtime) != "online" or not runtime.executor_id
            or not _profile_current(db, runtime)):
        raise Offline("运行时离线或没有可领取请求的执行器")
    now = utcnow()
    if not force:
        cached = db.get(RuntimeModelCatalog, runtime_id)
        if cached and (now - cached.stored_at).total_seconds() <= CATALOG_SERVE_SECONDS:
            if (now - cached.stored_at).total_seconds() >= CATALOG_REVALIDATE_SECONDS:
                pending_rows = (db.query(RuntimeModelRequest).filter_by(
                    runtime_id=runtime_id, status="pending")
                    .with_for_update().all())
                for pending in pending_rows:
                    _expire(pending, now)
                if not any(pending.status == "pending" for pending in pending_rows):
                    _new_request(db, runtime_id, now)
                db.commit()
            return {
                "id": str(uuid.uuid4()), "runtime_id": runtime_id, "status": "completed",
                "models": json.loads(cached.models_json),
                "unavailable_models": json.loads(cached.unavailable_models_json),
                "supported": bool(cached.supported), "error": "",
                "created_at": cached.stored_at.isoformat() + "Z",
                "updated_at": cached.stored_at.isoformat() + "Z",
                "cached": True, "cached_at": cached.stored_at.isoformat() + "Z",
            }
    row = _new_request(db, runtime_id, now)
    result = _payload(row)
    db.commit()
    return result


def get_request(db, runtime_id: int, viewer_id: str, request_id: str) -> dict:
    _visible_runtime(db, runtime_id, viewer_id)
    row = db.query(RuntimeModelRequest).filter_by(id=request_id, runtime_id=runtime_id).with_for_update().first()
    now = utcnow()
    if row is None or not _retained(row, now):
        raise NotFound("请求不存在")
    _expire(row, now)
    result = _payload(row)
    db.commit()
    return result


def claim(db, runtime_id: int, executor_id: str) -> dict | None:
    runtime = _executor_runtime(db, runtime_id, executor_id)
    if runtime_registry._runtime_status(db, runtime) != "online" or not _profile_current(db, runtime):
        raise Offline("运行时离线")
    now = utcnow()
    for row in (db.query(RuntimeModelRequest).filter_by(runtime_id=runtime_id, status="pending")
                .order_by(RuntimeModelRequest.created_at.asc(), RuntimeModelRequest.id.asc())
                .with_for_update().all()):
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


def _model_list(value, *, unavailable: bool = False) -> list[dict]:
    if not isinstance(value, list) or len(value) > 200:
        raise InvalidReport("模型目录必须是至多 200 项的数组")
    out = []
    seen = set()
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise InvalidReport("模型条目缺 id")
        model_id = item["id"].strip()
        if not model_id or len(model_id) > 120 or model_id in seen:
            raise InvalidReport("模型 id 为空、过长或重复")
        seen.add(model_id)
        out.append({
            "id": model_id,
            "label": str(item.get("label") or model_id)[:160],
            **({"reason": str(item.get("reason") or "")[:300]} if unavailable else {
                "provider": str(item.get("provider") or "")[:100],
                "default": bool(item.get("default", False)),
                "thinking": item.get("thinking") if isinstance(item.get("thinking"), dict) else None,
                "service_tiers": item.get("service_tiers") if isinstance(item.get("service_tiers"), list) else [],
                "supports_explicit_standard_service_tier": bool(
                    item.get("supports_explicit_standard_service_tier", False)),
            }),
        })
    return out


def report(db, runtime_id: int, executor_id: str, request_id: str, body: dict) -> dict:
    runtime = _executor_runtime(db, runtime_id, executor_id)
    if not _profile_current(db, runtime):
        raise NotFound("运行时配置不可用")
    row = db.query(RuntimeModelRequest).filter_by(id=request_id, runtime_id=runtime_id).with_for_update().first()
    if row is None or not _retained(row, utcnow()):
        raise NotFound("请求不存在")
    _expire(row, utcnow())
    if row.status in TERMINAL:
        db.commit()
        return {"status": "ok"}
    if row.status != "running" or not isinstance(body, dict) or body.get("status") not in {"completed", "failed"}:
        raise InvalidReport("模型发现回报状态无效")
    if len(json.dumps(body, ensure_ascii=False).encode("utf-8")) > 60000:
        raise InvalidReport("模型发现回报超过大小限制")
    now = utcnow()
    if body["status"] == "failed":
        row.status = "failed"
        row.error = str(body.get("error") or "模型发现失败")[:500]
    else:
        models = _model_list(body.get("models", []))
        unavailable = _model_list(body.get("unavailable_models", []), unavailable=True)
        if {m["id"] for m in models} & {m["id"] for m in unavailable}:
            raise InvalidReport("可选与不可用模型不能重叠")
        supported = body.get("supported", True)
        if not isinstance(supported, bool):
            raise InvalidReport("supported 必须是布尔值")
        row.status = "completed"
        row.models_json = json.dumps(models, ensure_ascii=False)
        row.unavailable_models_json = json.dumps(unavailable, ensure_ascii=False)
        row.supported = supported
        cached = db.get(RuntimeModelCatalog, runtime_id)
        if not body.get("fallback") and models and supported:
            if cached is None:
                cached = RuntimeModelCatalog(runtime_id=runtime_id)
                db.add(cached)
            cached.models_json = row.models_json
            cached.unavailable_models_json = row.unavailable_models_json
            cached.supported = True
            cached.stored_at = now
        elif not body.get("fallback") and cached is not None:
            db.delete(cached)
    row.updated_at = now
    db.commit()
    return {"status": "ok"}
