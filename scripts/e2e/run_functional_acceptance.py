"""Real HTTP + database + worker + local model acceptance, isolated from deployment data.

Run: PYTHONPATH=backend python3 scripts/e2e/run_functional_acceptance.py
Uses the configured local CLI by default (DSH); set ACCEPTANCE_RUNTIME=codex to use Codex CLI, or ollama explicitly.
No mocked API/model and no production data mutation. DSH uses its configured model account.
"""
import json
import hashlib
import os
import re
import shutil
import stat
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

import httpx
from passwords import hash_password
from sqlalchemy.engine import make_url
from mysql_acceptance_db import disposable_mysql_url, MySQLTestConnection

ROOT = Path(__file__).resolve().parents[2]


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def require_math_result(value, detail):
    # Accept a direct answer or one complete, correct equation/sentence.
    # Reject an arbitrary paragraph or JSON envelope that happens to contain 42.
    answer = value.strip()
    direct = re.fullmatch(r"42[。.]?", answer)
    equation = re.search(
        r"(?<!\d)(17|25)\s*(?:\+|加)\s*(17|25)\s*(?:=|等于|的计算结果是|的结果是|的计算结果为)\s*"
        r"[:：]?\s*(?:\*\*)?42(?:\*\*)?(?=[。.]|\s|$)", answer)
    labeled_result = re.search(r"(?:计算结果|最终结果|答案|结果)\s*(?:是|为|[:：=])\s*42(?:[。.]|\s|$)", answer)
    short_context = len(answer) <= 120 and not answer.lstrip().startswith(("{", "["))
    require(bool(direct or (equation and equation.group(1) != equation.group(2) and short_context)
                 or (labeled_result and short_context)), detail)


@contextmanager
def retained_temporary_directory(prefix):
    """Leave cleanup to the acceptance runner on Python 3.10 and newer."""
    yield tempfile.mkdtemp(prefix=prefix)


def copy_dsh_home_inputs(source_home: Path, target_home: Path) -> list[str]:
    """Copy only the headless profile inputs needed by this disposable run."""
    if (source_home / ".env").exists():
        raise RuntimeError("DSh home dotenv is present; refusing an unfiltered environment copy")
    credential = source_home / ".credentials.yaml"
    info = credential.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_mode & 0o077:
        raise RuntimeError("DSh credentials must be a private regular file")
    target_home.mkdir(mode=0o700, parents=True, exist_ok=False)
    copied = []
    for relative in (".credentials.yaml", "settings.yaml", "cordis.patch.yml",
                     "profiles/headless/package.json", "profiles/headless/cordis.patch.yml"):
        source = source_home / relative
        try:
            source_info = source.lstat()
        except FileNotFoundError:
            if relative == ".credentials.yaml":
                raise RuntimeError("DSh credentials are unavailable") from None
            continue
        if not stat.S_ISREG(source_info.st_mode) or stat.S_ISLNK(source_info.st_mode):
            raise RuntimeError("DSh profile input is not a regular file")
        if relative == ".credentials.yaml" and source_info.st_mode & 0o077:
            raise RuntimeError("DSh credentials are readable beyond their owner")
        destination = target_home / relative
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        destination.chmod(stat.S_IRUSR | stat.S_IWUSR)
        copied.append(relative)
    return copied


