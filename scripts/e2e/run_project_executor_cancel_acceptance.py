"""Verify daemon cancellation preserves a committed project branch for retry.

Run from the repository root:
    PYTHONPATH=backend:scripts python3 scripts/e2e/run_project_executor_cancel_acceptance.py

A deterministic Codex-compatible test executable pauses after a real worktree edit;
all executor discovery, HTTP leases/events, cancellation acknowledgement and retry
still use the real runtime daemon and isolated FastAPI/MySQL service.
"""
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from passwords import hash_password
from mysql_acceptance_db import disposable_mysql_url, MySQLTestConnection

ROOT = Path(__file__).resolve().parents[2]
DATABASE_URL = disposable_mysql_url()
area = Path(tempfile.mkdtemp(prefix="agentflow-project-cancel-"))
workroot = area / "workspaces"
workroot.mkdir()
state = area / "fake-codex"
state.mkdir()
user, password = "acceptance", secrets.token_urlsafe(24)
(area / "users.json").write_text(json.dumps({"users": [{
    "id": user, "name": user, "role": "member", "active": True,
    "password_hash": hash_password(password), "must_change_password": False,
    "custom_permissions": ["project:read", "project:write"], "project_ids": [],
}]}), encoding="utf-8")
with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]

fake_codex = area / "codex-test-double"
fake_codex.write_text("""#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
if '--version' in args:
    print('codex-cli acceptance-test-double 1')
    raise SystemExit(0)
if '--list-models' in args:
    print('acceptance/test-model')
    raise SystemExit(0)
if '--help' in args or '-h' in args:
    print('codex-cli acceptance-test-double help')
    raise SystemExit(0)
state = Path(os.environ['AF_ACCEPTANCE_FAKE_CODEX_STATE'])
counter = state / 'count'
number = int(counter.read_text() if counter.exists() else '0') + 1
counter.write_text(str(number))
readme = Path.cwd() / 'README'
content = readme.read_text(encoding='utf-8')
crash_mode = (state / 'crash-mode').exists()
marker = 'CRASHED_RUN_CHANGE' if crash_mode else 'CANCELLED_RUN_CHANGE'
resumed = 'CRASH_RESUMED_RUN_CHANGE' if crash_mode else 'RESUMED_RUN_CHANGE'
if marker not in content:
    readme.write_text(content + '\\n' + marker + '\\n', encoding='utf-8')
    ready = 'crash-run-ready' if crash_mode else 'first-run-ready'
    (state / ready).write_text('ready')
    if crash_mode:
        (state / 'crash-cli-pid').write_text(str(os.getpid()))
    print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'partial edit is ready'}}), flush=True)
    time.sleep(120)
else:
    if crash_mode:
        (state / 'crash-retry-cli-started').write_text('started')
    readme.write_text(content + resumed + '\\n', encoding='utf-8')
    print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'resumed from cancelled branch'}}), flush=True)
    print(json.dumps({'type':'turn.completed','usage':{'input_tokens':1,'output_tokens':2}}), flush=True)
""", encoding="utf-8")
fake_codex.chmod(0o700)

env = dict(os.environ,
    PYTHONPATH=f"{ROOT / 'backend'}:{ROOT / 'scripts'}",
    PROJECT_ROOT=str(area / "project-root"),
    PROJECT_CONFIG_FILE=str(area / "projects.json"),
    MEMORY_UPLOAD_ROOT=str(area / "uploads"),
    DATABASE_URL=DATABASE_URL,
    DEPLOY_MODE="localhost", AUTH_DEBUG_HEADER_ENABLED="false",
    RUNTIME_EXEC_ENABLED="false", METRICS_DEMO="false",
    AF_RUNTIME_WORKSPACE_ROOT=str(workroot),
    AF_RUNTIME_CODEX_EXECUTION_MODE="exec",
    AF_RUNTIME_CLI_CODEX_BIN=str(fake_codex),
    AF_ACCEPTANCE_FAKE_CODEX_STATE=str(state))
server_log = (area / "server.log").open("w")
daemon_log = (area / "daemon.log").open("w")
server = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
                          cwd=ROOT / "backend", env=env, stdout=server_log, stderr=server_log)
