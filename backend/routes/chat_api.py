"""对话 API — Web 端聊天 + 会话管理."""
import asyncio
import json
import threading

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from database import SessionLocal, get_db
from time_utils import utcnow
from services.chat_service import (ArchivedConversationError, ConversationNotArchivedError,
                                   ConversationRunStopPending,
                                   conversation_unread_counts,
                                   chat_service)
from models.agent import Agent
from models.chat_event import ChatEvent
from models.conversation import Conversation
from models.message import Message
from models.chat_agent_pin import ChatAgentPin
from models.workspace import WorkspaceMember
from models.chat_run import ChatRun
from models.chat_draft_restore import ChatDraftRestore
from models.conversation_swarm import ConversationSwarm, ConversationSwarmMember
from services.chat_agent_access import can_invoke_chat_agent

_chat_suggestion_lock = threading.Lock()
_chat_suggestion_inflight: set[int] = set()
from auth import get_current_user, is_admin

CHAT_EVENT_POLL_SECONDS = 0.5


async def _chat_event_poll_sleep():
    await asyncio.sleep(CHAT_EVENT_POLL_SECONDS)


def _workspace_context(request: Request, db: Session = Depends(get_db)) -> None:
    user = get_current_user(request)
    requested = request.headers.get("X-Workspace-ID")
    if requested is None:
        requested = request.query_params.get("workspace_id")
    from services.workspaces import user_in_workspace
    request.state.workspace_user = user_in_workspace(db, user, requested)


router = APIRouter(tags=["chat"], dependencies=[Depends(_workspace_context)])


def _chat_pin_agent_dict(agent: Agent) -> dict:
    """Expose only the fields needed by the conversation-center picker."""
    return {
        "id": agent.id,
        "owner_id": agent.owner_id,
        "name": agent.name,
        "description": agent.description or "",
        "avatar_url": agent.avatar_url,
        "runtime": agent.runtime,
        "status": agent.status,
        "visibility": agent.visibility,
    }


def _chat_agent_visibility_clause(user: dict):
    ordinary = (Agent.system_key.is_(None) if is_admin(user)
                else and_(Agent.system_key.is_(None),
                          or_(Agent.owner_id == user["id"], Agent.visibility == "public")))
    return or_(ordinary, and_(Agent.system_key == "mika",
                              Agent.workspace_id == user.get("workspace_id")))


@router.get("/api/chat/pinned-agents")
def list_chat_pinned_agents(request: Request, db: Session = Depends(get_db)):
    """List this workspace's caller-owned pins that remain visible to them."""
    user = _user(request)
    workspace_id = user.get("workspace_id")
    query = (db.query(ChatAgentPin, Agent)
            .join(Agent, Agent.id == ChatAgentPin.agent_id)
            .filter(ChatAgentPin.workspace_id == workspace_id,
                    ChatAgentPin.owner_id == user["id"])
            )
    query = query.filter(_chat_agent_visibility_clause(user))
    rows = query.order_by(ChatAgentPin.position.asc(), ChatAgentPin.agent_id.asc()).limit(5).all()
    agents = [_chat_pin_agent_dict(agent) for _pin, agent in rows]
    return {"agents": agents, "total": len(agents)}


@router.put("/api/chat/pinned-agents/{agent_id}", status_code=201)
def pin_chat_agent(agent_id: int, request: Request, db: Session = Depends(get_db)):
    """Pin a visible Agent in this workspace, preserving append order and a five-pin cap."""
    user = _user(request)
    workspace_id = user.get("workspace_id")
    if not workspace_id:
        raise HTTPException(status_code=404, detail="工作区不存在")
    query = db.query(Agent).filter(Agent.id == agent_id)
    query = query.filter(_chat_agent_visibility_clause(user))
    agent = query.first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent 不存在或不可见")
    from services.workspaces import lock_workspace_for_admission
    try:
        lock_workspace_for_admission(db, workspace_id)
    except ValueError:
        db.rollback()
        raise HTTPException(status_code=404, detail="工作区不存在")
    if not db.query(WorkspaceMember.id).filter_by(
            workspace_id=workspace_id, user_id=user["id"]).with_for_update().first():
        db.rollback()
        raise HTTPException(status_code=404, detail="工作区不存在")
    agent = (db.query(Agent).filter(Agent.id == agent_id)
             .filter(_chat_agent_visibility_clause(user)).populate_existing().first())
    if agent is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="Agent 不存在或不可见")
    pin_query = db.query(ChatAgentPin).filter_by(
        workspace_id=workspace_id, owner_id=user["id"], agent_id=agent_id)
    pin = pin_query.first()
    if pin is None:
        pin_count = db.query(func.count(ChatAgentPin.id)).filter_by(
            workspace_id=workspace_id, owner_id=user["id"]).scalar() or 0
        if pin_count >= 5:
            db.rollback()
            raise HTTPException(status_code=409, detail="每个工作区最多固定 5 个 Agent")
        position = (db.query(func.max(ChatAgentPin.position)).filter_by(
            workspace_id=workspace_id, owner_id=user["id"]).scalar() or 0) + 1
        db.add(ChatAgentPin(workspace_id=workspace_id, owner_id=user["id"], agent_id=agent_id,
                            position=position, created_at=utcnow()))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            pin = db.query(ChatAgentPin).filter_by(
                workspace_id=workspace_id, owner_id=user["id"], agent_id=agent_id).first()
            if pin is None:
                raise
    return {"ok": True, "agent": _chat_pin_agent_dict(agent)}


