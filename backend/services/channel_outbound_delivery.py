"""Persistent reply delivery for authenticated external-channel callbacks."""
from __future__ import annotations

import hashlib
import json
import datetime
import uuid

from sqlalchemy import update
from time_utils import utcnow

LEASE_SECONDS = 60


TERMINAL_RUN_STATUSES = {"done", "failed", "cancelled"}


def activate_channel_delivery(db, run, answer, terminal_status: str):
    """Atomically make a callback reply sendable after its ChatRun is terminal."""
    from models.channel_outbound_delivery import ChannelOutboundDelivery
    from models.conversation import Conversation
    from models.channel_webhook_receipt import ChannelWebhookReceipt

    if terminal_status not in TERMINAL_RUN_STATUSES:
        return None
    row = (db.query(ChannelOutboundDelivery)
           .filter_by(chat_run_id=run.id, status="waiting_for_run")
           .with_for_update().first())
    if row is None:
        return None
    conversation = db.query(Conversation).filter_by(id=row.conversation_id).first()
    can_send = (
        terminal_status in ("done", "failed")
        and answer is not None
        and answer.status in ("done", "error")
        and bool((answer.content or "").strip())
        and conversation is not None
        and conversation.archived_at is None
        and bool(conversation.channel_conversation_id)
    )
    row.status = "pending" if can_send else "cancelled"
    row.error_code = "" if can_send else (
        "conversation_archived" if conversation is None or conversation.archived_at else
        "run_cancelled" if terminal_status == "cancelled" else "no_reply"
    )
    row.updated_at = utcnow()
    if not can_send:
        receipt = db.query(ChannelWebhookReceipt).filter_by(id=row.receipt_id).first()
        if receipt is not None and receipt.status in ("admitted", "completed"):
            receipt.status = "archived" if conversation is None or conversation.archived_at else "cancelled"
            receipt.updated_at = utcnow()
    return row


def _set_receipt_delivery_status(db, receipt_id: int, status: str) -> None:
    from models.channel_webhook_receipt import ChannelWebhookReceipt

    receipt = db.query(ChannelWebhookReceipt).filter_by(id=receipt_id).first()
    if receipt is not None and receipt.status in ("admitted", "completed", "delivery_unknown"):
        receipt.status = status
        receipt.updated_at = utcnow()


def reconcile_expired_channel_delivery_claims(db, now=None) -> int:
    """Fence abandoned sends as unknown; an external side effect may have happened."""
    from models.channel_outbound_delivery import ChannelOutboundDelivery

    now = now or utcnow()
    expired = (db.query(ChannelOutboundDelivery).filter(
        ChannelOutboundDelivery.status == "sending",
        ChannelOutboundDelivery.lease_expires_at <= now,
    ).with_for_update().all())
    for row in expired:
        row.status = "unknown"
        row.error_code = "send_lease_expired"
        row.owner_token = None
        row.lease_expires_at = None
        row.updated_at = now
        _set_receipt_delivery_status(db, row.receipt_id, "delivery_unknown")
    return len(expired)


def claim_channel_delivery(db, delivery_id: int, owner_token: str, now=None) -> bool:
    from models.channel_outbound_delivery import ChannelOutboundDelivery

    now = now or utcnow()
    changed = db.execute(update(ChannelOutboundDelivery).where(
        ChannelOutboundDelivery.id == delivery_id,
        ChannelOutboundDelivery.status == "pending",
    ).values(status="sending", owner_token=owner_token,
             lease_expires_at=now + datetime.timedelta(seconds=LEASE_SECONDS),
             attempts=ChannelOutboundDelivery.attempts + 1,
             updated_at=now))
    db.commit()
    return changed.rowcount == 1


def _adapter(channel_type: str):
    if channel_type == "wechat":
        from services.adapters.wechat import WeChatAdapter
        return WeChatAdapter()
    if channel_type in ("feishu", "lark"):
        from services.adapters.feishu import FeishuAdapter
        return FeishuAdapter()
    if channel_type == "slack":
        from services.adapters.slack import SlackAdapter
        return SlackAdapter()
    if channel_type == "telegram":
        from services.adapters.telegram import TelegramAdapter
        return TelegramAdapter()
    if channel_type == "dingtalk":
        from services.adapters.dingtalk import DingTalkAdapter
        return DingTalkAdapter()
    raise ValueError("unsupported_channel")


