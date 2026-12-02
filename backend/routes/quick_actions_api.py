"""Workspace quick-action definition CRUD."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from database import get_db
from models.agent import Agent
from models.quick_action import QuickAction
from models.workspace import WorkspaceMember
from services.workspaces import lock_workspace_for_admission

router = APIRouter(prefix="/api/workspaces", tags=["quick-actions"])
_FIELDS = {"name", "prompt", "target_agent_id", "visibility", "archived"}


def _member(db: Session, workspace_id: int, request: Request) -> WorkspaceMember:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    row = db.query(WorkspaceMember).filter_by(
        workspace_id=workspace_id, user_id=user["id"],
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    return row


def _manager(member: WorkspaceMember) -> bool:
    return member.role in {"owner", "admin"}


def _validate(payload: dict, *, creating: bool) -> dict:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体必须是对象")
    unknown = set(payload) - _FIELDS
    if unknown:
        raise HTTPException(status_code=400, detail=f"不支持的字段: {sorted(unknown)}")
    values = {}
    if creating or "name" in payload:
        name = payload.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
            raise HTTPException(status_code=400, detail="名称必填且最多 128 个字符")
        values["name"] = name.strip()
    if creating or "prompt" in payload:
        prompt = payload.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 12000:
            raise HTTPException(status_code=400, detail="提示词必填且最多 12000 个字符")
        if "{{" in prompt or "}}" in prompt or re.search(r"\]\(mention://[^)]+\)", prompt):
            raise HTTPException(status_code=400, detail="快捷操作不支持模板插值或通知/派发 mention")
        values["prompt"] = prompt.strip()
    if creating or "target_agent_id" in payload:
        raw_id = payload.get("target_agent_id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id <= 0:
            raise HTTPException(status_code=400, detail="target_agent_id 必须为正整数")
        values["target_agent_id"] = raw_id
    if creating or "visibility" in payload:
        visibility = payload.get("visibility", "private")
        if visibility not in {"private", "public"}:
            raise HTTPException(status_code=400, detail="visibility 只能是 private 或 public")
        values["visibility"] = visibility
    if "archived" in payload:
        if not isinstance(payload["archived"], bool):
            raise HTTPException(status_code=400, detail="archived 必须是布尔值")
        values["archived"] = payload["archived"]
    return values


def _visible_action(db: Session, workspace_id: int, action_id: int,
                    user_id: str) -> QuickAction:
    row = db.query(QuickAction).filter_by(id=action_id, workspace_id=workspace_id).first()
    if row is None or (row.visibility == "private" and row.created_by != user_id):
        raise HTTPException(status_code=404, detail="快捷操作不存在")
    return row


def _validate_target(db: Session, workspace_id: int, agent_id: int,
                     user_id: str, visibility: str) -> Agent:
    agent = db.query(Agent).filter_by(id=agent_id, workspace_id=workspace_id).first()
    if agent is None or agent.status in {"archived", "disabled"}:
        raise HTTPException(status_code=400, detail="目标 Agent 不在此工作区或不可运行")
    if agent.owner_id != user_id and agent.visibility != "public":
        raise HTTPException(status_code=400, detail="目标 Agent 对当前用户不可调用")
    if visibility == "public" and agent.visibility != "public":
        raise HTTPException(status_code=400, detail="公开快捷操作必须指向公开 Agent")
    return agent


@router.get("/{workspace_id}/quick-actions")
def list_quick_actions(workspace_id: int, request: Request,
                       include_archived: bool = True, db: Session = Depends(get_db)):
    _member(db, workspace_id, request)
    user_id = request.state.user["id"]
    query = db.query(QuickAction).filter(
        QuickAction.workspace_id == workspace_id,
        ((QuickAction.visibility == "public") | (QuickAction.created_by == user_id)),
    )
    if not include_archived:
        query = query.filter(QuickAction.archived.is_(False))
    rows = query.order_by(QuickAction.name.asc(), QuickAction.id.asc()).all()
    return [row.to_dict() for row in rows]


@router.post("/{workspace_id}/quick-actions", status_code=201)
def create_quick_action(workspace_id: int, payload: dict, request: Request,
                        db: Session = Depends(get_db)):
    member = _member(db, workspace_id, request)
    values = _validate(payload, creating=True)
    if values["visibility"] == "public" and not _manager(member):
        raise HTTPException(status_code=403, detail="公开快捷操作仅工作区拥有者或管理员可创建")
    user_id = request.state.user["id"]
    _validate_target(db, workspace_id, values["target_agent_id"], user_id, values["visibility"])
    try:
        lock_workspace_for_admission(db, workspace_id)
        row = QuickAction(workspace_id=workspace_id, created_by=user_id, **values)
        db.add(row)
        db.commit()
        db.refresh(row)
    except ValueError:
        db.rollback()
        raise HTTPException(status_code=404, detail="工作区不存在") from None
    return row.to_dict()


@router.patch("/{workspace_id}/quick-actions/{action_id}")
def update_quick_action(workspace_id: int, action_id: int, payload: dict,
                        request: Request, db: Session = Depends(get_db)):
    member = _member(db, workspace_id, request)
    user_id = request.state.user["id"]
    row = _visible_action(db, workspace_id, action_id, user_id)
    if row.visibility == "public":
        if not _manager(member):
            raise HTTPException(status_code=404, detail="快捷操作不存在")
    elif row.created_by != user_id:
        raise HTTPException(status_code=404, detail="快捷操作不存在")
    values = _validate(payload, creating=False)
    if not values:
        raise HTTPException(status_code=400, detail="没有可更新字段")
    next_visibility = values.get("visibility", row.visibility)
    if next_visibility == "public" and not _manager(member):
        raise HTTPException(status_code=403, detail="公开快捷操作仅工作区拥有者或管理员可创建")
    _validate_target(db, workspace_id, values.get("target_agent_id", row.target_agent_id),
                     user_id, next_visibility)
    for key, value in values.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row.to_dict()


@router.delete("/{workspace_id}/quick-actions/{action_id}", status_code=204)
def delete_quick_action(workspace_id: int, action_id: int, request: Request,
                        db: Session = Depends(get_db)):
    member = _member(db, workspace_id, request)
    user_id = request.state.user["id"]
    row = _visible_action(db, workspace_id, action_id, user_id)
    if row.visibility == "public" and not _manager(member):
        raise HTTPException(status_code=404, detail="快捷操作不存在")
    if row.visibility == "private" and row.created_by != user_id:
        raise HTTPException(status_code=404, detail="快捷操作不存在")
    db.delete(row)
    db.commit()