@router.delete("/api/chat/pinned-agents/{agent_id}", status_code=204)
def unpin_chat_agent(agent_id: int, request: Request, db: Session = Depends(get_db)):
    """Remove only this user's pin, including after public access is revoked."""
    user = _user(request)
    db.query(ChatAgentPin).filter_by(workspace_id=user.get("workspace_id"),
                                    owner_id=user["id"], agent_id=agent_id).delete(
        synchronize_session=False)
    db.commit()
    return Response(status_code=204)


def _chat_sse(event: ChatEvent) -> str:
    payload = {"conversation_id": event.conversation_id, **(event.payload or {})}
    return (f"id: {event.id}\nevent: {event.event_type}\ndata: "
            f"{json.dumps(payload, ensure_ascii=False)}\n\n")


def _user(request: Request) -> dict:
    # P0-1：身份只由中间件注入（cookie > Bearer > debug 三重 opt-in）；缺省即 401
    user = getattr(request.state, "workspace_user", None) or getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _workspace_user(request: Request, db: Session) -> dict:
    """Resolve the selected workspace for chat actions that read or create tasks."""
    return _user(request)


def _conversation_in_workspace(db: Session, conversation_id: int, user: dict) -> Conversation:
    conversation = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.kind == "direct", Conversation.owner_id == user["id"],
        Conversation.workspace_id == user.get("workspace_id"),
    ).first()
    if conversation is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return conversation


@router.get("/api/chat/conversations/{conversation_id}/swarms")
def list_conversation_swarms(conversation_id: int, request: Request,
                             db: Session = Depends(get_db)):
    """List only the owner's durable swarm runs and their per-Agent state."""
    user = _user(request)
    _conversation_in_workspace(db, conversation_id, user)
    rows = (db.query(ConversationSwarm).filter_by(
        conversation_id=conversation_id, owner_id=user["id"],
        workspace_id=user.get("workspace_id"),
    ).order_by(ConversationSwarm.id.desc()).limit(20).all())
    result = []
    for swarm in rows:
        members = (db.query(ConversationSwarmMember).filter_by(swarm_id=swarm.id)
                   .order_by(ConversationSwarmMember.ordinal.asc()).all())
        item = swarm.to_dict()
        item["members"] = [member.to_dict() for member in members]
        result.append(item)
    return {"swarms": result}


@router.post("/api/chat/discussion-recommendations")
def recommend_discussion(payload: dict, request: Request, db: Session = Depends(get_db)):
    from services.discussion_recommendations import recommend
    user = _user(request)
    content = payload.get('content')
    agent_id = payload.get('agent_id')
    if not isinstance(content, str) or not 1 <= len(content.strip()) <= 4000 or type(agent_id) is not int:
        raise HTTPException(400, '推荐请求参数无效')
    context = ''
    if payload.get('conversation_id') is not None:
        cid = payload['conversation_id']
        if type(cid) is not int:
            raise HTTPException(400, '会话编号无效')
        conv = _conversation_in_workspace(db, cid, user)
        rows = db.query(Message).filter_by(conversation_id=conv.id, role='user').order_by(Message.id.desc()).limit(3).all()
        context = '\n'.join(row.content[:1500] for row in rows)
    return recommend(db, user, agent_id, content, context)


@router.get("/api/chat/conversations/{conversation_id}/draft-restores")
def list_chat_draft_restores(conversation_id: int, request: Request, db: Session = Depends(get_db)):
    """List only this owner's durable prompts recovered after stopping a run."""
    user = _user(request)
    _conversation_in_workspace(db, conversation_id, user)
    rows = (db.query(ChatDraftRestore).filter_by(owner_id=user["id"],
            conversation_id=conversation_id)
            .order_by(ChatDraftRestore.created_at.asc(), ChatDraftRestore.id.asc()).all())
    return {"restores": [{"id": row.id, "content": row.content,
                           "created_at": row.created_at.isoformat()} for row in rows]}


@router.delete("/api/chat/conversations/{conversation_id}/draft-restores/{restore_id}", status_code=204)
def consume_chat_draft_restore(conversation_id: int, restore_id: int,
                               request: Request, db: Session = Depends(get_db)):
    """Consume a restored draft only after the owner has put it in their editor."""
    user = _user(request)
    _conversation_in_workspace(db, conversation_id, user)
    db.query(ChatDraftRestore).filter_by(id=restore_id, owner_id=user["id"],
                                        conversation_id=conversation_id).delete(
        synchronize_session=False)
    db.commit()
    return Response(status_code=204)