def deliver_channel_outbound(delivery_id: int, session_factory=None, adapter_factory=None) -> dict:
    """Send one at-most-once reply; ambiguous provider outcomes stay unknown."""
    if session_factory is None:
        from database import SessionLocal
        session_factory = SessionLocal
    from models.agent import Agent
    from models.channel_config import ChannelConfig
    from models.channel_outbound_delivery import ChannelOutboundDelivery
    from models.conversation import Conversation
    from models.message import Message
    from services.encryption_service import decrypt

    db = session_factory()
    token = str(uuid.uuid4())
    try:
        row = db.query(ChannelOutboundDelivery).filter_by(id=delivery_id).first()
        if row is None:
            return {"status": "missing", "channel_message_id": None}
        if row.status != "pending":
            return {"status": row.status, "channel_message_id": row.channel_message_id}
        if not claim_channel_delivery(db, delivery_id, token):
            db.expire_all()
            row = db.query(ChannelOutboundDelivery).filter_by(id=delivery_id).first()
            return {"status": row.status if row else "missing",
                    "channel_message_id": row.channel_message_id if row else None}
        row = db.query(ChannelOutboundDelivery).filter_by(
            id=delivery_id, status="sending", owner_token=token,
        ).with_for_update().first()
        if row is None:
            return {"status": "unknown", "channel_message_id": None}
        route = db.query(ChannelConfig).filter_by(
            id=row.channel_config_id, channel_type=row.channel_type,
            status="active", enabled=True,
        ).with_for_update().first()
        conversation = db.query(Conversation).filter_by(
            id=row.conversation_id, channel_type=row.channel_type,
        ).with_for_update().first()
        answer = db.query(Message).filter_by(
            id=row.agent_message_id, conversation_id=row.conversation_id,
        ).first()
        agent = db.query(Agent).filter_by(id=conversation.agent_id).first() if conversation else None
        route_valid = (
            route is not None and conversation is not None and conversation.archived_at is None
            and bool(conversation.channel_conversation_id) and answer is not None
            and agent is not None and route.agent_id == agent.id
            and route.owner_id == conversation.owner_id
            and channel_route_fingerprint(route) == row.route_fingerprint
        )
        if not route_valid:
            row.status = "cancelled"
            row.error_code = "route_changed"
            row.owner_token = None
            row.lease_expires_at = None
            row.updated_at = utcnow()
            _set_receipt_delivery_status(
                db, row.receipt_id,
                "archived" if conversation is None or conversation.archived_at else "delivery_cancelled",
            )
            db.commit()
            return {"status": "cancelled", "channel_message_id": None}
        try:
            credentials = json.loads(decrypt(route.credentials_encrypted))
            target = decrypt(row.target_ciphertext)
        except Exception:
            row.status = "cancelled"
            row.error_code = "credential_unavailable"
            row.owner_token = None
            row.lease_expires_at = None
            row.updated_at = utcnow()
            _set_receipt_delivery_status(db, row.receipt_id, "delivery_failed")
            db.commit()
            return {"status": "cancelled", "channel_message_id": None}
        content = answer.content or ""
        # claim_channel_delivery committed `sending` already. Keep the current
        # route/conversation locks through provider I/O so archive/config edits
        # cannot slip between final validation and the external side effect.
        try:
            from services.channel_adapter import UniversalMessage
            factory = adapter_factory or _adapter
            message_id = factory(row.channel_type).send_message(
                UniversalMessage(content=content), credentials, target,
            )
        except Exception:
            row.status = "unknown"
            row.error_code = "provider_outcome_unknown"
            row.owner_token = None
            row.lease_expires_at = None
            row.updated_at = utcnow()
            _set_receipt_delivery_status(db, row.receipt_id, "delivery_unknown")
            db.commit()
            return {"status": "unknown", "channel_message_id": None}
        row.status = "sent"
        row.channel_message_id = str(message_id or "")[:256]
        row.error_code = ""
        row.owner_token = None
        row.lease_expires_at = None
        row.updated_at = utcnow()
        _set_receipt_delivery_status(db, row.receipt_id, "completed")
        db.commit()
        return {"status": "sent", "channel_message_id": row.channel_message_id}
    finally:
        db.close()


def deliver_one_pending_channel_message(session_factory=None) -> bool:
    if session_factory is None:
        from database import SessionLocal
        session_factory = SessionLocal
    from models.channel_outbound_delivery import ChannelOutboundDelivery

    db = session_factory()
    try:
        reconcile_expired_channel_delivery_claims(db)
        db.commit()
        delivery_id = (db.query(ChannelOutboundDelivery.id)
                       .filter_by(status="pending")
                       .order_by(ChannelOutboundDelivery.id.asc()).first())
        if delivery_id is None:
            return False
        delivery_id = int(delivery_id[0])
    finally:
        db.close()
    deliver_channel_outbound(delivery_id, session_factory)
    return True


def channel_route_fingerprint(config) -> str:
    """Fingerprint the active route without copying plaintext channel secrets."""
    canonical = json.dumps([
        int(config.id), config.channel_type, config.webhook_uuid,
        config.credentials_encrypted, config.status, bool(config.enabled),
    ], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
