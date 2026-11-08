#!/usr/bin/env python3
"""Create isolated synthetic users and verify real local authentication paths."""

from __future__ import annotations

import asyncio
from datetime import datetime
import hashlib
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
T01_RUNTIME_ASSET_DIRS = {"mysql-data", "mysql-dist", "mysql-log", "keyring"}
AUTH_BATCH_ID = f"T02-1-local-auth-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
T01_AUTHORIZATION_SOURCE_ID = "01a1b6d4-af3f-7162-af89-de9077307076"
T01_AUTHORIZATION_SOURCE_SHA256 = "07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40"


def code_tree_sha256() -> str:
    listing = subprocess.check_output(
        ["git", "ls-tree", "-r", "HEAD", "--", "backend", "frontend", "scripts", ".gitignore"],
        cwd=ROOT,
    )
    return hashlib.sha256(listing).hexdigest()


def isolated_schema() -> str:
    return current_t01_batch()["schema"]


def current_t01_batch(index_path: Path | None = None, manifest_path: Path | None = None,
                      current_sha: str | None = None) -> dict[str, str]:
    """Resolve one W0 batch and verify its private originals before database access."""
    index_path = index_path or CHANGE / "evidence/01-env.md"
    manifest_path = manifest_path or CHANGE / "evidence/T01/local-runtime/originals.manifest.json"
    current_sha = current_sha or subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    text = index_path.read_text(encoding="utf-8")
    matches = re.findall(
        r"- 批次：`([A-Za-z0-9_-]+)`；代码内容标识：`sha256:([0-9a-f]{64})`。", text
    )
    schema_matches = re.findall(r"隔离 schema `([A-Za-z0-9_]+)`", text)
    source_matches = re.findall(
        r"授权来源：评论 `([0-9a-f-]{36})`；原文 SHA-256：`([0-9a-f]{64})`", text
    )
    if len(matches) != 1 or len(schema_matches) != 1 or len(source_matches) != 1:
        raise RuntimeError("T01 batch index is missing, ambiguous, or from a different checkout")
    batch_id, indexed_tree_sha256 = matches[0]
    schema = schema_matches[0]
    if indexed_tree_sha256 != code_tree_sha256():
        raise RuntimeError("T01 public index code content does not match this checkout")
    if (not batch_id.startswith(f"T01-w0-{indexed_tree_sha256[:12]}-")
            or source_matches[0] != (T01_AUTHORIZATION_SOURCE_ID, T01_AUTHORIZATION_SOURCE_SHA256)):
        raise RuntimeError("T01 authorization source or code content batch prefix is invalid")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise RuntimeError("T01 private manifest is invalid")
    if (manifest.get("batch_id") != batch_id or manifest.get("schema") != schema
            or manifest.get("port") != 3307 or manifest.get("sha") != current_sha
            or manifest.get("code_tree_sha256") != indexed_tree_sha256
            or "127.0.0.1:3307" not in manifest.get("authorization_basis", "")
            or "isolated schema" not in manifest.get("authorization_basis", "")
            or manifest.get("authorization_source_id") != T01_AUTHORIZATION_SOURCE_ID
            or manifest.get("authorization_source_sha256") != T01_AUTHORIZATION_SOURCE_SHA256
            or not isinstance(manifest.get("source"), str)
            or hashlib.sha256(manifest["source"].encode("utf-8")).hexdigest() != T01_AUTHORIZATION_SOURCE_SHA256
            or "W0 evidence checks: PASS" not in text):
        raise RuntimeError("T01 private manifest authorization or final HEAD binding is invalid")
    entries = manifest.get("originals")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("T01 private original manifest is missing or empty")
    base = CHANGE / "evidence/T01"
    roots = (base / "raw", base / "local-runtime")
    if any(root.is_symlink() or not root.is_dir() for root in roots):
        raise RuntimeError("T01 private original directories are missing or unsafe")
    listed: dict[str, tuple[int, str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise RuntimeError("T01 private original manifest is invalid")
        relative, size, digest = entry.get("path"), entry.get("bytes"), entry.get("sha256")
        if (not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts
                or relative in listed or not isinstance(size, int) or isinstance(size, bool)
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise RuntimeError("T01 private original manifest entry is invalid")
        listed[relative] = (size, digest)
    actual = {
        path.relative_to(base).as_posix(): path
        for root in roots
        for path in root.rglob("*")
        if not path.is_symlink()
        if path.is_file() and path != manifest_path
        and not (root == base / "local-runtime"
                 and path.relative_to(root).parts[0] in T01_RUNTIME_ASSET_DIRS)
    }
    if set(actual) != set(listed):
        raise RuntimeError("T01 private original set differs from its manifest")
    if any(path.is_symlink() for root in roots for path in root.rglob("*")):
        raise RuntimeError("T01 private originals must not contain symlinks")
    for relative, path in actual.items():
        data = path.read_bytes()
        if len(data) != listed[relative][0] or hashlib.sha256(data).hexdigest() != listed[relative][1]:
            raise RuntimeError("T01 private original hash does not match its manifest")
    return {"batch_id": batch_id, "schema": schema, "port": str(manifest["port"]), "sha": current_sha}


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


def _t02_originals(raw_root: Path) -> dict[str, Path]:
    if raw_root.is_symlink() or not raw_root.is_dir():
        raise RuntimeError("T02-1 private original directory is missing or unsafe")
    files: dict[str, Path] = {}
    for path in raw_root.rglob("*"):
        if path.is_symlink():
            raise RuntimeError("T02-1 private original path is unsafe")
        if path.is_file() and path != raw_root / "originals.manifest.json":
            files[path.relative_to(raw_root).as_posix()] = path
    if not {"auth-results.json", "identity-credentials.json"} <= files.keys():
        raise RuntimeError("T02-1 private original set is incomplete")
    return files


def write_t02_originals_manifest(raw_root: Path, t01_batch: str, service_sha: str,
                                 identity_batch: str) -> Path:
    """Seal the completed private W1a originals for T02 handoff."""
    secure_raw_permissions(raw_root)
    files = _t02_originals(raw_root)
    manifest = {
        "t01_batch_id": t01_batch,
        "execution_sha": service_sha,
        "service_sha": service_sha,
        "checkout_root": str(ROOT.resolve()),
        "identity_batch": identity_batch,
        "authorization_source_id": T01_AUTHORIZATION_SOURCE_ID,
        "authorization_source_sha256": T01_AUTHORIZATION_SOURCE_SHA256,
        "originals": [
            {"path": relative, "bytes": path.stat().st_size,
             "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for relative, path in sorted(files.items())
        ],
    }
    manifest_path = raw_root / "originals.manifest.json"
    if manifest_path.is_symlink():
        raise RuntimeError("T02-1 private manifest path is unsafe")
    with os.fdopen(os.open(manifest_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
                           0o600), "w", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    manifest_path.chmod(0o600)
    return manifest_path


def verify_t02_originals_manifest(raw_root: Path, t01_batch: str, service_sha: str,
                                  identity_batch: str) -> dict:
    """Reject stale, foreign, incomplete or changed W1a originals."""
    manifest_path = raw_root / "originals.manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise RuntimeError("T02-1 private manifest is missing or unsafe")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise RuntimeError("T02-1 private manifest is invalid")
    if (manifest.get("t01_batch_id") != t01_batch
            or manifest.get("identity_batch") != identity_batch
            or manifest.get("authorization_source_id") != T01_AUTHORIZATION_SOURCE_ID
            or manifest.get("authorization_source_sha256") != T01_AUTHORIZATION_SOURCE_SHA256):
        raise RuntimeError("T02-1 private manifest batch or source mismatch")
    if (manifest.get("execution_sha") != service_sha
            or manifest.get("service_sha") != service_sha
            or manifest.get("checkout_root") != str(ROOT.resolve())):
        raise RuntimeError("T02-1 private manifest SHA or checkout mismatch")
    entries = manifest.get("originals")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("T02-1 private original set is empty")
    listed: dict[str, tuple[int, str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise RuntimeError("T02-1 private original path entry is invalid")
        relative, size, digest = entry.get("path"), entry.get("bytes"), entry.get("sha256")
        if (not isinstance(relative, str) or not relative or "\\" in relative
                or Path(relative).is_absolute() or any(part in {"", ".", ".."} for part in relative.split("/"))
                or relative == "originals.manifest.json" or relative in listed
                or type(size) is not int or size < 0
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise RuntimeError("T02-1 private original path entry is invalid")
        listed[relative] = (size, digest)
    actual = _t02_originals(raw_root)
    if set(actual) != set(listed):
        raise RuntimeError("T02-1 private original set differs from manifest")
    for relative, path in actual.items():
        data = path.read_bytes()
        if len(data) != listed[relative][0] or hashlib.sha256(data).hexdigest() != listed[relative][1]:
            raise RuntimeError("T02-1 private original bytes or hash mismatch")
    results = json.loads(actual["auth-results.json"].read_text(encoding="utf-8"))
    if (not isinstance(results, dict) or results.get("batch") != identity_batch
            or results.get("t01_batch") != t01_batch or results.get("service_sha") != service_sha):
        raise RuntimeError("T02-1 auth results batch or SHA mismatch")
    return manifest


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


def _worker(schema: str, users: list[dict], passwords: dict[str, str], service_user: str,
            service_password: str, batch_id: str) -> None:
    os.environ["DATABASE_URL"] = f"mysql+pymysql://{service_user}:{service_password}@127.0.0.1:3307/{schema}"
    os.environ["DEPLOY_MODE"] = "localhost"
    os.environ["PROJECT_ROOT"] = str(RAW / "project")
    (RAW / "project").mkdir(parents=True, exist_ok=True, mode=0o700)
    for path in (RAW, RAW / "project"):
        path.chmod(0o700)

    from sqlalchemy import text
    from database import engine, init_db
    from services.user_store import replace_all

    with engine.connect() as connection:
        actual_schema, actual_port = connection.execute(text("SELECT DATABASE(), @@port")).one()
        marker = connection.execute(text("SELECT value FROM probe_marker LIMIT 1")).scalar_one()
    if actual_schema != schema or actual_port != 3307 or marker != "synthetic":
        raise RuntimeError("service datasource connection escaped the current T01 batch")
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
        (RAW / "auth-results.json").write_text(json.dumps({"batch": AUTH_BATCH_ID, "t01_batch": batch_id, "schema": schema, "port": 3307, "results": results,
            "openapi_authenticated": auth_status, "openapi_anonymous": anonymous_status, "service_sha": sha}, indent=2), encoding="utf-8")
        (RAW / "auth-results.json").chmod(0o600)
        (RAW / "identity-credentials.json").write_text(json.dumps(passwords, indent=2), encoding="utf-8")
        (RAW / "identity-credentials.json").chmod(0o600)
        write_t02_originals_manifest(RAW, batch_id, sha, AUTH_BATCH_ID)
        lines = [
            "# T02-1 本地合成身份与认证 OpenAPI",
            "",
            f"- 批次：`{AUTH_BATCH_ID}`；环境：T01 已核本机隔离 MySQL schema。",
            f"- T01 批次：`{batch_id}`；schema：`{schema}`；MySQL 端口：3307。",
            f"- 服务：同 checkout SHA `{sha}`；地址仅监听 `127.0.0.1:18107`；`DEPLOY_MODE=localhost`。",
            "- 原件：独立私有 `raw/originals.manifest.json` 逐件索引；五身份口令仅在 `raw/identity-credentials.json`（0600）供后续本地批次受限使用，cookie/token 不持久化。",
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
    batch = current_t01_batch()
    schema = batch["schema"]

    import pymysql
    # Read-only preflight precedes CREATE USER, GRANT, init_db, and replace_all.
    preflight = pymysql.connect(host="127.0.0.1", port=int(batch["port"]), user="root",
                                database=schema, autocommit=True)
    try:
        with preflight.cursor() as cursor:
            cursor.execute("SELECT DATABASE(), @@port")
            actual_schema, actual_port = cursor.fetchone()
            cursor.execute("SELECT value FROM probe_marker LIMIT 1")
            marker = cursor.fetchone()
    finally:
        preflight.close()
    if actual_schema != schema or actual_port != int(batch["port"]) or marker != ("synthetic",):
        raise RuntimeError("read-only MySQL connection does not match the current T01 batch")
    service_user = f"wda_t02_auth_{secrets.token_hex(6)}"
    service_password = secrets.token_urlsafe(32)
    root = pymysql.connect(host="127.0.0.1", port=3307, user="root", database="mysql", autocommit=True)
    try:
        with root.cursor() as cursor:
            cursor.execute(f"CREATE USER '{service_user}'@'127.0.0.1' IDENTIFIED BY %s", (service_password,))
            cursor.execute(f"GRANT ALL PRIVILEGES ON `{schema}`.* TO '{service_user}'@'127.0.0.1'")
        generated = {identity: secrets.token_urlsafe(24) for identity, _, _ in IDENTITIES}
        from passwords import hash_password
        rows = [{"id": f"t02_{identity}", "name": f"Synthetic {identity}", "role": role,
                 "password_hash": hash_password(generated[identity]), "must_change_password": identity == "admin",
                 "project_ids": [], "custom_permissions": [], "active": True,
                 "created_at": "2026-11-07T00:00:00"}
                for identity, role, _ in IDENTITIES]
        if batch["sha"] != subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip():
            raise RuntimeError("service datasource SHA does not match the current T01 batch")
        _worker(schema, rows, generated, service_user, service_password, batch["batch_id"])
        print("exit_code=0")
        return 0
    finally:
        try:
            with root.cursor() as cursor:
                cursor.execute(f"DROP USER IF EXISTS '{service_user}'@'127.0.0.1'")
        finally:
            root.close()
            secure_raw_permissions(RAW)


if __name__ == "__main__":
    raise SystemExit(run())
