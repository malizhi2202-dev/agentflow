"""四主体统一权限视角与授权撤销 API + 工作区级知识源直建接口（Wave 3 · REQUIREMENTS.md §6.4）."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from auth import get_current_user, is_admin
from database import get_db
from models.agent import Agent
from models.knowledge_mount import AgentKnowledgeSourceMount, ProjectKnowledgeSourceMount
from models.knowledge_source import KnowledgeSource, SOURCE_TYPES
from models.memory_space import AgentMemorySpaceMount, MemorySpace
from models.project import Project
from models.resource_acl import ACL_PERMISSIONS, ACL_RESOURCE_TYPES, ACL_SUBJECT_TYPES, ResourceAclGrant
from models.rsi import AgentRsiMemoryMount, Memory
from models.teams import Team
from services.workspaces import user_in_workspace
from time_utils import utcnow

router = APIRouter(tags=["resource-acl"])


def _actor(request: Request, db: Session = Depends(get_db)) -> dict:
    requested = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    return user_in_workspace(db, get_current_user(request), requested)


def _resolve_resource(db: Session, resource_type: str, resource_id: int, user: dict) -> tuple[object, str, str]:
    if resource_type not in ACL_RESOURCE_TYPES:
        raise HTTPException(status_code=400, detail="不支持的资源类型")
    if resource_type == "knowledge_source":
        row = db.query(KnowledgeSource).filter_by(id=resource_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="知识源不存在")
        owner_id = str(row.owner_id or "")
        visibility = str(row.visibility or "private")
    elif resource_type == "memory_space":
        row = db.query(MemorySpace).filter_by(id=resource_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="记忆空间不存在")
        owner_id = str(row.owner_id or "")
        visibility = str(getattr(row, "visibility", "private") or "private")
    else:
        row = db.query(Memory).filter_by(id=resource_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="记忆条目不存在")
        owner_id = str(getattr(row, "owner_id", "") or "")
        visibility = str(getattr(row, "visibility", "private") or "private")

    caller_id = str(user.get("id") or "")
    can_manage = bool(is_admin(user) or (owner_id and owner_id == caller_id))
    if not can_manage and visibility != "public":
        has_grant = db.query(ResourceAclGrant.id).filter_by(
            resource_type=resource_type, resource_id=resource_id, subject_type="user", subject_id=caller_id,
        ).first() is not None
        if not has_grant:
            raise HTTPException(status_code=404, detail="资源不存在或无权查看")
    return row, owner_id, visibility


def _subject_display(db: Session, subject_type: str, subject_id: str) -> str:
    if subject_type == "user":
        return f"用户 · {subject_id}"
    if subject_type == "project":
        p = db.query(Project).filter_by(id=int(subject_id)).first() if subject_id.isdigit() else None
        return f"项目 · {p.name}" if p else f"项目 #{subject_id}"
    if subject_type == "team":
        t = db.query(Team).filter_by(id=int(subject_id)).first() if subject_id.isdigit() else None
        return f"团队 · {t.name}" if t else f"团队 #{subject_id}"
    if subject_type == "agent":
        a = db.query(Agent).filter_by(id=int(subject_id)).first() if subject_id.isdigit() else None
        return f"Agent · {a.name}" if a else f"Agent #{subject_id}"
    return f"{subject_type}:{subject_id}"


@router.get("/api/acl/{resource_type}/{resource_id}")
def get_resource_acl(
    resource_type: str,
    resource_id: int,
    user: dict = Depends(_actor),
    db: Session = Depends(get_db),
):
    _row, owner_id, visibility = _resolve_resource(db, resource_type, resource_id, user)
    workspace_id = int(user.get("workspace_id") or 1)
    can_manage = bool(is_admin(user) or (owner_id and owner_id == user["id"]))

    explicit_rows = db.query(ResourceAclGrant).filter_by(
        workspace_id=workspace_id, resource_type=resource_type, resource_id=resource_id,
    ).order_by(ResourceAclGrant.id.asc()).all()

    grants = [
        {**g.to_dict(), "display_name": _subject_display(db, g.subject_type, g.subject_id), "origin": "grant"}
        for g in explicit_rows
    ]

    # 汇总实时挂载关系（只读展示挂载来源，满足 REQUIREMENTS.md §6.4「显示挂载/授权来源」）
    mounts: list[dict] = []
    if resource_type == "knowledge_source":
        for pm in db.query(ProjectKnowledgeSourceMount).filter_by(knowledge_source_id=resource_id).all():
            mounts.append({
                "subject_type": "project",
                "subject_id": str(pm.project_id),
                "display_name": _subject_display(db, "project", str(pm.project_id)),
                "origin": "mount",
            })
        for am in db.query(AgentKnowledgeSourceMount).filter_by(knowledge_source_id=resource_id).all():
            mounts.append({
                "subject_type": "agent",
                "subject_id": str(am.agent_id),
                "display_name": _subject_display(db, "agent", str(am.agent_id)),
                "origin": "mount",
            })
    elif resource_type == "memory_space":
        for am in db.query(AgentMemorySpaceMount).filter_by(memory_space_id=resource_id).all():
            mounts.append({
                "subject_type": "agent",
                "subject_id": str(am.agent_id),
                "display_name": _subject_display(db, "agent", str(am.agent_id)),
                "origin": "mount",
            })
    elif resource_type == "memory":
        for am in db.query(AgentRsiMemoryMount).filter_by(memory_id=resource_id).all():
            mounts.append({
                "subject_type": "agent",
                "subject_id": str(am.agent_id),
                "display_name": _subject_display(db, "agent", str(am.agent_id)),
                "origin": "mount",
            })

    combined = [*grants, *mounts]
    summary = {
        "users": len({f"{x['subject_id']}" for x in combined if x["subject_type"] == "user"}) + (1 if owner_id else 0),
        "projects": len({f"{x['subject_id']}" for x in combined if x["subject_type"] == "project"}),
        "teams": len({f"{x['subject_id']}" for x in combined if x["subject_type"] == "team"}),
        "agents": len({f"{x['subject_id']}" for x in combined if x["subject_type"] == "agent"}),
    }

    return {
        "resource_type": resource_type,
        "resource_id": resource_id,
        "owner_id": owner_id,
        "visibility": visibility,
        "can_manage": can_manage,
        "grants": grants,
        "mounts": mounts,
        "summary": summary,
    }


@router.post("/api/acl/{resource_type}/{resource_id}/grants", status_code=201)
def create_resource_acl_grant(
    resource_type: str,
    resource_id: int,
    payload: dict,
    user: dict = Depends(_actor),
    db: Session = Depends(get_db),
):
    _row, owner_id, _vis = _resolve_resource(db, resource_type, resource_id, user)
    if not (is_admin(user) or (owner_id and owner_id == user["id"])):
        raise HTTPException(status_code=403, detail="仅资源拥有者或管理员可调整授权")

    subject_type = str(payload.get("subject_type") or "").strip()
    subject_id = str(payload.get("subject_id") or "").strip()
    permission = str(payload.get("permission") or "read").strip()
    if subject_type not in ACL_SUBJECT_TYPES:
        raise HTTPException(status_code=400, detail="subject_type 必须是 user / project / team / agent 之一")
    if not subject_id:
        raise HTTPException(status_code=400, detail="subject_id 不能为空")
    if permission not in ACL_PERMISSIONS:
        raise HTTPException(status_code=400, detail="permission 必须是 read / mount / manage 之一")

    workspace_id = int(user.get("workspace_id") or 1)
    existing = db.query(ResourceAclGrant).filter_by(
        workspace_id=workspace_id,
        resource_type=resource_type,
        resource_id=resource_id,
        subject_type=subject_type,
        subject_id=subject_id,
    ).first()
    if existing:
        existing.permission = permission
        db.commit()
        db.refresh(existing)
        return {"ok": True, "grant": {**existing.to_dict(), "display_name": _subject_display(db, subject_type, subject_id)}}

    row = ResourceAclGrant(
        workspace_id=workspace_id,
        resource_type=resource_type,
        resource_id=resource_id,
        subject_type=subject_type,
        subject_id=subject_id,
        permission=permission,
        granted_by=user["id"],
        created_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"ok": True, "grant": {**row.to_dict(), "display_name": _subject_display(db, subject_type, subject_id)}}


@router.delete("/api/acl/{resource_type}/{resource_id}/grants/{grant_id}", status_code=204)
def delete_resource_acl_grant(
    resource_type: str,
    resource_id: int,
    grant_id: int,
    user: dict = Depends(_actor),
    db: Session = Depends(get_db),
):
    _row, owner_id, _vis = _resolve_resource(db, resource_type, resource_id, user)
    if not (is_admin(user) or (owner_id and owner_id == user["id"])):
        raise HTTPException(status_code=403, detail="仅资源拥有者或管理员可撤销授权")
    workspace_id = int(user.get("workspace_id") or 1)
    grant = db.query(ResourceAclGrant).filter_by(
        id=grant_id, workspace_id=workspace_id, resource_type=resource_type, resource_id=resource_id,
    ).first()
    if grant is None:
        raise HTTPException(status_code=404, detail="授权记录不存在")
    db.delete(grant)
    db.commit()
    return Response(status_code=204)


@router.get("/api/knowledge-sources")
def list_workspace_knowledge_sources(
    agent_id: int | None = Query(default=None),
    user: dict = Depends(_actor),
    db: Session = Depends(get_db),
):
    """工作区级知识源列表（不强制要求先选 Agent，支持查看个人、工作区及公开资料源）."""
    caller_id = str(user["id"])
    workspace_id = int(user.get("workspace_id") or 1)
    q = db.query(KnowledgeSource).filter(
        or_(KnowledgeSource.workspace_id == workspace_id, KnowledgeSource.workspace_id.is_(None)),
    )
    if agent_id is not None:
        q = q.filter(KnowledgeSource.agent_id == agent_id)
    if not is_admin(user):
        granted_ids = [
            r.resource_id
            for r in db.query(ResourceAclGrant.resource_id).filter_by(
                workspace_id=workspace_id, resource_type="knowledge_source", subject_type="user", subject_id=caller_id,
            ).all()
        ]
        predicates = [KnowledgeSource.owner_id == caller_id, KnowledgeSource.visibility == "public"]
        if granted_ids:
            predicates.append(KnowledgeSource.id.in_(granted_ids))
        q = q.filter(or_(*predicates))
    rows = q.order_by(KnowledgeSource.id.desc()).limit(100).all()
    return {
        "sources": [
            r.to_dict() if (is_admin(user) or r.owner_id == caller_id) else r.to_dict(include_private_fields=False)
            for r in rows
        ],
    }


@router.post("/api/knowledge-sources", status_code=201)
def create_workspace_knowledge_source(
    payload: dict,
    user: dict = Depends(_actor),
    db: Session = Depends(get_db),
):
    """工作区级直接登记知识源（agent_id 可选，后续可按需挂载给多个项目或 Agent）."""
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体无效")
    name = str(payload.get("name") or "").strip()
    url = str(payload.get("url") or "").strip()
    source_type = str(payload.get("source_type") or "http_api").strip()
    if not name:
        raise HTTPException(status_code=400, detail="请输入资料源名称")
    if not url:
        raise HTTPException(status_code=400, detail="请输入资料源连接地址")
    if source_type not in SOURCE_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的资料源类型: {source_type}")

    agent_id = payload.get("agent_id")
    if agent_id is not None and agent_id != "":
        agent = db.query(Agent).filter_by(id=int(agent_id)).first()
        if agent is None or (not is_admin(user) and agent.owner_id != user["id"]):
            raise HTTPException(status_code=404, detail="目标 Agent 不存在")
        agent_id = int(agent_id)
    else:
        agent_id = None

    visibility = "public" if payload.get("visibility") == "public" else "private"
    now = utcnow()
    row = KnowledgeSource(
        agent_id=agent_id,
        workspace_id=int(user.get("workspace_id") or 1),
        project_id=int(payload["project_id"]) if payload.get("project_id") else None,
        team_id=int(payload["team_id"]) if payload.get("team_id") else None,
        owner_id=user["id"],
        visibility=visibility,
        name=name[:128],
        source_type=source_type,
        url=url[:1024],
        config_json=payload.get("config_json") if isinstance(payload.get("config_json"), dict) else {},
        enabled=bool(payload.get("enabled", True)),
        description=str(payload.get("description") or "")[:1000],
        status="indexed",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"ok": True, "source": row.to_dict()}
