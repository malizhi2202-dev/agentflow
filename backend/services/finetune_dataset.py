"""Build owner-scoped, redacted fine-tuning snapshots from domain data."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from time_utils import utcnow
from models.agent import Agent
from models.agent_memory import AgentMemory
from models.conversation import Conversation
from models.domain import Domain
from models.message import Message
from models.finetune_source_consent import FinetuneSourceConsent


class DatasetAccessDenied(PermissionError):
    """The caller does not own an opted-in fine-tuning domain."""


class SourceNotOwned(LookupError):
    """The source is not controlled by the caller in the requested domain."""


class ConsentRevoked(PermissionError):
    """A saved snapshot contains a source whose current consent was revoked."""


_CREDENTIAL_FIELD = re.compile(
    r"(?i)(\b(?:api[_-]?key|secret|token)\b[\"']?\s*[:=]\s*[\"']?)([^\"'{}\s,;]+)"
)
logger = logging.getLogger(__name__)
_PII_PATTERNS = (
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]+=*"), "[SECRET]"),
    (re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}"), "[SECRET]"),
    (re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), "[CN_ID]"),
    (re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)"), "[PHONE]"),
    (re.compile(r"(?i)(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[EMAIL]"),
)


def redact_pii(value: str | None) -> str:
    """Replace common direct identifiers and credentials before data is persisted."""
    text = _CREDENTIAL_FIELD.sub(lambda match: match.group(1) + "[SECRET]", str(value or ""))
    for pattern, replacement in _PII_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _memory_context(rows: list[AgentMemory]) -> tuple[str, list[int]]:
    if not rows:
        return "", []
    lines = ["域内脱敏记忆上下文："]
    ids = []
    for row in rows:
        lines.append(f"- {redact_pii(row.key)}: {redact_pii(row.value)}")
        ids.append(int(row.id))
    return "\n".join(lines), ids


def _paired_turns(messages: list[Message]) -> list[tuple[Message, Message]]:
    pairs: list[tuple[Message, Message]] = []
    pending_user: Message | None = None
    for message in messages:
        if message.status != "done":
            continue
        if message.role == "user":
            pending_user = message
        elif message.role in ("agent", "assistant") and pending_user is not None:
            pairs.append((pending_user, message))
            pending_user = None
    return pairs


def allowed_source_ids(db: Session, owner_id: str, domain_id: int,
                       source_type: str) -> set[int]:
    """Resolve the latest append-only consent event for each source."""
    latest_ids = db.query(func.max(FinetuneSourceConsent.id).label("latest_id")).filter(
        FinetuneSourceConsent.owner_id == owner_id,
        FinetuneSourceConsent.domain_id == int(domain_id),
        FinetuneSourceConsent.source_type == source_type,
    ).group_by(FinetuneSourceConsent.source_id).subquery()
    return {int(source_id) for (source_id,) in db.query(FinetuneSourceConsent.source_id).join(
        latest_ids, FinetuneSourceConsent.id == latest_ids.c.latest_id,
    ).filter(FinetuneSourceConsent.allowed.is_(True)).all()}


def set_source_consent(db: Session, owner_id: str, source_type: str,
                       source_id: int, allowed: bool) -> FinetuneSourceConsent:
    """Append an explicit source-owner decision; never accept another user's source."""
    if source_type not in {"conversation", "memory"}:
        raise ValueError("source_type 只支持 conversation 或 memory")
    if source_type == "conversation":
        source_row = db.query(Conversation, Agent.domain_id).join(
            Agent, Agent.id == Conversation.agent_id,
        ).filter(
            Conversation.id == int(source_id), Conversation.owner_id == owner_id,
            Conversation.kind == "direct",
            Agent.owner_id == owner_id,
        ).with_for_update().first()
        source, raw_domain_id = source_row if source_row else (None, None)
        domain_id = int(raw_domain_id or 0)
    else:
        source_row = db.query(AgentMemory, Agent.domain_id).join(
            Agent, Agent.id == AgentMemory.agent_id,
        ).filter(
            AgentMemory.id == int(source_id), AgentMemory.owner_id == owner_id,
            Agent.owner_id == owner_id,
        ).with_for_update().first()
        source, raw_domain_id = source_row if source_row else (None, None)
        domain_id = int(source.domain_id or 0) if source else 0
        if source and domain_id != int(raw_domain_id or 0):
            source = None
    domain = db.query(Domain).filter(
        Domain.id == domain_id, Domain.owner_id == owner_id,
    ).first() if source and domain_id else None
    if source is None or domain is None:
        raise SourceNotOwned("来源不存在或不属于当前用户的训练域")
    if allowed and not domain.finetune_enabled:
        raise ValueError("请先由域 Owner 开启微调，再授权该训练来源")
    row = FinetuneSourceConsent(
        owner_id=owner_id, domain_id=domain_id, source_type=source_type,
        source_id=int(source_id), allowed=bool(allowed), created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    if not allowed:
        cleanup_ids = _fence_batches_using_source(
            db, owner_id, domain_id, source_type, int(source_id),
        )
    else:
        cleanup_ids = []
    db.commit()
    if cleanup_ids:
        from services.finetune_artifact_cleanup import process_pending_cleanup
        try:
            process_pending_cleanup(db, cleanup_ids=cleanup_ids)
        except Exception:  # noqa: BLE001 — committed cleanup intents retry in the worker loop
            db.rollback()
            logger.exception("Fine-tuning artifact cleanup will retry from its durable ledger")
    db.refresh(row)
    return row


def list_training_sources(db: Session, owner_id: str, domain_id: int) -> dict:
    """List only the owner's domain sources and their latest consent state."""
    domain = db.query(Domain).filter(
        Domain.id == int(domain_id), Domain.owner_id == owner_id,
    ).first()
    if domain is None:
        raise SourceNotOwned("训练域不存在")
    agents = db.query(Agent).filter(
        Agent.domain_id == domain.id, Agent.owner_id == owner_id,
    ).order_by(Agent.id.asc()).all()
    agent_ids = [int(agent.id) for agent in agents]
    agent_names = {int(agent.id): agent.name for agent in agents}
    if not agent_ids:
        return {"conversations": [], "memories": []}
    allowed_conversations = allowed_source_ids(db, owner_id, int(domain.id), "conversation")
    allowed_memories = allowed_source_ids(db, owner_id, int(domain.id), "memory")
    conversations = db.query(Conversation).filter(
        Conversation.owner_id == owner_id, Conversation.agent_id.in_(agent_ids),
        Conversation.kind == "direct",
        Conversation.channel_type.notin_(("scene", "automation")),
    ).order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(200).all()
    conversation_ids = [int(conversation.id) for conversation in conversations]
    turns_by_conversation: dict[int, list[Message]] = {}
    if conversation_ids:
        for message in db.query(Message).filter(
                Message.conversation_id.in_(conversation_ids)
        ).order_by(Message.conversation_id.asc(), Message.id.asc()).all():
            turns_by_conversation.setdefault(int(message.conversation_id), []).append(message)
    training_label_count: dict[int, int] = {}
    if conversation_ids:
        from services.finetune_history import latest_training_labels
        source_message_ids = [int(message_id) for (message_id,) in db.query(Message.id).filter(
            Message.conversation_id.in_(conversation_ids), Message.role == "user",
        ).all()]
        labels = latest_training_labels(db, owner_id, int(domain.id), source_message_ids)
        label_messages = {int(label.source_message_id) for label in labels}
        if label_messages:
            for _message_id, conversation_id in db.query(Message.id, Message.conversation_id).filter(
                    Message.id.in_(label_messages)).all():
                training_label_count[int(conversation_id)] = training_label_count.get(
                    int(conversation_id), 0) + 1
    conversation_items = []
    for conversation in conversations:
        turns = turns_by_conversation.get(int(conversation.id), [])
        conversation_items.append({
            "source_type": "conversation", "source_id": int(conversation.id),
            "title": conversation.title or "新对话",
            "agent_name": agent_names.get(int(conversation.agent_id), "Agent"),
            "updated_at": conversation.updated_at.isoformat() if conversation.updated_at else None,
            "sample_count": len(_paired_turns(turns)),
            "training_label_count": training_label_count.get(int(conversation.id), 0),
            "allowed": int(conversation.id) in allowed_conversations,
        })
    memories = db.query(AgentMemory).filter(
        AgentMemory.domain_id == domain.id, AgentMemory.owner_id == owner_id,
        AgentMemory.agent_id.in_(agent_ids),
        or_(AgentMemory.expires_at.is_(None), AgentMemory.expires_at > utcnow()),
    ).order_by(AgentMemory.updated_at.desc(), AgentMemory.id.desc()).limit(200).all()
    memory_items = [{
        "source_type": "memory", "source_id": int(memory.id), "key": memory.key,
        "memory_type": memory.memory_type,
        "agent_name": agent_names.get(int(memory.agent_id), "Agent"),
        "updated_at": memory.updated_at.isoformat() if memory.updated_at else None,
        "allowed": int(memory.id) in allowed_memories,
    } for memory in memories]
    return {"conversations": conversation_items, "memories": memory_items}


def _fence_batches_using_source(db: Session, owner_id: str, domain_id: int,
                                source_type: str, source_id: int) -> list[int]:
    from models.decision import FinetuneBatch
    from services.finetune_artifact_cleanup import enqueue_cleanup
    rows = db.query(FinetuneBatch).filter(
        FinetuneBatch.owner_id == owner_id, FinetuneBatch.domain_id == domain_id,
        FinetuneBatch.dataset_jsonl.isnot(None),
    ).with_for_update().all()
    manifest_key = {
        "conversation": "conversation_ids", "memory": "memory_ids",
        "training_label": "message_ids",
    }[source_type]
    reason = ("训练标签已更新；必须重新检查数据集后才能训练"
              if source_type == "training_label"
              else "训练来源授权已撤回；必须重新检查数据集后才能训练")
    cleanup_ids: list[int] = []
    for batch in rows:
        manifest = batch.source_manifest_json or {}
        if source_id not in {int(value) for value in manifest.get(manifest_key, [])}:
            continue
        batch.cancel_requested_at = utcnow()
        batch.training_error = reason
        batch.gate_verdict = "blocked"
        batch.gate_reason = batch.training_error
        batch.dataset_jsonl = None
        batch.data_sessions = 0
        batch.data_memories = 0
        batch.fingerprint = ""
        if batch.training_artifact_dir:
            job_dir = Path(batch.training_artifact_dir).parent
            cleanup_ids.append(enqueue_cleanup(db, owner_id, int(batch.id), job_dir))
            batch.training_artifact_dir = None
        if batch.status == "queued":
            batch.status = "failed"
            batch.training_finished_at = utcnow()
        from models.decision import DecisionModel, DecisionModelVersion
        versions = db.query(DecisionModelVersion).filter_by(
            owner_id=owner_id, source_batch_id=batch.id,
        ).with_for_update().all()
        for version in versions:
            if version.state == "production":
                model = db.query(DecisionModel).filter_by(
                    id=version.decision_model_id, owner_id=owner_id,
                ).with_for_update().first()
                if model is not None:
                    # A revoked training source must not keep serving a model derived from it.
                    model.enabled = False
                    model.updated_at = utcnow()
            version.state = "revoked"
    return cleanup_ids


def build_dataset_snapshot(db: Session, domain_id: int, owner_id: str) -> dict:
    """Create a deterministic JSONL snapshot and an internal source manifest."""
    domain = db.query(Domain).filter(
        Domain.id == int(domain_id), Domain.owner_id == owner_id,
        Domain.finetune_enabled.is_(True),
    ).first()
    if domain is None:
        raise DatasetAccessDenied("域不存在、未开启微调或当前用户不是域 Owner")

    agents = db.query(Agent).filter(
        Agent.domain_id == domain.id, Agent.owner_id == owner_id,
    ).order_by(Agent.id.asc()).all()
    agent_by_id = {int(agent.id): agent for agent in agents}
    if not agent_by_id:
        return _snapshot([], [], [])

    allowed_memory_ids = allowed_source_ids(db, owner_id, int(domain.id), "memory")
    memories = db.query(AgentMemory).filter(
        AgentMemory.domain_id == domain.id,
        AgentMemory.owner_id == owner_id,
        AgentMemory.agent_id.in_(agent_by_id),
        AgentMemory.id.in_(allowed_memory_ids),
        or_(AgentMemory.expires_at.is_(None), AgentMemory.expires_at > utcnow()),
    ).order_by(AgentMemory.agent_id.asc(), AgentMemory.id.asc()).all()
    memories_by_agent: dict[int, list[AgentMemory]] = {}
    for memory in memories:
        memories_by_agent.setdefault(int(memory.agent_id), []).append(memory)

    allowed_conversation_ids = allowed_source_ids(db, owner_id, int(domain.id), "conversation")
    from services.finetune_history import latest_training_labels
    training_labels = latest_training_labels(db, owner_id, int(domain.id))
    if not training_labels:
        return _snapshot([], [], [])
    label_by_message = {int(label.source_message_id): label for label in training_labels}
    labeled_messages = db.query(Message, Conversation, Agent).join(
        Conversation, Conversation.id == Message.conversation_id,
    ).join(Agent, Agent.id == Conversation.agent_id).filter(
        Message.id.in_(label_by_message), Message.role == "user", Message.status == "done",
        Conversation.owner_id == owner_id, Conversation.id.in_(allowed_conversation_ids),
        Conversation.kind == "direct",
        Conversation.channel_type == "web", Agent.owner_id == owner_id,
        Agent.domain_id == int(domain.id),
    ).order_by(Message.id.asc()).all()

    samples: list[dict] = []
    source_conversation_ids: list[int] = []
    source_message_ids: list[int] = []
    source_memory_ids: set[int] = set()
    source_label_ids: list[int] = []
    seen_conversation_ids: set[int] = set()
    for user_message, conversation, agent in labeled_messages:
        label = label_by_message.get(int(user_message.id))
        if label is None:
            continue
        memory_context, used_memory_ids = _memory_context(
            memories_by_agent.get(int(agent.id), []),
        )
        request = redact_pii(user_message.content)
        if memory_context:
            request = f"{memory_context}\n\n用户请求：\n{request}"
        prompt = ("判断用户请求的意图，并只返回 JSON："
                  '{"intent":"direct_answer|workspace_action|scene_invocation"}\n\n'
                  + request)
        samples.append({"messages": [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": json.dumps(
                {"intent": label.intent_label}, ensure_ascii=False, sort_keys=True,
            )},
        ]})
        source_message_ids.append(int(user_message.id))
        source_label_ids.append(int(label.id))
        seen_conversation_ids.add(int(conversation.id))
        source_memory_ids.update(used_memory_ids)
    source_conversation_ids.extend(sorted(seen_conversation_ids))

    return _snapshot(samples, source_conversation_ids, source_message_ids,
                     sorted(source_memory_ids), source_label_ids)


