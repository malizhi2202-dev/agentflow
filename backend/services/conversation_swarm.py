"""Admission and immutable input snapshots for user-requested chat swarms."""
from __future__ import annotations

import hashlib
import contextvars
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from models.agent import Agent
from models.conversation import Conversation
from models.conversation_swarm import ConversationSwarm, ConversationSwarmMember
from models.message import Message
from models.workspace import WorkspaceMember
from services.execution_control import ExecutionCancelled

MAX_SWARM_MEMBERS = 4
MAX_CONTEXT_CHARS = 48_000
SWARM_DEADLINE_SECONDS = 300


class SwarmDeadlineExceeded(RuntimeError):
    """The durable wall-clock deadline for a swarm run has elapsed."""


class SwarmContextRevoked(ExecutionCancelled):
    """A member result can no longer be used in the discussion summary."""


class SwarmAdmissionError(ValueError):
    """The requested swarm does not match current conversation/Agent access."""


def lock_swarm_members_for_publication(
    db: Session, *, owner_id: str, workspace_id: int,
    completed_agent_ids: list[int],
) -> None:
    """Order member revocation and final reply publication in one MySQL transaction."""
    from auth import get_user

    actor = get_user(owner_id)
    if not actor or not actor.get("active", True):
        raise SwarmContextRevoked("蜂群发起用户已停用")
    membership = (db.query(WorkspaceMember).filter_by(
        workspace_id=workspace_id, user_id=owner_id,
    ).with_for_update().one_or_none())
    if membership is None:
        raise SwarmContextRevoked("蜂群发起用户的工作区权限已收回")
    agent_ids = sorted(set(completed_agent_ids))
    if not agent_ids:
        return
    rows = (db.query(Agent).filter(Agent.id.in_(agent_ids))
            .order_by(Agent.id.asc()).with_for_update().populate_existing().all())
    if len(rows) != len(agent_ids):
        raise SwarmContextRevoked("蜂群成员权限已收回")
    for agent in rows:
        if (agent.status in ("archived", "disabled")
                or (agent.workspace_id is not None and agent.workspace_id != workspace_id)
                or (agent.owner_id != owner_id and agent.visibility != "public")):
            raise SwarmContextRevoked("蜂群成员权限已收回")