daemon = None
client = None
try:
    base = f"http://127.0.0.1:{port}"
    last_probe = "no response"
    for _ in range(300):
        if server.poll() is not None:
            raise RuntimeError(f"isolated server exited; log={area / 'server.log'}")
        try:
            response = httpx.get(base + "/api/auth/me", timeout=2, trust_env=False)
            last_probe = f"HTTP {response.status_code}"
            if response.status_code == 401:
                break
        except httpx.HTTPError as exc:
            last_probe = f"{type(exc).__name__}: {exc}"
        time.sleep(.2)
    else:
        server_log.flush()
        log_tail = (area / "server.log").read_text(encoding="utf-8", errors="replace")[-6000:]
        raise TimeoutError(f"isolated server startup timed out; last_probe={last_probe}; server_log_tail={log_tail}")

    client = httpx.Client(base_url=base, timeout=30)
    login = client.post("/api/auth/login", json={"user_id": user, "password": password})
    assert login.status_code == 200, login.text
    workspace = client.post("/api/workspaces", json={
        "name": "任务取消恢复验收工作区", "issue_prefix": "EXE",
    })
    assert workspace.status_code == 201, workspace.text
    client.headers["X-Workspace-ID"] = str(workspace.json()["workspace"]["id"])

    def call(method, path, **kwargs):
        response = client.request(method, path, **kwargs)
        assert response.is_success, f"{method} {path}: {response.status_code} {response.text}"
        return response.json()

    secret = call("POST", "/api/runtimes/executors", json={"name": "Cancel and Resume Acceptance"})
    executor_id, token = secret["executor"]["id"], secret["token"]
    state_dir = area / "daemon-state"
    daemon_entry = area / "run_daemon.py"
    daemon_entry.write_text(
        "import importlib.util, os, sys\n"
        f"spec = importlib.util.spec_from_file_location('runtime_daemon', {str(ROOT / 'scripts' / 'runtime-daemon.py')!r})\n"
        "runtime_daemon = importlib.util.module_from_spec(spec)\n"
        "sys.modules[spec.name] = runtime_daemon\n"
        "spec.loader.exec_module(runtime_daemon)\n"
        "import runtime_executor, traceback\n"
        "runtime_executor.HEARTBEAT_SECONDS = 0.25\n"
        "original_execute = runtime_executor.execute_one_claim\n"
        "def traced_execute(*args, **kwargs):\n"
        "    try: return original_execute(*args, **kwargs)\n"
        f"    except BaseException:\n        open({str(state_dir / 'executor-error.log')!r}, 'w').write(traceback.format_exc())\n        raise\n"
        "runtime_executor.execute_one_claim = traced_execute\n"
        f"runtime_daemon.STATE_DIR = {str(state_dir)!r}\n"
        f"runtime_daemon.STATE_FILE = {str(state_dir / 'daemon.json')!r}\n"
        "sys.argv = ['runtime-daemon.py', '--api', os.environ['AF_DAEMON_API'], '--interval', '1']\n"
        "raise SystemExit(runtime_daemon.main())\n",
        encoding="utf-8",
    )
    daemon_env = dict(env, AF_DAEMON_API=base, AF_EXECUTOR_ID=executor_id,
                      AF_EXECUTOR_TOKEN=token)
    daemon = subprocess.Popen([sys.executable, str(daemon_entry)], cwd=ROOT / "scripts",
                              env=daemon_env, stdout=daemon_log, stderr=daemon_log)
    runtime = None
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if daemon.poll() is not None:
            raise RuntimeError(f"daemon exited before registration; log={area / 'daemon.log'}")
        rows = call("GET", "/api/runtimes")["runtimes"]
        runtime = next((row for row in rows if row["executor_id"] == executor_id and row["cli"] == "codex"), None)
        if runtime and runtime["task_execution_ready"] and runtime["status"] == "online":
            break
        time.sleep(.25)
    else:
        raise TimeoutError(f"fake Codex executor not registered; log={area / 'daemon.log'}")

    project = call("POST", "/api/projects", json={"name": "Cancellation Resume Acceptance"})
    project_id = project["id"]
    resource = call("POST", f"/api/projects/{project_id}/resources", json={
        "type": "github_repo", "url": "https://github.com/octocat/Hello-World.git",
        "ref": "", "default_branch_hint": "master",
    })["resource"]
    agent = call("POST", "/api/agents", json={
        "name": "Cancel Resume Agent", "runtime": "codex",
        "runtime_registry_id": runtime["id"], "model_provider": "cli", "model_name": "",
        "system_prompt": "Make only the requested project change.",
    })
    task = call("POST", "/api/tasks", json={
        "title": "Cancel and resume project change",
        "description": "Append the acceptance markers to the existing README as requested by the executor test.",
        "project_id": project_id, "assignee_kind": "agent", "assignee_id": str(agent["id"]),
        "status": "todo", "triage_state": "triaged",
    })["task"]
    task_id = task["id"]

    first = None
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if daemon.poll() is not None:
            raise RuntimeError(f"daemon exited during first run; log={area / 'daemon.log'}")
        runs = call("GET", f"/api/tasks/{task_id}/runs")["runs"]
        first = runs[0] if runs else None
        if first and first["status"] == "running" and (state / "first-run-ready").exists():
            break
        time.sleep(.1)
    else:
        executor_error = state_dir / "executor-error.log"
        detail = executor_error.read_text(encoding="utf-8", errors="replace")[-6000:] if executor_error.exists() else "no executor traceback"
        raise TimeoutError(f"first run did not reach its partial edit; run={first}; executor={detail}; artifacts={area}")

    call("POST", f"/api/tasks/{task_id}/runs/{first['id']}/stop")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        first = next(row for row in call("GET", f"/api/tasks/{task_id}/runs")["runs"] if row["id"] == first["id"])
        if first["status"] == "cancelled":
            break
        time.sleep(.1)
    else:
        raise TimeoutError(f"daemon did not acknowledge cancellation: {first}")

    first_patch = client.get(f"/api/tasks/{task_id}/runs/{first['id']}/diff.patch")
    assert first_patch.status_code == 200, (first_patch.status_code, first_patch.text)
    assert "CANCELLED_RUN_CHANGE" in first_patch.text
    # The executor may retain a registered checkout when Git refuses cleanup
    # while the workspace lock is still held. Either way, the committed branch
    # and collected diff must remain available for the retry below.
    cancelled_checkouts = list(workroot.glob("task-*"))
    assert len(cancelled_checkouts) <= 1, cancelled_checkouts

    first_events = MySQLTestConnection().execute(
        "SELECT payload_json FROM execution_events WHERE run_id=%s AND event_type='workspace'",
        (first["run_id"],),
    ).fetchall()
    first_workspace = json.loads(first_events[-1][0])
    retry = call("POST", f"/api/tasks/{task_id}/runs/{first['id']}/retry")["run"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if daemon.poll() is not None:
            raise RuntimeError(f"daemon exited during retry; log={area / 'daemon.log'}")
        runs = call("GET", f"/api/tasks/{task_id}/runs")["runs"]
        continued = next(row for row in runs if row["id"] == retry["id"])
        if continued["status"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(.1)
    else:
        raise TimeoutError(f"retry did not finish; artifacts={area}")
    assert continued["status"] == "succeeded", continued

    db = MySQLTestConnection()
    resumed_event = db.execute(
        "SELECT payload_json FROM execution_events WHERE run_id=%s AND event_type='workspace'",
        (continued["run_id"],),
    ).fetchone()
    assert resumed_event, continued
    resumed_workspace = json.loads(resumed_event[0])
    assert resumed_workspace["branch"] == first_workspace["branch"], (first_workspace, resumed_workspace)
    assert resumed_workspace["base_commit"] == first_workspace["base_commit"], (first_workspace, resumed_workspace)
    second_patch = client.get(f"/api/tasks/{task_id}/runs/{continued['id']}/diff.patch")
    assert second_patch.status_code == 200, (second_patch.status_code, second_patch.text)
    assert "CANCELLED_RUN_CHANGE" in second_patch.text and "RESUMED_RUN_CHANGE" in second_patch.text
    assert not list(workroot.glob("task-*")), list(workroot.glob("task-*"))

    (state / "crash-mode").write_text("ready")
    crashed_task = call("POST", "/api/tasks", json={
        "title": "Recover process crash project change",
        "description": "Append a crash recovery marker to the existing README.",
        "project_id": project_id, "assignee_kind": "agent", "assignee_id": str(agent["id"]),
        "status": "todo", "triage_state": "triaged",
    })["task"]
    crashed_task_id = crashed_task["id"]
    crashed_run = None
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        runs = call("GET", f"/api/tasks/{crashed_task_id}/runs")["runs"]
        crashed_run = runs[0] if runs else None
        if crashed_run and crashed_run["status"] == "running" and (state / "crash-run-ready").exists():
            break
        time.sleep(.1)
    else:
        raise TimeoutError(f"crash run did not reach its dirty worktree; artifacts={area}")

    daemon.kill()
    daemon.wait(timeout=10)
    crash_pid = int((state / "crash-cli-pid").read_text())
    os.kill(crash_pid, 0)  # CLI survived daemon death; its inherited workspace lock must protect the branch.
    with MySQLTestConnection() as db:
        db.execute(
            "UPDATE work_item_run_leases SET lease_expires_at=? WHERE run_id=?",
            ("2000-01-01 00:00:00.000000", crashed_run["run_id"]),
        )
        db.commit()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        latest = next(row for row in call("GET", f"/api/tasks/{crashed_task_id}/runs")["runs"]
                      if row["id"] == crashed_run["id"])
        if latest["status"] == "failed":
            break
        time.sleep(.25)
    else:
        raise TimeoutError(f"expired crash lease was not recovered: {latest}")

    checkpoint = MySQLTestConnection().execute(
        "SELECT payload_json FROM execution_events WHERE run_id=%s AND event_type='workspace_checkpoint'",
        (crashed_run["run_id"],),
    ).fetchone()
    assert checkpoint, crashed_run
    checkpoint_data = json.loads(checkpoint[0])
    hidden_events = call("GET", f"/api/tasks/{crashed_task_id}/runs/{crashed_run['id']}/events")["events"]
    assert not any(event["type"] == "workspace_checkpoint" for event in hidden_events), hidden_events

    crash_retry = call("POST", f"/api/tasks/{crashed_task_id}/runs/{crashed_run['id']}/retry")["run"]
    daemon = subprocess.Popen([sys.executable, str(daemon_entry)], cwd=ROOT / "scripts",
                              env=daemon_env, stdout=daemon_log, stderr=daemon_log)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if daemon.poll() is not None:
            raise RuntimeError(f"restarted daemon exited; log={area / 'daemon.log'}")
        latest = next(row for row in call("GET", f"/api/tasks/{crashed_task_id}/runs")["runs"]
                      if row["id"] == crash_retry["id"])
        if latest["status"] == "running":
            break
        time.sleep(.1)
    else:
        raise TimeoutError(f"crash retry was not claimed: {latest}")
    time.sleep(1)
    assert not (state / "crash-retry-cli-started").exists(), "retry bypassed the live orphan's workspace lock"
    os.kill(crash_pid, 15)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if daemon.poll() is not None:
            raise RuntimeError(f"daemon exited during crash retry; log={area / 'daemon.log'}")
        latest = next(row for row in call("GET", f"/api/tasks/{crashed_task_id}/runs")["runs"]
                      if row["id"] == crash_retry["id"])
        if latest["status"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(.1)
    else:
        raise TimeoutError(f"crash retry did not finish: {latest}")
    assert latest["status"] == "succeeded", latest
    crash_resume_event = MySQLTestConnection().execute(
        "SELECT payload_json FROM execution_events WHERE run_id=%s AND event_type='workspace'",
        (latest["run_id"],),
    ).fetchone()
    crash_resume = json.loads(crash_resume_event[0])
    assert crash_resume["branch"] == checkpoint_data["branch"], (checkpoint_data, crash_resume)
    crash_patch = client.get(f"/api/tasks/{crashed_task_id}/runs/{latest['id']}/diff.patch")
    assert crash_patch.status_code == 200, crash_patch.text
    assert "CRASHED_RUN_CHANGE" in crash_patch.text
    assert "CRASH_RESUMED_RUN_CHANGE" in crash_patch.text
    assert not list(workroot.glob("task-*")), list(workroot.glob("task-*"))
    print(json.dumps({
        "passed": True, "runtime": "codex-daemon-protocol-test-double",
        "cancelled_run": first["status"], "retry_run": continued["status"],
        "branch_resumed": resumed_workspace["branch"],
        "cancelled_checkout_retained_for_retry": bool(cancelled_checkouts),
        "crash_retry_run": latest["status"], "crash_branch_resumed": crash_resume["branch"],
        "checks": ["partial_change_committed_before_cancel_ack", "cancelled_patch_persisted",
                   "cancelled_branch_and_diff_preserved", "retry_reuses_cancelled_branch",
                   "retry_diff_contains_both_changes", "successful_retry_worktree_cleaned",
                   "daemon_crash_recovered_after_lease_expiry", "workspace_checkpoint_hidden_from_task_log",
                   "orphan_cli_keeps_workspace_lock", "retry_resumes_dirty_crash_worktree"],
        "artifacts": str(area),
    }, ensure_ascii=False))
    client.close()
finally:
    if daemon is not None and daemon.poll() is None:
        daemon.terminate()
        try:
            daemon.wait(timeout=15)
        except subprocess.TimeoutExpired:
            daemon.kill()
            daemon.wait()
    server.terminate()
    try:
        server.wait(timeout=15)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait()
    daemon_log.close()
    server_log.close()
