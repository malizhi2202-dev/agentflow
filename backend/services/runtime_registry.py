"""运行时发现的**唯一判定层**（v22 · §6.28）。

daemon 上报 → 幂等 upsert；读侧算 online/offline；可见性只在这里判定（D8）。
路由层只做参数校验与鉴权映射，不复制这里的任何规则。

边界（与 DESIGN 对齐）：
- 白名单入参：出现 `token` / `api_key` / `password` / `account` 等键**一律忽略**（AC-7）；
- 不落状态列：`online/offline` 由 `last_seen` 现算（D5）；
- 非 owner 改可见性 → `NotFound`（路由映射 404：越权与不存在同码，避免探测，AC-4）。
"""
from __future__ import annotations
from time_utils import utcnow

import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from sqlalchemy import func

import config
from models.agent import Agent
from models.runtime_registry import RuntimeRegistry
from models.runtime_executor import RuntimeExecutor

# 允许落库的上报键（其余键忽略，含任何看起来像凭据的字段）
RUNTIME_FIELDS = (
    "cli", "protocol_family", "binary_path", "source_file",
    "version", "models", "models_error", "capabilities",
)
VISIBILITIES = ("private", "public")


class RegistryError(ValueError):
    """上报体非法（路由映射 400）。"""


class NotFound(LookupError):
    """运行时不存在或无权（路由统一 404）。"""


def _now() -> datetime.datetime:
    return utcnow()


def _utc(dt: datetime.datetime | None) -> datetime.datetime | None:
    """统一数据库返回时间的时区表示，再按 naive UTC 比较。"""
    if dt is None:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def _json_list(value) -> list[str]:
    """把上报的数组字段规范化：只收字符串、去空、去重保序、上限 200 项。"""
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, str) and item.strip():
            s = item.strip()[:120]
            if s not in out:
                out.append(s)
    return out[:200]


