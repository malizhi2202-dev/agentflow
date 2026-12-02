"""Manage live read-only KnowledgeSource references on Projects and Agents."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from database import get_db
from models.agent import Agent
from models.knowledge_mount import AgentKnowledgeSourceMount, ProjectKnowledgeSourceMount
from models.knowledge_source import KnowledgeSource
from models.project import Project
from services.knowledge_mounts import safe_source_dict, source_is_available, source_is_readable
from services.project_access import can_read_project

def _workspace_context(request: Request, db: Session = Depends(get_db)) -> None:
    user = _user(request)
    from services.workspaces import user_in_workspace
    request.state.workspace_user = user_in_workspace(
        db, user, request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    )


router = APIRouter(tags=["knowledge-mounts"], dependencies=[Depends(_workspace_context)])


def _user(request: Request) -> dict:
    user = getattr(request.state, "workspace_user", None) or getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _target_id(payload: dict) -> int:
    value = payload.get("knowledge_source_id")
    if isinstance(value, bool):
        raise HTTPException(status_code=400, detail="knowledge_source_id 无效")
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="knowledge_source_id 无效")
    if result <= 0:
        raise HTTPException(status_code=400, detail="knowledge_source_id 无效")
    return result


def _mountable_source(db: Session, source_id: int, user: dict) -> KnowledgeSource:
    source = db.query(KnowledgeSource).filter(KnowledgeSource.id == source_id).first()
    if not source or not source_is_readable(source, str(user.get("id") or "")):
        raise HTTPException(status_code=404, detail="资料源不存在或不可挂载")
    if not source.enabled or source.status != "indexed":
        raise HTTPException(status_code=409, detail="资料源必须已启用且完成索引后才能挂载")
    return source


def _project_for_read(db: Session, project_id: int, user: dict) -> Project:
    project_query = db.query(Project).filter(Project.id == project_id)
    if user.get("workspace_id") is not None:
        project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
    project = project_query.first()
    if not project or not can_read_project(db, project, user):
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


def _owned_project(db: Session, project_id: int, user: dict) -> Project:
    project_query = db.query(Project).filter(Project.id == project_id)
    if user.get("workspace_id") is not None:
        project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
    project = project_query.first()
    if not project or project.owner_id != user.get("id"):
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


def _owned_agent(db: Session, agent_id: int, user: dict) -> Agent:
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.owner_id == user.get("id")).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    return agent


def _mount_dict(mount, source: KnowledgeSource | None, caller_id: str) -> dict:
    available = source_is_available(source, caller_id)
    return {
        "id": mount.id,
        "knowledge_source_id": mount.knowledge_source_id,
        "available": available,
        "source": safe_source_dict(source, caller_id) if available and source else None,
        "created_at": mount.created_at.isoformat() if mount.created_at else None,
    }


@router.get("/api/knowledge-source-catalog")
def knowledge_source_catalog(request: Request, db: Session = Depends(get_db),
                            limit: int = 100, offset: int = 0):
    """List sources the caller can mount, with public rows safely redacted."""
    user = _user(request)
    caller_id = str(user.get("id") or "")
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))
    query = db.query(KnowledgeSource).filter(
        KnowledgeSource.enabled.is_(True), KnowledgeSource.status == "indexed",
        or_(KnowledgeSource.owner_id == caller_id, KnowledgeSource.visibility == "public"),
    )
    total = query.count()
    rows = query.order_by(KnowledgeSource.name.asc(), KnowledgeSource.id.asc()).offset(offset).limit(limit).all()
    return {"sources": [safe_source_dict(source, caller_id) for source in rows], "total": total}


@router.get("/api/projects/{project_id}/knowledge-source-mounts")
def list_project_knowledge_source_mounts(project_id: int, request: Request,
                                         db: Session = Depends(get_db)):
    user = _user(request)
    _project_for_read(db, project_id, user)
    mounts = db.query(ProjectKnowledgeSourceMount).filter_by(
        project_id=project_id
    ).order_by(ProjectKnowledgeSourceMount.id.asc()).all()
    rows = []
    for mount in mounts:
        source = db.query(KnowledgeSource).filter_by(id=mount.knowledge_source_id).first()
        rows.append(_mount_dict(mount, source, str(user.get("id") or "")))
    return {"mounts": rows, "total": len(rows)}


@router.post("/api/projects/{project_id}/knowledge-source-mounts", status_code=201)
def mount_knowledge_source_to_project(project_id: int, payload: dict, request: Request,
                                     db: Session = Depends(get_db)):
    user = _user(request)
    _owned_project(db, project_id, user)
    source = _mountable_source(db, _target_id(payload), user)
    mount = db.query(ProjectKnowledgeSourceMount).filter_by(
        project_id=project_id, knowledge_source_id=source.id
    ).first()
    created = mount is None
    if created:
        mount = ProjectKnowledgeSourceMount(
            project_id=project_id, knowledge_source_id=source.id, mounted_by=user["id"]
        )
        db.add(mount)
        db.commit()
        db.refresh(mount)
    else:
        db.commit()
    response = _mount_dict(mount, source, str(user["id"]))
    response["created"] = created
    return response


@router.delete("/api/projects/{project_id}/knowledge-source-mounts/{source_id}")
def unmount_knowledge_source_from_project(project_id: int, source_id: int, request: Request,
                                          db: Session = Depends(get_db)):
    user = _user(request)
    _owned_project(db, project_id, user)
    mount = db.query(ProjectKnowledgeSourceMount).filter_by(
        project_id=project_id, knowledge_source_id=source_id
    ).first()
    if not mount:
        raise HTTPException(status_code=404, detail="挂载不存在")
    db.delete(mount)
    db.commit()
    return {"ok": True}


@router.get("/api/agents/{agent_id}/knowledge-source-mounts")
def list_agent_knowledge_source_mounts(agent_id: int, request: Request,
                                       db: Session = Depends(get_db)):
    user = _user(request)
    _owned_agent(db, agent_id, user)
    mounts = db.query(AgentKnowledgeSourceMount).filter_by(
        agent_id=agent_id
    ).order_by(AgentKnowledgeSourceMount.id.asc()).all()
    rows = []
    for mount in mounts:
        source = db.query(KnowledgeSource).filter_by(id=mount.knowledge_source_id).first()
        rows.append(_mount_dict(mount, source, str(user.get("id") or "")))
    return {"mounts": rows, "total": len(rows)}


@router.post("/api/agents/{agent_id}/knowledge-source-mounts", status_code=201)
def mount_knowledge_source_to_agent(agent_id: int, payload: dict, request: Request,
                                    db: Session = Depends(get_db)):
    user = _user(request)
    _owned_agent(db, agent_id, user)
    source = _mountable_source(db, _target_id(payload), user)
    mount = db.query(AgentKnowledgeSourceMount).filter_by(
        agent_id=agent_id, knowledge_source_id=source.id
    ).first()
    created = mount is None
    if created:
        mount = AgentKnowledgeSourceMount(
            agent_id=agent_id, knowledge_source_id=source.id, mounted_by=user["id"]
        )
        db.add(mount)
        db.commit()
        db.refresh(mount)
    else:
        db.commit()
    response = _mount_dict(mount, source, str(user["id"]))
    response["created"] = created
    return response


@router.delete("/api/agents/{agent_id}/knowledge-source-mounts/{source_id}")
def unmount_knowledge_source_from_agent(agent_id: int, source_id: int, request: Request,
                                        db: Session = Depends(get_db)):
    user = _user(request)
    _owned_agent(db, agent_id, user)
    mount = db.query(AgentKnowledgeSourceMount).filter_by(
        agent_id=agent_id, knowledge_source_id=source_id
    ).first()
    if not mount:
        raise HTTPException(status_code=404, detail="挂载不存在")
    db.delete(mount)
    db.commit()
    return {"ok": True}
