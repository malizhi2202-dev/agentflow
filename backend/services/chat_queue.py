"""聊天运行的持久领取与失联恢复；不借项目任务队列。"""
from __future__ import annotations
from time_utils import utcnow

import datetime
import threading
import time
import uuid

from sqlalchemy import and_, or_, update

from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.message import Message
from models.runtime_registry import RuntimeRegistry
from services import runtime_exec, runtime_registry

LEASE_SECONDS = 45
_active_cancellations: dict[int, threading.Event] = {}
_active_monitors: dict[int, tuple[threading.Event, threading.Thread]] = {}
_active_owners: dict[int, str] = {}
_active_lock = threading.Lock()


def _now() -> datetime.datetime:
    return utcnow()


def _fail_admitted_callback_receipt(db, run: ChatRun) -> None:
    """Finalize an admitted callback receipt with its failed ChatRun."""
    if run.channel_callback_receipt_id is None:
        return
    from models.channel_webhook_receipt import ChannelWebhookReceipt

    receipt = db.get(ChannelWebhookReceipt, run.channel_callback_receipt_id)
    if receipt is not None and receipt.status == "admitted":
        receipt.status = "failed"
        receipt.updated_at = _now()


class ChatStopConflict(ValueError):
    """运行已经结束，不能再停止。"""


def clear_queued_chat_followups(db, conversation_id: int, owner_id: str) -> int | None:
    """Cancel and remove queued follow-ups while preserving the positional head.

    Terminal ChatRun rows remain as audit records; nullable message references
    allow deleting only the unclaimed input and its empty assistant placeholder.
    """
    conversation = (db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.kind == "direct", Conversation.owner_id == owner_id,
    ).with_for_update().first())
    if conversation is None:
        return None

    active = (db.query(ChatRun).filter(
        ChatRun.conversation_id == conversation_id,
        ChatRun.status == 'running',
    ).order_by(ChatRun.id.asc()).with_for_update().all())
    queued = (db.query(ChatRun).filter(
        ChatRun.conversation_id == conversation_id,
        ChatRun.status == 'queued',
    ).order_by(ChatRun.priority.desc(), ChatRun.id.asc()).with_for_update().all())
    # Mutica preserves a positional head even if it has not been claimed yet.
    followups = queued if active else queued[1:]
    if not followups:
        db.rollback()
        return 0

    from models.orchestration import SceneRun
    from services.chat_events import record_chat_event

    now = _now()

    message_ids: list[int] = []
    for run in followups:
        user_message_id = run.user_message_id
        agent_message_id = run.agent_message_id
        if user_message_id is not None:
            message_ids.append(user_message_id)
        if agent_message_id is not None:
            message_ids.append(agent_message_id)

        if agent_message_id is not None:
            linked_scenes = (db.query(SceneRun).filter(
                SceneRun.caller_id == owner_id,
                SceneRun.source_message_id == agent_message_id,
                SceneRun.status.in_(('queued', 'running')),
            ).with_for_update().all())
            for scene in linked_scenes:
                scene.cancel_requested_at = scene.cancel_requested_at or now
                scene.source_message_id = None
                scene.pending_agent_message_id = None
                if scene.status == 'queued':
                    scene.status = 'cancelled'
                    scene.finished_at = now
                    scene.error = '场景运行已取消'
                    scene.lease_owner = None
                    scene.lease_expires_at = None

        run.status = 'cancelled'
        run.cancel_requested_at = run.cancel_requested_at or now
        run.finished_at = now
        # Keep the run row, but do not retain queued user text in the transcript.
        run.user_message_id = None
        run.agent_message_id = None
        record_chat_event(db, conversation_id, 'chat:cancelled', {
            'user_message_id': user_message_id,
            'agent_message_id': agent_message_id,
            'cleared': True,
        })

    # Flush nullable FK updates before deleting message rows. The history row
    # stays as a cancelled run, while its unprocessed content is removed.
    db.flush()
    if message_ids:
        db.query(Message).filter(
            Message.conversation_id == conversation_id,
            Message.id.in_(message_ids),
        ).delete(synchronize_session=False)
    db.commit()
    return len(followups)


