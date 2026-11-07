#!/usr/bin/env python3
"""Create isolated synthetic users and verify real local authentication paths."""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CHANGE = ROOT / ".specs/web-delivery-acceptance"
EVIDENCE = CHANGE / "evidence/02-1-auth.md"
RAW = CHANGE / "evidence/T02-1/raw"
sys.path.insert(0, str(ROOT / "backend"))
IDENTITIES = (
    ("admin", "admin", True),
    ("guest", "user", False),
    ("owner", "user", False),
    ("participant", "user", False),
    ("operator", "user", False),
)


def isolated_schema() -> str:
    text = (CHANGE / "evidence/01-env.md").read_text(encoding="utf-8")
    match = re.search(r"新建 schema `([A-Za-z0-9_]+)`（`127\.0\.0\.1:3307`）", text)
    if not match:
        raise RuntimeError("T01 index does not identify a verified local schema")
    return match.group(1)


def validate_role(identity: str, role: str, permissions: list[str], expected_admin: bool) -> bool:
    if identity == "admin":
        return role == "admin" and set(permissions) >= {"project:read", "user:manage"}
    return role == "user" and not permissions and not expected_admin


def secure_raw_permissions(raw_root: Path) -> None:
    """Keep all task-private evidence at the declared directory/file modes."""
    if not raw_root.exists():
        return
    for path in sorted(raw_root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        if path.is_symlink():
            raise RuntimeError("task-private evidence must not contain symlinks")
        path.chmod(0o700 if path.is_dir() else 0o600)
    raw_root.chmod(0o700)


def _request(url: str, *, data: bytes | None = None, cookie: str | None = None) -> tuple[int, bytes, str | None]:
    headers = {"Content-Type": "application/json"} if data is not None else {}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        response = urllib.request.urlopen(req, timeout=8)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), None
    return response.status, response.read(), response.headers.get("Set-Cookie")


def _wait_port(port: int, server_thread: threading.Thread) -> None:
    for _ in range(80):
        if not server_thread.is_alive():
            raise RuntimeError("local uvicorn server stopped before becoming ready")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("local uvicorn server did not become ready")


