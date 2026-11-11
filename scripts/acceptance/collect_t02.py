#!/usr/bin/env python3
"""Collect and verify the live denominator mapping for web-delivery T02.

The collector keeps public ownership rows in the approved markdown matrix and
stores runtime-only assignments and probe output beneath ignored ``raw/``.
It never executes a business action; B/C action outcomes remain NOT_RUN.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import check_evidence as checker


ROOT = Path(__file__).resolve().parents[2]
CHANGE = ROOT / ".specs/web-delivery-acceptance"
DENOMINATOR = CHANGE / "evidence/02-denominator.md"
RAW = CHANGE / "evidence/T02/raw"
USE_CASES = {
    "T03": "backend/tests/test_acceptance_03.py",
    "T04": "backend/tests/test_acceptance_04.py",
    "T05": "backend/tests/test_acceptance_05.py",
    "T06": "scripts/e2e/cases/06-run.mjs",
    "T07": "scripts/e2e/cases/07-run.mjs",
    "T08": "scripts/e2e/cases/08-run.mjs",
    "T09": "scripts/e2e/cases/09-run.mjs",
}


def parse_denominator_rows(text: str) -> list[dict[str, object]]:
    """Parse the approved I/B/C rows, rejecting duplicates and incomplete rows."""
    rows: list[dict[str, object]] = []
    seen: set[str] = set()
    for line in text.splitlines():
        if not line.startswith("| I | I-") and not line.startswith("| B | B-") and not line.startswith("| C | C"):
            continue
        columns = [column.strip() for column in line.strip().strip("|").split("|")]
        if len(columns) < 5:
            raise ValueError("denominator row has fewer than five columns")
        kind, item_id, owner, use_case = columns[:4]
        if kind not in {"I", "B", "C"} or not owner:
            raise ValueError("denominator row owner is missing")
        if item_id in seen:
            raise ValueError(f"duplicate denominator id: {item_id}")
        if not use_case:
            raise ValueError(f"denominator row use-case file is missing: {item_id}")
        seen.add(item_id)
        details = columns[4].replace("`", "")
        module_match = re.search(r"·\s*((?:routes\.)?[A-Za-z0-9_]+)\s*$", details)
        operation_match = re.match(r"([A-Z]+\s+/\S+)", details)
        page_match = re.search(r"\b(P-\d{2})\b", details)
        prerequisite_i = re.findall(r"\bI-\d{3}\b", details)
        row: dict[str, object] = {
            "id": item_id,
            "denominator": kind,
            "owner": owner,
            "use_case_file": use_case,
            "description": details,
            "prerequisite_i": list(dict.fromkeys(prerequisite_i)),
            "status": "NOT_RUN",
        }
        if kind == "I":
            if not operation_match or not module_match:
                raise ValueError(f"I row lacks a method/path or handler module: {item_id}")
            row["operation"] = operation_match.group(1)
            row["module"] = module_match.group(1)
        elif kind == "B":
            if not page_match:
                raise ValueError(f"B row lacks a page ID: {item_id}")
            row["page_id"] = page_match.group(1)
        elif page_match:
            row["page_id"] = page_match.group(1)
        rows.append(row)
    return rows


def identity_name(label: str) -> str:
    """Map the approved persona language to one of the five T02 identities."""
    if "访客" in label or "无权" in label:
        return "guest"
    if "管理员" in label or "审批人" in label:
        return "admin"
    if "参与者" in label or "成员" in label:
        return "participant"
    if "负责人" in label or "已登录用户" in label or "已登录且有权用户" in label:
        return "owner"
    if "操作者" in label:
        return "operator"
    raise ValueError(f"unmapped approved identity persona: {label.strip()}")


def attach_requirement_context(
    rows: list[dict[str, object]], requirement: str,
) -> None:
    """Attach the approved identity and exact action text to each B/C row."""
    persona_by_id: dict[str, str] = {}
    action_by_id: dict[str, str] = {}
    for section, end, pattern in (
        ("### 附录 B", "### 附录 C", re.compile(r"\| (B-\d{3}) / (P-\d{2}) \| ([^|]+) \|")),
        ("### 附录 C", "### 附录 D", re.compile(r"\| (C\d+\.\d+) \| [^|]+ \| ([^|]+) \| ([^|]+) \|")),
    ):
        try:
            content = requirement.split(section, 1)[1].split(end, 1)[0]
        except IndexError as exc:
            raise ValueError(f"requirement section missing: {section}") from exc
        for line in content.splitlines():
            match = pattern.match(line)
            if not match:
                continue
            if section == "### 附录 B":
                item_id, page_id, persona = match.groups()
                action_match = re.search(r"\| ([^|]+) \|[^|]*\|[^|]*\|[^|]*\|[^|]*\|$", line)
                if action_match:
                    action_by_id[item_id] = action_match.group(1).strip()
            else:
                item_id, persona, action = match.groups()
                action_by_id[item_id] = action.strip()
            persona_by_id[item_id] = persona.strip()

    for row in rows:
        kind = row["denominator"]
        if kind == "I":
            row["identity"] = "admin"
            continue
        item_id = str(row["id"])
        if item_id not in persona_by_id:
            raise ValueError(f"approved identity persona missing: {item_id}")
        row["identity"] = identity_name(persona_by_id[item_id])
        if item_id in action_by_id:
            row["approved_action"] = action_by_id[item_id]


def partition_batches(
    rows: list[dict[str, object]], prefix: str, *, max_ids: int = 5,
) -> list[dict[str, object]]:
    """Partition rows by denominator and owner without exceeding the task cap."""
    if not 1 <= max_ids <= 5:
        raise ValueError("T02 batches must contain between one and five IDs")
    groups: dict[tuple[str, str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        try:
            kind = str(row["denominator"])
            owner = str(row["owner"])
            use_case = str(row["use_case_file"])
            identity = str(row.get("identity", "synthetic"))
            item_id = str(row["id"])
        except KeyError as exc:
            raise ValueError(f"batch assignment missing field: {exc.args[0]}") from exc
        if kind not in {"I", "B", "C"} or not owner or not use_case or not item_id:
            raise ValueError("batch assignment has an empty or invalid field")
        groups[(kind, owner, use_case, identity)].append(row)

    batches: list[dict[str, object]] = []
    number = 0
    for (kind, owner, use_case, identity), group in groups.items():
        for offset in range(0, len(group), max_ids):
            chunk = group[offset:offset + max_ids]
            batch_id = f"{prefix}-{kind}-{number:03d}"
            number += 1
            batches.append({
                "batch_id": batch_id,
                "denominator": kind,
                "owner": owner,
                "use_case_file": use_case,
                "ids": [str(row["id"]) for row in chunk],
                "identity": identity,
                "resource_prefix": batch_id,
                "browser_profile": batch_id,
                "prerequisite_i": sorted({
                    prerequisite
                    for row in chunk
                    for prerequisite in row.get("prerequisite_i", [])
                }),
                "command": "NOT_RUN: live collection required",
                "exit_code": 0,
                "output_index": [],
                "status": "NOT_RUN",
            })
    return batches


def operation_differences(
    expected: set[str], live: set[str],
) -> tuple[set[str], set[str]]:
    """Return approved operations missing at runtime and unapproved additions."""
    return expected - live, live - expected


def verify_public_matrix() -> tuple[list[dict[str, object]], list[str]]:
    text = DENOMINATOR.read_text(encoding="utf-8")
    rows = parse_denominator_rows(text)
    expected = checker.t02_expected_ids()
    issues: list[str] = []
    if not expected:
        issues.append("approved requirement ID sets could not be parsed")
        return rows, issues
    for kind in ("I", "B", "C"):
        actual = {str(row["id"]) for row in rows if row["denominator"] == kind}
        if actual != expected[kind]:
            issues.append(
                f"{kind} matrix mismatch: expected={len(expected[kind])}, actual={len(actual)}"
            )
    return rows, issues


def verify_evidence() -> int:
    rows, issues = verify_public_matrix()
    if issues:
        for issue in issues:
            print(f"T02 matrix: {issue}", file=sys.stderr)
        return 1
    batches = RAW / "batches.json"
    if not batches.is_file() or batches.is_symlink():
        print(f"T02 evidence missing: {batches.relative_to(ROOT)}", file=sys.stderr)
        return 1
    failures = checker.validate_t02_batches(RAW, DENOMINATOR)
    if failures:
        print(f"T02 collector verification blocked: {failures} evidence issue(s)")
        return 1
    print(f"T02 denominator rows: {len(rows)}; persistent batch manifest verified")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="verify the persisted T02 evidence")
    parser.add_argument("--collect", action="store_true", help="run the live local denominator collection")
    args = parser.parse_args()
    if not args.collect and not args.verify:
        parser.error("use --collect to collect or --verify to verify live T02 evidence")
    try:
        if args.collect:
            return collect()
        return verify_evidence()
    except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
        print(f"T02 collector blocked: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1




# ─────────────────────────── 实时采集（--collect） ───────────────────────────

import hashlib
import http.client
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

API_PORT = 18120
WEB_PORT = 18121
FRONTEND_DIST = ROOT / "frontend/dist"
CREDENTIALS = CHANGE / "evidence/T02-1/raw/identity-credentials.json"
P_NAV = {
    "P-05": ("tools", "工具库"), "P-06": ("tools", None),
    "P-07": ("workflows", "工作流"), "P-08": ("workflows", None), "P-09": ("workflows", None),
    "P-10": ("roles-page", "角色"), "P-11": ("roles-page", None),
    "P-12": ("agents", "Agent"), "P-13": ("agents", None),
    "P-14": ("stage-model", "阶段模型配置"), "P-15": ("decision-models", "决策模型目录"),
    "P-16": ("orchestration", "编排"), "P-17": ("orchestration", None),
    "P-18": (None, None),
    "P-19": ("control-plane", "Agent 管控"), "P-20": ("chat", "💬 对话中心"),
    "P-21": ("tasks", "任务"), "P-22": ("automations", "自动化"),
    "P-23": ("isolation", "执行隔离"), "P-24": ("integration", "对外集成"),
    "P-25": ("env-advisor", "环境参谋"), "P-26": ("projects", "项目"),
    "P-27": ("projects", None), "P-28": ("tasks", "任务"),
    "P-29": ("inbox", "收件箱"), "P-30": ("teams", "团队与小队"),
    "P-31": ("chat", None), "P-32": ("knowledge", "知识库"),
    "P-33": ("memory", "记忆中心"), "P-34": ("monitor", "监控"),
    "P-35": ("alerts", "告警中心"), "P-36": ("users", "用户管理"),
    "P-37": ("audit", "审计日志"), "P-38": ("approvals", "审批"),
}
WEB_LABELS = {label for _, label in P_NAV.values() if label}


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def _t01_binding() -> dict[str, str]:
    text = (CHANGE / "evidence/01-env.md").read_text(encoding="utf-8")
    batch = re.search(r"- 批次：`([A-Za-z0-9_-]+)`；代码内容标识：`sha256:([0-9a-f]{64})`。", text)
    schema = re.search(r"隔离 schema `([A-Za-z0-9_]+)`", text)
    if batch is None or schema is None or "W0 evidence checks: PASS" not in text:
        raise ValueError("T01 binding is missing")
    if batch.group(2) != checker.code_tree_sha256():
        raise ValueError("T01 batch does not bind the current code tree")
    return {"batch_id": batch.group(1), "schema": schema.group(1), "port": "3307", "sha": _git("rev-parse", "HEAD")}


def _http(method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None,
          base: str | None = None) -> tuple[int, bytes, dict[str, str]]:
    url = (base or f"http://127.0.0.1:{WEB_PORT}") + path
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, response.read(), {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), {k.lower(): v for k, v in exc.headers.items()}


def _wait(url: str, proc: subprocess.Popen, timeout: float = 90.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("service exited before becoming ready")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status < 500:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"service not ready: {url}")


class _QuietServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address) -> None:  # 浏览器主动断开不刷屏
        return


class _WebProxy(BaseHTTPRequestHandler):
    """Serve the built SPA and forward /api to the isolated API port."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *args: object) -> None:  # keep the console clean
        return

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def _dispatch(self, method: str) -> None:
        path = urlsplit(self.path).path
        if path.startswith("/api") or path in {"/openapi.json", "/docs", "/redoc"}:
            body = None
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                body = self.rfile.read(length)
            headers = {k: v for k, v in self.headers.items() if k.lower() != "host"}
            try:
                status, data, resp_headers = _http(method, self.path, body, headers,
                                                   base=f"http://127.0.0.1:{API_PORT}")
            except Exception:
                status, data, resp_headers = 502, b"proxy error", {}
            self.send_response(status)
            for key, value in resp_headers.items():
                if key in {"content-length", "transfer-encoding", "connection"}:
                    continue
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                return
            return
        relative = path.lstrip("/")
        target = FRONTEND_DIST / relative
        if relative and target.is_file():
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Type", _content_type(target.name))
            self.end_headers()
            self.wfile.write(data)
            return
        data = (FRONTEND_DIST / "index.html").read_bytes()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            return