def begin_online_chat_run(db, conversation_id: int, user_message_id: int,
                          agent_message_id: int, runtime_name: str,
                          agent_id: int | None = None,
                          decision_model_enabled: bool = False) -> int:
    """Persist and lease a synchronous online Web chat so the user can stop it."""
    from services.execution_control import current_cancel_event
    cancel = current_cancel_event()
    if cancel is None:
        raise RuntimeError("在线聊天运行缺少取消上下文")
    # Resolve without a child lock, then take locks in the same order as
    # workspace teardown (workspace → conversation). This closes the window
    # where DELETE has checked active runs but a synchronous chat is admitted.
    conversation = db.query(Conversation).filter_by(id=conversation_id, kind="direct").first()
    if conversation is None:
        raise RuntimeError("在线聊天会话已不存在")
    from services.workspaces import lock_workspace_for_admission
    try:
        lock_workspace_for_admission(db, conversation.workspace_id)
    except ValueError as exc:
        raise RuntimeError("在线聊天工作区已不存在") from exc
    conversation = (db.query(Conversation).filter_by(id=conversation_id, kind="direct")
                    .populate_existing().with_for_update().first())
    if conversation is None:
        raise RuntimeError("在线聊天会话已不存在")
    from database import SessionLocal
    now = _now()
    owner = str(uuid.uuid4())
    run = ChatRun(conversation_id=conversation_id, agent_id=agent_id,
                  user_message_id=user_message_id,
                  agent_message_id=agent_message_id, runtime_name=runtime_name,
                  decision_model_enabled=decision_model_enabled,
                  status='running', lease_owner=owner,
                  lease_expires_at=now + datetime.timedelta(seconds=LEASE_SECONDS),
                  attempts=1)
    db.add(run)
    db.flush()
    from services.conversation_swarm import claim_swarm_lease
    claim_swarm_lease(db, source_message_id=user_message_id, lease_owner=owner,
                      lease_expires_at=run.lease_expires_at)
    from services.chat_events import record_chat_event
    record_chat_event(db, conversation_id, "chat:running", {
        "user_message_id": user_message_id, "agent_message_id": agent_message_id,
    })
    db.commit()
    db.refresh(run)
    stop = threading.Event()
    monitor = threading.Thread(target=_heartbeat,
        args=(SessionLocal, run.id, owner, stop, cancel), daemon=True)
    with _active_lock:
        _active_cancellations[run.id] = cancel
        _active_monitors[run.id] = (stop, monitor)
        _active_owners[run.id] = owner
    monitor.start()
    return run.id


def track_admitted_online_chat_run(db, run_id: int, cancel: threading.Event) -> None:
    """Start lease renewal for an already-admitted callback ChatRun."""
    from database import SessionLocal
    run = db.query(ChatRun).filter(ChatRun.id == run_id, ChatRun.status == "running").first()
    if run is None or not run.lease_owner:
        raise RuntimeError("渠道 ChatRun admission 已不在运行租约内")
    owner = run.lease_owner
    stop = threading.Event()
    monitor = threading.Thread(target=_heartbeat,
        args=(SessionLocal, run.id, owner, stop, cancel), daemon=True)
    with _active_lock:
        current = _active_cancellations.get(run.id)
        if current is not None and current is not cancel:
            raise RuntimeError("渠道 ChatRun 已由其他请求领取")
        _active_cancellations[run.id] = cancel
        _active_monitors[run.id] = (stop, monitor)
        _active_owners[run.id] = owner
    monitor.start()