def _worker(schema: str, users: list[dict], passwords: dict[str, str], service_password: str) -> None:
    os.environ["DATABASE_URL"] = f"mysql+pymysql://wda_t02_auth:{service_password}@127.0.0.1:3307/{schema}"
    os.environ["DEPLOY_MODE"] = "localhost"
    os.environ["PROJECT_ROOT"] = str(RAW / "project")
    (RAW / "project").mkdir(parents=True, exist_ok=True, mode=0o700)
    for path in (RAW, RAW / "project"):
        path.chmod(0o700)

    from database import init_db
    from services.user_store import replace_all

    init_db()
    replace_all(users)

    import uvicorn
    from main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=18107, log_level="error", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=lambda: asyncio.run(server.serve()), daemon=True)
    thread.start()
    try:
        _wait_port(18107, thread)
        base = "http://127.0.0.1:18107"
        results = []
        for identity, role, expected_admin in IDENTITIES:
            status, _, set_cookie = _request(
                f"{base}/api/auth/login",
                data=json.dumps({"user_id": f"t02_{identity}", "password": passwords[identity]}).encode(),
            )
            if status != 200 or not set_cookie:
                raise RuntimeError(f"{identity} login failed with HTTP {status}")
            cookie = set_cookie.split(";", 1)[0]
            me_status, me_body, _ = _request(f"{base}/api/auth/me", cookie=cookie)
            if me_status != 200:
                raise RuntimeError(f"{identity} /me failed with HTTP {me_status}")
            user = json.loads(me_body)["user"]
            permissions = json.loads(me_body)["role_permissions"]
            if user.get("id") != f"t02_{identity}" or not validate_role(identity, user.get("role"), permissions, expected_admin):
                raise RuntimeError(f"{identity} role or permissions mismatch")
            results.append({
                "identity": identity, "login_http": status, "me_http": me_status,
                "role": user.get("role"), "permissions": permissions,
                "must_change_password": bool(json.loads(me_body).get("must_change_password")),
            })

        anonymous_status, _, _ = _request(f"{base}/openapi.json")
        auth_status, openapi_body, _ = _request(f"{base}/openapi.json", cookie=cookie)
        if anonymous_status != 401 or auth_status != 200:
            raise RuntimeError(f"OpenAPI status mismatch: authenticated={auth_status}, anonymous={anonymous_status}")
        json.loads(openapi_body)
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        RAW.mkdir(parents=True, exist_ok=True, mode=0o700)
        (RAW / "auth-results.json").write_text(json.dumps({"batch": "T02-1-local-auth-20261107", "results": results,
            "openapi_authenticated": auth_status, "openapi_anonymous": anonymous_status, "service_sha": sha}, indent=2), encoding="utf-8")
        (RAW / "auth-results.json").chmod(0o600)
        (RAW / "identity-credentials.json").write_text(json.dumps(passwords, indent=2), encoding="utf-8")
        (RAW / "identity-credentials.json").chmod(0o600)
        lines = [
            "# T02-1 本地合成身份与认证 OpenAPI",
            "",
            "- 批次：`T02-1-local-auth-20261107`；环境：T01 已核本机隔离 MySQL schema。",
            f"- 服务：同 checkout SHA `{sha}`；地址仅监听 `127.0.0.1:18107`；`DEPLOY_MODE=localhost`。",
            "- 原件：`raw/auth-results.json` 与 `raw/project/audit.jsonl`（目录 0700、文件 0600）；五身份口令仅在 `raw/identity-credentials.json`（0600）供后续本地批次受限使用，cookie/token 不持久化。",
            "- 五类身份通过真实 HTTP 登录与 `/api/auth/me`：",
            "",
            "| 类别 | 登录 | `/me` | 有效角色 | 权限 | 必须改密 |",
            "|---|---:|---:|---|---|---|",
        ]
        for row in results:
            lines.append(f"| {row['identity']} | {row['login_http']} | {row['me_http']} | {row['role']} | {', '.join(row['permissions']) or '无'} | {str(row['must_change_password']).lower()} |")
        lines.extend(["", f"- `/openapi.json`：认证 HTTP {auth_status}（JSON 可解析）；匿名 HTTP {anonymous_status}。",
                      "- 权限、会话和响应体核验通过；登记远端与 `./logs` 仍为 `NOT_VERIFIED`。", ""])
        EVIDENCE.write_text("\n".join(lines), encoding="utf-8")
        EVIDENCE.chmod(0o600)
        print("T02-1 auth probe: five synthetic identities login and /me PASS; authenticated OpenAPI 200; anonymous OpenAPI 401")
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def run() -> int:
    if len(sys.argv) != 2 or sys.argv[1] != "--verify":
        print("usage: bootstrap_local_auth.py --verify", file=sys.stderr)
        return 2
    schema = isolated_schema()
    if schema != "wda_t01_20261107_r2":
        raise RuntimeError("T01 schema differs from the verified isolated schema for this batch")

    import pymysql
    password = secrets.token_urlsafe(32)
    service_password = secrets.token_urlsafe(32)
    root = pymysql.connect(host="127.0.0.1", port=3307, user="root", database="mysql", autocommit=True)
    try:
        with root.cursor() as cursor:
            cursor.execute("CREATE USER 'wda_t02_auth'@'127.0.0.1' IDENTIFIED BY %s", (service_password,))
            cursor.execute(f"GRANT ALL PRIVILEGES ON `{schema}`.* TO 'wda_t02_auth'@'127.0.0.1'")
        generated = {identity: secrets.token_urlsafe(24) for identity, _, _ in IDENTITIES}
        from passwords import hash_password
        rows = [{"id": f"t02_{identity}", "name": f"Synthetic {identity}", "role": role,
                 "password_hash": hash_password(generated[identity]), "must_change_password": identity == "admin",
                 "project_ids": [], "custom_permissions": [], "active": True,
                 "created_at": "2026-11-07T00:00:00"}
                for identity, role, _ in IDENTITIES]
        _worker(schema, rows, generated, service_password)
        print("exit_code=0")
        return 0
    finally:
        try:
            with root.cursor() as cursor:
                cursor.execute("DROP USER IF EXISTS 'wda_t02_auth'@'127.0.0.1'")
        finally:
            root.close()
            secure_raw_permissions(RAW)


if __name__ == "__main__":
    raise SystemExit(run())
