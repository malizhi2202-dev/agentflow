"""Permission checks and safe serialization for live knowledge-source mounts."""
from __future__ import annotations

from sqlalchemy.orm import Session

from models.knowledge_source import KnowledgeSource


def _caller_has_acl_grant(db: Session | None, source: KnowledgeSource, caller_id: str) -> bool:
    if db is None or not caller_id:
        return False
    from models.agent import Agent
    from models.project import Project, ProjectMember
    from models.resource_acl import ResourceAclGrant
    from models.teams import TeamMember

    grants = db.query(ResourceAclGrant).filter(
        ResourceAclGrant.resource_type == "knowledge_source",
        ResourceAclGrant.resource_id == source.id,
    ).all()
    if not grants:
        return False
    for g in grants:
        if g.subject_type == "user" and g.subject_id == caller_id:
            return True
        if g.subject_type == "team":
            try:
                tid = int(g.subject_id)
            except (TypeError, ValueError):
                continue
            if db.query(TeamMember.id).filter_by(team_id=tid, user_id=caller_id).first() is not None:
                return True
        if g.subject_type == "project":
            try:
                pid = int(g.subject_id)
            except (TypeError, ValueError):
                continue
            if (
                db.query(Project.id).filter_by(id=pid, owner_id=caller_id).first() is not None
                or db.query(ProjectMember.id).filter_by(project_id=pid, user_id=caller_id).first() is not None
            ):
                return True
        if g.subject_type == "agent":
            try:
                aid = int(g.subject_id)
            except (TypeError, ValueError):
                continue
            if db.query(Agent.id).filter_by(id=aid, owner_id=caller_id).first() is not None:
                return True
    return False


def source_is_readable(source: KnowledgeSource | None, caller_id: str, db: Session | None = None) -> bool:
    if not source:
        return False
    if source.owner_id == caller_id or source.visibility == "public":
        return True
    return _caller_has_acl_grant(db, source, caller_id)


def source_is_available(source: KnowledgeSource | None, caller_id: str, db: Session | None = None) -> bool:
    return bool(source_is_readable(source, caller_id, db=db) and source.enabled and source.status == "indexed")


def safe_source_dict(source: KnowledgeSource, caller_id: str) -> dict:
    if source.owner_id == caller_id:
        return source.to_dict()
    result = source.to_dict(include_private_fields=False)
    # Public resources expose their catalog identity, not arbitrary user-authored prose.
    result.pop("description", None)
    return result

