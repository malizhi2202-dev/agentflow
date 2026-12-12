import re
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from models.user import AppUser
from models.workspace import WorkspaceMember
from sqlalchemy.exc import IntegrityError
from database import get_db
from models.contact import ContactPreference, PeerMessage
from routes.chat_api import _user, _workspace_context
from services.contact_book import alias_hash, directory, member, normalize

router = APIRouter(prefix="/api/chat", dependencies=[Depends(_workspace_context)])


@router.get("/contacts")
def contacts(request: Request, db=Depends(get_db)):
    actor = _user(request)
    member(db, actor)
    return {"items": directory(db, actor)}


@router.put("/contacts")
def save_contact(payload: dict, request: Request, db=Depends(get_db)):
    actor = _user(request)
    owner = member(db, actor, lock=True)
    target = payload.get("key")
    rows = directory(db, actor)
    if not any(r["key"] == target for r in rows):
        raise HTTPException(404, "当前工作区无法访问该联系人")
    pref = db.get(ContactPreference, (owner.id, target))
    if not pref:
        pref = ContactPreference(owner_member_id=owner.id, target=target)
        db.add(pref)
    for field, limit in (("alias",24), ("remark",48)):
        if field not in payload:
            continue
        value = payload[field]
        if not isinstance(value, str) or len(value) > limit or not value.isprintable():
            raise HTTPException(400, "请输入有效的备注或别名")
        value = value.strip()
        if field == "alias":
            key = normalize(value)
            if value and (key.isnumeric() or re.search(r"[\s@,，:：]", key) or key in (
                "all","所有人","全体成员","全员","不提及","取消","继续","确认","菜单","返回","上一步","下一页","上一页")):
                raise HTTPException(400, "请换一个别名，避开数字、分隔符和操作指令")
            if value and any(r["key"] != target and normalize(r["name"]) == key for r in rows):
                raise HTTPException(409, "别名与其他联系人重名")
            pref.alias_key = alias_hash(value)
        setattr(pref, field, value)
    if "favorite" in payload:
        if type(payload["favorite"]) is not bool:
            raise HTTPException(400, "收藏状态无效")
        pref.favorite = payload["favorite"]
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "你已将这个别名用于其他联系人") from None
    return {"ok": True}


def pair(db, actor, peer, lock=False):
    ids = {uid: member(db, actor, uid if uid != actor["id"] else None, lock).id
           for uid in sorted({actor["id"], peer})}
    if len(ids) != 2:
        raise HTTPException(400, "请选择其他成员")
    return ids[actor["id"]], sorted(ids.values())


def serialize(row, owner):
    return dict(id=row.id, mine=row.sender_id == owner, content=row.content,
                created_at=row.created_at.isoformat(timespec="seconds")+"Z")


@router.get("/peer-recent")
def recent(request: Request, db=Depends(get_db)):
    actor = _user(request)
    owner = member(db, actor).id
    latest = {}
    for own, other in ((PeerMessage.low_id, PeerMessage.high_id), (PeerMessage.high_id, PeerMessage.low_id)):
        latest.update(db.query(other, func.max(PeerMessage.id)).filter(own == owner).group_by(other).all())
    if not latest:
        return {"items": []}
    rows = db.query(WorkspaceMember.id, AppUser.id, AppUser.name, ContactPreference).join(
        AppUser, AppUser.id == WorkspaceMember.user_id).outerjoin(ContactPreference,
        (ContactPreference.owner_member_id == owner) &
        (ContactPreference.target == func.concat("user:", AppUser.id))).filter(
        WorkspaceMember.workspace_id == actor["workspace_id"], WorkspaceMember.id.in_(latest),
        AppUser.active.is_(True)).all()
    return {"items": [dict(key="user:"+uid, ref=uid, kind="user", name=name or uid, category="工作区成员",
                           favorite=bool(pref and pref.favorite), remark=pref.remark if pref else "",
                           alias=pref.alias if pref else "")
                      for mid, uid, name, pref in sorted(rows, key=lambda row: -latest[row[0]])]}


@router.get("/peer-messages")
def messages(peer: str, request: Request, before: int = 0, after: int = 0, db=Depends(get_db)):
    owner, (low, high) = pair(db, _user(request), peer)
    query = db.query(PeerMessage).filter_by(low_id=low, high_id=high)
    if before:
        query = query.filter(PeerMessage.id < before)
    if after:
        query = query.filter(PeerMessage.id > after)
    rows = query.order_by(PeerMessage.id.asc() if after else PeerMessage.id.desc()).limit(51).all()
    page = rows[:50] if after else reversed(rows[:50])
    return {"items": [serialize(row, owner) for row in page], "more": len(rows) > 50}


@router.post("/peer-messages")
def send(payload: dict, request: Request, db=Depends(get_db)):
    peer, text, key = (payload.get(k) for k in ("peer", "content", "client_id"))
    if (not isinstance(peer,str) or not peer or not isinstance(text,str) or not text.strip()
            or len(text)>4000 or not isinstance(key,str) or not re.fullmatch(r"[\w-]{8,64}", key)):
        raise HTTPException(400, "请检查收件人和消息内容")
    owner, (low, high) = pair(db, _user(request), peer, lock=True)
    row = db.query(PeerMessage).filter_by(sender_id=owner, client_id=key).with_for_update().first()
    if row:
        if (row.low_id, row.high_id, row.content) != (low, high, text):
            raise HTTPException(409, "消息已改变，请重新发送")
    else:
        row = PeerMessage(low_id=low, high_id=high, sender_id=owner, client_id=key, content=text)
        db.add(row)
        db.flush()
        db.refresh(row)
    result = serialize(row, owner)
    db.commit()
    return result
