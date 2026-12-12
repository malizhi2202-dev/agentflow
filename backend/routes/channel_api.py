"""渠道 API — Webhook 回调入口 + 渠道配置 CRUD."""
from time_utils import utcnow
import datetime
import json
import uuid
import hashlib
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy import update
from sqlalchemy.orm import Session
from database import get_db
from models.agent import Agent
from models.channel_config import ChannelConfig, CHANNEL_TYPES, CHANNEL_STATUSES
from models.conversation import Conversation
from models.im_binding import ImBinding
from models.channel_webhook_receipt import ChannelWebhookReceipt
from models.chat_run import ChatRun
from models.user import AppUser
import os
import time
import threading
from services.encryption_service import encrypt, decrypt
from services.chat_service import chat_service
from services.audit_service import log_audit

router = APIRouter(tags=["channels"])
CALLBACK_RECEIPT_LEASE_SECONDS = 60

CALLBACK_CREDENTIAL_UPDATE_FIELDS = {
    "feishu": frozenset({"encrypt_key", "verification_token"}),
    "lark": frozenset({"encrypt_key", "verification_token"}),
    "telegram": frozenset({"webhook_secret"}),
}


def _user(request: Request) -> dict:
    # P0-1：身份只由中间件注入（cookie > Bearer > debug 三重 opt-in）；缺省即 401
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _uid(request: Request) -> str:
    return _user(request).get("id", "admin")


def _channel_workspace(cfg: ChannelConfig) -> str:
    """Bindings are scoped to one credential set, never shared across bots."""
    return f"channel:{cfg.id}"


def _external_tenant(channel_type: str, raw: dict) -> str:
    """Return a provider workspace/tenant id when the event includes one."""
    if channel_type in ("feishu", "lark"):
        event = raw.get("event", raw)
        header = raw.get("header") or (event.get("header") if isinstance(event, dict) else {}) or {}
        value = str(header.get("tenant_key") or (event.get("tenant_key") if isinstance(event, dict) else "") or "")
    elif channel_type == "slack":
        event = raw.get("event") or {}
        authorizations = raw.get("authorizations") or []
        auth_team = authorizations[0].get("team_id") if authorizations and isinstance(authorizations[0], dict) else ""
        value = str(raw.get("team_id") or event.get("team_id") or auth_team or raw.get("enterprise_id") or "")
    elif channel_type == "dingtalk":
        value = str(raw.get("corpId") or raw.get("orgId") or "")
    else:
        value = ""
    if len(value) > 128:
        return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()
    return value


def _provider_event_id(channel_type: str, raw: dict) -> str | None:
    """Extract a provider-stable retry identifier; never synthesize it from body text."""
    value = None
    if channel_type in ("feishu", "lark"):
        header = raw.get("header") or {}
        event = raw.get("event") or {}
        value = (header.get("event_id") if isinstance(header, dict) else None) or \
            (event.get("event_id") if isinstance(event, dict) else None)
    elif channel_type == "slack":
        value = raw.get("event_id")
    elif channel_type == "wechat":
        value = raw.get("message_id") or raw.get("client_id")
    elif channel_type == "telegram":
        value = raw.get("update_id")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return None
    event_id = str(value).strip()
    if not event_id or len(event_id) > 256 or any(ord(char) < 32 for char in event_id):
        return None
    return event_id


def _reserve_callback_receipt(db: Session, cfg: ChannelConfig,
                              provider_event_id: str) -> tuple[ChannelWebhookReceipt, bool]:
    """Persist/fence a callback claim; reclaim only expired, unadmitted claims."""
    fingerprint = hashlib.sha256(provider_event_id.encode("utf-8")).hexdigest()
    now = utcnow()
    owner_token = str(uuid.uuid4())
    receipt = ChannelWebhookReceipt(
        channel_config_id=cfg.id, event_fingerprint=fingerprint, status="processing",
        owner_token=owner_token,
        lease_expires_at=now + datetime.timedelta(seconds=CALLBACK_RECEIPT_LEASE_SECONDS),
        created_at=now, updated_at=now,
    )
    db.add(receipt)
    try:
        db.commit()
        db.refresh(receipt)
        return receipt, True
    except IntegrityError:
        db.rollback()
        existing = db.query(ChannelWebhookReceipt).filter_by(
            channel_config_id=cfg.id, event_fingerprint=fingerprint,
        ).with_for_update().first()
        if existing is None:
            raise
        run_exists = db.query(ChatRun.id).filter_by(
            channel_callback_receipt_id=existing.id,
        ).first() is not None
        if (existing.status == "processing" and existing.owner_token
                and existing.lease_expires_at is not None
                and existing.lease_expires_at <= now and not run_exists):
            next_token = str(uuid.uuid4())
            claimed = db.execute(update(ChannelWebhookReceipt).where(
                ChannelWebhookReceipt.id == existing.id,
                ChannelWebhookReceipt.status == "processing",
                ChannelWebhookReceipt.owner_token == existing.owner_token,
                ChannelWebhookReceipt.lease_expires_at <= now,
            ).values(
                owner_token=next_token,
                lease_expires_at=now + datetime.timedelta(seconds=CALLBACK_RECEIPT_LEASE_SECONDS),
                updated_at=now,
            ))
            if claimed.rowcount == 1:
                db.commit()
                db.refresh(existing)
                return existing, True
        db.commit()
        return existing, False


