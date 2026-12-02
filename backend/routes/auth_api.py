"""用户管理 API — CRUD + 权限分配 + 登录/会话/令牌（P0-1 重写）。

身份口径：
- 登录成功 → 服务端签发会话（`secrets.token_urlsafe(32)`），写 `__Host-session`
  （无 TLS 退化 `af_session`）HttpOnly/Lax cookie；库里只存 sha256。
- `/api/auth/*` 是 must_change 的唯一豁免面；其余一律由中间件 403。
- 登录失败泛化为 401（不区分「用户不存在」与「口令错误」），并按 (user, ip) 节流。
- 用户对象返回前一律剥掉 `password_hash`（此前 /me 与用户列表会把它回给前端）。
"""

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

import config
import database
from database import get_db
from models.user import AppUser
from auth import (
    load_users, _save_users, get_user, get_current_user,
    has_permission, get_user_permissions, write_audit,
    PERMISSION_DEFS, ROLE_PERMISSIONS,
    hash_password, verify_password,
)
from passwords import needs_rehash, generate_password, is_weak
from config import discover_projects
from services import cli_login_service, deploy_guard, session_service
from services.workspaces import user_in_workspace
from time_utils import utcnow

router = APIRouter()

_PROFILE_LANGUAGES = {"en", "zh-Hans", "ko", "ja", "fr"}
_MAX_PROFILE_DESCRIPTION = 2000


def _normalized_account_email(value: object) -> str:
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail="邮箱地址无效")
    email = value.strip().lower()
    if email and (len(email) > 320 or not re.fullmatch(
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+",
        email,
    )):
        raise HTTPException(status_code=400, detail="邮箱地址无效")
    return email


def _ensure_unique_account_email(users: list[dict], email: str, *, exclude_id: str = "") -> None:
    if email and any(row.get("id") != exclude_id and
                     str(row.get("email") or "").strip().lower() == email for row in users):
        raise HTTPException(status_code=409, detail="邮箱已绑定到其他用户")

_SECRET_FIELDS = ("password_hash", "legacy_sha256")


def _public_user(user: dict | None) -> dict | None:
    if user is None:
        return None
    return {k: v for k, v in user.items() if k not in _SECRET_FIELDS}


def _client_ip(request: Request) -> str:
    return getattr(request.state, "client_ip", "") or (
        request.client.host if request.client else "unknown"
    )


def _user_agent(request: Request) -> str:
    return request.headers.get("user-agent", "")


def _update_user_fields(user_id: str, **fields) -> dict | None:
    data = load_users()
    for i, u in enumerate(data.get("users", [])):
        if u["id"] == user_id:
            u.update(fields)
            data["users"][i] = u
            _save_users(data)
            return u
    return None


# ── 公开接口（登录页用）──────────────────────────────────

@router.get("/api/auth/list")
async def list_users_public(request: Request):
    """返回活跃用户列表（仅 id + name + role），供登录页使用。

    P0-1 AC-2.5：非 localhost 模式默认关闭——登录页改为手输 user_id，
    避免把一个可枚举的用户目录暴露到网段/反代后面。
    """
    if config.DEPLOY_MODE != "localhost" and not getattr(request.state, "user", None):
        raise HTTPException(status_code=401, detail="用户列表在非本机模式需登录后查看")
    data = load_users()
    users = [
        {"id": u["id"], "name": u["name"], "role": u["role"]}
        for u in data.get("users", [])
        if u.get("active", True)
    ]
    return {"users": users}


@router.get("/api/auth/me")
async def me(request: Request):
    """返回当前登录用户信息（含有效权限 + must_change 标记）。"""
    user = get_current_user(request)
    perm_info = get_user_permissions(user)
    return {
        "user": _public_user(user),
        "permissions": PERMISSION_DEFS,
        "role_permissions": perm_info["effective_permissions"],  # 有效权限=角色+自定义
        "must_change_password": bool(user.get("must_change_password")),
    }


