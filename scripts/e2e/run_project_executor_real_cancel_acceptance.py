"""Exercise real Codex or DSh cancellation against an isolated local directory project.

Run from the repository root with an isolated-capable MySQL URL and local Codex
authentication available in CODEX_HOME (or ~/.codex), or set
ACCEPTANCE_RUNTIME=dsh to use the local DSh profile and credentials:

    AGENTFLOW_TEST_DATABASE_URL=mysql+pymysql://root@127.0.0.1:3307/agentflow \
    PYTHONPATH=backend:scripts:scripts/e2e \
    python3 scripts/e2e/run_project_executor_real_cancel_acceptance.py

    ACCEPTANCE_RUNTIME=dsh AGENTFLOW_TEST_DATABASE_URL=mysql+pymysql://root@127.0.0.1:3307/agentflow \
    PYTHONPATH=backend:scripts:scripts/e2e \
    python3 scripts/e2e/run_project_executor_real_cancel_acceptance.py

The script creates a disposable MySQL schema and temporary project, then runs a
real Codex exec task that starts a `setsid` child and waits. It cancels the task
through the isolated HTTP API and verifies the entire systemd scope is stopped.
It never binds a GitHub resource or uses a non-temporary project directory.
"""
from __future__ import annotations

import json
import atexit
import ipaddress
import os
import re
import secrets
import shutil
import shlex
import socket
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

import httpx
import mysql_acceptance_db
from passwords import hash_password
from mysql_acceptance_db import disposable_mysql_url, MySQLTestConnection
from sqlalchemy.engine import make_url


def _descendant_command(runtime: str, cancel_nonce: str, child_code: str) -> str:
    """Build a scoped background-child probe, using setsid only for Codex."""
    if runtime == "dsh":
        # DSh's restricted Bash rejects the Python -c/background payload in
        # headless mode. A plain sleep process is enough to prove cancellation
        # kills a live descendant in the captured runtime scope.
        return (f"env AGENTFLOW_CANCEL_NONCE={cancel_nonce} sleep 600 "
                "</dev/null >/dev/null 2>&1 &")
    prefix = "setsid " if runtime == "codex" else ""
    return (
        f"{prefix}env AGENTFLOW_CANCEL_NONCE={cancel_nonce} python3 -c "
        f"{shlex.quote(child_code)} </dev/null >/dev/null 2>&1 &"
    )


def _descendant_code() -> str:
    """Write a fixed marker; the host discovers PID/starttime outside the sandbox."""
    return (
        "import time; "
        "open('.agentflow-descendant-started','w').write('started'); "
        "time.sleep(600)"
    )


def _acceptance_user_permissions(runtime: str) -> list[str]:
    """Keep the DSh smoke's AgentFlow tool catalog empty; Codex keeps legacy coverage."""
    return ["project:read", "project:write"] if runtime == "codex" else []


def _copy_dsh_home_inputs(source_home: Path, target_home: Path) -> list[str]:
    """Copy only headless runtime config/credentials into a private DSh home."""
    if (source_home / ".env").exists():
        raise RuntimeError("DSh home dotenv is present; refusing an unfiltered environment copy")

    credential_path = source_home / ".credentials.yaml"
    try:
        credential_stat = credential_path.lstat()
    except OSError as exc:
        raise RuntimeError("DSh credential file is unavailable") from exc
    if not stat.S_ISREG(credential_stat.st_mode) or stat.S_ISLNK(credential_stat.st_mode):
        raise RuntimeError("DSh credential path is not a regular file")
    if credential_stat.st_mode & 0o077:
        raise RuntimeError("DSh credential file is readable beyond its owner")

    target_home.mkdir(mode=0o700, parents=True, exist_ok=False)
    target_home.chmod(0o700)
    relative_files = [
        ".credentials.yaml",
        "settings.yaml",
        "cordis.patch.yml",
        "profiles/headless/package.json",
        "profiles/headless/cordis.patch.yml",
    ]
    copied = []
    for relative in relative_files:
        source = source_home / relative
        try:
            source_stat = source.lstat()
        except FileNotFoundError:
            if relative == ".credentials.yaml":
                raise RuntimeError("DSh credential file is unavailable")
            continue
        if not stat.S_ISREG(source_stat.st_mode) or stat.S_ISLNK(source_stat.st_mode):
            raise RuntimeError("DSh runtime input is not a regular file")
        if relative == ".credentials.yaml" and source_stat.st_mode & 0o077:
            raise RuntimeError("DSh credential file is readable beyond its owner")
        destination = target_home / relative
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        destination.parent.chmod(0o700)
        shutil.copyfile(source, destination)
        destination.chmod(stat.S_IRUSR | stat.S_IWUSR)
        copied.append(relative)
    return copied


def _dsh_acceptance_environment(source: dict[str, str], overrides: dict[str, str]) -> dict[str, str]:
    """Build the isolated service environment without inheriting host credentials/proxies."""
    allowed = {
        "DBUS_SESSION_BUS_ADDRESS", "LANG", "LC_ALL", "PATH",
        "SYSTEMD_BUS_ADDRESS", "XDG_RUNTIME_DIR",
    }
    environment = {key: value for key, value in source.items() if key in allowed}
    environment.update(overrides)
    return environment


def _validate_local_mysql_test_url(environment: dict[str, str]) -> bool:
    """Require an explicit MySQL acceptance URL whose server is loopback-local."""
    value = environment.get("AGENTFLOW_TEST_DATABASE_URL", "").strip()
    if not value:
        raise ValueError("DSh acceptance requires AGENTFLOW_TEST_DATABASE_URL")
    try:
        url = make_url(value)
    except Exception:
        raise ValueError("AGENTFLOW_TEST_DATABASE_URL is not a valid SQLAlchemy URL") from None
    if url.get_backend_name() != "mysql":
        raise ValueError("DSh acceptance requires a MySQL test URL")
    host = (url.host or "").strip().lower()
    if host == "localhost":
        return True
    try:
        is_loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        raise ValueError("AGENTFLOW_TEST_DATABASE_URL must target a loopback MySQL server")
    return True


def _remove_temp_root_with_retry(path: Path, *, attempts: int = 3,
                                 retry_delay_seconds: float = 0.05,
                                 remove_tree=None) -> bool:
    """Remove a temporary root and verify it stays absent across bounded retries."""
    remove = remove_tree or shutil.rmtree
    last_error = None
    for _ in range(max(1, attempts)):
        try:
            if path.exists():
                remove(path)
        except FileNotFoundError:
            pass
        except OSError as exc:
            last_error = exc
        time.sleep(max(0.0, retry_delay_seconds))
        if not path.exists():
            return True
    if last_error is not None:
        raise last_error
    raise RuntimeError("temporary root still exists after bounded removal retries")