def admit_conversation_swarm(
    db: Session,
    *,
    conversation: Conversation,
    source_message: Message,
    owner_id: str,
    actor: dict,
    participant_ids: list[int],
    coordinator_agent_id: int,
    decision_model_enabled: bool = False,
) -> ConversationSwarm:
    """Persist one idempotent swarm admission under the caller's chat ACL."""
    if conversation.owner_id != owner_id or conversation.channel_type != "web":
        raise SwarmAdmissionError("蜂群仅能用于当前用户的 Web 会话")
    if actor.get("id") != owner_id or int(actor.get("workspace_id") or 0) != int(conversation.workspace_id):
        raise SwarmAdmissionError("会话工作区权限已变化")
    if (source_message.conversation_id != conversation.id or source_message.role != "user"
            or source_message.status != "done"):
        raise SwarmAdmissionError("蜂群来源消息不属于当前会话")
    if not isinstance(participant_ids, list) or not 2 <= len(participant_ids) <= MAX_SWARM_MEMBERS:
        raise SwarmAdmissionError(f"蜂群成员需选择 2 至 {MAX_SWARM_MEMBERS} 个 Agent")
    try:
        ids = [int(agent_id) for agent_id in participant_ids]
    except (TypeError, ValueError) as exc:
        raise SwarmAdmissionError("蜂群成员 ID 无效") from exc
    if any(agent_id <= 0 for agent_id in ids) or len(set(ids)) != len(ids):
        raise SwarmAdmissionError("蜂群成员不能重复")
    if int(coordinator_agent_id) not in ids:
        raise SwarmAdmissionError("汇总 Agent 必须是本轮蜂群成员")

    existing = db.query(ConversationSwarm).filter_by(
        source_user_message_id=source_message.id,
    ).with_for_update().first()
    if existing is not None:
        existing_ids = [row.agent_id for row in db.query(ConversationSwarmMember).filter_by(
            swarm_id=existing.id).order_by(ConversationSwarmMember.ordinal.asc()).all()]
        if (existing.conversation_id == conversation.id and existing.owner_id == owner_id
                and existing_ids == ids and existing.coordinator_agent_id == coordinator_agent_id):
            return existing
        raise SwarmAdmissionError("此消息已绑定不同的蜂群配置")

    from services.chat_agent_access import can_invoke_chat_agent
    visible_query = db.query(Agent).filter(Agent.id.in_(ids),
        (Agent.owner_id == owner_id) | (Agent.visibility == "public"))
    agents = visible_query.all()
    by_id = {int(agent.id): agent for agent in agents}
    if set(by_id) != set(ids):
        raise SwarmAdmissionError("包含当前用户无权调用或不存在的 Agent")
    for agent_id in ids:
        agent = by_id[agent_id]
        if not can_invoke_chat_agent(db, agent, actor, conversation.workspace_id):
            raise SwarmAdmissionError('包含当前用户无权调用的 Agent')
        if agent.status in ("archived", "disabled"):
            raise SwarmAdmissionError(f"Agent「{agent.name}」当前不可运行")
        if agent.workspace_id is not None and int(agent.workspace_id) != int(conversation.workspace_id):
            raise SwarmAdmissionError(f"Agent「{agent.name}」不属于当前工作区")

    context_rows = (db.query(Message).filter(
        Message.conversation_id == conversation.id,
        Message.id <= source_message.id,
        Message.status == "done",
        Message.role.in_(("user", "agent", "assistant")),
    ).order_by(Message.id.desc()).limit(40).all())
    context = []
    remaining = MAX_CONTEXT_CHARS
    for row in reversed(context_rows):
        value = row.content or ""
        if len(value) > remaining:
            if row.id == source_message.id:
                value = value[:remaining]
            else:
                continue
        context.append({"message_id": int(row.id), "role": row.role,
                        "agent_id": int(row.agent_id) if row.agent_id is not None else None,
                        "content": value})
        remaining -= len(value)
        if remaining <= 0:
            break
    input_text = source_message.content or ""
    digest = hashlib.sha256(input_text.encode("utf-8")).hexdigest()
    snapshot = {
        "schema_version": 1,
        "context_cutoff_message_id": int(source_message.id),
        "input_sha256": digest,
        "context_messages": context,
        "member_ids": ids,
        "coordinator_agent_id": int(coordinator_agent_id),
        "admitted_at": datetime.now(timezone.utc).isoformat(),
    }
    swarm = ConversationSwarm(
        conversation_id=conversation.id,
        source_user_message_id=source_message.id,
        owner_id=owner_id,
        workspace_id=conversation.workspace_id,
        coordinator_agent_id=coordinator_agent_id,
        status="queued",
        snapshot_json=snapshot,
        decision_model_enabled=bool(decision_model_enabled),
        max_parallel=min(3, len(ids)),
        max_steps=len(ids) + 1,
    )
    db.add(swarm)
    db.flush()
    db.add_all(ConversationSwarmMember(
        swarm_id=swarm.id, agent_id=agent_id, ordinal=ordinal,
        role="synthesizer" if agent_id == coordinator_agent_id else "analyst",
        requested_runtime=by_id[agent_id].runtime or "",
    ) for ordinal, agent_id in enumerate(ids))
    db.flush()
    return swarm


def _locked_swarm(db: Session, *, swarm_id: int, owner_id: str,
                  fencing_token: int | None = None) -> ConversationSwarm:
    row = (db.query(ConversationSwarm).filter_by(id=swarm_id, owner_id=owner_id)
           .with_for_update().first())
    if row is None:
        raise SwarmAdmissionError("蜂群运行不存在或已失去访问权限")
    if fencing_token is not None and row.fencing_token != fencing_token:
        raise SwarmAdmissionError("蜂群运行租约已被更新的 worker 接管")
    return row


