"""Poll only enabled WeChat accounts. Never hold a database session over getupdates."""
import asyncio
import json
import logging

import httpx
from fastapi import HTTPException

import database
from models.channel_config import ChannelConfig
from models.personal_channel import PersonalChannel
from models.memory_pipeline import MaterializationCursor
from services.adapters.wechat import SessionExpired, WeChatAdapter, request_args, unpack
from services.encryption_service import decrypt, encrypt

log = logging.getLogger(__name__)
ACTIVE = dict(channel_type="wechat", status="active", enabled=True)


def _active():
    with database.SessionLocal() as db:
        personal = {-row.id: row.credentials for row in db.query(PersonalChannel.id, PersonalChannel.credentials)
                    .filter_by(provider="wechat", enabled=True).filter(PersonalChannel.sender_hash.isnot(None),
                                                                       PersonalChannel.credentials.isnot(None))}
        return personal | {row.id: row.credentials_encrypted for row in
                db.query(ChannelConfig.id, ChannelConfig.credentials_encrypted).filter_by(**ACTIVE)}


def _cursor(key):
    with database.SessionLocal() as db:
        row = db.get(MaterializationCursor, key)
        return decrypt(row.position_json["buf"]) if row else ""


def _accept(channel_id, encrypted, key, previous, data):
    if channel_id < 0:
        from services.personal_channels import wechat_updates
        wechat_updates(-channel_id, encrypted, data)
    from routes.channel_api import _receive_channel_event, _require_binding_agent
    adapter = WeChatAdapter()
    user = json.loads(decrypt(encrypted))["ilink_user_id"]
    for raw in (data.get("msgs") or []) if channel_id > 0 else []:
        if raw.get("from_user_id") != user or not adapter.parse_message(raw).content.strip():
            continue
        with database.SessionLocal() as db:
            cfg = db.query(ChannelConfig).filter_by(id=channel_id, credentials_encrypted=encrypted, **ACTIVE).first()
            if not cfg:
                return
            _require_binding_agent(db, cfg.agent_id, cfg.owner_id)
            try:
                result = _receive_channel_event(db, cfg, "wechat", adapter, raw)
                body = result if isinstance(result, dict) else json.loads(result.body)
                if body.get("status") == "processing":
                    raise RuntimeError("Receipt still in progress")
            except HTTPException as exc:
                if exc.status_code not in (400, 403):
                    raise
    buf = data.get("get_updates_buf")
    if buf and buf != previous:
        with database.SessionLocal() as db:
            row = db.get(MaterializationCursor, key, with_for_update=True)
            if row and decrypt(row.position_json["buf"]) != previous:
                return
            db.merge(MaterializationCursor(name=key, position_json={"buf": encrypt(buf)}))
            db.commit()


def _expire(channel_id, encrypted):
    with database.SessionLocal() as db:
        if channel_id < 0:
            db.query(PersonalChannel).filter_by(id=-channel_id, credentials=encrypted).update(
                {"credentials": None, "sender_hash": None, "state": None})
        else:
            db.query(ChannelConfig).filter_by(id=channel_id, credentials_encrypted=encrypted,
                                              **ACTIVE).update({"status": "error"})
        db.commit()


async def _poll(client, channel_id, encrypted):
    import hashlib
    key = f"wechat:{channel_id}"
    if channel_id < 0:
        key += ":" + hashlib.sha256(encrypted.encode()).hexdigest()[:16]
    delay = 1
    while True:
        try:
            buf = await asyncio.to_thread(_cursor, key)
            args = request_args("getupdates", {"get_updates_buf": buf}, json.loads(decrypt(encrypted)))
            data = unpack(await client.post(**args, timeout=40))
            await asyncio.to_thread(_accept, channel_id, encrypted, key, buf, data)
            delay = 1
        except SessionExpired:
            await asyncio.to_thread(_expire, channel_id, encrypted)
            return
        except httpx.ReadTimeout:
            delay = 1
        except Exception as exc:
            log.warning("WeChat channel %s poll failed (%s)", channel_id, type(exc).__name__)
            delay = min(delay * 2, 60)
        await asyncio.sleep(delay)


async def supervise_wechat():
    tasks = {}
    async with httpx.AsyncClient() as client:
        try:
            while True:
                try:
                    active = await asyncio.to_thread(_active)
                except Exception:
                    log.warning("Cannot load WeChat channels")
                else:
                    for channel_id, (encrypted, task) in list(tasks.items()):
                        if task.done() or active.get(channel_id) != encrypted:
                            task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
                            del tasks[channel_id]
                    for channel_id, encrypted in active.items():
                        if channel_id not in tasks:
                            tasks[channel_id] = (encrypted, asyncio.create_task(_poll(client, channel_id, encrypted)))
                await asyncio.sleep(5)
        finally:
            for _, task in tasks.values():
                task.cancel()
            await asyncio.gather(*(task for _, task in tasks.values()), return_exceptions=True)
