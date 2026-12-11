import json
import os
import re
import shutil
import subprocess
import tempfile

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field


CLI_TIMEOUT_SECONDS = 180
app = FastAPI(title="Agent Q&A API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


def _cli_environment():
    env = os.environ.copy()
    desktop_transport = re.compile(
        r"^(?:CODEX_(?:SESSION_ID|THREAD_ID|TOOL_CALL_ID|DESKTOP_.*|APP_SERVER_.*|REMOTE_.*)|AF_RUNTIME_CODEX_SANDBOX)$",
        re.IGNORECASE,
    )
    for key in list(env):
        if (desktop_transport.match(key) or key.upper().startswith(('DATABASE_', 'AF_EXECUTOR_'))
                or key.upper() in {'CODEX_APP_RUNTIME_CLI_PATH', 'CODEX_APP_TOOLS_PIPE_PATH',
                    'CODEX_INTERNAL_ORIGINATOR_OVERRIDE', 'CODEX_WINDOWS_REGISTERED_CORE',
                    'CODEX_WINDOWS_SANDBOX_PACKAGE_FAMILY', 'CODEX_PERMISSION_PROFILE',
                    'CODEX_TECTONIC_PATH', 'CODEX_SHELL'}):
            env.pop(key, None)
    return env


def _codex_executable():
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex CLI executable 'codex' was not found on PATH")
    return executable


def _run_role(prompt):
    with tempfile.TemporaryDirectory(prefix='qa-a-inference-') as workdir:
        return _run_isolated_role(prompt, workdir)


def _run_isolated_role(prompt, workdir):
    command = [
        _codex_executable(), "exec", "--ignore-user-config", "--ephemeral", "--json", "--sandbox", "read-only",
        "--config", "model_reasoning_effort=low", "--skip-git-repo-check", "--cd", workdir, "-",
    ]
    try:
        result = subprocess.run(
            command,
            input="只回答用户问题，不使用工具，不读取项目文件。\n" + prompt,
            text=True,
            encoding='utf-8',
            errors='replace',
            capture_output=True,
            timeout=CLI_TIMEOUT_SECONDS,
            env=_cli_environment(),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"Codex CLI exceeded {CLI_TIMEOUT_SECONDS} seconds") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not start Codex CLI: {exc}") from exc

    if result.returncode != 0:
        details = result.stderr.strip() or result.stdout.strip() or "no CLI error details"
        raise RuntimeError(f"Codex CLI exited with code {result.returncode}: {details}")

    messages = []
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "item.completed":
            item = event.get("item", {})
            if item.get("type") == "agent_message" and item.get("text"):
                messages.append(item["text"].strip())
    if not messages:
        raise RuntimeError("Codex CLI completed without an item.completed agent_message")
    return messages[-1]


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/ask")
def ask(payload: Question):
    question = payload.question.strip()
    if not question:
        raise HTTPException(422, "问题不能为空")

    roles = [
        ("research", "调研 Agent", "你是独立调研角色。基于问题给出关键事实、背景和需要核实的点。"),
        ("analysis", "分析 Agent", "你是独立分析角色。独立拆解问题，给出推理、原因与可行结论。"),
    ]
    agents = []
    try:
        for agent_id, name, role in roles:
            analysis = _run_role(
                f"{role}\n只针对以下问题作答，不要声称已调用其他角色。\n问题：{question}"
            )
            agents.append({
                "id": agent_id,
                "name": name,
                "status": "完成",
                "analysis": analysis,
                "summary": analysis,
            })
        answer = _run_role(
            "你是汇总角色。综合以下两个独立角色的分析，直接回答用户问题；指出分歧或不确定性，不要编造。"
            f"\n问题：{question}\n\n调研 Agent 分析：\n{agents[0]['analysis']}"
            f"\n\n分析 Agent 分析：\n{agents[1]['analysis']}"
        )
    except TimeoutError as exc:
        raise HTTPException(504, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc

    return {"question": question, "agents": agents, "answer": answer}
