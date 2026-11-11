"""团队 API：统一人员、Agent、Leader、资产与任务派发；旧小队路由兼容历史引用。"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from auth import is_admin
from database import get_db
from services import team_service as ts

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
    if role not in ("owner", "admin"):
        # 非成员已由 get_for_member 拦成 404；成员但权限不够 → 403
        raise HTTPException(status_code=403, detail="需要团队 owner/admin 权限")


# ── 团队 ──────────────────────────────────────────────────

@router.get("/teams")
def list_teams(request: Request, db: Session = Depends(get_db)):
    return {"teams": ts.list_for_user(db, _user(request))}


@router.post("/teams")
def create_team(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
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
    return {"ok": True, "team": ts._team_dict(db, team)}


@router.get("/teams/{ref}")
def get_team(ref: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {
        "team": ts._team_dict(db, team),
        "members": [
            m.to_dict() for m in db.query(ts.TeamMember).filter(
                ts.TeamMember.team_id == team.id
            ).order_by(ts.TeamMember.id.asc()).all()
        ],
        "assets": ts.list_assets(db, team),
        "agent_members": ts.list_agent_members(db, team),
    }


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
def assign_team(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        if ts.member_role(db, team, user["id"]) not in ("owner", "admin", "member") and not is_admin(user):
            raise HTTPException(status_code=403, detail="需要团队成员权限")
        return ts.assign_task_to_team(db, team, user["id"], int(payload.get("task_id") or 0))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        _map_error(e)


@router.post("/teams/{ref}/members")
def add_member(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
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
    return {"ok": True, "team": ts._team_dict(db, team)}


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
    return {"ok": True, "team": ts._team_dict(db, team)}


@router.post("/teams/{ref}/status")
def set_status(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        team = ts.get_for_member(db, user, ref)
        _require_team_admin(db, user, team)
        team = ts.set_status(db, team, payload.get("status", ""))
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"ok": True, "team": ts._team_dict(db, team)}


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
    return {"ok": True, "squad": ts._squad_dict(db, squad)}


@router.get("/squads/{ref}")
def get_squad(ref: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        squad = ts._squad(db, ref)
        ts.assert_can_read_squad(db, squad, user)
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return {"squad": ts._squad_dict(db, squad)}


@router.post("/squads/{ref}/members")
def add_squad_member(ref: str, payload: dict, request: Request,
                     db: Session = Depends(get_db)):
    user = _user(request)
    try:
        squad = ts._squad(db, ref)
        ts.assert_can_manage_squad(db, squad, user)
        row = ts.add_squad_member(
            db, squad, payload.get("member_kind", "agent"), payload.get("member_id", ""),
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
    return {"ok": True, "squad": ts._squad_dict(db, squad)}


@router.post("/squads/{ref}/assign")
def assign_squad(ref: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    try:
        squad = ts._squad(db, ref)
        ts.assert_can_manage_squad(db, squad, user)
        result = ts.assign_task_to_squad(db, squad, user["id"], int(payload.get("task_id") or 0))
    except Exception as e:  # noqa: BLE001
        _map_error(e)
    return result
