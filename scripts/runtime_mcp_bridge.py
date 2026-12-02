#!/usr/bin/env python3
"""Expose only the current task caller's AgentFlow tools over local MCP stdio."""
from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from mcp import types
from mcp.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server


def tool_catalog() -> list[dict]:
    try:
        value = json.loads(os.environ.get("AF_RUNTIME_TOOL_CATALOG", "[]"))
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)
            and isinstance(row.get("name"), str)
            and isinstance(row.get("parameters"), dict)]


def post_tool(name: str, arguments: dict) -> dict:
    api = os.environ.get("AF_RUNTIME_TOOL_API", "").rstrip("/")
    run_id = os.environ.get("AF_RUNTIME_TOOL_RUN_ID", "")
    run_token = os.environ.get("AF_RUNTIME_TOOL_RUN_TOKEN", "")
    fencing_token = os.environ.get("AF_RUNTIME_TOOL_FENCING_TOKEN", "")
    if not all((api, run_id, run_token, fencing_token)):
        raise RuntimeError("AgentFlow 工具通道未配置")
    path = "/api/executor/runs/" + urllib.parse.quote(run_id, safe="") + "/tools"
    data = json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        api + path, data=data, method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "X-Run-Token": run_token, "X-Fencing-Token": fencing_token},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read(24_000)
    except urllib.error.HTTPError as exc:
        # Relay only a small, known-safe authorization classification. Never
        # surface arbitrary API bodies, which might contain private resource data.
        detail = ""
        if exc.code in (401, 403, 409):
            try:
                value = json.loads(exc.read(2_000).decode("utf-8", "replace"))
                candidate = value.get("detail") if isinstance(value, dict) else None
                if candidate in {"运行工具凭据无效", "运行执行器已撤销",
                                 "运行工具租约不存在", "运行工具凭据不匹配",
                                 "运行工具 fencing token 不匹配",
                                 "executor 或运行工具凭据无效或已撤销",
                                 "调用者权限已撤销", "调用权限已撤销或运行正在停止"}:
                    detail = f"：{candidate}"
            except (TypeError, ValueError):
                pass
        raise RuntimeError(f"AgentFlow 工具调用未通过（HTTP {exc.code}{detail}）") from None
    except Exception:
        raise RuntimeError("AgentFlow 工具服务暂时不可用") from None
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise RuntimeError("AgentFlow 工具返回格式无效") from None
    result = value.get("result") if isinstance(value, dict) else None
    if not isinstance(result, dict):
        raise RuntimeError("AgentFlow 工具返回格式无效")
    return result


async def main() -> None:
    catalog = tool_catalog()
    allowed = {row["name"]: row for row in catalog}
    server = Server("agentflow-task-tools", version="1")

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return [types.Tool(name=row["name"], description=row.get("description", ""),
                           inputSchema=row["parameters"])
                for row in catalog]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> dict:
        if name not in allowed:
            raise ValueError("当前任务没有授权此 AgentFlow 工具")
        if not isinstance(arguments, dict):
            raise ValueError("工具参数必须是对象")
        return post_tool(name, arguments)

    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, write_stream,
            InitializationOptions(
                server_name="agentflow-task-tools", server_version="1",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(), experimental_capabilities={}),
                instructions="仅提供当前 AgentFlow 任务调用者已授权的工具；调用由 AgentFlow 服务端复核。",
            ),
        )


if __name__ == "__main__":
    asyncio.run(main())
