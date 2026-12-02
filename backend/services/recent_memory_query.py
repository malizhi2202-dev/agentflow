"""Shared, permission-scoped retrieval for capability-group recent memories."""
from __future__ import annotations

from time_utils import utcnow
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from models.agent_memory import AgentMemory


def recent_capability_memories(db: Session, *, owner_id: str, domain_id: int | None,
                               capabilities: list[str], recent_since,
                               limit: int) -> list[AgentMemory]:
    """Apply owner/domain/capability filters before ordering and limiting rows."""
    query = db.query(AgentMemory).filter(
        AgentMemory.owner_id == owner_id,
        AgentMemory.created_at >= recent_since,
        (AgentMemory.expires_at.is_(None) | (AgentMemory.expires_at > utcnow())),
    )
    if domain_id is not None:
        query = query.filter(
            (AgentMemory.domain_id == domain_id) | AgentMemory.domain_id.is_(None)
        )
    else:
        query = query.filter(AgentMemory.domain_id.is_(None))

    terms = list(dict.fromkeys(
        capability.strip().lower()
        for capability in capabilities
        if isinstance(capability, str) and capability.strip()
    ))
    if terms:
        query = query.filter(or_(*[
            predicate
            for term in terms
            for predicate in (
                func.lower(AgentMemory.key).contains(term, autoescape=True),
                func.lower(AgentMemory.value).contains(term, autoescape=True),
            )
        ]))

    bounded_limit = max(0, min(int(limit), 100))
    return query.order_by(
        AgentMemory.priority.desc(), AgentMemory.created_at.desc(), AgentMemory.id.desc()
    ).limit(bounded_limit).all()