def _pending_chat_query(db: Session, user: dict):
    """Scope queue summaries to the caller's workspace and currently visible Agent."""
    query = (db.query(ChatRun, Conversation)
             .join(Conversation, Conversation.id == ChatRun.conversation_id)
             .join(Agent, Agent.id == func.coalesce(ChatRun.agent_id, Conversation.agent_id))
             .filter(
                 Conversation.kind == "direct", Conversation.owner_id == user["id"],
                 Conversation.workspace_id == user.get("workspace_id"),
                 ChatRun.status.in_(("queued", "running")),
             ))
    query = query.filter(_chat_agent_visibility_clause(user))
    return query


@router.get("/api/chat/conversations/{conversation_id}/pending-runs")
def get_conversation_pending_runs(conversation_id: int, request: Request,
                                  db: Session = Depends(get_db)):
    """Return a private session queue head and FIFO follow-up input content."""
    user = _user(request)
    conversation = _conversation_in_workspace(db, conversation_id, user)
    active_runs = db.query(ChatRun).filter(
        ChatRun.conversation_id == conversation.id,
        ChatRun.status == "running",
    ).order_by(ChatRun.id.asc()).all()
    queued_runs = db.query(ChatRun).filter(
        ChatRun.conversation_id == conversation.id,
        ChatRun.status == "queued",
    ).order_by(ChatRun.priority.desc(), ChatRun.id.asc()).all()
    runs = active_runs + queued_runs
    if not runs:
        return {"conversation_id": conversation.id, "head": None, "queued": [], "total": 0}

    head = runs[0]
    head_message = db.query(Message).filter(
        Message.id == head.user_message_id,
        Message.conversation_id == conversation.id,
        Message.role == "user",
    ).first()
    wait_reason = None
    if head.status == "queued":
        agent_id = head.agent_id or conversation.agent_id
        agent = db.query(Agent).filter(Agent.id == agent_id).first()
        from services import runtime_exec
        if (agent is not None and head.execution_mode == "runtime_exec"
                and not runtime_exec.enabled(head.runtime_name)):
            wait_reason = "runtime_disabled"
        elif (agent is not None and head.execution_mode == "runtime_exec"):
            from services.chat_queue import runtime_is_offline
            if runtime_is_offline(db, agent):
                wait_reason = "runtime_offline"
        if wait_reason is None:
            wait_reason = "queued"

    queued = []
    for run in runs[1:]:
        if run.status != "queued":
            continue
        message = db.query(Message).filter(
            Message.id == run.user_message_id,
            Message.conversation_id == conversation.id,
            Message.role == "user",
        ).first()
        queued.append({
            "run_id": run.id,
            "status": run.status,
            "agent_id": run.agent_id or conversation.agent_id,
            "user_message_id": run.user_message_id,
            "content": message.content if message is not None else "",
            "created_at": run.created_at.isoformat() if run.created_at else None,
        })
    return {
        "conversation_id": conversation.id,
        "head": {
            "run_id": head.id,
            "status": head.status,
            "stop_requested": head.cancel_requested_at is not None,
            "wait_reason": wait_reason,
            "user_message_id": head.user_message_id,
            "agent_message_id": head.agent_message_id,
            "content": head_message.content if head_message is not None else "",
        },
        "queued": queued,
        "total": 1 + len(queued),
    }


@router.delete("/api/chat/conversations/{conversation_id}/pending-runs", status_code=204)
def clear_conversation_pending_runs(conversation_id: int, request: Request,
                                   db: Session = Depends(get_db)):
    """Clear queued follow-ups, preserving a running or unclaimed positional head."""
    from services.chat_queue import clear_queued_chat_followups

    user = _user(request)
    conversation = _conversation_in_workspace(db, conversation_id, user)
    if conversation.channel_type != "web":
        raise HTTPException(status_code=409, detail="仅支持 Web 对话队列")
    if conversation.archived_at is not None:
        raise HTTPException(status_code=409, detail="已归档会话不能调整队列")
    cleared = clear_queued_chat_followups(db, conversation_id, user["id"])
    if cleared is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return Response(status_code=204)


@router.get("/api/chat/pending-runs")
def list_pending_chat_runs(request: Request, db: Session = Depends(get_db),
                           offset: int = Query(default=0, ge=0),
                           limit: int = Query(default=20, ge=1, le=100)):
    """List pending chat runs without message bodies or attachment payloads."""
    user = _user(request)
    query = _pending_chat_query(db, user)
    total = query.with_entities(func.count(ChatRun.id)).scalar() or 0
    rows = query.order_by(ChatRun.priority.desc(), ChatRun.id.asc()).offset(offset).limit(limit).all()
    return {
        "items": [{
            "run_id": run.id,
            "conversation_id": conversation.id,
            "status": run.status,
            "created_at": run.created_at.isoformat() if run.created_at else None,
        } for run, conversation in rows],
        "offset": offset,
        "limit": limit,
        "total": total,
    }


@router.get("/api/chat/pending-runs/has-any")
def has_pending_chat_runs(request: Request, db: Session = Depends(get_db)):
    """Check for any queue run in the caller's private workspace scope."""
    user = _user(request)
    return {"has_any": _pending_chat_query(db, user).with_entities(ChatRun.id).first() is not None}


