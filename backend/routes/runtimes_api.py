"""运行时注册表端点（v22 · §6.28）：本人全部 + 任何 public；可见性仅 owner。

路由只做映射：可见性判定、offline 计算、绑定数聚合全部在
`services/runtime_registry.py`（单点，避免两套授权口径）。
"""
import logging
import os
import shutil
import threading

from fastapi import APIRouter, Header, HTTPException, Request, Response, status

import config
from database import SessionLocal
from services import runtime_registry
from services import runtime_model_discovery
from services import runtime_update
from services import runtime_local_skills
from services import runtime_usage
from services import runtime_executor_service as executor_service
from services import executor_queue
from services import project_file_operations as file_operations
from models.workspace import WorkspaceMember
from models.workspace_runtime_profile import WorkspaceRuntimeProfile

router = APIRouter()
_log = logging.getLogger(__name__)


@router.get("/api/runtimes")
def list_runtimes(request: Request):
    viewer = request.state.user
    db = SessionLocal()
    try:
        return {"runtimes": runtime_registry.list_runtimes(db, viewer["id"])}
    finally:
        db.close()


@router.post("/api/runtimes/{runtime_id}/models")
def initiate_runtime_models(runtime_id: int, request: Request, force: bool = False):
    db = SessionLocal()
    try:
        return runtime_model_discovery.initiate(db, runtime_id, request.state.user["id"], force=force)
    except runtime_model_discovery.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_model_discovery.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        db.close()


@router.get("/api/runtimes/{runtime_id}/models/{request_id}")
def get_runtime_models(runtime_id: int, request_id: str, request: Request):
    db = SessionLocal()
    try:
        return runtime_model_discovery.get_request(db, runtime_id, request.state.user["id"], request_id)
    except runtime_model_discovery.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        db.close()


@router.get("/api/runtimes/{runtime_id}/local-skills")
def runtime_local_skill_snapshot(runtime_id: int, request: Request):
    db = SessionLocal()
    try:
        return runtime_local_skills.snapshot(db, runtime_id, request.state.user["id"])
    except runtime_local_skills.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_local_skills.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/runtimes/{runtime_id}/local-skills")
def initiate_runtime_local_skill_discovery(runtime_id: int, request: Request):
    db = SessionLocal()
    try:
        return runtime_local_skills.initiate(
            db, runtime_id, request.state.user["id"], "discover")
    except runtime_local_skills.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_local_skills.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        db.close()


@router.get("/api/runtimes/{runtime_id}/local-skills/{request_id}")
def get_runtime_local_skill_discovery(runtime_id: int, request_id: str, request: Request):
    db = SessionLocal()
    try:
        return runtime_local_skills.get_request(
            db, runtime_id, request.state.user["id"], request_id)
    except runtime_local_skills.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_local_skills.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/runtimes/{runtime_id}/local-skills/import")
def initiate_runtime_local_skill_import(runtime_id: int, payload: dict, request: Request):
    db = SessionLocal()
    try:
        return runtime_local_skills.initiate(
            db, runtime_id, request.state.user["id"], "import", payload.get("skill_key", ""),
            payload.get("name", ""), payload.get("action", "create"), payload.get("target_tool_id"))
    except runtime_local_skills.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_local_skills.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except runtime_local_skills.InvalidRequest as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        db.close()


@router.get("/api/runtimes/{runtime_id}/local-skills/import/{request_id}")
def get_runtime_local_skill_import(runtime_id: int, request_id: str, request: Request):
    db = SessionLocal()
    try:
        return runtime_local_skills.get_request(
            db, runtime_id, request.state.user["id"], request_id)
    except runtime_local_skills.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_local_skills.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/runtimes/{runtime_id}/update", status_code=201)
def initiate_runtime_update(runtime_id: int, payload: dict, request: Request):
    db = SessionLocal()
    try:
        return runtime_update.initiate(
            db, runtime_id, request.state.user["id"], payload.get("target_version"))
    except runtime_update.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_update.UpdateInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except runtime_update.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except runtime_update.InvalidRequest as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        db.close()