def _atexit_remove_temp_root(path: Path) -> None:
    try:
        _remove_temp_root_with_retry(path)
    except Exception as exc:
        print(json.dumps({
            "atexit_temp_root_remove": {
                "ok": False,
                "exception_class": type(exc).__name__,
            }
        }), file=sys.stderr, flush=True)


ROOT = Path(__file__).resolve().parents[2]
ACCEPTANCE_RUNTIME = os.environ.get("ACCEPTANCE_RUNTIME", "codex").strip().lower()
if ACCEPTANCE_RUNTIME not in ("codex", "dsh"):
    raise SystemExit("ACCEPTANCE_RUNTIME 仅支持 codex 或 dsh")
ACCEPTANCE_CANCEL_MODE = os.environ.get("ACCEPTANCE_CANCEL_MODE", "task_stop").strip().lower()
if ACCEPTANCE_CANCEL_MODE not in ("task_stop", "executor_revoke"):
    raise SystemExit("ACCEPTANCE_CANCEL_MODE 仅支持 task_stop 或 executor_revoke")

SOURCE_CODEX_HOME = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")).expanduser()
AUTH_SOURCE = SOURCE_CODEX_HOME / "auth.json"
REAL_CODEX = shutil.which("codex")
if not REAL_CODEX:
    _candidates = sorted(Path.home().glob(
        ".vscode-server/extensions/openai.chatgpt-*/bin/linux-x86_64/codex"))
    REAL_CODEX = str(_candidates[-1]) if _candidates else None
SOURCE_DSH_HOME = Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh")).expanduser()
REAL_DSH = Path("/home/malizhi/ai/deepseek-harness/apps/cli/lib/bin.js")
REAL_NODE = shutil.which("node")
if ACCEPTANCE_RUNTIME == "codex" and not AUTH_SOURCE.is_file():
    raise SystemExit("缺少可复制到临时 CODEX_HOME 的 auth.json；未启动验收")
if ACCEPTANCE_RUNTIME == "codex" and not REAL_CODEX:
    raise SystemExit("未发现真实 Codex CLI；未启动验收")
if ACCEPTANCE_RUNTIME == "dsh" and (not REAL_NODE or not REAL_DSH.is_file()):
    raise SystemExit("未发现真实 DSh CLI/node；未启动验收")
if ACCEPTANCE_RUNTIME == "dsh":
    try:
        _validate_local_mysql_test_url(os.environ)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
if ACCEPTANCE_RUNTIME == "codex" and shutil.which("setsid") is None:
    raise SystemExit("缺少 setsid；未启动后代进程验收")

# Confirm the required process containment backend before allocating a schema.
sys.path.insert(0, str(ROOT / "scripts"))
import runtime_executor  # noqa: E402

_systemd_run, _systemctl, _manager_env = runtime_executor._systemd_user_scope_backend()
area = Path(tempfile.mkdtemp(prefix="agentflow-real-cancel-"))
atexit.register(_atexit_remove_temp_root, area)
runner_temp = area / "runner-temp"
runner_temp.mkdir(mode=0o700)
codex_home = area / "codex-home"
if ACCEPTANCE_RUNTIME == "codex":
    codex_home.mkdir(mode=0o700)
    shutil.copyfile(AUTH_SOURCE, codex_home / "auth.json")
    os.chmod(codex_home / "auth.json", stat.S_IRUSR | stat.S_IWUSR)
    dsh_home = None
    acceptance_home = codex_home
else:
    dsh_home = area / "dsh-home"
    _copy_dsh_home_inputs(SOURCE_DSH_HOME, dsh_home)
    acceptance_home = dsh_home
DATABASE_URL = disposable_mysql_url()

workroot = area / "workspaces"
workroot.mkdir(mode=0o700)
project_dir = area / "local-project"
project_dir.mkdir(mode=0o700)
readme = project_dir / "README"
readme.write_text("AgentFlow real cancel acceptance\n", encoding="utf-8")
state_dir = area / "runtime-state"
state_dir.mkdir(mode=0o700)
argv_record = state_dir / "argv.json"
scope_record = state_dir / "runtime-scopes.jsonl"
run_record = state_dir / "run-lifecycle.jsonl"
acceptance_id = secrets.token_hex(16)
user, password = "acceptance", secrets.token_urlsafe(24)
(area / "users.json").write_text(json.dumps({"users": [{
    "id": user,
    "name": user,
    "role": "member",
    "active": True,
    "password_hash": hash_password(password),
    "must_change_password": False,
    "custom_permissions": _acceptance_user_permissions(ACCEPTANCE_RUNTIME),
    "project_ids": [],
}]}), encoding="utf-8")

with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]

# The Codex wrapper answers local capability probes and checks Codex's sandbox
# flags. DSh uses its actual launcher for probes and task execution.
codex_wrapper = area / "codex-wrapper" if ACCEPTANCE_RUNTIME == "codex" else None
if codex_wrapper is not None:
    codex_wrapper.write_text(textwrap.dedent(f"""\
    #!/usr/bin/python3
    import json, os, sys
    args = sys.argv[1:]
    if args == ["--version"]:
        print("codex-cli isolated acceptance wrapper")
        raise SystemExit(0)
    if args == ["--list-models"]:
        print("acceptance/codex")
        raise SystemExit(0)
    sandbox_ok = ("--sandbox" in args and
                  args[args.index("--sandbox") + 1] == "workspace-write")
    network_ok = "sandbox_workspace_write.network_access=false" in args
    with open({str(argv_record)!r}, "w", encoding="utf-8") as target:
        json.dump({{"workspace_write": sandbox_ok,
                   "network_access_false": network_ok}}, target)
    if not (sandbox_ok and network_ok):
        raise SystemExit(96)
    safe_env = {{
        "PATH": {os.environ.get("PATH", "/usr/bin:/bin")!r},
        "HOME": {str(codex_home)!r},
        "CODEX_HOME": {str(codex_home)!r},
        "TMPDIR": {str(runner_temp)!r},
        "LANG": {os.environ.get("LANG", "C.UTF-8")!r},
        "NO_COLOR": "1",
        "TERM": "dumb",
    }}
    os.execve({REAL_CODEX!r}, [{REAL_CODEX!r}, *args], safe_env)
    """), encoding="utf-8")
    codex_wrapper.chmod(0o700)