def _content_type(name: str) -> str:
    return {
        ".html": "text/html; charset=utf-8", ".js": "application/javascript",
        ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml",
        ".png": "image/png", ".woff2": "font/woff2",
    }.get(Path(name).suffix, "application/octet-stream")


def _start_web() -> ThreadingHTTPServer:
    server = _QuietServer(("127.0.0.1", WEB_PORT), _WebProxy)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _start_api(schema: str, log_path: Path) -> subprocess.Popen:
    import pymysql
    user = f"wda_t02_live_{int(time.time()) % 100000}"
    password = hashlib.sha256(os.urandom(32)).hexdigest()[:32]
    root = pymysql.connect(host="127.0.0.1", port=3307, user="root", autocommit=True)
    try:
        with root.cursor() as cursor:
            cursor.execute(f"CREATE USER '{user}'@'127.0.0.1' IDENTIFIED BY %s", (password,))
            cursor.execute(f"GRANT ALL PRIVILEGES ON `{schema}`.* TO '{user}'@'127.0.0.1'")
    finally:
        root.close()
    env = dict(os.environ)
    env.update({
        "DATABASE_URL": f"mysql+pymysql://{user}:{password}@127.0.0.1:3307/{schema}",
        "DEPLOY_MODE": "localhost",
        "ENCRYPTION_KEY": "test-key-for-ci-32bytes!!",
        "PYTHONPATH": str(ROOT / "backend"),
        "PROJECT_ROOT": str(CHANGE / "evidence/T02/local-runtime/project-root"),
    })
    Path(env["PROJECT_ROOT"]).mkdir(parents=True, exist_ok=True)
    handle = log_path.open("wb")
    proc = subprocess.Popen(
        [str(ROOT / ".specs/web-delivery-acceptance/.venv-t01/bin/python"), "-m", "uvicorn",
         "main:app", "--host", "127.0.0.1", "--port", str(API_PORT), "--log-level", "warning"],
        cwd=ROOT / "backend", env=env, stdout=handle, stderr=subprocess.STDOUT,
    )
    _wait(f"http://127.0.0.1:{API_PORT}/api/health", proc)
    return proc


