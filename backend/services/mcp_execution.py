"""MCP execution through current authorized Agent mounts, using the official SDK."""
import asyncio
from contextlib import AsyncExitStack
import datetime
import hashlib
import json
import os
import threading
import time

import httpx
import jsonschema
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from auth import has_permission, is_admin
from models.agent import Agent
from models.human_approval import HumanApproval
from models.workspace import WorkspaceMember
from services.agent_execution_context import mounted_tools
from services.execution_control import check_cancelled, ExecutionCancelled


class McpDenied(ValueError):
    pass


class McpContextRevoked(ExecutionCancelled):
    """The caller lost MCP authorization while the remote tool was running."""


# Event requests recheck local caller/mount/config state from the database each
# time. Remote catalog handshakes are bounded to the heartbeat interval so a
# busy executor does not open an MCP connection for every text chunk.
_REMOTE_REVALIDATION_TTL_SECONDS = 15.0
_REMOTE_REVALIDATION_CACHE: dict[str, float] = {}
_REMOTE_REVALIDATION_LOCK = threading.Lock()


def _remote_check_key(kind: str, config: dict, subject: str, expected: str) -> str:
    return _fingerprint([kind, _fingerprint(config), subject, expected])


def _remember_remote_check(key: str) -> None:
    now = time.monotonic()
    with _REMOTE_REVALIDATION_LOCK:
        _REMOTE_REVALIDATION_CACHE[key] = now
        if len(_REMOTE_REVALIDATION_CACHE) > 4096:
            cutoff = now - _REMOTE_REVALIDATION_TTL_SECONDS
            for old_key, checked_at in tuple(_REMOTE_REVALIDATION_CACHE.items()):
                if checked_at < cutoff:
                    _REMOTE_REVALIDATION_CACHE.pop(old_key, None)
            if len(_REMOTE_REVALIDATION_CACHE) > 4096:
                _REMOTE_REVALIDATION_CACHE.clear()


def _remote_check_is_fresh(key: str) -> bool:
    now = time.monotonic()
    with _REMOTE_REVALIDATION_LOCK:
        checked_at = _REMOTE_REVALIDATION_CACHE.get(key)
        return checked_at is not None and now - checked_at < _REMOTE_REVALIDATION_TTL_SECONDS


def _fingerprint(value) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str,
                         separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def servers(db, agent, user):
    db.refresh(agent)
    if agent.status in ("disabled", "archived") or not (
        is_admin(user) or agent.owner_id == user["id"] or agent.visibility == "public"
    ):
        raise McpDenied("Agent 已不可调用")
    result = {}
    if agent.owner_id == user["id"] or is_admin(user):
        config = agent.mcp_config or {}
        config = config.get("mcpServers", config)
        if not isinstance(config, dict):
            raise McpDenied("MCP 配置必须为对象")
        for key, value in config.items():
            result[f"agent:{key}"] = value
    for tool in mounted_tools(db, agent.id, user["id"], ("mcp", "plugin")):
        if tool.mcp_host_config:
            result[f"tool:{tool.id}"] = tool.mcp_host_config
    workspace_id = user.get("workspace_id")
    if workspace_id is not None and db.query(WorkspaceMember.id).filter_by(
            workspace_id=int(workspace_id), user_id=str(user.get("id") or "")).first():
        from models.workspace_mcp import AgentWorkspaceMcp, WorkspaceMcpServer
        rows = db.query(WorkspaceMcpServer).join(
            AgentWorkspaceMcp, AgentWorkspaceMcp.server_id == WorkspaceMcpServer.id,
        ).filter(
            AgentWorkspaceMcp.workspace_id == int(workspace_id),
            AgentWorkspaceMcp.agent_id == agent.id,
            AgentWorkspaceMcp.enabled.is_(True),
            WorkspaceMcpServer.workspace_id == int(workspace_id),
        ).order_by(WorkspaceMcpServer.id.asc()).all()
        for row in rows:
            result[f"workspace:{workspace_id}:{row.name}"] = row.config
    return result


