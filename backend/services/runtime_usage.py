"""Token usage reported with accepted remote task completions, by runtime."""
from __future__ import annotations

import datetime
from collections import defaultdict
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from models.collab import WorkItemRun
from models.runtime_registry import RuntimeRegistry
from services.runtime_registry import NotFound
from time_utils import utcnow

TOKEN_FIELDS = (
    "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
)


def _zone(tz_name: str | None, viewer: dict) -> ZoneInfo:
    for name in (tz_name, viewer.get("timezone"), "UTC"):
        try:
            return ZoneInfo(str(name))
        except (ValueError, ZoneInfoNotFoundError):
            continue
    return ZoneInfo("UTC")


def _days(raw: str | None, default: int) -> int:
    try:
        days = int(raw or "")
    except ValueError:
        return default
    return days if 1 <= days <= 365 else default


def _utc(value: datetime.datetime) -> datetime.datetime:
    return value.replace(tzinfo=datetime.timezone.utc) if value.tzinfo is None else value.astimezone(datetime.timezone.utc)


def _cutoff(now: datetime.datetime, zone: ZoneInfo, days: int) -> datetime.datetime:
    local = _utc(now).astimezone(zone)
    midnight = datetime.datetime(local.year, local.month, local.day, tzinfo=zone)
    return (midnight - datetime.timedelta(days=days)).astimezone(datetime.timezone.utc)


def _aggregate_bucket(bucket: dict, row: WorkItemRun) -> None:
    values = {
        "input_tokens": row.usage_input_tokens or 0,
        "output_tokens": row.usage_output_tokens or 0,
        "cache_read_tokens": row.usage_cache_read_tokens or 0,
        "cache_write_tokens": row.usage_cache_write_tokens or 0,
    }
    for field, value in values.items():
        bucket[field] += value
        if row.usage_cost_usd_ticks is None:
            bucket[f"uncosted_{field}"] += value
    bucket["cost_usd_ticks"] += row.usage_cost_usd_ticks or 0


def _bucket() -> dict:
    return {**{field: 0 for field in TOKEN_FIELDS},
            **{f"uncosted_{field}": 0 for field in TOKEN_FIELDS},
            "cost_usd_ticks": 0}


def list_usage(db, runtime_id: int, viewer: dict, *, dimension: str,
               tz_name: str | None = None, raw_days: str | None = None,
               now: datetime.datetime | None = None) -> list[dict]:
    """Aggregate exact-runtime run usage. Zero-usage reports count; absent reports do not."""
    runtime = db.get(RuntimeRegistry, runtime_id)
    if runtime is None or (runtime.owner_id != viewer.get("id") and runtime.visibility != "public"):
        raise NotFound("运行时不存在")
    if dimension not in ("day", "agent", "hour"):
        raise ValueError("unknown usage dimension")
    zone = _zone(tz_name, viewer)
    days = _days(raw_days, 90 if dimension == "day" else 30)
    cutoff = _cutoff(now or utcnow(), zone, days).replace(tzinfo=None)
    buckets: dict[tuple, dict] = defaultdict(_bucket)
    query = (db.query(WorkItemRun)
             .filter(WorkItemRun.runtime_registry_id == runtime_id,
                     WorkItemRun.finished_at >= cutoff,
                     WorkItemRun.usage_input_tokens.is_not(None)))
    # Public registry visibility is global in AgentFlow, while Mutica's
    # runtime is workspace-scoped. Never disclose another caller's run totals
    # through a globally visible registry entry.
    if runtime.owner_id != viewer.get("id"):
        query = query.filter(WorkItemRun.originator_id == viewer.get("id"))
    query = query.order_by(WorkItemRun.id.asc()).yield_per(1000)
    for row in query:
        local_time = _utc(row.finished_at).astimezone(zone)
        if dimension == "day":
            key = (local_time.date().isoformat(), (row.usage_provider or "").lower(),
                   row.usage_model or "")
        elif dimension == "agent":
            key = (str(row.agent_id or ""), (row.usage_provider or "").lower(),
                   row.usage_model or "")
        else:
            key = (local_time.hour, row.usage_model or "")
        bucket = buckets[key]
        _aggregate_bucket(bucket, row)
        if dimension != "day":
            bucket.setdefault("_runs", set()).add(row.id)
    result = []
    for key, bucket in buckets.items():
        if dimension == "day":
            prefix = dict(runtime_id=str(runtime_id), date=key[0], provider=key[1], model=key[2])
        elif dimension == "agent":
            prefix = dict(agent_id=key[0], provider=key[1], model=key[2])
            bucket["task_count"] = len(bucket.pop("_runs"))
        else:
            prefix = dict(hour=key[0], model=key[1])
            bucket["task_count"] = len(bucket.pop("_runs"))
        result.append({**prefix, **bucket})
    result.sort(key=lambda item: (
        item["date"] if dimension == "day" else item["agent_id"] if dimension == "agent" else item["hour"],
        item.get("provider", ""), item["model"],
    ), reverse=dimension == "day")
    return result