def _validate_onboarding_questionnaire(value: object) -> dict:
    if not isinstance(value, dict) or set(value) - {
        "version", "role", "role_other", "role_skipped", "use_case", "use_case_other",
        "use_case_skipped", "source", "source_other", "source_skipped",
    } or value.get("version") != 2:
        raise HTTPException(status_code=400, detail="invalid onboarding questionnaire")
    for key in ("role", "role_other", "use_case_other", "source_other"):
        if key in value and (not isinstance(value[key], str) or len(value[key]) > 200):
            raise HTTPException(status_code=400, detail=f"invalid {key}")
    for key in ("role_skipped", "use_case_skipped", "source_skipped"):
        if key in value and not isinstance(value[key], bool):
            raise HTTPException(status_code=400, detail=f"invalid {key}")
    for key in ("use_case", "source"):
        entries = value.get(key, [])
        if not isinstance(entries, list) or len(entries) > 8 or any(
            not isinstance(item, str) or not item.strip() or len(item) > 100 for item in entries
        ):
            raise HTTPException(status_code=400, detail=f"invalid {key}")
    return value


@router.patch("/api/me/onboarding")
def patch_onboarding(request: Request, payload: dict, db: Session = Depends(get_db)):
    user = get_current_user(request)
    if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > 16 * 1024:
        raise HTTPException(status_code=413, detail="onboarding payload too large")
    if set(payload) - {"questionnaire"}:
        raise HTTPException(status_code=400, detail="invalid onboarding payload")
    row = db.query(AppUser).filter(AppUser.id == user["id"]).with_for_update().one_or_none()
    if row is None:
        raise HTTPException(status_code=503, detail="user store unavailable")
    if "questionnaire" in payload:
        row.onboarding_questionnaire = _validate_onboarding_questionnaire(payload["questionnaire"])
    db.commit()
    db.refresh(row)
    return _public_user(row.to_dict())


@router.post("/api/me/onboarding/complete")
def complete_onboarding(request: Request, payload: dict, db: Session = Depends(get_db)):
    user = get_current_user(request)
    if set(payload) - {"workspace_id", "completion_path"}:
        raise HTTPException(status_code=400, detail="invalid onboarding payload")
    if payload.get("completion_path") not in (None, "full", "runtime_skipped", "skip_existing", "invite_accept"):
        raise HTTPException(status_code=400, detail="invalid completion_path")
    if payload.get("workspace_id") is not None:
        workspace_id = payload["workspace_id"]
        if isinstance(workspace_id, bool) or not str(workspace_id).isdigit():
            raise HTTPException(status_code=400, detail="invalid workspace_id")
        user_in_workspace(db, user, str(workspace_id))
    row = db.query(AppUser).filter(AppUser.id == user["id"]).with_for_update().one_or_none()
    if row is None:
        raise HTTPException(status_code=503, detail="user store unavailable")
    if row.onboarded_at is None:
        row.onboarded_at = utcnow()
    db.commit()
    db.refresh(row)
    return _public_user(row.to_dict())


@router.get("/api/me/onboarding/mika")
def mika_onboarding_status(request: Request, workspace_id: int, db: Session = Depends(get_db)):
    from models.agent import Agent
    from models.runtime_registry import RuntimeRegistry
    from services import runtime_registry

    user = user_in_workspace(db, get_current_user(request), workspace_id)
    agent = db.query(Agent).filter_by(workspace_id=workspace_id, system_key="mika").one_or_none()
    runtime = (db.query(RuntimeRegistry).filter_by(id=agent.runtime_registry_id).one_or_none()
               if agent and agent.runtime_registry_id else None)
    runtime_ready = bool(runtime and runtime.cli == "dsh" and
                         runtime_registry.chat_execution_ready(db, runtime))
    config_matches = bool(agent and agent.runtime == "dsh" and not agent.model_name)
    available = bool(agent and config_matches and runtime_ready and
                     agent.status not in ("archived", "disabled"))
    return {"available": available,
            "needs_configuration": bool(agent and not available),
            "can_configure": bool(agent is None or agent.owner_id == user["id"] or
                                  user.get("role") == "admin"),
            "agent_id": agent.id if agent else None,
            "runtime": agent.runtime if agent else None}


