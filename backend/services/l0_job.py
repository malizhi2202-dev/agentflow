"""L0 → L1 定时抽取作业（单例循环调用；默认不接模型 = 只统计规模）。

- 作业本身不做抽取决策：`extractor` 可注入（真实 LLM 适配器），默认 None → 纯 dry-run 统计；
- 每次最多处理 `L0_EXTRACT_MAX_CONVERSATIONS` 个会话（预算帽，不扫全库）。
"""
from __future__ import annotations

import datetime
import uuid
from time_utils import utcnow
from sqlalchemy import func, text, or_
from models.l0_checkpoint import L0Checkpoint

import config
from models.conversation import Conversation
from models.message import Message
from services import l0_extractor, l0_llm_extractor

DEFAULT_MAX_CONVERSATIONS = 5
LEASE_NAME = "l0-extract"
RETRY_DELAY_SECONDS = 60
MAX_SCAN_CONVERSATIONS = 100


def tick(db, *, extractor=None, cluster_store=None) -> dict | None:
    """单例循环的一轮（可测）：拿不到租约返回 None（待命），拿到则跑一次并返回统计。

    租约失败不应让进程崩：由调用方（循环）捕获；本函数只抛业务异常。
    """
    from services import cluster_store as _cs

    store = cluster_store or _cs
    ok = store.acquire_lease(LEASE_NAME, config.CLUSTER_LEASE_TTL_SECONDS)
    if not ok:
        return None
    return run_once(db, extractor=extractor)


