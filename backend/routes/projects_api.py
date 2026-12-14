"""项目管理 API — ORM 持久化."""
from time_utils import utcnow
import datetime
import os
import secrets
import re
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from database import get_db
import config
from models.project import Project, ProjectMember
from models.project_resource import ProjectResource
from models.runtime_executor import RuntimeExecutor
from models.runtime_registry import RuntimeRegistry
from models.memory_space import MemorySpace, MemorySpaceEntry, MemorySpaceDocument, MemorySpaceDocumentChunk
from models.agent import Agent
from models.teams import Squad, Team, TeamMember
from models.workspace import WorkspaceMember
from sqlalchemy import and_, case, func, or_
from auth import load_users, is_admin, has_permission
from services.audit_service import log_audit



_MEMORY_UPLOAD_ROOT = config.MEMORY_UPLOAD_ROOT

def _workspace_context(request: Request, db: Session = Depends(get_db)) -> None:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    from services.workspaces import user_in_workspace
    request.state.workspace_user = user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))


def _workspace_user(request: Request) -> dict:
    user = getattr(request.state, "workspace_user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


router = APIRouter(prefix="/api/projects", tags=["projects"], dependencies=[Depends(_workspace_context)])


def _delivery_owner(db, project_id, request, *, lock=False):
    user = _workspace_user(request)
    query = db.query(Project).filter_by(id=project_id, owner_id=user['id'], workspace_id=user['workspace_id'])
    if not (query.with_for_update() if lock else query).first():
        raise HTTPException(404, '项目不存在')
    return dict(project_id=project_id, workspace_id=user['workspace_id'], owner=user['id'])


@router.get('/{project_id}/delivery')
def delivery_history(project_id: int, request: Request, db: Session = Depends(get_db)):
    from models.delivery import DeliveryDecision, DeliveryPolicy
    from models.delivery import DeliveryIncident
    from services.delivery_incidents import CHECKS
    from routes.tasks_api import _visible
    scope = _delivery_owner(db, project_id, request)
    policy = db.query(DeliveryPolicy).filter_by(**scope).first()
    rows = db.query(DeliveryDecision).filter_by(**scope).order_by(DeliveryDecision.run_id.desc()).limit(40)
    records = []
    for row in rows:
        try:
            item = _visible(db, _workspace_user(request), row.task_id)
        except HTTPException:
            continue
        if item.project_id == project_id:
            from services.delivery_recovery import plan_for
            from time_utils import utcnow
            record = {k:getattr(row,k) for k in ('run_id','task_id','agent_id','action','report',
                                                        'attempt','skill_id','lesson','verified_scene_id','created_at')}
            plan = row.report.get('recovery')
            if not plan and row.action not in ('review','continue'):
                plan = plan_for(row.report,row.action)
                if plan:
                    plan['status'] = 'suggested'
            if plan:
                if plan.get('status') in ('pending','started') and (utcnow()-row.created_at).total_seconds() >= 120:
                    plan = {**plan,'status':'fallback'}
                record['report'] = {**row.report,'recovery':plan}
            records.append(record)
    incidents = db.query(DeliveryIncident).filter_by(**scope).order_by(DeliveryIncident.run_id.desc()).limit(40)
    for row in incidents:
        if row.category not in CHECKS:
            continue
        try:
            item = _visible(db, _workspace_user(request), row.task_id)
        except HTTPException:
            continue
        if item.project_id == project_id:
            label,_,check = CHECKS[row.category]
            records.append(dict(incident=row.key,run_id=row.run_id,task_id=row.task_id,agent_id=row.agent_id,
                action=label,skill_id=row.skill_id,lesson=row.lesson,
                verified_scene_id=(row.reflection or {}).get('verified_scene_id'),
                report={'lesson':(row.reflection or {}).get('text'), 'check':check,
                        'model':(row.reflection or {}).get('model'), 'source_run':(row.reflection or {}).get('run')}))
    from services.delivery_coordination import settings
    from services.delivery_health import live
    return {'enabled': bool(policy and policy.enabled), 'auto_learn':bool(policy and policy.auto_learn),
            'live':live(db,scope,_workspace_user(request)) if policy and policy.enabled else [],
            'coordination':settings(db,scope),'records': records}


@router.put('/{project_id}/delivery')
def delivery_setting(project_id: int, body: dict, request: Request, db: Session = Depends(get_db)):
    from models.delivery import DeliveryPolicy, DeliveryDecision
    from services.agent_execution_context import mounted_skills, _skill_source_fingerprint
    from routes.tasks_api import _visible
    scope = _delivery_owner(db, project_id, request, lock=True)
    if not has_permission(_workspace_user(request),'project:write'):
        raise HTTPException(403,'需要项目写入权限')
    if 'experts' in body:
        from services.delivery_coordination import configure
        configure(db,scope,body)
    elif type(body.get('enabled')) is bool:
        policy = db.get(DeliveryPolicy, project_id)
        if not policy:
            policy = DeliveryPolicy(**scope)
            db.add(policy)
        policy.owner = scope['owner']
        policy.workspace_id = scope['workspace_id']
        policy.enabled = body['enabled']
        policy.auto_learn = policy.enabled and body.get('auto_learn') is True
    elif type(body.get('run_id')) is int and body.get('lesson') in ('published','withdrawn'):
        if 'incident' in body:
            from models.delivery import DeliveryIncident
            if not isinstance(body['incident'],str):
                raise HTTPException(422,'无效记录')
            row = db.query(DeliveryIncident).filter_by(**scope,key=body['incident']).with_for_update().first()
        else:
            row = db.query(DeliveryDecision).filter_by(**scope, run_id=body['run_id']).with_for_update().first()
        if not row or not row.skill_id or _visible(db, _workspace_user(request), row.task_id).project_id != project_id:
            raise HTTPException(404, '未找到候选经验')
        if body['lesson'] == 'published':
            if row.lesson != 'pending' or not any(
                s.id == row.skill_id and _skill_source_fingerprint(s) == row.skill_version
                for s in mounted_skills(db, row.agent_id, scope['owner'])
            ):
                raise HTTPException(409, 'Skill 已变化或经验已处理')
        row.lesson = body['lesson']
    else:
        raise HTTPException(422, '无效操作')
    db.commit()
    return {'ok':True}


_MEMORY_ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".py", ".js", ".json"}
_MEMORY_MAX_UPLOAD_SIZE = 10 * 1024 * 1024
_PROJECT_PLANNING_STATUSES = {"planned", "in_progress", "paused", "completed", "cancelled"}
_PROJECT_PRIORITIES = {"urgent", "high", "medium", "low", "none"}


def _remove_memory_document_file(memory_space_id: int, file_path: str) -> None:
    allowed_dir = os.path.realpath(os.path.join(_MEMORY_UPLOAD_ROOT, str(memory_space_id)))
    stored_path = os.path.realpath(file_path)
    if stored_path.startswith(allowed_dir + os.sep) and os.path.isfile(stored_path):
        os.unlink(stored_path)


def _append_project_resource_change(db: Session, project: Project, user: dict) -> None:
    """Persist an ID-only project hint in the resource mutation transaction."""
    from services import declarative

    declarative.append_change(
        db, "project", str(project.id), user["id"], "update",
        payload={"project_id": project.id},
    )


def _user(request: Request) -> dict:
    # P0-1：身份只由中间件注入（cookie > Bearer > debug 三重 opt-in）；缺省即 401
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _filter_owner(q, user: dict):
    from auth import is_admin
    if not is_admin(user):
        q = q.filter(Project.owner_id == user["id"])
    return q


def _filter_visible(q, user: dict):
    from auth import is_admin
    workspace_id = user.get("workspace_id")
    if workspace_id is None:
        return q.filter(Project.id == -1)
    q = q.filter(Project.workspace_id == workspace_id)
    if not is_admin(user):
        member_projects = q.session.query(ProjectMember.project_id).filter(
            ProjectMember.user_id == user["id"]
        )
        q = q.filter(or_(Project.owner_id == user["id"], Project.visibility == "public",
                         Project.id.in_(member_projects)))
    return q


def _visibility(value: str) -> str:
    if value not in ("private", "public"):
        raise HTTPException(status_code=400, detail="公开范围只能是 private 或 public")
    return value


