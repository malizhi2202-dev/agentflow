"""Short-lived WebRTC signalling for the single-process local server. No audio storage."""
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException
from database import get_db
from routes.group_chat_api import actor
from routes.contact_api import pair
from services.group_conversations import list_members

router = APIRouter(prefix="/api/chat/voice")
_rooms = {}
_lock = Lock()
TTL = 18


def _scope(db, user, data):
    group, peer = data.get("group"), data.get("peer")
    if type(group) is int and group > 0 and peer is None:
        members = list_members(db, group, user)
        allowed = {m["user_id"]: (m["id"], m["membership_version"]) for m in members
                   if m["member_kind"] == "user"}
        return (user["workspace_id"], "group", group), allowed
    if isinstance(peer, str) and peer and group is None:
        owner, ids = pair(db, user, peer)
        return (user["workspace_id"], "peer", *ids), {user["id"]: owner, peer: sum(ids)-owner}
    raise HTTPException(400, "请选择群或私聊对象")


@router.get("")
def status(group: int | None = None, peer: str | None = None, user=Depends(actor), db=Depends(get_db)):
    return signal(dict(action="status", group=group, peer=peer), user, db)


@router.post("")
def signal(data: dict, user=Depends(actor), db=Depends(get_db)):
    scope, allowed = _scope(db, user, data)
    uid, action = user["id"], data.get("action")
    with _lock:
        now = monotonic()
        for key, room in list(_rooms.items()):
            for sid, participant in list(room.items()):
                if now-participant["seen"] > TTL or (key == scope and
                        allowed.get(participant["uid"]) != participant["version"]):
                    del room[sid]
            if not room:
                del _rooms[key]
        room = _rooms.get(scope, {})
        if action == "status":
            return {"count": len(room)}
        if action == "join":
            if uid not in allowed:
                raise HTTPException(403, "无权加入")
            if any(p["uid"] == uid for p in room.values()):
                raise HTTPException(409, "已在通话中，请先挂断或等待旧连接释放")
            if len(room) >= 6:
                raise HTTPException(409, "语音房间已满，最多 6 位真人")
            sid = token_urlsafe(18)
            room[sid] = dict(uid=uid, version=allowed[uid], seen=now, inbox={}, muted=False)
            _rooms[scope] = room
            return {"sid": sid}
        sid = data.get("sid")
        me = room.get(sid) if isinstance(sid, str) else None
        if not me or me["uid"] != uid:
            raise HTTPException(410, "通话已结束，请重新加入")
        if action == "leave":
            del room[sid]
            return {"ok": True}
        if action == "signal":
            target, kind, sdp = data.get("to"), data.get("kind"), data.get("sdp")
            if not isinstance(target,str) or target not in room or target == sid:
                raise HTTPException(409, "对方已退出")
            if kind != ("offer" if sid < target else "answer") or not isinstance(sdp,str) or len(sdp)>65536:
                raise HTTPException(400, "无效音频协商")
            media = [line for line in sdp.splitlines() if line.startswith("m=")]
            if len(media)!=1 or not media[0].startswith("m=audio "):
                raise HTTPException(400, "仅支持音频通话")
            room[target]["inbox"][sid] = {"from": sid, "type": kind, "sdp": sdp}
            return {"ok": True}
        if action != "poll":
            raise HTTPException(400, "无效通话操作")
        me.update(seen=now, muted=data.get("muted") is True)
        signals = [msg for source, msg in me["inbox"].items() if source in room]
        me["inbox"].clear()
        return {"signals": signals, "peers": [
            {"id": key, "uid": p["uid"], "muted": p["muted"]}
            for key,p in room.items() if key != sid]}