@router.post("/api/chat/runs/{run_id}/prioritize")
def prioritize_chat_run(run_id: int, request: Request, db: Session = Depends(get_db)):
    """Move one queued follow-up ahead of other queued turns and stop the active turn."""
    from services.chat_queue import ChatStopConflict, stop_chat_run as stop

    user = _user(request)
    conversation = (db.query(Conversation)
        .join(ChatRun, ChatRun.conversation_id == Conversation.id)
        .filter(ChatRun.id == run_id, Conversation.kind == "direct", Conversation.owner_id == user["id"],
                Conversation.workspace_id == user.get("workspace_id"))
        .with_for_update().first())
    if conversation is None:
        raise HTTPException(status_code=404, detail="待处理运行不存在")
    if conversation.archived_at is not None:
        raise HTTPException(status_code=409, detail="已归档会话不能调整队列")
    if conversation.channel_type != "web":
        raise HTTPException(status_code=409, detail="仅支持 Web 对话队列")

    target = (db.query(ChatRun).filter(ChatRun.id == run_id,
        ChatRun.conversation_id == conversation.id).with_for_update().first())
    if target is None or target.status != "queued":
        raise HTTPException(status_code=409, detail="该运行已领取或已结束，不能提前")
    active = (db.query(ChatRun).filter(ChatRun.conversation_id == conversation.id,
        ChatRun.status == "running").order_by(ChatRun.id.asc()).with_for_update().first())
    if active is None or active.cancel_requested_at is not None:
        raise HTTPException(status_code=409, detail="会话当前没有可停止的运行")

    target.priority = 1
    db.query(ChatRun).filter(ChatRun.conversation_id == conversation.id,
        ChatRun.status == "queued", ChatRun.id != target.id).update(
            {ChatRun.priority: 0}, synchronize_session=False)
    try:
        stopped = stop(db, active.agent_message_id, user["id"])
    except ChatStopConflict as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if stopped is None or stopped.get("status") != "stopping":
        db.rollback()
        raise HTTPException(status_code=409, detail="当前运行已结束，请刷新队列")
    return {"run_id": target.id, "priority": 1, **stopped}


@router.post("/api/chat/conversations/{conversation_id}/suggestions/regenerate")
def regenerate_chat_suggestions(conversation_id: int, payload: dict, request: Request,
                                db: Session = Depends(get_db)):
    """Regenerate quick prompts for the latest completed reply, without a chat run."""
    from services.chat_suggestions import generate_chat_suggestions
    from services.team_service import can_invoke

    user = _workspace_user(request, db)
    conversation = _conversation_in_workspace(db, conversation_id, user)
    if conversation.channel_type != "web":
        raise HTTPException(status_code=409, detail="仅支持 Web 对话")
    if conversation.archived_at is not None:
        raise HTTPException(status_code=409, detail="已归档会话不能生成建议")
    message_id = payload.get("message_id")
    if type(message_id) is not int or message_id < 1:
        raise HTTPException(status_code=400, detail="message_id 必须是正整数")

    agent = db.query(Agent).filter(Agent.id == conversation.agent_id).first()
    if agent is None or not can_invoke(db, user, agent):
        raise HTTPException(status_code=403, detail="没有调用此 Agent 的权限")

    active_run = db.query(ChatRun.id).filter(
        ChatRun.conversation_id == conversation_id,
        ChatRun.status.in_(("queued", "running")),
    ).first()
    if active_run:
        raise HTTPException(status_code=409, detail="会话仍在运行，完成后再生成建议")

    latest = db.query(Message).filter(
        Message.conversation_id == conversation_id,
    ).order_by(Message.id.desc()).first()
    if (latest is None or latest.id != message_id or latest.role != "agent"
            or latest.status != "done" or not latest.content.strip()):
        raise HTTPException(status_code=409, detail="回复已更新或没有可用的助手回复")

    with _chat_suggestion_lock:
        if conversation_id in _chat_suggestion_inflight:
            raise HTTPException(status_code=409, detail="建议正在生成，请稍候")
        _chat_suggestion_inflight.add(conversation_id)
    try:
        recent = (db.query(Message).filter(
            Message.conversation_id == conversation_id, Message.id <= latest.id,
            Message.role.in_(("user", "agent")), Message.status == "done",
        ).order_by(Message.id.desc()).limit(6).all())
        recent.reverse()
        try:
            suggestions = generate_chat_suggestions(
                agent, [{"role": row.role, "content": row.content} for row in recent],
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail="快捷建议生成失败，请稍后重试") from exc
        # The request session may use MySQL REPEATABLE READ. Revalidate using a
        # fresh session so a turn, archive, Agent revoke, or membership change
        # during generation cannot return or persist stale suggestions.
        fresh_db = SessionLocal()
        try:
            import auth
            from services.workspaces import lock_workspace_for_admission, user_in_workspace

            current_user = auth.get_user(user["id"])
            if not current_user or not current_user.get("active", True):
                raise HTTPException(status_code=401, detail="登录状态已失效")
            try:
                current_user = user_in_workspace(
                    fresh_db, current_user, user.get("workspace_id"),
                )
            except HTTPException as exc:
                raise HTTPException(status_code=404, detail="会话不存在") from exc
            lock_workspace_for_admission(fresh_db, int(current_user.get("workspace_id") or 1))
            current_conversation = fresh_db.query(Conversation).filter_by(
                id=conversation_id, owner_id=user["id"],
                workspace_id=current_user.get("workspace_id"), channel_type="web", kind="direct",
            ).with_for_update().first()
            if current_conversation is None:
                raise HTTPException(status_code=404, detail="会话不存在")
            if current_conversation.archived_at is not None:
                raise HTTPException(status_code=409, detail="会话已归档")
            current_agent = fresh_db.query(Agent).filter_by(
                id=current_conversation.agent_id,
            ).first()
            if current_agent is None or not can_invoke(fresh_db, current_user, current_agent):
                raise HTTPException(status_code=403, detail="没有调用此 Agent 的权限")
            current_latest = fresh_db.query(Message).filter(
                Message.conversation_id == conversation_id,
            ).order_by(Message.id.desc()).first()
            active_run = fresh_db.query(ChatRun.id).filter(
                ChatRun.conversation_id == conversation_id,
                ChatRun.status.in_(("queued", "running")),
            ).first()
            if (current_latest is None or current_latest.id != message_id
                    or current_latest.role != "agent" or current_latest.status != "done"
                    or not current_latest.content.strip() or active_run):
                raise HTTPException(status_code=409, detail="会话已更新，请为最新回复重新生成建议")
            current_latest.quick_actions_json = suggestions
            fresh_db.commit()
        finally:
            fresh_db.close()
        return {"message_id": message_id, "suggestions": suggestions}
    finally:
        with _chat_suggestion_lock:
            _chat_suggestion_inflight.discard(conversation_id)