def _finish_callback_receipt(db: Session, receipt_id: int, status: str,
                             owner_token: str | None) -> bool:
    """Finish only the pre-admission phase owned by this request's token."""
    now = utcnow()
    changed = db.execute(update(ChannelWebhookReceipt).where(
        ChannelWebhookReceipt.id == receipt_id,
        ChannelWebhookReceipt.status == "processing",
        ChannelWebhookReceipt.owner_token == owner_token,
    ).values(status=status, owner_token=None, lease_expires_at=None, updated_at=now))
    db.commit()
    return changed.rowcount == 1


def _finish_admitted_callback_receipt(db: Session, receipt_id: int, run_id: int,
                                      status: str) -> bool:
    now = utcnow()
    linked = db.query(ChatRun.id).filter_by(
        id=run_id, channel_callback_receipt_id=receipt_id,
    ).first()
    if linked is None:
        db.rollback()
        return False
    changed = db.execute(update(ChannelWebhookReceipt).where(
        ChannelWebhookReceipt.id == receipt_id,
        ChannelWebhookReceipt.status.in_(("admitted", "completed")),
    ).values(status=status, updated_at=now))
    db.commit()
    return changed.rowcount == 1


def _duplicate_callback_response(db: Session, receipt: ChannelWebhookReceipt) -> JSONResponse:
    run = db.query(ChatRun).filter_by(channel_callback_receipt_id=receipt.id).first()
    active = run is not None and run.status in ("queued", "running")
    code = 202 if receipt.status in ("processing", "pending_binding", "admitted") and (run is None or active) else 200
    body = {"ok": True, "duplicate": True, "status": receipt.status}
    if run is not None:
        body.update({"run_id": run.id, "run_status": run.status})
    return JSONResponse(status_code=code, content=body)


def _resolve_channel_binding(db: Session, cfg: ChannelConfig, channel_type: str,
                             msg, raw: dict) -> tuple[ImBinding | None, bool]:
    """Resolve sender, creating a pending row on first sight. bool means newly seen."""
    external_user_id = str(getattr(msg, "sender_id", "") or "").strip()
    if not external_user_id or len(external_user_id) > 128:
        return None, False
    workspace_id = _channel_workspace(cfg)
    external_tenant = _external_tenant(channel_type, raw)
    query = db.query(ImBinding).filter_by(
        workspace_id=workspace_id,
        external_user_id=external_user_id,
        external_tenant=external_tenant,
    )
    binding = query.first()
    if binding:
        return binding, False
    binding = ImBinding(
        workspace_id=workspace_id,
        external_user_id=external_user_id,
        external_tenant=external_tenant,
        user_id="",
        status="pending",
    )
    db.add(binding)
    try:
        db.commit()
        db.refresh(binding)
        return binding, True
    except IntegrityError:
        # Two webhook workers can see the same first event at once. The unique
        # identity constraint decides the winner; the loser reads that row.
        db.rollback()
        binding = query.first()
        return binding, False


def _channel_actor(db: Session, binding: ImBinding, cfg: ChannelConfig) -> dict | None:
    if binding.status != "bound" or not binding.user_id:
        return None
    # Channel ownership is an explicit identity claim: an external sender only
    # receives the permissions of the platform user who owns this credential.
    # Legacy cross-user bindings fail closed and must be revoked/re-paired.
    if binding.user_id != cfg.owner_id:
        return None
    row = db.query(AppUser).filter(AppUser.id == binding.user_id, AppUser.active.is_(True)).first()
    if row is None:
        return None
    agent = db.query(Agent).filter(Agent.id == cfg.agent_id).first()
    if agent is None or agent.status in ("archived", "disabled"):
        return None
    actor = row.to_dict()
    if agent.owner_id != cfg.owner_id:
        return None
    return actor


def _channel_conversation_key(cfg: ChannelConfig, channel_type: str, msg, raw: dict) -> str:
    stable_source = json.dumps([
        cfg.id, channel_type, _external_tenant(channel_type, raw),
        str(getattr(msg, "conversation_id", "") or ""),
        str(getattr(msg, "sender_id", "") or ""),
    ], ensure_ascii=False, separators=(",", ":"))
    return "external:" + hashlib.sha256(stable_source.encode("utf-8")).hexdigest()