def snapshot_sources_currently_allowed(db: Session, owner_id: str, domain_id: int,
                                       manifest: dict | None) -> bool:
    manifest = manifest or {}
    if int(manifest.get("sample_count", 0) or 0) > 0 and (
            not manifest.get("conversation_ids") or not manifest.get("training_label_ids")):
        return False
    allowed_conversations = allowed_source_ids(db, owner_id, domain_id, "conversation")
    allowed_memories = allowed_source_ids(db, owner_id, domain_id, "memory")
    conversation_ids = {int(value) for value in manifest.get("conversation_ids", [])}
    message_ids = [int(value) for value in manifest.get("message_ids", [])]
    expected_label_ids = {int(value) for value in manifest.get("training_label_ids", [])}
    if not expected_label_ids:
        return int(manifest.get("sample_count", 0) or 0) == 0
    from services.finetune_history import latest_training_labels
    labels = latest_training_labels(db, owner_id, domain_id, message_ids)
    if {int(label.id) for label in labels} != expected_label_ids:
        return False
    source_rows = db.query(Message.id, Conversation.id).join(
        Conversation, Conversation.id == Message.conversation_id,
    ).join(Agent, Agent.id == Conversation.agent_id).filter(
        Message.id.in_(message_ids), Message.role == "user", Message.status == "done",
        Conversation.owner_id == owner_id, Conversation.id.in_(allowed_conversations),
        Conversation.kind == "direct",
        Agent.owner_id == owner_id, Agent.domain_id == int(domain_id),
    ).all()
    if {int(message_id) for message_id, _conversation_id in source_rows} != set(message_ids):
        return False
    if not {int(conversation_id) for _message_id, conversation_id in source_rows}.issubset(conversation_ids):
        return False
    return all(int(value) in allowed_conversations
               for value in conversation_ids) and all(
                   int(value) in allowed_memories for value in manifest.get("memory_ids", []))


def _snapshot(samples: list[dict], conversation_ids: list[int],
              message_ids: list[int], memory_ids: list[int] | None = None,
              training_label_ids: list[int] | None = None) -> dict:
    jsonl = "".join(json.dumps(sample, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":")) + "\n" for sample in samples)
    manifest = {
        "version": 2,
        "conversation_ids": conversation_ids,
        "message_ids": message_ids,
        "memory_ids": memory_ids or [],
        "training_label_ids": training_label_ids or [],
        "sample_count": len(samples),
    }
    return {
        "jsonl": jsonl,
        "manifest": manifest,
        "data_sessions": len(conversation_ids),
        "data_memories": len(manifest["memory_ids"]),
        "fingerprint": hashlib.sha256(jsonl.encode("utf-8")).hexdigest(),
    }