def _uid(request: Request) -> str:
    return _user(request).get("id", "admin")


def _require_task_conversation_access(db: Session, conversation_id: int, user: dict) -> None:
    """Gate internal task transcripts by their linked task's current ACL.

    A task conversation is not authorized by its project_id alone: it must map
    to exactly one WorkItemRun, and that run's task must still be visible to
    the current caller.
    """
    if conversation_id not in _visible_task_conversation_ids(db, [conversation_id], user):
        raise HTTPException(status_code=404, detail="会话不存在")


def _visible_task_conversation_ids(db: Session, conversation_ids: list[int],
                                   user: dict) -> set[int]:
    """Batch-map task conversations and apply current task visibility."""
    from models.collab import WorkItemRun
    from routes.tasks_api import _visible

    requested_ids = {int(value) for value in conversation_ids}
    if not requested_ids:
        return set()
    owned_ids = {row[0] for row in db.query(Conversation.id).filter(
        Conversation.id.in_(requested_ids), Conversation.kind == "direct", Conversation.owner_id == user["id"],
        Conversation.workspace_id == user.get("workspace_id"),
        Conversation.channel_type == "task",
    ).all()}
    if not owned_ids:
        return set()
    links: dict[int, set[int]] = {}
    for conversation_id, task_id in db.query(
            WorkItemRun.conversation_id, WorkItemRun.work_item_id).filter(
                WorkItemRun.conversation_id.in_(owned_ids),
            ).distinct().all():
        links.setdefault(conversation_id, set()).add(task_id)
    # Resolve the common grants from _visible in one query. Team, project
    # and shared access still go through the full task visibility check.
    from auth import is_admin
    from models.collab import WorkItem
    tasks = db.query(WorkItem.id, WorkItem.creator_id, WorkItem.assignee_kind, WorkItem.assignee_id).filter(
        WorkItem.workspace_id == user.get("workspace_id"),
        WorkItem.id.in_({tid for ids in links.values() for tid in ids}),
    )
    granted = {row.id for row in tasks if is_admin(user) or row.creator_id == user["id"]
               or (row.assignee_kind == "member" and row.assignee_id == user["id"])}
    visible_ids = set()
    for conversation_id in owned_ids:
        task_ids = links.get(conversation_id, set())
        if len(task_ids) != 1:
            continue
        if task_ids <= granted:
            visible_ids.add(conversation_id)
            continue
        try:
            _visible(db, user, next(iter(task_ids)))
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            continue
        visible_ids.add(conversation_id)
    return visible_ids