def _channel_conversation(db: Session, cfg: ChannelConfig, channel_type: str,
                          actor_id: str, msg, raw: dict) -> Conversation:
    stable_key = _channel_conversation_key(cfg, channel_type, msg, raw)
    query = db.query(Conversation).filter_by(
        agent_id=cfg.agent_id,
        owner_id=actor_id,
        channel_type=channel_type,
        channel_conversation_id=stable_key,
    )
    conv = query.with_for_update().first()
    if conv is not None:
        if conv.archived_at is None:
            return conv
        # Older rows may have been archived before channel unbinding existed.
        # Retire that stale key before creating the new inbound session.
        conv.channel_conversation_id = None
        db.commit()
    conv = Conversation(
        agent_id=cfg.agent_id,
        owner_id=actor_id,
        channel_type=channel_type,
        channel_conversation_id=stable_key,
        title="外部渠道对话",
    )
    db.add(conv)
    try:
        db.commit()
    except IntegrityError:
        # A competing callback may have inserted this identity after our initial
        # read. Roll back the failed transaction, then use the committed winner.
        db.rollback()
        winner = query.first()
        if winner is None:
            raise
        return winner
    db.refresh(conv)
    return conv


def _require_binding_agent(db: Session, agent_id: int, owner_id: str, *,
                           enabled: bool = True, for_write: bool = False) -> None:
    query = db.query(Agent.status).filter(Agent.id == agent_id, Agent.owner_id == owner_id)
    if for_write:
        query = query.with_for_update()
    row = query.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    if enabled and row.status in ("archived", "disabled"):
        raise HTTPException(status_code=409, detail="Agent 当前不可运行")


def _get_adapter(channel_type: str):
    """动态加载适配器模块."""
    try:
        if channel_type in ("feishu", "lark"):
            # v25（R25-11）：主档六值写 lark、代码沿 feishu——同义放行共用适配器
            from services.adapters.feishu import FeishuAdapter
            return FeishuAdapter()
        elif channel_type == "wechat":
            from services.adapters.wechat import WeChatAdapter
            return WeChatAdapter()
        elif channel_type == "dingtalk":
            from services.adapters.dingtalk import DingTalkAdapter
            return DingTalkAdapter()
        elif channel_type == "slack":
            from services.adapters.slack import SlackAdapter
            return SlackAdapter()
        elif channel_type == "telegram":
            from services.adapters.telegram import TelegramAdapter
            return TelegramAdapter()
        elif channel_type == "smtp_email":
            from services.adapters.smtp_email import SMTPAdapter
            return SMTPAdapter()
        else:
            raise ValueError(f"不支持的渠道类型: {channel_type}")
    except ImportError as e:
        raise ValueError(f"渠道适配器加载失败: {channel_type} — {e}")


# ═══════════════════════════════════════════
# Webhook 回调入口
# ═══════════════════════════════════════════

@router.post("/api/channels/{channel_type}/callback/{webhook_uuid}")
async def channel_webhook(
    channel_type: str,
    webhook_uuid: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """渠道 webhook 统一回调入口."""
    # 1. 查 channel_config
    cfg = db.query(ChannelConfig).filter(
        ChannelConfig.webhook_uuid == webhook_uuid,
        ChannelConfig.channel_type == channel_type,
        ChannelConfig.status == "active",
        ChannelConfig.enabled.is_(True),
    ).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="渠道配置不存在或未激活")

    _require_binding_agent(db, cfg.agent_id, cfg.owner_id)

    # 2. 解密凭证
    try:
        credentials = json.loads(decrypt(cfg.credentials_encrypted))
    except Exception:
        raise HTTPException(status_code=500, detail="凭证解密失败")

    # 3. 获取适配器
    try:
        adapter = _get_adapter(channel_type)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # 4. 读取 body
    body = await request.body()
    headers = dict(request.headers)

    # 5. Provider verification. Channel callback paths are the sole anonymous
    # request exception in auth middleware, so a real provider credential is
    # mandatory before an external identity can be resolved.
    # Telegram authenticates with the configured webhook_secret header and is
    # made idempotent below with its persistent update_id receipt.
    supports_verified_callback = channel_type in ("feishu", "lark", "slack", "telegram")
    signature_valid = bool(supports_verified_callback and
                           adapter.validate_request(headers, body, credentials))
    if not signature_valid:
        log_audit(cfg.owner_id, cfg.owner_id, "channel_webhook_fail", str(cfg.agent_id),
                  "agent", f"channel={channel_type} reason=signature_fail",
                  request.client.host if request.client else "127.0.0.1", "error")
        raise HTTPException(status_code=401, detail="签名校验失败")

    # 6. 解析消息
    try:
        raw = json.loads(body) if body else {}
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="消息格式无效")
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="消息格式无效")

    # Feishu's URL challenge is a setup handshake, never an Agent message.
    if raw.get("type") == "url_verification":
        challenge = raw.get("challenge")
        if not isinstance(challenge, str) or not challenge:
            raise HTTPException(status_code=400, detail="验证 challenge 缺失")
        return {"challenge": challenge}

    return _receive_channel_event(db, cfg, channel_type, adapter, raw)