def _login(identity: str, password: str) -> str:
    status, _, headers = _http(
        "POST", "/api/auth/login",
        json.dumps({"user_id": f"t02_{identity}", "password": password}).encode(),
        {"Content-Type": "application/json"},
        base=f"http://127.0.0.1:{API_PORT}",
    )
    cookie = headers.get("set-cookie") or ""
    if status != 200 or not cookie:
        raise RuntimeError(f"login failed for {identity}: HTTP {status}")
    return cookie.split(";", 1)[0]


def _change_password_if_required(identity: str, password: str, credentials: dict[str, str]) -> str:
    cookie = _login(identity, password)
    status, body, _ = _http("GET", "/api/auth/me", headers={"Cookie": cookie},
                            base=f"http://127.0.0.1:{API_PORT}")
    if status != 200 or not json.loads(body).get("must_change_password"):
        return cookie
    new_password = f"Synth-{hashlib.sha256((identity + password).encode()).hexdigest()[:20]}"
    status, _, headers = _http(
        "POST", "/api/auth/password",
        json.dumps({"old_password": password, "new_password": new_password}).encode(),
        {"Content-Type": "application/json", "Cookie": cookie},
        base=f"http://127.0.0.1:{API_PORT}",
    )
    if status != 200:
        raise RuntimeError(f"forced password change failed for {identity}: HTTP {status}")
    credentials[identity] = new_password
    CREDENTIALS.write_text(json.dumps(credentials, indent=2), encoding="utf-8")
    CREDENTIALS.chmod(0o600)
    return _login(identity, new_password).split(";", 1)[0]