@router.post("/api/me/onboarding/mika")
def open_mika_onboarding(request: Request, payload: dict, db: Session = Depends(get_db)):
    """Create one built-in workspace Agent and one private opening per member."""
    from models.agent import Agent
    from models.conversation import Conversation
    from models.message import Message
    from models.runtime_registry import RuntimeRegistry
    from models.workspace import Workspace, WorkspaceMember
    from models.workspace_runtime_profile import WorkspaceRuntimeProfile
    from services import runtime_registry

    if set(payload) - {"workspace_id", "runtime_id", "language"}:
        raise HTTPException(status_code=400, detail="invalid onboarding payload")
    try:
        workspace_id = int(payload["workspace_id"])
        runtime_id = int(payload.get("runtime_id") or 0)
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="workspace_id required")
    if workspace_id < 1 or runtime_id < 0 or type(payload.get("workspace_id")) is bool or type(payload.get("runtime_id")) is bool:
        raise HTTPException(status_code=400, detail="invalid workspace or runtime")
    language = payload.get("language", "zh")
    if language not in ("zh", "en", "ko", "ja"):
        raise HTTPException(status_code=400, detail="invalid language")
    user = user_in_workspace(db, get_current_user(request), workspace_id)
    workspace = db.query(Workspace).filter_by(id=workspace_id).with_for_update().one()
    membership = db.query(WorkspaceMember.id).filter_by(
        workspace_id=workspace_id, user_id=user["id"]).with_for_update().first()
    if membership is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    account = db.query(AppUser).filter_by(id=user["id"]).with_for_update().one_or_none()
    if account is None:
        raise HTTPException(status_code=503, detail="user store unavailable")
    agent = db.query(Agent).filter_by(workspace_id=workspace_id, system_key="mika").with_for_update().one_or_none()
    bound_runtime = (db.query(RuntimeRegistry).filter_by(id=agent.runtime_registry_id).one_or_none()
                     if agent and agent.runtime_registry_id else None)
    configured = bool(agent and agent.runtime == "dsh" and not agent.model_name
                      and bound_runtime and bound_runtime.cli == "dsh"
                      and runtime_registry.chat_execution_ready(db, bound_runtime))
    if not configured:
        if agent and agent.owner_id != user["id"] and user.get("role") != "admin":
            raise HTTPException(status_code=403, detail="请由 Mika 的拥有者或管理员重新绑定 DSh")
        if runtime_id < 1:
            raise HTTPException(status_code=409, detail="请先连接可执行的 DSh 运行时")
        runtime = db.query(RuntimeRegistry).filter_by(id=runtime_id, owner_id=user["id"]).one_or_none()
        if not runtime or runtime.cli != "dsh":
            raise HTTPException(status_code=409, detail="工作区内置 Agent 仅使用 DSh 运行时")
        if not runtime_registry.chat_execution_ready(db, runtime):
            raise HTTPException(status_code=409, detail="DSh 运行时不可执行")
        if runtime.profile_id:
            profile = db.query(WorkspaceRuntimeProfile).filter_by(
                id=runtime.profile_id, workspace_id=workspace_id, enabled=True).one_or_none()
            if profile is None:
                raise HTTPException(status_code=409, detail="运行时不属于当前工作区")
        if agent is None:
            agent = Agent(owner_id=user["id"], workspace_id=workspace_id, system_key="mika",
                          name="Mika", description="工作区协作助手", runtime="dsh",
                          runtime_registry_id=runtime.id, runtime_profile_id=runtime.profile_id,
                          model_provider="cli", model_name="",
                          model_config_json={}, api_key_encrypted="", visibility="private")
            db.add(agent)
            db.flush()
        else:
            agent.runtime = "dsh"
            agent.runtime_registry_id = runtime.id
            agent.runtime_profile_id = runtime.profile_id
            agent.model_provider = "cli"
            agent.model_name = ""
            agent.thinking_level = None
            agent.service_tier = None
            agent.updated_at = utcnow()
    if agent.status in ("archived", "disabled"):
        raise HTTPException(status_code=409, detail="Mika 当前不可运行")
    bound_runtime = db.query(RuntimeRegistry).filter_by(id=agent.runtime_registry_id).one_or_none()
    if not bound_runtime or not runtime_registry.chat_execution_ready(db, bound_runtime):
        raise HTTPException(status_code=409, detail="Mika 运行时离线")
    conversation = db.query(Conversation).filter_by(
        agent_id=agent.id, owner_id=user["id"], channel_type="web",
        channel_conversation_id="onboarding:mika",
    ).with_for_update().one_or_none()
    started = False
    if conversation is None:
        conversation = Conversation(agent_id=agent.id, owner_id=user["id"],
                                    workspace_id=workspace_id, channel_type="web",
                                    channel_conversation_id="onboarding:mika",
                                    title=f"认识 {agent.name}")
        db.add(conversation)
        db.flush()
        profile = account.onboarding_questionnaire or {}
        kickoff = json.dumps({"kind": "onboarding_kickoff", "role": profile.get("role", ""),
                              "use_case": profile.get("use_case", []), "workspace": workspace.name,
                              "opening_already_sent": True}, ensure_ascii=False)
        greetings = {
            "zh": f"你好，欢迎来到 {workspace.name}。我是 {agent.name}，可以帮你梳理目标、创建任务并协调执行。告诉我你想先完成什么。",
            "en": f"Welcome to {workspace.name}. I'm {agent.name}. Tell me what you would like to accomplish first.",
            "ko": f"{workspace.name}에 오신 것을 환영합니다. 저는 {agent.name}입니다. 먼저 하고 싶은 일을 알려 주세요.",
            "ja": f"{workspace.name}へようこそ。私は{agent.name}です。まず取り組みたいことを教えてください。",
        }
        db.add_all((
            Message(conversation_id=conversation.id, role="user", content=kickoff,
                    status="done", channel_message_id="onboarding:mika:kickoff",
                    decision_json={"kind": "onboarding_kickoff"}),
            Message(conversation_id=conversation.id, agent_id=agent.id, role="agent",
                    content=greetings[language], status="done"),
        ))
        started = True
    elif conversation.archived_at is not None:
        raise HTTPException(status_code=409, detail="Mika 首会话已归档")
    if account.onboarded_at is None:
        account.onboarded_at = utcnow()
    db.commit()
    return {"started": started, "agent_id": agent.id,
            "conversation_id": conversation.id, "user": _public_user(account.to_dict())}


