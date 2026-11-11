"""项目管理 API — ORM 持久化."""
import datetime
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from database import get_db
from models.project import Project
from models.agent import Agent
from models.teams import Squad, Team, TeamMember
from sqlalchemy import or_
from auth import load_users, is_admin
from services.audit_service import log_audit

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _user(request: Request) -> dict:
    # P0-1：身份只由中间件注入（cookie > Bearer > debug 三重 opt-in）；缺省即 401
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _filter_owner(q, user: dict):
    if user.get("role") != "admin":
        q = q.filter(or_(Project.owner_id == user["id"],
                         (Project.lead_kind == "member") & (Project.lead_id == user["id"])))
    return q


def _project_dict(db: Session, project: Project) -> dict:
    data = project.to_dict()
    if project.lead_kind == "agent":
        lead = db.query(Agent).filter(Agent.id == int(project.lead_id or 0)).first()
        data["lead_name"] = lead.name if lead else "已删除的 Agent"
    elif project.lead_kind == "squad":
        lead = db.query(Squad).filter(Squad.id == int(project.lead_id or 0)).first()
        data["lead_name"] = lead.name if lead else "已删除的小队"
    elif project.lead_kind == "team":
        lead = db.query(Team).filter(Team.id == int(project.lead_id or 0)).first()
        data["lead_name"] = lead.name if lead else "已删除的团队"
    elif project.lead_kind == "member":
        lead = next((u for u in load_users().get("users", []) if u.get("id") == project.lead_id), None)
        data["lead_name"] = (lead or {}).get("name") or project.lead_id
    else:
        data["lead_name"] = "未设置"
    return data


def _validate_lead(db: Session, user: dict, kind: str, ref: str) -> None:
    if kind == "member":
        valid = any(u.get("id") == ref and u.get("active", True) for u in load_users().get("users", []))
    elif kind == "agent":
        try:
            agent_id = int(ref)
        except ValueError:
            raise HTTPException(status_code=400, detail="Agent 负责人无效")
        q = db.query(Agent).filter(Agent.id == agent_id)
        if not is_admin(user):
            q = q.filter(Agent.owner_id == user["id"])
        valid = q.first() is not None
    elif kind == "squad":
        try:
            squad_id = int(ref)
        except ValueError:
            raise HTTPException(status_code=400, detail="小队负责人无效")
        q = db.query(Squad).filter(Squad.id == squad_id, Squad.status == "active")
        if not is_admin(user):
            q = q.filter(Squad.created_by == user["id"])
        valid = q.first() is not None
    elif kind == "team":
        try:
            team_id = int(ref)
        except ValueError:
            raise HTTPException(status_code=400, detail="团队负责人无效")
        q = db.query(Team).filter(Team.id == team_id, Team.status == "active", Team.leader_agent_id.isnot(None))
        team = q.first()
        if team and not is_admin(user):
            valid = team.owner_user_id == user["id"] or db.query(TeamMember).filter(
                TeamMember.team_id == team.id, TeamMember.user_id == user["id"],
                TeamMember.role.in__(("owner", "admin", "member")),
            ).first() is not None
        else:
            valid = team is not None
    else:
        raise HTTPException(status_code=400, detail="负责人类型必须是 member、agent、team 或 squad")
    if not valid:
        raise HTTPException(status_code=400, detail="所选项目负责人不存在或当前用户无权使用")


@router.get("")
def api_list_projects(status: str | None = None, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_owner(db.query(Project), _user(request))
    if status:
        q = q.filter(Project.status == status)
    items = q.order_by(Project.updated_at.desc()).all()
    return {"projects": [_project_dict(db, p) for p in items], "total": len(items)}


@router.post("")
def api_create_project(payload: dict, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    lead_kind = payload.get("lead_kind") or None
    lead_id = str(payload.get("lead_id") or "") or None
    if bool(lead_kind) != bool(lead_id):
        raise HTTPException(status_code=400, detail="负责人类型和负责人必须同时填写")
    if lead_kind:
        _validate_lead(db, user, lead_kind, lead_id)
    project = Project(
        owner_id=user["id"], name=payload["name"],
        lead_kind=lead_kind, lead_id=lead_id,
        requirement_raw=payload.get("requirement_raw", ""),
        requirement_type=payload.get("requirement_type", "text"),
        agent_id=payload.get("agent_id") or None, workflow_id=payload.get("workflow_id") or None,
        orchestration_id=payload.get("orchestration_id") or None
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    log_audit(user["id"], user.get("name", user["id"]), "project.create", project.name, "project", "created", request.client.host if request.client else "127.0.0.1")
    return _project_dict(db, project)


@router.get("/{project_id}")
def api_get_project(project_id: int, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_owner(db.query(Project).filter(Project.id == project_id), _user(request))
    p = q.first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    return _project_dict(db, p)


@router.put("/{project_id}")
def api_update_project(project_id: int, payload: dict, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    q = _filter_owner(db.query(Project).filter(Project.id == project_id), user)
    p = q.first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    if "lead_kind" in payload or "lead_id" in payload:
        kind = payload.get("lead_kind", p.lead_kind or "member")
        ref = str(payload.get("lead_id", p.lead_id or user["id"]))
        _validate_lead(db, user, kind, ref)
        p.lead_kind, p.lead_id = kind, ref
    for f in ("name", "requirement_raw", "requirement_type", "agent_id", "workflow_id", "orchestration_id"):
        if f in payload:
            setattr(p, f, payload[f] or None if f in ("agent_id", "workflow_id", "orchestration_id") else payload[f])
    p.updated_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(p)
    log_audit(user["id"], user.get("name", user["id"]), "project.update", p.name, "project", "updated", request.client.host if request.client else "127.0.0.1")
    return _project_dict(db, p)


@router.delete("/{project_id}")
def api_delete_project(project_id: int, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    q = _filter_owner(db.query(Project).filter(Project.id == project_id), user)
    p = q.first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    db.delete(p)
    db.commit()
    log_audit(user["id"], user.get("name", user["id"]), "project.delete", p.name, "project", "deleted", request.client.host if request.client else "127.0.0.1")
    return {"status": "deleted"}


@router.post("/{project_id}/parse")
def api_parse_requirement(project_id: int, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_owner(db.query(Project).filter(Project.id == project_id), _user(request))
    p = q.first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    raw = p.requirement_raw or ""
    p.parsed_summary = f"[AI 解析] {raw[:200]}{'...' if len(raw) > 200 else ''}"
    db.commit()
    return {"status": "parsed", "summary": p.parsed_summary}


@router.post("/upload-legacy")
def api_upload_legacy(payload: dict, request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    git_url = payload.get("git_url", "")
    if not git_url:
        raise HTTPException(status_code=400, detail="git_url 不能为空")
    project = Project(
        owner_id=user["id"],
        name=f"Legacy: {git_url.split('/')[-1]}" if '/' in git_url else git_url,
        requirement_raw=f"Git URL: {git_url}",
        requirement_type="legacy",
        parsed_summary=f"[AI 扫描] 正在克隆 {git_url} 并分析代码结构...",
        agent_id=payload.get("agent_id"),
        workflow_id=payload.get("workflow_id"),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    log_audit(user["id"], user.get("name", user["id"]), "project.legacy_upload", git_url, "project", "legacy project created", request.client.host if request.client else "127.0.0.1")
    return project.to_dict()
