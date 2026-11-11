"""任务 API（P1-4）— 任务 CRUD / 状态机 / 负责人三轨 / 运行连接 / 订阅。

约定：
- 身份只来自中间件（`request.state.user`）；缺省 401。
- 非本人（非创建者 / 非 member 负责人 / 非管理员）一律 404——不泄露资源存在性。
- 状态转移只走 `collab_service.change_status`（白名单在服务层，不在提示词里）。
"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from auth import is_admin
from database import get_db
from models.collab import (ASSIGNEE_KINDS, STATUS_CATEGORY, TRIAGE_STATES,
                           WorkItem, WorkItemRun)
from models.project import Project
from models.agent import Agent
from models.teams import Squad, Team, TeamMember
from services import collab_service

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _user(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _visible(db: Session, user: dict, task_id: int) -> WorkItem:
    item = db.query(WorkItem).filter(WorkItem.id == task_id).first()
    if item is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if is_admin(user):
        return item
    mine = item.creator_id == user["id"] or (
        item.assignee_kind == "member" and item.assignee_id == user["id"]
    )
    if item.assignee_kind == "team" and item.assignee_id and item.assignee_id.isdigit():
        mine = mine or db.query(TeamMember).filter(
            TeamMember.team_id == int(item.assignee_id), TeamMember.user_id == user["id"]
        ).first() is not None
    if item.project_id:
        project = db.query(Project).filter(Project.id == item.project_id).first()
        mine = mine or bool(project and (
            project.owner_id == user["id"] or
            (project.lead_kind == "member" and project.lead_id == user["id"])
        ))
    if not mine:
        raise HTTPException(status_code=404, detail="任务不存在")
    return item


def _validate_assignee(db: Session, user: dict, kind: str | None, ref: str | None) -> None:
    if not kind or not ref:
        return
    if kind == "member":
        from auth import load_users
        valid = any(u.get("id") == ref and u.get("active", True) for u in load_users().get("users", []))
    elif kind == "agent":
        try:
            query = db.query(Agent).filter(Agent.id == int(ref))
        except ValueError:
            query = db.query(Agent).filter(Agent.id == -1)
        if not is_admin(user):
            query = query.filter(Agent.owner_id == user["id"])
        valid = query.first() is not None
    elif kind == "squad":
        try:
            query = db.query(Squad).filter(Squad.id == int(ref), Squad.status == "active")
        except ValueError:
            query = db.query(Squad).filter(Squad.id == -1)
        if not is_admin(user):
            query = query.filter(Squad.created_by == user["id"])
        valid = query.first() is not None
    elif kind == "team":
        try:
            query = db.query(Team).filter(Team.id == int(ref), Team.status == "active", Team.leader_agent_id.isnot(None))
        except ValueError:
            query = db.query(Team).filter(Team.id == -1)
        team = query.first()
        if team and not is_admin(user):
            valid = team.owner_user_id == user["id"] or db.query(TeamMember).filter(
                TeamMember.team_id == team.id, TeamMember.user_id == user["id"], TeamMember.role.in__(("owner", "admin", "member"))
            ).first() is not None
        else:
            valid = team is not None
    else:
        raise HTTPException(status_code=400, detail="负责人类型无效")
    if not valid:
        raise HTTPException(status_code=400, detail="所选负责人不存在或当前用户无权指派")


@router.get("")
def list_tasks(
    request: Request,
    status: str | None = Query(default=None),
    triage_state: str | None = Query(default=None),
    assignee_kind: str | None = Query(default=None),
    assignee_id: str | None = Query(default=None),
    mine: bool = Query(default=False, description="只看与我有关的（我建的 / 指派给我的）"),
    project_id: int | None = Query(default=None),
    include_archived: bool = Query(default=False),
    limit: int = Query(default=100, le=500),
    db: Session = Depends(get_db),
):
    user = _user(request)
    q = db.query(WorkItem)
    if project_id is not None:
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project or (not is_admin(user) and project.owner_id != user["id"] and
                           not (project.lead_kind == "member" and project.lead_id == user["id"])):
            raise HTTPException(status_code=404, detail="项目不存在")
        q = q.filter(WorkItem.project_id == project_id)
    if not include_archived:
        q = q.filter(WorkItem.archived_at.is_(None))
    if status:
        q = q.filter(WorkItem.status == status)
    if triage_state:
        q = q.filter(WorkItem.triage_state == triage_state)
    if assignee_kind:
        q = q.filter(WorkItem.assignee_kind == assignee_kind)
    if assignee_id:
        q = q.filter(WorkItem.assignee_id == assignee_id)
    if mine:
        from sqlalchemy import and_, or_

        q = q.filter(or_(
            WorkItem.creator_id == user["id"],
            and_(WorkItem.assignee_kind == "member", WorkItem.assignee_id == user["id"]),
        ))
    elif not is_admin(user) and project_id is None:
        from sqlalchemy import and_, or_

        q = q.filter(or_(
            WorkItem.creator_id == user["id"],
            and_(WorkItem.assignee_kind == "member", WorkItem.assignee_id == user["id"]),
        ))
    rows = q.order_by(WorkItem.updated_at.desc()).limit(limit).all()
    return {"tasks": [r.to_dict() for r in rows], "total": len(rows)}


@router.post("")
def create_task(payload: dict, request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = _user(request)
    project_id = payload.get("project_id")
    project = None
    if project_id is not None:
        try:
            project_id = int(project_id)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="project_id 无效")
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project or (not is_admin(user) and project.owner_id != user["id"] and
                           not (project.lead_kind == "member" and project.lead_id == user["id"])):
            raise HTTPException(status_code=404, detail="项目不存在")
    assignee_kind = payload.get("assignee_kind")
    assignee_id = str(payload.get("assignee_id") or "") or None
    assignee_actor = ({**user, "id": project.owner_id} if project and not is_admin(user) else user)
    _validate_assignee(db, assignee_actor, assignee_kind, assignee_id)
    initial_status = str(payload.get("status") or "backlog")
    initial_triage = str(payload.get("triage_state") or "needs_triage")
    if initial_status not in STATUS_CATEGORY:
        raise HTTPException(status_code=400, detail="任务初始状态无效")
    if initial_triage not in TRIAGE_STATES:
        raise HTTPException(status_code=400, detail="triage_state 无效")
    accountable_id = payload.get("accountable_id") or None
    # R8-2：accountable 是审计/成本主体，代他人记账需要管理员权限
    if accountable_id and accountable_id != user["id"] and not is_admin(user):
        raise HTTPException(status_code=403, detail="代他人记 accountability 需要管理员权限")
    try:
        item = collab_service.create_item(
            db, creator=user["id"],
            title=payload.get("title", ""),
            description=payload.get("description", ""),
            assignee_kind=assignee_kind,
            assignee_id=assignee_id,
            priority=int(payload.get("priority", 50)),
            due_date=payload.get("due_date"),
            parent_id=payload.get("parent_id"),
            team_id=payload.get("team_id"),
            accountable_id=accountable_id,
            project_id=project_id,
            status=initial_status,
            triage_state=initial_triage,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if item.assignee_kind == "squad":
        from services import team_service as ts
        try:
            squad = ts._squad(db, item.assignee_id or "")
            ts.assign_task_to_squad(db, squad, user["id"], item.id)
        except (ts.TeamError, ts.NotFound) as e:
            raise HTTPException(status_code=400, detail=str(e))
    elif item.assignee_kind == "team":
        from services import team_service as ts
        try:
            team = db.query(Team).filter(Team.id == int(item.assignee_id or "")).first()
            if team is None:
                raise ts.NotFound("团队不存在")
            ts.assign_task_to_team(db, team, user["id"], item.id)
        except (ValueError, ts.NotFound) as e:
            raise HTTPException(status_code=400, detail=str(e))
    run = collab_service.queue_auto_dispatch(db, item, user["id"])
    if run:
        background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(), "run": run.to_dict() if run else None}


@router.get("/{task_id}")
def get_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    return {"task": item.to_dict()}


@router.put("/{task_id}")
def update_task(task_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    if is_admin(user) or item.creator_id == user["id"] or (
        item.assignee_kind == "member" and item.assignee_id == user["id"]
    ):
        changed = False
        for field in ("title", "description", "priority", "due_date", "team_id"):
            if field in payload:
                setattr(item, field, payload[field])
                changed = True
        if changed:
            db.commit()
            db.refresh(item)
            if "priority" in payload or "due_date" in payload:
                collab_service.notify(
                    db, item, "priority" if "priority" in payload else "date",
                    actor=user["id"], action_required=False, body="字段变更",
                )
        return {"ok": True, "task": item.to_dict()}
    raise HTTPException(status_code=403, detail="只有创建者或负责人可以修改任务")


@router.post("/{task_id}/status")
def change_task_status(task_id: int, payload: dict, request: Request, background_tasks: BackgroundTasks,
                       db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    previous_status = item.status
    try:
        result = collab_service.change_status(
            db, item, user["id"], payload.get("status", ""),
            evidence=payload.get("evidence"),
        )
    except collab_service.TransitionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    run = collab_service.queue_auto_dispatch(db, item, user["id"]) if previous_status == "backlog" else None
    if run:
        background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(), "run": run.to_dict() if run else None, **result}


@router.post("/{task_id}/assign")
def assign_task(task_id: int, payload: dict, request: Request, background_tasks: BackgroundTasks,
                db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    kind = (payload.get("assignee_kind") or "").strip()
    assignee_id = str(payload.get("assignee_id") or "").strip()
    _validate_assignee(db, user, kind, assignee_id)
    if kind == "squad":
        # 指派小队不是「把负责人字段写成 squad」：必须给 leader 入队一条 leader 任务
        # （成员不抢单，见 team_service），否则任务落到小队就没人接。
        from services import team_service as ts
        try:
            squad = ts._squad(db, assignee_id)
            result = ts.assign_task_to_squad(db, squad, user["id"], item.id)
        except ts.TeamError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except ts.NotFound as e:
            raise HTTPException(status_code=404, detail=str(e))
        db.refresh(item)
        run = collab_service.queue_auto_dispatch(db, item, user["id"])
        if run:
            background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
        return {"ok": True, "task": item.to_dict(), **result}
    if kind == "team":
        from services import team_service as ts
        try:
            team = db.query(Team).filter(Team.id == int(assignee_id)).first()
            if team is None:
                raise ts.NotFound("团队不存在")
            result = ts.assign_task_to_team(db, team, user["id"], item.id)
        except (ValueError, ts.NotFound) as e:
            raise HTTPException(status_code=400, detail=str(e))
        db.refresh(item)
        run = collab_service.queue_auto_dispatch(db, item, user["id"])
        if run:
            background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
        return {"ok": True, "task": item.to_dict(), **result}
    try:
        item = collab_service.assign(
            db, item, user["id"], kind=kind, assignee_id=assignee_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # ── R25-8（v25 · 指派确认层）：`start=true` = 「开始」= 显式运行请求 ──
    # 入口侧校验与服务层 run_from_assignment 同款两条（双入口纪律，不假设前一处覆盖）；
    # 「先不开工」= 只走到这里的普通 assign（不传 start）。
    # 注：开跑失败时**指派本身已入账**（assign 先 commit）——回 400 说清半局，不假装回滚。
    if not bool(payload.get("start", False)):
        run = collab_service.queue_auto_dispatch(db, item, user["id"])
        if run:
            background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
        return {"ok": True, "task": item.to_dict(), "run": run.to_dict() if run else None}
    run = collab_service.queue_auto_dispatch(db, item, user["id"])
    if not run:
        raise HTTPException(status_code=400, detail="任务仍在 backlog/待受理，或负责人不可执行；先受理并将任务移出 backlog")
    background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(), "run": run.to_dict()}


@router.post("/{task_id}/triage")
def triage_task(task_id: int, payload: dict, request: Request, background_tasks: BackgroundTasks,
                db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    state = payload.get("triage_state", "")
    if state not in TRIAGE_STATES:
        raise HTTPException(status_code=400, detail=f"triage_state 必须是 {sorted(TRIAGE_STATES)}")
    item.triage_state = state
    db.commit()
    run = collab_service.queue_auto_dispatch(db, item, user["id"]) if state == "triaged" else None
    if run:
        background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(), "run": run.to_dict() if run else None}


@router.post("/{task_id}/comment")
def comment_task(task_id: int, payload: dict, request: Request,
                 db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    body = (payload.get("body") or "").strip()
    if not body:
        raise HTTPException(status_code=400, detail="body 不能为空")
    mentions = [m for m in (payload.get("mentions") or []) if isinstance(m, str)]
    return collab_service.add_comment(db, item, user["id"], body, mentions)


@router.get("/{task_id}/runs")
def list_runs(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    rows = db.query(WorkItemRun).filter(
        WorkItemRun.work_item_id == task_id
    ).order_by(WorkItemRun.id.desc()).all()
    return {"runs": [r.to_dict() for r in rows], "total": len(rows)}


@router.post("/{task_id}/runs")
def register_run(task_id: int, payload: dict, request: Request,
                 db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    run_id = (payload.get("run_id") or "").strip()
    if not run_id:
        raise HTTPException(status_code=400, detail="run_id 不能为空")
    try:
        run = collab_service.record_run(
            db, item, run_id,
            status=payload.get("status", "queued"),
            agent_id=payload.get("agent_id"),
            summary=payload.get("summary", ""),
            evidence=payload.get("evidence"),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "run": run.to_dict()}


@router.post("/{task_id}/subscribe")
def subscribe_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    collab_service.subscribe(db, item, user["id"], source="commenter")
    return {"ok": True}


@router.post("/{task_id}/unsubscribe")
def unsubscribe_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    ok = collab_service.unsubscribe(db, item, user["id"])
    return {"ok": ok}