def _loads(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except Exception:  # noqa: BLE001 — 脏行按空处理，不因单行坏数据 500
        return []
    return value if isinstance(value, list) else []


def _status(last_seen: datetime.datetime | None) -> str:
    seen = _utc(last_seen)
    if seen is None:
        return "offline"
    age = (_now() - seen).total_seconds()
    return "online" if age <= config.RUNTIME_OFFLINE_AFTER_SECONDS else "offline"


def _publish_runtime_change(db, row: RuntimeRegistry, actor: str, *, was_public: bool = False) -> None:
    """Publish an ID-only refresh hint in the same transaction as a registry edit."""
    from services.declarative import append_change

    db.flush()
    append_change(db, "runtime", str(row.id), actor, "update",
                  payload={"id": row.id, "_acl": {"was_public": was_public}})


def report(db, owner_id: str, payload: dict, *, executor_id: str | None = None) -> dict:
    """daemon 上报：按 (machine_id, cli, protocol_family) 幂等 upsert（AC-1 / D2）。"""
    if not isinstance(payload, dict):
        raise RegistryError("上报体必须是对象")
    machine = payload.get("machine")
    if executor_id:
        executor = db.query(RuntimeExecutor).filter(
            RuntimeExecutor.id == executor_id, RuntimeExecutor.owner_id == owner_id,
            RuntimeExecutor.revoked_at.is_(None),
        ).first()
        if executor is None:
            raise RegistryError("执行器身份不存在或已撤销")
        # Machine identity is credential-bound. Never trust the client-supplied machine.id.
        machine_id = executor.machine_id
        machine_name = executor.name
    else:
        if not isinstance(machine, dict) or not str(machine.get("id") or "").strip():
            raise RegistryError("缺 machine.id")
        machine_id = str(machine["id"]).strip()[:64]
        machine_name = str(machine.get("name") or "")[:128]
    runtimes = payload.get("runtimes")
    if not isinstance(runtimes, list) or not runtimes:
        raise RegistryError("runtimes 必须是非空数组")

    now = _now()
    registered = 0
    for raw in runtimes:
        if not isinstance(raw, dict):
            raise RegistryError("runtimes 元素必须是对象")
        cli = str(raw.get("cli") or "").strip().lower()[:32]
        if not cli:
            raise RegistryError("运行时缺 cli")
        protocol = str(raw.get("protocol_family") or "exec").strip().lower()[:16] or "exec"
        profile_id = str(raw.get("profile_id") or "").strip()
        profile_key = profile_id
        if profile_id:
            if not executor_id:
                raise RegistryError("profile runtime 必须使用执行器身份上报")
            from models.workspace import WorkspaceMember
            from models.workspace_runtime_profile import WorkspaceRuntimeProfile

            profile = db.query(WorkspaceRuntimeProfile).filter_by(
                id=profile_id, enabled=True,
            ).with_for_update().first()
            if (profile is None or profile.runtime_type != cli
                    or profile.protocol_family != protocol
                    or not db.query(WorkspaceMember.id).filter_by(
                        workspace_id=profile.workspace_id, user_id=owner_id,
                    ).first()):
                raise RegistryError("profile runtime 不存在、未启用、协议不匹配或执行器无工作区权限")
        row = (db.query(RuntimeRegistry)
               .filter(RuntimeRegistry.machine_id == machine_id,
                       RuntimeRegistry.cli == cli,
                       RuntimeRegistry.protocol_family == protocol,
                       RuntimeRegistry.profile_key == profile_key)
               .first())
        if row is not None and row.executor_id != executor_id and (row.executor_id is not None or executor_id is not None):
            raise RegistryError("该运行时记录已绑定其他身份，拒绝覆盖")
        if row is None:
            row = RuntimeRegistry(machine_id=machine_id, cli=cli, protocol_family=protocol,
                                  owner_id=owner_id, profile_id=profile_id or None,
                                  profile_key=profile_key, created_at=now,
                                  models_json="[]", capabilities_json="[]",
                                  visibility="private", last_seen=now)
            db.add(row)
            changed = True
        else:
            changed = _status(row.last_seen) == "offline" or (
                row.machine_name != machine_name
                or row.profile_id != (profile_id or None)
                or row.executor_id != executor_id
                or row.binary_path != str(raw.get("binary_path") or "")[:512]
                or row.source_file != str(raw.get("source_file") or "")[:64]
                or row.version != str(raw.get("version") or "")[:64]
                or row.models_json != json.dumps(_json_list(raw.get("models")), ensure_ascii=False)
                or row.models_error != str(raw.get("models_error") or "")[:200]
                or row.capabilities_json != json.dumps(_json_list(raw.get("capabilities")), ensure_ascii=False)
            )
        # 只取白名单键：多余键（含任何凭据样式字段）不落库（AC-7）
        row.machine_name = machine_name
        row.profile_id = profile_id or None
        row.profile_key = profile_key
        row.binary_path = str(raw.get("binary_path") or "")[:512]
        row.source_file = str(raw.get("source_file") or "")[:64]
        row.version = str(raw.get("version") or "")[:64]
        row.models_json = json.dumps(_json_list(raw.get("models")), ensure_ascii=False)
        row.models_error = str(raw.get("models_error") or "")[:200]
        row.capabilities_json = json.dumps(_json_list(raw.get("capabilities")), ensure_ascii=False)
        row.executor_id = executor_id
        row.owner_id = owner_id          # 上报者即 owner（机器级凭据归属）
        row.last_seen = now
        row.updated_at = now
        if changed:
            _publish_runtime_change(db, row, owner_id)
        registered += 1
    if executor_id:
        executor.last_seen = now
        executor.updated_at = now
    db.commit()
    return {"ok": True, "registered": registered, "machine_id": machine_id}


def list_runtimes(db, viewer_id: str) -> list[dict]:
    """本人全部 + 任何 public + 服务端托管共享运行时（AC-4 / §11）。online/offline 读侧现算（D5）。"""
    rows = (db.query(RuntimeRegistry)
            .filter((RuntimeRegistry.owner_id == viewer_id)
                    | (RuntimeRegistry.visibility == "public")
                    | (RuntimeRegistry.host_kind == "server_shared"))
            .order_by(RuntimeRegistry.host_kind.desc(), RuntimeRegistry.machine_id.asc(), RuntimeRegistry.cli.asc())
            .all())
    runtime_ids = [row.id for row in rows]
    bound_counts = dict(db.query(Agent.runtime_registry_id, func.count(Agent.id))
                        .filter(Agent.runtime_registry_id.in_(runtime_ids))
                        .group_by(Agent.runtime_registry_id).all()) if runtime_ids else {}
    out = []
    for r in rows:
        models = _loads(r.models_json)
        host_kind = getattr(r, "host_kind", None) or "local_cli"
        shared_scope = getattr(r, "shared_scope", None) or ("public" if r.visibility == "public" else "private")
        accepting = bool(getattr(r, "accepting", True))
        out.append({
            "id": r.id,
            "machine_id": r.machine_id,
            "machine_name": r.machine_name or "",
            "custom_name": r.custom_name or "",
            "display_name": r.custom_name or f"{r.machine_name or r.machine_id} · {r.cli}",
            "cli": r.cli,
            "protocol_family": r.protocol_family or "exec",
            "profile_id": r.profile_id,
            "binary_path": r.binary_path or "",
            "source_file": r.source_file or "",
            "version": r.version or "",
            "models": models,
            "models_error": r.models_error or "",
            "capabilities": _loads(r.capabilities_json),
            "status": "online" if host_kind == "server_shared" else _runtime_status(db, r),
            "registration_state": "registered",
            "availability": "unknown" if host_kind == "server_shared" else _runtime_status(db, r),
            "availability_source": "registration_only" if host_kind == "server_shared" else "executor_heartbeat",
            "availability_checked_at": None if host_kind == "server_shared" else (_utc(r.last_seen).isoformat(timespec="seconds") + "Z" if r.last_seen else None),
            "process_state": "unknown",
            "last_seen": (_utc(r.last_seen) or _now()).isoformat(timespec="seconds") + "Z",
            "visibility": r.visibility or "private",
            "host_kind": host_kind,
            "shared_scope": shared_scope,
            "accepting": accepting,
            "bound_agents": bound_counts.get(r.id, 0),
            "mine": r.owner_id == viewer_id,
            "executor_id": r.executor_id,
            "executor_active": True if host_kind == "server_shared" else _executor_active(db, r.executor_id),
            "task_execution_ready": (accepting and host_kind == "server_shared") or _task_execution_ready(db, r),
            "chat_execution_ready": (accepting and host_kind == "server_shared") or chat_execution_ready(db, r),
        })
    return out


def task_hourly_activity(db, runtime_id: int, viewer: dict) -> list[dict[str, int]]:
    """Count remote task starts by the viewer's hour for one visible runtime."""
    from models.collab import WorkItemRun

    runtime = db.query(RuntimeRegistry).filter(RuntimeRegistry.id == runtime_id).first()
    if runtime is None or (runtime.owner_id != viewer.get("id")
                           and runtime.visibility != "public"):
        raise NotFound("运行时不存在")
    timezone_name = str(viewer.get("timezone") or "UTC")
    try:
        zone = ZoneInfo(timezone_name)
    except (ValueError, ZoneInfoNotFoundError):
        zone = ZoneInfo("UTC")
    counts = [0] * 24
    starts = (db.query(WorkItemRun.started_at)
              .filter(WorkItemRun.runtime_registry_id == runtime_id,
                      WorkItemRun.started_at.is_not(None)))
    if runtime.owner_id != viewer.get("id"):
        starts = starts.filter(WorkItemRun.originator_id == viewer.get("id"))
    starts = starts.yield_per(1000)
    for (started_at,) in starts:
        utc_start = (started_at.replace(tzinfo=datetime.timezone.utc)
                     if started_at.tzinfo is None else started_at.astimezone(datetime.timezone.utc))
        counts[utc_start.astimezone(zone).hour] += 1
    return [{"hour": hour, "count": count} for hour, count in enumerate(counts) if count]


def _executor_active(db, executor_id: str | None) -> bool:
    if not executor_id:
        return False
    row = db.query(RuntimeExecutor.revoked_at).filter(RuntimeExecutor.id == executor_id).first()
    return row is not None and row[0] is None


def _runtime_status(db, runtime: RuntimeRegistry) -> str:
    if runtime.executor_id and not _executor_active(db, runtime.executor_id):
        return "offline"
    return _status(runtime.last_seen)


def _task_execution_ready(db, runtime: RuntimeRegistry) -> bool:
    # The server protocol and local runner are versioned together. Discovery
    # cannot imply execution readiness without this explicit runner capability.
    if runtime.cli not in ("dsh", "codex") or not runtime.executor_id:
        return False
    if not _executor_active(db, runtime.executor_id) or _runtime_status(db, runtime) != "online":
        return False
    if runtime.profile_id:
        from models.workspace import WorkspaceMember
        from models.workspace_runtime_profile import WorkspaceRuntimeProfile

        profile = db.query(WorkspaceRuntimeProfile).filter_by(
            id=runtime.profile_id, enabled=True,
            runtime_type=runtime.cli, protocol_family=runtime.protocol_family,
        ).first()
        if (profile is None or not db.query(WorkspaceMember.id).filter_by(
                workspace_id=profile.workspace_id, user_id=runtime.owner_id,
        ).first()):
            return False
    try:
        capabilities = json.loads(runtime.capabilities_json or "[]")
    except (TypeError, ValueError):
        return False
    return isinstance(capabilities, list) and "task_execute_v1" in capabilities


def chat_execution_ready(db, runtime: RuntimeRegistry) -> bool:
    """Chat invokes a CLI in the server process; only a cohost daemon can bind it."""
    from services import runtime_exec
    if not _task_execution_ready(db, runtime) or not runtime_exec.enabled(runtime.cli):
        return False
    try:
        state = json.loads((Path.home() / ".agentflow" / "daemon.json").read_text())
    except (OSError, ValueError):
        return False
    return bool(isinstance(state, dict) and state.get("machine_id") and
                state["machine_id"] == runtime.machine_id)


def _has_capability(runtime: RuntimeRegistry, capability: str) -> bool:
    try:
        capabilities = json.loads(runtime.capabilities_json or "[]")
    except (TypeError, ValueError):
        return False
    return isinstance(capabilities, list) and capability in capabilities


def set_visibility(db, runtime_id: int, viewer_id: str, public: bool) -> dict:
    """只有 owner 能改（admin 不旁路）；非 owner 与不存在同码 NotFound（AC-4 / D8）。"""
    row = db.query(RuntimeRegistry).filter(RuntimeRegistry.id == runtime_id).first()
    if row is None or row.owner_id != viewer_id:
        raise NotFound("运行时不存在")
    was_public = row.visibility == "public"
    row.visibility = "public" if public else "private"
    row.updated_at = _now()
    if was_public != public:
        _publish_runtime_change(db, row, viewer_id, was_public=was_public)
    db.commit()
    return {"ok": True, "visibility": row.visibility}


def rename_runtime(db, runtime_id: int, viewer_id: str, custom_name: str,
                   *, apply_to_machine: bool = False) -> dict:
    """Rename an owned runtime; the daemon may keep updating its base name."""
    if not isinstance(custom_name, str):
        raise RegistryError("custom_name 必须是字符串")
    name = custom_name.strip()
    if len(name) > 100 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise RegistryError("运行时名称不能超过 100 字且不能含控制字符")
    if type(apply_to_machine) is not bool:
        raise RegistryError("apply_to_machine 必须是布尔值")
    row = db.query(RuntimeRegistry).filter_by(id=runtime_id).first()
    if row is None or row.owner_id != viewer_id:
        raise NotFound("运行时不存在")
    now = _now()
    if apply_to_machine:
        targets = (db.query(RuntimeRegistry)
                   .filter_by(machine_id=row.machine_id, owner_id=viewer_id)
                   .order_by(RuntimeRegistry.id.asc())
                   .with_for_update().all())
        if not any(target.id == runtime_id for target in targets):
            raise NotFound("运行时不存在")
    else:
        target = db.query(RuntimeRegistry).filter_by(id=runtime_id).with_for_update().first()
        if target is None or target.owner_id != viewer_id:
            raise NotFound("运行时不存在")
        targets = [target]
    for target in targets:
        target.custom_name = name
        target.updated_at = now
        _publish_runtime_change(db, target, viewer_id)
    db.commit()
    return {"ok": True, "custom_name": name, "updated": len(targets)}


def set_accepting(db, runtime_id: int, viewer_id: str, accepting: bool, *, is_admin: bool = False) -> dict:
    """切换运行时是否接收新任务（暂停接单不中止在途 run）。"""
    row = db.query(RuntimeRegistry).filter(RuntimeRegistry.id == runtime_id).first()
    if row is None or (row.owner_id != viewer_id and not is_admin):
        raise NotFound("运行时不存在")
    row.accepting = bool(accepting)
    row.updated_at = _now()
    _publish_runtime_change(db, row, viewer_id)
    db.commit()
    return {"ok": True, "id": row.id, "accepting": bool(row.accepting)}


def sync_server_shared_runtimes(db) -> int:
    """将远端同步服务端本机可用 CLI 注册为三端共享运行时（host_kind=server_shared）。"""
    import os
    import shutil

    if not getattr(config, "SERVER_SHARED_RUNTIMES_ENABLED", True):
        return 0
    detected: list[tuple[str, str]] = []
    dsh_bin = config.RSI_CLI_DSH_BIN
    if dsh_bin and os.path.isfile(dsh_bin) and shutil.which(config.RSI_CLI_NODE or "node"):
        detected.append(("dsh", "DSh"))
    for cli, binary, label in (
        ("codex", config.RSI_CLI_CODEX_BIN, "Codex"),
        ("claude_code", config.RSI_CLI_CLAUDE_BIN, "Claude Code"),
        ("hermes", config.RSI_CLI_HERMES_BIN, "Hermes"),
    ):
        executable = shutil.which(binary) if binary else None
        if not executable and binary and os.path.isabs(binary) and os.access(binary, os.X_OK):
            executable = binary
        if executable:
            detected.append((cli, label))
    now = _now()
    synced = 0
    for cli, label in detected:
        row = (
            db.query(RuntimeRegistry)
            .filter(
                RuntimeRegistry.machine_id == "agentflow-server",
                RuntimeRegistry.cli == cli,
                RuntimeRegistry.protocol_family == "exec",
                RuntimeRegistry.profile_key == "",
            )
            .first()
        )
        if row is None:
            row = RuntimeRegistry(
                machine_id="agentflow-server",
                machine_name="远端同步服务端",
                custom_name=f"服务端共享 · {label}",
                cli=cli,
                protocol_family="exec",
                profile_key="",
                source_file="server_shared",
                capabilities_json=json.dumps(["server_shared", "task_execute_v1", "chat_execute_v1"]),
                owner_id=config.AF_DAEMON_OWNER,
                visibility="public",
                host_kind="server_shared",
                shared_scope="public",
                accepting=True,
                last_seen=now,
                created_at=now,
                updated_at=now,
            )
            db.add(row)
        else:
            row.host_kind = "server_shared"
            row.shared_scope = "public"
            row.visibility = "public"
            row.last_seen = now
            row.updated_at = now
        _publish_runtime_change(db, row, config.AF_DAEMON_OWNER)
        synced += 1
    if synced:
        db.commit()
    return synced