def finish_online_chat_run(db, cancel: threading.Event, result: dict | None) -> None:
    """Stop the lease heartbeat and persist the final online-chat run state."""
    with _active_lock:
        run_id = next((rid for rid, event in _active_cancellations.items() if event is cancel), None)
        monitor_data = _active_monitors.pop(run_id, None) if run_id is not None else None
        owner = _active_owners.pop(run_id, None) if run_id is not None else None
        if run_id is not None:
            _active_cancellations.pop(run_id, None)
    if monitor_data:
        stop, monitor = monitor_data
        stop.set()
        monitor.join(timeout=1)
    if run_id is None:
        return
    # Stop and finish race on the persistent ChatRun row. Drop any request
    # snapshot first, then lock and refresh the row so a synchronous scene
    # result cannot overwrite a stop that committed while the scene was running.
    db.rollback()
    run = (db.query(ChatRun).filter(ChatRun.id == run_id, ChatRun.status == 'running',
                                    ChatRun.lease_owner == owner)
           .populate_existing().with_for_update().first())
    if run is None:
        return
    status = ((result or {}).get('agent_message') or {}).get('status')
    was_cancelled = run.cancel_requested_at is not None or status == 'stopped' or cancel.is_set()
    run.status = ('cancelled' if was_cancelled else
                  'failed' if status == 'error' or result is None else 'done')
    run.finished_at = _now()
    run.lease_owner = None
    run.lease_expires_at = None
    event_user_message_id = run.user_message_id
    event_agent_message_id = run.agent_message_id
    answer = db.query(Message).filter(Message.id == run.agent_message_id).first()
    draft_restore_available = _restore_stopped_web_prompt(db, run) if was_cancelled else False
    if answer is not None:
        if was_cancelled and answer.status in ('pending', 'processing', 'done'):
            answer.status = 'stopped'
            answer.content = '已停止'
        elif result is None and answer.status in ('pending', 'processing'):
            answer.status = 'error'
            answer.content = 'Agent 运行异常结束，请稍后重试'
    if was_cancelled and result is not None:
        agent_message = result.get('agent_message')
        if isinstance(agent_message, dict):
            agent_message['status'] = 'stopped'
            agent_message['content'] = '已停止'
    from services.chat_events import record_chat_event
    event_type = {'done': 'chat:done', 'failed': 'chat:failed',
                  'cancelled': 'chat:cancelled'}.get(run.status)
    if event_type:
        record_chat_event(db, run.conversation_id, event_type, {
            "user_message_id": event_user_message_id,
            "agent_message_id": event_agent_message_id,
            "draft_restore_available": draft_restore_available,
        })
    from services.channel_outbound_delivery import activate_channel_delivery
    activate_channel_delivery(db, run, answer, run.status)
    db.commit()


def _restore_stopped_web_prompt(db, run: ChatRun) -> bool:
    """Move a user-stopped web prompt into the owner's durable draft inbox."""
    if (not run.cancel_requested_at or not run.restore_prompt_on_cancel
            or run.user_message_id is None):
        return False
    conv = db.query(Conversation).filter(Conversation.id == run.conversation_id, Conversation.kind == "direct").first()
    prompt = db.query(Message).filter(Message.id == run.user_message_id).first()
    if conv is None or conv.channel_type != 'web' or prompt is None or not prompt.content:
        return False
    from models.chat_draft_restore import ChatDraftRestore
    db.add(ChatDraftRestore(owner_id=conv.owner_id, conversation_id=conv.id,
                            chat_run_id=run.id, content=prompt.content, created_at=_now()))
    run.user_message_id = None
    db.flush()
    db.delete(prompt)
    return True