def _receive_channel_event(db, cfg, channel_type, adapter, raw):
    provider_event_id = _provider_event_id(channel_type, raw)
    if provider_event_id is None:
        raise HTTPException(status_code=400, detail="渠道回调缺少有效的 provider event id")
    receipt, is_new = _reserve_callback_receipt(db, cfg, provider_event_id)
    if not is_new:
        return _duplicate_callback_response(db, receipt)
    claim_token = receipt.owner_token
    if not claim_token:
        raise HTTPException(status_code=503, detail="渠道回调 claim 缺少 fencing token")

    universal_msg = adapter.parse_message(raw)
    if not getattr(universal_msg, "sender_id", "") or (
            not (getattr(universal_msg, "content", "") or "").strip()
            and not getattr(universal_msg, "attachments", [])):
        _finish_callback_receipt(db, receipt.id, "ignored", claim_token)
        return JSONResponse(status_code=200, content={"ok": True, "status": "ignored"})

    # External identity is deliberately not inferred from the channel owner.
    # The first signed event only creates a pending record; an owner must bind
    # it to an active platform user before any private context can be read.
    binding, newly_seen = _resolve_channel_binding(db, cfg, channel_type, universal_msg, raw)
    if binding is None:
        _finish_callback_receipt(db, receipt.id, "ignored", claim_token)
        return JSONResponse(status_code=200, content={"ok": True, "status": "ignored"})
    if newly_seen or binding.status != "bound":
        _finish_callback_receipt(db, receipt.id, "pending_binding", claim_token)
        return JSONResponse(status_code=202, content={
            "ok": True, "status": binding.status, "binding_id": binding.id,
        })

    actor = _channel_actor(db, binding, cfg)
    if actor is None:
        # Fail closed for revoked, inactive, stale or unauthorized identities.
        _finish_callback_receipt(db, receipt.id, "rejected", claim_token)
        raise HTTPException(status_code=403, detail="发信人未授权使用此 Agent")
    conversation = _channel_conversation(db, cfg, channel_type, actor["id"], universal_msg, raw)

    # Admission is one transaction: messages + unique ChatRun anchor + receipt
    # state. A stale predecessor cannot commit after another token takes over.
    try:
        run, user_message, agent_message = chat_service.admit_channel_callback(
            agent_id=cfg.agent_id, content=universal_msg.content,
            owner_id=actor["id"], db=db, conversation_id=conversation.id,
            receipt_id=receipt.id, claim_token=claim_token,
            channel_type=channel_type,
            target_conversation_id=(json.dumps([universal_msg.sender_id, raw["context_token"]])
                                    if channel_type == "wechat" else universal_msg.conversation_id),
        )
    except Exception as e:
        from models.channel_webhook_receipt import CallbackReceiptClaimLost
        db.rollback()
        if isinstance(e, CallbackReceiptClaimLost):
            current = db.query(ChannelWebhookReceipt).filter_by(id=receipt.id).first()
            if current is not None:
                return _duplicate_callback_response(db, current)
        _finish_callback_receipt(db, receipt.id, "failed", claim_token)
        raise HTTPException(status_code=500, detail=f"渠道消息持久化失败: {e}")

    if run.status == "queued":
        # The persistent ChatRun worker will execute it when the configured CLI
        # returns online. No transient provider send is attempted here.
        return JSONResponse(status_code=202, content={
            "ok": True, "status": "queued", "run_id": run.id,
        })

    # Execute the already-admitted run. Retries can only observe this ChatRun;
    # they never create another pair or invoke the Agent again.
    try:
        result = chat_service.send_message(
            agent_id=cfg.agent_id,
            content=universal_msg.content,
            owner_id=actor["id"],
            db=db,
            conversation_id=conversation.id,
            channel_type=channel_type,
            actor=actor,
            _resume_message_ids=(user_message.id, agent_message.id),
            _managed_online_run_id=run.id,
        )
    except Exception as e:
        db.rollback()
        _finish_admitted_callback_receipt(db, receipt.id, run.id, "failed")
        raise HTTPException(status_code=500, detail=f"Agent 处理失败: {e}")

    # Delivery ledger and ChatRun committed together. The request path tries a
    # fast send through the same claim used by the recovery worker; only one
    # path can perform the external side effect.
    from models.channel_outbound_delivery import ChannelOutboundDelivery
    # Reconcile from persisted terminal rows as a defensive idempotent step.
    # The normal ChatService wrapper activates in its terminal transaction;
    # this also closes the gap for alternate execution wrappers.
    db.expire_all()
    final_run = db.query(ChatRun).filter_by(id=run.id).first()
    if final_run is not None and final_run.status in ("done", "failed", "cancelled"):
        from models.message import Message
        from services.channel_outbound_delivery import activate_channel_delivery
        final_answer = db.query(Message).filter_by(id=final_run.agent_message_id).first()
        activate_channel_delivery(db, final_run, final_answer, final_run.status)
        db.commit()
    delivery = db.query(ChannelOutboundDelivery).filter_by(chat_run_id=run.id).first()
    if delivery is None:
        _finish_admitted_callback_receipt(db, receipt.id, run.id, "failed")
        raise HTTPException(status_code=500, detail="渠道回复投递记录缺失")
    from services.channel_outbound_delivery import deliver_channel_outbound
    outcome = deliver_channel_outbound(delivery.id, adapter_factory=_get_adapter)
    receipt_status = {
        "sent": "completed", "cancelled": "archived", "unknown": "delivery_unknown",
        "failed": "delivery_failed",
    }.get(outcome["status"])
    if receipt_status:
        _finish_admitted_callback_receipt(db, receipt.id, run.id, receipt_status)
    response_status = "archived" if outcome["status"] == "cancelled" else outcome["status"]
    return {"ok": True, "status": response_status,
            "channel_message_id": outcome.get("channel_message_id"), "run_id": run.id}


