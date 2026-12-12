"""Self-service account pairing and private dialogue. No Agent ownership is implied."""
import json
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models.personal_channel import PersonalChannel, PersonalBot
from services.personal_channels import KEYS
from services import personal_oauth
from services.adapters.wechat import WeChatOAuth
from services.encryption_service import encrypt, decrypt
from services.personal_channels import PROVIDERS, config, digest, parse, deliver
from services.personal_assistant import Dialogue
from services.workspaces import user_in_workspace

router = APIRouter()


def caller(request, db, uid=None):
    u = getattr(request.state, "user", None)
    if not u:
        raise HTTPException(401, "请登录")
    if uid and uid != u["id"] and u.get("role") != "admin":
        raise HTTPException(403, "无权管理其他用户")
    return user_in_workspace(db, u, request.headers.get("X-Workspace-ID"))


def find(db, uid, provider, workspace, *, create=True):
    if provider not in (*PROVIDERS, "web"):
        raise HTTPException(404, "未知渠道")
    row = db.query(PersonalChannel).filter_by(user_id=uid, provider=provider).with_for_update().first()
    if not row and create:
        row = PersonalChannel(user_id=uid, provider=provider, workspace_id=workspace, generation=secrets.token_hex(16))
        db.add(row)
        db.flush()
    return row


def clear(row):
    row.state = row.credentials = row.pair_hash = row.sender_hash = None
    row.generation = secrets.token_hex(16)
    row.expires = 0


