"""团队 API：统一人员、Agent、Leader、资产与任务派发；旧小队路由兼容历史引用。"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from auth import is_admin, load_users
from database import get_db
from services import team_service as ts
from models.collab import WorkItem

router = APIRouter(prefix="/api", tags=["teams"])


def _user(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _map_error(exc: Exception):
    if isinstance(exc, ts.NotFound):
        raise HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ts.TeamConflict):
        raise HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ts.Rejection):
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    if isinstance(exc, ts.SquadForbidden):
        raise HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ts.TeamError):
        raise HTTPException(status_code=400, detail=str(exc))
    raise exc


def _require_team_admin(db: Session, user: dict, team) -> None:
    if is_admin(user):
        return
    role = ts.member_role(db, team, user["id"])
    if role != "owner":
        # 非成员已由 get_for_member 拦成 404；成员但权限不够 → 403
        raise HTTPException(status_code=403, detail="需要团队拥有者权限")


def _require_human_user(user_id: str) -> None:
    if not any(row.get("id") == user_id and row.get("active", True)
               for row in load_users().get("users", [])):
        raise HTTPException(status_code=400, detail="请选择有效的人类用户")


def _assignment_context(request: Request, db: Session, payload: dict) -> tuple[dict, int]:
    from services.workspaces import user_in_workspace
    requested = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    user = user_in_workspace(db, _user(request), requested)
    raw_task_id = payload.get("task_id")
    if isinstance(raw_task_id, bool) or not str(raw_task_id or "").isdigit():
        raise HTTPException(status_code=400, detail="task_id 必须是正整数")
    task_id = int(raw_task_id)
    if task_id < 1:
        raise HTTPException(status_code=400, detail="task_id 必须是正整数")
    from routes.tasks_api import _visible
    _visible(db, user, task_id)
    return user, task_id


# ── 团队 ──────────────────────────────────────────────────

@router.get("/teams")
def list_teams(request: Request, db: Session = Depends(get_db)):
    return {"teams": ts.list_for_user(db, _user(request))}


@router.post("/teams")
def create_team(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _require_human_user(payload.get("owner_user_id") or user["id"])
    try:
        team = ts.create_team(
            db, user,
            slug=payload.get("slug", ""),
            name=payload.get("name", ""),
            owner_user_id=payload.get("owner_user_id"),
            description=payload.get("description", ""),
            quotas=payload.get("quotas") or {},
        )
    except Exception as e:  # noqa: BLE001 — 统一映射
        _map_error(e)
    return {"ok": True, "team": ts._team_dict(db, team, viewer=user)}


@router.get("/teams/{ref}")
def get_team(ref: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    public_team = ts._find_team(db, ref)
    if public_team and public_team.visibility == "public" and not (
        user.get("role") == "admin" or ts.member_role(db, public_team, user["id"])
    ):
        # 公开目录只展示团队介绍；成员名单和私有资产仍由成员权限保护。
        return {"team": ts._team_dict(db, public_team, viewer=user), "members": [], "assets": {}, "agent_members": []}
    try:
        team = ts.get_for_member(db, user, ref)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {
        "team": ts._team_dict(db, team, viewer=user),
        "members": [
            m.to_dict() for m in db.query(ts.TeamMember).filter(
                ts.TeamMember.team_id == team.id
            ).order_by(ts.TeamMember.id.asc()).all()
        ],
        "assets": ts.list_assets(db, team),
        "agent_members": ts.list_agent_members(db, team, viewer=user),
    }


@router.put("/teams/{ref}/visibility")
def set_team_visibility(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    team = ts._find_team(db, ref)
    if not team or (team.owner_user_id != user["id"] and user.get("role") != "admin"):
        raise HTTPException(status_code=404, detail="团队不存在")
    visibility = payload.get("visibility")
    if visibility not in ("private", "public"):
        raise HTTPException(status_code=400, detail="公开范围只能是 private 或 public")
    team.visibility = visibility
    db.commit()
    return {"team": ts._team_dict(db, team, viewer=user)}


@router.get("/teams/{ref}/tasks")
def list_team_tasks(ref: str, request: Request,
                    status: str | None = None, project_id: int | None = None,
                    assignee_kind: str | None = None,
                    limit: int = Query(default=20, ge=1, le=100),
                    offset: int = Query(default=0, ge=0),
                    db: Session = Depends(get_db)):
    """团队任务单一列表，兼容团队负责人任务与历史 team_id。"""
    from services.workspaces import user_in_workspace
    requested_workspace = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    user = user_in_workspace(db, _user(request), requested_workspace)
    try:
        team = ts.get_for_member(db, user, ref)
    except Exception as exc:
        _map_error(exc)
    from sqlalchemy import or_, and_
    q = db.query(WorkItem).filter(
        WorkItem.workspace_id == user["workspace_id"],
    ).filter(or_(
        WorkItem.team_id == str(team.id),
        and_(WorkItem.assignee_kind == "team", WorkItem.assignee_id == str(team.id)),
    ))
    if status:
        q = q.filter(WorkItem.status == status)
    if project_id is not None:
        q = q.filter(WorkItem.project_id == project_id)
    if assignee_kind:
        q = q.filter(WorkItem.assignee_kind == assignee_kind)
    from routes.tasks_api import _visible
    visible_rows = []
    for item in q.order_by(WorkItem.updated_at.desc(), WorkItem.id.desc()).all():
        try:
            _visible(db, user, item.id)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            continue
        visible_rows.append(item)
    total = len(visible_rows)
    rows = visible_rows[offset:offset + limit]
    return {"tasks": [row.to_dict() for row in rows], "total": total,
            "limit": limit, "offset": offset}


@router.get("/teams/{ref}/members/status")
def team_member_status(ref: str, request: Request,
                       limit: int = Query(default=20, ge=1, le=100),
                       offset: int = Query(default=0, ge=0), db: Session = Depends(get_db)):
    from services.workspaces import user_in_workspace
    requested_workspace = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    user = user_in_workspace(db, _user(request), requested_workspace)
    try:
        team = ts.get_for_member(db, user, ref)
    except Exception as exc:
        _map_error(exc)
    from services.team_activity import member_status
    return member_status(db, team, user, limit, offset)


@router.get("/teams/{ref}/activity")
def team_activity(ref: str, request: Request,
                  limit: int = Query(default=20, ge=1, le=100),
                  offset: int = Query(default=0, ge=0), db: Session = Depends(get_db)):
    from services.workspaces import user_in_workspace
    requested_workspace = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    user = user_in_workspace(db, _user(request), requested_workspace)
    try:
        team = ts.get_for_member(db, user, ref)
    except Exception as exc:
        _map_error(exc)
    from services.team_activity import list_activity
    return list_activity(db, team, user, limit, offset)


@router.delete("/teams/{ref}")
def delete_team(ref: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="只有平台管理员可以删除空团队")
    try:
        team = ts.get_for_member(db, user, ref)
        ts.delete_empty_team(db, team)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True}


@router.post("/teams/{ref}/agents")
def add_team_agent(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        row = ts.add_agent_member(db, team, int(payload.get("agent_id") or 0), user["id"])
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "member": row.to_dict()}


@router.delete("/teams/{ref}/agents/{agent_id}")
def remove_team_agent(ref: str, agent_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        ok = ts.remove_agent_member(db, team, agent_id)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    if not ok:
        raise HTTPException(status_code=404, detail="Agent 不在团队中")
    return {"ok": True}


@router.post("/teams/{ref}/assign")
def assign_team(ref: str, payload: dict, request: Request, background_tasks: BackgroundTasks,
                db: Session = Depends(get_db)):
    user, task_id = _assignment_context(request, db, payload)
    try:
        team = ts.get_for_member(db, user, ref)
        if team.owner_user_id != user["id"] and not is_admin(user):
            raise HTTPException(status_code=403, detail="只有团队拥有者可以手动派发")
        result = ts.assign_task_to_team(db, team, user["id"], task_id,
                                        workspace_id=user["workspace_id"])
        # Keep the Teams-page path aligned with task assignment: creating the
        # Leader child is only admission; the accepted task must also enter the
        # durable Agent run queue. queue_auto_dispatch resolves the Team parent
        # to that child and deduplicates repeated submissions.
        item = db.query(WorkItem).filter_by(id=task_id,
                                            workspace_id=user["workspace_id"]).first()
        from services import collab_service
        run = collab_service.queue_auto_dispatch(db, item, user["id"]) if item else None
        if run:
            background_tasks.add_task(collab_service.execute_queued_task_run,
                                      run.run_id, run.work_item_id, run.agent_id)
        return {**result, "run": run.to_dict() if run else None}
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        _map_error(e)


@router.post("/teams/{ref}/members")
def add_member(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _require_human_user(payload.get("user_id") or "")
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        row = ts.add_member(db, team, payload.get("user_id", ""), payload.get("role", "member"))
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "member": row.to_dict()}


@router.put("/teams/{ref}/execution")
def update_team_execution(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        raw_leader = payload.get("leader_agent_id")
        team = ts.update_execution_profile(
            db, team, int(raw_leader) if raw_leader not in (None, "") else None,
            str(payload.get("instructions") or ""),
        )
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "team": ts._team_dict(db, team, viewer=user)}


@router.delete("/teams/{ref}/members/{user_id}")
def remove_member(ref: str, user_id: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        ok = ts.remove_member(db, team, user_id)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    if not ok:
        raise HTTPException(status_code=404, detail="成员不存在")
    return {"ok": True}


@router.post("/teams/{ref}/transfer-owner")
def transfer_owner(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _require_human_user(payload.get("new_owner") or "")
    try:
        team = ts.get_for_member(db, user, ref)
        if not is_admin(user) and team.owner_user_id != user["id"]:
            raise HTTPException(status_code=403, detail="只有当前 owner 可以发起转让")
        team = ts.transfer_owner(
            db, team, payload.get("new_owner", ""), bool(payload.get("confirm", False)),
        )
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "team": ts._team_dict(db, team, viewer=user)}


@router.post("/teams/{ref}/status")
def set_status(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        team = ts.set_status(db, team, payload.get("status", ""))
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "team": ts._team_dict(db, team, viewer=user)}


@router.get("/teams/{ref}/assets")
def list_assets(ref: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"assets": ts.list_assets(db, team), "counts": ts.asset_counts(db, team)}


@router.post("/teams/{ref}/assets/{kind}/{asset_id}/claim")
def claim_asset(ref: str, kind: str, asset_id: int, request: Request,
                db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        result = ts.claim_asset(db, team, user["id"], kind, asset_id)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "asset": result}


@router.post("/teams/{ref}/assets/{kind}/{asset_id}/release")
def release_asset(ref: str, kind: str, asset_id: int, request: Request,
                  db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        result = ts.release_asset(db, team, user["id"], kind, asset_id)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "asset": result}


# ── 小队 ──────────────────────────────────────────────────

@router.get("/squads")
def list_squads(request: Request, db: Session = Depends(get_db)):
    return {"squads": ts.list_squads(db, _user(request))}


@router.post("/squads")
def create_squad(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        squad = ts.create_squad(
            db, slug=payload.get("slug", ""), name=payload.get("name", ""),
            leader_agent_id=int(payload.get("leader_agent_id") or 0),
            instructions=payload.get("instructions", ""),
            created_by=user["id"],     # 写操作授权来源（assert_can_manage_squad 读它）
        )
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "squad": ts._squad_dict(db, squad, viewer=user)}


@router.get("/squads/{ref}")
def get_squad(ref: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        squad = ts._squad(db, ref)
        ts.assert_can_read_squad(db, squad, user)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    is_member = ts.member_role(db, squad, user["id"]) is not None
    return {"squad": ts._squad_dict(db, squad, include_members=(is_admin(user) or is_member), viewer=user)}


@router.post("/squads/{ref}/members")
def add_squad_member(ref: str, payload: dict, request: Request,
                     db: Session = Depends(get_db)):
    user = _user(request)
    try:
        squad = ts._squad(db, ref)
        ts.assert_can_manage_squad(db, squad, user)
        row = ts.add_squad_member(
            db, squad, payload.get("member_kind", "agent"), payload.get("member_id", ""),
            payload.get("role", ""), actor=user["id"],
        )
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "member": row.to_dict()}


@router.delete("/squads/{ref}/members/{member_kind}/{member_id}")
def remove_squad_member(ref: str, member_kind: str, member_id: str, request: Request,
                        db: Session = Depends(get_db)):
    user = _user(request)
    try:
        squad = ts._squad(db, ref)
        ts.assert_can_manage_squad(db, squad, user)
        ok = ts.remove_squad_member(db, squad, member_kind, member_id)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    if not ok:
        raise HTTPException(status_code=404, detail="成员不存在")
    return {"ok": True}


@router.post("/squads/{ref}/archive")
def archive_squad(ref: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        squad = ts._squad(db, ref)
        ts.assert_can_manage_squad(db, squad, user)
        squad = ts.archive_squad(db, squad)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "squad": ts._squad_dict(db, squad, viewer=user)}


@router.post("/squads/{ref}/assign")
def assign_squad(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    # Preserve the compatibility endpoint's authorization contract: resolve the
    # legacy team and reject unauthorized writes before looking up task details.
    user = _user(request)
    try:
        squad = ts._squad(db, ref)
        ts.assert_can_manage_squad(db, squad, user)
        user, task_id = _assignment_context(request, db, payload)
        result = ts.assign_task_to_squad(db, squad, user["id"], task_id,
                                         workspace_id=user["workspace_id"])
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return result