def _owned_channel_config(db: Session, agent_id: int, channel_id: int,
                          owner_id: str) -> ChannelConfig:
    cfg = db.query(ChannelConfig).filter(
        ChannelConfig.id == channel_id,
        ChannelConfig.agent_id == agent_id,
        ChannelConfig.owner_id == owner_id,
    ).first()
    if cfg is None:
        raise HTTPException(status_code=404, detail="渠道配置不存在")
    _require_binding_agent(db, agent_id, owner_id, enabled=False)
    return cfg


@router.get("/api/agents/{agent_id}/channels/{channel_id}/bindings")
def list_channel_bindings(agent_id: int, channel_id: int, request: Request,
                          db: Session = Depends(get_db)):
    """List sender identities discovered by this channel configuration."""
    cfg = _owned_channel_config(db, agent_id, channel_id, _uid(request))
    owner_active = db.query(AppUser.id).filter(
        AppUser.id == cfg.owner_id, AppUser.active.is_(True),
    ).first() is not None
    agent = db.query(Agent).filter(Agent.id == cfg.agent_id, Agent.owner_id == cfg.owner_id).first()
    agent_runnable = bool(agent and agent.status not in ("archived", "disabled"))
    rows = db.query(ImBinding).filter_by(
        workspace_id=_channel_workspace(cfg),
    ).order_by(ImBinding.created_at.desc(), ImBinding.id.desc()).all()
    result = []
    for row in rows:
        item = row.to_dict()
        item["target_available"] = bool(
            row.status == "bound" and row.user_id == cfg.owner_id
            and owner_active and agent_runnable
        )
        result.append(item)
    return result


@router.get("/api/agents/{agent_id}/channels/{channel_id}/binding-targets")
def list_channel_binding_targets(agent_id: int, channel_id: int, request: Request,
                                 db: Session = Depends(get_db)):
    """List only the active platform account that owns this channel config."""
    cfg = _owned_channel_config(db, agent_id, channel_id, _uid(request))
    owner = db.query(AppUser).filter(
        AppUser.id == cfg.owner_id, AppUser.active.is_(True),
    ).first()
    users = [] if owner is None else [{"id": owner.id, "name": owner.name or owner.id}]
    return {"users": users}


@router.put("/api/agents/{agent_id}/channels/{channel_id}/bindings/{binding_id}")
def bind_channel_identity(agent_id: int, channel_id: int, binding_id: int,
                          payload: dict, request: Request, db: Session = Depends(get_db)):
    """Bind a pending external sender to an active platform user."""
    owner_id = _uid(request)
    cfg = _owned_channel_config(db, agent_id, channel_id, owner_id)
    binding = db.query(ImBinding).filter_by(
        id=binding_id, workspace_id=_channel_workspace(cfg),
    ).with_for_update().first()
    if binding is None:
        raise HTTPException(status_code=404, detail="发信人绑定不存在")
    user_id = str(payload.get("user_id") or "").strip()
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id 不能为空")
    if user_id != cfg.owner_id:
        raise HTTPException(status_code=409, detail="外部身份只能绑定到当前渠道拥有者本人")
    target = db.query(AppUser).filter(AppUser.id == user_id, AppUser.active.is_(True)).first()
    if target is None:
        raise HTTPException(status_code=404, detail="用户不存在或已停用")
    binding.user_id = target.id
    binding.status = "bound"
    binding.updated_at = utcnow()
    db.commit()
    db.refresh(binding)
    return {"ok": True, "binding": binding.to_dict()}


@router.delete("/api/agents/{agent_id}/channels/{channel_id}/bindings/{binding_id}")
def revoke_channel_identity(agent_id: int, channel_id: int, binding_id: int,
                            request: Request, db: Session = Depends(get_db)):
    """Revoke identity while retaining the binding audit row."""
    cfg = _owned_channel_config(db, agent_id, channel_id, _uid(request))
    binding = db.query(ImBinding).filter_by(
        id=binding_id, workspace_id=_channel_workspace(cfg),
    ).with_for_update().first()
    if binding is None:
        raise HTTPException(status_code=404, detail="发信人绑定不存在")
    binding.user_id = ""
    binding.status = "revoked"
    binding.updated_at = utcnow()
    db.commit()
    return {"ok": True, "binding": binding.to_dict()}