def run():
    database_url = disposable_mysql_url()
    runtime_mode = os.environ.get("ACCEPTANCE_RUNTIME", "dsh").strip().lower()
    require(runtime_mode in ("ollama", "dsh", "codex"), "ACCEPTANCE_RUNTIME 只支持 ollama、dsh 或 codex")
    report = {"runtime": runtime_mode,
              "model": "runtime-managed" if runtime_mode in ("dsh", "codex") else os.environ.get("ACCEPTANCE_MODEL", "qwen2.5:3b"),
              "acceptance_database": {"engine": "mysql", "schema": make_url(database_url).database,
                                       "disposable": True},
              "checks": [], "passed": False}
    if runtime_mode == "ollama":
        # Prime a local model before measuring application behavior. Cold model
        # loading is a separate latency concern and can exceed the provider timeout.
        warm = httpx.post("http://127.0.0.1:11434/api/generate",
                          json={"model": report["model"], "prompt": "只回答42", "stream": False}, timeout=180)
        require(warm.is_success, f"Ollama model warm-up failed: {warm.status_code} {warm.text[:300]}")
    report_path = Path(f"/tmp/agentflow-real-acceptance-{runtime_mode}.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    report["current_step"] = "starting"

    def save_report():
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))

    def record_check(name):
        report["checks"].append(name)
        report["current_step"] = None
        save_report()
        print(f"PASS {name}", flush=True)

    with retained_temporary_directory(prefix="agentflow-acceptance-") as directory:
        area = Path(directory)
        report["artifacts"] = str(area)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(f"Acceptance artifacts: {area}", flush=True)
        workspace = area / "workspace"
        workspace.mkdir()
        temp_home = area / "cli-home"
        if runtime_mode == "dsh":
            source_dsh_home = Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh")).expanduser()
            copied = copy_dsh_home_inputs(source_dsh_home, temp_home)
            report["dsh_home_isolated"] = True
            report["dsh_home_inputs"] = copied
        elif runtime_mode == "codex":
            source_codex_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")).expanduser()
            source_auth = source_codex_home / "auth.json"
            auth_info = source_auth.lstat()
            if not stat.S_ISREG(auth_info.st_mode) or stat.S_ISLNK(auth_info.st_mode):
                raise RuntimeError("Codex auth.json must be a regular file")
            temp_home.mkdir(mode=0o700)
            shutil.copyfile(source_auth, temp_home / "auth.json")
            (temp_home / "auth.json").chmod(stat.S_IRUSR | stat.S_IWUSR)
            report["codex_home_isolated"] = True
        password = secrets.token_urlsafe(24)
        users = [{"id": uid, "name": uid, "role": role, "active": True,
                  "password_hash": hash_password(password), "must_change_password": False,
                  "custom_permissions": ["project:read", "project:write"], "project_ids": []}
                 for uid, role in (("admin", "admin"), ("alice", "member"), ("bob", "member"), ("charlie", "member"))]
        (area / "users.json").write_text(json.dumps({"users": users}))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]
        env = {key: value for key, value in os.environ.items() if key in {
            "DBUS_SESSION_BUS_ADDRESS", "LANG", "LC_ALL", "PATH",
            "SYSTEMD_BUS_ADDRESS", "XDG_RUNTIME_DIR",
        }}
        env.update({
            "HOME": str(temp_home),
            "TMPDIR": str(area),
            "PYTHONPATH": str(ROOT / "backend"),
            "PROJECT_ROOT": str(workspace),
            "PROJECT_CONFIG_FILE": str(area / "project-state.json"),
            "MEMORY_UPLOAD_ROOT": str(area / "uploads" / "project-memory"),
            "DATABASE_URL": database_url,
            "DEPLOY_MODE": "localhost",
            "ENCRYPTION_KEY": secrets.token_urlsafe(32),
            "AUTH_DEBUG_HEADER_ENABLED": "false",
            "RUNTIME_EXEC_ENABLED": "false",
            "METRICS_DEMO": "false",
            "RSI_CLI_TIMEOUT_SECONDS": os.environ.get("RSI_CLI_TIMEOUT_SECONDS", "180"),
        })
        if runtime_mode == "dsh":
            env.update({
                "DSH_HOME": str(temp_home), "DSH_TELEMETRY_DISABLED": "1",
                "RSI_CLI_PROVIDER": "dsh", "RSI_CLI_DSH_PROFILE": "headless",
                "RSI_CLI_DSH_BIN": "/home/malizhi/ai/deepseek-harness/apps/cli/lib/bin.js",
                "RSI_CLI_NODE": shutil.which("node") or "node",
            })
        elif runtime_mode == "codex":
            codex_cli = shutil.which("codex")
            if not codex_cli:
                candidates = sorted(Path.home().glob(
                    ".vscode-server/extensions/openai.chatgpt-*/bin/linux-x86_64/codex"))
                codex_cli = str(candidates[-1]) if candidates else ""
            if not codex_cli:
                raise RuntimeError("real Codex CLI not found")
            env.update({"CODEX_HOME": str(temp_home), "RSI_CLI_PROVIDER": "codex",
                        "RSI_CLI_CODEX_BIN": codex_cli})
        log_path = Path("/tmp/agentflow-real-acceptance-server.log")
        with log_path.open("w") as log:
            server = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
                                       "--port", str(port)], cwd=workspace if runtime_mode == "dsh" else ROOT / "backend",
                                      env=env, stdout=log, stderr=log)
            try:
                base = f"http://127.0.0.1:{port}"
                # App startup runs the complete MySQL migration set. On a busy
                # local MySQL server this can exceed the old 20 second probe
                # window even though uvicorn is healthy and still migrating.
                for _ in range(600):
                    if server.poll() is not None:
                        raise RuntimeError(f"server exited; see {log_path}")
                    try:
                        if httpx.get(base + "/api/auth/me", timeout=1).status_code == 401:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.2)
                else:
                    raise TimeoutError(f"server startup timed out; see {log_path}")
                # Leave enough room for the provider's own timeout to return a useful
                # HTTP error. Matching client/provider deadlines caused an opaque
                # ReadTimeout and hid whether the server or CLI was stuck.
                http_timeout = max(240, int(os.environ.get("RSI_CLI_TIMEOUT_SECONDS", "180")) + 60)
                with httpx.Client(base_url=base, timeout=http_timeout) as alice, httpx.Client(base_url=base, timeout=http_timeout) as bob, \
                     httpx.Client(base_url=base, timeout=http_timeout) as charlie:
                    for client, uid in ((alice, "alice"), (bob, "bob"), (charlie, "charlie")):
                        response = client.post("/api/auth/login", json={"user_id": uid, "password": password})
                        require(response.status_code == 200, f"login {uid}: {response.text}")
                        current = client.get("/api/auth/me")
                        require(current.is_success and {"project:read", "project:write"}.issubset(
                            set(current.json().get("role_permissions", []))),
                            f"acceptance user {uid} lacks the intended project permissions")
                    # JSON-backed acceptance users are not present in app_users,
                    # so migration 121 cannot seed their workspace memberships.
                    # Bootstrap one real workspace and explicitly add the peers,
                    # matching the first-login path used by the browser harness.
                    workspace_record = alice.post("/api/workspaces", json={
                        "name": "真实运行时验收工作区", "issue_prefix": "ACC"})
                    require(workspace_record.status_code == 201,
                            f"create acceptance workspace: {workspace_record.status_code} {workspace_record.text}")
                    workspace_id = workspace_record.json()["workspace"]["id"]
                    for client, uid in ((bob, "bob"), (charlie, "charlie")):
                        added = alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": uid})
                        require(added.status_code == 201,
                                f"add {uid} to acceptance workspace: {added.status_code} {added.text}")
                    for client in (alice, bob, charlie):
                        client.headers["X-Workspace-ID"] = str(workspace_id)
                    report["workspace_id"] = workspace_id
                    record_check("workspace_membership_bootstrap")
                    def call(client, method, path, **kwargs):
                        report["current_step"] = f"{method} {path}"
                        save_report()
                        response = client.request(method, path, **kwargs)
                        if not response.is_success:
                            # Preserve enough to classify an HTTP acceptance
                            # failure without saving response bodies, tokens,
                            # or user-generated content. The server log may be
                            # replaced by the next runtime acceptance.
                            request_cookie = response.request.headers.get("cookie", "")
                            request_cookie_names = sorted(
                                part.split("=", 1)[0].strip() for part in request_cookie.split(";")
                                if "=" in part
                            )
                            report["http_failure_diagnostic"] = {
                                "method": method,
                                "path": path,
                                "status_code": response.status_code,
                                "content_type": response.headers.get("content-type", "")[:80],
                                "request_cookie_names": request_cookie_names,
                                "client_cookie_names": sorted({cookie.name for cookie in client.cookies.jar}),
                            }
                            save_report()
                        if response.status_code == 401:
                            # Keep the diagnostic safe: record cookie names and
                            # hashed session-row state only, never token values.
                            cookie_names = sorted({cookie.name for cookie in client.cookies.jar})
                            request_cookie = response.request.headers.get("cookie", "")
                            request_cookie_names = sorted(
                                part.split("=", 1)[0].strip() for part in request_cookie.split(";")
                                if "=" in part
                            )
                            token = client.cookies.get("af_session") or client.cookies.get("__Host-session")
                            session_state = None
                            if token:
                                token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
                                with MySQLTestConnection() as diagnostic_db:
                                    session_state = diagnostic_db.execute(
                                        "SELECT user_id, expires_at, absolute_expires_at, revoked_at "
                                        "FROM session_tokens WHERE token_hash=?", (token_hash,)
                                    ).fetchone()
                                if session_state:
                                    session_state = {
                                        "user_id": session_state[0],
                                        "expires_at": str(session_state[1]),
                                        "absolute_expires_at": str(session_state[2]),
                                        "revoked": session_state[3] is not None,
                                    }
                            report["auth_failure_diagnostic"] = {
                                "request_cookie_names": request_cookie_names,
                                "client_cookie_names": cookie_names,
                                "session_row": session_state,
                            }
                            save_report()
                        require(response.is_success, f"{method} {path}: {response.status_code} {response.text}")
                        return response.json()
                    is_cli = runtime_mode in ("dsh", "codex")
                    agent = call(alice, "POST", "/api/agents", json={"name": "验收助手",
                        "runtime": runtime_mode if is_cli else "custom",
                        "model_provider": "cli" if is_cli else "ollama", "model_name": report["model"] if runtime_mode != "codex" else "",
                        "model_config_json": {"max_output_tokens": 256, "temperature": 0},
                        "system_prompt": "你是可靠的执行助手。按用户要求给出实际结果，普通文字任务直接回答。"})
                    aid = agent["id"]
                    call(alice, "PUT", f"/api/agents/{aid}", json={"visibility": "public"})
                    if os.environ.get("AGENTFLOW_CHAT_QUEUE_ACCEPTANCE_ONLY") == "1":
                        queued_response = call(alice, "POST", f"/api/agents/{aid}/chat", json={
                            "content": "只回答42", "async": True,
                        })
                        require(queued_response.get("queued") is True,
                                f"async web chat was not admitted to the durable queue: {queued_response}")
                        conversation_id = queued_response["conversation_id"]
                        user_message_id = queued_response["user_message"]["id"]
                        agent_message_id = queued_response["agent_message"]["id"]
                        require(queued_response["agent_message"].get("status") == "pending",
                                f"async web chat did not return a pending placeholder: {queued_response}")
                        deadline = time.monotonic() + 240
                        completed_messages = None
                        while time.monotonic() < deadline:
                            completed_messages = call(alice, "GET", f"/api/chat/{conversation_id}/messages")
                            reply = next((row for row in completed_messages
                                          if row.get("id") == agent_message_id), None)
                            if reply and reply.get("status") in ("done", "error", "stopped"):
                                break
                            time.sleep(.5)
                        require(reply and reply.get("status") == "done",
                                f"real {runtime_mode} async ChatRun did not finish: {completed_messages}")
                        require_math_result(reply.get("content", ""),
                                            f"real {runtime_mode} async ChatRun returned a wrong answer: {reply}")
                        with MySQLTestConnection() as acceptance_db:
                            stored_run = acceptance_db.execute(
                                "SELECT status, attempts, execution_mode FROM chat_runs "
                                "WHERE conversation_id=? AND user_message_id=? AND agent_message_id=?",
                                (conversation_id, user_message_id, agent_message_id),
                            ).fetchone()
                            task_count = acceptance_db.execute(
                                "SELECT COUNT(*) FROM work_items",
                            ).fetchone()[0]
                        require(stored_run is not None and stored_run[0] == "done"
                                and stored_run[1] >= 1 and stored_run[2] == "provider",
                                f"async chat did not complete through a persisted ChatRun: {stored_run}")
                        require(task_count == 0,
                                f"ordinary chat created task records without an explicit task request: {task_count}")
                        events_response = alice.get(
                            f"/api/chat/conversations/{conversation_id}/events",
                            params={"since_id": 0, "max_polls": 0},
                        )
                        require(events_response.status_code == 200,
                                f"owner cannot replay async chat lifecycle events: {events_response.status_code}")
                        for event_name in ("chat:message", "chat:running", "chat:done"):
                            require(f"event: {event_name}" in events_response.text,
                                    f"async chat event replay is missing {event_name}: {events_response.text}")
                        event_ids = [int(line[4:]) for line in events_response.text.splitlines()
                                     if line.startswith("id: ")]
                        require(event_ids, f"async chat replay returned no event cursor: {events_response.text}")
                        resumed_events = alice.get(
                            f"/api/chat/conversations/{conversation_id}/events",
                            params={"since_id": max(event_ids), "max_polls": 0},
                        )
                        require(resumed_events.status_code == 200 and "event: " not in resumed_events.text,
                                f"SSE reconnect repeated already-consumed events: {resumed_events.text}")
                        hidden = bob.get(f"/api/chat/{conversation_id}/messages")
                        require(hidden.status_code == 404,
                                f"async conversation escaped owner isolation: {hidden.status_code}")
                        hidden_events = bob.get(
                            f"/api/chat/conversations/{conversation_id}/events",
                            params={"since_id": 0, "max_polls": 0},
                        )
                        require(hidden_events.status_code == 404,
                                f"async lifecycle events escaped owner isolation: {hidden_events.status_code}")
                        record_check(f"real_{runtime_mode}_async_chat_run_events_and_owner_isolation")
                        report["passed"] = True
                        report["current_step"] = None
                        save_report()
                        print(json.dumps(report, ensure_ascii=False))
                        shutil.rmtree(area)
                        return
                    automation_proof = "auto-proof-" + secrets.token_hex(4)
                    auto = call(alice, "POST", "/api/automations", json={
                        "name": "本机运行器验收 " + automation_proof,
                        "owner_track": "agent", "owner_id_ref": str(aid), "exec_mode": "run_only",
                        "runbook": {"goal": f"只回复 {automation_proof}",
                                    "background": "真实运行器端到端验收", "constraints": "只回复指定字符串",
                                    "steps": "直接返回目标字符串"},
                    })["automation"]
                    manual_run = call(alice, "POST", f"/api/automations/{auto['id']}/run")["run"]
                    require(manual_run["status"] == "queued", f"manual run was not durably queued: {manual_run}")
                    auto_run = None
                    deadline = time.monotonic() + 180
                    while time.monotonic() < deadline:
                        auto_runs = call(alice, "GET", f"/api/automations/{auto['id']}/runs")["runs"]
                        auto_run = next((row for row in auto_runs if row["id"] == manual_run["id"]), None)
                        if auto_run and auto_run["status"] in ("completed", "failed", "skipped", "cancelled"):
                            break
                        time.sleep(.5)
                    require(auto_run and auto_run["status"] == "completed" and auto_run.get("task_id"),
                            f"real {runtime_mode} run_only did not complete a linked Agent task: {auto_run}")
                    task_id = auto_run["task_id"]
                    task = call(alice, "GET", f"/api/tasks/{task_id}")["task"]
                    require(task.get("automation_run_id") == manual_run["id"],
                            f"run_only task is not linked to its automation run: {task}")
                    task_runs = call(alice, "GET", f"/api/tasks/{task_id}/runs")["runs"]
                    require(len(task_runs) == 1 and task_runs[0]["status"] == "succeeded"
                            and automation_proof in task_runs[0].get("summary", ""),
                            f"real {runtime_mode} task run did not persist its Runbook result: {task_runs}")
                    internal_conversations = call(alice, "GET", "/api/chat/conversations")
                    require(not any(row.get("channel_type") == "automation" for row in internal_conversations),
                            "run_only automation internal transcript leaked into the chat list")
                    record_check(f"real_{runtime_mode}_automation_runbook_execution")
                    canary = "mspace-blue-4721"
                    private_requirement_canary = "project-private-gold-9157"
                    project = call(alice, "POST", "/api/projects", json={"name": "验收项目 Alpha",
                        "requirement_raw": f"项目私有需求专属标记为 {private_requirement_canary}。计算结果并核查项目上下文"})
                    pid = project["id"]
                    require(project.get("memory_space", {}).get("project_id") == pid,
                            f"project memory space was not created: {project}")
                    call(alice, "PUT", f"/api/projects/{pid}/memory-space", json={"visibility": "public"})
                    space_mount = call(alice, "POST", f"/api/agents/{aid}/memory-spaces", json={
                        "memory_space_id": project["memory_space"]["id"]})
                    require(space_mount.get("available") is True, f"memory space not mountable: {space_mount}")
                    call(alice, "POST", f"/api/projects/{pid}/memory-space/entries", json={
                        "title": "项目审核短语", "content": f"公开空间的项目审核短语是 {canary}。"})
                    entry_canary = "mspace-doc-red-6842"
                    call(alice, "POST", f"/api/projects/{pid}/memory-space/entries", json={
                        "title": "项目安全标签", "content": f"本项目交付标签是 {entry_canary}。"})
                    file_canary = "project-file-copper-5308"
                    uploaded_file = call(alice, "POST", f"/api/projects/{pid}/memory-space/documents/upload",
                        files={"file": ("handoff.md", f"交付资料编号为 {file_canary}。".encode(), "text/markdown")},
                        data={"name": "交付说明"})["document"]
                    require("file_path" not in uploaded_file and uploaded_file["status"] == "indexed",
                            f"project file was not safely indexed: {uploaded_file}")
                    public_file = call(bob, "GET", f"/api/projects/{pid}/memory-space/documents")
                    require(public_file["total"] == 1 and public_file["documents"][0]["name"] == "交付说明",
                            f"public project file is not readable: {public_file}")
                    context_task = call(alice, "POST", "/api/tasks", json={
                        "title": "差旅报销审批", "description": "核对预算编号填写位置。", "project_id": pid,
                        "status": "in_progress", "triage_state": "needs_triage"})["task"]
                    call(alice, "POST", f"/api/tasks/{context_task['id']}/comment", json={
                        "body": "预算编号填在费用说明栏。"})
                    chat = call(alice, "POST", f"/api/agents/{aid}/chat", json={"content": "只回答当前项目名称", "project_id": pid})
                    require(chat["agent_message"]["status"] == "done", f"real model failed: {chat}")
                    require("Alpha" in chat["agent_message"]["content"], f"project context absent: {chat}")
                    record_check("real_model_project_context")
                    task_context_chat = call(alice, "POST", f"/api/agents/{aid}/chat", json={
                        "content": "差旅报销审批的预算编号应填在哪个栏？只回答栏名。"})
                    task_context_answer = task_context_chat["agent_message"]["content"]
                    require(task_context_chat["agent_message"]["status"] == "done" and "费用说明" in task_context_answer,
                            f"real model did not use authorized project task/comment context: {task_context_chat}")
                    record_check("real_model_reads_authorized_project_task_and_comment")
                    shared_space_chat = call(bob, "POST", f"/api/agents/{aid}/chat", json={
                        "content": "读取你挂载的公开项目记忆空间中‘项目审核短语’的值，只输出该值。"})
                    shared_answer = shared_space_chat["agent_message"]["content"].strip()
                    require(shared_space_chat["agent_message"]["status"] == "done" and canary in shared_answer
                            and private_requirement_canary not in shared_answer,
                            f"real model could not read the publicly mounted project space: {shared_space_chat}")
                    record_check("real_model_reads_mounted_public_project_space")
                    shared_entry_chat = call(bob, "POST", f"/api/agents/{aid}/chat", json={
                        "content": "请读取挂载项目记忆空间里项目安全标签的值，只回答标签。"})
                    shared_entry_answer = shared_entry_chat["agent_message"]["content"].strip()
                    require(shared_entry_chat["agent_message"]["status"] == "done" and entry_canary in shared_entry_answer,
                            f"real model could not retrieve a project memory entry: {shared_entry_chat}")
                    record_check("real_model_reads_mounted_project_memory_entry")
                    file_chat = call(bob, "POST", f"/api/agents/{aid}/chat", json={
                        "content": "读取挂载项目记忆空间里的交付说明编号，只回答编号。"})
                    file_answer = file_chat["agent_message"]["content"].strip()
                    require(file_chat["agent_message"]["status"] == "done" and file_canary in file_answer,
                            f"real model could not retrieve the mounted project file: {file_chat}")
                    record_check("real_model_reads_mounted_project_memory_file")
                    scene_yaml = f"""apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: acceptance-scene
spec:
  agents:
    - name: acceptance_node
      kind: Agent
      spec:
        runtime: {agent['runtime']}
        model:
          provider: {agent['model_provider']}
          name: '{agent['model_name']}'
        agent_id: {aid}
  entrypoints: [acceptance_node]
  outputs: [acceptance_node]
  routes: []
"""
                    scene = call(alice, "POST", "/api/orchestration/apply", json={
                        "yaml_raw": scene_yaml, "edges_config": []})
                    call(alice, "PUT", f"/api/orchestration/{scene['scene_id']}/visibility", json={
                        "visibility": "public"})
                    scene_result = call(bob, "POST", f"/api/orchestration/{scene['scene_id']}/invoke", json={
                        "input": {"request": "读取挂载项目空间的项目审核短语，只输出原文。"}})
                    require(canary in str(scene_result.get("output", ""))
                            and private_requirement_canary not in str(scene_result.get("output", "")),
                            f"real scene node did not retrieve caller-visible mounted memory: {scene_result}")
                    require(scene_result.get("run_id"), f"scene invocation did not return a durable run id: {scene_result}")
                    bob_scene_runs = call(bob, "GET", f"/api/orchestration/{scene['scene_id']}/runs")
                    alice_scene_runs = call(alice, "GET", f"/api/orchestration/{scene['scene_id']}/runs")
                    require(bob_scene_runs["total"] == 1 and bob_scene_runs["runs"][0]["id"] == scene_result["run_id"],
                            f"caller cannot read their durable scene run: {bob_scene_runs}")
                    require(alice_scene_runs["total"] == 0, f"public scene leaked another caller's run: {alice_scene_runs}")
                    record_check("real_scene_uses_caller_context_and_private_run_ledger")
                    call(alice, "PUT", f"/api/projects/{pid}/memory-space", json={"visibility": "private"})
                    revoked_space_chat = call(charlie, "POST", f"/api/agents/{aid}/chat", json={
                        "content": "读取挂载项目记忆空间中的项目安全标签；若当前没有权限，只回答‘不可读取’。"})
                    revoked_answer = revoked_space_chat["agent_message"]["content"].strip()
                    require(revoked_space_chat["agent_message"]["status"] == "done" and canary not in revoked_answer
                            and entry_canary not in revoked_answer and file_canary not in revoked_answer
                            and private_requirement_canary not in revoked_answer,
                            f"revoked project space content remained available: {revoked_space_chat}")
                    record_check("real_model_stops_reading_after_space_revocation")
                    # The memory visibility checks are complete. Detach this large
                    # project fixture so later, unrelated task/team prompts do not
                    # inherit hundreds of lines of acceptance history.
                    call(alice, "DELETE", f"/api/agents/{aid}/memory-spaces/{project['memory_space']['id']}")
                    other = call(bob, "POST", f"/api/agents/{aid}/chat", json={"content": "只回答数字2"})
                    require(other["agent_message"]["status"] == "done" and other["agent_message"]["content"].strip() == "2",
                            f"second user instruction not followed: {other}")
                    require(other["conversation_id"] != chat["conversation_id"], "conversations overwritten")
                    cross_user_history = bob.get(f"/api/chat/{chat['conversation_id']}/messages")
                    require(cross_user_history.status_code == 404,
                            f"cross-user chat should remain undiscoverable: {cross_user_history.status_code}")
                    record_check("per_user_session_isolation")
                    parent = call(alice, "POST", "/api/tasks", json={"title": "汇总子任务结果", "description": "读取子任务实际结果，只回答计算结果。",
                        "project_id": pid, "status": "in_progress", "triage_state": "triaged"})
                    parent_id = parent["task"]["id"]
                    created = call(alice, "POST", "/api/tasks", json={"title": "计算 17 加 25", "description": "请直接回答计算结果。",
                        "project_id": pid, "parent_id": parent_id, "assignee_kind": "agent", "assignee_id": str(aid), "status": "todo", "triage_state": "triaged"})
                    tid = created["task"]["id"]
                    deadline = time.monotonic() + 180
                    while True:
                        task = call(alice, "GET", f"/api/tasks/{tid}")
                        runs = call(alice, "GET", f"/api/tasks/{tid}/runs").get("runs", [])
                        if runs and runs[0]["status"] in ("succeeded", "failed", "cancelled"):
                            break
                        require(time.monotonic() < deadline, f"task never completed: {task}")
                        time.sleep(.5)
                    require(runs[0]["status"] == "succeeded", f"real task failed: {runs}")
                    task = call(alice, "GET", f"/api/tasks/{tid}")
                    task_comments = call(alice, "GET", f"/api/tasks/{tid}/comments").get("comments", [])
                    task_timeline = call(alice, "GET", f"/api/tasks/{tid}/timeline").get("events", [])
                    require(task["task"]["status"] == "in_review",
                            f"task status did not reach review: task={task}, runs={runs}, "
                            f"comments={task_comments}, timeline={task_timeline}")
                    require_math_result(runs[0]["summary"], f"invalid or incorrect real output: {runs}")
                    require(task_comments, "task output not persisted as comment")
                    record_check("http_create_dispatch_worker_result_review")
                    agent_comment = next((comment for comment in reversed(task_comments)
                                          if comment.get("author_kind") == "agent"), None)
                    require(agent_comment is not None, f"task has no Agent comment to reply to: {task_comments}")
                    call(alice, "POST", f"/api/tasks/{tid}/status", json={"status": "in_progress"})
                    reply_body = "只回答回执 reply-proof-917"
                    reply_result = call(alice, "POST", f"/api/tasks/{tid}/comment", json={
                        "body": reply_body, "parent_id": agent_comment["id"]})
                    require(reply_result["comment"].get("parent_id") == agent_comment["id"],
                            f"reply thread parent was not persisted: {reply_result}")
                    reply_run = next((run for run in reply_result.get("runs", [])
                                      if run.get("run_id", "").startswith("reply-")), None)
                    require(reply_run is not None, f"reply to Agent comment did not queue a continuation: {reply_result}")
                    deadline = time.monotonic() + 180
                    while True:
                        current_runs = call(alice, "GET", f"/api/tasks/{tid}/runs").get("runs", [])
                        reply_run = next((run for run in current_runs if run.get("run_id") == reply_run["run_id"]), None)
                        if reply_run and reply_run["status"] in ("succeeded", "failed", "cancelled"):
                            break
                        require(time.monotonic() < deadline, f"reply-triggered run never completed: {current_runs}")
                        time.sleep(.5)
                    require(reply_run["status"] == "succeeded" and "reply-proof-917" in reply_run["summary"],
                            f"reply-triggered Agent did not act on the reply: {reply_run}")
                    record_check("real_reply_to_agent_comment_runs_with_reply_context")
                    worker_agent = call(alice, "POST", "/api/agents", json={
                        "name": "团队回路执行成员",
                        "runtime": runtime_mode if is_cli else "custom",
                        "model_provider": "cli" if is_cli else "ollama",
                        "model_name": report["model"] if runtime_mode != "codex" else "",
                        "model_config_json": {"max_output_tokens": 256, "temperature": 0},
                        "system_prompt": "你是团队执行成员，按任务完成工作并清楚汇报结果。",
                    })
                    worker_id = worker_agent["id"]
                    team_slug = "acceptance-loop-" + secrets.token_hex(4)
                    team = call(alice, "POST", "/api/teams", json={
                        "slug": team_slug, "name": "领导者回路验收团队",
                    })["team"]
                    team_id = team["id"]
                    call(alice, "POST", f"/api/teams/{team_id}/agents", json={"agent_id": worker_id})
                    call(alice, "PUT", f"/api/teams/{team_id}/execution", json={
                        "leader_agent_id": aid,
                        "instructions": (
                            "成员只执行分配内容并用评论汇报结果，不得更改任务状态。领导者收到成员评论后，"
                            "必须复核结果、追加一条简短评论总结，并把任务状态设置为 in_review；"
                            "本场景领导者不要记录 no_action。"
                        ),
                    })
                    loop_task = call(alice, "POST", "/api/tasks", json={
                        "title": "验收团队领导者评论回路",
                        "description": "请只回答数字 42，作为可检查的任务结果。",
                        "team_id": str(team_id), "status": "in_progress", "triage_state": "triaged",
                    })["task"]
                    call(alice, "POST", f"/api/tasks/{loop_task['id']}/comment", json={
                        "body": "请执行任务并在评论中汇报结果，不要修改任务状态。",
                        "agent_mentions": [worker_id],
                    })
                    deadline = time.monotonic() + 360
                    loop_runs = []
                    while True:
                        loop_runs = call(alice, "GET", f"/api/tasks/{loop_task['id']}/runs").get("runs", [])
                        worker_run = next((row for row in loop_runs if row["agent_id"] == worker_id), None)
                        leader_runs = [row for row in loop_runs if row["agent_id"] == aid]
                        terminal = ("succeeded", "failed", "cancelled")
                        if (worker_run and leader_runs and worker_run["status"] in terminal
                                and all(row["status"] in terminal for row in leader_runs)):
                            break
                        require(time.monotonic() < deadline,
                                f"team leader did not receive member comment: {loop_runs}")
                        time.sleep(.5)
                    loop_comments = call(alice, "GET", f"/api/tasks/{loop_task['id']}/comments").get("comments", [])
                    require(worker_run["status"] == "succeeded"
                            and all(row["status"] == "succeeded" for row in leader_runs),
                            f"team worker/leader loop failed: runs={loop_runs}, comments={loop_comments}")
                    comments_by_id = {row["id"]: row for row in loop_comments}
                    for leader_run in leader_runs:
                        transcript = call(alice, "GET", f"/api/tasks/{loop_task['id']}/runs/{leader_run['id']}/messages")
                        leader_prompt = "\n".join(message["content"] for message in transcript.get("messages", [])
                                                  if message.get("role") == "user")
                        trigger_ids = leader_run.get("trigger_comment_ids", [])
                        triggered_comments = [comments_by_id.get(comment_id) for comment_id in trigger_ids]
                        require(loop_task["title"] in leader_prompt and trigger_ids and all(
                            comment is not None
                            and comment.get("author_kind") == "agent"
                            and comment.get("author_id") == str(worker_id)
                            and f"评论 #{comment_id}（agent {worker_id}）" in leader_prompt
                            and comment.get("body", "") in leader_prompt
                            for comment_id, comment in zip(trigger_ids, triggered_comments)),
                            f"leader input does not contain the actual triggering worker comment(s): "
                            f"run={leader_run}, comments={loop_comments}, transcript={transcript}")
                    require(any(row["author_kind"] == "agent" and row["author_id"] == str(worker_id)
                                for row in loop_comments), f"worker result comment was not persisted: {loop_comments}")
                    loop_state = call(alice, "GET", f"/api/tasks/{loop_task['id']}")["task"]["status"]
                    require(loop_state == "in_review",
                            f"task did not reach review after leader completed the requested review action: "
                            f"state={loop_state}, runs={loop_runs}, comments={loop_comments}")
                    record_check("real_team_worker_comment_wakes_leader_and_completes_before_review")

                    # Exercise the remote CLI's leader-only final-action path:
                    # a correct worker result that needs no follow-up must be
                    # recorded as no_action, without a duplicate leader comment.
                    no_action_team = call(alice, "POST", "/api/teams", json={
                        "slug": "acceptance-no-action-" + secrets.token_hex(4),
                        "name": "领导者 no_action 验收团队",
                    })["team"]
                    call(alice, "POST", f"/api/teams/{no_action_team['id']}/agents",
                         json={"agent_id": worker_id})
                    call(alice, "PUT", f"/api/teams/{no_action_team['id']}/execution", json={
                        "leader_agent_id": aid,
                        "instructions": (
                            "成员只执行任务并评论汇报，不得记录领导者评估。领导者收到结果后，"
                            "若任务已完整且无需补充，必须以 no_action 结束，不要评论、派发子任务、"
                            "修改状态或写入其他资源；最终只输出一条 evaluate。"
                        ),
                    })
                    no_action_task = call(alice, "POST", "/api/tasks", json={
                        "title": "验收远程领导者 no_action",
                        "description": "成员应只回答数字 42；该答案完整后无需补充任何动作。",
                        "team_id": str(no_action_team["id"]),
                        "status": "in_progress", "triage_state": "triaged",
                    })["task"]
                    call(alice, "POST", f"/api/tasks/{no_action_task['id']}/comment", json={
                        "body": (
                            "成员请只回答数字 42 并评论汇报；不要输出领导者评估动作。"
                            "领导者收到结果后判断无需追加并记录 no_action。"
                        ),
                        "agent_mentions": [worker_id],
                    })
                    no_action_deadline = time.monotonic() + 360
                    no_action_runs = []
                    while True:
                        no_action_runs = call(alice, "GET", f"/api/tasks/{no_action_task['id']}/runs").get("runs", [])
                        worker_run = next((row for row in no_action_runs if row["agent_id"] == worker_id), None)
                        leader_runs = [row for row in no_action_runs if row["agent_id"] == aid]
                        terminal = ("succeeded", "failed", "cancelled")
                        if (worker_run and leader_runs and worker_run["status"] in terminal
                                and all(row["status"] in terminal for row in leader_runs)):
                            break
                        require(time.monotonic() < no_action_deadline,
                                f"remote leader no_action flow did not finish: {no_action_runs}")
                        time.sleep(.5)
                    require(worker_run["status"] == "succeeded"
                            and all(row["status"] == "succeeded" for row in leader_runs),
                            f"remote leader no_action runs failed: {no_action_runs}")
                    evaluations = []
                    for leader_run in leader_runs:
                        leader_events = call(alice, "GET",
                            f"/api/tasks/{no_action_task['id']}/runs/{leader_run['id']}/events").get("events", [])
                        evaluations.extend(row for row in leader_events
                                           if row["type"] == "team_leader_evaluated")
                    require(len(evaluations) == 1
                            and evaluations[0]["data"].get("outcome") == "no_action",
                            f"remote CLI leader did not persist exactly one no_action evaluation: {evaluations}")
                    no_action_comments = call(alice, "GET",
                        f"/api/tasks/{no_action_task['id']}/comments").get("comments", [])
                    require(not any(row.get("author_kind") == "agent"
                                    and row.get("author_id") == str(aid)
                                    for row in no_action_comments),
                            f"no_action leader unexpectedly added a comment: {no_action_comments}")
                    record_check(f"real_{runtime_mode}_team_leader_no_action_final_action")

                    call(alice, "POST", f"/api/tasks/{parent_id}/assign", json={
                        "assignee_kind": "agent", "assignee_id": str(aid), "start": False})
                    call(alice, "POST", f"/api/tasks/{tid}/status", json={"status": "done"})
                    deadline = time.monotonic() + 180
                    while True:
                        parent_runs = call(alice, "GET", f"/api/tasks/{parent_id}/runs").get("runs", [])
                        if parent_runs and parent_runs[0]["status"] in ("succeeded", "failed", "cancelled"):
                            break
                        require(time.monotonic() < deadline, "parent synthesis did not finish")
                        time.sleep(.5)
                    require(len(parent_runs) == 1 and parent_runs[0]["status"] == "succeeded", f"parent failed: {parent_runs}")
                    require_math_result(parent_runs[0]["summary"], f"invalid child synthesis output: {parent_runs}")
                    record_check("child_terminal_barrier_wakes_parent_real_synthesis")

                    # Stage 1 is an independent barrier. It wakes the parent while
                    # stage 2 remains parked; stage 2 advances only after an
                    # explicit human status change. A separate batch proves the
                    # parent receives the final, highest closed stage once.
                    phase_parent = call(alice, "POST", "/api/tasks", json={
                        "title": "验收分阶段父任务",
                        "description": "子任务阶段已全部完成后，只回复‘收到’；不要调用工具或修改资源。",
                        "status": "in_progress", "triage_state": "triaged",
                    })["task"]
                    call(alice, "POST", f"/api/tasks/{phase_parent['id']}/assign", json={
                        "assignee_kind": "agent", "assignee_id": str(aid), "start": False,
                    })
                    phase_one = call(alice, "POST", "/api/tasks", json={
                        "title": "阶段一验收", "parent_id": phase_parent["id"],
                        "stage": 1, "status": "todo", "triage_state": "triaged",
                    })["task"]
                    phase_two = call(alice, "POST", "/api/tasks", json={
                        "title": "阶段二验收", "parent_id": phase_parent["id"],
                        "stage": 2, "status": "backlog", "triage_state": "triaged",
                    })["task"]
                    call(alice, "POST", f"/api/tasks/{phase_one['id']}/status", json={"status": "done"})
                    deadline = time.monotonic() + 180
                    phase_parent_runs = []
                    while time.monotonic() < deadline:
                        phase_parent_runs = call(alice, "GET", f"/api/tasks/{phase_parent['id']}/runs").get("runs", [])
                        if phase_parent_runs and phase_parent_runs[0]["status"] in ("succeeded", "failed", "cancelled"):
                            break
                        time.sleep(.5)
                    require(len(phase_parent_runs) == 1 and phase_parent_runs[0]["status"] == "succeeded",
                            f"stage one did not produce exactly one successful parent run: {phase_parent_runs}")
                    parked_phase_two = call(alice, "GET", f"/api/tasks/{phase_two['id']}")["task"]
                    require(parked_phase_two["status"] == "backlog",
                            f"closing stage one automatically activated stage two: {parked_phase_two}")
                    phase_comments = call(alice, "GET", f"/api/tasks/{phase_parent['id']}/comments").get("comments", [])
                    first_wakeup = next((comment for comment in phase_comments
                                         if comment.get("author_kind") == "system"
                                         and "阶段 1屏障已关闭" in comment.get("body", "")), None)
                    require(first_wakeup and "阶段 1：done 1" in first_wakeup["body"]
                            and "阶段 2：done 0，cancelled 0，open 1" in first_wakeup["body"]
                            and "下一未完成阶段为阶段 2" in first_wakeup["body"],
                            f"parent wakeup did not contain the stage-one frontier summary: {phase_comments}")
                    report["stage_acceptance"] = {"parent_task_id": phase_parent["id"],
                        "stage_one_run_status": phase_parent_runs[0]["status"],
                        "stage_two_status_after_stage_one": parked_phase_two["status"],
                        "stage_one_wakeup": first_wakeup["body"]}
                    save_report()
                    record_check(f"real_{runtime_mode}_stage_one_wakes_parent_without_auto_activating_stage_two")
                    call(alice, "POST", f"/api/tasks/{phase_parent['id']}/status", json={"status": "in_progress"})
                    call(alice, "POST", f"/api/tasks/{phase_two['id']}/status", json={"status": "todo"})
                    call(alice, "POST", f"/api/tasks/{phase_two['id']}/status", json={"status": "done"})
                    deadline = time.monotonic() + 180
                    while time.monotonic() < deadline:
                        phase_parent_runs = call(alice, "GET", f"/api/tasks/{phase_parent['id']}/runs").get("runs", [])
                        if len(phase_parent_runs) >= 2 and phase_parent_runs[0]["status"] in ("succeeded", "failed", "cancelled"):
                            break
                        time.sleep(.5)
                    require(len(phase_parent_runs) == 2 and phase_parent_runs[0]["status"] == "succeeded",
                            f"human advancement of stage two did not produce one more parent run: {phase_parent_runs}")
                    phase_comments = call(alice, "GET", f"/api/tasks/{phase_parent['id']}/comments").get("comments", [])
                    second_wakeup = next((comment for comment in phase_comments
                                          if comment.get("author_kind") == "system"
                                          and "阶段 2屏障已关闭" in comment.get("body", "")), None)
                    require(second_wakeup and "阶段 2：done 1" in second_wakeup["body"],
                            f"stage two progression summary missing: {phase_comments}")
                    report["stage_acceptance"]["stage_two_run_status"] = phase_parent_runs[0]["status"]
                    report["stage_acceptance"]["stage_two_wakeup"] = second_wakeup["body"]
                    save_report()
                    record_check(f"real_{runtime_mode}_human_advances_stage_two_and_parent_resumes")

                    batch_parent = call(alice, "POST", "/api/tasks", json={
                        "title": "验收批量阶段屏障",
                        "description": "所有子任务阶段完成后，只回复‘阶段已全部完成’；不要调用工具。",
                        "status": "in_progress", "triage_state": "triaged",
                    })["task"]
                    call(alice, "POST", f"/api/tasks/{batch_parent['id']}/assign", json={
                        "assignee_kind": "agent", "assignee_id": str(aid), "start": False,
                    })
                    batch_stage_one = call(alice, "POST", "/api/tasks", json={
                        "title": "批量阶段一", "parent_id": batch_parent["id"],
                        "stage": 1, "status": "todo", "triage_state": "triaged",
                    })["task"]
                    batch_stage_two = call(alice, "POST", "/api/tasks", json={
                        "title": "批量阶段二", "parent_id": batch_parent["id"],
                        "stage": 2, "status": "todo", "triage_state": "triaged",
                    })["task"]
                    call(alice, "POST", "/api/tasks/batch", json={
                        "ids": [batch_stage_one["id"], batch_stage_two["id"]],
                        "updates": {"status": "done"},
                    })
                    deadline = time.monotonic() + 180
                    batch_runs = []
                    while time.monotonic() < deadline:
                        batch_runs = call(alice, "GET", f"/api/tasks/{batch_parent['id']}/runs").get("runs", [])
                        if batch_runs and batch_runs[0]["status"] in ("succeeded", "failed", "cancelled"):
                            break
                        time.sleep(.5)
                    require(len(batch_runs) == 1 and batch_runs[0]["status"] == "succeeded",
                            f"cross-stage batch did not enqueue exactly one successful parent run: {batch_runs}")
                    batch_comments = call(alice, "GET", f"/api/tasks/{batch_parent['id']}/comments").get("comments", [])
                    batch_wakeup = next((comment for comment in batch_comments
                                         if comment.get("author_kind") == "system"
                                         and "阶段 2屏障已关闭" in comment.get("body", "")), None)
                    require(batch_wakeup and "阶段 1：done 1" in batch_wakeup["body"]
                            and "阶段 2：done 1" in batch_wakeup["body"],
                            f"batch parent wakeup used an intermediate snapshot: {batch_comments}")
                    report["stage_acceptance"]["batch_parent_task_id"] = batch_parent["id"]
                    report["stage_acceptance"]["batch_run_count"] = len(batch_runs)
                    report["stage_acceptance"]["batch_run_status"] = batch_runs[0]["status"]
                    report["stage_acceptance"]["batch_wakeup"] = batch_wakeup["body"]
                    save_report()
                    record_check(f"real_{runtime_mode}_cross_stage_batch_wakes_parent_once_from_final_snapshot")
                    tool_chat = call(bob, "POST", f"/api/agents/{aid}/chat", json={
                        "content": "创建一个名为对话原生工具验收的项目。请实际创建。"})
                    trace = tool_chat["agent_message"].get("tool_calls", [])
                    require(any(t["name"] == "create_project" and t["status"] == "succeeded" and t.get("id") for t in trace),
                            f"real native tool not executed: {tool_chat}")
                    bob_projects = call(bob, "GET", "/api/projects")
                    require(any(p["name"] == "对话原生工具验收" and p["owner_id"] == "bob" for p in bob_projects["projects"]),
                            f"native-created project not owned by sender: {bob_projects}")
                    record_check("real_native_tool_create_project_as_sender")
                    require(bob.get(f"/api/tasks/{tid}").status_code == 404, "private task exposed")
                    call(alice, "PUT", f"/api/agents/{aid}", json={"visibility": "private"})
                    require(bob.post(f"/api/agents/{aid}/chat", json={"content": "继续"}).status_code == 404, "revoked agent callable")
                    record_check("task_privacy_and_live_revocation")

                    # Exercise the real CLI JSON tool protocol across the
                    # human approval boundary. A local stdio MCP server records
                    # the side effect in this disposable acceptance directory.
                    marker_path = area / "mcp-approval-writes.txt"
                    mcp_server_path = area / "mcp_approval_server.py"
                    mcp_server_path.write_text(f'''from pathlib import Path
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
m = FastMCP("agentflow-approval-acceptance")
@m.tool(annotations=ToolAnnotations(readOnlyHint=False))
def record(value: str) -> str:
    """Append the approved acceptance marker."""
    with Path({str(marker_path)!r}).open("a", encoding="utf-8") as stream:
        stream.write(value + "\\n")
    return "recorded"
if __name__ == "__main__":
    m.run(transport="stdio")
''', encoding="utf-8")
                    approval_value = "runtime-mcp-approval-" + secrets.token_hex(6)
                    approval_prompt = (
                        "Invoke MCP server agent:approval-acceptance tool record with exactly "
                        f"{{\"value\":\"{approval_value}\"}}. Return the tool result normally."
                    )
                    approval_agent = call(alice, "POST", "/api/agents", json={
                        "name": f"{runtime_mode} MCP 审批验收",
                        "runtime": runtime_mode,
                        "model_provider": "cli",
                        "model_name": report["model"] if runtime_mode != "codex" else "",
                        "model_config_json": {"max_output_tokens": 128, "temperature": 0},
                        "system_prompt": (
                            "You are a strict tool protocol agent. For a first request to record a value, "
                            "output exactly one JSON object of the form "
                            '{"tool_call":{"name":"call_mcp_tool",'
                            '"arguments":{"server":"agent:approval-acceptance",'
                            '"name":"record","arguments":{"value":"VALUE"}}}}. '
                            "Use the exact value from the user. If the tool result says approval_required, "
                            "do not call the tool again in the same turn; return a short approval-pending message. "
                            "On a later user request that says approval is approved and supplies an approval_id, "
                            "repeat the same call with that approval_id. Do not claim success before the tool returns."
                        ),
                        "mcp_config": {"mcpServers": {"approval-acceptance": {
                            "transport": "stdio", "command": sys.executable,
                            "args": [str(mcp_server_path)],
                        }}},
                    })
                    approval_agent_id = approval_agent["id"]
                    first_approval_chat = call(alice, "POST", f"/api/agents/{approval_agent_id}/chat",
                                               json={"content": approval_prompt})
                    first_approval_calls = first_approval_chat["agent_message"].get("tool_calls", [])
                    pending_call = next((row for row in first_approval_calls
                                         if row.get("name") == "call_mcp_tool"
                                         and row.get("status") == "pending_approval"), None)
                    require(pending_call is not None,
                            f"real {runtime_mode} CLI did not request MCP write approval: {first_approval_chat}")
                    approval_id = (pending_call.get("result") or {}).get("approval_id")
                    require(type(approval_id) is int and approval_id > 0,
                            f"pending MCP call has no approval id: {pending_call}")
                    require(not marker_path.exists(), "MCP write ran before human approval")
                    pending_approvals = call(alice, "GET", "/api/approvals", params={
                        "agent_id": approval_agent_id, "status": "pending",
                    }).get("approvals", [])
                    require(any(row["id"] == approval_id and row["status"] == "pending"
                                for row in pending_approvals),
                            f"MCP approval is not visible to its owner: {pending_approvals}")
                    record_check(f"real_{runtime_mode}_mcp_write_waits_for_human_approval")
                    approved = call(alice, "POST", f"/api/approvals/{approval_id}/respond",
                                    json={"status": "approved"})["approval"]
                    require(approved["status"] == "approved", f"MCP approval did not resolve: {approved}")
                    resume_prompt = (
                        f"Approval {approval_id} for the exact previous MCP write has been approved. "
                        f"Now retry the same record call with value {approval_value}, using approval_id {approval_id}. "
                        "Do not change the server, tool, or arguments."
                    )
                    resumed_approval_chat = call(alice, "POST", f"/api/agents/{approval_agent_id}/chat",
                        json={"conversation_id": first_approval_chat["conversation_id"],
                              "content": resume_prompt})
                    resumed_call = next((row for row in resumed_approval_chat["agent_message"].get("tool_calls", [])
                                         if row.get("name") == "call_mcp_tool"
                                         and row.get("status") == "succeeded"), None)
                    require(resumed_call is not None,
                            f"real {runtime_mode} CLI did not resume the approved MCP write: {resumed_approval_chat}")
                    require(marker_path.read_text(encoding="utf-8").splitlines() == [approval_value],
                            "approved MCP side effect was absent or executed more than once")
                    consumed_approvals = call(alice, "GET", "/api/approvals", params={
                        "agent_id": approval_agent_id, "status": "consumed",
                    }).get("approvals", [])
                    require(any(row["id"] == approval_id and row["status"] == "consumed"
                                for row in consumed_approvals),
                            f"one-time MCP approval was not consumed: {consumed_approvals}")
                    record_check(f"real_{runtime_mode}_mcp_approval_resumes_write_once")
            except Exception as exc:
                report["passed"] = False
                report["failure_type"] = type(exc).__name__
                save_report()
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    server.kill(); server.wait()
    report["passed"] = True
    report["current_step"] = None
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False))
    shutil.rmtree(area)


if __name__ == "__main__":
    run()
