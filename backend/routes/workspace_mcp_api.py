"""Workspace-owned MCP library and explicit per-workspace Agent grants.

Connection material is accepted on writes only. Responses expose name and
transport, never URLs, commands, headers, arguments, or environment values.
"""
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models.agent import Agent
from models.workspace import WorkspaceMember
from models.workspace_mcp import AgentWorkspaceMcp, WorkspaceMcpServer
from services.workspaces import lock_workspace_for_admission, user_in_workspace
from services.audit_service import log_audit

workspace_router = APIRouter(prefix="/api/workspaces", tags=["workspace-mcp"])
agent_router = APIRouter(prefix="/api/agents", tags=["agent-workspace-mcp"])


def _user(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _member(db: Session, workspace_id: int, user_id: str) -> WorkspaceMember:
    row = db.query(WorkspaceMember).filter_by(
        workspace_id=workspace_id, user_id=user_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    return row


def _manager(member: WorkspaceMember) -> None:
    if member.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="只有工作区拥有者或管理员可以管理 MCP 服务")


def _audit(request: Request, user: dict, action: str, target: str, detail: str) -> None:
    log_audit(user["id"], user.get("name", user["id"]), action, target,
              "workspace_mcp", detail,
              request.client.host if request.client else "127.0.0.1")


def _name(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 128 or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise HTTPException(status_code=400, detail="名称只能包含英文字母、数字、连字符和下划线")
    return value


def _config(value: object) -> dict:
    if not isinstance(value, dict) or not value:
        raise HTTPException(status_code=400, detail="MCP 配置必须是非空 JSON 对象")
    # Reject values that cannot be round-tripped by the database JSON column.
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="MCP 配置不是有效的 JSON 对象") from None
    return value


def _transport(config: dict) -> str:
    declared = str(config.get("type") or "").strip().lower()
    if declared in {"local", "stdio"}:
        return "stdio"
    if declared in {"remote", "http", "streamable-http"}:
        return "http"
    if declared:
        return declared
    if "command" in config:
        return "stdio"
    if "url" in config:
        return "http"
    return "unknown"


def _summary(row: WorkspaceMcpServer, *, enabled: bool | None = None) -> dict:
    result = {
        "id": row.id, "workspace_id": row.workspace_id, "name": row.name,
        "transport": _transport(row.config or {}),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if enabled is not None:
        result["enabled"] = bool(enabled)
    return result


@workspace_router.get("/{workspace_id}/mcp-servers")
def list_workspace_mcp(workspace_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _member(db, workspace_id, user["id"])
    rows = db.query(WorkspaceMcpServer).filter_by(workspace_id=workspace_id).order_by(
        WorkspaceMcpServer.name.asc(), WorkspaceMcpServer.id.asc(),
    ).all()
    return [_summary(row) for row in rows]


@workspace_router.post("/{workspace_id}/mcp-servers", status_code=201)
def create_workspace_mcp(workspace_id: int, payload: dict, request: Request,
                         db: Session = Depends(get_db)):
    user = _user(request)
    _manager(_member(db, workspace_id, user["id"]))
    name = _name(payload.get("name"))
    config = _config(payload.get("config"))
    try:
        lock_workspace_for_admission(db, workspace_id)
        row = WorkspaceMcpServer(workspace_id=workspace_id, name=name,
                                  config=config, created_by=user["id"])
        db.add(row)
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="此工作区已存在同名 MCP 服务") from None
    _audit(request, user, "workspace.mcp_create", name, f"workspace_id={workspace_id}")
    return _summary(row)


@workspace_router.put("/{workspace_id}/mcp-servers/{server_id}")
def update_workspace_mcp(workspace_id: int, server_id: int, payload: dict, request: Request,
                         db: Session = Depends(get_db)):
    user = _user(request)
    _manager(_member(db, workspace_id, user["id"]))
    row = db.query(WorkspaceMcpServer).filter_by(
        id=server_id, workspace_id=workspace_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="MCP 服务不存在")
    if "name" in payload:
        row.name = _name(payload["name"])
    if "config" in payload:
        row.config = _config(payload["config"])
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="此工作区已存在同名 MCP 服务") from None
    _audit(request, user, "workspace.mcp_update", row.name, f"workspace_id={workspace_id}")
    return _summary(row)


@workspace_router.delete("/{workspace_id}/mcp-servers/{server_id}", status_code=204)
def delete_workspace_mcp(workspace_id: int, server_id: int, request: Request,
                         db: Session = Depends(get_db)):
    user = _user(request)
    _manager(_member(db, workspace_id, user["id"]))
    row = db.query(WorkspaceMcpServer).filter_by(
        id=server_id, workspace_id=workspace_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="MCP 服务不存在")
    deleted_name = row.name
    db.delete(row)
    db.commit()
    _audit(request, user, "workspace.mcp_delete", deleted_name, f"workspace_id={workspace_id}")


def _agent_scope(db: Session, agent_id: int, request: Request, *, write: bool):
    user = _user(request)
    try:
        actor = user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))
    except HTTPException:
        raise HTTPException(status_code=404, detail="工作区不存在") from None
    workspace_id = actor["workspace_id"]
    member = _member(db, workspace_id, user["id"])
    agent = db.query(Agent).filter_by(id=agent_id).first()
    if agent is None or (user.get("role") != "admin" and agent.owner_id != user["id"]
                         and agent.visibility != "public"):
        raise HTTPException(status_code=404, detail="Agent 不存在")
    if write and agent.owner_id != user["id"] and user.get("role") != "admin" and member.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="只有 Agent 拥有者或工作区管理员可以授权 MCP 服务")
    return user, workspace_id, member, agent