# ═══════════════════════════════════════════
# 渠道配置 CRUD
# ═══════════════════════════════════════════

@router.get("/api/agents/{agent_id}/channels")
def list_channels(agent_id: int, request: Request, db: Session = Depends(get_db)):
    """获取 Agent 的所有渠道配置."""
    owner_id = _uid(request)
    channels = db.query(ChannelConfig).filter(
        ChannelConfig.agent_id == agent_id,
        ChannelConfig.owner_id == owner_id,
    ).order_by(ChannelConfig.created_at.desc()).all()
    return [c.to_dict() for c in channels]


@router.post("/api/agents/{agent_id}/channels")
def create_channel(agent_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """为 Agent 添加渠道配置."""
    owner_id = _uid(request)
    channel_type = payload.get("channel_type", "")
    if channel_type == "wechat":
        raise HTTPException(400, "微信需要扫码接入")
    if channel_type not in CHANNEL_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的渠道类型: {channel_type}，支持: {CHANNEL_TYPES}")

    credentials = payload.get("credentials", {})
    if not credentials:
        raise HTTPException(status_code=400, detail="渠道凭证不能为空")

    _require_binding_agent(db, agent_id, owner_id, for_write=True)
    cfg = ChannelConfig(
        agent_id=agent_id,
        owner_id=owner_id,
        channel_type=channel_type,
        credentials_encrypted=encrypt(json.dumps(credentials, ensure_ascii=False)),
        status="draft",
        webhook_uuid=uuid.uuid4().hex,
    )
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return {"ok": True, "channel": cfg.to_dict()}


@router.put("/api/agents/{agent_id}/channels/{channel_id}")
def update_channel(agent_id: int, channel_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """更新渠道配置."""
    owner_id = _uid(request)
    cfg = db.query(ChannelConfig).filter(
        ChannelConfig.id == channel_id,
        ChannelConfig.agent_id == agent_id,
        ChannelConfig.owner_id == owner_id,
    ).with_for_update().first()
    if not cfg:
        raise HTTPException(status_code=404, detail="渠道配置不存在")

    if cfg.channel_type == "wechat" and "credentials" in payload:
        raise HTTPException(400, "微信需要重新扫码")
    has_credential_updates = "credential_updates" in payload
    if has_credential_updates and "credentials" in payload:
        raise HTTPException(status_code=400, detail="credentials 与 credential_updates 不能同时提交")

    credential_updates = None
    if has_credential_updates:
        allowed_fields = CALLBACK_CREDENTIAL_UPDATE_FIELDS.get(cfg.channel_type)
        raw_updates = payload.get("credential_updates")
        if allowed_fields is None:
            raise HTTPException(status_code=400, detail="该渠道不支持单独更新回调凭证")
        if not isinstance(raw_updates, dict) or not raw_updates:
            raise HTTPException(status_code=400, detail="credential_updates 必须包含至少一个回调凭证")
        unknown_fields = set(raw_updates) - allowed_fields
        if unknown_fields:
            raise HTTPException(status_code=400, detail="只能更新该渠道的回调凭证字段")
        credential_updates = {}
        for key, value in raw_updates.items():
            if not isinstance(value, str) or not value.strip():
                raise HTTPException(status_code=400, detail=f"{key} 不能为空")
            credential_updates[key] = value.strip()

    status = payload.get("status", cfg.status)
    if status not in CHANNEL_STATUSES:
        raise HTTPException(status_code=400, detail="渠道状态无效")
    if "enabled" in payload and type(payload["enabled"]) is not bool:
        raise HTTPException(status_code=400, detail="enabled 必须是布尔值")
    enabled = payload.get("enabled", status != "disabled" if "status" in payload else cfg.enabled)
    if not enabled:
        status = "disabled"
    elif "credentials" in payload or has_credential_updates or status == "disabled":
        status = "draft"

    _require_binding_agent(db, agent_id, owner_id, enabled=enabled, for_write=True)
    if "credentials" in payload:
        cfg.credentials_encrypted = encrypt(json.dumps(payload["credentials"], ensure_ascii=False))
    elif credential_updates is not None:
        try:
            current_credentials = json.loads(decrypt(cfg.credentials_encrypted))
        except Exception as exc:
            raise HTTPException(status_code=409, detail="渠道凭证无法安全解密，请重新配置") from exc
        if not isinstance(current_credentials, dict):
            raise HTTPException(status_code=409, detail="渠道凭证格式无效，请重新配置")
        cfg.credentials_encrypted = encrypt(json.dumps(
            {**current_credentials, **credential_updates}, ensure_ascii=False,
        ))
    cfg.enabled = enabled
    cfg.status = status
    cfg.updated_at = utcnow()
    db.commit()
    db.refresh(cfg)
    return {"ok": True, "channel": cfg.to_dict()}


@router.delete("/api/agents/{agent_id}/channels/{channel_id}")
def delete_channel(agent_id: int, channel_id: int, request: Request, db: Session = Depends(get_db)):
    """删除渠道配置."""
    owner_id = _uid(request)
    cfg = db.query(ChannelConfig).filter(
        ChannelConfig.id == channel_id,
        ChannelConfig.agent_id == agent_id,
        ChannelConfig.owner_id == owner_id,
    ).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="渠道配置不存在")
    db.delete(cfg)
    db.commit()
    return {"ok": True}


@router.post("/api/agents/{agent_id}/channels/{channel_id}/test")
def test_channel(agent_id: int, channel_id: int, request: Request, db: Session = Depends(get_db)):
    """测试渠道连接."""
    owner_id = _uid(request)
    cfg = db.query(ChannelConfig).filter(
        ChannelConfig.id == channel_id,
        ChannelConfig.agent_id == agent_id,
        ChannelConfig.owner_id == owner_id,
    ).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="渠道配置不存在")
    _require_binding_agent(db, agent_id, owner_id)
    if not cfg.enabled or cfg.status == "disabled":
        raise HTTPException(status_code=409, detail="渠道已禁用，请先启用再测试连接")

    original_credentials = cfg.credentials_encrypted
    try:
        adapter = _get_adapter(cfg.channel_type)
        credentials = json.loads(decrypt(original_credentials))
        adapter.check_connection(credentials)
        info = adapter.get_channel_info()
        status = "active"
        result = {"ok": True, "channel_info": {
            "type": info.channel_type, "name": info.display_name, "icon": info.icon,
        }}
    except NotImplementedError:
        return {"ok": False, "detail": "该渠道暂不支持自动连接检测"}
    except Exception:
        status = "error"
        result = {"ok": False, "detail": "连接测试失败，请检查凭证和网络后重试"}

    _require_binding_agent(db, agent_id, owner_id, for_write=True)
    current = db.query(ChannelConfig).filter_by(
        id=channel_id, agent_id=agent_id, owner_id=owner_id,
    ).with_for_update().populate_existing().first()
    if (not current or not current.enabled or current.status == "disabled"
            or current.credentials_encrypted != original_credentials):
        raise HTTPException(status_code=409, detail="渠道配置已更改，请重新检测")
    current.status = status
    current.updated_at = utcnow()
    db.commit()
    return result