def claim_swarm_lease(db: Session, *, source_message_id: int,
                      lease_owner: str, lease_expires_at) -> int | None:
    """Advance the fencing token in the same transaction as the ChatRun claim."""
    row = (db.query(ConversationSwarm).filter_by(source_user_message_id=source_message_id)
           .with_for_update().first())
    if row is None:
        return None
    row.fencing_token += 1
    row.status = "running"
    row.lease_owner = lease_owner
    row.lease_expires_at = lease_expires_at
    row.started_at = row.started_at or datetime.now(timezone.utc).replace(tzinfo=None)
    from models.chat_run import ChatRun
    chat_run = db.query(ChatRun).filter_by(user_message_id=source_message_id).first()
    if chat_run is not None:
        coordinator = db.query(ConversationSwarmMember).filter_by(
            swarm_id=row.id, agent_id=row.coordinator_agent_id,
        ).first()
        if coordinator is not None:
            coordinator.chat_run_id = chat_run.id
            coordinator.response_message_id = chat_run.agent_message_id
    return row.fencing_token


def finish_swarm_run(db: Session, *, swarm_id: int, owner_id: str,
                     fencing_token: int, status: str, summary: str | None = None,
                     error: str = "") -> bool:
    """Persist a terminal state only while this worker still owns the fence."""
    if status not in {"done", "partial", "failed", "cancelled"}:
        raise ValueError("蜂群终态无效")
    row = _locked_swarm(db, swarm_id=swarm_id, owner_id=owner_id,
                        fencing_token=fencing_token)
    row.status = status
    row.summary_text = summary
    row.error = error[:900]
    row.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
    row.lease_owner = None
    row.lease_expires_at = None
    db.commit()
    return True


