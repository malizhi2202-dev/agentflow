"""Real CLI -> isolated FastAPI acceptance for task tools and runtime lifecycle.

Run from the repository root:
    ACCEPTANCE_RUNTIME=dsh PYTHONPATH=backend:scripts python3 scripts/e2e/run_runtime_tool_acceptance.py
    ACCEPTANCE_RUNTIME=codex PYTHONPATH=backend:scripts python3 scripts/e2e/run_runtime_tool_acceptance.py

Creates a disposable MySQL schema, user file, API service and runtime daemon.
The resource_revocation scenario substitutes a controlled CLI shim so a live
child process can be stopped deterministically. No deployment service,
database, or user data is used.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from mysql_acceptance_db import disposable_mysql_url, MySQLTestConnection
from passwords import hash_password

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = os.environ.get("ACCEPTANCE_RUNTIME", "dsh").strip().lower()
if RUNTIME not in ("dsh", "codex"):
    raise SystemExit("ACCEPTANCE_RUNTIME 仅支持 dsh 或 codex")
TOOL = os.environ.get("ACCEPTANCE_TOOL", "list_projects").strip().lower()
if TOOL not in ("list_projects", "create_project", "call_mcp_tool",
                "revoke_mcp_permission", "claim_race", "offline_claim",
                "resource_revocation", "profile_revocation", "profile_task", "project_brief"):
    raise SystemExit("ACCEPTANCE_TOOL 不支持所选运行场景")
if TOOL == "profile_revocation" and RUNTIME != "codex":
    raise SystemExit("profile_revocation 当前使用 Codex executor profile")
if TOOL in ("profile_task", "project_brief") and RUNTIME not in ("dsh", "codex"):
    raise SystemExit("profile_task/project_brief 只支持真实 DSh 或 Codex CLI")


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


class AcceptanceArea:
    """Clean successful fixtures; preserve failed fixtures for diagnosis."""
    def __init__(self, prefix):
        self.prefix = prefix
        self.path = None

    def __enter__(self):
        self.path = Path(tempfile.mkdtemp(prefix=self.prefix))
        return self.path

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is None:
            shutil.rmtree(self.path, ignore_errors=True)
        return False


def run():
    database_url = disposable_mysql_url()
    with AcceptanceArea(prefix=f"agentflow-{RUNTIME}-tool-acceptance-") as temp:
        area = Path(temp)
        canary = f"runtime-tool-{secrets.token_hex(4)}"
        created_project_name = f"Created by {RUNTIME.upper()} {canary}"
        mcp_server_file = area / "acceptance_mcp.py"
        mcp_side_effect_file = area / "mcp-calls.txt"
        child_pid_file = area / "cli-child.pid"
        child_stopped_file = area / "cli-child.stopped"
        fake_cli = area / ("codex" if RUNTIME == "codex" else "dsh.js")
        if TOOL in ("resource_revocation", "profile_revocation"):
            if RUNTIME == "codex":
                fake_cli.write_text(
                    "#!/usr/bin/env python3\n"
                    "import os, signal, sys, time\n"
                    "args = sys.argv[1:]\n"
                    "if '--version' in args: print('codex acceptance'); raise SystemExit(0)\n"
                    "if '--list-models' in args: print('acceptance/fake'); raise SystemExit(0)\n"
                    "open(os.environ['AF_ACCEPTANCE_CHILD_PID'], 'w').write(str(os.getpid()))\n"
                    "def stop(*_):\n"
                    " open(os.environ['AF_ACCEPTANCE_CHILD_STOPPED'], 'w').write('stopped')\n"
                    " raise SystemExit(0)\n"
                    "signal.signal(signal.SIGTERM, stop)\n"
                    "while True: time.sleep(1)\n", encoding="utf-8")
                fake_cli.chmod(0o700)
            else:
                fake_cli.write_text(
                    "#!/usr/bin/env node\n"
                    "const fs = require('fs');\n"
                    "const args = process.argv.slice(2);\n"
                    "if (args.includes('--version')) { console.log('dsh acceptance'); process.exit(0); }\n"
                    "if (args.includes('--list-models')) { console.log('acceptance/fake'); process.exit(0); }\n"
                    "fs.writeFileSync(process.env.AF_ACCEPTANCE_CHILD_PID, String(process.pid));\n"
                    "process.on('SIGTERM', () => { fs.writeFileSync(process.env.AF_ACCEPTANCE_CHILD_STOPPED, 'stopped'); process.exit(0); });\n"
                    "setInterval(() => {}, 1000);\n", encoding="utf-8")
        if TOOL in ("call_mcp_tool", "revoke_mcp_permission"):
            if TOOL == "call_mcp_tool":
                mcp_function = (
                    "@m.tool(annotations=ToolAnnotations(readOnlyHint=False))\n"
                    "def record(value: str) -> str:\n"
                    "    with Path(os.environ['AF_ACCEPTANCE_MCP_OUTPUT']).open('a') as f:\n"
                    "        f.write(value + '\\n')\n"
                    "    return value\n"
                )
            else:
                mcp_function = (
                    "@m.tool(annotations=ToolAnnotations(readOnlyHint=True))\n"
                    "def slow_lookup(value: str) -> str:\n"
                    "    time.sleep(3)\n"
                    "    return value\n"
                )
            mcp_server_file.write_text(
                "from mcp.server.fastmcp import FastMCP\n"
                "from mcp.types import ToolAnnotations\n"
                "from pathlib import Path\n"
                "import os, time\n"
                "m = FastMCP('AgentFlow acceptance')\n"
                + mcp_function
                + "if __name__ == '__main__': m.run(transport='stdio')\n",
                encoding="utf-8",
            )
        username, password = "acceptance", secrets.token_urlsafe(24)
        (area / "users.json").write_text(json.dumps({"users": [{
            "id": username, "name": username, "role": "member", "active": True,
            "password_hash": hash_password(password), "must_change_password": False,
            "custom_permissions": ["project:read", "project:write"], "project_ids": [],
        }]}))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        env = dict(os.environ,
            PYTHONPATH=f"{ROOT / 'backend'}:{ROOT / 'scripts'}",
            PROJECT_ROOT=str(area / "project-root"),
            PROJECT_CONFIG_FILE=str(area / "project-state.json"),
            MEMORY_UPLOAD_ROOT=str(area / "uploads"),
            DATABASE_URL=database_url,
            DEPLOY_MODE="localhost", AUTH_DEBUG_HEADER_ENABLED="false",
            RUNTIME_EXEC_ENABLED="false", METRICS_DEMO="false",
            AF_RUNTIME_WORKSPACE_ROOT=str(area / "workspaces"))
        (area / "workspaces").mkdir()
        server_log = (area / "server.log").open("w")
        daemon_log = (area / "daemon.log").open("w")
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT / "backend", env=env, stdout=server_log, stderr=server_log)
        daemon = None
        client = None
        try:
            base = f"http://127.0.0.1:{port}"
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError(f"isolated API exited; artifacts={area}")
                try:
                    if httpx.get(base + "/api/auth/me", timeout=1).status_code == 401:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.2)
            else:
                raise TimeoutError(f"isolated API startup timed out; artifacts={area}")

            client = httpx.Client(base_url=base, timeout=180)

            def call(method, path, **kwargs):
                response = client.request(method, path, **kwargs)
                require(response.is_success,
                        f"{method} {path}: {response.status_code} {response.text[:1000]}")
                return response.json()

            login = call("POST", "/api/auth/login", json={"user_id": username, "password": password})
            require(login.get("user", {}).get("id") == username, f"unexpected login: {login}")
            workspace = None
            runtime_profile = None
            if TOOL in ("profile_revocation", "profile_task", "project_brief"):
                workspace = call("POST", "/api/workspaces", json={"name": f"Profile smoke {canary}"})["workspace"]
                client.headers["X-Workspace-ID"] = str(workspace["id"])
                if TOOL == "profile_revocation":
                    command_name = str(fake_cli)
                elif RUNTIME == "codex":
                    command_name = shutil.which("codex")
                else:
                    command_name = str((ROOT / ".." / "deepseek-harness" / "apps" / "cli" / "lib" / "bin.js").resolve())
                require(bool(command_name), f"真实 {RUNTIME.upper()} CLI 未在 PATH 中")
                runtime_profile = call("POST", f"/api/workspaces/{workspace['id']}/runtime-profiles", json={
                    "display_name": f"{RUNTIME.upper()} profile {canary}", "runtime_type": RUNTIME,
                    "command_name": command_name, "fixed_args": [],
                    "description": f"isolated {TOOL} acceptance",
                })
            created = call("POST", "/api/runtimes/executors", json={"name": f"{RUNTIME} tool acceptance"})
            executor = created["executor"]
            daemon_entry = area / "run_daemon.py"
            daemon_entry.write_text(
                "import importlib.util, os, sys\n"
                f"spec=importlib.util.spec_from_file_location('runtime_daemon',{str(ROOT / 'scripts' / 'runtime-daemon.py')!r})\n"
                "mod=importlib.util.module_from_spec(spec); sys.modules[spec.name]=mod; spec.loader.exec_module(mod)\n"
                f"mod.STATE_DIR={str(area / 'state')!r}; mod.STATE_FILE={str(area / 'state' / 'daemon.json')!r}\n"
                "sys.argv=['runtime-daemon.py','--api',os.environ['AF_DAEMON_API'],'--interval','2']\n"
                "raise SystemExit(mod.main())\n", encoding="utf-8")
            daemon_env = dict(env, AF_DAEMON_API=base, AF_EXECUTOR_ID=executor["id"],
                              AF_EXECUTOR_TOKEN=created["token"])
            if TOOL in ("resource_revocation", "profile_revocation"):
                daemon_env.update(AF_ACCEPTANCE_CHILD_PID=str(child_pid_file),
                                  AF_ACCEPTANCE_CHILD_STOPPED=str(child_stopped_file))
                if RUNTIME == "codex":
                    daemon_env.update(AF_RUNTIME_CLI_CODEX_BIN=str(fake_cli),
                                      AF_RUNTIME_CODEX_EXECUTION_MODE="exec")
                else:
                    daemon_env.update(AF_RUNTIME_CLI_DSH_BIN=str(fake_cli),
                                      AF_RUNTIME_CLI_DSH_NODE=shutil.which("node") or "node")
            if TOOL in ("profile_task", "project_brief"):
                if RUNTIME == "codex":
                    daemon_env["AF_RUNTIME_CODEX_EXECUTION_MODE"] = "exec"
            daemon = subprocess.Popen([sys.executable, str(daemon_entry)], cwd=ROOT / "scripts",
                                      env=daemon_env, stdout=daemon_log, stderr=daemon_log)
            runtime = None
            deadline = time.monotonic() + 150
            while time.monotonic() < deadline:
                require(daemon.poll() is None, f"runtime daemon exited; artifacts={area}")
                rows = call("GET", "/api/runtimes")["runtimes"]
                runtime = next((row for row in rows if row.get("executor_id") == executor["id"]
                                and row.get("cli") == RUNTIME
                                and (row.get("profile_id") == runtime_profile["id"]
                                     if runtime_profile else row.get("profile_id") is None)), None)
                if runtime and runtime.get("task_execution_ready") and runtime.get("status") == "online":
                    break
                time.sleep(.5)
            else:
                raise TimeoutError(f"executor did not register online; artifacts={area}")

            if TOOL in ("claim_race", "offline_claim"):
                daemon.terminate()
                daemon.wait(timeout=15)
                daemon = None

            project = call("POST", "/api/projects", json={
                "name": (f"{RUNTIME.upper()} project brief target" if TOOL == "project_brief"
                         else f"{RUNTIME.upper()} tool target {canary}"),
                "requirement_raw": "Temporary project used to verify real task tool calls.",
                **({"description": f"验收标记：{canary}"} if TOOL == "project_brief" else {}),
            })
            local_checkout = None
            resource = None
            if TOOL == "resource_revocation":
                local_checkout = area / "resource-checkout"
                local_checkout.mkdir()
                (local_checkout / "README.md").write_text("resource revocation acceptance\n", encoding="utf-8")
                resource = call("POST", f"/api/projects/{project['id']}/resources", json={
                    "type": "local_directory", "executor_id": executor["id"],
                    "local_path": str(local_checkout), "execution_mode": "in_place",
                })["resource"]
            agent = call("POST", "/api/agents", json={
                "name": f"{RUNTIME.upper()} tool acceptance Agent", "runtime": RUNTIME,
                "runtime_registry_id": None if runtime_profile else runtime["id"],
                **({"workspace_id": workspace["id"], "runtime_profile_id": runtime_profile["id"]}
                   if runtime_profile else {}),
                "model_provider": "cli", "model_name": "",
                "system_prompt": "Use the available native AgentFlow tools when asked. Never invent tool results.",
            })
            mcp_tool = None
            if TOOL in ("call_mcp_tool", "revoke_mcp_permission"):
                mcp_tool = call("POST", "/api/tools", json={
                    "name": "approval acceptance server", "type": "mcp",
                    "description": "Isolated tool used to verify the human approval gate.",
                    "mcp_host_config": {"transport": "stdio", "command": sys.executable,
                                        "args": [str(mcp_server_file)],
                                        "env": {"AF_ACCEPTANCE_MCP_OUTPUT": str(mcp_side_effect_file)}},
                })
                call("POST", f"/api/agents/{agent['id']}/tools",
                     json={"tool_id": mcp_tool["id"]})
            task_description = (
                f"请实际调用 {TOOL} 一次。"
                + (f"创建名称严格为「{created_project_name}」的新项目，然后只汇报完整项目名称。"
                   if TOOL == "create_project" else
                   f"找到名称中包含 {canary} 的项目，然后只汇报该项目的完整名称。"
                   if TOOL == "list_projects" else
                   f"请调用 call_mcp_tool，server 为 tool:{mcp_tool['id']}，name 为 record，"
                   f"arguments 为 {{\"value\":\"{canary}\"}}。首次调用不要传 approval_id。"
                   "如果返回 approval_required，请不要结束；使用返回的 approval_id 和完全相同的参数再次调用，"
                   "直到工具成功写入并返回结果后再汇报。"
                   if TOOL == "call_mcp_tool" else
                   f"请调用 call_mcp_tool，server 为 tool:{mcp_tool['id']}，name 为 slow_lookup，"
                   f"arguments 为 {{\"value\":\"{canary}\"}}，然后汇报工具结果。"
                   if TOOL == "revoke_mcp_permission" else
                   "运行时离线排队验收任务。"
                   if TOOL == "offline_claim" else
                   "等待本验收流程撤销项目资源并停止当前运行。"
                   if TOOL == "resource_revocation" else
                   f"Reply with exactly this acceptance token and no other text: {canary}. Do not call tools."
                   if TOOL == "profile_task" else
                   "Read the active project description in your task context. Reply with exactly its acceptance token and no other text. Do not call tools."
                   if TOOL == "project_brief" else
                   "等待本验收流程停用工作区运行时配置并停止当前运行。"
                   if TOOL == "profile_revocation" else
                   "并发领取验收任务：保留 run 排队，等待两个领取请求竞争。")
                + ("" if TOOL in ("profile_task", "project_brief")
                   else "不要猜测、编造或用其他方式替代工具调用。")
            )
            run_started_at = time.monotonic()
            task = call("POST", "/api/tasks", json={
                "title": (f"Read project description through isolated {RUNTIME.upper()} profile"
                          if TOOL == "project_brief" else
                          f"Return isolated {RUNTIME.upper()} profile acceptance token"
                          if TOOL == "profile_task" else f"Use {TOOL} and report the acceptance canary"),
                "description": task_description,
                **({"project_id": project["id"]}
                   if TOOL in ("resource_revocation", "project_brief") else {}),
                "assignee_kind": "agent", "assignee_id": str(agent["id"]),
                "status": "todo", "triage_state": "triaged",
            })
            task_id = task["task"]["id"]
            require(task.get("run"), f"task did not queue: {task}")

            if TOOL in ("resource_revocation", "profile_revocation"):
                child_deadline = time.monotonic() + 30
                while time.monotonic() < child_deadline and not child_pid_file.exists():
                    require(daemon.poll() is None, f"runtime daemon exited before CLI start; artifacts={area}")
                    current_runs = call("GET", f"/api/tasks/{task['task']['id']}/runs")["runs"]
                    if current_runs and current_runs[0]["status"] in ("failed", "cancelled", "succeeded"):
                        raise AssertionError(f"run finished before fake CLI start: {current_runs[0]}; "
                                             f"daemon_log={daemon_log.name}; artifacts={area}")
                    time.sleep(.2)
                require(child_pid_file.exists(), f"CLI child did not start; artifacts={area}; "
                        f"daemon_log={daemon_log.name}")
                if TOOL == "resource_revocation":
                    changed = call("DELETE", f"/api/projects/{project['id']}/resources/{resource['id']}")
                    require(changed.get("ok") is True, f"resource deletion failed: {changed}")
                else:
                    changed = call("PATCH", f"/api/workspaces/{workspace['id']}/runtime-profiles/{runtime_profile['id']}",
                                   json={"enabled": False})
                    require(changed.get("enabled") is False, f"profile was not disabled: {changed}")
                deadline = time.monotonic() + 35
                runs = []
                while time.monotonic() < deadline:
                    runs = call("GET", f"/api/tasks/{task['task']['id']}/runs")["runs"]
                    if runs and runs[0]["status"] in ("cancelled", "failed", "succeeded"):
                        break
                    time.sleep(.25)
                require(runs and runs[0]["status"] == "cancelled",
                        f"resource revocation did not cancel the active run: {runs}")
                require(child_stopped_file.exists(), "CLI process did not handle executor SIGTERM")
                db = MySQLTestConnection()
                try:
                    lease_count = db.execute(
                        "SELECT count(*) FROM work_item_run_leases WHERE run_id=?",
                        (runs[0]["run_id"],)).fetchone()[0]
                    event_types = [row[0] for row in db.execute(
                        "SELECT event_type FROM execution_events WHERE run_id=? ORDER BY sequence",
                        (runs[0]["run_id"],)).fetchall()]
                finally:
                    db.close()
                require(lease_count == 0, f"cancelled resource run left a lease: {lease_count}")
                require("cancelled" in event_types,
                        f"stop event missing: {event_types}")
                if TOOL == "resource_revocation":
                    require("warning" in event_types,
                            f"resource revocation warning event missing: {event_types}")
                print(json.dumps({"passed": True, "runtime": RUNTIME,
                    "scenario": ("workspace runtime profile revocation stops live CLI process"
                                 if TOOL == "profile_revocation" else "resource revocation stops live CLI process"),
                    "run_status": runs[0]["status"], "child_stopped": child_stopped_file.exists(),
                    "lease_count": lease_count, "events": event_types,
                    **({"runtime_profile_id": runtime_profile["id"]} if runtime_profile else {})}, ensure_ascii=False))
                return

            if TOOL == "offline_claim":
                import datetime
                db = MySQLTestConnection()
                try:
                    # Registry timestamps are naive UTC in MySQL. Using local
                    # wall time can move this into the future on UTC+ hosts and
                    # accidentally leave the executor online.
                    stale_time = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
                                  - datetime.timedelta(minutes=10)).isoformat(sep=" ")
                    db.execute("UPDATE runtime_registry SET last_seen=? WHERE id=?",
                               (stale_time, runtime["id"]))
                    db.commit()
                finally:
                    db.close()
                offline_claim = call("POST", "/api/executor/claim", headers={
                    "X-Executor-ID": executor["id"], "X-Executor-Token": created["token"],
                }, json={})
                require(offline_claim.get("claim") is None,
                        f"offline runtime unexpectedly received a task: {offline_claim}")
                db = MySQLTestConnection()
                try:
                    run_row = db.execute("SELECT status FROM work_item_runs WHERE run_id=?",
                                         (task["run"]["run_id"],)).fetchone()
                    lease_count = db.execute("SELECT count(*) FROM work_item_run_leases WHERE run_id=?",
                                             (task["run"]["run_id"],)).fetchone()[0]
                finally:
                    db.close()
                require(run_row and run_row[0] == "queued" and lease_count == 0,
                        f"offline run did not remain queued: {run_row}, leases={lease_count}")
                print(json.dumps({"passed": True, "runtime": RUNTIME,
                    "scenario": "offline executor leaves run queued",
                    "claim": offline_claim.get("claim"), "run_status": run_row[0],
                    "lease_count": lease_count}, ensure_ascii=False))
                return

            if TOOL == "claim_race":
                from concurrent.futures import ThreadPoolExecutor
                import threading

                barrier = threading.Barrier(2)
                executor_headers = {"X-Executor-ID": executor["id"],
                                    "X-Executor-Token": created["token"]}

                def concurrent_claim():
                    with httpx.Client(base_url=base, timeout=45) as claimant:
                        barrier.wait(timeout=10)
                        response = claimant.post("/api/executor/claim",
                                                 headers=executor_headers, json={})
                        return response.status_code, response.text, (
                            response.json() if response.headers.get("content-type", "").startswith(
                                "application/json") else None)

                with ThreadPoolExecutor(max_workers=2) as pool:
                    outcomes = list(pool.map(lambda _index: concurrent_claim(), range(2)))
                require(all(status == 200 for status, _body, _data in outcomes),
                        f"concurrent claim returned a non-200 response: {outcomes}")
                claims = [data.get("claim") for _status, _body, data in outcomes]
                winners = [claim for claim in claims if claim]
                require(len(winners) == 1 and winners[0]["run_id"] == task["run"]["run_id"],
                        f"expected exactly one winner for the queued run: {outcomes}")
                db = MySQLTestConnection()
                try:
                    run_row = db.execute(
                        "SELECT status, lease_generation FROM work_item_runs WHERE run_id=?",
                        (task["run"]["run_id"],)).fetchone()
                    lease_count = db.execute(
                        "SELECT count(*) FROM work_item_run_leases WHERE run_id=?",
                        (task["run"]["run_id"],)).fetchone()[0]
                finally:
                    db.close()
                require(run_row and run_row[0] == "running" and lease_count == 1,
                        f"claim race created invalid run/lease state: {run_row}, leases={lease_count}")
                print(json.dumps({"passed": True, "runtime": RUNTIME,
                    "scenario": "two simultaneous claims for one run",
                    "claim_responses": ["won" if claim else "empty" for claim in claims],
                    "run_status": run_row[0], "lease_count": lease_count}, ensure_ascii=False))
                return

            approval_id = None
            permission_revoked = False
            permission_revoked_at = None
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                require(daemon.poll() is None, f"runtime daemon exited during run; artifacts={area}")
                runs = call("GET", f"/api/tasks/{task_id}/runs")["runs"]
                if TOOL == "call_mcp_tool" and approval_id is None:
                    pending = call("GET", f"/api/approvals?agent_id={agent['id']}&status=pending")["approvals"]
                    approval = next((row for row in pending
                                     if (row.get("form_data") or {}).get("action") == "mcp_call"
                                     and (row.get("form_data") or {}).get("server") == f"tool:{mcp_tool['id']}"
                                     and (row.get("form_data") or {}).get("tool") == "record"), None)
                    if approval:
                        approved = call("POST", f"/api/approvals/{approval['id']}/respond",
                                        json={"status": "approved",
                                              "response_data": {"source": "isolated acceptance user"}})
                        approval_id = approved["approval"]["id"]
                if TOOL == "revoke_mcp_permission" and not permission_revoked and runs:
                    current_events = call("GET", f"/api/tasks/{task_id}/runs/{runs[0]['id']}/events")["events"]
                    if any(row["type"] == "tool_call" for row in current_events):
                        users_file = area / "users.json"
                        users_data = json.loads(users_file.read_text(encoding="utf-8"))
                        users_data["users"][0]["custom_permissions"] = ["project:write"]
                        replacement = users_file.with_suffix(".json.tmp")
                        replacement.write_text(json.dumps(users_data), encoding="utf-8")
                        replacement.replace(users_file)
                        permission_revoked = True
                        permission_revoked_at = time.monotonic()
                if runs and runs[0]["status"] in ("succeeded", "failed", "cancelled"):
                    break
                time.sleep(.5)
            else:
                raise TimeoutError(f"task run timed out; artifacts={area}")
            run_duration = time.monotonic() - run_started_at
            expected_status = "cancelled" if TOOL == "revoke_mcp_permission" else "succeeded"
            require(runs[0]["status"] == expected_status, f"unexpected task status: {runs[0]}")
            if TOOL == "revoke_mcp_permission":
                revoke_latency = (time.monotonic() - permission_revoked_at
                                  if permission_revoked_at is not None else None)
                require(permission_revoked and revoke_latency is not None and revoke_latency < 45,
                        f"permission revocation did not stop the run within 45s of revocation: "
                        f"latency={revoke_latency!r}s, total_run={run_duration:.1f}s")
            if TOOL != "revoke_mcp_permission":
                require(canary in runs[0]["summary"], f"final answer omitted canary: {runs[0]['summary']}")
            if TOOL in ("profile_task", "project_brief"):
                require(runs[0]["summary"].strip() == canary,
                        f"profile-backed CLI did not return the exact token: {runs[0]['summary']!r}")
                usage_evidence = {}
                if os.environ.get("ACCEPTANCE_VERIFY_USAGE") == "1":
                    db = MySQLTestConnection()
                    try:
                        reported = db.execute(
                            "SELECT runtime_registry_id, usage_input_tokens, usage_output_tokens, "
                            "usage_cache_read_tokens, usage_cost_usd_ticks "
                            "FROM work_item_runs WHERE run_id=?",
                            (runs[0]["run_id"],),
                        ).fetchone()
                    finally:
                        db.close()
                    require(reported is not None and reported[0] is not None,
                            "real CLI task did not persist the claimed runtime identity")
                    require(reported[1] is not None and reported[1] > 0,
                            f"real CLI did not report input token usage: {reported}")
                    usage_rows = call("GET", f"/api/runtimes/{reported[0]}/usage?days=1")
                    require(sum(row["input_tokens"] for row in usage_rows) == reported[1],
                            f"runtime daily report does not match accepted run: {usage_rows}")
                    require(sum(row["cache_read_tokens"] for row in usage_rows) == reported[3],
                            f"runtime cache report does not match accepted run: {usage_rows}")
                    expected_uncosted_cache = reported[3] if reported[4] is None else 0
                    require(sum(row["uncosted_cache_read_tokens"] for row in usage_rows)
                            == expected_uncosted_cache,
                            f"runtime uncosted cache report does not match accepted run: {usage_rows}")
                    agent_rows = call("GET", f"/api/runtimes/{reported[0]}/usage/by-agent?days=1")
                    require(any(row["agent_id"] == str(agent["id"]) and row["task_count"] == 1
                                for row in agent_rows),
                            f"runtime Agent report does not include accepted run: {agent_rows}")
                    hour_rows = call("GET", f"/api/runtimes/{reported[0]}/usage/by-hour?days=1")
                    require(sum(row["input_tokens"] for row in hour_rows) == reported[1],
                            f"runtime hourly report does not match accepted run: {hour_rows}")
                    usage_evidence = {"input_tokens": reported[1], "output_tokens": reported[2],
                                      "cache_read_tokens": reported[3],
                                      "cost_reported": reported[4] is not None}
                print(json.dumps({"passed": True, "runtime": RUNTIME,
                    "scenario": ("project description consumed by real CLI"
                                 if TOOL == "project_brief" else
                                 f"real {RUNTIME.upper()} task through workspace runtime profile"),
                    "runtime_profile_id": runtime_profile["id"], "task_status": runs[0]["status"],
                    "exact_reply_verified": True, "duration_seconds": round(run_duration, 2),
                    **usage_evidence},
                    ensure_ascii=False))
                return
            events = call("GET", f"/api/tasks/{task_id}/runs/{runs[0]['id']}/events")["events"]
            calls = [row for row in events if row["type"] == "tool_call"]
            results = [row for row in events if row["type"] == "tool_result"]
            expected_calls = 2 if TOOL == "call_mcp_tool" else 1
            expected_tool_name = ("call_mcp_tool" if TOOL in ("call_mcp_tool", "revoke_mcp_permission")
                                  else TOOL)
            require(len(calls) == expected_calls and all(
                row["data"].get("name") == expected_tool_name for row in calls),
                    f"expected {expected_calls} real {TOOL} call event(s): {calls}")
            expected_results = 0 if TOOL == "revoke_mcp_permission" else expected_calls
            require(len(results) == expected_results,
                    f"expected {expected_results} persisted tool results: {results}")
            if TOOL == "call_mcp_tool":
                require("approval_required" in results[0]["data"].get("output", "")
                        and canary in results[1]["data"].get("output", ""),
                        f"approval and approved result were not persisted: {results}")
            elif TOOL not in ("revoke_mcp_permission",):
                require(canary in results[0]["data"].get("output", ""),
                        f"tool result was not persisted with the project canary: {results}")
            if TOOL == "create_project":
                projects = call("GET", "/api/projects")["projects"]
                require(any(row.get("name") == created_project_name for row in projects),
                        f"write tool did not create the requested project: {created_project_name}")
            elif TOOL == "call_mcp_tool":
                require(mcp_side_effect_file.read_text(encoding="utf-8") == canary + "\n",
                        "approved MCP side effect did not happen exactly once")
                approvals = call("GET", f"/api/approvals?agent_id={agent['id']}&status=consumed")["approvals"]
                require(approval_id is not None and any(row["id"] == approval_id for row in approvals),
                        "approved MCP request was not consumed exactly once")
            elif TOOL == "revoke_mcp_permission":
                require(permission_revoked, "acceptance did not revoke permission during MCP execution")
                require(not mcp_side_effect_file.exists(), "read-only MCP probe unexpectedly wrote a side effect")
                require(any(row["type"] == "cancelled" for row in events),
                        f"revoked run lacks a cancelled terminal event: {events}")

            db = MySQLTestConnection()
            try:
                lease_rows = db.execute("SELECT count(*) FROM work_item_run_leases").fetchone()[0]
                token_digest = db.execute("SELECT executor_token_digest FROM work_item_runs WHERE id=?",
                                          (runs[0]["id"],)).fetchone()
            finally:
                db.close()
            require(lease_rows == 0, f"completed run retained a lease: {lease_rows}")
            require(token_digest is not None, "completed task run row disappeared")
            print(json.dumps({"passed": True, "runtime": RUNTIME,
                "task_status": runs[0]["status"], "tool_calls": len(calls),
                "tool_name": calls[0]["data"]["name"], "canary": canary,
                "duration_seconds": round(run_duration, 2),
                **({"revocation_latency_seconds": round(revoke_latency, 2)}
                   if TOOL == "revoke_mcp_permission" else {}),
                "project_write_verified": TOOL == "create_project",
                "human_approval_verified": TOOL == "call_mcp_tool",
                "permission_revocation_verified": TOOL == "revoke_mcp_permission",
                "checks": ["real_cli_tool_request", "real_fastapi_run_token_authorization",
                           "caller_scoped_tool_execution", "tool_call_result_event_persistence",
                           "task_completion_after_tool_response", "run_lease_cleanup"]},
                ensure_ascii=False))
        except Exception:
            print(f"Acceptance artifacts preserved: {area}", file=sys.stderr)
            raise
        finally:
            if client is not None:
                client.close()
            if daemon is not None and daemon.poll() is None:
                daemon.terminate()
                try:
                    daemon.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    daemon.kill(); daemon.wait()
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    server.kill(); server.wait()
            server_log.close()
            daemon_log.close()


if __name__ == "__main__":
    run()