def _bindings(db: Session, workspace_id: int, agent_id: int) -> list[dict]:
    rows = db.query(WorkspaceMcpServer, AgentWorkspaceMcp.enabled).join(
        AgentWorkspaceMcp, AgentWorkspaceMcp.server_id == WorkspaceMcpServer.id,
    ).filter(AgentWorkspaceMcp.workspace_id == workspace_id,
             AgentWorkspaceMcp.agent_id == agent_id,
             WorkspaceMcpServer.workspace_id == workspace_id).order_by(
        WorkspaceMcpServer.name.asc(), WorkspaceMcpServer.id.asc(),
    ).all()
    return [_summary(server, enabled=enabled) for server, enabled in rows]


@agent_router.get("/{agent_id}/mcp-servers")
def list_agent_workspace_mcp(agent_id: int, request: Request, db: Session = Depends(get_db)):
    _user_row, workspace_id, _member_row, _agent = _agent_scope(db, agent_id, request, write=False)
    return _bindings(db, workspace_id, agent_id)


@agent_router.post("/{agent_id}/mcp-servers")
def bind_agent_workspace_mcp(agent_id: int, payload: dict, request: Request,
                             db: Session = Depends(get_db)):
    user, workspace_id, _member_row, _agent = _agent_scope(db, agent_id, request, write=True)
    try:
        server_id = int(payload.get("server_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="server_id 必须是整数") from None
    try:
        lock_workspace_for_admission(db, workspace_id)
        server = db.query(WorkspaceMcpServer).filter_by(
            id=server_id, workspace_id=workspace_id,
        ).with_for_update().first()
        if server is None:
            raise HTTPException(status_code=404, detail="当前工作区不存在此 MCP 服务")
        existing = db.query(AgentWorkspaceMcp).filter_by(
            workspace_id=workspace_id, agent_id=agent_id, server_id=server_id,
        ).first()
        if existing is None:
            db.add(AgentWorkspaceMcp(workspace_id=workspace_id, agent_id=agent_id,
                                     server_id=server_id, enabled=True))
        db.commit()
    except Exception:
        db.rollback()
        raise
    _audit(request, user, "agent.workspace_mcp_bind", str(server_id),
           f"workspace_id={workspace_id} agent_id={agent_id}")
    return _bindings(db, workspace_id, agent_id)


@agent_router.put("/{agent_id}/mcp-servers/{server_id}/enabled")
def set_agent_workspace_mcp_enabled(agent_id: int, server_id: int, payload: dict,
                                    request: Request, db: Session = Depends(get_db)):
    _user_row, workspace_id, _member_row, _agent = _agent_scope(db, agent_id, request, write=True)
    enabled = payload.get("enabled")
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=400, detail="enabled 必须是布尔值")
    row = db.query(AgentWorkspaceMcp).filter_by(
        workspace_id=workspace_id, agent_id=agent_id, server_id=server_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Agent 未授权此 MCP 服务")
    row.enabled = enabled
    db.commit()
    _audit(request, _user(request), "agent.workspace_mcp_toggle", str(server_id),
           f"workspace_id={workspace_id} agent_id={agent_id} enabled={enabled}")
    return _bindings(db, workspace_id, agent_id)


@agent_router.delete("/{agent_id}/mcp-servers/{server_id}")
def unbind_agent_workspace_mcp(agent_id: int, server_id: int, request: Request,
                               db: Session = Depends(get_db)):
    _user_row, workspace_id, _member_row, _agent = _agent_scope(db, agent_id, request, write=True)
    row = db.query(AgentWorkspaceMcp).filter_by(
        workspace_id=workspace_id, agent_id=agent_id, server_id=server_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Agent 未授权此 MCP 服务")
    db.delete(row)
    db.commit()
    _audit(request, _user(request), "agent.workspace_mcp_unbind", str(server_id),
           f"workspace_id={workspace_id} agent_id={agent_id}")
    return _bindings(db, workspace_id, agent_id)
