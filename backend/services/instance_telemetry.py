"""Default-on, privacy-bounded daily self-host instance snapshots."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import uuid
from datetime import date, datetime, time, timedelta, timezone

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

from models.agent import Agent
from models.collab import WorkItemRun
from models.instance_telemetry import InstanceTelemetryState
from models.runtime_registry import RuntimeRegistry
from models.workspace import Workspace, WorkspaceMember
from time_utils import utcnow

ENDPOINT = "https://telemetry.multica.ai/v1/telemetry/events"
MAX_BODY_BYTES = 16 * 1024
MAX_TASK_COUNT = 1_000_000
LEASE_NAME = "instance-telemetry-daily"
LEASE_TTL_SECONDS = 60
LEADER_RETRY = timedelta(minutes=1)
COLLECTION_RETRY = timedelta(hours=1)
MIN_RETRY_SECONDS = 60
MAX_RETRY_SECONDS = 6 * 60 * 60
_VERSION = re.compile(r"^v?(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})(-(alpha|beta|rc)(\.[1-9][0-9]{0,2})?)?$")


def telemetry_enabled(do_not_track: str | None = None) -> bool:
    """Match Mutica: only trimmed `1` or case-insensitive `true` opts out."""
    raw = os.environ.get("DO_NOT_TRACK", "") if do_not_track is None else do_not_track
    value = raw.strip()
    return value != "1" and value.casefold() != "true"


def build_worker(do_not_track: str | None = None, *, factories: dict | None = None,
                 server_version: str | None = None):
    """Disabled mode returns before constructing a DB collector or HTTP sender."""
    if not telemetry_enabled(do_not_track):
        return None
    if factories is None:
        from database import SessionLocal
        factories = {"session_factory": SessionLocal}
    return InstanceTelemetryWorker(
        session_factory=factories["session_factory"],
        sender=factories.get("sender") or FixedEndpointSender(),
        lease_owner=factories.get("lease_owner") or uuid.uuid4().hex,
        server_version=server_version or os.environ.get("AGENTFLOW_VERSION", "unknown"),
        lease=factories.get("lease"),
        logger=factories.get("logger"),
    )


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def utc_day(value: datetime) -> date:
    return _utc_naive(value).date()


def count_bucket(count: int) -> str:
    if count <= 0:
        return "0"
    if count == 1:
        return "1"
    if count <= 5:
        return "2-5"
    if count <= 20:
        return "6-20"
    if count <= 100:
        return "21-100"
    return "101+"


def normalize_version(version: str | None) -> str:
    value = (version or "").strip()
    if not _VERSION.fullmatch(value):
        return "unknown"
    return value if value.startswith("v") else f"v{value}"


def _clamp_task_count(value: int) -> int:
    return max(0, min(int(value), MAX_TASK_COUNT))


def collect_snapshot(db: Session, at: datetime, *, instance_id: str | None = None,
                     server_version: str = "unknown") -> bytes:
    """Build the strict wire allowlist from deployment aggregates in [T-24h,T)."""
    at = _utc_naive(at)
    since = at - timedelta(hours=24)
    workspace_count = int(db.query(func.count(Workspace.id)).scalar() or 0)
    member_count = int(db.query(func.count(func.distinct(WorkspaceMember.user_id))).scalar() or 0)
    agent_count = int(db.query(func.count(Agent.id)).filter(Agent.status != "archived").scalar() or 0)
    daemon_count = int(db.query(func.count(func.distinct(RuntimeRegistry.machine_id))).filter(
        RuntimeRegistry.machine_id != "", RuntimeRegistry.last_seen >= since,
        RuntimeRegistry.last_seen < at,
    ).scalar() or 0)
    started = int(db.query(func.count(WorkItemRun.id)).filter(
        WorkItemRun.started_at >= since, WorkItemRun.started_at < at,
    ).scalar() or 0)
    terminal = dict(db.query(WorkItemRun.status, func.count(WorkItemRun.id)).filter(
        WorkItemRun.status.in_(("succeeded", "failed", "cancelled")),
        WorkItemRun.finished_at >= since, WorkItemRun.finished_at < at,
    ).group_by(WorkItemRun.status).all())
    try:
        instance_uuid = str(uuid.UUID(instance_id)) if instance_id else str(uuid.uuid4())
    except (ValueError, TypeError, AttributeError):
        instance_uuid = str(uuid.uuid4())
    payload = {
        "server_version": normalize_version(server_version),
        "workspace_count_bucket": count_bucket(workspace_count),
        "human_member_count_bucket": count_bucket(member_count),
        "agent_count_bucket": count_bucket(agent_count),
        "active_daemon_count_24h_bucket": count_bucket(daemon_count),
        "tasks_started_24h": _clamp_task_count(started),
        "tasks_completed_24h": _clamp_task_count(int(terminal.get("succeeded", 0))),
        "tasks_failed_24h": _clamp_task_count(int(terminal.get("failed", 0))),
        "tasks_cancelled_24h": _clamp_task_count(int(terminal.get("cancelled", 0))),
    }
    body = json.dumps({
        "event_name": "instance_daily_snapshot",
        "schema_version": 1,
        "instance_id": instance_uuid,
        "occurred_at": at.replace(tzinfo=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "payload": payload,
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_BODY_BYTES:
        raise ValueError("instance telemetry snapshot exceeds 16 KiB")
    return body


def scheduled_at(instance_id: str, day: date) -> datetime:
    digest = hashlib.sha256(uuid.UUID(instance_id).bytes).digest()
    offset_seconds = int.from_bytes(digest[:8], "big") % (6 * 60 * 60)
    return datetime.combine(day, time.min) + timedelta(seconds=offset_seconds)


def retry_backoff(instance_id: str, day: date, attempt: int) -> timedelta:
    attempt = max(1, attempt)
    base = min(MIN_RETRY_SECONDS * (2 ** min(attempt - 1, 16)), MAX_RETRY_SECONDS)
    seed = f"{instance_id}:{day.isoformat()}:{attempt}".encode()
    jitter = int.from_bytes(hashlib.sha256(seed).digest()[:8], "big") % max(1, base // 4)
    return timedelta(seconds=min(base + jitter, MAX_RETRY_SECONDS))


class FixedEndpointSender:
    """HTTP sender with a compiled-in first-party destination and no redirects."""
    def __init__(self):
        self.client = httpx.Client(timeout=5.0, follow_redirects=False)

    def send(self, body: bytes) -> int | None:
        try:
            with self.client.stream("POST", ENDPOINT, content=body,
                                    headers={"Content-Type": "application/json"}) as response:
                return response.status_code
        except httpx.HTTPError:
            return None

    def close(self) -> None:
        self.client.close()


class InstanceTelemetryWorker:
    def __init__(self, *, session_factory, sender, lease_owner: str,
                 server_version: str, lease=None, logger=None):
        self.session_factory = session_factory
        self.sender = sender
        self.lease_owner = lease_owner
        self.server_version = server_version
        self.lease = lease
        self.logger = logger or logging.getLogger(__name__)
        self._log_lock = threading.Lock()
        self._next_log_at = datetime.min

    def _lease(self, acquire: bool) -> bool:
        if self.lease is not None:
            return bool(self.lease(acquire, self.lease_owner))
        from services import cluster_store
        if acquire:
            return cluster_store.acquire_lease(LEASE_NAME, LEASE_TTL_SECONDS, owner=self.lease_owner)
        cluster_store.release_lease(LEASE_NAME, owner=self.lease_owner)
        return True

    def run_once(self, now: datetime | None = None) -> datetime:
        now = _utc_naive(now or utcnow())
        try:
            acquired = self._lease(True)
        except Exception:
            self._log_failure(now)
            return now + LEADER_RETRY
        if not acquired:
            return now + LEADER_RETRY
        try:
            return self._run_leader_once(now)
        except Exception:
            self._log_failure(now)
            return now + LEADER_RETRY
        finally:
            try:
                self._lease(False)
            except Exception:
                self._log_failure(now)

    def _run_leader_once(self, now: datetime) -> datetime:
        db = self.session_factory()
        try:
            state = db.query(InstanceTelemetryState).filter_by(singleton=1).with_for_update().one_or_none()
            if state is None:
                state = InstanceTelemetryState(singleton=1, instance_id=str(uuid.uuid4()), attempt_count=0)
                db.add(state)
                db.commit()
                db.refresh(state)
            today = now.date()
            tomorrow = today + timedelta(days=1)
            if state.last_successful_day == today:
                if state.pending_body is not None:
                    self._drop_pending(state)
                    db.commit()
                return scheduled_at(state.instance_id, tomorrow)
            if state.pending_day is not None and state.pending_day != today:
                self._drop_pending(state)
                db.commit()

            if state.pending_body is None:
                first_attempt = scheduled_at(state.instance_id, today)
                if now < first_attempt:
                    return first_attempt
                body = collect_snapshot(db, now, instance_id=state.instance_id,
                                        server_version=self.server_version)
                state.pending_day = today
                state.pending_body = body
                state.next_attempt_at = now
                state.attempt_count = 0
                db.commit()
            if state.pending_body is None or len(state.pending_body) == 0 or len(state.pending_body) > MAX_BODY_BYTES:
                self._drop_pending(state)
                db.commit()
                return now + COLLECTION_RETRY
            if state.next_attempt_at and now < state.next_attempt_at:
                return state.next_attempt_at

            body = bytes(state.pending_body)
            try:
                status = self.sender.send(body)
            except Exception:
                status = None
            if status == 202:
                state.last_successful_day = today
                self._drop_pending(state)
                db.commit()
                return scheduled_at(state.instance_id, tomorrow)
            attempt = state.attempt_count + 1
            if status is None or status == 429 or status >= 500:
                retry_at = now + retry_backoff(state.instance_id, today, attempt)
            else:
                # Permanent rejection: preserve the pending body for the day but
                # stop retrying; the next UTC day will drop it and collect anew.
                retry_at = scheduled_at(state.instance_id, tomorrow)
            state.attempt_count = attempt
            state.next_attempt_at = retry_at
            db.commit()
            if status is None or status == 429 or status >= 500:
                return retry_at
            return scheduled_at(state.instance_id, tomorrow)
        finally:
            db.close()

    @staticmethod
    def _drop_pending(state: InstanceTelemetryState) -> None:
        state.pending_day = None
        state.pending_body = None
        state.next_attempt_at = None
        state.attempt_count = 0

    def _log_failure(self, now: datetime) -> None:
        with self._log_lock:
            if now < self._next_log_at:
                return
            self._next_log_at = now + timedelta(hours=1)
        # Never include request/response bodies, account data, or the exception.
        self.logger.warning("self-host telemetry degraded; normal server operation continues")

    async def run(self) -> None:
        try:
            while True:
                now = utcnow()
                next_at = await asyncio.to_thread(self.run_once, now)
                delay = max(0.0, (next_at - utcnow()).total_seconds())
                await asyncio.sleep(delay)
        finally:
            await asyncio.to_thread(self.sender.close)