@router.get("/api/runtimes/{runtime_id}/update/{request_id}")
def get_runtime_update(runtime_id: int, request_id: str, request: Request):
    db = SessionLocal()
    try:
        return runtime_update.get_request(
            db, runtime_id, request.state.user["id"], request_id)
    except runtime_update.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        db.close()


def _model_executor(db, executor_id: str | None, executor_token: str | None):
    executor = executor_service.authenticate(db, executor_id, executor_token)
    if executor is None:
        raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
    return executor


@router.get("/api/executor/runtimes")
def list_executor_runtimes(x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                           x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    from models.runtime_registry import RuntimeRegistry

    db = SessionLocal()
    try:
        executor = _model_executor(db, x_executor_id, x_executor_token)
        rows = db.query(RuntimeRegistry).filter_by(executor_id=executor.id).all()
        return {"runtimes": [{
            "id": row.id, "cli": row.cli, "protocol_family": row.protocol_family,
            "profile_id": row.profile_id, "status": runtime_registry._runtime_status(db, row),
        } for row in rows]}
    finally:
        db.close()


@router.post("/api/executor/runtimes/{runtime_id}/models/claim")
def claim_runtime_models(runtime_id: int,
                         x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                         x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    db = SessionLocal()
    try:
        executor = _model_executor(db, x_executor_id, x_executor_token)
        return {"request": runtime_model_discovery.claim(db, runtime_id, executor.id)}
    except runtime_model_discovery.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_model_discovery.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/executor/runtimes/{runtime_id}/models/{request_id}/result")
def report_runtime_models(runtime_id: int, request_id: str, payload: dict,
                          x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                          x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    db = SessionLocal()
    try:
        executor = _model_executor(db, x_executor_id, x_executor_token)
        return runtime_model_discovery.report(db, runtime_id, executor.id, request_id, payload)
    except runtime_model_discovery.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_model_discovery.InvalidReport as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/executor/runtimes/{runtime_id}/local-skills/claim")
def claim_runtime_local_skill(runtime_id: int,
                              x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                              x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    db = SessionLocal()
    try:
        executor = _model_executor(db, x_executor_id, x_executor_token)
        return {"request": runtime_local_skills.claim(db, runtime_id, executor.id)}
    except runtime_local_skills.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_local_skills.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/executor/runtimes/{runtime_id}/local-skills/{request_id}/result")
def report_runtime_local_skill(runtime_id: int, request_id: str, payload: dict,
                               x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                               x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    db = SessionLocal()
    try:
        executor = _model_executor(db, x_executor_id, x_executor_token)
        return runtime_local_skills.report(db, runtime_id, executor.id, request_id, payload)
    except runtime_local_skills.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_local_skills.InvalidRequest as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/executor/runtimes/{runtime_id}/update/claim")
def claim_runtime_update(runtime_id: int,
                         x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                         x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    db = SessionLocal()
    try:
        executor = _model_executor(db, x_executor_id, x_executor_token)
        return {"request": runtime_update.claim(db, runtime_id, executor.id)}
    except runtime_update.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_update.Offline as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/executor/runtimes/{runtime_id}/update/{request_id}/result")
def report_runtime_update(runtime_id: int, request_id: str, payload: dict,
                          x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                          x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    db = SessionLocal()
    try:
        executor = _model_executor(db, x_executor_id, x_executor_token)
        return runtime_update.report(db, runtime_id, executor.id, request_id, payload)
    except runtime_update.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_update.InvalidRequest as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        db.close()


@router.get("/api/runtimes/{runtime_id}/activity")
def get_runtime_task_activity(runtime_id: int, request: Request):
    db = SessionLocal()
    try:
        return runtime_registry.task_hourly_activity(db, runtime_id, request.state.user)
    except runtime_registry.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        db.close()


def _runtime_usage_report(runtime_id: int, request: Request, dimension: str,
                          days: str | None, tz: str | None):
    db = SessionLocal()
    try:
        return runtime_usage.list_usage(db, runtime_id, request.state.user,
                                        dimension=dimension, raw_days=days, tz_name=tz)
    except runtime_registry.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        db.close()


@router.get("/api/runtimes/{runtime_id}/usage")
def get_runtime_usage(runtime_id: int, request: Request, days: str | None = None,
                      tz: str | None = None):
    return _runtime_usage_report(runtime_id, request, "day", days, tz)


@router.get("/api/runtimes/{runtime_id}/usage/by-agent")
def get_runtime_usage_by_agent(runtime_id: int, request: Request, days: str | None = None,
                               tz: str | None = None):
    return _runtime_usage_report(runtime_id, request, "agent", days, tz)


@router.get("/api/runtimes/{runtime_id}/usage/by-hour")
def get_runtime_usage_by_hour(runtime_id: int, request: Request, days: str | None = None,
                              tz: str | None = None):
    return _runtime_usage_report(runtime_id, request, "hour", days, tz)


def _host_cli_options():
    """CLI provider 能在平台主机运行；列出可用项但不执行 CLI 或暴露路径。"""
    options = []
    dsh_bin = config.RSI_CLI_DSH_BIN
    node = shutil.which(config.RSI_CLI_NODE) if config.RSI_CLI_NODE else None
    if dsh_bin and os.path.isfile(dsh_bin) and node:
        options.append(("dsh", "DSh"))

    display_names = {"dsh": "DSh", "codex": "Codex", "claude_code": "Claude Code",
                     "hermes": "Hermes"}
    for cli, binary in (("codex", config.RSI_CLI_CODEX_BIN),
                        ("claude_code", config.RSI_CLI_CLAUDE_BIN),
                        ("hermes", config.RSI_CLI_HERMES_BIN)):
        executable = shutil.which(binary) if binary else None
        if not executable and binary and os.path.isabs(binary) and os.access(binary, os.X_OK):
            executable = binary
        if executable:
            options.append((cli, display_names.get(cli, cli.capitalize())))

    return [{
        "id": -index,
        "machine_id": "agentflow-host",
        "machine_name": "平台本机",
        "cli": cli,
        "protocol_family": "exec",
        "binary_path": "",
        "source_file": "local_provider",
        "source": "local_provider",
        "version": "",
        "models": [],
        "models_error": "",
        "capabilities": ["local_cli_provider"],
        "status": "online",
        "last_seen": "",
        "visibility": "public",
        "host_kind": "server_shared",
        "shared_scope": "public",
        "accepting": True,
        "bound_agents": 0,
        "mine": True,
        "display_name": f"服务端共享 · {name}",
    } for index, (cli, name) in enumerate(options, start=1)]


@router.get("/api/agent-runtime-options")
def list_agent_runtime_options(request: Request):
    """Agent 表单可用运行时：daemon 注册项 + 平台进程可直接调用的本机 CLI。"""
    viewer = request.state.user
    db = SessionLocal()
    try:
        registered = runtime_registry.list_runtimes(db, viewer["id"])
        for row in registered:
            row["source"] = "server_shared" if row.get("host_kind") == "server_shared" else "daemon_registry"
        bound = {row["cli"]: row["bound_agents"] for row in registered}
        existing_shared_clis = {row["cli"] for row in registered if row.get("host_kind") == "server_shared"}
        local = [row for row in _host_cli_options() if row["cli"] not in existing_shared_clis]
        for row in local:
            row["bound_agents"] = bound.get(row["cli"], 0)
        return {"runtimes": registered + local}
    finally:
        db.close()


@router.put("/api/runtimes/{runtime_id}/visibility")
def set_runtime_visibility(runtime_id: int, payload: dict, request: Request):
    viewer = request.state.user
    body = payload if isinstance(payload, dict) else {}
    if "public" not in body:
        raise HTTPException(status_code=400, detail="缺 public 字段（true/false）")
    db = SessionLocal()
    try:
        return runtime_registry.set_visibility(db, runtime_id, viewer["id"], bool(body["public"]))
    except runtime_registry.NotFound as exc:
        # 越权与不存在统一 404：不用 403 给人探测「这台机器上有什么运行时」
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        db.close()


@router.patch("/api/runtimes/{runtime_id}")
def rename_runtime(runtime_id: int, payload: dict, request: Request):
    if not isinstance(payload, dict) or "custom_name" not in payload:
        raise HTTPException(status_code=400, detail="缺 custom_name 字段")
    db = SessionLocal()
    try:
        return runtime_registry.rename_runtime(
            db, runtime_id, request.state.user["id"], payload["custom_name"],
            apply_to_machine=payload.get("apply_to_machine", False),
        )
    except runtime_registry.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except runtime_registry.RegistryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        db.close()


def _reject_mobile_cli(request: Request) -> None:
    if (request.headers.get("x-client-platform") or "").strip().lower() == "mobile":
        raise HTTPException(
            status_code=403,
            detail="手机端不支持连接本机 CLI，请直接使用远端服务端运行时或在线桌面节点",
        )


@router.post("/api/runtimes/{runtime_id}/accepting")
def set_runtime_accepting(runtime_id: int, payload: dict, request: Request):
    viewer = request.state.user
    body = payload if isinstance(payload, dict) else {}
    if "accepting" not in body or not isinstance(body["accepting"], bool):
        raise HTTPException(status_code=400, detail="缺布尔字段 accepting")
    db = SessionLocal()
    try:
        return runtime_registry.set_accepting(
            db, runtime_id, viewer["id"], body["accepting"],
            is_admin=viewer.get("role") == "admin",
        )
    except runtime_registry.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/runtimes/executors", status_code=status.HTTP_201_CREATED)
def create_executor(payload: dict, request: Request, response: Response):
    _reject_mobile_cli(request)
    viewer = request.state.user
    db = SessionLocal()
    try:
        row, token = executor_service.create(db, viewer["id"], str((payload or {}).get("name") or ""))
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        return {"executor": row.safe_dict(), "token": token}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.get("/api/runtimes/executors")
def list_executors(request: Request):
    viewer = request.state.user
    db = SessionLocal()
    try:
        return {"executors": [row.safe_dict() for row in
                              executor_service.list_owned(db, viewer["id"])]}
    finally:
        db.close()


@router.post("/api/runtimes/executors/{executor_id}/rotate")
def rotate_executor(executor_id: str, request: Request, response: Response):
    viewer = request.state.user
    db = SessionLocal()
    try:
        row, token = executor_service.rotate(db, executor_id, viewer["id"])
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        return {"executor": row.safe_dict(), "token": token}
    except executor_service.ExecutorNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        db.close()


@router.delete("/api/runtimes/executors/{executor_id}")
def revoke_executor(executor_id: str, request: Request):
    viewer = request.state.user
    db = SessionLocal()
    try:
        row = executor_service.revoke(db, executor_id, viewer["id"])
        return {"ok": True, "executor": row.safe_dict()}
    except executor_service.ExecutorNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        db.close()


@router.post("/api/executor/report")
def executor_report(payload: dict, request: Request,
                    x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                    x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    _reject_mobile_cli(request)
    db = SessionLocal()
    try:
        executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        if executor is None:
            raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
        return runtime_registry.report(db, executor.owner_id, payload, executor_id=executor.id)
    except runtime_registry.RegistryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.get("/api/executor/runtime-profiles")
def executor_runtime_profiles(request: Request, response: Response,
                              workspace_id: int | None = None,
                              x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                              x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    """Daemon pull: enabled profiles only, fenced by current executor-owner membership."""
    db = SessionLocal()
    try:
        executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        if executor is None:
            raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
        memberships = db.query(WorkspaceMember.workspace_id).filter_by(
            user_id=executor.owner_id,
        )
        if workspace_id is not None:
            memberships = memberships.filter(WorkspaceMember.workspace_id == workspace_id)
        workspace_ids = [int(row[0]) for row in memberships.all()]
        if not workspace_ids:
            raise HTTPException(status_code=404, detail="工作区不存在")
        rows = db.query(WorkspaceRuntimeProfile).filter(
            WorkspaceRuntimeProfile.workspace_id.in_(workspace_ids),
            WorkspaceRuntimeProfile.enabled.is_(True),
        ).order_by(WorkspaceRuntimeProfile.workspace_id.asc(),
                   WorkspaceRuntimeProfile.id.asc()).all()
        response.headers["Cache-Control"] = "no-store"
        return {"runtime_profiles": [row.to_dict() for row in rows]}
    finally:
        db.close()


# A claim can hold a request transaction plus fresh authorization and
# prompt snapshots. Bound discovery before checkout, not task execution.
_claim_slots = threading.BoundedSemaphore(2)


@router.post("/api/executor/claim")
def executor_claim(request: Request, response: Response,
                   x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                   x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    import time
    from services.dispatch_wakeup import signal
    try:
        wait_seconds = min(5, max(0, float(request.query_params.get('wait_seconds', '0'))))
    except ValueError:
        raise HTTPException(status_code=422, detail='wait_seconds 必须是数字')
    deadline = time.monotonic() + wait_seconds
    while True:
        version = signal.version()
        # Never hold a DB connection/transaction while waiting. Reauthenticate
        # each claim attempt so revocation during a long poll is respected.
        with _claim_slots, SessionLocal() as db:
            executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
            if executor is None:
                raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
            claim = executor_queue.claim_next(db, executor)
        if claim or time.monotonic() >= deadline:
            response.headers["Cache-Control"] = "no-store"
            return {"claim": claim}
        # One-second fallback sees commits made by another API process.
        signal.wait(version, min(1, max(0, deadline-time.monotonic())))


@router.post("/api/executor/project-file-operations/claim")
def executor_project_file_operation_claim(response: Response,
                   x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                   x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    db = SessionLocal()
    try:
        executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        if executor is None:
            raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
        operation = file_operations.claim_next(db, executor)
        response.headers["Cache-Control"] = "no-store"
        return {"operation": operation}
    finally:
        db.close()


@router.post("/api/executor/project-file-operations/{operation_id}/complete")
def executor_project_file_operation_complete(operation_id: str, payload: dict, response: Response,
                   x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                   x_executor_token: str | None = Header(default=None, alias="X-Executor-Token")):
    db = SessionLocal()
    try:
        executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        if executor is None:
            raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
        body = payload if isinstance(payload, dict) else {}
        result = file_operations.complete(
            db, executor, operation_id, str(body.get("lease_token") or ""),
            body.get("result"), str(body.get("error") or "") or None,
        )
        response.headers["Cache-Control"] = "no-store"
        return result
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except file_operations.LeaseConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.post("/api/executor/runs/{run_id}/heartbeat")
def executor_run_heartbeat(run_id: str, request: Request,
                           x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                           x_executor_token: str | None = Header(default=None, alias="X-Executor-Token"),
                           x_run_token: str | None = Header(default=None, alias="X-Run-Token"),
                           x_fencing_token: int | None = Header(default=None, alias="X-Fencing-Token")):
    db = SessionLocal()
    try:
        executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        if executor is None:
            executor = executor_service.authenticate_cancel_control(
                db, x_executor_id, x_executor_token, run_id, x_run_token, x_fencing_token,
            )
        if executor is None:
            raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
        if not x_run_token or x_fencing_token is None:
            raise HTTPException(status_code=400, detail="缺少运行凭据或 fencing token")
        return executor_queue.heartbeat(db, executor, run_id, x_run_token, x_fencing_token)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except executor_queue.LeaseConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        db.close()


@router.post("/api/executor/runs/{run_id}/cancel-ack")
def executor_run_cancel_ack(run_id: str, request: Request,
                            x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                            x_executor_token: str | None = Header(default=None, alias="X-Executor-Token"),
                            x_run_token: str | None = Header(default=None, alias="X-Run-Token"),
                            x_fencing_token: int | None = Header(default=None, alias="X-Fencing-Token")):
    db = SessionLocal()
    try:
        executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        if executor is None:
            executor = executor_service.authenticate_cancel_control(
                db, x_executor_id, x_executor_token, run_id, x_run_token, x_fencing_token,
            )
        if executor is None:
            raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
        if not x_run_token or x_fencing_token is None:
            raise HTTPException(status_code=400, detail="缺少运行凭据或 fencing token")
        return executor_queue.cancel_ack(db, executor, run_id, x_run_token, x_fencing_token)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except executor_queue.LeaseConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        db.close()


@router.post("/api/executor/runs/{run_id}/events", status_code=status.HTTP_201_CREATED)
def executor_run_event(run_id: str, payload: dict, request: Request,
                       response: Response,
                       x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                       x_executor_token: str | None = Header(default=None, alias="X-Executor-Token"),
                       x_run_token: str | None = Header(default=None, alias="X-Run-Token"),
                       x_fencing_token: int | None = Header(default=None, alias="X-Fencing-Token")):
    db = SessionLocal()
    try:
        executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        if executor is None:
            raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
        if not x_run_token or x_fencing_token is None:
            raise HTTPException(status_code=400, detail="缺少运行凭据或 fencing token")
        body = payload if isinstance(payload, dict) else {}
        result = executor_queue.append_event(
            db, executor, run_id, x_run_token, x_fencing_token,
            body.get("sequence"), str(body.get("type") or ""), body.get("data"),
        )
        response.headers["Cache-Control"] = "no-store"
        return result
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except OverflowError as exc:
        raise HTTPException(status_code=413, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except executor_queue.LeaseConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        db.close()


@router.post("/api/executor/runs/{run_id}/tools")
def executor_run_tool(run_id: str, payload: dict, request: Request, response: Response,
                      x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                      x_executor_token: str | None = Header(default=None, alias="X-Executor-Token"),
                      x_run_token: str | None = Header(default=None, alias="X-Run-Token"),
                      x_fencing_token: int | None = Header(default=None, alias="X-Fencing-Token")):
    """Bridge a remote CLI tool request to AgentFlow's caller-authorized tool set."""
    db = SessionLocal()
    try:
        if x_executor_id and x_executor_token:
            executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        elif x_run_token and x_fencing_token is not None:
            # A subprocess MCP bridge gets only this short-lived, single-run
            # capability; never export the executor's durable daemon secret to
            # the model process tree.
            executor = executor_queue.executor_for_tool_capability(
                db, run_id, x_run_token, x_fencing_token)
        else:
            executor = None
        if executor is None:
            raise HTTPException(status_code=401, detail="executor 或运行工具凭据无效或已撤销")
        if not x_run_token or x_fencing_token is None:
            raise HTTPException(status_code=400, detail="缺少运行凭据或 fencing token")
        body = payload if isinstance(payload, dict) else {}
        result = executor_queue.execute_tool(
            db, executor, run_id, x_run_token, x_fencing_token,
            body.get("name"), body.get("arguments"),
        )
        response.headers["Cache-Control"] = "no-store"
        return result
    except PermissionError as exc:
        _log.warning("run tool auth rejected run_id=%s reason=%s", run_id, str(exc))
        raise HTTPException(status_code=401, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except executor_queue.LeaseConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        db.close()


@router.post("/api/executor/runs/{run_id}/complete")
def executor_run_complete(run_id: str, payload: dict, request: Request,
                          response: Response,
                          x_executor_id: str | None = Header(default=None, alias="X-Executor-ID"),
                          x_executor_token: str | None = Header(default=None, alias="X-Executor-Token"),
                          x_run_token: str | None = Header(default=None, alias="X-Run-Token"),
                          x_fencing_token: int | None = Header(default=None, alias="X-Fencing-Token")):
    db = SessionLocal()
    try:
        executor = executor_service.authenticate(db, x_executor_id, x_executor_token)
        if executor is None:
            raise HTTPException(status_code=401, detail="executor credential 无效或已撤销")
        if not x_run_token or x_fencing_token is None:
            raise HTTPException(status_code=400, detail="缺少运行凭据或 fencing token")
        result = executor_queue.complete_run(
            db, executor, run_id, x_run_token, x_fencing_token, payload,
        )
        response.headers["Cache-Control"] = "no-store"
        return result
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except executor_queue.LeaseConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        db.close()