def run_once(db, *, extractor=None, max_conversations: int | None = None,
             limit_per_conversation: int = l0_extractor.DEFAULT_LIMIT) -> dict:
    from services import rsi_service
    try:
        rsi_service.assert_category_running(db, 'memory')
    except rsi_service.GateError:
        return {'conversations':0,'dry_run':False,'candidates':0,'created':0,
                'failed':0,'details':[],'paused':True}
    # 未显式注入抽取器时：配置了模型就用它，否则保持 dry-run（只统计）
    if extractor is None:
        extractor = l0_llm_extractor.build_extractor()
    cap = int(config.L0_EXTRACT_MAX_CONVERSATIONS if max_conversations is None
              else max_conversations) or DEFAULT_MAX_CONVERSATIONS
    cap = max(1, min(cap, MAX_SCAN_CONVERSATIONS))
    if extractor is None:
        convs = (db.query(Conversation).join(Message).filter(Conversation.kind.in_(("direct", "group")), Conversation.archived_at.is_(None))
                 .order_by(Conversation.updated_at.desc()).distinct().limit(max(1, cap)).all())
        details = [{"conversation_id": c.id, "dry_run": True, "candidates": 0,
                    "created": 0} for c in convs]
        return {"conversations": len(details), "dry_run": True, "candidates": 0,
                "created": 0, "failed": 0, "details": details}
    # A dedicated connection retains the MySQL advisory lock across per-batch commits.
    with db.get_bind().connect() as lock_conn:
        if lock_conn.execute(text("SELECT GET_LOCK(CONCAT('af:l0:', LEFT(SHA2(DATABASE(),256),40)), 0)")).scalar() != 1:
            return {"conversations": 0, "dry_run": False, "candidates": 0,
                    "created": 0, "failed": 0, "details": []}
        try:
            budget_available=not l0_llm_extractor.daily_budget_status()['paused_reason']
            pending = (db.query(Conversation)
                .outerjoin(L0Checkpoint, L0Checkpoint.conversation_id == Conversation.id)
                .join(Message, Message.conversation_id == Conversation.id)
                .filter(Conversation.kind.in_(("direct", "group")), Conversation.archived_at.is_(None),
                        Message.id > func.coalesce(L0Checkpoint.last_message_id, 0),
                        or_(L0Checkpoint.next_attempt_at.is_(None), L0Checkpoint.next_attempt_at <= utcnow(),
                            (L0Checkpoint.last_error_code=='daily_budget_exhausted') if budget_available else False))
                .group_by(Conversation.id)
                .order_by(L0Checkpoint.last_attempt_at, Conversation.id.asc())
                .limit(max(1, cap)).all())
            details = []
            for conv in pending:
                conv_id = conv.id
                attempted_at = utcnow()
                checkpoint = db.get(L0Checkpoint, conv_id)
                last_id = checkpoint.last_message_id if checkpoint else 0
                offset = checkpoint.next_message_offset if checkpoint else 0
                try:
                    rows = (db.query(Message).filter(Message.conversation_id == conv_id,
                            Message.id > last_id).order_by(Message.id)
                            .limit(max(1, min(int(limit_per_conversation), 200))).all())
                    if not rows:
                        continue
                    # Only consume complete messages actually passed to the extractor.
                    selected, contents, char_count, nonempty_count = [], [], 0, 0
                    consumed_id, next_offset = last_id, offset
                    for message in rows:
                        # Never advance past a streaming turn: its final text can still change.
                        if message.status in ("pending", "processing"):
                            break
                        if message.status != "done":
                            selected.append(message)
                            consumed_id, next_offset = message.id, 0
                            continue
                        content = (message.content or "")[offset if not selected else 0:]
                        added = len(content) + int(bool(content) and nonempty_count > 0)
                        if char_count + added > l0_llm_extractor.MAX_INPUT_CHARS:
                            if not selected:
                                # Keep a durable character offset until the whole message is consumed.
                                selected.append(message)
                                contents.append(content[:l0_llm_extractor.MAX_INPUT_CHARS])
                                next_offset = offset + l0_llm_extractor.MAX_INPUT_CHARS
                            break
                        selected.append(message)
                        if content:
                            contents.append(content)
                        consumed_id, next_offset = message.id, 0
                        char_count += added
                        nonempty_count += bool(content)
                    if not selected:
                        if checkpoint is None:
                            checkpoint = L0Checkpoint(conversation_id=conv_id, last_message_id=last_id)
                            db.add(checkpoint)
                        checkpoint.last_attempt_at = attempted_at
                        db.commit()
                        continue
                    from services.observability import TraceContext, bind_context
                    context = TraceContext(trace_id=uuid.uuid4().hex, owner_id=conv.owner_id,
                        workspace_id=conv.workspace_id, project_id=conv.project_id,
                        conversation_id=conv.id, group_id=conv.id if conv.kind == 'group' else None,
                        agent_id=conv.agent_id)
                    with bind_context(context):
                        out = l0_extractor.extract(db, conv, extractor=extractor,
                                messages=contents, commit=False)
                    from models.rsi import Memory
                    for result in out['created']:
                        memory = db.get(Memory, result['memory_id'])
                        memory.source_context_json = {'kind':conv.kind, 'conversation_id':conv.id,
                            'first_message_id':selected[0].id, 'last_message_id':selected[-1].id,
                            'offset_start':offset, 'offset_end':next_offset,
                            'agent_ids':sorted({m.agent_id for m in selected if m.agent_id})}
                    if checkpoint is None:
                        checkpoint = L0Checkpoint(conversation_id=conv_id)
                        db.add(checkpoint)
                    checkpoint.last_message_id = consumed_id
                    checkpoint.next_message_offset = next_offset
                    checkpoint.last_attempt_at = attempted_at
                    checkpoint.next_attempt_at = None
                    checkpoint.last_error_code = None
                    db.commit()
                    details.append({"conversation_id": conv_id, "dry_run": False,
                        "candidates": out["candidates"], "error_code": None,
                        "created": sum(bool(c.get("stored")) for c in out["created"])})
                except Exception as error:
                    db.rollback()
                    code = (l0_llm_extractor.budget_pause_code(error) if l0_llm_extractor.is_budget_exhausted(error) else "source_unavailable" if isinstance(error, l0_extractor.SourceAccessError)
                            else "input_too_large" if isinstance(error, l0_extractor.InputBudgetError)
                            else "model_timeout" if '超时' in str(error)
                            else "extraction_failed")
                    # Persist only safe codes; candidate text and exception details stay out.
                    if db.get(Conversation, conv_id) is not None:
                        checkpoint = db.get(L0Checkpoint, conv_id)
                        if checkpoint is None:
                            checkpoint = L0Checkpoint(conversation_id=conv_id, last_message_id=last_id)
                            db.add(checkpoint)
                        checkpoint.last_attempt_at = attempted_at
                        checkpoint.next_attempt_at = (l0_llm_extractor.next_budget_window(error=error) if l0_llm_extractor.is_budget_exhausted(error) else utcnow() + datetime.timedelta(seconds=RETRY_DELAY_SECONDS))
                        checkpoint.last_error_code = code
                        db.commit()
                    details.append({"conversation_id": conv_id, "dry_run": False,
                                    "candidates": 0, "created": 0, "error_code": code})
            return {"conversations": len(details), "dry_run": False,
                    "candidates": sum(d["candidates"] for d in details),
                    "created": sum(d["created"] for d in details),
                    "failed": sum(bool(d["error_code"]) and d["error_code"] not in ("daily_budget_exhausted","token_budget_wait") for d in details), "details": details}
        finally:
            lock_conn.execute(text("SELECT RELEASE_LOCK(CONCAT('af:l0:', LEFT(SHA2(DATABASE(),256),40)))"))