@router.patch("/api/auth/me")
async def update_me(request: Request, payload: dict):
    """Update only the authenticated user's editable profile preferences."""
    user = get_current_user(request)
    fields: dict = {}
    if "name" in payload:
        name = payload.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
            raise HTTPException(status_code=400, detail="name must contain 1–128 characters")
        fields["name"] = name.strip()
    if "language" in payload:
        language = payload.get("language")
        if not isinstance(language, str) or language not in _PROFILE_LANGUAGES:
            raise HTTPException(status_code=400, detail="unsupported language")
        fields["language"] = language
    if "timezone" in payload:
        timezone = payload.get("timezone")
        if not isinstance(timezone, str):
            raise HTTPException(status_code=400, detail="timezone must be an IANA timezone")
        timezone = timezone.strip()
        if timezone:
            try:
                ZoneInfo(timezone)
            except (ZoneInfoNotFoundError, ValueError):
                raise HTTPException(status_code=400, detail="invalid timezone")
        fields["timezone"] = timezone or None
    if "profile_description" in payload:
        description = payload.get("profile_description")
        if not isinstance(description, str) or len(description.strip()) > _MAX_PROFILE_DESCRIPTION:
            raise HTTPException(status_code=400, detail="profile_description exceeds 2000 characters")
        fields["profile_description"] = description.strip()

    updated = _update_user_fields(user["id"], **fields) if fields else get_user(user["id"])
    if updated is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if fields:
        write_audit(user, "auth:profile_updated", user["id"], "user",
                    f"更新个人资料字段：{', '.join(sorted(fields))}", request=request)
    return {"user": _public_user(updated)}


# ── 登录 / 登出 / 会话 ────────────────────────────────────

@router.post("/api/auth/login")
async def login(request: Request, response: Response, payload: dict):
    """口令登录 → 服务端会话（cookie）。"""
    user_id = (payload.get("user_id") or "").strip()
    password = payload.get("password") or ""
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id 不能为空")

    ip = _client_ip(request)
    if session_service.login_throttled(user_id, ip):
        write_audit({"id": user_id, "name": user_id}, "auth:login_throttled", user_id, "login",
                    "失败次数超限", request=request, result="failure")
        raise HTTPException(status_code=429, detail="登录尝试过于频繁，请稍后再试")

    user = get_user(user_id)
    stored_hash = (user or {}).get("password_hash", "")
    # 口令校验放在「存在/禁用」判断之前：失败一律同一个 401，不泄露账号状态
    if not user or not verify_password(password, stored_hash):
        session_service.record_login_failure(user_id, ip)
        write_audit(user or {"id": user_id, "name": user_id}, "auth:login_failed",
                    user_id, "login", "口令错误", request=request, result="failure")
        raise HTTPException(status_code=401, detail="用户名或口令错误")

    if not user.get("active", True):
        write_audit(user, "auth:login_disabled", user_id, "login", "账号已禁用",
                    request=request, result="failure")
        raise HTTPException(status_code=403, detail="用户已被禁用")

    session_service.clear_login_failures(user_id, ip)

    # P0-2：存量哈希（sha256 / 旧 scrypt 参数）登录时静默升级
    if needs_rehash(stored_hash):
        _update_user_fields(user["id"], password_hash=hash_password(password))
        write_audit(user, "auth:password_rehashed", user["id"], "login", "哈希算法升级",
                    request=request)

    issued = session_service.issue_session(user["id"], ip=ip, ua=_user_agent(request))
    session_service.set_session_cookie(response, issued["token"])
    write_audit(user, "auth:login", user["id"], "login", "签发会话", request=request)
    return {
        "ok": True,
        "user": {"id": user["id"], "name": user["name"], "role": user["role"]},
        "must_change_password": bool(user.get("must_change_password")),
    }