def _project_text(value, field: str, max_length: int, *, empty_as_null: bool = True) -> str | None:
    if value is None or (value == "" and empty_as_null):
        return None
    if not isinstance(value, str) or len(value) > max_length:
        raise HTTPException(status_code=400, detail=f"{field} must be text no longer than {max_length} characters")
    return value


def _project_resource_label(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail="label 必须是文本或 null")
    return value.strip() or None


def _project_resource_position(value, default: int) -> int:
    if value is None:
        return default
    if type(value) is not int or not -(2 ** 31) <= value < 2 ** 31:
        raise HTTPException(status_code=400, detail="position 必须是 32 位整数")
    return value


def _next_project_resource_position(db: Session, project_id: int) -> int:
    current_max = db.query(func.max(ProjectResource.position)).filter_by(project_id=project_id).scalar()
    return int(current_max) + 1 if current_max is not None else 0


def _project_calendar_date(value, field: str) -> datetime.date | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail=f"{field} must use YYYY-MM-DD")
    try:
        parsed = datetime.date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field} must use YYYY-MM-DD")
    if parsed.isoformat() != value:
        raise HTTPException(status_code=400, detail=f"{field} must use YYYY-MM-DD")
    return parsed


def _project_enum(value, field: str, allowed: set[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        values = ", ".join(sorted(allowed))
        raise HTTPException(status_code=400, detail=f"invalid {field}; valid values: {values}")
    return value


def _is_public_project_outsider(db: Session, project: Project, viewer: dict) -> bool:
    from services.project_access import is_project_member
    return (
        project.visibility == "public"
        and not is_admin(viewer)
        and project.owner_id != viewer.get("id")
        and not is_project_member(db, project.id, viewer.get("id", ""))
    )


def _project_resources(db: Session, project: Project, viewer: dict, *,
                       is_public_outsider: bool) -> list[dict]:
    can_read_local_path = is_admin(viewer) or project.owner_id == viewer.get("id")
    resources = [row.to_dict(include_local_path=can_read_local_path)
                 for row in db.query(ProjectResource).filter_by(
                     project_id=project.id
                 ).order_by(ProjectResource.position.asc(), ProjectResource.id.asc()).all()]
    if is_public_outsider:
        for resource in resources:
            resource["url"] = ""
            for field in ("id", "executor_id", "created_by"):
                resource.pop(field, None)
    return resources


def _project_dict(db: Session, project: Project, viewer: dict) -> dict:
    from services.project_access import can_use_project, is_project_member
    data = project.to_dict()
    data["can_use"] = bool(can_use_project(db, project, viewer))
    is_public_outsider = _is_public_project_outsider(db, project, viewer)
    if data.get("orchestration_id"):
        from models.orchestration import OrchestrationInstance
        scene = db.query(OrchestrationInstance).filter_by(
            id=data["orchestration_id"],
        ).first()
        if scene is None or (
            scene.owner_id != viewer.get("id")
            and scene.visibility != "public"
            and not is_admin(viewer)
        ):
            # The project stores a live reference. Once the source is no longer
            # readable, hide it immediately instead of preserving a stale ID.
            data["orchestration_id"] = None
    if is_public_outsider:
        for field in ("owner_id", "lead_kind", "lead_id", "agent_id", "workflow_id",
                      "orchestration_id"):
            data.pop(field, None)
    data["resources"] = _project_resources(db, project, viewer, is_public_outsider=is_public_outsider)
    space = db.query(MemorySpace).filter(MemorySpace.project_id == project.id).first()
    can_read_space = bool(space and (
        is_admin(viewer) or space.owner_id == viewer.get("id") or space.visibility == "public"
        or is_project_member(db, project.id, viewer.get("id", ""))
    ))
    data["memory_space"] = space.to_dict() if can_read_space else None
    if is_public_outsider and data["memory_space"] is not None:
        data["memory_space"].pop("owner_id", None)
    if is_public_outsider:
        data["lead_name"] = None
    elif project.lead_kind == "agent":
        lead = db.query(Agent).filter(Agent.id == int(project.lead_id or 0)).first()
        data["lead_name"] = lead.name if lead else "已删除的 Agent"
    elif project.lead_kind == "squad":
        from services.team_service import team_for_legacy_squad_id
        try:
            lead = team_for_legacy_squad_id(db, int(project.lead_id or 0))
        except (TypeError, ValueError):
            lead = None
        data["lead_name"] = lead.name if lead else "团队映射不可用"
    elif project.lead_kind == "team":
        lead = db.query(Team).filter(Team.id == int(project.lead_id or 0)).first()
        data["lead_name"] = lead.name if lead else "已删除的团队"
    elif project.lead_kind == "member":
        lead = next((u for u in load_users().get("users", []) if u.get("id") == project.lead_id), None)
        data["lead_name"] = (lead or {}).get("name") or project.lead_id
    else:
        data["lead_name"] = "未设置"
    return data


def _managed_project(db: Session, project_id: int, user: dict) -> Project:
    project = (db.query(Project).filter(
        Project.id == project_id, Project.workspace_id == user.get("workspace_id")
    ).with_for_update().first())
    if not project or not _can_write_project(user, project):
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


def _can_write_project(user: dict, project: Project) -> bool:
    """Honor project ownership or the caller's explicit project:write grant."""
    return project.owner_id == user.get("id") or has_permission(user, "project:write")


def _repo_url(value) -> str:
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail="仓库地址无效")
    value = value.strip()
    if not value or len(value) > 1024 or any(ord(char) < 32 for char in value):
        raise HTTPException(status_code=400, detail="仓库地址无效")
    # Git's common SCP-style SSH syntax has no URL userinfo/password component.
    if re.fullmatch(r"git@[A-Za-z0-9.-]+:[A-Za-z0-9_.\-/]+(?:\.git)?", value):
        return value.rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme not in ("https", "ssh", "git") or not parsed.hostname:
        raise HTTPException(status_code=400, detail="仓库地址只支持 https、ssh 或 git URL")
    if parsed.password is not None or (parsed.username and not (parsed.scheme == "ssh" and parsed.username == "git")):
        raise HTTPException(status_code=400, detail="仓库地址不能包含用户名凭据或密码")
    if parsed.query or parsed.fragment:
        raise HTTPException(status_code=400, detail="仓库地址不能包含 query 或 fragment")
    return value.rstrip("/")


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
            q = q.filter(or_(Agent.owner_id == user["id"], Agent.visibility == "public"))
        valid = q.first() is not None
    elif kind == "squad":
        from services.team_service import team_for_legacy_squad_id, member_role
        try:
            squad_id = int(ref)
        except ValueError:
            raise HTTPException(status_code=400, detail="小队负责人无效")
        team = team_for_legacy_squad_id(db, squad_id)
        valid = bool(team and team.status == "active" and team.leader_agent_id is not None and (
            is_admin(user) or team.owner_user_id == user["id"]
            or member_role(db, team, user["id"]) in ("owner", "admin", "member")
        ))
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


def _validate_default_agent(db: Session, user: dict, value) -> int | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        agent_id = int(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="默认 Agent 编号无效")
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not agent or (not is_admin(user) and agent.owner_id != user["id"] and agent.visibility != "public"):
        raise HTTPException(status_code=400, detail="默认 Agent 不存在或当前用户无权使用")
    return agent_id


def _validate_scene_reference(db: Session, user: dict, scene_id) -> int | None:
    """A project may reference only a scene its owner can currently use."""
    if scene_id in (None, ""):
        return None
    from models.orchestration import OrchestrationInstance

    if isinstance(scene_id, bool) or not isinstance(scene_id, (int, str)):
        raise HTTPException(status_code=404, detail="场景不存在")
    try:
        normalized_id = int(scene_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="场景不存在")
    if normalized_id < 1 or (isinstance(scene_id, str) and str(normalized_id) != scene_id.strip()):
        raise HTTPException(status_code=404, detail="场景不存在")
    scene = db.query(OrchestrationInstance).filter_by(id=normalized_id).first()
    if scene is None or (
        scene.owner_id != user.get("id")
        and scene.visibility != "public"
        and not is_admin(user)
    ):
        raise HTTPException(status_code=404, detail="场景不存在")
    return normalized_id


@router.get("")
def api_list_projects(status: str | None = None, planning_status: str | None = None,
                      request: Request = None, db: Session = Depends(get_db)):
    user = _workspace_user(request)
    q = _filter_visible(db.query(Project), user)
    if status:
        q = q.filter(Project.status == status)
    if planning_status:
        planning_status = _project_enum(planning_status, "planning_status", _PROJECT_PLANNING_STATUSES)
        q = q.filter(Project.planning_status == planning_status)
    items = q.order_by(Project.updated_at.desc()).all()
    return {"projects": [_project_dict(db, p, user) for p in items], "total": len(items)}


@router.get("/search")
def api_search_projects(request: Request, q: str | None = None,
                        limit: int = Query(default=20, ge=1),
                        offset: int = Query(default=0, ge=0),
                        include_closed: bool = False,
                        db: Session = Depends(get_db)):
    """Search visible projects with ranking and pagination."""
    user = _workspace_user(request)
    phrase = " ".join((q or "").split()).casefold()
    if not phrase:
        raise HTTPException(status_code=400, detail="q parameter is required")

    # Treat user text literally: '%' and '_' are search characters, not SQL wildcards.
    escaped_phrase = phrase.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    phrase_pattern = f"%{escaped_phrase}%"
    title = func.lower(Project.name)
    search_fields = [
        ("title", title, Project.name),
        ("description", func.lower(func.coalesce(Project.description, "")), Project.description),
        ("summary", func.lower(func.coalesce(Project.parsed_summary, "")), Project.parsed_summary),
        ("requirement", func.lower(func.coalesce(Project.requirement_raw, "")), Project.requirement_raw),
    ]
    phrase_matches = {
        name: expression.like(phrase_pattern, escape="\\")
        for name, expression, _ in search_fields
    }
    phrase_title = phrase_matches["title"]
    phrase_description = phrase_matches["description"]
    terms = [term for term in phrase.split(" ") if term]
    escaped_terms = [term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                     for term in terms]
    field_term_matches = {
        name: [expression.like(f"%{term}%", escape="\\") for term in escaped_terms]
        for name, expression, _ in search_fields
    }
    term_title_matches = field_term_matches["title"]
    all_title_terms = and_(*term_title_matches)
    all_terms_match = and_(*(
        or_(*(field_term_matches[name][index] for name, _, _ in search_fields))
        for index in range(len(escaped_terms))
    ))

    query = _filter_visible(db.query(Project), user).filter(
        or_(phrase_title, phrase_description, all_terms_match)
    )
    if not include_closed:
        query = query.filter(~Project.status.in_(("completed", "cancelled")))

    rank_cases = [
        (title == phrase, 0),
        (title.like(f"{escaped_phrase}%", escape="\\"), 1),
        (phrase_title, 2),
        (all_title_terms, 3),
        (phrase_description, 4),
    ]
    rank_cases.extend((phrase_matches[name], value) for name, value in
                      (("summary", 5), ("requirement", 6)))
    rank = case(*rank_cases, else_=7)
    cancelled_rank = case(
        (and_(Project.status == "cancelled", title != phrase), 1),
        else_=0,
    )
    rows = query.order_by(cancelled_rank.asc(), rank.asc(), Project.updated_at.desc(), Project.id.desc()) \
        .offset(offset).limit(min(limit, 50)).all()

    results = []
    for project in rows:
        project_title = project.name.casefold()
        python_fields = [
            ("title", project.name or ""),
            ("description", project.description or ""),
            ("summary", project.parsed_summary or ""),
            ("requirement", project.requirement_raw or ""),
        ]
        title_lower = project_title
        source = "title" if phrase in title_lower or all(term in title_lower for term in terms) else None
        if source is None:
            source = next((name for name in ("description", "summary", "requirement")
                           if phrase in dict(python_fields)[name].casefold()), None)
        if source is None:
            source = next((name for name, value in python_fields
                           if all(term in value.casefold() for term in terms)), None)
        if source is None:
            source = "multiple" if len(terms) > 1 else next((
                name for name, value in python_fields if any(term in value.casefold() for term in terms)
            ), "description")
        item = _project_dict(db, project, user)
        item["match_source"] = source
        snippet_text = dict(python_fields).get(source, "")
        if source not in ("title", "multiple") and snippet_text:
            index = snippet_text.casefold().find(phrase)
            if index < 0:
                index = min((snippet_text.casefold().find(term) for term in terms
                             if snippet_text.casefold().find(term) >= 0), default=0)
            start = max(0, index - 48)
            item["matched_snippet"] = snippet_text[start:start + 160]
        results.append(item)
    return {"projects": results}


@router.get("/{project_id}/members")
def api_list_project_members(project_id: int, request: Request,
                             limit: int = Query(default=20, ge=1, le=100),
                             offset: int = Query(default=0, ge=0),
                             db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = db.query(Project).filter(Project.id == project_id, Project.workspace_id == user.get("workspace_id")).first()
    from services.project_access import can_use_project
    if not project or not can_use_project(db, project, user):
        raise HTTPException(status_code=404, detail="项目成员不存在")
    users = load_users().get("users", [])
    users_by_id = {row.get("id"): row for row in users}
    query = db.query(ProjectMember).filter(ProjectMember.project_id == project.id)
    total = query.count()
    rows = query.order_by(ProjectMember.created_at.asc(), ProjectMember.id.asc()).offset(offset).limit(limit).all()
    owner = users_by_id.get(project.owner_id, {"id": project.owner_id, "name": project.owner_id})
    return {"owner": {"id": project.owner_id, "name": owner.get("name") or project.owner_id},
            "members": [row.to_dict(users_by_id.get(row.user_id)) for row in rows],
            "total": total, "limit": limit, "offset": offset}


@router.get("/{project_id}/owner-transfer-options")
def api_project_owner_transfer_options(project_id: int, request: Request,
                                       db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.workspace_id == user.get("workspace_id"),
    ).first()
    if project is None or (project.owner_id != user.get("id") and not is_admin(user)):
        raise HTTPException(status_code=404, detail="项目不存在")
    workspace_members = db.query(WorkspaceMember).filter_by(
        workspace_id=project.workspace_id,
    ).order_by(WorkspaceMember.user_id.asc()).all()
    active_users = {row.get("id"): row for row in load_users().get("users", [])
                    if row.get("active", True)}
    candidates = []
    for member in workspace_members:
        candidate = active_users.get(member.user_id)
        if candidate is None or candidate["id"] == project.owner_id:
            continue
        candidates.append({"id": candidate["id"],
                           "name": candidate.get("name") or candidate["id"]})
    candidates.sort(key=lambda row: (row["name"].casefold(), row["id"]))
    return {"owners": candidates}


@router.post("/{project_id}/transfer-owner")
def api_transfer_project_owner(project_id: int, payload: dict, request: Request,
                              db: Session = Depends(get_db)):
    user = _workspace_user(request)
    if set(payload) - {"new_owner_id"}:
        raise HTTPException(status_code=400, detail="请求包含不支持的字段")
    from services.project_owner_handoff import OwnerHandoffError, transfer_project_owner
    try:
        transfer_project_owner(
            db, project_id=project_id, workspace_id=int(user["workspace_id"]),
            actor=user, new_owner_id=payload.get("new_owner_id"),
            ip=request.client.host if request.client else "127.0.0.1",
        )
    except OwnerHandoffError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    project = db.query(Project).filter_by(
        id=project_id, workspace_id=user["workspace_id"],
    ).first()
    return {"project": _project_dict(db, project, user)}


@router.post("/{project_id}/members", status_code=201)
def api_add_project_member(project_id: int, payload: dict, request: Request,
                           db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = (db.query(Project).filter(
        Project.id == project_id, Project.workspace_id == user.get("workspace_id")
    ).with_for_update().first())
    if not project or (project.owner_id != user["id"] and not is_admin(user)):
        raise HTTPException(status_code=404, detail="项目不存在")
    user_id = payload.get("user_id")
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(status_code=400, detail="请选择项目成员")
    user_id = user_id.strip()
    if user_id == project.owner_id:
        raise HTTPException(status_code=400, detail="项目拥有者不能重复添加为成员")
    target = next((row for row in load_users().get("users", [])
                   if row.get("id") == user_id and row.get("active", True)), None)
    if target is None:
        raise HTTPException(status_code=400, detail="所选用户不存在或已停用")
    from models.workspace import WorkspaceMember
    if not db.query(WorkspaceMember.id).filter_by(
            workspace_id=project.workspace_id, user_id=user_id).first():
        raise HTTPException(status_code=400, detail="项目成员必须先加入项目所属工作区")
    exists = db.query(ProjectMember).filter_by(project_id=project.id, user_id=user_id).first()
    if exists:
        raise HTTPException(status_code=409, detail="该用户已经是项目成员")
    from time_utils import utcnow
    row = ProjectMember(project_id=project.id, user_id=user_id, added_by=user["id"], created_at=utcnow())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"member": row.to_dict(target)}


@router.delete("/{project_id}/members/{user_id}")
def api_remove_project_member(project_id: int, user_id: str, request: Request,
                              db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = (db.query(Project).filter(
        Project.id == project_id, Project.workspace_id == user.get("workspace_id")
    ).with_for_update().first())
    if not project or (project.owner_id != user["id"] and not is_admin(user)):
        raise HTTPException(status_code=404, detail="项目不存在")
    row = db.query(ProjectMember).filter_by(project_id=project.id, user_id=user_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="项目成员不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.post("")
def api_create_project(payload: dict, request: Request = None, db: Session = Depends(get_db)):
    user = _workspace_user(request)
    lead_kind = payload.get("lead_kind") or None
    lead_id = str(payload.get("lead_id") or "") or None
    if bool(lead_kind) != bool(lead_id):
        raise HTTPException(status_code=400, detail="负责人类型和负责人必须同时填写")
    if lead_kind:
        _validate_lead(db, user, lead_kind, lead_id)
        if lead_kind == "squad":
            from services.team_service import team_for_legacy_squad_id
            lead_kind = "team"
            lead_id = str(team_for_legacy_squad_id(db, int(lead_id)).id)
    project = Project(
        owner_id=user["id"], workspace_id=user["workspace_id"], name=payload["name"],
        lead_kind=lead_kind, lead_id=lead_id,
        requirement_raw=payload.get("requirement_raw", ""),
        requirement_type=payload.get("requirement_type", "text"),
        description=_project_text(payload.get("description"), "description", 10000),
        icon=_project_text(payload.get("icon"), "icon", 64),
        priority=_project_enum(payload.get("priority", "none"), "priority", _PROJECT_PRIORITIES),
        planning_status=_project_enum(payload.get("planning_status", "planned"), "planning_status", _PROJECT_PLANNING_STATUSES),
        start_date=_project_calendar_date(payload.get("start_date"), "start_date"),
        due_date=_project_calendar_date(payload.get("due_date"), "due_date"),
        agent_id=_validate_default_agent(db, user, payload.get("agent_id")), workflow_id=payload.get("workflow_id") or None,
        orchestration_id=_validate_scene_reference(db, user, payload.get("orchestration_id")),
        visibility=_visibility(payload.get("visibility", "private")),
    )
    db.add(project)
    db.flush()
    db.add(MemorySpace(
        project_id=project.id, owner_id=user["id"], name=f"{project.name} 记忆空间",
        description=f"项目「{project.name}」的共享上下文与资料。", visibility="private",
    ))
    code_resource = payload.get("code_resource")
    bundled_resources = payload.get("resources")
    if code_resource is not None and bundled_resources is not None:
        raise HTTPException(status_code=400, detail="code_resource 与 resources 不能同时填写")
    if bundled_resources is not None:
        if not isinstance(bundled_resources, list):
            raise HTTPException(status_code=400, detail="resources 必须是数组")
        seen_repositories: set[tuple[str, str]] = set()
        seen_local_executors: set[str] = set()
        next_position: int | None = None
        for resource in bundled_resources:
            if not isinstance(resource, dict):
                raise HTTPException(status_code=400, detail="每个项目资源都必须是对象")
            resource_type = resource.get("type", "github_repo")
            default_position = 0 if next_position is None else next_position
            position = _project_resource_position(resource.get("position"), default_position)
            if resource_type == "local_directory":
                executor_id = resource.get("executor_id")
                if isinstance(executor_id, str) and executor_id in seen_local_executors:
                    raise HTTPException(status_code=409, detail="同一执行器只能绑定一个本地目录")
                if isinstance(executor_id, str):
                    seen_local_executors.add(executor_id)
                _add_local_directory_resource(
                    db, project, resource, user, commit=False,
                    label=_project_resource_label(resource.get("label")),
                    position=position,
                )
            elif resource_type == "github_repo":
                url = _repo_url(resource.get("url"))
                ref = resource.get("ref", "")
                branch_hint = resource.get("default_branch_hint", "")
                if not isinstance(ref, str) or len(ref) > 255 or any(ord(char) < 32 for char in ref):
                    raise HTTPException(status_code=400, detail="ref 必须是 255 字符以内的文本")
                if not isinstance(branch_hint, str) or len(branch_hint) > 255 or any(ord(char) < 32 for char in branch_hint):
                    raise HTTPException(status_code=400, detail="default_branch_hint 必须是 255 字符以内的文本")
                identity = (url, ref)
                if identity in seen_repositories or db.query(ProjectResource.id).filter_by(
                        project_id=project.id, type=resource_type, url=url, ref=ref).first():
                    raise HTTPException(status_code=409, detail="该仓库和 ref 已关联到项目")
                seen_repositories.add(identity)
                db.add(ProjectResource(
                    project_id=project.id, type=resource_type, url=url, ref=ref,
                    default_branch_hint=branch_hint, created_by=user["id"],
                    label=_project_resource_label(resource.get("label")),
                    position=position,
                ))
            else:
                raise HTTPException(status_code=400, detail="不支持的项目资源类型")
            next_position = max(default_position, position + 1)
    elif code_resource is not None:
        if not isinstance(code_resource, dict):
            raise HTTPException(status_code=400, detail="代码资源必须是对象")
        resource_type = code_resource.get("type", "github_repo")
        if resource_type == "local_directory":
            _add_local_directory_resource(
                db, project, code_resource, user, commit=False,
                label=_project_resource_label(code_resource.get("label")), position=0,
            )
        elif resource_type == "github_repo":
            url = _repo_url(code_resource.get("url"))
            ref = code_resource.get("ref", "")
            branch_hint = code_resource.get("default_branch_hint", "")
            if not isinstance(ref, str) or len(ref) > 255 or any(ord(char) < 32 for char in ref):
                raise HTTPException(status_code=400, detail="ref 必须是 255 字符以内的文本")
            if not isinstance(branch_hint, str) or len(branch_hint) > 255 or any(ord(char) < 32 for char in branch_hint):
                raise HTTPException(status_code=400, detail="default_branch_hint 必须是 255 字符以内的文本")
            db.add(ProjectResource(
                project_id=project.id, type=resource_type, url=url, ref=ref,
                default_branch_hint=branch_hint, created_by=user["id"],
                label=_project_resource_label(code_resource.get("label")), position=0,
            ))
        else:
            raise HTTPException(status_code=400, detail="不支持的项目资源类型")
    db.flush()
    from services import declarative
    declarative.append_change(
        db, "project", str(project.id), user["id"], "create",
        payload={"project_id": project.id},
    )
    resource_count = db.query(ProjectResource.id).filter_by(project_id=project.id).count()
    for _ in range(resource_count):
        _append_project_resource_change(db, project, user)
    db.commit()
    db.refresh(project)
    log_audit(user["id"], user.get("name", user["id"]), "project.create", project.name, "project", "created", request.client.host if request.client else "127.0.0.1")
    return _project_dict(db, project, user)


@router.get("/{project_id}")
def api_get_project(project_id: int, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_visible(db.query(Project).filter(Project.id == project_id), _workspace_user(request))
    p = q.first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    return _project_dict(db, p, _workspace_user(request))


@router.post("/{project_id}/invoke-scene", status_code=200)
def api_invoke_project_scene(project_id: int, payload: dict, request: Request,
                             db: Session = Depends(get_db)):
    """Run the Project's current Scene using the caller's project/workspace access."""
    from models.orchestration import OrchestrationInstance
    from services.orchestration_executor import SceneExecutionError, execute_scene
    from services.project_access import can_use_project

    user = _workspace_user(request)
    project = db.query(Project).filter(Project.id == project_id, Project.workspace_id == user.get("workspace_id")).first()
    if project is None or not can_use_project(db, project, user):
        # Public Project visibility is read-only; it does not grant execution
        # access to tasks, private context, or the Project's Scene.
        raise HTTPException(status_code=404, detail="项目不存在")
    scene_id = project.orchestration_id
    if scene_id is None:
        raise HTTPException(status_code=409, detail="项目尚未关联场景")
    scene = db.query(OrchestrationInstance).filter_by(id=scene_id).first()
    if scene is None or (
        scene.owner_id != user["id"] and scene.visibility != "public"
        and not is_admin(user)
    ):
        raise HTTPException(status_code=404, detail="项目场景不存在或当前不可用")
    scene_input = payload.get("input", {}) if isinstance(payload, dict) else None
    if not isinstance(scene_input, dict):
        raise HTTPException(status_code=400, detail="场景输入必须是 JSON 对象")

    actor = user
    try:
        result = execute_scene(
            db, scene, actor["id"], scene_input,
            trigger_source="project", project_id=project.id,
            workspace_id=actor["workspace_id"],
        )
    except SceneExecutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **result}


@router.get("/{project_id}/resources")
def api_list_project_resources(project_id: int, request: Request,
                                db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = _filter_visible(db.query(Project).filter(Project.id == project_id), user).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    resources = _project_resources(
        db, project, user, is_public_outsider=_is_public_project_outsider(db, project, user),
    )
    return {"resources": resources, "total": len(resources)}


@router.post("/{project_id}/resources", status_code=201)
def api_add_project_resource(project_id: int, payload: dict, request: Request,
                             db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = _managed_project(db, project_id, user)
    resource_type = payload.get("type", "github_repo")
    default_position = _next_project_resource_position(db, project.id)
    label = _project_resource_label(payload.get("label"))
    position = _project_resource_position(payload.get("position"), default_position)
    if resource_type == "local_directory":
        result = _add_local_directory_resource(
            db, project, payload, user, commit=False, label=label, position=position,
        )
        _append_project_resource_change(db, project, user)
        db.commit()
        return result
    if resource_type != "github_repo":
        raise HTTPException(status_code=400, detail="不支持的项目资源类型")
    url = _repo_url(payload.get("url"))
    ref = payload.get("ref", "")
    branch_hint = payload.get("default_branch_hint", "")
    if not isinstance(ref, str) or len(ref) > 255 or any(ord(char) < 32 for char in ref):
        raise HTTPException(status_code=400, detail="ref 必须是 255 字符以内的文本")
    if not isinstance(branch_hint, str) or len(branch_hint) > 255 or any(ord(char) < 32 for char in branch_hint):
        raise HTTPException(status_code=400, detail="default_branch_hint 必须是 255 字符以内的文本")
    exists = db.query(ProjectResource.id).filter_by(
        project_id=project.id, type=resource_type, url=url, ref=ref
    ).first()
    if exists:
        raise HTTPException(status_code=409, detail="该仓库和 ref 已关联到项目")
    row = ProjectResource(project_id=project.id, type=resource_type, url=url,
                          ref=ref, default_branch_hint=branch_hint, created_by=user["id"],
                          label=label, position=position)
    db.add(row)
    _append_project_resource_change(db, project, user)
    db.commit()
    db.refresh(row)
    return {"resource": row.to_dict()}


def _add_local_directory_resource(db: Session, project: Project, payload: dict,
                                  user: dict, *, commit: bool = True,
                                  label: str | None = None, position: int | None = None) -> dict:
    """Bind a user-supplied path to the project's owner's exact executor.

    The API validates syntax and ownership only. The daemon validates the
    filesystem path on the machine that owns it.
    """
    from fastapi import HTTPException
    from services import runtime_registry

    executor_id = payload.get("executor_id")
    path = payload.get("local_path")
    mode = payload.get("execution_mode", "in_place")
    if not isinstance(executor_id, str) or not executor_id:
        raise HTTPException(status_code=400, detail="请选择本地执行器")
    if not isinstance(path, str) or not path.strip() or len(path) > 1024:
        raise HTTPException(status_code=400, detail="本地目录路径必填且不能超过 1024 个字符")
    path = path.strip()
    if any(ord(char) < 32 for char in path):
        raise HTTPException(status_code=400, detail="本地目录路径不能包含控制字符")
    import os
    import ntpath
    if not (os.path.isabs(path) or ntpath.isabs(path)):
        raise HTTPException(status_code=400, detail="本地目录路径必须是绝对路径")
    if mode not in ("in_place", "worktree"):
        raise HTTPException(status_code=400, detail="本地目录执行方式仅支持 in_place 或 worktree")
    executor = db.query(RuntimeExecutor).filter_by(
        id=executor_id, owner_id=project.owner_id, revoked_at=None,
    ).first()
    if executor is None:
        # Do not let project admins bind a different user's private machine.
        raise HTTPException(status_code=404, detail="执行器不存在")
    registered = db.query(RuntimeRegistry).filter(
        RuntimeRegistry.executor_id == executor.id,
        RuntimeRegistry.owner_id == executor.owner_id,
    ).all()
    if not any(runtime.cli in ("dsh", "codex")
               and runtime_registry._task_execution_ready(db, runtime)
               for runtime in registered):
        raise HTTPException(status_code=400, detail="执行器需在线且支持 AgentFlow 任务执行")
    if not any(runtime.cli in ("dsh", "codex")
               and runtime_registry._task_execution_ready(db, runtime)
               and runtime_registry._has_capability(runtime, "local_directory_v1")
               for runtime in registered):
        raise HTTPException(status_code=400, detail="执行器未声明本地目录能力，请先升级并重新连接")
    if mode == "worktree" and not any(
            runtime.cli in ("dsh", "codex")
            and runtime_registry._task_execution_ready(db, runtime)
            and runtime_registry._has_capability(runtime, "local_directory_worktree_v1")
            for runtime in registered):
        raise HTTPException(status_code=400, detail="执行器未声明本地目录 worktree 能力，请先升级并重新连接")
    duplicate = db.query(ProjectResource.id).filter_by(
        project_id=project.id, type="local_directory", executor_id=executor.id,
    ).first()
    if duplicate:
        raise HTTPException(status_code=409, detail="该项目在此执行器上已绑定本地目录")
    row = ProjectResource(
        project_id=project.id, type="local_directory", url=path, ref="",
        default_branch_hint="", executor_id=executor.id,
        execution_mode=mode, created_by=user["id"], label=label,
        position=(position if position is not None else _next_project_resource_position(db, project.id)),
    )
    db.add(row)
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return {"resource": row.to_dict(include_local_path=True)}


@router.put("/{project_id}/resources/{resource_id}")
def api_update_project_resource(project_id: int, resource_id: int, payload: dict,
                                request: Request, db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = _managed_project(db, project_id, user)
    row = db.query(ProjectResource).filter_by(id=resource_id, project_id=project.id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="项目资源不存在")
    if row.type == "local_directory" and "url" in payload:
        raise HTTPException(status_code=400, detail="本地目录请使用 local_path 更新路径")
    if row.type == "github_repo" and any(field in payload for field in ("local_path", "execution_mode")):
        raise HTTPException(status_code=400, detail="Git 仓库不支持本地目录参数")
    next_label = row.label
    if "label" in payload:
        next_label = _project_resource_label(payload["label"])
    next_position = row.position
    if "position" in payload and payload["position"] is not None:
        next_position = _project_resource_position(payload["position"], row.position)
    if row.type == "local_directory":
        path = payload.get("local_path", row.url)
        mode = payload.get("execution_mode", row.execution_mode)
        executor_id = payload.get("executor_id", row.executor_id)
        if (not isinstance(path, str) or not path.strip() or len(path) > 1024
                or any(ord(char) < 32 for char in path)):
            raise HTTPException(status_code=400, detail="本地目录路径无效")
        import os
        import ntpath
        path = path.strip()
        if not (os.path.isabs(path) or ntpath.isabs(path)):
            raise HTTPException(status_code=400, detail="本地目录路径必须是绝对路径")
        if mode not in ("in_place", "worktree"):
            raise HTTPException(status_code=400, detail="本地目录执行方式仅支持 in_place 或 worktree")
        if not isinstance(executor_id, str) or not executor_id:
            raise HTTPException(status_code=400, detail="请选择本地执行器")
        from models.runtime_registry import RuntimeRegistry
        from services import runtime_registry
        executor = db.query(RuntimeExecutor).filter_by(
            id=executor_id, owner_id=project.owner_id, revoked_at=None,
        ).first()
        if executor is None:
            raise HTTPException(status_code=404, detail="执行器不存在")
        registered = db.query(RuntimeRegistry).filter_by(
            executor_id=executor.id, owner_id=project.owner_id,
        ).all()
        task_runtimes = [runtime for runtime in registered
                         if runtime.cli in ("dsh", "codex")
                         and runtime_registry._task_execution_ready(db, runtime)]
        if executor_id != row.executor_id and not any(
                runtime_registry._has_capability(runtime, "local_directory_v1")
                for runtime in task_runtimes):
            raise HTTPException(status_code=400, detail="执行器未声明本地目录能力，请先升级并重新连接")
        if mode == "worktree":
            if not any(runtime_registry._has_capability(runtime, "local_directory_worktree_v1")
                       for runtime in task_runtimes):
                raise HTTPException(status_code=400, detail="执行器未声明本地目录 worktree 能力，请先升级并重新连接")
        if executor_id != row.executor_id and db.query(ProjectResource.id).filter_by(
                project_id=project.id, type="local_directory", executor_id=executor_id,
        ).filter(ProjectResource.id != row.id).first():
            raise HTTPException(status_code=409, detail="该项目在此执行器上已绑定本地目录")
        changed = path != row.url or mode != row.execution_mode or executor_id != row.executor_id
        row.url = path
        row.execution_mode = mode
        row.executor_id = executor_id
        row.label = next_label
        row.position = next_position
        if changed:
            from services.executor_queue import invalidate_project_resource_runs
            invalidate_project_resource_runs(db, project.id, "本地目录配置被修改")
        _append_project_resource_change(db, project, user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="该项目在此执行器上已绑定本地目录")
        db.refresh(row)
        return {"resource": row.to_dict(include_local_path=True)}
    changed = False
    next_url = row.url
    if "url" in payload:
        next_url = _repo_url(payload["url"])
        changed = next_url != row.url
    for field, max_length in (("ref", 255), ("default_branch_hint", 255)):
        if field in payload:
            value = payload[field]
            if value is None:
                value = ""
            if not isinstance(value, str) or len(value) > max_length or any(ord(char) < 32 for char in value):
                raise HTTPException(status_code=400, detail=f"{field} 必须是 {max_length} 字符以内的文本")
            changed = changed or getattr(row, field) != value
            setattr(row, field, value)
    if changed and db.query(ProjectResource.id).filter(
        ProjectResource.project_id == project.id,
        ProjectResource.type == "github_repo",
        ProjectResource.url == next_url,
        ProjectResource.ref == row.ref,
        ProjectResource.id != row.id,
    ).first():
        raise HTTPException(status_code=409, detail="该仓库和 ref 已关联到项目")
    row.url = next_url
    if changed:
        from services.executor_queue import invalidate_project_resource_runs
        invalidate_project_resource_runs(db, project.id, "Git 仓库分支配置被修改")
    row.label = next_label
    row.position = next_position
    _append_project_resource_change(db, project, user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="该仓库和 ref 已关联到项目")
    db.refresh(row)
    return {"resource": row.to_dict(include_local_path=True)}


@router.delete("/{project_id}/resources/{resource_id}")
def api_delete_project_resource(project_id: int, resource_id: int, request: Request,
                                db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = _managed_project(db, project_id, user)
    row = db.query(ProjectResource).filter_by(id=resource_id, project_id=project.id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="项目资源不存在")
    from services.executor_queue import invalidate_project_resource_runs
    invalidate_project_resource_runs(db, project.id, "资源已删除")
    db.delete(row)
    _append_project_resource_change(db, project, user)
    db.commit()
    return {"ok": True}


@router.put("/{project_id}")
def api_update_project(project_id: int, payload: dict, request: Request = None, db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = db.query(Project).filter(
        Project.id == project_id, Project.workspace_id == user["workspace_id"]
    ).with_for_update().first()
    if not project or not _can_write_project(user, project):
        raise HTTPException(status_code=404, detail="项目不存在")
    from services import declarative
    before_hash = declarative.canonical_hash(project.to_dict())
    if "visibility" in payload:
        project.visibility = _visibility(payload["visibility"])
    if "lead_kind" in payload or "lead_id" in payload:
        kind = payload.get("lead_kind") or None
        ref = str(payload.get("lead_id") or "") or None
        if bool(kind) != bool(ref):
            raise HTTPException(status_code=400, detail="负责人类型和负责人必须同时填写")
        if kind:
            _validate_lead(db, user, kind, ref)
            if kind == "squad":
                from services.team_service import team_for_legacy_squad_id
                kind = "team"
                ref = str(team_for_legacy_squad_id(db, int(ref)).id)
        project.lead_kind, project.lead_id = kind, ref
    for f in ("name", "requirement_raw", "requirement_type", "agent_id", "workflow_id", "orchestration_id"):
        if f in payload:
            if f == "agent_id":
                value = _validate_default_agent(db, user, payload[f])
            elif f == "orchestration_id":
                value = _validate_scene_reference(db, user, payload[f])
            elif f == "workflow_id":
                value = payload[f] or None
            else:
                value = payload[f]
            setattr(project, f, value)
    if "description" in payload:
        project.description = _project_text(
            payload["description"], "description", 10000, empty_as_null=False,
        )
    if "icon" in payload:
        project.icon = _project_text(payload["icon"], "icon", 64, empty_as_null=False)
    if "priority" in payload:
        project.priority = _project_enum(payload["priority"], "priority", _PROJECT_PRIORITIES)
    if "planning_status" in payload:
        project.planning_status = _project_enum(payload["planning_status"], "planning_status", _PROJECT_PLANNING_STATUSES)
    if "start_date" in payload:
        project.start_date = _project_calendar_date(payload["start_date"], "start_date")
    if "due_date" in payload:
        project.due_date = _project_calendar_date(payload["due_date"], "due_date")
    project.updated_at = utcnow()
    after_hash = declarative.canonical_hash(project.to_dict())
    declarative.append_change(
        db, "project", str(project.id), user["id"], "update",
        before_hash=before_hash, after_hash=after_hash,
        payload={"project_id": project.id},
    )
    db.commit()
    db.refresh(project)
    log_audit(user["id"], user.get("name", user["id"]), "project.update", project.name, "project", "updated", request.client.host if request.client else "127.0.0.1")
    return _project_dict(db, project, user)


@router.put("/{project_id}/memory-space")
def api_update_memory_space(project_id: int, payload: dict, request: Request = None,
                            db: Session = Depends(get_db)):
    user = _workspace_user(request)
    project = db.query(Project).filter(Project.id == project_id, Project.workspace_id == user.get("workspace_id")).first()
    if not project or (project.owner_id != user["id"] and not is_admin(user)):
        raise HTTPException(status_code=404, detail="项目记忆空间不存在")
    space = db.query(MemorySpace).filter(
        MemorySpace.project_id == project.id,
    ).with_for_update().first()
    if not space:
        raise HTTPException(status_code=404, detail="项目记忆空间不存在")
    if "visibility" in payload:
        space.visibility = _visibility(payload["visibility"])
    for field in ("name", "description"):
        if field in payload:
            value = payload[field]
            if not isinstance(value, str) or (field == "name" and not value.strip()):
                raise HTTPException(status_code=400, detail=f"{field} 格式无效")
            setattr(space, field, value.strip() if field == "name" else value)
    space.updated_at = utcnow()
    db.commit()
    db.refresh(space)
    return space.to_dict()


def _get_memory_space(db: Session, project_id: int, user: dict, *, write: bool = False) -> MemorySpace:
    project = db.query(Project).filter(
        Project.id == project_id, Project.workspace_id == user.get("workspace_id")
    ).first()
    if project is None:
        raise HTTPException(status_code=404, detail="项目记忆空间不存在")
    space_query = db.query(MemorySpace).filter(MemorySpace.project_id == project.id)
    if write:
        space_query = space_query.with_for_update()
    space = space_query.first()
    if not space:
        raise HTTPException(status_code=404, detail="项目记忆空间不存在")
    if write:
        allowed = space.owner_id == user.get("id") or is_admin(user)
    else:
        from services.project_access import can_use_project
        allowed = (space.visibility == "public" or is_admin(user)
                   or bool(can_use_project(db, project, user)))
    if not allowed:
        raise HTTPException(status_code=404, detail="项目记忆空间不存在")
    return space


def _memory_entry_payload(payload: dict, existing: MemorySpaceEntry | None = None) -> tuple[str, str]:
    title = payload.get("title", existing.title if existing else "")
    content = payload.get("content", existing.content if existing else "")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 160:
        raise HTTPException(status_code=400, detail="资料标题不能为空，且不能超过160个字符")
    if not isinstance(content, str) or not content.strip() or len(content) > 50000:
        raise HTTPException(status_code=400, detail="资料内容不能为空，且不能超过50000个字符")
    return title.strip(), content.strip()


@router.get("/{project_id}/memory-space/entries")
def api_list_memory_entries(project_id: int, request: Request,
                            db: Session = Depends(get_db),
                            limit: int = Query(default=20, ge=1, le=100),
                            offset: int = Query(default=0, ge=0)):
    space = _get_memory_space(db, project_id, _workspace_user(request))
    query = db.query(MemorySpaceEntry).filter(MemorySpaceEntry.memory_space_id == space.id)
    total = query.count()
    rows = query.order_by(MemorySpaceEntry.updated_at.desc(), MemorySpaceEntry.id.desc()).offset(offset).limit(limit).all()
    return {"entries": [row.to_dict() for row in rows], "total": total,
            "limit": limit, "offset": offset}


@router.post("/{project_id}/memory-space/entries")
def api_create_memory_entry(project_id: int, payload: dict, request: Request,
                            db: Session = Depends(get_db)):
    user = _workspace_user(request)
    space = _get_memory_space(db, project_id, user, write=True)
    title, content = _memory_entry_payload(payload)
    row = MemorySpaceEntry(memory_space_id=space.id, owner_id=space.owner_id,
                           title=title, content=content)
    db.add(row)
    space.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return row.to_dict()


@router.put("/{project_id}/memory-space/entries/{entry_id}")
def api_update_memory_entry(project_id: int, entry_id: int, payload: dict, request: Request,
                            db: Session = Depends(get_db)):
    user = _workspace_user(request)
    space = _get_memory_space(db, project_id, user, write=True)
    row = db.query(MemorySpaceEntry).filter(
        MemorySpaceEntry.id == entry_id, MemorySpaceEntry.memory_space_id == space.id
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="资料条目不存在")
    row.title, row.content = _memory_entry_payload(payload, row)
    row.updated_at = utcnow()
    space.updated_at = row.updated_at
    db.commit()
    db.refresh(row)
    return row.to_dict()


@router.delete("/{project_id}/memory-space/entries/{entry_id}")
def api_delete_memory_entry(project_id: int, entry_id: int, request: Request,
                            db: Session = Depends(get_db)):
    user = _workspace_user(request)
    space = _get_memory_space(db, project_id, user, write=True)
    row = db.query(MemorySpaceEntry).filter(
        MemorySpaceEntry.id == entry_id, MemorySpaceEntry.memory_space_id == space.id
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="资料条目不存在")
    db.delete(row)
    space.updated_at = utcnow()
    db.commit()
    return {"ok": True}


def _generated_document_readable(db, document, project, user):
    from services.project_knowledge_pipeline import PREFIX, source_is_current
    from services.project_access import can_read_project
    return (not document.file_path.startswith(PREFIX) or
            (can_read_project(db, project, user) and
             source_is_current(db, document, project, user['id'])))


def _authorized_document_query(db, space, user):
    """Apply source authorization before API counting and pagination."""
    from sqlalchemy import or_
    import json
    from services.project_knowledge_pipeline import PREFIX, source_is_current
    from services.memory_source_access import SourceReadBatch
    from services.project_access import can_read_project
    project = db.get(Project, space.project_id)
    query = db.query(MemorySpaceDocument).filter(MemorySpaceDocument.memory_space_id == space.id)
    allowed = []
    if not project or not can_read_project(db, project, user):
        return query.filter(~MemorySpaceDocument.file_path.startswith(PREFIX))
    # Stream only generated metadata; uploaded document ACL remains space-owned.
    after_id = 0
    while True:
        page = query.filter(MemorySpaceDocument.file_path.startswith(PREFIX),
            MemorySpaceDocument.id > after_id).order_by(MemorySpaceDocument.id).limit(100).all()
        if not page:
            break
        run_ids = set()
        for document in page:
            try:
                meta = json.loads(document.description)
                if isinstance(meta, dict) and meta.get('kind') == 'run' and type(meta.get('id')) is int:
                    run_ids.add(meta['id'])
            except (ValueError, TypeError):
                continue
        batch = SourceReadBatch(db, run_ids=run_ids)
        for document in page:
            if source_is_current(db, document, project, user['id'], batch=batch):
                allowed.append(document.id)
        after_id = page[-1].id
    return query.filter(or_(~MemorySpaceDocument.file_path.startswith(PREFIX),
                            MemorySpaceDocument.id.in_(allowed)))

@router.get("/{project_id}/memory-space/documents")
def api_list_memory_documents(project_id: int, request: Request,
                              include_entries: bool = Query(default=False),
                              material_type: str | None = Query(default=None, pattern="^(text|file)$"),
                              category: str | None = Query(default=None, pattern="^(summary|code|external)$"),
                              q: str | None = Query(default=None, max_length=200),
                              status: str | None = Query(default=None, max_length=40),
                              source: str | None = Query(default=None, pattern="^(project|run|file|upload)$"),
                              db: Session = Depends(get_db),
                              limit: int = Query(default=20, ge=1, le=100),
                              offset: int = Query(default=0, ge=0)):
    space = _get_memory_space(db, project_id, _workspace_user(request))
    query = _authorized_document_query(db, space, _workspace_user(request))
    from services.project_document_presentation import document_metadata
    if q and q.strip():
        keyword = q.strip()
        query = query.filter(MemorySpaceDocument.name.contains(keyword, autoescape=True) | MemorySpaceDocument.filename.contains(keyword, autoescape=True))
    if status:
        query = query.filter(MemorySpaceDocument.status == status)
    if category or source:
        matching_ids = [row.id for row in query if (not category or document_metadata(row)["category"] == category) and (not source or document_metadata(row)["source_kind"] == source)]
        query = query.filter(MemorySpaceDocument.id.in_(matching_ids))
    if include_entries:
        entries = db.query(MemorySpaceEntry).filter(MemorySpaceEntry.memory_space_id == space.id)
        if q and q.strip():
            entries = entries.filter(MemorySpaceEntry.title.contains(q.strip(), autoescape=True) | MemorySpaceEntry.content.contains(q.strip(), autoescape=True))
        if category and category != 'summary' or source and source != 'project' or status and status != 'available' or material_type == 'file':
            entries = entries.filter(False)
        if material_type == 'text':
            query = query.filter(False)
        total = query.count() + entries.count()
        # Only the first offset+limit of each ordered source can occur in the merged page.
        window = offset + limit
        rows = [dict(row.to_dict(), **document_metadata(row), material_type='file') for row in query.order_by(MemorySpaceDocument.updated_at.desc(), MemorySpaceDocument.id.desc()).limit(window)]
        from services.context_cache import versioned_rows
        actor = _workspace_user(request)
        page_entries = versioned_rows(
            entries.order_by(MemorySpaceEntry.updated_at.desc(), MemorySpaceEntry.id.desc()).limit(window),
            MemorySpaceEntry.content, (MemorySpaceEntry.title, MemorySpaceEntry.updated_at),
            (actor.get('workspace_id'), space.id, actor['id']))
        rows += [dict(id=-row.id, entry_id=row.id, name=row.title, filename='', extension='', size_bytes=len(row.content.encode('utf-8')), status='available', chunk_count=0, content=row.content, category='summary', source_kind='project', material_type='text', updated_at=row.updated_at.isoformat() if row.updated_at else '') for row in page_entries]
        rows.sort(key=lambda row: (row.get('updated_at') or '', row['material_type'], abs(row['id'])), reverse=True)
        return {'documents': rows[offset:offset + limit], 'total': total, 'limit': limit, 'offset': offset}
    total = query.count()
    rows = query.order_by(MemorySpaceDocument.created_at.desc(), MemorySpaceDocument.id.desc()).offset(offset).limit(limit).all()
    return {"documents": [dict(row.to_dict(), **document_metadata(row)) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.post("/{project_id}/memory-space/documents/upload")
def api_upload_memory_document(project_id: int, request: Request, file: UploadFile = File(...),
                               name: str = Form(default=""), description: str = Form(default=""),
                               db: Session = Depends(get_db)):
    from services.document_ingestion import chunk_text, extract_text, sanitize_filename

    user = _workspace_user(request)
    space = _get_memory_space(db, project_id, user, write=True)
    original = file.filename or ""
    safe_name = sanitize_filename(original)
    ext = os.path.splitext(safe_name)[1].lower()
    if not original or ext not in _MEMORY_ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {ext}，支持: {sorted(_MEMORY_ALLOWED_EXTENSIONS)}")
    contents = file.file.read(_MEMORY_MAX_UPLOAD_SIZE + 1)
    if len(contents) > _MEMORY_MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=400, detail="文件超过 10 MB 限制")
    if not contents:
        raise HTTPException(status_code=400, detail="文件内容为空")

    target_dir = os.path.realpath(os.path.join(_MEMORY_UPLOAD_ROOT, str(space.id)))
    os.makedirs(target_dir, exist_ok=True)
    stored_path = os.path.realpath(os.path.join(target_dir, f"{secrets.token_hex(12)}_{safe_name}"))
    if not stored_path.startswith(target_dir + os.sep):
        raise HTTPException(status_code=400, detail="非法文件路径")
    try:
        with open(stored_path, "xb") as output:
            output.write(contents)
        extracted = extract_text(stored_path, ext)
        chunks = chunk_text(extracted)
        if not chunks:
            raise ValueError("文件未提取到可索引文本")
        document = MemorySpaceDocument(
            memory_space_id=space.id, owner_id=space.owner_id,
            name=(name.strip()[:160] or safe_name[:160]), description=description.strip()[:2000],
            filename=safe_name[:255], extension=ext,
            file_path=stored_path, size_bytes=len(contents), status="indexed",
            chunk_count=len(chunks), total_chars=len(extracted),
        )
        db.add(document)
        db.flush()
        db.add_all([MemorySpaceDocumentChunk(document_id=document.id, memory_space_id=space.id,
            chunk_index=index, content=chunk) for index, chunk in enumerate(chunks)])
        space.updated_at = utcnow()
        db.commit()
        db.refresh(document)
        return {"ok": True, "document": document.to_dict()}
    except HTTPException:
        db.rollback()
        if os.path.isfile(stored_path):
            os.unlink(stored_path)
        raise
    except Exception as exc:
        db.rollback()
        if os.path.isfile(stored_path):
            os.unlink(stored_path)
        raise HTTPException(status_code=400, detail=f"文件索引失败：{exc}") from exc


@router.get("/{project_id}/memory-space/documents/{document_id}/chunks")
def api_list_memory_document_chunks(project_id: int, document_id: int, request: Request,
                                    db: Session = Depends(get_db),
                                    limit: int = Query(default=10, ge=1, le=100),
                                    offset: int = Query(default=0, ge=0)):
    space = _get_memory_space(db, project_id, _workspace_user(request))
    document = db.query(MemorySpaceDocument).filter_by(id=document_id, memory_space_id=space.id).first()
    if not document or not _generated_document_readable(db, document, db.get(Project, project_id), _workspace_user(request)):
        raise HTTPException(status_code=404, detail="文件资料不存在")
    query = db.query(MemorySpaceDocumentChunk).filter_by(document_id=document.id)
    total = query.count()
    from services.context_cache import versioned_rows
    actor = _workspace_user(request)
    rows = versioned_rows(
        query.order_by(MemorySpaceDocumentChunk.chunk_index).offset(offset).limit(limit),
        MemorySpaceDocumentChunk.content, (MemorySpaceDocumentChunk.chunk_index,),
        (actor.get('workspace_id'), space.id, actor['id']))
    return {"chunks": [{"id": row.id, "chunk_index": row.chunk_index, "content": row.content} for row in rows],
            "total": total, "limit": limit, "offset": offset}


@router.delete("/{project_id}/memory-space/documents/{document_id}")
def api_delete_memory_document(project_id: int, document_id: int, request: Request,
                               db: Session = Depends(get_db)):
    user = _workspace_user(request)
    space = _get_memory_space(db, project_id, user, write=True)
    document = db.query(MemorySpaceDocument).filter_by(id=document_id, memory_space_id=space.id).first()
    if not document:
        raise HTTPException(status_code=404, detail="文件资料不存在")
    stored_path = document.file_path
    db.delete(document)
    space.updated_at = utcnow()
    db.commit()
    try:
        _remove_memory_document_file(space.id, stored_path)
    except OSError:
        pass
    return {"ok": True}


@router.delete("/{project_id}")
def api_delete_project(project_id: int, request: Request = None, db: Session = Depends(get_db)):
    user = _workspace_user(request)
    p = db.query(Project).filter(
        Project.id == project_id, Project.workspace_id == user["workspace_id"]
    ).with_for_update().first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    if p.owner_id != user["id"] and not has_permission(user, "project:delete"):
        raise HTTPException(status_code=403, detail="insufficient permissions")
    from models.automation import Automation
    automation_reference = db.query(Automation.id).filter_by(
        project_id=p.id, workspace_id=p.workspace_id,
    ).order_by(Automation.id.asc()).first()
    if automation_reference is not None:
        raise HTTPException(
            status_code=409,
            detail=f"项目仍被自动化 #{automation_reference[0]} 关联；请先解除该自动化的项目关联",
        )
    space = db.query(MemorySpace).filter(MemorySpace.project_id == p.id).first()
    files = [(space.id, row.file_path) for row in db.query(MemorySpaceDocument).filter(
        MemorySpaceDocument.memory_space_id == space.id).all()] if space else []
    cleanup_count = 0
    if files:
        from services.workspace_file_cleanup import enqueue_cleanup
        cleanup_count = enqueue_cleanup(db, files)
    project_name = p.name
    # Project deletion must not erase task/chat history. Detach those durable
    # records in the same transaction so the workspace-aware RESTRICT FKs remain
    # effective for every other writer.
    from models.collab import WorkItem
    from models.conversation import Conversation
    for task in db.query(WorkItem).filter(WorkItem.project_id == p.id).with_for_update().all():
        task.project_id = None
        task.updated_at = utcnow()
    for conversation in db.query(Conversation).filter(
            Conversation.project_id == p.id).with_for_update().all():
        conversation.project_id = None
        conversation.updated_at = utcnow()
    from models.task_view_preference import TaskViewPreference
    db.query(TaskViewPreference).filter_by(workspace_id=p.workspace_id,
                                            scope_type="project", scope_id=str(p.id)).delete(
        synchronize_session=False)
    db.flush()
    from services import declarative
    delete_payload = {
        "project_id": p.id,
        "_acl": declarative.project_delete_acl_snapshot(db, p),
    }
    declarative.append_change(
        db, "project", str(p.id), user["id"], "delete",
        payload=delete_payload,
    )
    db.delete(p)
    db.commit()
    if cleanup_count:
        from services.workspace_file_cleanup import process_pending_cleanup
        try:
            process_pending_cleanup(db, limit=cleanup_count)
        except Exception as exc:  # noqa: BLE001 — durable rows remain for the worker
            db.rollback()
            print(f"[projects] 项目记忆文件清理已入账，将由后台重试: {exc}")
    log_audit(user["id"], user.get("name", user["id"]), "project.delete", project_name, "project", "deleted", request.client.host if request.client else "127.0.0.1")
    return {"status": "deleted"}


@router.post("/{project_id}/parse")
def api_parse_requirement(project_id: int, request: Request = None, db: Session = Depends(get_db)):
    q = _filter_owner(db.query(Project).filter(
        Project.id == project_id, Project.workspace_id == _workspace_user(request)["workspace_id"]
    ), _workspace_user(request))
    p = q.first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    raw = p.requirement_raw or ""
    p.parsed_summary = f"[AI 解析] {raw[:200]}{'...' if len(raw) > 200 else ''}"
    db.commit()
    return {"status": "parsed", "summary": p.parsed_summary}


@router.post("/upload-legacy")
def api_upload_legacy(payload: dict, request: Request = None, db: Session = Depends(get_db)):
    user = _workspace_user(request)
    git_url = payload.get("git_url", "")
    if not git_url:
        raise HTTPException(status_code=400, detail="git_url 不能为空")
    project = Project(
        owner_id=user["id"], workspace_id=user["workspace_id"],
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