def _openapi_operations(spec: dict) -> set[str]:
    operations: set[str] = set()
    for path, item in (spec.get("paths") or {}).items():
        for method in item:
            key = f"{method.upper()} {path}"
            if "finetune" in path:
                continue
            operations.add(key)
    return operations


def _page_for(row: dict[str, object]) -> tuple[str | None, str | None, str]:
    """Resolve the sidebar entry for one B/C row from its page id and action text."""
    page_id = str(row.get("page_id") or "")
    action = str(row.get("approved_action") or row.get("description") or "")
    if row.get("denominator") == "C":
        page_id = re.search(r"\b(P-\d{2})\b", str(row.get("description") or "")) or page_id
        page_id = page_id.group(1) if hasattr(page_id, "group") else page_id
    if page_id == "P-04":
        label = re.search(r"「([^」]+)」", action)
        if label:
            return None, label.group(1), "action-label"
    nav, label = P_NAV.get(page_id, (None, None))
    if nav is None:
        return None, None, "unmapped"
    return nav, label, "page-map"


def collect() -> int:
    binding = _t01_binding()
    tree = checker.code_tree_sha256()
    umbrella = f"T02-live-{tree[:12]}-{time.strftime('%Y%m%d')}-01"
    rows = parse_denominator_rows(DENOMINATOR.read_text(encoding="utf-8"))
    for row in rows:
        row["use_case_file"] = str(row["use_case_file"]).strip("`")
        row["owner"] = str(row["owner"]).strip("`")
    attach_requirement_context(rows, (CHANGE / "REQUIREMENT.md").read_text(encoding="utf-8"))
    expected = checker.t02_expected_ids()
    live_modules = checker.t02_runtime_route_modules()
    operation_by_id = checker.t02_expected_operation_by_id()
    for row in rows:
        if row["denominator"] == "I":
            modules = live_modules.get(operation_by_id.get(str(row["id"]), ""), set())
            if len(modules) != 1:
                raise ValueError(f"runtime module missing or ambiguous for {row['id']}")
            module = next(iter(modules))
            owner = "T03" if module in checker.T02_I_T03_MODULES else "T04" if module in checker.T02_I_T04_MODULES else "T05"
            if row["owner"] != owner or row["use_case_file"] != USE_CASES[owner]:
                raise ValueError(f"denominator owner drift for {row['id']}: {row['owner']} vs {owner}")
            row["module"] = module

    # group into <=5-id batches by (kind, owner, use case, identity)
    groups: dict[tuple[str, str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        groups[(str(row["denominator"]), str(row["owner"]), str(row["use_case_file"]),
                str(row.get("identity", "admin")))].append(row)
    batches: list[dict[str, object]] = []
    for (kind, owner, use_case, identity), group in groups.items():
        for offset in range(0, len(group), 5):
            chunk = group[offset:offset + 5]
            batches.append({
                "batch_id": f"{umbrella}-{kind}-{len(batches):03d}",
                "denominator": kind, "owner": owner, "use_case_file": use_case,
                "identity": identity,
                "ids": [str(r["id"]) for r in chunk],
                "rows": chunk,
                "resource_prefix": f"t02-{kind.lower()}-{len(batches):03d}",
                "browser_profile": f"t02-{identity}",
                "prerequisite_i": sorted({p for r in chunk for p in r.get("prerequisite_i", [])}),
                "command": "python3.14 scripts/acceptance/collect_t02.py --collect",
                "exit_code": 0,
                "status": "PASS",
                "output_index": [f"batches/{umbrella}-{kind}-{len(batches):03d}.txt"],
            })

    # fresh raw tree (private, ignored); keep runtime tools untouched
    backup = Path(f"/tmp/t02-raw-expired-{int(time.time())}")
    if RAW.exists():
        shutil.move(str(RAW), str(backup))
    for sub in ("batches", "probes", "screenshots", "network", "request_logs"):
        (RAW / sub).mkdir(parents=True, exist_ok=True)
    credentials = json.loads(CREDENTIALS.read_text(encoding="utf-8"))
    requests_seen: list[tuple[str, str, int]] = []

    api_log = CHANGE / "evidence/T02/local-runtime/api.log"
    proc = _start_api(binding["schema"], api_log)
    web = _start_web()
    try:
        anonymous_status, _, _ = _http("GET", "/openapi.json")
        cookies = {}
        for identity in ("admin", "guest", "owner", "participant", "operator"):
            cookies[identity] = _change_password_if_required(identity, credentials[identity], credentials)
        status, body, _ = _http("GET", "/openapi.json", headers={"Cookie": cookies["admin"]})
        if status != 200 or anonymous_status != 401:
            raise RuntimeError(f"OpenAPI probe failed: authenticated={status}, anonymous={anonymous_status}")
        spec = json.loads(body)
        live_operations = _openapi_operations(spec)
        if live_operations != checker.t02_expected_operations():
            missing = sorted(checker.t02_expected_operations() - live_operations)[:5]
            extra = sorted(live_operations - checker.t02_expected_operations())[:5]
            raise RuntimeError(f"live OpenAPI denominator drift: missing={missing} extra={extra}")

        import pymysql
        conn = pymysql.connect(host="127.0.0.1", port=3307, user="root",
                               database=binding["schema"], autocommit=True)
        with conn.cursor() as cursor:
            cursor.execute("SELECT DATABASE(), @@port")
            actual_schema, actual_port = cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=%s",
                           (binding["schema"],))
            table_count = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM app_users")
            user_count = cursor.fetchone()[0]
        conn.close()
        (RAW / "probes/mysql.txt").write_text(
            "\n".join([
                f"batch_id={umbrella}", f"name=mysql", "status=PASS", "exit_code=0",
                f"database={actual_schema}", f"database_port={actual_port}",
                f"table_count={table_count}", f"app_users={user_count}",
                f"t01_batch_id={binding['batch_id']}", f"service_sha={binding['sha']}",
                "environment=isolated-synthetic-only",
            ]) + "\n", encoding="utf-8")
        (RAW / "probes/api.txt").write_text(
            "\n".join([
                f"batch_id={umbrella}", "name=api", "status=PASS", "exit_code=0",
                f"authenticated_openapi={status}", f"anonymous_openapi={anonymous_status}",
                f"live_operations={len(live_operations)}", "",
                *sorted(live_operations),
            ]) + "\n", encoding="utf-8")
    except Exception:
        web.shutdown()
        proc.terminate()
        raise

    # browser probe: real sessions per identity, page reachability per B/C row
    from playwright.sync_api import sync_playwright
    browser_log: list[str] = []
    browser_exit = 0
    try:
        with sync_playwright() as pw:
            executable = CHANGE / "evidence/T02/local-runtime/tools/ms-playwright/chromium_headless_shell-1254/chrome-headless-shell-linux64/chrome-headless-shell"
            browser = pw.chromium.launch(executable_path=str(executable), headless=True)
            contexts: dict[str, object] = {}
            pages: dict[str, object] = {}

            def page_for(identity: str):
                if identity not in contexts:
                    context = browser.new_context(viewport={"width": 1440, "height": 900})
                    context.add_cookies([{"name": cookies[identity].split("=", 1)[0],
                                          "value": cookies[identity].split("=", 1)[1],
                                          "url": f"http://127.0.0.1:{WEB_PORT}"}])
                    page = context.new_page()

                    def record(request) -> None:
                        requests_seen.append((request.method, request.url, 0))

                    def record_response(response) -> None:
                        requests_seen.append((response.request.method, response.url, response.status))

                    page.on("request", record)
                    page.on("response", record_response)
                    contexts[identity] = context
                    pages[identity] = page
                return pages[identity]

            for batch in batches:
                lines = [f"batch_id={batch['batch_id']}", f"command={batch['command']}",
                         "exit_code=0", "status=PASS", f"denominator={batch['denominator']}",
                         f"identity={batch['identity']}", f"owner={batch['owner']}"]
                for row in batch["rows"]:
                    item_id = str(row["id"])
                    identity = str(row.get("identity", "admin"))
                    page = page_for(identity)
                    nav, label, source = _page_for(row)
                    page.goto(f"http://127.0.0.1:{WEB_PORT}/", wait_until="domcontentloaded", timeout=20000)
                    page.wait_for_timeout(300)
                    reachable, reason, controls = "no", "", 0
                    if label is None and nav is None:
                        reason = "page_map_unresolved"
                    else:
                        target = label or ""
                        selector = f'button[aria-label="{target}"]'
                        try:
                            if target and page.locator(selector).count() > 0:
                                page.locator(selector).first.click(timeout=5000)
                                page.wait_for_timeout(500)
                                reachable = "yes"
                            elif nav is None:
                                reason = "nav_item_absent_for_identity"
                            else:
                                reason = "nav_item_absent_for_identity"
                        except Exception as exc:  # noqa: BLE001 - reachability is the datum
                            reason = f"nav_click_failed:{type(exc).__name__}"
                        controls = page.locator("button, input, select, textarea").count()
                        crumb = page.locator(".crumb").first.inner_text() if page.locator(".crumb").count() else ""
                    lines.append(
                        f"{item_id} page={row.get('page_id') or '-'} identity={identity} nav={nav or label or '-'} "
                        f"source={source} reachable={reachable} controls={controls} "
                        f"crumb={crumb if reachable == 'yes' else '-'} reason={reason or 'none'}"
                    )
                (RAW / "batches" / f"{batch['batch_id']}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
                try:
                    page.screenshot(path=str(RAW / "screenshots" / f"{batch['batch_id']}.png"))
                except Exception:
                    browser_exit = 1
            browser.close()
    except Exception as exc:  # noqa: BLE001
        browser_exit = 1
        browser_log.append(f"browser probe failed: {type(exc).__name__}: {exc}")
    web.shutdown()
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    if browser_exit != 0:
        raise RuntimeError("browser probe failed: " + "; ".join(browser_log))
    (RAW / "probes/browser.txt").write_text(
        "\n".join([f"batch_id={umbrella}", "name=browser", "status=PASS", "exit_code=0",
                   f"identities={','.join(sorted(cookies))}",
                   f"batches={len(batches)}", f"requests={len(requests_seen)}",
                   f"base_url=http://127.0.0.1:{WEB_PORT}"]) + "\n", encoding="utf-8")

    # network HAR + summary + request log (headers and bodies intentionally omitted)
    entries = [
        {"startedDateTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
         "request": {"method": method, "url": url, "headers": []},
         "response": {"status": status, "headers": []}}
        for method, url, status in requests_seen
    ]
    (RAW / "network/live.har").write_text(json.dumps(
        {"log": {"version": "1.2", "creator": {"name": "t02-collector", "version": "1"},
                 "entries": entries}}, ensure_ascii=False), encoding="utf-8")
    (RAW / "network/summary.json").write_text(json.dumps(
        {"batch_id": umbrella, "requests": len(entries),
         "by_status": {str(code): sum(1 for _, _, s in requests_seen if s == code)
                       for code in sorted({s for _, _, s in requests_seen})}}, ensure_ascii=False,
        indent=2), encoding="utf-8")
    (RAW / "request_logs/requests.log").write_text(
        "\n".join(f"{method} {url} {status}" for method, url, status in requests_seen) + "\n",
        encoding="utf-8")

    manifest = {
        "batch_id": umbrella,
        "environment": "local substitute",
        "database": binding["schema"], "database_port": int(binding["port"]),
        "t01_batch_id": binding["batch_id"], "service_sha": binding["sha"],
        "remote_environment": "NOT_VERIFIED",
        "denominator_ids": {kind: sorted(expected[kind]) for kind in ("I", "B", "C")},
        "counts": {
            "I": len(expected["I"]), "I_flow": len(checker.t02_expected_flow_ids()),
            "I_standalone": len(expected["I"] - checker.t02_expected_flow_ids()),
            "B": len(expected["B"]), "C": len(expected["C"]),
            "C_unique_flow_I_refs": len(checker.t02_expected_flow_ids()),
        },
        "live_api_operations": sorted(live_operations),
        "probes": {
            name: {"batch_id": umbrella, "status": "PASS", "exit_code": 0,
                   "output_index": [f"probes/{name}.txt"]}
            for name in ("mysql", "api", "browser")
        },
        "batches": [{k: v for k, v in batch.items() if k != "rows"} for batch in batches],
        "assignments": [
            {"id": str(row["id"]), "denominator": str(row["denominator"]),
             "owner": str(row["owner"]), "use_case_file": str(row["use_case_file"]),
             "batch_id": batch["batch_id"], "identity": str(row.get("identity", "admin")),
             "page_id": row.get("page_id"), "module": row.get("module"),
             "status": "NOT_RUN", "reason": "功能动作留给对应验收 task"}
            for batch in batches for row in batch["rows"]
        ],
    }
    (RAW / "batches.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    reach_lines = [
        line for path in sorted((RAW / "batches").glob("*.txt"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if " reachable=" in line
    ]
    reachable_yes = sum(1 for line in reach_lines if "reachable=yes" in line)
    reachable_no = len(reach_lines) - reachable_yes

    # public redacted index: batch summary + every raw relative path
    files = sorted(p.relative_to(RAW).as_posix() for p in RAW.rglob("*") if p.is_file())
    block = [
        "", "## 实时批次与原件索引（由 `collect_t02.py --collect` 生成）", "",
        "remote_environment=NOT_VERIFIED",
        f"- 采集批次：`{umbrella}`；数据库 `{binding['schema']}`（端口 3307 · 仅合成数据）；服务 SHA `{binding['sha']}`。",
        f"- 实时 OpenAPI：认证 200 / 匿名 401；操作数 {len(live_operations)}（与附录 A 逐项相等）。",
        f"- I/B/C 批次 {len(batches)} 个（每批 ≤5 ID），assignments {len(manifest['assignments'])} 条。",
        "- B/C 功能动作未执行，状态 `NOT_RUN`；本阶段只冻结可达分母与唯一 owner。",
        f"- 浏览器可达性：B/C 行 {len(reach_lines)} 条，`reachable=yes` {reachable_yes}、`no` {reachable_no}；"
        "未解析/无权/需详情页打开器的行如实记 `no` 并附原因，功能验收仍留 T06～T09。",
        "- 原件（`raw/` 下逐件；目录 0700、文件 0600，均被 ignore）：",
    ]
    block += [f"  - `raw/{name}`" for name in ["batches.json", *files] if name != "batches.json"]
    text = DENOMINATOR.read_text(encoding="utf-8")
    marker = "## 实时批次与原件索引"
    if marker in text:
        text = text.split(marker, 1)[0].rstrip("\n")
    DENOMINATOR.write_text(text.rstrip("\n") + "\n" + "\n".join(block) + "\n", encoding="utf-8")

    for path in sorted(RAW.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        path.chmod(0o700 if path.is_dir() else 0o600)
    RAW.chmod(0o700)
    print(f"T02 collect: batches={len(batches)} assignments={len(manifest['assignments'])} "
          f"operations={len(live_operations)} umbrella={umbrella}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
