"""Verify Mutica's distinct offline gates for run_only and create_issue automations.

Uses isolated HTTP + MySQL + a deterministic local CLI shim; no production data or
external model endpoint is touched.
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
from passwords import hash_password
from mysql_acceptance_db import disposable_mysql_url, MySQLTestConnection

ROOT = Path(__file__).resolve().parents[2]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start_server(env, port, log_path):
    log = log_path.open("a")
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
         "--port", str(port)], cwd=ROOT / "backend", env=env, stdout=log, stderr=log,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError(f"isolated API exited early; see {log_path}")
            try:
                if httpx.get(base + "/api/auth/me", timeout=1).status_code == 401:
                    return process, base, log
            except httpx.HTTPError:
                pass
            time.sleep(.2)
        raise TimeoutError("isolated API startup timed out")
    except Exception:
        process.terminate()
        process.wait(timeout=10)
        log.close()
        raise


def stop_server(process, log):
    process.terminate()
    process.wait(timeout=15)
    log.close()


def start_executor(base, env, area, executor_id, token, log_path):
    state_dir = area / "daemon-state"
    daemon_entry = area / "run_daemon.py"
    daemon_entry.write_text(
        "import importlib.util, os, sys\n"
        f"spec = importlib.util.spec_from_file_location('runtime_daemon', {str(ROOT / 'scripts' / 'runtime-daemon.py')!r})\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "sys.modules[spec.name] = module\n"
        "spec.loader.exec_module(module)\n"
        f"module.STATE_DIR = {str(state_dir)!r}\n"
        f"module.STATE_FILE = {str(state_dir / 'daemon.json')!r}\n"
        "sys.argv = ['runtime-daemon.py', '--api', os.environ['AF_DAEMON_API'], '--interval', '2']\n"
        "raise SystemExit(module.main())\n",
        encoding="utf-8",
    )
    daemon_env = dict(env, PYTHONPATH=os.pathsep.join(
                          [str(ROOT / "scripts"), env.get("PYTHONPATH", "")]),
                      AF_DAEMON_API=base, AF_EXECUTOR_ID=executor_id,
                      AF_EXECUTOR_TOKEN=token)
    log = log_path.open("a")
    process = subprocess.Popen([sys.executable, str(daemon_entry)], cwd=ROOT / "scripts",
                               env=daemon_env, stdout=log, stderr=log)
    return process, log


def stop_executor(process, log):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    if log and not log.closed:
        log.close()


def run():
    database_url = disposable_mysql_url()
    with tempfile.TemporaryDirectory(prefix="agentflow-automation-offline-") as tmp:
        area = Path(tmp)
        users_path = area / "users.json"
        counter_path = area / "cli-count.txt"
        cli_path = area / "fake_dsh.js"
        log_path = Path("/tmp/agentflow-automation-offline-acceptance-api.log")
        log_path.unlink(missing_ok=True)
        cli_path.write_text(
            "#!/usr/bin/env node\n"
            "const fs = require('fs');\n"
            "const args = process.argv.slice(2);\n"
            "if (args.includes('--version')) { console.log('dsh acceptance 1.0'); process.exit(0); }\n"
            "if (args.includes('--list-models')) { process.exit(0); }\n"
            "if (args.includes('--dump-config')) { console.log('- id: agent-default-model\\n  config:\\n    provider: acceptance\\n    model: stub'); process.exit(0); }\n"
            "const p = process.env.AUTOMATION_ACCEPTANCE_COUNTER;\n"
            "const count = fs.existsSync(p) ? Number(fs.readFileSync(p, 'utf8') || '0') : 0;\n"
            "fs.writeFileSync(p, String(count + 1));\n"
            "console.log('AUTOMATION_RESUMED_OK');\n",
            encoding="utf-8",
        )
        cli_path.chmod(0o700)
        password = secrets.token_urlsafe(24)
        users_path.write_text(json.dumps({"users": [{
            "id": "alice", "name": "alice", "role": "member", "active": True,
            "password_hash": hash_password(password), "must_change_password": False,
            "custom_permissions": [], "project_ids": [],
        }]}), encoding="utf-8")
        port = free_port()
        env = dict(os.environ,
            PYTHONPATH=str(ROOT / "backend"),
            DATABASE_URL=database_url,
            ENCRYPTION_KEY=secrets.token_urlsafe(32),
            PROJECT_ROOT=str(area / "workspace"),
            PROJECT_CONFIG_FILE=str(area / "project-state.json"),
            MEMORY_UPLOAD_ROOT=str(area / "uploads"),
            USERS_FILE=str(users_path), AUTH_USERS_FILE=str(users_path),
            DEPLOY_MODE="localhost", AUTH_DEBUG_HEADER_ENABLED="false", METRICS_DEMO="false",
            RUNTIME_EXEC_ENABLED="true", RUNTIME_EXEC_TIMEOUT_SECONDS="30",
            RUNTIME_OFFLINE_AFTER_SECONDS="120",
            AF_RUNTIME_CLI_DSH_BIN=str(cli_path), AF_RUNTIME_CLI_DSH_NODE=shutil.which("node") or "node",
            AF_RUNTIME_DSH_PROFILE="headless", AF_RUNTIME_WORKSPACE_ROOT=str(area / "runtime-workspaces"),
            AUTOMATION_ACCEPTANCE_COUNTER=str(counter_path),
        )

        server, base, log = start_server(env, port, log_path)
        client = httpx.Client(base_url=base, timeout=20)
        daemon = None
        daemon_log = None
        try:
            login = client.post("/api/auth/login", json={"user_id": "alice", "password": password})
            require(login.status_code == 200, f"login failed: {login.text}")
            executor_response = client.post("/api/runtimes/executors", json={"name": "自动化离线恢复验收执行器"})
            require(executor_response.status_code == 201,
                    f"executor create failed: {executor_response.status_code} {executor_response.text}")
            executor_id = executor_response.json()["executor"]["id"]
            executor_token = executor_response.json()["token"]
            daemon, daemon_log = start_executor(
                base, env, area, executor_id, executor_token, area / "daemon.log")
            runtime = None
            ready_deadline = time.monotonic() + 45
            while time.monotonic() < ready_deadline:
                if daemon.poll() is not None:
                    raise RuntimeError(f"executor exited before registration; see {area / 'daemon.log'}")
                response = client.get("/api/runtimes")
                require(response.status_code == 200, response.text)
                runtime = next((row for row in response.json()["runtimes"]
                                if row.get("executor_id") == executor_id and row.get("cli") == "dsh"), None)
                if runtime and runtime.get("task_execution_ready") and runtime.get("status") == "online":
                    break
                time.sleep(.5)
            require(runtime and runtime.get("task_execution_ready") and runtime.get("status") == "online",
                    f"isolated executor did not register online DSh; see {area / 'daemon.log'}")
            agent_response = client.post("/api/agents", json={
                "name": "自动化离线恢复节点", "runtime": "dsh", "model_provider": "cli",
                "runtime_registry_id": runtime["id"], "model_name": "acceptance/stub",
                "system_prompt": "按自动化 Runbook 执行并返回结果。",
            })
            require(agent_response.status_code == 200, f"Agent create failed: {agent_response.text}")
            agent_id = agent_response.json()["id"]
            # Keep the real bound executor row, but stop its heartbeat so the
            # trigger observes the Agent as offline and exercises the queue gate.
            stop_executor(daemon, daemon_log)
            daemon = daemon_log = None
            now = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
            stale = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - 3600))
            with MySQLTestConnection() as db:
                db.execute("UPDATE runtime_registry SET last_seen = ?, updated_at = ? WHERE id = ?",
                           (stale, now, runtime["id"]))
            run_only_response = client.post("/api/automations", json={
                "name": "离线跳过验收自动化", "owner_track": "agent",
                "owner_id_ref": str(agent_id), "exec_mode": "run_only",
                "runbook": {"goal": "离线时不创建任务",
                            "background": "验证 Mutica run_only 触发准入",
                            "constraints": "只返回指定标记", "steps": "输出标记"},
            })
            require(run_only_response.status_code == 200,
                    f"run_only automation create failed: {run_only_response.text}")
            run_only_id = run_only_response.json()["automation"]["id"]
            run_only_response = client.post(f"/api/automations/{run_only_id}/run")
            require(run_only_response.status_code == 202, f"run_only enqueue failed: {run_only_response.text}")
            run_only_run_id = run_only_response.json()["run"]["id"]

            issue_response = client.post("/api/automations", json={
                "name": "离线任务保留验收自动化", "owner_track": "agent",
                "owner_id_ref": str(agent_id), "exec_mode": "create_issue",
                "runbook": {"goal": "恢复后执行并返回 AUTOMATION_RESUMED_OK",
                            "background": "验证 Mutica create_issue 离线保留任务",
                            "constraints": "只返回指定标记", "steps": "输出标记"},
            })
            require(issue_response.status_code == 200,
                    f"create_issue automation create failed: {issue_response.text}")
            issue_auto_id = issue_response.json()["automation"]["id"]
            issue_run_response = client.post(f"/api/automations/{issue_auto_id}/run")
            require(issue_run_response.status_code == 202,
                    f"create_issue enqueue failed: {issue_run_response.text}")
            issue_run_id = issue_run_response.json()["run"]["id"]
            time.sleep(3)
            status = client.get(f"/api/automations/{run_only_id}/runs")
            require(status.status_code == 200, status.text)
            skipped = next(row for row in status.json()["runs"] if row["id"] == run_only_run_id)
            require(skipped["status"] == "skipped" and not skipped.get("task_id")
                    and "运行时离线" in skipped.get("error", ""),
                    f"offline run_only did not skip before creating a task: {skipped}")
            status = client.get(f"/api/automations/{issue_auto_id}/runs")
            require(status.status_code == 200, status.text)
            queued = next(row for row in status.json()["runs"] if row["id"] == issue_run_id)
            require(queued["status"] == "completed" and queued.get("task_id"),
                    f"offline create_issue did not preserve a linked task: {queued}")
            task_response = client.get(f"/api/tasks/{queued['task_id']}/runs")
            require(task_response.status_code == 200, task_response.text)
            task_runs = task_response.json()["runs"]
            require(len(task_runs) == 1 and task_runs[0]["status"] == "queued",
                    f"offline create_issue Agent task did not remain queued: {task_runs}")
            require(not counter_path.exists(), "offline run unexpectedly invoked CLI")
        finally:
            client.close()
            stop_executor(daemon, daemon_log)
            stop_server(server, log)

        server, base, log = start_server(env, port, log_path)
        client = httpx.Client(base_url=base, timeout=20)
        try:
            login = client.post("/api/auth/login", json={"user_id": "alice", "password": password})
            require(login.status_code == 200, f"restart login failed: {login.text}")
            status = client.get(f"/api/automations/{run_only_id}/runs")
            require(status.status_code == 200, status.text)
            survived_skip = next(row for row in status.json()["runs"] if row["id"] == run_only_run_id)
            require(survived_skip["status"] == "skipped" and not survived_skip.get("task_id"),
                    f"offline run_only skip did not survive API restart: {survived_skip}")
            status = client.get(f"/api/automations/{issue_auto_id}/runs")
            require(status.status_code == 200, status.text)
            survived_task = next(row for row in status.json()["runs"] if row["id"] == issue_run_id)
            require(survived_task["status"] == "completed" and survived_task.get("task_id"),
                    f"offline create_issue task did not survive API restart: {survived_task}")
            daemon, daemon_log = start_executor(
                base, env, area, executor_id, executor_token, area / "daemon.log")

            deadline = time.monotonic() + 45
            task_runs = []
            while time.monotonic() < deadline:
                task_response = client.get(f"/api/tasks/{survived_task['task_id']}/runs")
                require(task_response.status_code == 200, task_response.text)
                task_runs = task_response.json()["runs"]
                if task_runs and task_runs[0]["status"] in ("succeeded", "failed", "cancelled"):
                    break
                time.sleep(.5)
            require(len(task_runs) == 1 and task_runs[0]["status"] == "succeeded"
                    and "AUTOMATION_RESUMED_OK" in task_runs[0]["summary"],
                    f"create_issue Agent task did not persist its resumed result: {task_runs}")
            require(counter_path.exists() and counter_path.read_text() == "1",
                    "runtime recovery did not execute exactly once")
            print(json.dumps({"passed": True, "run_only_run_id": run_only_run_id,
                              "run_only_status": survived_skip["status"],
                              "create_issue_run_id": issue_run_id,
                              "create_issue_status": survived_task["status"],
                              "task_status": task_runs[0]["status"], "cli_calls": 1}, ensure_ascii=False))
        finally:
            client.close()
            stop_executor(daemon, daemon_log)
            stop_server(server, log)


if __name__ == "__main__":
    run()