@router.put("/api/personal-channels/bots/{provider}")
def save_bot(provider: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = caller(request, db)
    if user.get("role") != "admin" or provider not in KEYS:
        raise HTTPException(403, "需要管理员权限")
    if not all(isinstance(payload.get(k), str) and 0 < len(payload[k].strip()) <= 512 for k in KEYS[provider]):
        raise HTTPException(400, "请完整填写机器人配置")
    values = {k: payload[k].strip() for k in KEYS[provider]}
    values.update(personal_oauth.settings(provider, payload))
    db.merge(PersonalBot(provider=provider, credentials=encrypt(json.dumps(values))))
    # A new enterprise app defines a new external identity namespace.
    for row in db.query(PersonalChannel).filter_by(provider=provider).with_for_update().all():
        clear(row)
    db.commit()
    return {"ok": True}


@router.get("/api/personal-channels/users/{uid}")
def bindings(uid: str, request: Request, db: Session = Depends(get_db)):
    user = caller(request, db, uid)
    rows = {r.provider: r for r in db.query(PersonalChannel).filter_by(user_id=uid)}
    configs = {p: config(p, db) for p in PROVIDERS}
    return {"self": uid == user["id"], "workspace": user["workspace_id"], "items": [
        {"provider": name, "configured": all(configs[name].values()),
         "qr_ready": name == "wechat" or bool(configs[name].get("public_origin")),
         "enabled": name not in rows or rows[name].enabled,
         "bound": name in rows and bool(rows[name].sender_hash),
         "workspace": rows[name].workspace_id if name in rows else None}
        for name in PROVIDERS]}


@router.post("/api/personal-channels/users/{uid}/{provider}")
def manage(uid: str, provider: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    from auth import get_user
    u = caller(request, db, uid)
    if provider not in PROVIDERS or not get_user(uid):
        raise HTTPException(404, "渠道或用户不存在")
    op = payload.get("action")
    row = find(db, uid, provider, u["workspace_id"])
    if op in ("enable", "disable") and u.get("role") == "admin":
        row.enabled = op == "enable"
        if not row.enabled:
            clear(row)
    elif op == "unbind":
        clear(row)
    elif op == "pair" and uid == u["id"] and provider != "wechat":
        if not row.enabled or row.sender_hash or not all(config(provider, db).values()):
            raise HTTPException(409, "请检查渠道开关、已有绑定及机器人配置")
        clear(row)
        code = secrets.token_hex(8).upper()
        row.pair_hash = digest(provider, code)
        row.workspace_id = u["workspace_id"]
        row.expires = int(time.time()) + 300
        db.commit()
        return {"code": code}
    else:
        raise HTTPException(403, "仅本人可以配对，管理员可以管理渠道开关")
    db.commit()
    return {"ok": True}


@router.post("/api/personal-channels/chat")
def preview(payload: dict, request: Request, db: Session = Depends(get_db)):
    u = caller(request, db)
    row = find(db, u["id"], "web", u["workspace_id"])
    if row.workspace_id != u["workspace_id"]:
        clear(row)
        row.workspace_id = u["workspace_id"]
    dialog = Dialogue(db, row)
    result = dialog.handle(str(payload.get("text", "")))
    dialog.save()
    db.commit()
    return {"reply": result}


@router.post("/api/personal-channels/wechat/oauth/start")
def qr_start(request: Request, db: Session = Depends(get_db)):
    u = caller(request, db)
    uid, wid = u["id"], u["workspace_id"]
    row = find(db, uid, "wechat", wid)
    if not row.enabled or row.sender_hash:
        raise HTTPException(409, "渠道已绑定或停用")
    clear(row)
    generation = row.generation
    row.workspace_id = wid
    db.commit()
    provider = WeChatOAuth()
    try:
        result = provider.start_oauth()
    except Exception:
        raise HTTPException(502, "获取微信二维码失败，请检查网络") from None
    row = db.query(PersonalChannel).filter_by(generation=generation, user_id=uid,
                                             provider="wechat", enabled=True).with_for_update().first()
    if not row:
        raise HTTPException(409, "配对已取消")
    row.credentials = encrypt(json.dumps({"ticket": provider.ticket, "base": provider.base}))
    row.pair_hash = digest("wechat", result.device_code)
    row.expires = int(time.time()) + 300
    db.commit()
    return vars(result)


def poll(request, db, code, pin=None):
    u = caller(request, db)
    scope = dict(user_id=u["id"], workspace_id=u["workspace_id"], enabled=True,
                 provider="wechat", pair_hash=digest("wechat", code))
    row = db.query(PersonalChannel).filter_by(**scope).first()
    if not row or row.expires <= time.time():
        return {"status": "expired"}
    provider = WeChatOAuth()
    pending = json.loads(decrypt(row.credentials))
    provider.base, provider.ticket = pending["base"], pending["ticket"]
    db.rollback()
    try:
        result = provider.poll_oauth(code, pin)
    except Exception:
        return {"status": "error", "error_detail": "授权查询失败，请重新扫码"}
    row = db.query(PersonalChannel).filter_by(**scope).with_for_update().first()
    if not row or row.expires <= time.time():
        return {"status": "expired"}
    if result.status == "authorized":
        creds = result.credentials
        row.credentials = encrypt(json.dumps(creds))
        row.sender_hash = digest("wechat", creds["ilink_user_id"])
        row.pair_hash = None
        row.expires = 0
    elif provider.base != pending["base"]:
        row.credentials = encrypt(json.dumps({**pending, "base": provider.base}))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"status": "error", "error_detail": "该微信已绑定其他用户"}
    return {"status": result.status, "error_detail": result.error_detail}


@router.get("/api/personal-channels/wechat/oauth/poll")
def qr_poll(device_code: str, request: Request, db: Session = Depends(get_db)):
    return poll(request, db, device_code)


@router.post("/api/personal-channels/wechat/oauth/verify")
def qr_verify(payload: dict, request: Request, db: Session = Depends(get_db)):
    pin = str(payload.get("verify_code", ""))
    if not pin.isascii() or not pin.isdigit() or len(pin) > 12:
        raise HTTPException(400, "请输入微信显示的数字")
    return poll(request, db, payload.get("device_code"), pin)


@router.post("/api/personal-channels/{provider}/scan")
def scan(provider: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = caller(request, db)
    if provider not in personal_oauth.PROVIDERS:
        raise HTTPException(404, "未知渠道")
    cfg = config(provider, db)
    if not cfg.get("public_origin"):
        raise HTTPException(409, "请管理员配置扫码授权域名")
    row = find(db, user["id"], provider, user["workspace_id"])
    if not row.enabled or row.sender_hash:
        raise HTTPException(409, "渠道已停用或已经绑定")
    action = payload.get("action")
    if action == "start":
        clear(row)
        state, url = personal_oauth.authorize(provider, cfg)
        row.workspace_id = user["workspace_id"]
        row.pair_hash = digest("oauth", provider, state)
        row.expires = int(time.time()) + 300
        result = {"url": url, "ticket": row.generation}
        db.commit()
        return result
    if (row.workspace_id != user["workspace_id"] or row.generation != payload.get("ticket")
            or row.expires <= time.time()):
        return {"status": "expired"}
    if action == "cancel":
        clear(row)
        db.commit()
        return {"status": "expired"}
    if not row.credentials:
        return {"status": "pending"}
    identity = json.loads(decrypt(row.credentials))
    if identity.get("error"):
        return {"status": "error"}
    if action != "confirm":
        return {"status": "scanned", "label": identity["label"]}
    row.sender_hash = identity["sender"]
    row.credentials, row.pair_hash, row.expires = None, None, 0
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该账号已绑定其他用户") from None
    return {"status": "bound"}


@router.post("/api/channels/personal-{provider}/callback/oauth")
def scan_callback(provider: str, payload: dict, db: Session = Depends(get_db)):
    state = payload.get("state")
    if provider not in personal_oauth.PROVIDERS or not isinstance(state, str) or len(state) > 100:
        raise HTTPException(400, "无效授权")
    row = db.query(PersonalChannel).filter_by(provider=provider, enabled=True, sender_hash=None,
        pair_hash=digest("oauth", provider, state)).with_for_update().first()
    if not row or row.expires <= time.time():
        raise HTTPException(410, "授权已失效")
    generation, uid = row.generation, row.user_id
    cfg = config(provider, db)
    row.pair_hash = None
    db.commit()
    try:
        code = payload.get("code")
        if not isinstance(code, str) or not code or len(code) > 2048:
            raise ValueError()
        identity = personal_oauth.identify(provider, cfg, code)
    except Exception:
        identity = {"error": True}
    row = db.query(PersonalChannel).filter_by(provider=provider, user_id=uid, generation=generation,
        enabled=True, sender_hash=None).with_for_update().first()
    if not row or row.expires <= time.time():
        raise HTTPException(410, "授权已失效")
    row.credentials = encrypt(json.dumps(identity))
    db.commit()
    return {"ok": not identity.get("error")}


@router.post("/api/channels/personal-{provider}/callback/inbox")
async def inbound(provider: str, request: Request):
    body = await request.body()
    if len(body) > 131072:
        raise HTTPException(413)
    try:
        packet = parse(provider, request.headers, body)
    except Exception:
        raise HTTPException(401, "消息验证失败") from None
    if "challenge" in packet:
        return packet
    if packet:
        await run_in_threadpool(deliver, provider, packet)
    return {"ok": True}