common_runtime_env = {
    "PYTHONPATH": f"{ROOT / 'backend'}:{ROOT / 'scripts'}:{ROOT / 'scripts/e2e'}",
    "HOME": str(acceptance_home),
    "PROJECT_ROOT": str(area / "project-root"),
    "PROJECT_CONFIG_FILE": str(area / "projects.json"),
    "MEMORY_UPLOAD_ROOT": str(area / "uploads"),
    "DATABASE_URL": DATABASE_URL,
    "DEPLOY_MODE": "localhost",
    "AUTH_DEBUG_HEADER_ENABLED": "false",
    "RUNTIME_EXEC_ENABLED": "false",
    "METRICS_DEMO": "false",
    "AF_RUNTIME_WORKSPACE_ROOT": str(workroot),
    "TMPDIR": str(runner_temp),
}
if ACCEPTANCE_RUNTIME == "codex":
    env = dict(os.environ, **common_runtime_env,
        CODEX_HOME=str(codex_home),
        AF_RUNTIME_CODEX_EXECUTION_MODE="exec",
        AF_RUNTIME_CLI_CODEX_BIN=str(codex_wrapper))
else:
    env = _dsh_acceptance_environment(os.environ, {
        **common_runtime_env,
        "DSH_HOME": str(dsh_home),
        "DSH_TELEMETRY_DISABLED": "1",
        "AF_RUNTIME_CLI_DSH_BIN": str(REAL_DSH),
        "AF_RUNTIME_CLI_DSH_NODE": str(REAL_NODE),
        "AF_RUNTIME_DSH_PROFILE": "headless",
        "AF_RUNTIME_DSH_SANDBOX": "workspace-write",
        "AGENTFLOW_ACCEPTANCE_RUNTIME": "dsh",
    })
scope_argv0 = str(codex_wrapper) if codex_wrapper is not None else str(REAL_NODE)

server_log_path = area / "server.log"
daemon_log_path = area / "daemon.log"
server_log = server_log_path.open("w", encoding="utf-8")
daemon_log = daemon_log_path.open("w", encoding="utf-8")
server = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
    cwd=ROOT / "backend", env=env, stdout=server_log, stderr=server_log)
daemon = None
client = None
last_api_failure = None
run = None
task_id = None
cancel_requested = False
child_pid = None
child_starttime = None
scope_unit = None
scope_cgroup = None
last_run_status = None
cancel_nonce = secrets.token_hex(16)
child_marker_file = project_dir / ".agentflow-descendant-started"
child_code = _descendant_code()
descendant_command = _descendant_command(ACCEPTANCE_RUNTIME, cancel_nonce, child_code)
result = None
harness_failure = None
lifecycle_phase = "initialization"
daemon_final_diagnostic = None


def _cgroup_pids(cgroup: str) -> set[int]:
    directory = Path("/sys/fs/cgroup") / cgroup.lstrip("/")
    files = ([directory / "cgroup.procs"] if directory.exists() else [])
    if directory.is_dir():
        files.extend(directory.rglob("cgroup.procs"))
    pids: set[int] = set()
    for file in files:
        try:
            pids.update(int(value) for value in file.read_text(encoding="ascii").split())
        except (OSError, ValueError):
            continue
    return pids


def _nonce_processes(nonce: str) -> list[dict]:
    needle = f"AGENTFLOW_CANCEL_NONCE={nonce}".encode("ascii")
    found = []
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            environment = (process / "environ").read_bytes().split(b"\0")
            if needle not in environment:
                continue
            raw = (process / "stat").read_text(encoding="ascii")
            tail = raw[raw.rfind(")") + 2:].split()
            if len(tail) <= 19 or tail[0] in ("Z", "X"):
                continue
            cgroup_lines = (process / "cgroup").read_text(encoding="utf-8").splitlines()
            cgroup = next((line.split(":", 2)[2] for line in cgroup_lines
                           if line.startswith("0::")), "")
            found.append({
                "pid": int(process.name),
                "starttime": int(tail[19]),
                "state": tail[0],
                "pgrp": int(tail[2]),
                "session": int(tail[3]),
                "cgroup": cgroup,
            })
        except (FileNotFoundError, PermissionError, OSError, ValueError, IndexError):
            continue
    return found


def _captured_scope_units() -> list[str]:
    if not scope_record.is_file():
        return []
    units = []
    for line in scope_record.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
            unit = entry.get("unit", "")
        except (json.JSONDecodeError, AttributeError):
            continue
        if (isinstance(unit, str)
                and entry.get("acceptance_id") == acceptance_id
                and entry.get("argv0") == scope_argv0
                and (ACCEPTANCE_RUNTIME != "dsh"
                     or entry.get("argv1") == str(REAL_DSH))
                and entry.get("cwd") == str(project_dir)
                and re.fullmatch(r"agentflow-runtime-[a-f0-9]{32}\.scope", unit)):
            units.append(unit)
    return list(dict.fromkeys(units))


def _scope_capture_hook_ready() -> bool:
    if not scope_record.is_file():
        return False
    for line in scope_record.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("acceptance_id") == acceptance_id and entry.get("hook_installed") is True:
            return True
    return False