def stop_chat_run(db, agent_message_id: int, owner_id: str,
                  restore_prompt: bool = True) -> dict | None:
    """本人停止排队/运行；未领取的原输入返回给编辑器。"""
    run = (db.query(ChatRun).join(Conversation, Conversation.id == ChatRun.conversation_id)
           .filter(ChatRun.agent_message_id == agent_message_id,
                   Conversation.kind == "direct", Conversation.owner_id == owner_id).first())
    if run is None:
        return None
    if run.status not in ('queued', 'running'):
        raise ChatStopConflict('运行已结束，不能停止')
    now = _now()

    def request_swarm_cancel(queued: bool = False) -> None:
        from models.conversation_swarm import ConversationSwarm
        parent = (db.query(ConversationSwarm).filter_by(
            source_user_message_id=run.user_message_id, owner_id=owner_id,
        ).with_for_update().first())
        if parent is not None:
            parent.cancel_requested_at = parent.cancel_requested_at or now
            if queued:
                parent.status = 'cancelled'
                parent.finished_at = now
                parent.lease_owner = None
                parent.lease_expires_at = None

    def stop_linked_scene_run() -> None:
        from models.orchestration import SceneRun
        from services.orchestration_executor import request_scene_run_cancel
        scene_run = db.query(SceneRun).filter(
            SceneRun.caller_id == owner_id,
            SceneRun.source_message_id == agent_message_id,
        ).first()
        if scene_run is not None:
            request_scene_run_cancel(db, scene_run.id, owner_id)

    if run.status == 'queued':
        changed = db.execute(update(ChatRun).where(ChatRun.id == run.id,
            ChatRun.status == 'queued').values(status='cancelled',
                cancel_requested_at=now, finished_at=now))
        db.commit()
        if changed.rowcount == 1:
            request_swarm_cancel(queued=True)
            db.commit()
            stop_linked_scene_run()
            prompt = db.query(Message).filter(Message.id == run.user_message_id).first()
            answer = db.query(Message).filter(Message.id == run.agent_message_id).first()
            if prompt:
                prompt.status = 'cancelled'
            if answer:
                answer.status = 'cancelled'
                answer.content = ''
            from services.chat_events import record_chat_event
            record_chat_event(db, run.conversation_id, "chat:cancelled", {
                "user_message_id": run.user_message_id,
                "agent_message_id": run.agent_message_id,
            })
            db.commit()
            return {'status': 'cancelled', 'restore_to_input': True,
                    'content': prompt.content if prompt else '',
                    'removed_message_ids': [run.user_message_id, run.agent_message_id]}
        db.refresh(run)
    if run.status == 'running':
        answer = db.query(Message).filter(Message.id == run.agent_message_id).first()
        if answer and answer.status == 'done':
            raise ChatStopConflict('回复已完成，不能停止')
        changed = db.execute(update(ChatRun).where(ChatRun.id == run.id,
            ChatRun.status == 'running').values(cancel_requested_at=now,
                restore_prompt_on_cancel=restore_prompt))
        if changed.rowcount != 1:
            db.rollback()
            raise ChatStopConflict('运行已结束，不能停止')
        from services.chat_events import record_chat_event
        request_swarm_cancel()
        record_chat_event(db, run.conversation_id, "chat:stopping", {
            "user_message_id": run.user_message_id,
            "agent_message_id": run.agent_message_id,
        })
        stop_linked_scene_run()
        db.commit()
        with _active_lock:
            event = _active_cancellations.get(run.id)
            if event is not None:
                event.set()
        return {'status': 'stopping', 'restore_to_input': False, 'content': '',
                'removed_message_ids': []}
    raise ChatStopConflict('运行已结束，不能停止')


def runtime_is_offline(db, agent: Agent) -> bool:
    """只有实际委托 CLI 且有注册记录时，注册表离线才阻止执行。"""
    if agent.system_key == "mika":
        selected = (db.query(RuntimeRegistry).filter_by(id=agent.runtime_registry_id).first()
                    if agent.runtime_registry_id else None)
        return bool(not selected or selected.cli != agent.runtime
                    or not runtime_registry.chat_execution_ready(db, selected))
    if not runtime_exec.enabled(agent.runtime):
        return False
    rows = db.query(RuntimeRegistry).filter(
        RuntimeRegistry.cli == runtime_exec.normalize_runtime(agent.runtime),
        or_(RuntimeRegistry.owner_id == agent.owner_id, RuntimeRegistry.visibility == 'public'),
    ).all()
    return bool(rows) and not any(runtime_registry._status(row.last_seen) == 'online' for row in rows)


def _heartbeat(session_factory, run_id: int, owner: str, stop: threading.Event,
               cancel: threading.Event) -> None:
    next_lease = time.monotonic()
    while not stop.wait(.5):
        try:
            db = session_factory()
            try:
                row = db.query(ChatRun).filter(ChatRun.id == run_id,
                    ChatRun.status == 'running', ChatRun.lease_owner == owner).first()
                if row is None:
                    cancel.set()
                    return
                if row.cancel_requested_at is not None:
                    cancel.set()
                if time.monotonic() >= next_lease:
                    row.lease_expires_at = _now() + datetime.timedelta(seconds=LEASE_SECONDS)
                    from models.conversation_swarm import ConversationSwarm
                    swarm = db.query(ConversationSwarm).filter_by(
                        source_user_message_id=row.user_message_id,
                        lease_owner=owner,
                    ).with_for_update().first()
                    if swarm is not None:
                        swarm.lease_expires_at = row.lease_expires_at
                    db.commit()
                    next_lease = time.monotonic() + 10
            finally:
                db.close()
        except Exception as exc:
            print(f'[chat-queue] 运行 {run_id} 续租失败: {exc}')