@router.post("/api/auth/logout")
async def logout(request: Request, response: Response):
    """吊销当前会话并清 cookie。"""
    user = get_current_user(request)
    session_info = getattr(request.state, "session", None) or {}
    if session_info.get("id"):
        session_service.revoke_session(session_id=session_info["id"])
    session_service.clear_session_cookie(response)
    write_audit(user, "auth:logout", user["id"], "login", "会话已吊销", request=request)
    return {"ok": True}


@router.post("/api/auth/refresh")
async def refresh_session(request: Request, response: Response):
    """Renew a live interactive cookie session without exposing it in JSON."""
    user = get_current_user(request)
    if getattr(request.state, "auth_source", None) != "session":
        raise HTTPException(status_code=400, detail="仅交互会话可以刷新")
    token = request.cookies.get("__Host-session") or request.cookies.get("af_session")
    result = session_service.refresh_session(token or "", user["id"])
    if result is None:
        raise HTTPException(status_code=401, detail="会话已失效")
    if result["renewed"]:
        session_service.set_session_cookie(response, result["token"])
        write_audit(user, "auth:session_refreshed", user["id"], "session",
                    "续签交互会话", request=request)
    return {
        "renewed": result["renewed"],
        "expires_at": result["expires_at"].isoformat(),
        "check_again_in_seconds": result["check_again_in_seconds"],
    }


@router.get("/api/auth/sessions")
async def my_sessions(request: Request):
    """我的活跃会话（可列可撤）。"""
    user = get_current_user(request)
    current = (getattr(request.state, "session", None) or {}).get("id")
    rows = session_service.list_sessions(user["id"])
    for row in rows:
        row["current"] = row["id"] == current
    return {"sessions": rows, "total": len(rows)}


@router.delete("/api/auth/sessions/{session_id}")
async def revoke_my_session(session_id: int, request: Request):
    user = get_current_user(request)
    rows = {r["id"] for r in session_service.list_sessions(user["id"])}
    # 越权与会话不存在统一 404（不能用状态码探测别人的会话 id）
    if session_id not in rows:
        raise HTTPException(status_code=404, detail="会话不存在")
    session_service.revoke_session(session_id=session_id)
    write_audit(user, "auth:session_revoked", str(session_id), "session", "手动吊销会话",
                request=request)
    return {"ok": True}


@router.post("/api/auth/password")
async def change_password(request: Request, response: Response, payload: dict):
    """自助改密（首登强制改密走这里）：改完即旋转会话。"""
    user = get_current_user(request)
    old_password = payload.get("old_password") or ""
    new_password = payload.get("new_password") or ""

    if not verify_password(old_password, user.get("password_hash", "")):
        write_audit(user, "auth:password_change_failed", user["id"], "user",
                    "当前口令不正确", request=request, result="failure")
        raise HTTPException(status_code=400, detail="当前口令不正确")
    if is_weak(new_password):
        raise HTTPException(status_code=400, detail="口令太弱：至少 12 位且不要重复字符")
    if verify_password(new_password, user.get("password_hash", "")):
        raise HTTPException(status_code=400, detail="新口令不能与当前口令相同")

    _update_user_fields(
        user["id"],
        password_hash=hash_password(new_password),
        must_change_password=False,
        password_updated_at=datetime.now().isoformat(),
    )
    # OWASP：改密后吊销全部旧会话并重签当前会话
    session_service.revoke_user_sessions(user["id"])
    issued = session_service.issue_session(user["id"], ip=_client_ip(request),
                                           ua=_user_agent(request))
    session_service.set_session_cookie(response, issued["token"])
    write_audit(user, "auth:password_changed", user["id"], "user", "自助改密并旋转会话",
                request=request)
    return {"ok": True}


