"""Permission checks and safe serialization for live knowledge-source mounts."""
from __future__ import annotations

from models.knowledge_source import KnowledgeSource


def source_is_readable(source: KnowledgeSource | None, caller_id: str) -> bool:
    return bool(source and (source.owner_id == caller_id or source.visibility == "public"))


def source_is_available(source: KnowledgeSource | None, caller_id: str) -> bool:
    return bool(source_is_readable(source, caller_id) and source.enabled and source.status == "indexed")


def safe_source_dict(source: KnowledgeSource, caller_id: str) -> dict:
    if source.owner_id == caller_id:
        return source.to_dict()
    result = source.to_dict(include_private_fields=False)
    # Public resources expose their catalog identity, not arbitrary user-authored prose.
    result.pop("description", None)
    return result

