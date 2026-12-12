"""Verified private IM events. Pair codes are one-use, credentials never go to the UI."""
import base64
import hashlib
import hmac
import json
import os
import time
from http.client import HTTPSConnection
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

import database
from models.personal_channel import PersonalChannel, PersonalEvent, PersonalBot
from services.adapters.feishu import FeishuAdapter
from services.adapters.wechat import WeChatAdapter
from services.channel_adapter import UniversalMessage
from services.encryption_service import decrypt
from services.personal_assistant import Dialogue, actor_for

PROVIDERS = ("wechat", "feishu", "dingtalk")
KEYS = {"feishu": ("app_id", "app_secret", "encrypt_key", "verification_token"),
        "dingtalk": ("app_secret",)}


def config(name, db=None):
    if name not in KEYS:
        return {}
    if db is None:
        with database.SessionLocal() as session:
            return config(name, session)
    saved = db.get(PersonalBot, name)
    if saved:
        return json.loads(decrypt(saved.credentials))
    return {k: os.getenv(f"AF_PERSONAL_{name}_{k}".upper(), "") for k in KEYS.get(name, ())}


def digest(*fields):
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def parse(provider, headers, body):
    cfg = config(provider)
    if not cfg or not all(cfg.values()):
        raise ValueError()
    raw = json.loads(body)
    if provider == "dingtalk":
        secret = cfg["app_secret"]
        ts = headers["timestamp"]
        sign = base64.b64encode(hmac.digest(secret.encode(), f"{ts}\n{secret}".encode(), "sha256")).decode()
        if abs(time.time() - int(ts)/1000) > 60 or not hmac.compare_digest(headers["sign"], sign):
            raise ValueError()
        if str(raw["conversationType"]) != "1" or raw["msgtype"] != "text":
            return {}
        url = raw["sessionWebhook"]
        parsed = urlsplit(url)
        if (parsed.scheme, parsed.netloc, parsed.path) != ("https", "oapi.dingtalk.com", "/robot/sendBySession"):
            raise ValueError()
        if not raw["senderCorpId"] or not raw["senderId"] or not raw["msgId"]:
            raise ValueError()
        legacy = digest(provider, raw["senderCorpId"], raw["senderId"])
        staff = raw.get("senderStaffId")
        if cfg.get("corp_id") and cfg["corp_id"] != raw["senderCorpId"]:
            raise ValueError()
        sender = digest(provider, raw["senderCorpId"], "staff", staff) if staff else legacy
        return dict(sender=sender, legacy=legacy,
                    event=raw["msgId"], text=raw["text"]["content"], reply=url)
    if "encrypt" in raw:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives.padding import PKCS7
        data = base64.b64decode(raw["encrypt"], validate=True)
        key = hashlib.sha256(cfg["encrypt_key"].encode()).digest()
        decoder = Cipher(algorithms.AES(key), modes.CBC(data[:16])).decryptor()
        pad = PKCS7(128).unpadder()
        raw = json.loads(pad.update(decoder.update(data[16:]) + decoder.finalize()) + pad.finalize())
    if raw.get("type") == "url_verification" and hmac.compare_digest(raw.get("token",""), cfg["verification_token"]):
        return {"challenge": raw["challenge"]}
    ts = headers["x-lark-request-timestamp"]
    nonce = headers["x-lark-request-nonce"]
    signature = hashlib.sha256((ts + nonce + cfg["encrypt_key"]).encode() + body).hexdigest()
    if abs(time.time()-int(ts)) > 60 or not hmac.compare_digest(signature, headers["x-lark-signature"]):
        raise ValueError()
    head = raw["header"]
    if head["app_id"] != cfg["app_id"] or not hmac.compare_digest(head["token"], cfg["verification_token"]):
        raise ValueError()
    if head["event_type"] != "im.message.receive_v1":
        return {}
    event = raw["event"]
    msg = event["message"]
    if msg["chat_type"] != "p2p" or msg["message_type"] != "text" or event["sender"]["sender_type"] != "user":
        return {}
    sender = event["sender"]["sender_id"]["open_id"]
    if not sender or not head["tenant_key"] or not msg["message_id"] or not msg["chat_id"]:
        raise ValueError()
    return dict(sender=digest(provider, head["tenant_key"], sender), event=msg["message_id"],
                text=json.loads(msg["content"])["text"], reply=msg["chat_id"])


def receive(provider, sender, event, text, expected=None, legacy=None):
    text = text.strip()
    now = int(time.time())
    with database.SessionLocal() as db:
        key = digest(provider, sender, event)
        if db.get(PersonalEvent, key):
            return
        query = db.query(PersonalChannel).filter_by(provider=provider, enabled=True)
        code = text.removeprefix("绑定").strip().upper()
        pairing = provider != "wechat" and text.startswith("绑定") and len(code) == 16
        if pairing:
            link = query.filter_by(pair_hash=digest(provider, code), sender_hash=None).with_for_update().first()
            if legacy and legacy != sender and query.filter_by(sender_hash=legacy).first():
                return
            if not link or link.expires < now:
                return
        else:
            link = query.filter_by(sender_hash=sender).with_for_update().first()
            if not link and legacy and legacy != sender:
                link = query.filter_by(sender_hash=legacy).with_for_update().first()
            if not link or (expected and link.generation != expected):
                return
        try:
            db.add(PersonalEvent(fingerprint=key, created=now))
            db.flush()
            if pairing:
                actor_for(db, link)
                link.sender_hash, link.pair_hash, link.expires = sender, None, 0
                result = "已绑定 AgentFlow。回复「菜单」查看可用操作，或直接说「我的群」。"
            else:
                dialogue = Dialogue(db, link)
                result = dialogue.handle(text)
                dialogue.save()
            db.commit()
            return result[:1800]
        except IntegrityError:
            db.rollback()
            return
        except HTTPException:
            db.rollback()
            return "未能完成，请检查账号、工作区、目标权限或输入内容。"


def deliver(provider, packet):
    result = receive(provider, packet["sender"], packet["event"], packet["text"], legacy=packet.get("legacy"))
    if not result:
        return
    if provider == "feishu":
        FeishuAdapter().send_message(UniversalMessage(result), config(provider), packet["reply"])
    else:
        url = urlsplit(packet["reply"])
        conn = HTTPSConnection("oapi.dingtalk.com", timeout=10)
        try:
            conn.request("POST", url.path + "?" + url.query, json.dumps({
                "msgtype": "text", "text": {"content": result}}).encode(),
                {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200 or json.loads(response.read()).get("errcode") != 0:
                raise ValueError("DingTalk delivery failed")
        finally:
            conn.close()


def wechat_updates(link_id, encrypted, data):
    with database.SessionLocal() as db:
        link = db.query(PersonalChannel).filter_by(id=link_id, enabled=True, credentials=encrypted).first()
        if not link:
            return
        generation = link.generation
    creds = json.loads(decrypt(encrypted))
    adapter = WeChatAdapter()
    for raw in data.get("msgs") or []:
        msg = adapter.parse_message(raw)
        event = raw.get("message_id") or raw.get("client_id")
        if not event or not msg.content or msg.sender_id != creds["ilink_user_id"]:
            continue
        result = receive("wechat", digest("wechat", msg.sender_id), str(event), msg.content, generation)
        if result:
            adapter.send_message(UniversalMessage(result), creds, json.dumps([msg.sender_id, raw["context_token"]]))
