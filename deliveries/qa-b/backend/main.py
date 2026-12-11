from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import sys
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="QA B", version="1.0.0")
CLI_TIMEOUT_SECONDS = 180
ROLES = (
    ("analyst", "分析师", "从事实、概念和逻辑角度独立分析问题。"),
    ("critic", "审查者", "独立审视问题，指出关键条件、反例与不确定性。"),
)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=12000)


def _codex_executable() -> str:
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex CLI 不在执行器 PATH 中。请确认执行器已有 CLI 登录并可运行 codex。")
    return executable


def _child_environment() -> dict[str, str]:
    env = os.environ.copy()
    # The backend always launches a fresh CLI execution; do not route it through an
    # inherited desktop/app-server transport. Keep CODEX_HOME and the existing login.
    for key in tuple(env):
        if (key.upper().startswith(("CODEX_APP_SERVER_", "CODEX_DESKTOP_", "DATABASE_", "AF_EXECUTOR_"))
                or key.upper() in {"CODEX_APP_RUNTIME_CLI_PATH", "CODEX_APP_TOOLS_PIPE_PATH",
                    "CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "CODEX_SESSION_ID", "CODEX_THREAD_ID",
                    "CODEX_TOOL_CALL_ID", "CODEX_WINDOWS_REGISTERED_CORE",
                    "CODEX_WINDOWS_SANDBOX_PACKAGE_FAMILY", "CODEX_PERMISSION_PROFILE",
                    "CODEX_TECTONIC_PATH", "CODEX_SHELL"}):
            env.pop(key, None)
    return env


def _message_from_events(stdout: str) -> str:
    messages: list[str] = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get("item", {}) if isinstance(event, dict) else {}
        if event.get("type") == "item.completed" and item.get("type") == "agent_message":
            content = item.get("text")
            if isinstance(content, str) and content.strip():
                messages.append(content.strip())
    if messages:
        return messages[-1]
    # Some CLI versions may emit a plain final response despite --json.
    raise RuntimeError("Codex CLI 未返回可解析的最终回答。")


async def _run_codex(prompt: str) -> str:
    with tempfile.TemporaryDirectory(prefix="qa-b-inference-") as workdir:
        return await _run_isolated_codex(prompt, workdir)


async def _run_isolated_codex(prompt: str, workdir: str) -> str:
    executable = _codex_executable()
    process = await asyncio.create_subprocess_exec(
        executable, "exec", "--ignore-user-config", "--json", "--ephemeral", "--sandbox", "read-only",
        "--config", "model_reasoning_effort=low", "--skip-git-repo-check", "-C", workdir, "-",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_child_environment(),
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(("只回答用户问题，不使用工具，不读取项目文件。\n" + prompt).encode("utf-8")), timeout=CLI_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError as exc:
        if sys.platform == "win32":
            # Codex may spawn descendants which inherit the output pipes. Kill the
            # whole process tree so timeout handling cannot wait forever on EOF.
            killer = await asyncio.create_subprocess_exec(
                "taskkill.exe", "/PID", str(process.pid), "/T", "/F",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await killer.wait()
        else:
            process.kill()
        try:
            await asyncio.wait_for(process.communicate(), timeout=5)
        except asyncio.TimeoutError:
            pass
        raise RuntimeError(f"Codex CLI 超时（{CLI_TIMEOUT_SECONDS} 秒）。") from exc
    if process.returncode != 0:
        detail = stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Codex CLI 执行失败（退出码 {process.returncode}）: {detail[-2000:]}")
    return _message_from_events(stdout.decode("utf-8", errors="replace"))


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/ask")
async def ask(request: AskRequest) -> dict[str, Any]:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="question 不能为空。")
    agents: list[dict[str, Any]] = [
        {"id": role_id, "name": name, "status": "running", "analysis": None, "error": None}
        for role_id, name, _ in ROLES
    ]

    async def analyze(index: int, role: tuple[str, str, str]) -> None:
        role_id, name, instruction = role
        try:
            agents[index]["analysis"] = await _run_codex(
                f"你是{name}。{instruction}\n\n用户问题：\n{question}\n\n请用中文给出针对本问题的分析摘要。只输出分析内容。"
            )
            agents[index]["status"] = "completed"
        except Exception as exc:
            agents[index]["status"] = "failed"
            agents[index]["error"] = str(exc)

    await asyncio.gather(*(analyze(i, role) for i, role in enumerate(ROLES)))
    failures = [agent for agent in agents if agent["status"] != "completed"]
    if failures:
        raise HTTPException(status_code=502, detail={"message": "角色分析失败。", "agents": agents})

    role_evidence = "\n\n".join(
        f"【{agent['name']}】\n{agent['analysis']}" for agent in agents
    )
    try:
        answer = await _run_codex(
            "请基于下方本轮真实角色分析，综合回答用户问题。保留有根据的共识，说明重要分歧或不确定性；不要编造分析中没有的证据。\n\n"
            f"用户问题：\n{question}\n\n本轮角色分析：\n{role_evidence}\n\n请用中文给出清晰、完整的最终答案。"
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail={"message": "最终汇总失败。", "agents": agents, "error": str(exc)}) from exc
    return {"id": str(uuid4()), "question": question, "agents": agents, "answer": answer, "status": "completed", "error": None}
