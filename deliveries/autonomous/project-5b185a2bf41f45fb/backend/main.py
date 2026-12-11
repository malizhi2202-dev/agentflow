from __future__ import annotations

import json
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from backend import database
from backend.database import transaction
from backend.inference import InferenceUnavailable, post_prompt
from backend.security import hash_password, new_session_token, token_digest, verify_password

app = FastAPI(title="4A Account and Access API", version="1.0.0")
SESSION_COOKIE = "af_4a9_session"
SESSION_HOURS = int(os.getenv("AF_SESSION_HOURS", "8"))


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.@-]+$")
    password: str = Field(min_length=12, max_length=256)
    active: bool = True
    role_ids: list[int] = Field(default_factory=list)


class UserPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool | None = None
    role_ids: list[int] | None = None


class AskInput(BaseModel):
    question: str = Field(min_length=1, max_length=12000)


class ApiError(Exception):
    def __init__(self, status: int, detail: str, code: str):
        self.status, self.detail, self.code = status, detail, code


@app.on_event("startup")
def startup() -> None:
    database.initialize()


@app.get("/api/health")
@app.get("/health")
def health() -> dict[str, str]:
    """Expose a minimal liveness response without reporting runtime configuration."""
    return {"status": "ok"}


@app.middleware("http")
async def request_context(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))[:128]
    origin = request.headers.get("origin")
    if request.method in {"POST", "PATCH", "PUT", "DELETE"} and origin:
        expected = f"{request.url.scheme}://{request.url.netloc}"
        if origin.rstrip("/") != expected.rstrip("/"):
            return JSONResponse(status_code=403, content={"detail": "Request origin is not allowed", "code": "origin_forbidden"}, headers={"X-Request-ID": request.state.request_id})
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail, "code": exc.code}, headers={"X-Request-ID": request.state.request_id})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "Request validation failed", "code": "validation_error"}, headers={"X-Request-ID": request.state.request_id})


def audit(conn: sqlite3.Connection, actor_id: int | None, action: str, target: str, outcome: str, request_id: str) -> None:
    conn.execute("INSERT INTO audit_events(actor_id,action,target,outcome,request_id) VALUES (?,?,?,?,?)", (actor_id, action, target[:200], outcome, request_id))


def _user(conn: sqlite3.Connection, user_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT id,username,active FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        return None
    roles = [r[0] for r in conn.execute("SELECT r.name FROM roles r JOIN user_roles ur ON ur.role_id=r.id WHERE ur.user_id=? ORDER BY r.name", (user_id,))]
    permissions = [r[0] for r in conn.execute("SELECT DISTINCT p.code FROM permissions p JOIN role_permissions rp ON rp.permission_id=p.id JOIN user_roles ur ON ur.role_id=rp.role_id WHERE ur.user_id=? ORDER BY p.code", (user_id,))]
    return {"id": row["id"], "username": row["username"], "active": bool(row["active"]), "roles": roles, "permissions": permissions}


def current_user(request: Request) -> dict[str, Any]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ApiError(401, "Authentication required", "unauthenticated")
    with transaction() as conn:
        row = conn.execute("SELECT s.user_id FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at > strftime('%Y-%m-%dT%H:%M:%fZ','now') AND u.active=1", (token_digest(token),)).fetchone()
        user = _user(conn, row["user_id"]) if row else None
    if not user:
        raise ApiError(401, "Authentication required", "unauthenticated")
    return user


def require_permission(permission: str):
    def dependency(request: Request) -> dict[str, Any]:
        user = current_user(request)
        if permission not in user["permissions"]:
            with transaction(immediate=True) as conn:
                audit(conn, user["id"], "authorization.denied", request.url.path, "denied", request.state.request_id)
            raise ApiError(403, "Insufficient permission", "forbidden")
        return user
    return dependency


@app.post("/api/auth/login")
def login(body: LoginInput, request: Request, response: Response):
    user = None
    token = None
    with transaction(immediate=True) as conn:
        row = conn.execute("SELECT id,username,password_hash,active FROM users WHERE username=? COLLATE NOCASE", (body.username,)).fetchone()
        ok = bool(row and row["active"] and verify_password(row["password_hash"], body.password))
        if not ok:
            audit(conn, row["id"] if row else None, "auth.login", body.username, "failure", request.state.request_id)
        else:
            token = new_session_token()
            expires = (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            database.close_stale_sessions(conn)
            conn.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES (?,?,?)", (token_digest(token), row["id"], expires))
            audit(conn, row["id"], "auth.login", str(row["id"]), "success", request.state.request_id)
            user = _user(conn, row["id"])
    if token is None:
        raise ApiError(401, "Invalid username or password", "invalid_credentials")
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=os.getenv("AF_COOKIE_SECURE", "0") == "1", samesite="lax", max_age=SESSION_HOURS * 3600, path="/api")
    return {"user": user}


@app.post("/api/auth/logout", status_code=204)
def logout(request: Request, response: Response, user: dict = Depends(current_user)):
    token = request.cookies.get(SESSION_COOKIE)
    with transaction(immediate=True) as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(token or ""),))
        audit(conn, user["id"], "auth.logout", str(user["id"]), "success", request.state.request_id)
    response.delete_cookie(SESSION_COOKIE, path="/api", httponly=True, secure=os.getenv("AF_COOKIE_SECURE", "0") == "1", samesite="lax")
    response.status_code = 204
    return response


