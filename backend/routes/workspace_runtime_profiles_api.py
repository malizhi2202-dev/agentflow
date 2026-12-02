"""Workspace runtime profile CRUD. Profiles contain launch metadata, never credentials."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models.workspace import WorkspaceMember
from models.workspace_runtime_profile import WorkspaceRuntimeProfile
from services.workspaces import lock_workspace_for_admission

router = APIRouter(prefix="/api/workspaces", tags=["workspace-runtime-profiles"])


def _member(db: Session, workspace_id: int, request: Request) -> WorkspaceMember:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    member = db.query(WorkspaceMember).filter_by(
        workspace_id=workspace_id, user_id=user["id"],
    ).first()
    if member is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    return member


def _manager(member: WorkspaceMember) -> None:
    if member.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="只有工作区拥有者或管理员可以管理运行时配置")


def _validate(payload: dict, *, creating: bool) -> dict:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体必须是对象")
    result = {}
    if creating or "display_name" in payload:
        name = payload.get("display_name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
            raise HTTPException(status_code=400, detail="显示名称必填且最多 128 个字符")
        result["display_name"] = name.strip()
    if creating:
        runtime_type = str(payload.get("runtime_type") or "").strip()
        if runtime_type not in {"dsh", "codex"}:
            raise HTTPException(status_code=400, detail="当前远程任务执行器仅支持 dsh 或 codex profile")
        result["runtime_type"] = runtime_type
        result["protocol_family"] = runtime_type
    if creating or "command_name" in payload:
        command = payload.get("command_name")
        if (not isinstance(command, str) or not command or len(command) > 256
                or re.search(r"[\s\x00]", command)):
            raise HTTPException(status_code=400, detail="command_name 必须是单个可执行命令 token")
        result["command_name"] = command
    if creating or "fixed_args" in payload:
        args = payload.get("fixed_args", [])
        if (not isinstance(args, list) or len(args) > 64
                or not all(isinstance(arg, str) and arg.strip() and "\x00" not in arg for arg in args)
                or sum(len(arg.encode("utf-8")) for arg in args) > 8192):
            raise HTTPException(status_code=400, detail="fixed_args 必须是非空字符串数组，且不超过限制")
        result["fixed_args"] = list(args)
    if "description" in payload or creating:
        description = payload.get("description", "")
        if not isinstance(description, str) or len(description) > 2000:
            raise HTTPException(status_code=400, detail="description 最多 2000 个字符")
        result["description"] = description
    if "enabled" in payload or creating:
        enabled = payload.get("enabled", True)
        if not isinstance(enabled, bool):
            raise HTTPException(status_code=400, detail="enabled 必须是布尔值")
        result["enabled"] = enabled
    forbidden = {"protocol_family", "visibility", "workspace_id", "created_by"} & payload.keys()
    if forbidden:
        raise HTTPException(status_code=400, detail=f"不可直接设置字段: {sorted(forbidden)}")
    return result


@router.get("/{workspace_id}/runtime-profiles")
def list_profiles(workspace_id: int, request: Request, db: Session = Depends(get_db)):
    _member(db, workspace_id, request)
    rows = db.query(WorkspaceRuntimeProfile).filter_by(workspace_id=workspace_id).order_by(
        WorkspaceRuntimeProfile.display_name.asc(), WorkspaceRuntimeProfile.id.asc(),
    ).all()
    return [row.to_dict() for row in rows]


@router.post("/{workspace_id}/runtime-profiles", status_code=201)
def create_profile(workspace_id: int, payload: dict, request: Request,
                   db: Session = Depends(get_db)):
    member = _member(db, workspace_id, request)
    _manager(member)
    values = _validate(payload, creating=True)
    try:
        lock_workspace_for_admission(db, workspace_id)
        row = WorkspaceRuntimeProfile(workspace_id=workspace_id,
                                      created_by=request.state.user["id"], **values)
        db.add(row)
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="该工作区已存在同名运行时配置") from None
    return row.to_dict()


@router.patch("/{workspace_id}/runtime-profiles/{profile_id}")
def update_profile(workspace_id: int, profile_id: str, payload: dict, request: Request,
                   db: Session = Depends(get_db)):
    member = _member(db, workspace_id, request)
    _manager(member)
    row = db.query(WorkspaceRuntimeProfile).filter_by(
        id=profile_id, workspace_id=workspace_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="运行时配置不存在")
    values = _validate(payload, creating=False)
    if not values:
        raise HTTPException(status_code=400, detail="没有可更新字段")
    try:
        lock_workspace_for_admission(db, workspace_id)
        for key, value in values.items():
            setattr(row, key, value)
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="该工作区已存在同名运行时配置") from None
    return row.to_dict()


@router.delete("/{workspace_id}/runtime-profiles/{profile_id}", status_code=204)
def delete_profile(workspace_id: int, profile_id: str, request: Request,
                   db: Session = Depends(get_db)):
    member = _member(db, workspace_id, request)
    _manager(member)
    row = db.query(WorkspaceRuntimeProfile).filter_by(
        id=profile_id, workspace_id=workspace_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="运行时配置不存在")
    from models.agent import Agent
    agents = db.query(Agent).filter_by(runtime_profile_id=row.id).all()
    active = [agent for agent in agents if agent.status not in {"archived", "disabled"}]
    if active:
        raise HTTPException(status_code=409, detail={
            "message": "仍有可运行的 Agent 绑定此配置，请先停用、归档或改绑。",
            "active_agent_count": len(active),
        })
    # Inactive Agents retain their records and history but no longer point at
    # a launch definition that is being removed.
    for agent in agents:
        agent.runtime_profile_id = None
        agent.runtime_registry_id = None
    db.delete(row)
    db.commit()