# ═══════════════════════════════════════════
# OAuth 扫码接入
# ═══════════════════════════════════════════

# 内存 OAuth state 存储 {device_code: {status, credentials?, created_at, channel_type, owner_id, agent_id}}
_oauth_states: dict = {}
_oauth_lock = threading.Lock()


def _cleanup_expired_states():
    """清理过期的 OAuth state（超过 10 分钟的条目）."""
    now = time.time()
    with _oauth_lock:
        expired = [k for k, v in _oauth_states.items() if now - v.get("created_at", 0) > 600]
        for k in expired:
            del _oauth_states[k]


def _get_oauth_provider(channel_type: str):
    """根据渠道类型获取 OAuthProvider 实例."""
    if channel_type == "wechat":
        from services.adapters.wechat import WeChatOAuth
        return WeChatOAuth()
    mock_mode = os.getenv("CHANNEL_OAUTH_MOCK", "").lower() in ("1", "true", "yes")
    if mock_mode:
        from services.oauth_mock import MockOAuthProvider
        return MockOAuthProvider()

    if channel_type == "feishu":
        from services.oauth_feishu import FeishuOAuth
        return FeishuOAuth()
    elif channel_type == "dingtalk":
        from services.oauth_dingtalk import DingTalkOAuth
        return DingTalkOAuth()
    else:
        raise HTTPException(status_code=400, detail=f"扫码接入不支持渠道类型: {channel_type}，仅支持 feishu/dingtalk/wechat")


@router.post("/api/channels/{channel_type}/oauth/start")
def oauth_start(channel_type: str, request: Request, payload: dict | None = None,
                db: Session = Depends(get_db)):
    """发起 OAuth 扫码接入 — 返回二维码 URL.

    传入 agent_id 时，授权成功后绑定该 Agent。
    """
    if channel_type not in ("feishu", "dingtalk", "wechat"):
        raise HTTPException(status_code=400, detail=f"扫码接入不支持渠道类型: {channel_type}")

    owner_id = _uid(request)
    payload = payload or {}
    agent_id = payload.get("agent_id")
    if channel_type == "wechat" and agent_id is None:
        raise HTTPException(400, "请选择 Agent")
    if agent_id is not None:
        if type(agent_id) is not int or agent_id <= 0:
            raise HTTPException(status_code=400, detail="agent_id 必须是正整数")
        _require_binding_agent(db, agent_id, owner_id)
    _cleanup_expired_states()
    if channel_type == "wechat":
        db.rollback()

    try:
        provider = _get_oauth_provider(channel_type)
        app_config = payload.get("app_config")
        result = provider.start_oauth(app_config=app_config)
    except Exception as e:
        if channel_type == "wechat":
            raise HTTPException(502, "无法获取微信二维码，请检查网络后重试") from None
        raise HTTPException(status_code=500, detail=f"OAuth 启动失败: {str(e)}")

    # 存储 OAuth state
    with _oauth_lock:
        if result.device_code in _oauth_states:
            raise HTTPException(status_code=409, detail="授权码已存在，请重新发起扫码")
        _oauth_states[result.device_code] = {
            "status": "pending",
            "created_at": time.time(),
            "channel_type": channel_type,
            "owner_id": owner_id,
            "agent_id": agent_id,
            "provider": provider,
            "poll_lock": threading.Lock(),
        }

    log_audit(
        owner_id, owner_id, "oauth_start", channel_type,
        "agent", f"device_code={result.device_code[:16]}...",
        request.client.host if request.client else "127.0.0.1",
    )

    return {
        "ok": True,
        "qr_url": result.qr_url,
        "device_code": result.device_code,
        "expires_in": result.expires_in,
    }