def execute_swarm_members(
    db: Session,
    *,
    swarm_id: int,
    owner_id: str,
    actor: dict,
    invoke,
    fencing_token: int | None = None,
    guard=lambda: None,
) -> list[dict]:
    """Run each read-only member once, persisting checkpoints for restart reuse.

    ``invoke`` is the runtime adapter boundary and receives an Agent plus the
    frozen conversation context. Completed replies are reused after recovery.
    """
    parent = _locked_swarm(db, swarm_id=swarm_id, owner_id=owner_id,
                           fencing_token=fencing_token)
    if actor.get("id") != owner_id or int(actor.get("workspace_id") or 0) != parent.workspace_id:
        raise SwarmAdmissionError("蜂群工作区权限已变化")
    parent.status = "running"
    parent.started_at = parent.started_at or datetime.now(timezone.utc).replace(tzinfo=None)
    parent.deadline_at = parent.deadline_at or (
        datetime.now(timezone.utc).replace(tzinfo=None)
        + timedelta(seconds=SWARM_DEADLINE_SECONDS)
    )
    parent.attempts += 1
    max_parallel = max(1, min(int(parent.max_parallel or 1), MAX_SWARM_MEMBERS))
    db.commit()
    snapshot = parent.snapshot_json or {}
    shared_context = list(snapshot.get("context_messages") or [])
    member_ids = [int(row.id) for row in db.query(ConversationSwarmMember.id)
                  .filter_by(swarm_id=swarm_id).order_by(ConversationSwarmMember.ordinal.asc()).all()]
    bind = db.get_bind()
    session_factory = sessionmaker(bind=bind, expire_on_commit=False)

    def run_one(member_id: int, context: contextvars.Context) -> dict:
        worker_db = session_factory()
        try:
            return context.run(run_one_in_session, worker_db, member_id)
        finally:
            worker_db.close()

    def run_one_in_session(worker_db: Session, member_id: int) -> dict:
        guard()
        current = (worker_db.query(ConversationSwarmMember).filter_by(
            id=member_id, swarm_id=swarm_id).with_for_update().first())
        if current is None:
            raise SwarmAdmissionError("蜂群成员记录不存在")
        parent = _locked_swarm(worker_db, swarm_id=swarm_id, owner_id=owner_id,
                               fencing_token=fencing_token)
        from auth import get_user
        from services.workspaces import user_in_workspace
        live_actor = get_user(owner_id)
        if not live_actor or not live_actor.get("active", True):
            raise SwarmAdmissionError("发起用户已停用")
        live_actor = user_in_workspace(worker_db, live_actor, parent.workspace_id)
        agent_query = worker_db.query(Agent).filter(Agent.id == current.agent_id)
        agent_query = agent_query.filter((Agent.owner_id == owner_id) | (Agent.visibility == "public"))
        agent = agent_query.first()
        if (agent is None or agent.status in ("archived", "disabled")
                or (agent.workspace_id is not None and int(agent.workspace_id) != parent.workspace_id)):
            current.status = "failed"
            current.output_text = None
            current.error = "成员 Agent 已不存在、不可运行或权限已收回"
            current.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
            worker_db.commit()
            return {"agent_id": current.agent_id, "role": current.role,
                    "status": "failed", "output": None, "error": current.error}

        if current.status == "done" and current.output_text is not None:
            result = {"agent_id": current.agent_id, "role": current.role,
                      "status": current.status, "output": current.output_text,
                      "actual_runtime": current.actual_runtime,
                      "usage_input_tokens": current.usage_input_tokens,
                      "usage_output_tokens": current.usage_output_tokens}
            worker_db.rollback()
            return result

        current.status = "running"
        current.attempts += 1
        current.error = ""
        current.started_at = datetime.now(timezone.utc).replace(tzinfo=None)
        current.finished_at = None
        current.requested_runtime = agent.runtime or ""
        worker_db.commit()
        try:
            guard()
            output, usage = invoke(agent, shared_context, worker_db)
            guard()
            live_actor = get_user(owner_id)
            if not live_actor or not live_actor.get("active", True):
                raise SwarmAdmissionError("发起用户已停用")
            live_actor = user_in_workspace(worker_db, live_actor, parent.workspace_id)
            latest_agent = worker_db.query(Agent).filter(
                Agent.id == current.agent_id,
                (Agent.owner_id == owner_id) | (Agent.visibility == "public"),
                Agent.status.notin_(("archived", "disabled")),
            ).first()
            if latest_agent is None:
                raise SwarmAdmissionError("成员 Agent 调用权限已收回")
            current = (worker_db.query(ConversationSwarmMember).filter_by(
                id=member_id, swarm_id=swarm_id).with_for_update().first())
            _locked_swarm(worker_db, swarm_id=swarm_id, owner_id=owner_id,
                          fencing_token=fencing_token)
            current.status = "done"
            current.output_text = str(output or "")
            current.actual_runtime = str((usage or {}).get("cli") or agent.runtime or "")[:32]
            current.usage_input_tokens = (usage or {}).get("prompt_tokens")
            current.usage_output_tokens = (usage or {}).get("completion_tokens")
            current.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
            worker_db.commit()
            return {"agent_id": current.agent_id, "role": current.role,
                    "status": current.status, "output": current.output_text,
                    "actual_runtime": current.actual_runtime,
                    "usage_input_tokens": current.usage_input_tokens,
                    "usage_output_tokens": current.usage_output_tokens}
        except Exception as exc:
            from services.execution_control import ExecutionCancelled
            if isinstance(exc, ExecutionCancelled):
                worker_db.rollback()
                raise
            worker_db.rollback()
            current = (worker_db.query(ConversationSwarmMember).filter_by(
                id=member_id, swarm_id=swarm_id).with_for_update().first())
            _locked_swarm(worker_db, swarm_id=swarm_id, owner_id=owner_id,
                          fencing_token=fencing_token)
            current.status = "failed"
            current.error = str(exc)[:900]
            current.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
            worker_db.commit()
            return {"agent_id": current.agent_id, "role": current.role,
                    "status": "failed", "output": None, "error": current.error}

    results: dict[int, dict] = {}
    with ThreadPoolExecutor(max_workers=max_parallel, thread_name_prefix="chat-swarm") as pool:
        futures = {
            pool.submit(run_one, member_id, contextvars.copy_context()): member_id
            for member_id in member_ids
        }
        for future in as_completed(futures):
            results[futures[future]] = future.result()
    return [results[member_id] for member_id in member_ids]