# ── PAT 令牌（脚本/Agent 用）──────────────────────────────

@router.post("/api/auth/cli-grants")
async def issue_cli_grant(request: Request, response: Response, payload: dict):
    """Explicit browser approval produces a short, one-use code for the CLI callback."""
    user = get_current_user(request)
    if getattr(request.state, "auth_source", None) != "session":
        raise HTTPException(status_code=403, detail="CLI 授权需要浏览器会话")
    if user.get("must_change_password"):
        raise HTTPException(status_code=403, detail="请先修改初始口令")
    callback_url = payload.get("callback_url")
    state = payload.get("state")
    db = database.SessionLocal()
    try:
        try:
            code = cli_login_service.issue(db, user["id"], callback_url, state)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        db.close()
    response.headers["Cache-Control"] = "no-store"
    write_audit(user, "auth:cli_grant_issued", user["id"], "login", "批准 CLI 登录", request=request)
    return {"code": code, "callback_url": callback_url, "state": state}


@router.post("/api/auth/cli-grants/redeem")
async def redeem_cli_grant(request: Request, response: Response, payload: dict):
    """Redeem once; PAT and consumed marker commit in the same MySQL transaction."""
    db = database.SessionLocal()
    try:
        try:
            result = cli_login_service.redeem(db, payload.get("code"), payload.get("state"))
        except cli_login_service.InvalidGrant as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
    finally:
        db.close()
    response.headers["Cache-Control"] = "no-store"
    write_audit({"id": result["user_id"], "name": result["user_id"]},
                "auth:cli_grant_redeemed", result["user_id"], "login", "CLI 登录成功", request=request)
    return result


@router.get("/api/auth/tokens")
async def list_tokens(request: Request):
    user = get_current_user(request)
    rows = session_service.list_pats(user["id"])
    return {"tokens": rows, "total": len(rows)}


@router.post("/api/auth/tokens/current/renew")
async def renew_current_token(request: Request):
    """Renew only the live PAT that authenticated this request."""
    user = get_current_user(request)
    if getattr(request.state, "auth_source", None) != "pat":
        raise HTTPException(status_code=400, detail="only personal access tokens can be renewed")
    authorization = request.headers.get("authorization", "")
    scheme, separator, token = authorization.partition(" ")
    token = token.strip()
    if not separator or scheme.lower() != "bearer" or not token.startswith(session_service.PAT_PREFIX):
        raise HTTPException(status_code=400, detail="only personal access tokens can be renewed")
    result = session_service.renew_pat(token, user["id"])
    if result is None:
        raise HTTPException(status_code=401, detail="token is no longer valid")
    return {
        # AgentFlow stores timestamps as naive UTC; make the wire format
        # explicit and match Mutica's RFC3339 UTC timestamp.
        "expires_at": result["expires_at"].isoformat(timespec="seconds") + "Z",
        "renewed": result["renewed"],
    }


