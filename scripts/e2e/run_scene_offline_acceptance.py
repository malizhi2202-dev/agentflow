"""Verify queued scene recovery across an API restart with an isolated CLI shim.

Uses a disposable MySQL schema and a deterministic local executable. It does
not read or write the configured deployment database or call an external model.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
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


def run():
    database_url = disposable_mysql_url()
    with tempfile.TemporaryDirectory(prefix="agentflow-scene-offline-") as tmp:
        area = Path(tmp)
        users_path = area / "users.json"
        counter_path = area / "cli-count.txt"
        cli_path = area / "fake_cli.py"
        log_path = area / "api.log"
        cli_path.write_text(
            "import os, pathlib\n"
            "p = pathlib.Path(os.environ['SCENE_ACCEPTANCE_COUNTER'])\n"
            "count = int(p.read_text() or '0') if p.exists() else 0\n"
            "p.write_text(str(count + 1))\n"
            "print('SCENE_RESUMED_OK')\n",
            encoding="utf-8",
        )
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
            PROJECT_ROOT=str(area / "workspace"),
            PROJECT_CONFIG_FILE=str(area / "project-state.json"),
            MEMORY_UPLOAD_ROOT=str(area / "uploads"),
            USERS_FILE=str(users_path), AUTH_USERS_FILE=str(users_path),
            DEPLOY_MODE="localhost", AUTH_DEBUG_HEADER_ENABLED="false", METRICS_DEMO="false",
            RUNTIME_EXEC_ENABLED="true", RUNTIME_EXEC_TIMEOUT_SECONDS="30",
            RUNTIME_OFFLINE_AFTER_SECONDS="120",
            RUNTIME_CMD_DSH=f"{sys.executable} {cli_path} {{prompt}}",
            SCENE_ACCEPTANCE_COUNTER=str(counter_path),
        )
        server, base, log = start_server(env, port, log_path)
        try:
            with httpx.Client(base_url=base, timeout=20) as client:
                login = client.post("/api/auth/login", json={"user_id": "alice", "password": password})
                require(login.status_code == 200, f"login failed: {login.text}")
                agent_response = client.post("/api/agents", json={
                    "name": "离线恢复节点", "runtime": "dsh", "model_provider": "cli",
                    "model_name": "acceptance", "system_prompt": "按场景输入执行。",
                })
                require(agent_response.status_code == 200, f"Agent create failed: {agent_response.text}")
                agent_id = agent_response.json()["id"]
                scene_yaml = f"""apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: 离线恢复验收场景
spec:
  agents:
    - name: 恢复节点
      kind: Agent
      spec:
        runtime: dsh
        model:
          provider: cli
          name: acceptance
        agent_id: {agent_id}
  entrypoints: [恢复节点]
  outputs: [恢复节点]
  routes: []
"""
                scene_response = client.post("/api/orchestration/apply", json={
                    "yaml_raw": scene_yaml, "edges_config": [],
                })
                require(scene_response.status_code == 200, f"Scene create failed: {scene_response.text}")
                scene_id = scene_response.json()["scene_id"]

                now = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
                stale = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - 3600))
                with MySQLTestConnection() as db:
                    db.execute("""INSERT INTO runtime_registry
                        (machine_id, machine_name, cli, protocol_family, binary_path, source_file,
                         version, models, models_error, capabilities, executor_id, owner_id,
                         visibility, last_seen, created_at, updated_at)
                        VALUES ('acceptance-machine', 'Acceptance', 'dsh', 'exec', '', '',
                                '', '[]', '', '[]', NULL, 'alice', 'private', ?, ?, ?)""",
                        (stale, now, now))

                invoke = client.post(f"/api/orchestration/{scene_id}/invoke",
                                     json={"input": {"request": "等运行时恢复"}})
                require(invoke.status_code == 200, f"offline invoke failed: {invoke.text}")
                queued = invoke.json()
                require(queued.get("queued") is True and queued.get("status") == "queued",
                        f"offline invocation was not retained: {queued}")
                run_id = queued["run_id"]
                history = client.get(f"/api/orchestration/{scene_id}/runs").json()
                require(history["total"] == 1 and history["runs"][0]["status"] == "queued",
                        f"queued run not visible to its caller: {history}")
        finally:
            stop_server(server, log)

        # Restart with the same DB and still-offline runtime. The run must remain queued.
        server, base, log = start_server(env, port, log_path)
        try:
            with httpx.Client(base_url=base, timeout=5) as client:
                login = client.post("/api/auth/login", json={"user_id": "alice", "password": password})
                require(login.status_code == 200, f"recovery login failed: {login.text}")
                time.sleep(3)
                history = client.get(f"/api/orchestration/{scene_id}/runs").json()
                require(history["runs"][0]["status"] == "queued",
                        f"offline queued run changed during restart: {history}")
                online = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
                with MySQLTestConnection() as db:
                    db.execute("UPDATE runtime_registry SET last_seen=? WHERE cli='dsh' AND owner_id='alice'",
                               (online,))

                deadline = time.monotonic() + 40
                latest = history["runs"][0]
                while time.monotonic() < deadline:
                    latest = client.get(f"/api/orchestration/{scene_id}/runs").json()["runs"][0]
                    if latest["status"] in ("succeeded", "failed"):
                        break
                    time.sleep(.5)
                require(latest["status"] == "succeeded" and latest["output"] == "SCENE_RESUMED_OK",
                        f"scene was not resumed after runtime returned: {latest}; see {log_path}")
                require(counter_path.read_text(encoding="utf-8") == "1",
                        "scene node was executed more than once")
                print(json.dumps({"passed": True, "run_id": run_id,
                    "offline_status": queued["status"], "recovered_status": latest["status"],
                    "output": latest["output"], "node_invocations": 1,
                    "artifacts": str(area)}, ensure_ascii=False))
        finally:
            stop_server(server, log)


if __name__ == "__main__":
    run()