@app.get("/api/auth/me")
def me(user: dict = Depends(current_user)):
    return user


def page_args(limit: int, offset: int) -> tuple[int, int]:
    if limit < 1 or limit > 100 or offset < 0:
        raise ApiError(422, "limit must be 1..100 and offset must be non-negative", "validation_error")
    return limit, offset


@app.get("/api/users")
def list_users(limit: int = 50, offset: int = 0, user: dict = Depends(require_permission("users:read"))):
    limit, offset = page_args(limit, offset)
    with transaction() as conn:
        total = conn.execute("SELECT count(*) FROM users").fetchone()[0]
        rows = conn.execute("SELECT id FROM users ORDER BY id LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        items = [_user(conn, row[0]) for row in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def validate_roles(conn: sqlite3.Connection, ids: list[int]) -> None:
    if len(ids) != len(set(ids)):
        raise ApiError(422, "role_ids must be unique", "validation_error")
    if ids:
        marks = ",".join("?" for _ in ids)
        count = conn.execute(f"SELECT count(*) FROM roles WHERE enabled=1 AND id IN ({marks})", ids).fetchone()[0]
        if count != len(ids):
            raise ApiError(422, "One or more role_ids are invalid", "validation_error")


def is_admin(conn: sqlite3.Connection, user_id: int, active_override: bool | None = None, roles_override: list[int] | None = None) -> bool:
    active = conn.execute("SELECT active FROM users WHERE id=?", (user_id,)).fetchone()
    if not active:
        return False
    if active_override is not None and not active_override:
        return False
    if roles_override is not None:
        role_ids = roles_override
    else:
        role_ids = [r[0] for r in conn.execute("SELECT role_id FROM user_roles WHERE user_id=?", (user_id,))]
    return bool(role_ids and conn.execute("SELECT 1 FROM roles WHERE id IN (%s) AND name='admin' LIMIT 1" % ",".join("?" for _ in role_ids), role_ids).fetchone())


def preserve_admin(conn: sqlite3.Connection, target_id: int, active: bool | None, role_ids: list[int] | None) -> None:
    if is_admin(conn, target_id) and not is_admin(conn, target_id, active, role_ids):
        count = conn.execute("SELECT count(DISTINCT u.id) FROM users u JOIN user_roles ur ON ur.user_id=u.id JOIN roles r ON r.id=ur.role_id WHERE u.active=1 AND r.name='admin'").fetchone()[0]
        if count <= 1:
            raise ApiError(409, "At least one active administrator must remain", "last_admin")


@app.post("/api/users", status_code=201)
def create_user(body: UserCreate, request: Request, actor: dict = Depends(require_permission("users:write"))):
    try:
        with transaction(immediate=True) as conn:
            validate_roles(conn, body.role_ids)
            cur = conn.execute("INSERT INTO users(username,password_hash,active) VALUES (?,?,?)", (body.username, hash_password(body.password), int(body.active)))
            uid = cur.lastrowid
            conn.executemany("INSERT INTO user_roles(user_id,role_id) VALUES (?,?)", [(uid, rid) for rid in body.role_ids])
            audit(conn, actor["id"], "user.create", str(uid), "success", request.state.request_id)
            result = _user(conn, uid)
    except sqlite3.IntegrityError as exc:
        if "users.username" in str(exc).lower() or "unique" in str(exc).lower():
            raise ApiError(409, "Username already exists", "username_conflict") from exc
        raise
    return result


@app.patch("/api/users/{user_id}")
def update_user(user_id: int, body: UserPatch, request: Request, actor: dict = Depends(require_permission("users:write"))):
    changes = body.model_dump(exclude_unset=True)
    if not changes or all(value is None for value in changes.values()):
        raise ApiError(422, "At least one update field is required", "validation_error")
    found = True
    result = None
    with transaction(immediate=True) as conn:
        target = conn.execute("SELECT id FROM users WHERE id=?", (user_id,)).fetchone()
        if not target:
            audit(conn, actor["id"], "user.update", str(user_id), "not_found", request.state.request_id)
            found = False
        else:
            roles = changes.get("role_ids")
            active = changes.get("active")
            if roles is not None:
                validate_roles(conn, roles)
            preserve_admin(conn, user_id, active, roles)
            if active is not None:
                conn.execute("UPDATE users SET active=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (int(active), user_id))
                if not active:
                    conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            if roles is not None:
                conn.execute("DELETE FROM user_roles WHERE user_id=?", (user_id,))
                conn.executemany("INSERT INTO user_roles(user_id,role_id) VALUES (?,?)", [(user_id, rid) for rid in roles])
            audit(conn, actor["id"], "user.update", str(user_id), "success", request.state.request_id)
            result = _user(conn, user_id)
    if not found:
        raise ApiError(404, "User not found", "not_found")
    return result


@app.get("/api/audit")
def list_audit(limit: int = 50, offset: int = 0, user: dict = Depends(require_permission("audit:read"))):
    limit, offset = page_args(limit, offset)
    with transaction() as conn:
        total = conn.execute("SELECT count(*) FROM audit_events").fetchone()[0]
        rows = conn.execute("SELECT id,actor_id,action,target,outcome,request_id,created_at FROM audit_events ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
    return {"items": [dict(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@app.post("/api/ask")
async def ask(body: AskInput, request: Request, user: dict = Depends(current_user)):
    with transaction() as conn:
        roles = conn.execute("SELECT name,analysis_prompt FROM roles WHERE enabled=1 ORDER BY id").fetchall()
    if not roles:
        raise ApiError(503, "No analysis roles are configured", "inference_unavailable")
    analyses: list[dict[str, str]] = []
    try:
        for role in roles:
            prompt = f"Role: {role['name']}\nInstruction: {role['analysis_prompt']}\n\nQuestion:\n{body.question}"
            analyses.append({"name": role["name"], "analysis": await post_prompt(prompt)})
        summary_prompt = "You are the final answer synthesizer. Combine the role analyses into one clear answer. Do not invent facts absent from them.\n\nQuestion:\n" + body.question + "\n\nRole analyses:\n" + json.dumps(analyses, ensure_ascii=False)
        answer = await post_prompt(summary_prompt)
    except InferenceUnavailable as exc:
        with transaction(immediate=True) as conn:
            audit(conn, user["id"], "ask", "inference", "failure", request.state.request_id)
        raise ApiError(503, "Inference service is unavailable", "inference_unavailable") from exc
    with transaction(immediate=True) as conn:
        audit(conn, user["id"], "ask", "inference", "success", request.state.request_id)
    return {"agents": analyses, "answer": answer}
