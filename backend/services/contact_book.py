"""Contacts grant no additional access. Resolve aliases only inside an authorized candidate set."""
import hashlib
import unicodedata
from fastapi import HTTPException
from sqlalchemy import or_
from models.contact import ContactPreference
from models.agent import Agent
from models.user import AppUser
from models.workspace import WorkspaceMember
from services.group_conversations import list_groups
from services.chat_agent_access import can_invoke_chat_agent


def normalize(text):
    return unicodedata.normalize("NFKC", text).strip().casefold()


def alias_hash(text):
    return hashlib.sha256(normalize(text).encode()).hexdigest() if text else None


def member(db, actor, uid=None, lock=False):
    query = db.query(WorkspaceMember).join(AppUser, AppUser.id == WorkspaceMember.user_id).filter(
        WorkspaceMember.user_id == (uid or actor["id"]), AppUser.active.is_(True),
        WorkspaceMember.workspace_id == actor["workspace_id"])
    if lock:
        query = query.with_for_update().populate_existing()
    row = query.first()
    if not row or (uid is not None and (row.user_id != uid or uid == actor["id"])):
        raise HTTPException(404, "联系人不可用")
    return row


def preferences(db, actor):
    return {r.target: r for r in db.query(ContactPreference).join(WorkspaceMember,
        WorkspaceMember.id == ContactPreference.owner_member_id).filter(
            WorkspaceMember.workspace_id == actor["workspace_id"], WorkspaceMember.user_id == actor["id"])}


def directory(db, actor):
    from routes.chat_api import _chat_agent_visibility_clause
    prefs = preferences(db, actor)
    result = []

    def add(kind, ref, name, category):
        key = f"{kind}:{ref}"
        pref = prefs.get(key)
        result.append(dict(key=key, kind=kind, ref=str(ref), name=name, category=category,
                           remark=pref.remark if pref else "", alias=pref.alias if pref else "",
                           favorite=bool(pref and pref.favorite)))

    for uid, name in db.query(AppUser.id, AppUser.name).join(WorkspaceMember,
            WorkspaceMember.user_id == AppUser.id).filter(WorkspaceMember.workspace_id == actor["workspace_id"],
            AppUser.active.is_(True), AppUser.id != actor["id"]).order_by(AppUser.name, AppUser.id):
        add("user", uid, name or uid, "工作区成员")
    for a in db.query(Agent).filter(_chat_agent_visibility_clause(actor),
            or_(Agent.workspace_id.is_(None), Agent.workspace_id == actor["workspace_id"]),
            Agent.status.notin_(["disabled","archived"])).order_by(Agent.name, Agent.id):
        if can_invoke_chat_agent(db, a, actor, actor["workspace_id"]):
            category = "我的 Agent" if a.owner_id == actor["id"] else (
                "共享 Agent" if a.visibility == "public" or a.system_key else "管理范围内的 Agent")
            add("agent", a.id, a.name, category)
    for group in list_groups(db, actor):
        add("group", group["id"], group["title"], "我的群聊")
    return result