def consume_one_queued_chat(session_factory=None) -> bool:
    """在线时原地执行一条持久输入。返回是否领取了运行。"""
    if session_factory is None:
        from database import SessionLocal
        session_factory = SessionLocal
    db = session_factory()
    owner = str(uuid.uuid4())
    try:
        now = _now()
        candidates = db.query(ChatRun).join(
            Conversation, Conversation.id == ChatRun.conversation_id,
        ).filter(Conversation.kind == "direct", or_(
            ChatRun.status == 'queued',
            and_(ChatRun.status == 'running', ChatRun.lease_expires_at <= now),
        )).order_by(ChatRun.priority.desc(), ChatRun.id.asc()).limit(20).all()
        claimed = None
        claimed_from_expired_lease = False
        for candidate in candidates:
            # 每个会话严格按输入顺序运行；后续消息必须等上一条结束。
            blockers = db.query(ChatRun.id).filter(
                ChatRun.conversation_id == candidate.conversation_id,
                ChatRun.id != candidate.id,
                or_(
                    ChatRun.status == 'running',
                    and_(ChatRun.status == 'queued', or_(
                        ChatRun.priority > candidate.priority,
                        and_(ChatRun.priority == candidate.priority, ChatRun.id < candidate.id),
                    )),
                ),
            )
            if blockers.first() is not None:
                continue
            conv = db.query(Conversation).filter(Conversation.id == candidate.conversation_id, Conversation.kind == "direct").first()
            selected_agent_id = candidate.agent_id or (conv.agent_id if conv else None)
            agent = db.query(Agent).filter(Agent.id == selected_agent_id).first() if conv else None
            # 运行通道在入队时固定；CLI 模式配置关闭时等待，不静默换 provider。
            if (agent is not None and candidate.execution_mode == 'runtime_exec'
                    and not runtime_exec.enabled(candidate.runtime_name)):
                continue
            if (agent is not None and candidate.execution_mode == 'runtime_exec'
                    and runtime_is_offline(db, agent)):
                continue
            # Clearing follow-ups locks Conversation before ChatRun. Claim in
            # the same order: the chat:running event insert also takes a parent
            # FK lock on Conversation during this transaction.
            locked_conv = (db.query(Conversation).filter_by(id=candidate.conversation_id, kind="direct")
                           .populate_existing().with_for_update().first())
            if locked_conv is None:
                db.rollback()
                continue
            was_expired_running = candidate.status == 'running'
            changed = db.execute(update(ChatRun).where(ChatRun.id == candidate.id,
                or_(ChatRun.status == 'queued',
                    and_(ChatRun.status == 'running', ChatRun.lease_expires_at <= now)))
                .values(status='running', lease_owner=owner,
                        lease_expires_at=now + datetime.timedelta(seconds=LEASE_SECONDS),
                        attempts=ChatRun.attempts + 1))
            if changed.rowcount == 1:
                from services.conversation_swarm import claim_swarm_lease
                claim_swarm_lease(
                    db, source_message_id=candidate.user_message_id,
                    lease_owner=owner, lease_expires_at=now + datetime.timedelta(seconds=LEASE_SECONDS),
                )
                from services.chat_events import record_chat_event
                record_chat_event(db, candidate.conversation_id, "chat:running", {
                    "user_message_id": candidate.user_message_id,
                    "agent_message_id": candidate.agent_message_id,
                })
                db.commit()
                claimed = db.query(ChatRun).filter(ChatRun.id == candidate.id).first()
                claimed_from_expired_lease = was_expired_running
                break
            db.commit()
        if claimed is None:
            return False
        answer = db.query(Message).filter(Message.id == claimed.agent_message_id).first()
        prompt = db.query(Message).filter(Message.id == claimed.user_message_id).first()
        conv = db.query(Conversation).filter(
            Conversation.id == claimed.conversation_id, Conversation.kind == "direct",
        ).populate_existing().first()
        selected_agent_id = claimed.agent_id or (conv.agent_id if conv else None)
        agent = db.query(Agent).filter(Agent.id == selected_agent_id).first() if conv else None
        from auth import get_user
        actor = get_user(conv.owner_id) if conv else None
        if actor and conv:
            from services.workspaces import user_in_workspace
            from fastapi import HTTPException
            try:
                actor = user_in_workspace(db, actor, conv.workspace_id)
            except HTTPException:
                actor = None
        from services.chat_agent_access import can_invoke_chat_agent
        if (not answer or not prompt or not conv or not agent or not actor or not actor.get('active', True)
                or agent.status in ('archived', 'disabled')
                or runtime_exec.normalize_runtime(agent.runtime) != claimed.runtime_name
                or not can_invoke_chat_agent(db, agent, actor, conv.workspace_id)):
            if answer:
                answer.status = 'error'
                answer.content = '排队消息未执行：用户、会话或 Agent 已不可用'
            claimed.status = 'failed'
            claimed.finished_at = _now()
            from services.chat_events import record_chat_event
            record_chat_event(db, claimed.conversation_id, "chat:failed", {
                "user_message_id": claimed.user_message_id,
                "agent_message_id": claimed.agent_message_id,
            })
            from services.channel_outbound_delivery import activate_channel_delivery
            activate_channel_delivery(db, claimed, answer, claimed.status)
            _fail_admitted_callback_receipt(db, claimed)
            db.commit()
            return True
        if (candidate.channel_callback_receipt_id is not None
                and claimed_from_expired_lease):
            # A callback run may have crossed an unrecorded external/tool side
            # effect before the process died. Keep the unique run as evidence,
            # but do not automatically execute it again from an expired lease.
            answer.status = 'error'
            answer.content = '外部渠道运行中断；未自动重放，请检查运行记录后决定是否重试'
            claimed.status = 'failed'
            claimed.finished_at = _now()
            claimed.lease_owner = None
            claimed.lease_expires_at = None
            from services.chat_events import record_chat_event
            record_chat_event(db, claimed.conversation_id, "chat:failed", {
                "user_message_id": claimed.user_message_id,
                "agent_message_id": claimed.agent_message_id,
            })
            from services.channel_outbound_delivery import activate_channel_delivery
            activate_channel_delivery(db, claimed, answer, claimed.status)
            _fail_admitted_callback_receipt(db, claimed)
            db.commit()
            return True
        if answer.tool_calls_json:
            # 崩溃前可能已创建资源；没有逐动作幂等收据时不能自动重播整条运行。
            answer.status = 'error'
            answer.content = '运行中断；已有工具动作可能已执行，请查看记录后决定是否重试'
            claimed.status = 'failed'
            claimed.finished_at = _now()
            claimed.lease_owner = None
            claimed.lease_expires_at = None
            from services.chat_events import record_chat_event
            record_chat_event(db, claimed.conversation_id, "chat:failed", {
                "user_message_id": claimed.user_message_id,
                "agent_message_id": claimed.agent_message_id,
            })
            db.commit()
            return True
        answer.status = 'processing'
        db.commit()
        stop = threading.Event()
        cancel = threading.Event()
        db.refresh(claimed)
        if claimed.cancel_requested_at is not None:
            cancel.set()
        with _active_lock:
            _active_cancellations[claimed.id] = cancel
        monitor = threading.Thread(target=_heartbeat,
            args=(session_factory, claimed.id, owner, stop, cancel), daemon=True)
        monitor.start()
        try:
            from services.chat_service import chat_service
            from services.execution_control import execution_scope
            with execution_scope(cancel):
                result = chat_service.send_message(agent.id, prompt.content, conv.owner_id, db,
                    conversation_id=conv.id, channel_type=conv.channel_type, actor=actor,
                    project_id=conv.project_id,
                    _resume_message_ids=(prompt.id, answer.id),
                    _execution_mode=claimed.execution_mode,
                    use_decision_model=bool(claimed.decision_model_enabled))
            if cancel.is_set() and answer.status != 'done':
                answer.status = 'stopped'
                answer.content = '已停止'
                claimed.status = 'cancelled'
            elif (result.get('error') and claimed.execution_mode == 'runtime_exec'
                  and runtime_is_offline(db, agent) and not answer.tool_calls_json):
                # 领取后突然掉线：原输入仍在队列里，下一次上线重试。
                answer.status = 'pending'
                answer.content = ''
                claimed.status = 'queued'
            else:
                claimed.status = 'failed' if result.get('error') else 'done'
        except Exception as exc:
            if cancel.is_set():
                answer.status = 'stopped'
                answer.content = '已停止'
                claimed.status = 'cancelled'
            else:
                answer.status = 'error'
                answer.content = '排队消息执行失败，请稍后重试'
                claimed.status = 'failed'
                print(f'[chat-queue] 运行 {claimed.id} 失败: {exc}')
        finally:
            with _active_lock:
                _active_cancellations.pop(claimed.id, None)
            stop.set()
            monitor.join(timeout=1)

        # Fence run completion against a concurrent stop request. The stop path
        # and this terminal write serialize on the ChatRun row: either completion
        # wins and stop returns conflict, or cancellation wins and late output is
        # discarded before the run becomes terminal.
        desired_status = 'cancelled' if cancel.is_set() else claimed.status
        desired_answer_status = answer.status if answer is not None else None
        desired_answer_content = answer.content if answer is not None else None
        db.rollback()
        final_db = session_factory()
        try:
            current = (final_db.query(ChatRun).filter(
                ChatRun.id == claimed.id, ChatRun.status == 'running',
                ChatRun.lease_owner == owner,
            ).with_for_update().first())
            if current is None:
                return True
            final_status = 'cancelled' if current.cancel_requested_at is not None else desired_status
            event_user_message_id = current.user_message_id
            event_agent_message_id = current.agent_message_id
            answer = final_db.query(Message).filter(Message.id == claimed.agent_message_id).first()
            if answer is not None:
                if final_status == 'cancelled':
                    answer.status = 'stopped'
                    answer.content = '已停止'
                elif final_status == 'queued':
                    answer.status = 'pending'
                    answer.content = ''
                elif desired_answer_status is not None:
                    answer.status = desired_answer_status
                    answer.content = desired_answer_content or ''
            draft_restore_available = (
                _restore_stopped_web_prompt(final_db, current)
                if final_status == 'cancelled' else False
            )
            current.status = final_status
            current.finished_at = None if final_status == 'queued' else _now()
            current.lease_owner = None
            current.lease_expires_at = None
            if final_status in ('done', 'failed', 'cancelled'):
                from services.chat_events import record_chat_event
                event_type = {'done': 'chat:done', 'failed': 'chat:failed',
                              'cancelled': 'chat:cancelled'}[final_status]
                record_chat_event(final_db, claimed.conversation_id, event_type, {
                    "user_message_id": event_user_message_id,
                    "agent_message_id": event_agent_message_id,
                    "draft_restore_available": draft_restore_available,
                })
            elif final_status == 'queued':
                from services.chat_events import record_chat_event
                record_chat_event(final_db, claimed.conversation_id, "chat:queued", {
                    "user_message_id": claimed.user_message_id,
                    "agent_message_id": claimed.agent_message_id,
                })
            from services.channel_outbound_delivery import activate_channel_delivery
            activate_channel_delivery(final_db, current, answer, final_status)
            final_db.commit()
        finally:
            final_db.close()
        return True
    finally:
        db.close()


def consume_one_queued_group(session_factory=None) -> bool:
    """Separate explicit group queue; private-chat worker remains direct-only."""
    from services.group_run_worker import consume_one_queued_group as consume_group
    return consume_group(session_factory)


def consume_one_auto_route(session_factory=None, *, inference=None) -> bool:
    """Separate durable no-mention classifier, never private DecisionModel."""
    from services.group_auto_route_worker import consume_one_auto_route as consume_route
    return consume_route(session_factory, inference=inference)