@router.get("/api/channels/{channel_type}/oauth/poll")
def oauth_poll(channel_type: str, device_code: str, request: Request = None, db: Session = Depends(get_db)):
    """轮询 OAuth 授权状态.

    授权成功后自动创建 channel_config 记录并标记 active。
    """
    if channel_type not in ("feishu", "dingtalk", "wechat"):
        raise HTTPException(status_code=400, detail=f"不支持渠道类型: {channel_type}")

    return _poll_owned(channel_type, device_code, request, db)


@router.post("/api/channels/wechat/oauth/verify")
def verify_wechat(payload: dict, request: Request, db: Session = Depends(get_db)):
    pin = payload.get("verify_code")
    code = payload.get("device_code")
    if not isinstance(code, str) or not isinstance(pin, str) or not (
            pin.isascii() and pin.isdigit() and len(pin) <= 12):
        raise HTTPException(400, "请输入微信显示的数字")
    return _poll_owned("wechat", code, request, db, pin)


def _poll_owned(channel_type, device_code, request, db, pin=None):
    owner_id = _uid(request)
    with _oauth_lock:
        state = _oauth_states.get(device_code)
        if not state or state["owner_id"] != owner_id or state["channel_type"] != channel_type:
            raise HTTPException(status_code=404, detail="device_code 不存在或已过期，请重新发起扫码")

    if not state["poll_lock"].acquire(blocking=False):
        raise HTTPException(status_code=429, detail="正在查询授权状态")
    try:
        return _poll_state(state, device_code, request, db, pin)
    finally:
        state["poll_lock"].release()


def _poll_state(state: dict, device_code: str, request: Request, db: Session, pin=None) -> dict:
    now = time.time()
    channel_type, owner_id = state["channel_type"], state["owner_id"]
    if now - state["created_at"] > 300:
        if state["status"] != "expired":
            log_audit(owner_id, owner_id, "oauth_expired", channel_type, "agent", "",
                      request.client.host if request.client else "127.0.0.1")
        state["status"] = "expired"
        return {"ok": True, "status": "expired"}

    if state["status"] != "pending":
        return {"ok": True, "status": state["status"], "error_detail": state.get("error_detail")}

    if now - state.get("last_poll", 0) < 1.0:
        raise HTTPException(status_code=429, detail="轮询过于频繁，请 1 秒后重试")
    state["last_poll"] = now
    agent_id = state["agent_id"]
    if agent_id is not None:
        _require_binding_agent(db, agent_id, owner_id)
    try:
        if channel_type == "wechat":
            db.rollback()
            result = state["provider"].poll_oauth(device_code, pin)
            if result.status == "need_verifycode":
                return {"ok": True, "status": result.status}
        else:
            result = state["provider"].poll_oauth(device_code)
    except Exception:
        state.update(status="error", error_detail="OAuth 授权查询失败")
        return {"ok": True, "status": "error", "error_detail": state["error_detail"]}

    if result.status == "authorized" and agent_id is not None:
        _require_binding_agent(db, agent_id, owner_id, for_write=True)
        cfg = ChannelConfig(
            agent_id=agent_id, owner_id=owner_id, channel_type=channel_type,
            credentials_encrypted=encrypt(json.dumps(result.credentials or {}, ensure_ascii=False)),
            status="active", webhook_uuid=uuid.uuid4().hex,
        )
        db.add(cfg)
        db.commit()
        state["status"] = "authorized"
        db.refresh(cfg)
        log_audit(owner_id, owner_id, "oauth_authorized", channel_type, "agent", f"channel_id={cfg.id}",
                  request.client.host if request.client else "127.0.0.1")
        return {"ok": True, "status": "authorized", "channel": cfg.to_dict()}

    state.update(status=result.status, error_detail=result.error_detail)
    if result.status in ("error", "rejected"):
        log_audit(owner_id, owner_id, f"oauth_{result.status}", channel_type, "agent", "",
                  request.client.host if request.client else "127.0.0.1",
                  "error" if result.status == "error" else "success")
    return {"ok": True, "status": result.status, "error_detail": result.error_detail}