@router.post("/api/auth/tokens")
async def create_token(request: Request, payload: dict):
    user = get_current_user(request)
    name = (payload.get("name") or "").strip()
    scopes = payload.get("scopes")
    if not isinstance(scopes, list) or any(s not in PERMISSION_DEFS for s in scopes):
        raise HTTPException(status_code=400, detail="scopes 必须是权限目录里的权限点")
    # 显式空列表是仅身份令牌：没有全局权限，资源仍按当前用户 ACL 逐次判断。
    allowed_scopes = set(get_user_permissions(user)["effective_permissions"])
    if not set(scopes).issubset(allowed_scopes):
        raise HTTPException(status_code=403, detail="令牌权限不能超过当前账号权限")
    days = payload.get("expires_days")
    try:
        row = session_service.create_pat(
            user["id"], name, scopes,
            expires_days=int(days) if days is not None else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    write_audit(user, "auth:token_created", str(row["id"]), "token",
                f"创建令牌 {row['name']}，scopes={scopes}", request=request)
    return {"ok": True, "token": row}  # 明文只在这里出现一次


@router.delete("/api/auth/tokens/{token_id}")
async def revoke_token(token_id: int, request: Request):
    user = get_current_user(request)
    if not session_service.revoke_pat(user["id"], token_id):
        raise HTTPException(status_code=404, detail="令牌不存在")
    write_audit(user, "auth:token_revoked", str(token_id), "token", "吊销令牌", request=request)
    return {"ok": True}


# ── 部署生效值（p16 部署安全卡只读呈现）────────────────────

@router.get("/api/auth/deploy-info")
async def deploy_info(request: Request):
    user = get_current_user(request)
    if not has_permission(user, "user:manage"):
        raise HTTPException(status_code=403, detail="需要权限: user:manage")
    return deploy_guard.deploy_info()


# ── 用户管理 ──────────────────────────────────────────────

@router.get("/api/auth/users")
async def list_users(request: Request):
    """用户列表（admin 专属）。"""
    user = get_current_user(request)
    if not has_permission(user, "user:manage"):
        raise HTTPException(status_code=403, detail="需要权限: user:manage")
    data = load_users()
    return {"users": [_public_user(u) for u in data.get("users", [])]}


@router.post("/api/auth/users")
async def create_user(request: Request, payload: dict):
    """创建用户（admin 专属）+ 审计。"""
    current = get_current_user(request)
    if not has_permission(current, "user:manage"):
        raise HTTPException(status_code=403, detail="需要权限: user:manage")

    data = load_users()

    # 检查 ID 唯一性
    new_id = (payload.get("id") or "").strip()
    if not new_id:
        raise HTTPException(status_code=400, detail="用户 ID 不能为空")
    if any(u["id"] == new_id for u in data.get("users", [])):
        raise HTTPException(status_code=400, detail=f"用户 ID '{new_id}' 已存在")

    email = _normalized_account_email(payload.get("email", ""))
    _ensure_unique_account_email(data.get("users", []), email)

    # P0-2：出厂口令已废——不传口令则随机生成并只回显一次，且强制首登修改
    generated = None
    password = payload.get("password") or ""
    if not password:
        password = generate_password()
        generated = password
    if is_weak(password):
        raise HTTPException(status_code=400, detail="口令太弱：至少 12 位且不要重复字符")
    new_user = {
        "id": new_id,
        "name": payload.get("name", new_id),
        "email": email,
        "role": payload.get("role", "user"),
        "password_hash": hash_password(password),
        "must_change_password": bool(generated),
        "password_updated_at": datetime.now().isoformat(),
        "project_ids": payload.get("project_ids", []),
        "custom_permissions": payload.get("custom_permissions", []),
        "created_at": datetime.now().isoformat(),
        "active": payload.get("active", True),
    }
    data["users"].append(new_user)
    _save_users(data)

    write_audit(
        current, "user:create", new_id, "user",
        f"创建用户 {new_user['name']}，角色: {new_user['role']}，项目: {new_user['project_ids']}",
        request=request,
    )
    resp = {"ok": True, "user": _public_user(new_user)}
    if generated:
        resp["generated_password"] = generated  # 只回显一次
    return resp


@router.put("/api/auth/users/{user_id}")
async def update_user(user_id: str, request: Request, response: Response, payload: dict):
    """更新用户（admin 专属）+ 审计；权限/口令变更必须旋转会话。"""
    current = get_current_user(request)
    if not has_permission(current, "user:manage"):
        raise HTTPException(status_code=403, detail="需要权限: user:manage")

    data = load_users()
    for i, u in enumerate(data.get("users", [])):
        if u["id"] == user_id:
            old_project_ids = u.get("project_ids", [])
            old_role = u.get("role", "user")
            old_active = u.get("active", True)
            old_permissions = u.get("custom_permissions", [])
            old_email = str(u.get("email") or "").strip().lower()
            password_changed = False

            # 更新字段
            for field in ("name", "role", "active", "custom_permissions"):
                if field in payload:
                    u[field] = payload[field]
            if "email" in payload:
                email = _normalized_account_email(payload["email"])
                _ensure_unique_account_email(data.get("users", []), email, exclude_id=user_id)
                u["email"] = email
            # 密码单独处理：管理员重置 → 强制对方下次登录先改密
            if payload.get("password"):
                if is_weak(payload["password"]):
                    raise HTTPException(status_code=400, detail="口令太弱：至少 12 位且不要重复字符")
                u["password_hash"] = hash_password(payload["password"])
                u["must_change_password"] = user_id != current["id"]
                u["password_updated_at"] = datetime.now().isoformat()
                password_changed = True
            if "project_ids" in payload:
                u["project_ids"] = payload["project_ids"]

            data["users"][i] = u
            _save_users(data)

            # 权限/角色/启停/口令变更 → 吊销全部旧会话（OWASP：必须旋转）
            sensitive = password_changed or (
                ("role" in payload and payload["role"] != old_role)
                or ("active" in payload and payload["active"] != old_active)
                or ("custom_permissions" in payload and payload["custom_permissions"] != old_permissions)
                or ("project_ids" in payload and payload["project_ids"] != old_project_ids)
            )
            if sensitive:
                revoked = session_service.revoke_user_sessions(user_id)
                if revoked:
                    write_audit(current, "auth:sessions_revoked", user_id, "user",
                                f"权限/口令变更，吊销 {revoked} 个会话", request=request)
                # 改的是自己：当前会话也已吊销，补签一个并换 cookie
                if user_id == current["id"] and not password_changed:
                    issued = session_service.issue_session(
                        user_id, ip=_client_ip(request), ua=_user_agent(request))
                    session_service.set_session_cookie(response, issued["token"])

            # 权限变更审计
            if "project_ids" in payload and payload["project_ids"] != old_project_ids:
                added = set(payload["project_ids"]) - set(old_project_ids)
                removed = set(old_project_ids) - set(payload["project_ids"])
                detail_parts = []
                if added:
                    detail_parts.append(f"添加项目: {list(added)}")
                if removed:
                    detail_parts.append(f"移除项目: {list(removed)}")
                write_audit(
                    current, "permission:grant" if added else "permission:revoke",
                    user_id, "user",
                    "; ".join(detail_parts),
                    request=request,
                )

            if "role" in payload and payload["role"] != old_role:
                write_audit(
                    current, "user:update", user_id, "user",
                    f"角色变更: {old_role} → {payload['role']}",
                    request=request,
                )
            else:
                write_audit(
                    current, "user:update", user_id, "user",
                    f"更新用户 {u.get('name', user_id)}",
                    request=request,
                )

            if "email" in payload and str(u.get("email") or "").strip().lower() != old_email:
                write_audit(current, "user:update_email", user_id, "user",
                            "更新用户邮箱", request=request)

            return {"ok": True, "user": _public_user(u)}

    raise HTTPException(status_code=404, detail="用户不存在")


@router.delete("/api/auth/users/{user_id}")
async def delete_user(user_id: str, request: Request):
    """删除用户（admin 专属）+ 审计。"""
    current = get_current_user(request)
    if not has_permission(current, "user:manage"):
        raise HTTPException(status_code=403, detail="需要权限: user:manage")

    if user_id == "admin":
        raise HTTPException(status_code=400, detail="不能删除默认 admin 用户")

    data = load_users()
    deleted = None
    new_users = []
    for u in data.get("users", []):
        if u["id"] == user_id:
            deleted = u
        else:
            new_users.append(u)
    if not deleted:
        raise HTTPException(status_code=404, detail="用户不存在")

    data["users"] = new_users
    _save_users(data)
    session_service.revoke_user_sessions(user_id)

    write_audit(
        current, "user:delete", user_id, "user",
        f"删除用户 {deleted.get('name', user_id)}",
        request=request,
    )
    return {"ok": True}


@router.get("/api/auth/users/{user_id}/projects")
async def get_user_projects(user_id: str, request: Request):
    """获取用户可见的项目列表。"""
    current = get_current_user(request)
    if not has_permission(current, "user:manage"):
        raise HTTPException(status_code=403, detail="需要权限: user:manage")

    user = get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")

    all_projects = discover_projects()
    if user.get("role") == "admin" and not user.get("project_ids"):
        return {"projects": all_projects, "all": True}
    allowed = set(user.get("project_ids", []))
    return {
        "projects": [p for p in all_projects if p["name"] in allowed],
        "all": False,
    }


@router.get("/api/auth/users/{user_id}/permissions")
async def get_user_permissions_detail(user_id: str, request: Request):
    """获取用户的完整权限信息（admin 专属）。"""
    current = get_current_user(request)
    if not has_permission(current, "user:manage"):
        raise HTTPException(status_code=403, detail="需要权限: user:manage")

    user = get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")

    return get_user_permissions(user)


# ── 权限定义（公开，前端渲染用）──────────────────────────

@router.get("/api/auth/permissions")
async def list_permission_defs():
    """返回权限定义表（公开）。"""
    return {
        "permissions": PERMISSION_DEFS,
        "role_permissions": ROLE_PERMISSIONS,
    }
