"""Per-installation runtime executor credentials and lifecycle."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid

from time_utils import utcnow
from models.runtime_executor import RuntimeExecutor


class ExecutorNotFound(LookupError):
    """Executor does not exist for this owner or has been revoked."""


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _publish_executor_change(db, row: RuntimeExecutor, action: str) -> None:
    from services.declarative import append_change

    append_change(db, "executor", row.id, row.owner_id, action,
                  payload={"id": row.id})


def create(db, owner_id: str, name: str) -> tuple[RuntimeExecutor, str]:
    label = (name or "").strip()
    if not label or len(label) > 128:
        raise ValueError("执行器名称必填且不能超过 128 个字符")
    executor_id = str(uuid.uuid4())
    token = "afex_" + secrets.token_urlsafe(48)
    now = utcnow()
    row = RuntimeExecutor(
        id=executor_id, owner_id=owner_id, machine_id="afx-" + uuid.uuid4().hex,
        name=label, token_digest=_digest(token), created_at=now, updated_at=now,
    )
    db.add(row)
    _publish_executor_change(db, row, "create")
    db.commit()
    db.refresh(row)
    return row, token


def list_owned(db, owner_id: str) -> list[RuntimeExecutor]:
    return (db.query(RuntimeExecutor).filter(RuntimeExecutor.owner_id == owner_id)
            .order_by(RuntimeExecutor.created_at.desc()).all())


def owned(db, executor_id: str, owner_id: str) -> RuntimeExecutor:
    row = db.query(RuntimeExecutor).filter(
        RuntimeExecutor.id == executor_id, RuntimeExecutor.owner_id == owner_id,
    ).first()
    if row is None:
        raise ExecutorNotFound("执行器不存在")
    return row


def rotate(db, executor_id: str, owner_id: str) -> tuple[RuntimeExecutor, str]:
    row = owned(db, executor_id, owner_id)
    if row.revoked_at is not None:
        raise ExecutorNotFound("执行器已撤销")
    token = "afex_" + secrets.token_urlsafe(48)
    row.token_digest = _digest(token)
    row.updated_at = utcnow()
    _publish_executor_change(db, row, "rotate")
    db.commit()
    db.refresh(row)
    return row, token


def revoke(db, executor_id: str, owner_id: str) -> RuntimeExecutor:
    import json
    from sqlalchemy import and_, or_
    from models.agent import Agent
    from models.collab import WorkItemRun, WorkItemRunLease
    from models.execution_event import ExecutionEvent
    from models.runtime_registry import RuntimeRegistry

    row = owned(db, executor_id, owner_id)
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        row.updated_at = row.revoked_at
        now = row.revoked_at
        runtimes = db.query(RuntimeRegistry).filter_by(
            executor_id=row.id, owner_id=owner_id,
        ).all()
        from services.runtime_registry import _publish_runtime_change
        for runtime in runtimes:
            _publish_runtime_change(db, runtime, owner_id)
        _publish_executor_change(db, row, "revoke")
        runtime_ids = [runtime.id for runtime in runtimes]
        profile_ids = [runtime.profile_id for runtime in runtimes if runtime.profile_id]
        bound_agents = [Agent.runtime_registry_id.in_(runtime_ids)] if runtime_ids else []
        if profile_ids:
            bound_agents.append(Agent.runtime_profile_id.in_(profile_ids))
        runs = (db.query(WorkItemRun)
                .outerjoin(Agent, Agent.id == WorkItemRun.agent_id)
                .filter(
                    WorkItemRun.status.in_(("queued", "running")),
                    or_(WorkItemRun.executor_id == row.id,
                        *([and_(Agent.owner_id == owner_id, or_(*bound_agents))]
                          if bound_agents else [])),
                ).with_for_update().all())
        for run in runs:
            # Keep lock order aligned with cancellation and heartbeat paths.
            db.query(WorkItemRunLease).filter_by(run_id=run.run_id).with_for_update().first()
            if run.status == "running":
                if run.cancel_requested_at:
                    continue
                run.cancel_requested_at = now
                run.cancel_reason = "executor_revoked"
                event_type = "warning"
                payload = {"text": "绑定的运行执行器已撤销，正在停止此运行。",
                           "reason": "executor_revoked"}
            else:
                run.status = "cancelled"
                run.cancel_requested_at = now
                run.cancel_reason = "executor_revoked"
                run.finished_at = now
                run.summary = ((run.summary or "") +
                               "\n绑定的运行执行器已撤销，排队任务未启动。")[-20_000:]
                event_type = "cancelled"
                payload = {"status": "cancelled", "reason": "executor_revoked",
                           "summary": run.summary[-4_000:]}
            latest = db.query(ExecutionEvent.sequence).filter_by(
                run_id=run.run_id,
            ).order_by(ExecutionEvent.sequence.desc()).first()
            db.add(ExecutionEvent(
                run_id=run.run_id, sequence=(latest[0] if latest else 0) + 1,
                event_type=event_type,
                payload_json=json.dumps(payload, ensure_ascii=False), created_at=now,
            ))
            from services.collab_service import _publish_run_update
            _publish_run_update(db, run, run.originator_id or "system")
        db.commit()
        db.refresh(row)
    return row


def authenticate(db, executor_id: str | None, token: str | None) -> RuntimeExecutor | None:
    if not executor_id or not token or len(token) > 256:
        return None
    row = db.query(RuntimeExecutor).filter(RuntimeExecutor.id == executor_id).first()
    if row is None or row.revoked_at is not None:
        return None
    if not hmac.compare_digest(row.token_digest, _digest(token)):
        return None
    return row


def authenticate_cancel_control(db, executor_id: str | None, token: str | None,
                                run_id: str | None, run_token: str | None,
                                fencing_token: int | None) -> RuntimeExecutor | None:
    """Allow a revoked executor to stop only its already-cancelled leased run."""
    from models.collab import WorkItemRun, WorkItemRunLease

    if not executor_id or not token or len(token) > 256 or not run_id or not run_token:
        return None
    if fencing_token is None:
        return None
    row = db.query(RuntimeExecutor).filter_by(id=executor_id).first()
    if row is None or row.revoked_at is None:
        return None
    if not hmac.compare_digest(row.token_digest, _digest(token)):
        return None
    lease = db.query(WorkItemRunLease).filter_by(
        run_id=run_id, executor_id=row.id, generation=fencing_token,
    ).first()
    if (lease is None or not hmac.compare_digest(
            lease.run_token_digest or "", _digest(run_token))):
        return None
    run = db.query(WorkItemRun).filter_by(run_id=run_id, executor_id=row.id).first()
    if run is None or run.status != "running" or run.cancel_requested_at is None:
        return None
    return row