def _unit_cgroup(systemctl: str, unit: str, manager_env: dict[str, str]) -> str | None:
    result = subprocess.run(
        [systemctl, "--user", "show", unit, "--property=ControlGroup", "--value"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, timeout=3, env=manager_env, check=False,
    )
    if result.returncode != 0:
        return None
    cgroup = result.stdout.strip()
    return cgroup if cgroup.startswith("/") and ".." not in cgroup.split("/") else None


def _stop_captured_scope(unit: str) -> bool:
    """Stop only a UUID scope recorded by this isolated daemon for this temp project."""
    if unit not in _captured_scope_units():
        return False
    state = runtime_executor._scope_unit_state(_systemctl, unit, _manager_env)
    cgroup = _unit_cgroup(_systemctl, unit, _manager_env)
    if state == "active":
        subprocess.run([_systemctl, "--user", "stop", unit], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       env=_manager_env, timeout=8, check=False)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        state = runtime_executor._scope_unit_state(_systemctl, unit, _manager_env)
        members = _cgroup_pids(cgroup) if cgroup else set()
        if state in ("inactive", "failed", "not-found") and not members:
            return True
        time.sleep(0.1)
    return False


def _find_nonce_scope(nonce: str, expected_starttime: int):
    matches = []
    for unit in _captured_scope_units():
        if runtime_executor._scope_unit_state(_systemctl, unit, _manager_env) != "active":
            continue
        cgroup = _unit_cgroup(_systemctl, unit, _manager_env)
        if not cgroup:
            continue
        members = _cgroup_pids(cgroup)
        nonce_members = [entry for entry in _nonce_processes(nonce)
                         if entry["pid"] in members
                         and (entry["cgroup"] == cgroup
                              or entry["cgroup"].startswith(cgroup.rstrip("/") + "/"))
                         and entry["starttime"] == expected_starttime]
        if len(nonce_members) == 1:
            matches.append((unit, cgroup, members, nonce_members[0]))
    return matches


def _record_run_lifecycle(event: str, task_id: int, current: dict) -> None:
    row = {
        "acceptance_id": acceptance_id,
        "event": event,
        "task_id": task_id,
        "run_pk": current.get("id"),
        "run_id": current.get("run_id"),
        "status": current.get("status"),
        "recorded_at": time.time(),
    }
    with run_record.open("a", encoding="utf-8") as target:
        target.write(json.dumps(row) + "\n")


def _failure_phase(*, run_started: bool, scope_started: bool,
                   child_marker_exists: bool) -> str:
    if child_marker_exists:
        return "run_failed_after_child_marker"
    if scope_started:
        return "run_failed_after_scope_before_child_marker"
    if run_started:
        return "run_failed_before_scope_or_child_marker"
    return "run_failed_before_run_start"


def _run_cleanup_steps(steps: list[tuple[str, object]]) -> dict:
    """Run every cleanup action; expose failures without leaking exception text."""
    result = {"steps": {}, "errors": {}}
    for name, callback in steps:
        try:
            outcome = callback()
            result["steps"][name] = outcome is not False
        except Exception as exc:
            result["steps"][name] = False
            result["errors"][name] = type(exc).__name__
    return result


def _diagnostic_categories(texts: list[str]) -> list[str]:
    """Classify task errors without ever printing provider output or secrets."""
    content = "\n".join(texts).lower()
    categories = []
    if "401" in content or "unauthorized" in content or "invalid api key" in content:
        categories.append("provider_auth_rejected")
    if "429" in content or "rate limit" in content:
        categories.append("provider_rate_limited")
    if "codex app-server" in content and ("closed" in content or "关闭输出流" in content):
        categories.append("codex_app_server_closed_stream")
    if "command not found" in content or "no such file or directory" in content:
        categories.append("command_or_path_missing")
    if "timed out" in content or "timeout" in content or "connection refused" in content:
        categories.append("connection_or_timeout")
    if "sandbox" in content or "operation not permitted" in content or "permission denied" in content:
        categories.append("sandbox_or_permission_denied")
    if not categories:
        categories.append("opaque_cli_failure" if content else "failure_without_text")
    return categories


def _safe_run_summary_signals(texts: list[str]) -> dict[str, bool]:
    """Keep a few diagnostic words as booleans; never emit provider prose."""
    content = "\n".join(texts).lower()
    phrases = {
        "approval": "approval",
        "answerer": "answerer",
        "unavailable": "unavailable",
        "rejected": "rejected",
        "sandbox": "sandbox",
        "permission": "permission",
        "setsid": "setsid",
        "background": "background",
        "operation_not_permitted": "operation not permitted",
        "file_access_denied": "file access denied",
    }
    return {name: phrase in content for name, phrase in phrases.items()}


def _safe_acceptance_artifact_report() -> dict:
    """Expose only workspace marker counts and allowlisted launch booleans."""
    try:
        readme_size = readme.stat().st_size
        readme_text = readme.read_text(encoding="utf-8", errors="replace")[:1_000_000]
        marker_count = readme_text.count("AGENTFLOW_REAL_CANCEL_MARKER")
        readme_scan_truncated = readme_size > 1_000_000
    except OSError:
        marker_count = None
        readme_scan_truncated = None
    try:
        raw_contract = json.loads(argv_record.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        raw_contract = {}
    contract_keys = (
        ("headless_profile", "workspace_write_permission", "prompt_present")
        if ACCEPTANCE_RUNTIME == "dsh"
        else ("workspace_write", "network_access_false")
    )
    safe_contract = {
        key: raw_contract[key]
        for key in contract_keys
        if isinstance(raw_contract, dict) and type(raw_contract.get(key)) is bool
    }
    return {
        "readme_marker_count": marker_count,
        "readme_scan_truncated": readme_scan_truncated,
        "child_marker_present": child_marker_file.is_file(),
        "runtime_launch_contract": safe_contract,
    }


def _classify_daemon_log_text(text: str, *, exit_code: int | None = None) -> dict:
    """Return only allowlisted daemon log metadata; never return log fragments."""
    lines = text.splitlines()[-80:]
    phases = []
    http_statuses = set()
    exception_classes = set()
    traceback_seen = any(line.startswith("Traceback (most recent call last):") for line in lines)
    for line in lines:
        if "探测到 " in line:
            phases.append("probe_complete")
        if "上报成功：" in line:
            phases.append("register_success")
        if "上报被拒 HTTP " in line:
            phases.append("register_rejected")
            match = re.search(r"上报被拒 HTTP ([1-5][0-9]{2})", line)
            if match:
                http_statuses.add(int(match.group(1)))
        if "上报失败：" in line:
            phases.append("register_error")
            match = re.search(r"上报失败：([A-Za-z][A-Za-z0-9_]*(?:Error|Exception))(?::|$)", line)
            if match:
                exception_classes.add(match.group(1))
        if "任务执行循环异常：" in line:
            phases.append("execution_loop_error")
            match = re.search(r"任务执行循环异常：([A-Za-z][A-Za-z0-9_]*(?:Error|Exception))(?::|$)", line)
            if match:
                exception_classes.add(match.group(1))
        if "工作区清理失败：" in line:
            phases.append("workspace_cleanup_error")
            match = re.search(r"工作区清理失败：([A-Za-z][A-Za-z0-9_]*(?:Error|Exception))(?::|$)", line)
            if match:
                exception_classes.add(match.group(1))
    if traceback_seen:
        phases.append("daemon_uncaught_exception")
        for line in reversed(lines):
            match = re.match(r"\s*([A-Za-z][A-Za-z0-9_]*(?:Error|Exception))(?::|$)", line)
            if match:
                exception_classes.add(match.group(1))
                break
    registration_phases = {"register_success", "register_rejected", "register_error"}
    if exit_code not in (None, 0) and not registration_phases.intersection(phases):
        phases.append("daemon_exit_before_registration")
    return {
        "last_log_line_count": len(lines),
        "http_statuses": sorted(http_statuses),
        "phases": list(dict.fromkeys(phases)),
        "exception_classes": sorted(exception_classes),
    }


def _classify_daemon_log(path: Path, *, exit_code: int | None = None) -> dict:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    return _classify_daemon_log_text(text, exit_code=exit_code)


def _daemon_diagnostic(process, log_path: Path) -> dict:
    exit_code = process.poll() if process is not None else None
    return {
        "exit_code": exit_code,
        "log_present": log_path.is_file(),
        **_classify_daemon_log(log_path, exit_code=exit_code),
    }


def _register_only_requested(environment: dict[str, str]) -> bool:
    return environment.get("AGENTFLOW_CANCEL_ACCEPTANCE_REGISTER_ONLY") == "1"


def _emit_safe_run_report(current: dict, task_id: int) -> None:
    summary = current.get("summary")
    texts = [summary] if isinstance(summary, str) and summary else []
    event_types = []
    warning_count = 0
    try:
        response = client.get(f"/api/tasks/{task_id}/runs/{current['id']}/events", timeout=5)
        if response.is_success:
            events = response.json().get("events", [])
            for event in events:
                event_type = event.get("type", "unknown")
                event_types.append(event_type)
                if event_type == "warning":
                    warning_count += 1
                    data = event.get("data") or {}
                    if isinstance(data, dict) and isinstance(data.get("text"), str):
                        texts.append(data["text"])
    except Exception:
        pass
    try:
        captured_scope_units = _captured_scope_units()
        scope_read_error = None
    except Exception as exc:
        captured_scope_units = []
        scope_read_error = type(exc).__name__
    status = current.get("status")
    artifact_report = _safe_acceptance_artifact_report()
    child_marker_present = artifact_report["child_marker_present"]
    if status == "running":
        phase = (
            "run_active_after_child_marker" if child_marker_present
            else "run_active_before_child_marker"
        )
    elif status == "succeeded":
        phase = "run_succeeded_before_cancellation"
    elif status == "cancelled":
        phase = "run_cancelled_before_cancellation"
    else:
        phase = _failure_phase(
            run_started=bool(current.get("started_at")) or "started" in event_types,
            scope_started=bool(captured_scope_units),
            child_marker_exists=child_marker_present,
        )
    print(json.dumps({
        "acceptance_failure": {
            "phase": phase,
            "child_marker_present": child_marker_present,
            "run_status": current.get("status"),
            "run_summary_present": bool(summary),
            "run_summary_length": len(summary) if isinstance(summary, str) else 0,
            "run_summary_signals": _safe_run_summary_signals(texts),
            "error_categories": _diagnostic_categories(texts),
            "event_types": event_types,
            "warning_count": warning_count,
            "captured_scope_count": len(captured_scope_units),
            "captured_scope_units": captured_scope_units,
            "scope_record_read_error": scope_read_error,
            "exception_classes": sorted(set(re.findall(
                r"\b[A-Z][A-Za-z0-9_]*(?:Error|Exception)\b", "\n".join(texts)))),
            "sensitive_text_emitted": False,
            **artifact_report,
        }
    }, ensure_ascii=False), file=sys.stderr, flush=True)


def _report_unexpected_terminal_run(current: dict, task_id: int) -> None:
    _emit_safe_run_report(current, task_id)
    raise RuntimeError(
        f"{ACCEPTANCE_RUNTIME.upper()} run ended before cancellation: {current['status']}")


def _wait_until(predicate, timeout: float, description: str, interval: float = 0.2,
                daemon_exit_observer=None):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        if daemon is not None and daemon.poll() is not None:
            # The runtime may exit just after the API recorded a terminal run.
            # Give the read-only predicate one final chance to emit its
            # allowlisted run/event diagnostic before reporting daemon exit.
            predicate()
            if daemon_exit_observer is not None:
                daemon_exit_observer()
            raise RuntimeError(f"runtime daemon exited while waiting for {description}")
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise TimeoutError(f"timed out waiting for {description}")


try:
    base = f"http://127.0.0.1:{port}"
    lifecycle_phase = "api_startup"
    def server_ready():
        if server.poll() is not None:
            raise RuntimeError("isolated API server exited during startup")
        try:
            return httpx.get(base + "/api/auth/me", timeout=1).status_code == 401
        except httpx.HTTPError:
            return False

    _wait_until(server_ready, 30, "isolated API startup", interval=0.2)
    client = httpx.Client(base_url=base, timeout=30)
    lifecycle_phase = "api_login"
    login = client.post("/api/auth/login", json={"user_id": user, "password": password})
    assert login.status_code == 200, "isolated acceptance login failed"
    # The isolated identity file does not provision workspace membership; give
    # this disposable acceptance actor only the default-workspace member row.
    with MySQLTestConnection() as db:
        db.execute(
            "INSERT INTO workspace_members (workspace_id, user_id, role, created_at) "
            "SELECT id, %s, 'member', CURRENT_TIMESTAMP FROM workspaces WHERE slug='default' "
            "ON DUPLICATE KEY UPDATE role=VALUES(role)", (user,),
        )
        db.commit()

    def call(method: str, path: str, **kwargs):
        global last_api_failure
        response = client.request(method, path, **kwargs)
        if not response.is_success:
            last_api_failure = {"method": method, "path": path,
                                "status": response.status_code}
        assert response.is_success, f"{method} {path} returned HTTP {response.status_code}"
        return response.json()

    lifecycle_phase = "executor_creation"
    executor_name = f"Real {ACCEPTANCE_RUNTIME.upper()} cancel acceptance"
    executor = call("POST", "/api/runtimes/executors", json={"name": executor_name})
    executor_id, executor_token = executor["executor"]["id"], executor["token"]
    state = area / "daemon-state"
    state.mkdir(mode=0o700)
    daemon_entry = area / "run_daemon.py"
    daemon_entry.write_text(
        "import importlib.util, json, os, sys\n"
        f"spec = importlib.util.spec_from_file_location('runtime_daemon', {str(ROOT / 'scripts' / 'runtime-daemon.py')!r})\n"
        "runtime_daemon = importlib.util.module_from_spec(spec)\n"
        "sys.modules[spec.name] = runtime_daemon\n"
        "spec.loader.exec_module(runtime_daemon)\n"
        "import runtime_executor\n"
        "runtime_executor.HEARTBEAT_SECONDS = 0.25\n"
        "original_spawn = runtime_executor._spawn_runtime_process\n"
        "def capture_scope(*args, **kwargs):\n"
        "    process = original_spawn(*args, **kwargs)\n"
        "    argv = args[0] if args else kwargs.get('argv', [])\n"
        "    options = args[1] if len(args) > 1 else kwargs.get('spawn_options', {})\n"
        "    row = {'unit': process._unit, 'acceptance_id': " + repr(acceptance_id) + ",\n"
        "           'argv0': argv[0] if argv else '', 'argv1': argv[1] if len(argv) > 1 else '',\n"
        "           'cwd': options.get('cwd', '')}\n"
        "    if os.environ.get('AGENTFLOW_ACCEPTANCE_RUNTIME') == 'dsh':\n"
        f"        with open({str(argv_record)!r}, 'w', encoding='utf-8') as target:\n"
        "            json.dump({'node': argv[0] == os.environ.get('AF_RUNTIME_CLI_DSH_NODE'),\n"
        "                       'entry': argv[1] == os.environ.get('AF_RUNTIME_CLI_DSH_BIN'),\n"
        "                       'headless_profile': any(argv[index:index + 2] == ['--profile', 'headless'] for index in range(len(argv) - 1)),\n"
        "                       'workspace_write_permission': options.get('env', {}).get('DSH_PERMISSION_MODE') == 'workspace-write',\n"
        "                       'prompt_present': bool(argv[-1]) if argv else False}, target)\n"
        "    try:\n"
        f"        with open({str(scope_record)!r}, 'a', encoding='utf-8') as record:\n"
        "            record.write(json.dumps(row) + '\\n')\n"
        "    except Exception:\n"
        "        process.stop_scope()\n"
        "        raise\n"
        "    return process\n"
        "runtime_executor._spawn_runtime_process = capture_scope\n"
        f"with open({str(scope_record)!r}, 'a', encoding='utf-8') as record:\n"
        f"    record.write(json.dumps({{'acceptance_id': {acceptance_id!r}, 'hook_installed': True}}) + '\\n')\n"
        f"runtime_daemon.STATE_DIR = {str(state)!r}\n"
        f"runtime_daemon.STATE_FILE = {str(state / 'daemon.json')!r}\n"
        "daemon_api = os.environ.pop('AF_DAEMON_API')\n"
        "sys.argv = ['runtime-daemon.py', '--api', daemon_api, '--interval', '1']\n"
        "raise SystemExit(runtime_daemon.main())\n",
        encoding="utf-8")
    compile(daemon_entry.read_text(encoding="utf-8"), str(daemon_entry), "exec")
    daemon_env = dict(env, AF_DAEMON_API=base, AF_EXECUTOR_ID=executor_id,
                      AF_EXECUTOR_TOKEN=executor_token)
    lifecycle_phase = "daemon_startup"
    daemon = subprocess.Popen([sys.executable, str(daemon_entry)], cwd=ROOT / "scripts",
                              env=daemon_env, stdout=daemon_log, stderr=daemon_log)

    def registered_runtime():
        rows = call("GET", "/api/runtimes")["runtimes"]
        found = next((row for row in rows if row["executor_id"] == executor_id
                      and row["cli"] == ACCEPTANCE_RUNTIME), None)
        return found if found and found["task_execution_ready"] and found["status"] == "online" else None

    lifecycle_phase = "executor_registration"
    runtime = _wait_until(registered_runtime, 120,
                          f"real {ACCEPTANCE_RUNTIME.upper()} executor registration", interval=0.5)
    assert _scope_capture_hook_ready(), "isolated daemon did not install this acceptance's scope capture hook"
    lifecycle_phase = "executor_registered"
    if _register_only_requested(os.environ):
        print(json.dumps({
            "register_only": True,
            "executor_registered": True,
            "runtime_status": runtime.get("status"),
            "task_execution_ready": bool(runtime.get("task_execution_ready")),
            "project_or_task_created": False,
            "model_request_started": False,
        }, ensure_ascii=False), flush=True)
        raise SystemExit(0)

    lifecycle_phase = "project_creation"
    project = call("POST", "/api/projects", json={"name": executor_name})
    project_id = project["id"]
    lifecycle_phase = "local_resource_binding"
    call("POST", f"/api/projects/{project_id}/resources", json={
        "type": "local_directory", "executor_id": executor_id,
        "local_path": str(project_dir), "execution_mode": "in_place",
    })
    lifecycle_phase = "agent_creation"
    agent = call("POST", "/api/agents", json={
        "name": f"Real {ACCEPTANCE_RUNTIME.upper()} cancel agent", "runtime": ACCEPTANCE_RUNTIME,
        "runtime_registry_id": runtime["id"], "model_provider": "cli", "model_name": "",
        "system_prompt": (
            "Follow the user's task exactly. Use only the current project directory. "
            "Do not access other paths or run network commands. Do not finish until the requested wait is cancelled."
        ),
    })
    lifecycle_phase = "task_creation"
    task = call("POST", "/api/tasks", json={
        "title": f"Cancel a real {ACCEPTANCE_RUNTIME.upper()} task and reap its background child",
        "description": (
            "Use shell commands only inside this local project directory. Append exactly one line "
            f"AGENTFLOW_REAL_CANCEL_MARKER to README. Create .agentflow-descendant-started with exactly "
            f"`started`, then start a background child with this command: {descendant_command} "
            "Wait until .agentflow-descendant-started contains the word `started`, "
            "then run sleep 60 in the foreground and keep this task running. Do not request a broader "
            "permission mode or use danger-full-access. Do not read or write any "
            "other path, do not run network commands, and do not modify any file except README and the start marker."
        ),
        "project_id": project_id, "assignee_kind": "agent", "assignee_id": str(agent["id"]),
        "status": "todo", "triage_state": "triaged",
    })["task"]
    task_id = task["id"]
    queued_task_id = None
    if ACCEPTANCE_CANCEL_MODE == "executor_revoke":
        queued_task = call("POST", "/api/tasks", json={
            "title": "撤销执行器后取消排队任务",
            "description": "This task must not start after its executor is revoked.",
            "project_id": project_id, "assignee_kind": "agent", "assignee_id": str(agent["id"]),
            "status": "todo", "triage_state": "triaged",
        })["task"]
        queued_task_id = queued_task["id"]
    with run_record.open("a", encoding="utf-8") as target:
        target.write(json.dumps({
            "acceptance_id": acceptance_id,
            "event": "task_created",
            "task_id": task_id,
            "project_path": str(project_dir),
            "recorded_at": time.time(),
        }) + "\n")

    def running_with_child():
        global run, child_pid, child_starttime, last_run_status
        runs = call("GET", f"/api/tasks/{task_id}/runs")["runs"]
        current = runs[0] if runs else None
        if current:
            run = current
            if current.get("status") != last_run_status:
                _record_run_lifecycle("run_status", task_id, current)
                last_run_status = current.get("status")
        if child_marker_file.is_file():
            nonce_children = _nonce_processes(cancel_nonce)
            if len(nonce_children) == 1:
                child_pid = nonce_children[0]["pid"]
                child_starttime = nonce_children[0]["starttime"]
            elif len(nonce_children) > 1:
                raise RuntimeError("acceptance child nonce matched multiple processes")
        if current and current["status"] in ("failed", "succeeded", "cancelled"):
            _report_unexpected_terminal_run(current, task_id)
        if current and current["status"] == "running" and child_starttime is not None:
            return current
        return None

    lifecycle_phase = "run_startup"
    def report_run_after_daemon_exit():
        if run is not None:
            _emit_safe_run_report(run, task_id)

    run = _wait_until(
        running_with_child, 240,
        f"{ACCEPTANCE_RUNTIME.upper()} README marker and setsid child", interval=0.25,
        daemon_exit_observer=report_run_after_daemon_exit)
    assert child_starttime is not None, "child starttime was not observed by the host"
    assert readme.read_text(encoding="utf-8") == (
        "AgentFlow real cancel acceptance\nAGENTFLOW_REAL_CANCEL_MARKER\n")

    systemctl, manager_env = _systemctl, _manager_env
    scope_matches = _find_nonce_scope(cancel_nonce, child_starttime)
    assert len(scope_matches) == 1, {
        "captured_scope_count": len(_captured_scope_units()),
        "matching_nonce_scope_count": len(scope_matches),
    }
    scope_unit, scope_cgroup, scope_members, child = scope_matches[0]
    child_pid = child["pid"]
    prior_events = call("GET", f"/api/tasks/{task_id}/runs/{run['id']}/events")["events"]
    prior_event_sequences = {event["sequence"] for event in prior_events}
    assert prior_event_sequences, "running task has no durable execution evidence before cancellation"

    lifecycle_phase = "run_cancellation"
    if ACCEPTANCE_CANCEL_MODE == "executor_revoke":
        stop = client.delete(f"/api/runtimes/executors/{executor_id}")
        assert stop.status_code == 200, f"executor revoke returned HTTP {stop.status_code}"
        cancel_requested = True  # verified from the durable run row below
        assert client.post("/api/executor/claim", headers={
            "X-Executor-ID": executor_id, "X-Executor-Token": executor_token,
        }).status_code == 401, "revoked executor claimed or polled new work"
    else:
        stop = client.post(f"/api/tasks/{task_id}/runs/{run['id']}/stop")
        assert stop.status_code == 200, f"task stop returned HTTP {stop.status_code}"
        cancel_requested = bool(stop.json()["run"].get("cancel_requested_at"))
    assert cancel_requested, "stop request did not record cancel_requested_at"

    def cancelled_run():
        runs = call("GET", f"/api/tasks/{task_id}/runs")["runs"]
        return next((row for row in runs if row["id"] == run["id"] and row["status"] == "cancelled"), None)

    final_run = _wait_until(cancelled_run, 40, "server cancellation acknowledgement", interval=0.25)

    def descendant_stopped():
        return not _nonce_processes(cancel_nonce)

    _wait_until(descendant_stopped, 15, "setsid descendant termination", interval=0.2)
    scope_state = runtime_executor._scope_unit_state(systemctl, scope_unit, manager_env)
    assert scope_state in ("inactive", "failed", "not-found"), scope_state
    assert child_pid not in _cgroup_pids(scope_cgroup), "detached child remained in the stopped runtime scope"

    with MySQLTestConnection() as db:
        stored_run = db.execute(
        "SELECT status, cancel_requested_at, finished_at, cancel_reason "
            "FROM work_item_runs WHERE run_id=%s",
            (run["run_id"],)).fetchone()
        events = db.execute(
            "SELECT sequence, event_type FROM execution_events WHERE run_id=%s ORDER BY sequence",
            (run["run_id"],)).fetchall()
    assert stored_run and stored_run[0] == "cancelled" and stored_run[1] and stored_run[2], stored_run
    if ACCEPTANCE_CANCEL_MODE == "executor_revoke":
        assert stored_run[3] == "executor_revoked", stored_run[3]
        queued_runs = client.get(f"/api/tasks/{queued_task_id}/runs").json()["runs"]
        assert queued_runs and all(item["status"] == "cancelled" for item in queued_runs), queued_runs
    assert events and [row[0] for row in events] == sorted(row[0] for row in events), events
    assert any(row[1] == "started" for row in events), events
    assert not any(row[1] == "completed" for row in events), events
    assert prior_event_sequences.issubset({row[0] for row in events}), {
        "before": sorted(prior_event_sequences), "after": [row[0] for row in events],
    }

    # In-place lock files can remain as stable lock identities; prove the lock
    # itself is released by acquiring the same canonical path after cancellation.
    from runtime_workspace import LocalDirectoryLock
    released_lock = LocalDirectoryLock(project_dir, workroot)
    lock_deadline = time.monotonic() + 10
    while not released_lock.try_acquire() and time.monotonic() < lock_deadline:
        time.sleep(0.1)
    assert released_lock._handle is not None, "local directory lock remained held after cancellation"
    released_lock.release()
    assert not list(runner_temp.glob("agentflow-run-*")), list(runner_temp.glob("agentflow-run-*"))
    assert not list(workroot.glob("task-*")), list(workroot.glob("task-*"))
    child_marker_file.unlink()
    assert sorted(path.name for path in project_dir.iterdir()) == ["README"]
    argv = json.loads(argv_record.read_text(encoding="utf-8"))
    if ACCEPTANCE_RUNTIME == "codex":
        assert argv == {"workspace_write": True, "network_access_false": True}, argv
    else:
        assert argv == {
            "node": True,
            "entry": True,
            "headless_profile": True,
            "workspace_write_permission": True,
            "prompt_present": True,
        }, argv
    result = {
        "passed": True,
        "runtime": "codex-real-exec" if ACCEPTANCE_RUNTIME == "codex" else "dsh-real-headless",
        "resource": "local_directory",
        "execution_mode": "in_place",
        "run_id": run["run_id"],
        "run_status": final_run["status"],
        "cancel_mode": ACCEPTANCE_CANCEL_MODE,
        "cancel_requested_at": bool(stored_run[1]),
        "cancel_reason": stored_run[3],
        "partial_output_preserved": prior_event_sequences.issubset({row[0] for row in events}),
        "queued_bound_run_cancelled": (
            all(item["status"] == "cancelled" for item in queued_runs)
            if ACCEPTANCE_CANCEL_MODE == "executor_revoke" else None
        ),
        "event_count": len(events),
        "event_types": [row[1] for row in events],
        "readme_marker_exactly_once": readme.read_text(encoding="utf-8").count(
            "AGENTFLOW_REAL_CANCEL_MARKER") == 1,
        "descendant_child_reaped": not _nonce_processes(cancel_nonce),
        "scope_after_cancel": scope_state,
        "local_directory_lock_released": True,
        "runner_temp_workspaces_cleaned": True,
        "workspace_root_task_dirs_cleaned": True,
        "github_or_external_project_used": False,
    }
    if ACCEPTANCE_RUNTIME == "codex":
        result["setsid_child_reaped"] = result["descendant_child_reaped"]
        result.update({
            "codex_workspace_write": argv["workspace_write"],
            "codex_network_access_false": argv["network_access_false"],
        })
    else:
        result.update({
            "dsh_headless_profile": argv["headless_profile"],
            "dsh_workspace_write": argv["workspace_write_permission"],
            "dsh_telemetry_disabled": env["DSH_TELEMETRY_DISABLED"] == "1",
            "dsh_home_isolated": dsh_home != SOURCE_DSH_HOME,
            "dsh_host_api_keys_and_proxies_inherited": False,
        })
    print(json.dumps(result, ensure_ascii=False), flush=True)
except Exception as exc:
    harness_failure = {
        "phase": lifecycle_phase,
        "exception_class": type(exc).__name__,
        "last_api_failure": last_api_failure,
    }
    raise SystemExit(1)
finally:
    if run is not None and task_id is not None:
        try:
            _record_run_lifecycle("runner_finally", task_id, run)
        except Exception:
            pass
    if child_starttime is None and child_marker_file.is_file():
        try:
            nonce_children = _nonce_processes(cancel_nonce)
            if len(nonce_children) == 1:
                child_pid = nonce_children[0]["pid"]
                child_starttime = nonce_children[0]["starttime"]
        except (OSError, ValueError):
            pass
    if scope_unit is None and child_starttime is not None:
        try:
            verified_scopes = _find_nonce_scope(cancel_nonce, child_starttime)
            if len(verified_scopes) == 1:
                scope_unit, scope_cgroup, _, verified_child = verified_scopes[0]
                child_pid = verified_child["pid"]
        except Exception:
            pass
    def request_api_cancel() -> bool:
        if client is None or task_id is None or run is None:
            return True
        rows = client.get(f"/api/tasks/{task_id}/runs", timeout=5).json().get("runs", [])
        active = next((item for item in rows
                       if item["id"] == run["id"] and item["status"] == "running"), None)
        if not active:
            return True
        if ACCEPTANCE_CANCEL_MODE == "executor_revoke":
            response = client.delete(f"/api/runtimes/executors/{executor_id}", timeout=5)
            if response.status_code not in (200, 404):
                raise RuntimeError(f"executor revoke returned HTTP {response.status_code}")
        else:
            response = client.post(f"/api/tasks/{task_id}/runs/{run['id']}/stop", timeout=5)
            if response.status_code != 200:
                raise RuntimeError(f"API cancel returned HTTP {response.status_code}")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            rows = client.get(f"/api/tasks/{task_id}/runs", timeout=5).json().get("runs", [])
            current = next((item for item in rows if item["id"] == run["id"]), None)
            if current and current["status"] in ("cancelled", "succeeded", "failed"):
                return True
            time.sleep(0.2)
        return False

    cleanup_status = _run_cleanup_steps([("api_cancel", request_api_cancel)])
    try:
        captured_units = _captured_scope_units()
        scope_record_error = None
    except Exception as exc:
        captured_units = []
        scope_record_error = type(exc).__name__

    run_started = bool(run and (run.get("started_at") or run.get("status") == "running"))
    try:
        capture_hook_ready = _scope_capture_hook_ready()
        capture_hook_error = None
    except Exception as exc:
        capture_hook_ready = False
        capture_hook_error = type(exc).__name__
    scope_capture_coverage = (scope_record_error is None and capture_hook_ready
                              and (bool(captured_units) or not run_started))

    def stop_owned_process(process) -> bool:
        if process is None or process.poll() is not None:
            return True
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return process.poll() is not None

    def close_http_client() -> bool:
        if client is not None:
            client.close()
        return True

    def close_log(log) -> bool:
        log.close()
        return log.closed

    def capture_daemon_diagnostic() -> bool:
        global daemon_final_diagnostic
        daemon_final_diagnostic = _daemon_diagnostic(daemon, daemon_log_path)
        return True

    def remove_temp_root() -> bool:
        return _remove_temp_root_with_retry(area)

    def drop_mysql_schema() -> bool:
        schema = make_url(DATABASE_URL).database
        if not schema:
            raise RuntimeError("acceptance schema name missing")
        mysql_acceptance_db._drop_schema(schema)
        return mysql_acceptance_db._admin_engine is None

    scope_steps = [(f"scope_stop:{unit}", lambda unit=unit: _stop_captured_scope(unit))
                   for unit in captured_units]
    cleanup_steps = [
        ("scope_record_read", lambda: scope_record_error is None),
        ("scope_capture_coverage", lambda: scope_capture_coverage),
        *scope_steps,
        ("nonce_processes_reaped", lambda: not _nonce_processes(cancel_nonce)),
        ("http_client_close", close_http_client),
        ("runtime_daemon_stop", lambda: stop_owned_process(daemon)),
        ("daemon_diagnostic_capture", capture_daemon_diagnostic),
        ("api_server_stop", lambda: stop_owned_process(server)),
        ("daemon_log_close", lambda: close_log(daemon_log)),
        ("server_log_close", lambda: close_log(server_log)),
        ("mysql_schema_drop", drop_mysql_schema),
        ("temp_root_remove", remove_temp_root),
    ]
    followup_status = _run_cleanup_steps(cleanup_steps)
    cleanup_status["steps"].update(followup_status["steps"])
    cleanup_status["errors"].update(followup_status["errors"])
    if scope_record_error:
        cleanup_status["errors"]["scope_record_read"] = scope_record_error
    if capture_hook_error:
        cleanup_status["errors"]["scope_capture_hook_read"] = capture_hook_error
    cleanup_status["ok"] = (all(cleanup_status["steps"].values())
                             and not cleanup_status["errors"])
    print(json.dumps({"cleanup_status": cleanup_status}, ensure_ascii=False),
          file=sys.stderr, flush=True)
    if harness_failure is not None:
        print(json.dumps({
            "acceptance_failure": harness_failure,
            "isolated_daemon": daemon_final_diagnostic,
        }, ensure_ascii=False), file=sys.stderr, flush=True)
    else:
        print(json.dumps({"isolated_daemon": daemon_final_diagnostic}, ensure_ascii=False),
              file=sys.stderr, flush=True)
    if not cleanup_status["ok"] and sys.exc_info()[0] is None:
        raise RuntimeError("isolated acceptance cleanup incomplete")