@router.post("/api/agents/{agent_id}/chat")
def send_chat_message(agent_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """向 Agent 发送消息；Web 客户端可选择持久入队并立即返回。"""
    content = payload.get("content", "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="消息内容不能为空")
    use_decision_model = payload.get("use_decision_model")
    if use_decision_model is not None and type(use_decision_model) is not bool:
        raise HTTPException(status_code=400, detail="use_decision_model 必须是布尔值")
    swarm_agent_ids = payload.get("swarm_agent_ids")
    if swarm_agent_ids is not None and (
            not isinstance(swarm_agent_ids, list)
            or any(type(agent_id) is not int for agent_id in swarm_agent_ids)):
        raise HTTPException(status_code=400, detail="swarm_agent_ids 必须是 Agent ID 数组")
    conversation_id = payload.get("conversation_id")
    user = _workspace_user(request, db)
    if conversation_id is not None:
        _conversation_in_workspace(db, conversation_id, user)
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not can_invoke_chat_agent(db, agent, user, user.get("workspace_id")):
        raise HTTPException(status_code=404, detail="Agent 不存在")
    if agent.status in ("archived", "disabled"):
        raise HTTPException(status_code=409, detail="Agent 当前不可运行")
    try:
        result = chat_service.send_message(
            agent_id=agent_id,
            content=content,
            owner_id=_uid(request),
            db=db,
            conversation_id=conversation_id,
            channel_type="web",
            actor=user,
            project_id=payload.get("project_id"),
            _enqueue_web=payload.get("async") is True,
            use_decision_model=use_decision_model,
            swarm_agent_ids=swarm_agent_ids,
        )
        return {"ok": True, **result}
    except ArchivedConversationError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/agents/{agent_id}/chat/capabilities")
def chat_capabilities(agent_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not can_invoke_chat_agent(db, agent, user, user.get("workspace_id")):
        raise HTTPException(status_code=404, detail="Agent 不存在")
    from services.agent_chat_tools import capabilities
    return {"capabilities": capabilities(user)}


@router.get("/api/chat/conversations")
def list_chat_conversations(request: Request, agent_id: int | None = None, db: Session = Depends(get_db),
                            project_id: int | None = None):
    """列出当前用户可见的会话；不可见任务对话不会挤掉后续 Web 会话."""
    from models.message import Message

    user = _workspace_user(request, db)
    query = db.query(Conversation).filter(
        Conversation.kind == "direct", Conversation.owner_id == user["id"],
        Conversation.workspace_id == user.get("workspace_id"),
        Conversation.channel_type.notin_(("scene", "automation")),
    )
    if agent_id:
        query = query.filter(Conversation.agent_id == agent_id)
    if project_id is not None:
        query = query.filter(Conversation.project_id == project_id)

    visible = []
    page_offset = 0
    while len(visible) < 50:
        page = (query.order_by(Conversation.pinned_at.is_(None).asc(),
                               Conversation.pinned_at.desc(), Conversation.updated_at.desc())
                .offset(page_offset).limit(50).all())
        if not page:
            break
        page_offset += len(page)
        task_ids = [row.id for row in page if row.channel_type == "task"]
        fresh = SessionLocal() if task_ids else None
        try:
            page_visible_task_ids = (_visible_task_conversation_ids(fresh, task_ids, user)
                                     if fresh is not None else set())
            # Task previews must come from the same fresh snapshot as their ACL.
            tasks = {row.id: row for row in fresh.query(Conversation).filter(
                Conversation.id.in_(page_visible_task_ids), Conversation.owner_id == user["id"],
                Conversation.channel_type == "task", Conversation.kind == "direct",
            ).all()} if page_visible_task_ids else {}

            previews = {}
            for session, ids in ((db, [c.id for c in page if c.channel_type != "task"]),
                                 (fresh, list(tasks))):
                if not ids:
                    continue
                latest = session.query(func.max(Message.id)).filter(
                    Message.conversation_id.in_(ids), Message.status != "cancelled",
                ).group_by(Message.conversation_id)
                previews.update({m.conversation_id: m for m in session.query(Message).filter(
                    Message.id.in_(latest),
                ).all()})
            for conversation in page:
                if conversation.channel_type == "task":
                    conversation = tasks.get(conversation.id)
                    if conversation is None:
                        continue
                last_message = previews.get(conversation.id)
                item = conversation.to_dict()
                item["last_message"] = last_message.to_dict() if last_message else None
                visible.append(item)
                if len(visible) == 50:
                    break
        finally:
            if fresh is not None:
                fresh.close()

        # Recheck task transcripts and derive unread counts from a fresh snapshot;
        # revoked sessions must not leak their current unread activity.
        if visible:
            fresh = SessionLocal()
            try:
                task_ids = [item["id"] for item in visible if item["channel_type"] == "task"]
                final_visible = (_visible_task_conversation_ids(fresh, task_ids, user)
                                 if task_ids else set())
                visible = [item for item in visible if item["channel_type"] != "task"
                           or item["id"] in final_visible]
                unread_counts = conversation_unread_counts(
                    fresh, [item["id"] for item in visible], owner_id=user["id"],
                    workspace_id=int(user["workspace_id"]),
                )
                for item in visible:
                    item["unread_count"] = unread_counts.get(item["id"], 0)
                    item["has_unread"] = item["unread_count"] > 0
            finally:
                fresh.close()
    return visible


@router.get("/api/project-file-operations/messages/{source_message_id}")
def get_project_file_operation(source_message_id: int, request: Request,
                               db: Session = Depends(get_db)):
    from services.project_file_operations import get_for_user
    try:
        return get_for_user(db, source_message_id, _uid(request))
    except LookupError:
        raise HTTPException(status_code=404, detail="文件操作不存在")


@router.put("/api/chat/conversations/{conversation_id}/archive")
def set_chat_conversation_archived(conversation_id: int, payload: dict, request: Request,
                                   db: Session = Depends(get_db)):
    user = _user(request)
    _conversation_in_workspace(db, conversation_id, user)
    archived = payload.get("archived")
    if type(archived) is not bool:
        raise HTTPException(status_code=400, detail="archived 必须是布尔值")
    try:
        conversation = chat_service.set_conversation_archived(
            conversation_id, _uid(request), archived, db,
        )
    except ConversationRunStopPending as exc:
        raise HTTPException(status_code=409, detail={
            "message": str(exc), "conversation_archived": True,
        })
    if conversation is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return conversation


@router.put("/api/chat/conversations/{conversation_id}/pin")
def set_chat_conversation_pinned(conversation_id: int, payload: dict, request: Request,
                                 db: Session = Depends(get_db)):
    """Pin a private session above other conversations without changing activity time."""
    user = _user(request)
    conversation = _conversation_in_workspace(db, conversation_id, user)
    pinned = payload.get("pinned")
    if type(pinned) is not bool:
        raise HTTPException(status_code=400, detail="pinned 必须是布尔值")
    conversation.pinned_at = utcnow() if pinned else None
    db.commit()
    db.refresh(conversation)
    return conversation.to_dict()


@router.post("/api/chat/conversations/{conversation_id}/read", status_code=204)
def mark_chat_conversation_read(conversation_id: int, request: Request,
                                db: Session = Depends(get_db)):
    """Advance the caller's private conversation read cursor."""
    user = _user(request)
    conversation = _conversation_in_workspace(db, conversation_id, user)
    conversation.last_read_at = utcnow()
    from services.chat_events import record_chat_event
    record_chat_event(db, conversation_id, "chat:session_read", {})
    db.commit()
    return Response(status_code=204)


@router.put("/api/chat/conversations/{conversation_id}/title")
def rename_chat_conversation(conversation_id: int, payload: dict, request: Request,
                             db: Session = Depends(get_db)):
    user = _user(request)
    _conversation_in_workspace(db, conversation_id, user)
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
        raise HTTPException(status_code=400, detail="title 必须为 1 到 120 个字符")
    conversation = chat_service.rename_conversation(
        conversation_id, _uid(request), title.strip(), db,
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return conversation


@router.put("/api/chat/conversations/{conversation_id}/default-agent")
def set_chat_default_agent(conversation_id: int, payload: dict, request: Request,
                           db: Session = Depends(get_db)):
    user = _user(request)
    conversation = _conversation_in_workspace(db, conversation_id, user)
    if conversation.channel_type != "web":
        raise HTTPException(status_code=409, detail="仅网页会话支持设置默认 Agent")
    try:
        agent_id = int(payload.get("agent_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="agent_id 无效")
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if (agent is None or agent.status in ("archived", "disabled")
            or not can_invoke_chat_agent(db, agent, user, user.get("workspace_id"))):
        raise HTTPException(status_code=404, detail="Agent 不存在或不可用")
    conversation.agent_id = agent_id
    db.commit()
    db.refresh(conversation)
    return conversation


@router.delete("/api/chat/conversations/{conversation_id}")
def delete_chat_conversation(conversation_id: int, request: Request,
                             db: Session = Depends(get_db)):
    """Hard-delete the caller's private chat after its unfinished runs stop."""
    user = _user(request)
    _conversation_in_workspace(db, conversation_id, user)
    try:
        result = chat_service.delete_conversation(conversation_id, _uid(request), db)
    except ConversationRunStopPending as exc:
        raise HTTPException(status_code=409, detail={
            "message": str(exc), "conversation_archived": True,
        })
    except ConversationNotArchivedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if result is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return result


@router.post("/api/chat/runs/{agent_message_id}/stop")
def stop_chat_run(agent_message_id: int, request: Request, db: Session = Depends(get_db)):
    from services.chat_queue import ChatStopConflict, stop_chat_run as stop
    user = _user(request)
    from models.message import Message
    conversation_id = db.query(Message.conversation_id).join(
        Conversation, Conversation.id == Message.conversation_id,
    ).filter(
        Message.id == agent_message_id, Message.role == "agent",
        Conversation.kind == "direct", Conversation.owner_id == user["id"],
        Conversation.workspace_id == user.get("workspace_id"),
    ).scalar()
    if conversation_id is None:
        raise HTTPException(status_code=404, detail="运行不存在")
    try:
        result = stop(db, agent_message_id, _uid(request))
    except ChatStopConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if result is None:
        raise HTTPException(status_code=404, detail='运行不存在')
    return result


@router.post("/api/chat/conversations")
def create_chat_conversation(payload: dict, request: Request, db: Session = Depends(get_db)):
    """创建新的对话会话."""
    agent_id = payload.get("agent_id")
    if not agent_id:
        raise HTTPException(status_code=400, detail="agent_id 不能为空")
    user = _workspace_user(request, db)
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not can_invoke_chat_agent(db, agent, user, user.get("workspace_id")):
        raise HTTPException(status_code=404, detail="Agent 不存在")
    if agent.status in ("archived", "disabled"):
        raise HTTPException(status_code=409, detail="Agent 当前不可运行")
    try:
        return chat_service.create_conversation(agent_id, _uid(request), db, channel_type="web",
                                                 project_id=payload.get("project_id"), actor=user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/api/chat/conversations/{conversation_id}/decision-model-preference")
def set_decision_model_preference(conversation_id: int, payload: dict, request: Request,
                                  db: Session = Depends(get_db)):
    """Update the private per-conversation default for chat intent triage."""
    enabled = payload.get("enabled")
    if type(enabled) is not bool:
        raise HTTPException(status_code=400, detail="enabled 必须是布尔值")
    user = _workspace_user(request, db)
    conversation = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.kind == "direct", Conversation.owner_id == user["id"],
        Conversation.workspace_id == user.get("workspace_id"),
        Conversation.channel_type == "web",
    ).with_for_update().first()
    if conversation is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    conversation.decision_model_enabled = enabled
    db.commit()
    return {"conversation_id": conversation.id,
            "decision_model_enabled": bool(conversation.decision_model_enabled)}


@router.get("/api/chat/{conversation_id}/messages")
def get_chat_messages(
    conversation_id: int,
    request: Request,
    db: Session = Depends(get_db),
    since_id: int | None = None,
    limit: int = 100,
):
    """获取对话消息历史（前端每 2s 轮询此端点）."""
    user = _workspace_user(request, db)
    conversation = _conversation_in_workspace(db, conversation_id, user)
    if conversation.channel_type == "task":
        messages = chat_service.get_messages(conversation_id, user["id"], db,
                                             since_id=since_id, limit=limit)
        # Read the payload first, then authorize against a fresh transaction so
        # a revocation cannot be hidden by this request's RR snapshot.
        fresh = SessionLocal()
        try:
            _require_task_conversation_access(fresh, conversation_id, user)
        finally:
            fresh.close()
        return messages
    return chat_service.get_messages(conversation_id, user["id"], db,
                                     since_id=since_id, limit=limit)


@router.get("/api/chat/conversations/{conversation_id}/events")
def chat_events(
    conversation_id: int,
    request: Request,
    since_id: int | None = Query(default=None, ge=0),
    max_polls: int = Query(default=120, ge=0, le=600),
    db: Session = Depends(get_db),
):
    """Private replayable lifecycle SSE. Payloads contain IDs/status only; fetch messages separately."""
    user = _workspace_user(request, db)
    owner_id = user["id"]
    conversation = db.query(Conversation).filter(
        Conversation.id == conversation_id, Conversation.kind == "direct", Conversation.owner_id == owner_id,
        Conversation.workspace_id == user.get("workspace_id"),
    ).first()
    if conversation is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    if conversation.channel_type == "task":
        _require_task_conversation_access(db, conversation_id, user)

    header_cursor = request.headers.get("last-event-id", "")
    try:
        cursor_start = since_id if since_id is not None else int(header_cursor or 0)
    except ValueError:
        cursor_start = 0
    if since_id is None and not header_cursor:
        cursor_start = db.query(func.max(ChatEvent.id)).filter(
            ChatEvent.conversation_id == conversation_id,
            ChatEvent.owner_id == owner_id,
        ).scalar() or 0

    # The stream outlives the request's initial read. Return its connection
    # now instead of holding it across every poll and client write.
    db.close()

    def current_stream_user(session):
        # The HTTP middleware and router dependency run once at handshake.
        # Re-resolve account and workspace membership for every batch/event.
        import auth
        current_user = auth.get_user(owner_id)
        if not current_user or not current_user.get("active", True):
            return None
        from services.workspaces import user_in_workspace
        try:
            current_user = user_in_workspace(
                session, current_user, user.get("workspace_id")
            )
        except HTTPException:
            return None
        current_conversation = session.query(Conversation).filter_by(
            id=conversation_id, owner_id=owner_id,
            workspace_id=current_user.get("workspace_id"), kind="direct",
        ).first()
        if current_conversation is None:
            return None
        if current_conversation.channel_type == "task":
            try:
                _require_task_conversation_access(
                    session, conversation_id, current_user
                )
            except HTTPException:
                return None
        return current_user

    def read_events(cursor: int):
        session = SessionLocal()
        try:
            if current_stream_user(session) is None:
                return None
            rows = (session.query(ChatEvent).filter(
                ChatEvent.conversation_id == conversation_id,
                ChatEvent.owner_id == owner_id,
                ChatEvent.id > cursor,
            ).order_by(ChatEvent.id.asc()).limit(200).all())
            return [(row.id, row.event_type, row.conversation_id, row.payload or {}) for row in rows]
        finally:
            session.close()

    def still_authorized():
        with SessionLocal() as authorization:
            return current_stream_user(authorization) is not None

    async def generate():
        cursor = cursor_start
        polls = 0
        while True:
            events = await asyncio.to_thread(read_events, cursor)
            if events is None:
                return
            for event_id, event_type, event_conversation_id, payload in events:
                if not await asyncio.to_thread(still_authorized):
                    return
                cursor = event_id
                body = {"conversation_id": event_conversation_id, **payload}
                yield (f"id: {event_id}\nevent: {event_type}\ndata: "
                       f"{json.dumps(body, ensure_ascii=False)}\n\n")
            if polls >= max_polls or await request.is_disconnected():
                return
            polls += 1
            await _chat_event_poll_sleep()

    return StreamingResponse(generate(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
