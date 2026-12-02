"""Owner and domain scoped history candidates for human-labelled evaluation."""
from __future__ import annotations

import logging

from sqlalchemy import func
from sqlalchemy.orm import Session, aliased

from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.message import Message
from models.domain import Domain
from models.finetune_training_label import FinetuneTrainingLabel
from services.decision_inference import CHAT_TRIAGE_INTENTS
from services.finetune_dataset import allowed_source_ids, redact_pii


INTENT_LABELS = {
    "direct_answer": "直接回答",
    "workspace_action": "工作区操作",
    "scene_invocation": "场景调用",
}
INTENT_OPTIONS = {key: value for key, value in INTENT_LABELS.items()}
logger = logging.getLogger(__name__)


def list_candidates(db: Session, *, owner_id: str, domain_id: int,
                    limit: int = 50, before_id: int | None = None) -> dict:
    """Return redacted completed triage turns; past predictions are hints only."""
    consented_conversation_ids = allowed_source_ids(
        db, owner_id, domain_id, "conversation",
    )
    if not consented_conversation_ids:
        return {"candidates": [], "next_before_id": None, "has_more": False}
    user_message = aliased(Message)
    agent_message = aliased(Message)
    query = db.query(ChatRun, user_message, agent_message, Agent.name).join(
        Conversation, Conversation.id == ChatRun.conversation_id,
    ).join(Agent, Agent.id == Conversation.agent_id).join(
        user_message, user_message.id == ChatRun.user_message_id,
    ).join(agent_message, agent_message.id == ChatRun.agent_message_id).filter(
        Conversation.owner_id == owner_id,
        Conversation.kind == "direct",
        Conversation.id.in_(consented_conversation_ids),
        Conversation.channel_type == "web",
        Agent.owner_id == owner_id,
        Agent.domain_id == int(domain_id),
        ChatRun.status == "done",
        user_message.role == "user", user_message.status == "done",
        agent_message.role == "agent", agent_message.status == "done",
    )
    if before_id is not None:
        query = query.filter(user_message.id < int(before_id))

    scan_limit = min(max(int(limit), 1), 100) * 10
    rows = query.order_by(user_message.id.desc()).limit(scan_limit).all()
    candidates = []
    for run, source, reply, agent_name in rows:
        decision = reply.decision_json or {}
        intent = decision.get("intent")
        prompt = redact_pii(source.content).strip()
        if intent not in CHAT_TRIAGE_INTENTS or not prompt or len(prompt) > 8000:
            continue
        candidates.append({
            "id": f"chat-{source.id}",
            "source_message_id": int(source.id),
            "created_at": source.created_at.isoformat() if source.created_at else None,
            "agent_name": agent_name,
            "prompt": prompt,
            "options": dict(INTENT_OPTIONS),
            "model_label_hint": intent,
            "model_confidence_hint": decision.get("confidence"),
        })
    has_more = len(candidates) > limit or len(rows) == scan_limit
    if len(candidates) > limit:
        next_before_id = candidates[limit - 1]["source_message_id"]
    else:
        next_before_id = int(rows[-1][1].id) if rows and has_more else None
    return {
        "candidates": candidates[:limit],
        "next_before_id": next_before_id,
        "has_more": has_more,
    }


def save_training_label(db: Session, *, owner_id: str, domain_id: int,
                        source_message_id: int, intent_label: str) -> FinetuneTrainingLabel:
    """Append a gold label only for an owned, consented, completed triage turn."""
    if intent_label not in INTENT_OPTIONS:
        raise ValueError("intent_label 必须是支持的决策类别")
    domain = db.query(Domain).filter_by(
        id=int(domain_id), owner_id=owner_id, finetune_enabled=True,
    ).with_for_update().first()
    if domain is None:
        raise LookupError("训练域不存在或尚未开启微调")
    consented = allowed_source_ids(db, owner_id, int(domain.id), "conversation")
    source = db.query(Message).join(
        Conversation, Conversation.id == Message.conversation_id,
    ).join(Agent, Agent.id == Conversation.agent_id).filter(
        Message.id == int(source_message_id), Message.role == "user", Message.status == "done",
        Conversation.owner_id == owner_id, Conversation.channel_type == "web",
        Conversation.kind == "direct",
        Conversation.id.in_(consented), Agent.owner_id == owner_id,
        Agent.domain_id == int(domain.id),
    ).with_for_update().first()
    if source is None:
        raise LookupError("消息不存在、不属于当前域或尚未授权用于训练")
    reply = db.query(Message).join(
        ChatRun, Message.id == ChatRun.agent_message_id,
    ).filter(
        ChatRun.user_message_id == source.id, ChatRun.status == "done",
        Message.role == "agent", Message.status == "done",
    ).first()
    if reply is None or (reply.decision_json or {}).get("intent") not in CHAT_TRIAGE_INTENTS:
        raise ValueError("只有已经完成决策分诊的消息可以标注")
    existing = latest_training_labels(db, owner_id, int(domain.id), [int(source.id)])
    if existing and existing[0].intent_label == intent_label:
        return existing[0]
    row = FinetuneTrainingLabel(
        owner_id=owner_id, domain_id=int(domain.id),
        source_message_id=int(source.id), intent_label=intent_label,
    )
    db.add(row)
    db.flush()
    from services.finetune_dataset import _fence_batches_using_source
    cleanup_ids = _fence_batches_using_source(
        db, owner_id, int(domain.id), "training_label", int(source.id),
    )
    db.commit()
    if cleanup_ids:
        from services.finetune_artifact_cleanup import process_pending_cleanup
        try:
            process_pending_cleanup(db, cleanup_ids=cleanup_ids)
        except Exception:  # noqa: BLE001 — committed cleanup intents retry in the worker loop
            db.rollback()
            logger.exception("Training-label artifact cleanup will retry from its durable ledger")
    db.refresh(row)
    return row


def latest_training_labels(db: Session, owner_id: str, domain_id: int,
                           source_message_ids: list[int] | None = None) -> list[FinetuneTrainingLabel]:
    latest = db.query(
        FinetuneTrainingLabel.source_message_id.label("message_id"),
        func.max(FinetuneTrainingLabel.id).label("latest_id"),
    ).filter(
        FinetuneTrainingLabel.owner_id == owner_id,
        FinetuneTrainingLabel.domain_id == int(domain_id),
    )
    if source_message_ids is not None:
        if not source_message_ids:
            return []
        latest = latest.filter(FinetuneTrainingLabel.source_message_id.in_(source_message_ids))
    latest = latest.group_by(FinetuneTrainingLabel.source_message_id).subquery()
    return db.query(FinetuneTrainingLabel).join(
        latest, FinetuneTrainingLabel.id == latest.c.latest_id,
    ).order_by(FinetuneTrainingLabel.id.asc()).all()