def _tool_definition(tool):
    """Return the canonical public contract whose side effects were reviewed."""
    annotations = getattr(tool, "annotations", None)
    if annotations is not None and hasattr(annotations, "model_dump"):
        annotations = annotations.model_dump(mode="json", exclude_none=True)
    elif annotations is not None and hasattr(annotations, "dict"):
        annotations = annotations.dict(exclude_none=True)
    return {
        "name": tool.name,
        "description": tool.description or "",
        "input_schema": tool.inputSchema or {},
        "annotations": annotations or {},
    }


def _approval(db, agent, user, server, config, name, arguments, definition, approval_id):
    if not has_permission(user, "project:write"):
        raise McpDenied("当前用户没有写操作权限")
    workspace_id = int(user.get("workspace_id") or 1)
    digest = hashlib.sha256(json.dumps([server, config, name, arguments, definition],
        sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    form = {"action": "mcp_call", "server": server, "tool": name, "arguments": arguments,
            "tool_definition": definition, "request_hash": digest}
    if approval_id:
        row = db.query(HumanApproval).filter_by(
            id=approval_id, owner_id=user["id"], agent_id=agent.id,
            workspace_id=workspace_id,
        ).first()
        if not row or row.status != "approved":
            raise McpDenied("审批未通过、已经使用或调用内容发生变化")
        if (row.form_data or {}).get("request_hash") != digest:
            # The remote tool contract or arguments changed after approval.
            # Invalidate the stale decision and return a fresh confirmation
            # request; never execute with an approval for a different contract.
            changed = db.query(HumanApproval).filter_by(
                id=row.id, owner_id=user["id"], agent_id=agent.id,
                workspace_id=workspace_id, status="approved"
            ).update({"status": "invalidated"}, synchronize_session=False)
            if changed:
                replacement = HumanApproval(agent_id=agent.id, owner_id=user["id"],
                                           workspace_id=workspace_id,
                                           form_data=form, status="pending")
                db.add(replacement)
                db.commit()
                db.refresh(replacement)
                return {"approval_required": True, "approval_id": replacement.id,
                        "status": replacement.status}
            db.expire_all()
            replacement = db.query(HumanApproval).filter_by(
                owner_id=user["id"], agent_id=agent.id,
                workspace_id=workspace_id, status="pending"
            ).all()
            replacement = next((item for item in replacement
                                if (item.form_data or {}).get("request_hash") == digest), None)
            if replacement:
                return {"approval_required": True, "approval_id": replacement.id,
                        "status": replacement.status}
            raise McpDenied("审批未通过、已经使用或调用内容发生变化")
        changed = db.query(HumanApproval).filter_by(id=row.id, status="approved").update(
            {"status": "consumed"}, synchronize_session=False)
        db.commit()
        if not changed:
            raise McpDenied("审批已经使用")
        return None
    row = db.query(HumanApproval).filter_by(
        owner_id=user["id"], agent_id=agent.id, workspace_id=workspace_id,
        status="pending",
    ).all()
    row = next((r for r in row if (r.form_data or {}).get("request_hash") == digest), None)
    if row is None:
        row = HumanApproval(agent_id=agent.id, owner_id=user["id"], workspace_id=workspace_id,
                            form_data=form, status="pending")
        db.add(row); db.commit(); db.refresh(row)
    return {"approval_required": True, "approval_id": row.id, "status": row.status}


async def _session_call(config, callback):
    async with AsyncExitStack() as stack:
        transport = config.get("transport", "stdio" if config.get("command") else "http")
        if transport == "stdio":
            params = StdioServerParameters(command=config["command"], args=config.get("args", []),
                                           env=config.get("env"))
            errlog = stack.enter_context(open(os.devnull, "w"))
            read, write = await stack.enter_async_context(stdio_client(params, errlog=errlog))
        elif transport in ("http", "streamable-http"):
            client = await stack.enter_async_context(httpx.AsyncClient(
                headers=config.get("headers", config.get("header", {})), timeout=20, follow_redirects=False))
            read, write, _ = await stack.enter_async_context(streamable_http_client(config["url"], http_client=client))
        else:
            raise McpDenied("不支持的 MCP transport")
        session = await stack.enter_async_context(ClientSession(read, write, datetime.timedelta(seconds=15)))
        await session.initialize()
        return await callback(session)


def _catalog_definitions(catalog) -> list[dict]:
    return sorted((_tool_definition(tool) for tool in catalog.tools),
                  key=lambda row: row.get("name") or "")


def _assert_remote_catalog_current(config, expected_fingerprint: str) -> None:
    async def read(session):
        return _catalog_definitions(await session.list_tools())

    try:
        current = asyncio.run(asyncio.wait_for(_session_call(config, read), timeout=20))
    except Exception as exc:
        if isinstance(exc, McpContextRevoked):
            raise
        raise McpContextRevoked("MCP 工具目录当前不可验证，目录结果已丢弃") from None
    if _fingerprint(current) != expected_fingerprint:
        raise McpContextRevoked("MCP 工具目录已变化，目录结果已丢弃")
    _remember_remote_check(_remote_check_key("catalog", config, "", expected_fingerprint))


def _assert_remote_tool_current(config, name: str, expected_fingerprint: str) -> None:
    async def read(session):
        catalog = await session.list_tools()
        tool = next((row for row in catalog.tools if row.name == name), None)
        return _fingerprint(_tool_definition(tool)) if tool is not None else ""

    try:
        current = asyncio.run(asyncio.wait_for(_session_call(config, read), timeout=20))
    except Exception:
        raise McpContextRevoked("MCP 工具定义当前不可验证，调用结果已丢弃") from None
    if current != expected_fingerprint:
        raise McpContextRevoked("MCP 工具定义已变化，调用结果已丢弃")
    _remember_remote_check(_remote_check_key("tool", config, name, expected_fingerprint))


def _assert_current_mcp_context(db_bind, *, caller_id: str, agent_id: int,
                                agent_owner_id: str, server: str,
                                config_fingerprint: str, requires_write: bool,
                                workspace_id: int | None = None,
                                return_config: bool = False) -> dict:
    """Re-resolve account, Agent, and MCP mount/config in a fresh transaction."""
    from sqlalchemy.orm import sessionmaker
    from services.memory_run_snapshots import _current_actor

    actor = _current_actor(caller_id, db_bind=db_bind)
    if not actor or not actor.get("active", True):
        raise McpContextRevoked("MCP 调用者已停用或身份已撤销")
    if requires_write and not has_permission(actor, "project:write"):
        raise McpContextRevoked("MCP 写入权限已撤销")

    fresh = sessionmaker(bind=db_bind, expire_on_commit=False)()
    try:
        current_agent = fresh.get(Agent, int(agent_id))
        if (current_agent is None or current_agent.owner_id != agent_owner_id
                or current_agent.status in ("disabled", "archived")):
            raise McpContextRevoked("MCP 所属 Agent 已停用或发生转移")
        scoped_actor = {**actor, "workspace_id": workspace_id} if workspace_id is not None else actor
        current_config = servers(fresh, current_agent, scoped_actor).get(server)
        if not isinstance(current_config, dict) or _fingerprint(current_config) != config_fingerprint:
            raise McpContextRevoked("MCP 挂载、可见范围或连接配置已变化")
        return (actor, dict(current_config)) if return_config else actor
    except McpDenied as exc:
        raise McpContextRevoked("MCP 挂载或 Agent 调用权限已撤销") from exc
    finally:
        fresh.close()


def revalidate_remote_source(db_bind, source: dict, *, caller_id: str,
                             agent_id: int, agent_owner_id: str,
                             verify_remote: bool = False,
                             force_remote: bool = False) -> None:
    """Recheck a remote run's persisted MCP provenance before further events."""
    if not isinstance(source, dict):
        raise McpContextRevoked("MCP 来源账本格式无效")
    if (source.get("source_type") not in ("mcp_tool", "mcp_catalog")
            or str(source.get("caller_id") or "") != str(caller_id)
            or int(source.get("agent_id") or 0) != int(agent_id)
            or str(source.get("agent_owner_id") or "") != str(agent_owner_id)):
        raise McpContextRevoked("MCP 来源与当前运行身份不匹配")
    server = source.get("server")
    config_hash = source.get("config_sha256")
    if not isinstance(server, str) or not server or not isinstance(config_hash, str):
        raise McpContextRevoked("MCP 来源连接指纹缺失")
    _actor, config = _assert_current_mcp_context(
        db_bind, caller_id=caller_id, agent_id=agent_id,
        agent_owner_id=agent_owner_id, server=server,
        config_fingerprint=config_hash,
        workspace_id=source.get("workspace_id"),
        requires_write=bool(source.get("requires_write")), return_config=True,
    )
    if source["source_type"] == "mcp_catalog":
        catalog_hash = source.get("catalog_sha256")
        if not isinstance(catalog_hash, str) or len(catalog_hash) != 64:
            raise McpContextRevoked("MCP 工具目录指纹缺失")
        cache_key = _remote_check_key("catalog", config, "", catalog_hash)
        if verify_remote and (force_remote or not _remote_check_is_fresh(cache_key)):
            _assert_remote_catalog_current(config, catalog_hash)
        return
    tool_name = source.get("tool_name")
    definition_hash = source.get("tool_definition_sha256")
    if (not isinstance(tool_name, str) or not tool_name
            or not isinstance(definition_hash, str) or len(definition_hash) != 64):
        raise McpContextRevoked("MCP 工具定义指纹缺失")
    cache_key = _remote_check_key("tool", config, tool_name, definition_hash)
    if verify_remote and (force_remote or not _remote_check_is_fresh(cache_key)):
        _assert_remote_tool_current(config, tool_name, definition_hash)


def execute_mcp(db, agent, user, server, name=None, arguments=None, approval_id=None):
    config = servers(db, agent, user).get(server)
    if not isinstance(config, dict):
        raise McpDenied("MCP 未挂载或当前用户无权调用")
    config_fingerprint = _fingerprint(config)
    execution_bind = db.get_bind()
    agent_id = int(agent.id)
    agent_owner_id = str(agent.owner_id)
    caller_id = str(user.get("id") or "")
    workspace_id = int(user["workspace_id"]) if user.get("workspace_id") is not None else None

    async def call(session):
        check_cancelled()
        catalog = await session.list_tools()
        if name is None:
            definitions = _catalog_definitions(catalog)
            catalog_fingerprint = _fingerprint(definitions)
            rendered_catalog = {"server": server, "tools": [{
                "name": tool.name, "description": tool.description,
                "inputSchema": tool.inputSchema,
                "readOnly": bool(tool.annotations and tool.annotations.readOnlyHint),
            } for tool in catalog.tools]}
            after_catalog = await session.list_tools()
            if _fingerprint(_catalog_definitions(after_catalog)) != catalog_fingerprint:
                raise McpContextRevoked("MCP 工具目录在读取期间发生变化；目录结果已丢弃")
            _assert_current_mcp_context(
                execution_bind, caller_id=caller_id, agent_id=agent_id,
                agent_owner_id=agent_owner_id, server=server,
                config_fingerprint=config_fingerprint, requires_write=False,
                workspace_id=workspace_id,
            )
            from services.execution_control import register_dynamic_context_guard
            def check_catalog():
                _assert_current_mcp_context(
                    execution_bind, caller_id=caller_id, agent_id=agent_id,
                    agent_owner_id=agent_owner_id, server=server,
                    config_fingerprint=config_fingerprint, requires_write=False,
                    workspace_id=workspace_id,
                )
                _assert_remote_catalog_current(config, catalog_fingerprint)
            register_dynamic_context_guard(check_catalog, propagate=True)
            from services.execution_control import register_dynamic_context_source
            register_dynamic_context_source({
                "source_type": "mcp_catalog", "caller_id": caller_id,
                "agent_id": agent_id, "agent_owner_id": agent_owner_id,
                "server": server, "config_sha256": config_fingerprint,
                "workspace_id": workspace_id,
                "catalog_sha256": catalog_fingerprint,
                "result_sha256": _fingerprint(rendered_catalog),
                "requires_write": False,
            })
            return rendered_catalog
        tool = next((tool for tool in catalog.tools if tool.name == name), None)
        if tool is None:
            raise McpDenied("MCP 工具不存在")
        jsonschema.validate(arguments or {}, tool.inputSchema)
        definition_fingerprint = _fingerprint(_tool_definition(tool))
        requires_write = not bool(tool.annotations and tool.annotations.readOnlyHint)
        check_cancelled()
        if servers(db, agent, user).get(server) != config:
            raise McpDenied("MCP 授权或配置已发生变化")
        if requires_write:
            pending = _approval(db, agent, user, server, config, name, arguments,
                                _tool_definition(tool), approval_id)
            if pending:
                return pending
        result = await session.call_tool(name, arguments or {})
        check_cancelled()
        rendered_result = result.model_dump(mode="json", exclude_none=True)

        # A successful request is not enough: an administrator may have revoked
        # the user's account, Agent access, or MCP mount while the external call
        # was blocked. Confirm the remote definition and server-side authorization
        # before allowing any returned bytes to reach ChatService.
        after_catalog = await session.list_tools()
        after_tool = next((row for row in after_catalog.tools if row.name == name), None)
        if (after_tool is None
                or _fingerprint(_tool_definition(after_tool)) != definition_fingerprint):
            raise McpContextRevoked("MCP 工具定义在调用期间发生变化；结果已丢弃")
        _assert_current_mcp_context(
            execution_bind, caller_id=caller_id, agent_id=agent_id,
            agent_owner_id=agent_owner_id, server=server,
            config_fingerprint=config_fingerprint, requires_write=requires_write,
            workspace_id=workspace_id,
        )

        # The live guard is held only in this execution context (never persisted).
        # It runs before the result is stored in the message and before each next
        # model call, closing the return-to-prompt revoke window.
        from services.execution_control import register_dynamic_context_guard
        def check_tool_context():
            _assert_current_mcp_context(
                execution_bind, caller_id=caller_id, agent_id=agent_id,
                agent_owner_id=agent_owner_id, server=server,
                config_fingerprint=config_fingerprint, requires_write=requires_write,
                workspace_id=workspace_id,
            )
            _assert_remote_tool_current(config, name, definition_fingerprint)
        register_dynamic_context_guard(check_tool_context, propagate=True)
        from services.execution_control import register_dynamic_context_source
        register_dynamic_context_source({
            "source_type": "mcp_tool", "caller_id": caller_id,
            "agent_id": agent_id, "agent_owner_id": agent_owner_id,
            "server": server, "config_sha256": config_fingerprint,
            "workspace_id": workspace_id,
            "tool_name": name,
            "tool_definition_sha256": definition_fingerprint,
            "result_sha256": _fingerprint(rendered_result),
            "requires_write": requires_write,
        })
        return rendered_result
    try:
        # wait_for is available on the project's Python 3.10 runtime. asyncio.timeout
        # was added in 3.11 and caused every MCP invocation to fail before connecting.
        return asyncio.run(asyncio.wait_for(_session_call(config, call), timeout=20))
    except (McpDenied, ExecutionCancelled):
        raise
    except Exception as exc:
        # SDK ExceptionGroup/transport errors may include server configuration secrets.
        raise McpDenied("MCP 连接、参数校验或执行失败，请检查连接配置与工具参数") from None
