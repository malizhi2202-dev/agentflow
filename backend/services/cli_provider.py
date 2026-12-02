"""把本地已部署的 **Hermes / DSh / Codex / Claude Code CLI** 当成模型 provider。

安全与边界（CLAUDE.md 约定）：
- **不经过 shell**：`argv` 列表直接 exec，prompt 作为**单个参数**传入，不做字符串拼接；
- 超时可配（`RSI_CLI_TIMEOUT_SECONDS`），超时即失败、不重试；
- 只允许白名单 CLI，二进制路径由 env 指定，不接受调用方传任意命令；
- Codex 使用临时会话、只读沙箱和独立工作目录；Claude Code 使用安全模式、禁用工具/提示、无持久会话和独立临时工作目录；
- 输出是不可信外部输入：只做去 ANSI / 取最后一条非空行（judge）或整段（抽取，靠 JSON 括号扫描）。
"""
from __future__ import annotations

import re
import subprocess
import json
import tempfile
import os
import signal
import time

import config
from services.cli_environment import build_cli_child_env
from services.llm_providers import BaseProvider
from services.execution_control import check_cancelled, ExecutionCancelled

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[mK]")
_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+"),
    re.compile(r"(?i)((?:api[_-]?key|access[_-]?token|refresh[_-]?token|password)\s*[:=]\s*)[^\s,;]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
)
_HERMES_ERROR_PREFIX = re.compile(r"^(?:HTTP [45]\d{2}:|API Error:)", re.IGNORECASE)


def safe_cli_diagnostic(stderr: str, limit: int = 800) -> str:
    """Keep actionable CLI stderr while removing common credential forms."""
    value = ANSI_RE.sub("", stderr or "").strip()
    for pattern in _SECRET_PATTERNS:
        value = pattern.sub(lambda match: (match.group(1) if match.lastindex else "") + "[REDACTED]", value)
    return value[:limit]

# 本机可委托执行的 CLI 运行时。`get_provider('cli', runtime)` 用这个集合判定
# 「这个 Agent 的运行时能否真落到某条 CLI 上」，判不了就报错——不静默换另一个 CLI 代跑。
CLI_KINDS = ("dsh", "hermes", "codex", "claude_code")


def codex_model_options(model_name: str = "", thinking_level: str = "",
                        service_tier: str = "") -> list[str]:
    """Encode saved Codex selections as separate CLI arguments, never shell text."""
    if model_name and (not isinstance(model_name, str) or len(model_name) > 128 or "\0" in model_name):
        raise ValueError("Codex 模型名无效")
    options = []
    if model_name:
        options.extend(["--model", model_name])
    for key, value in (("model_reasoning_effort", thinking_level), ("service_tier", service_tier)):
        if value:
            if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,15}", value):
                raise ValueError(f"Codex {key} 无效")
            options.extend(["--config", key + "=" + value])
    return options


def build_argv(prompt: str, kind: str | None = None, model_name: str = "",
               *, thinking_level: str = "", service_tier: str = "") -> list[str]:
    """构造 argv。prompt 永远作为最后一个独立参数。"""
    kind = (kind or config.RSI_CLI_PROVIDER or "dsh").strip().lower()
    if kind == "dsh":
        return [config.RSI_CLI_NODE, config.RSI_CLI_DSH_BIN,
                "--profile", config.RSI_CLI_DSH_PROFILE, prompt]
    if kind == "hermes":
        return [config.RSI_CLI_HERMES_BIN, "-z", prompt]
    if kind == "codex":
        return [config.RSI_CLI_CODEX_BIN, "exec", "--ignore-user-config", "--ephemeral",
                "--sandbox", "read-only", "--skip-git-repo-check", "--color", "never",
                "--json", *codex_model_options(model_name, thinking_level, service_tier), prompt]
    if kind == "claude_code":
        argv = [config.RSI_CLI_CLAUDE_BIN, "--print", "--output-format", "json",
                "--no-session-persistence", "--safe-mode", "--tools", "",
                "--permission-mode", "dontAsk", "--permission-prompts", "none"]
        if model_name:
            argv.extend(["--model", model_name])
        argv.append(prompt)
        return argv
    raise ValueError(f"不支持的 CLI provider: {kind!r}（只允许 {' / '.join(CLI_KINDS)}）")


def normalize_reply(stdout: str) -> str:
    """去掉 ANSI 与首尾空白；保留全文（抽取要 JSON 片段）。"""
    return ANSI_RE.sub("", stdout or "").strip()


def last_line(reply: str) -> str:
    """judge 用：取最后一条非空行（CLI 可能先打印加载日志）。"""
    lines = [ln.strip() for ln in (reply or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def hermes_reply(stdout: str) -> str:
    """Reject Hermes API diagnostics that the CLI may print with exit code zero."""
    reply = normalize_reply(stdout)
    if _HERMES_ERROR_PREFIX.match(reply):
        raise RuntimeError(f"CLI(hermes) 返回 API 错误: {safe_cli_diagnostic(reply, 300)}")
    if not reply:
        raise RuntimeError("CLI(hermes) 未返回有效 assistant 消息")
    return reply


def codex_reply(stdout: str) -> str:
    """从 Codex exec JSONL 事件中提取最后一条完成的 assistant 回复。"""
    replies: list[str] = []
    for line in (stdout or "").splitlines():
        try:
            event = json.loads(line)
        except (TypeError, ValueError):
            continue
        item = event.get("item") if isinstance(event, dict) else None
        if (event.get("type") == "item.completed" and isinstance(item, dict)
                and item.get("type") == "agent_message" and isinstance(item.get("text"), str)):
            replies.append(item["text"])
    reply = next((part.strip() for part in reversed(replies) if part.strip()), "")
    if not reply:
        raise RuntimeError("CLI(codex) 未返回最终 assistant 消息")
    return reply


def codex_usage(stdout: str) -> dict[str, int]:
    """Convert the final Codex turn usage event into the platform token fields."""
    usage: dict = {}
    for line in (stdout or "").splitlines():
        try:
            event = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed":
            candidate = event.get("usage")
            if isinstance(candidate, dict):
                usage = candidate
    prompt = usage.get("input_tokens", 0)
    completion = usage.get("output_tokens", 0)
    if type(prompt) is not int or prompt < 0:
        prompt = 0
    if type(completion) is not int or completion < 0:
        completion = 0
    return {"prompt_tokens": prompt, "completion_tokens": completion,
            "total_tokens": prompt + completion}


def claude_result(stdout: str) -> dict:
    """Parse Claude Code's --output-format json result, rejecting error payloads."""
    try:
        value = json.loads(stdout or "")
    except (TypeError, ValueError) as exc:
        raise RuntimeError("CLI(claude_code) 未返回有效 JSON") from exc
    if not isinstance(value, dict) or value.get("type") != "result":
        raise RuntimeError("CLI(claude_code) 未返回最终结果对象")
    if value.get("is_error") is True:
        message = value.get("result")
        raise RuntimeError(f"CLI(claude_code) 返回错误: {safe_cli_diagnostic(message, 300) if isinstance(message, str) else 'unknown'}")
    return value


def claude_reply(stdout: str) -> str:
    result = claude_result(stdout).get("result")
    if not isinstance(result, str) or not result.strip():
        raise RuntimeError("CLI(claude_code) 未返回最终 assistant 消息")
    return result.strip()


def claude_usage(stdout: str) -> dict[str, int]:
    usage = claude_result(stdout).get("usage")
    usage = usage if isinstance(usage, dict) else {}
    prompt = usage.get("input_tokens", 0)
    completion = usage.get("output_tokens", 0)
    if type(prompt) is not int or prompt < 0:
        prompt = 0
    if type(completion) is not int or completion < 0:
        completion = 0
    return {"prompt_tokens": prompt, "completion_tokens": completion,
            "total_tokens": prompt + completion}


class CliProvider(BaseProvider):
    """`chat()` 兼容既有 provider；仅 Claude Code 接受显式 model 名。"""

    def __init__(self, kind: str | None = None, runner=None):
        self.kind = (kind or config.RSI_CLI_PROVIDER or "dsh").strip().lower()
        # runner 可注入（测试用，避免真的起 agent）；签名 (argv, timeout) -> (rc, out, err)
        self._runner = runner

    def chat(self, messages: list[dict[str, str]], api_key: str,
             model_name: str, timeout_seconds: float | None = None,
             thinking_level: str = "", service_tier: str = "") -> tuple[str, dict]:
        prompt = "\n\n".join(
            f"[{m.get('role', 'user')}] {m.get('content', '')}" for m in messages
        )
        if self.kind in ("codex", "claude_code"):
            # Chat-only CLI calls must not inherit the platform repo as their workspace.
            with tempfile.TemporaryDirectory(prefix=f"agentflow-{self.kind}-") as cwd:
                argv = build_argv(prompt, self.kind, model_name,
                                  thinking_level=thinking_level if self.kind == "codex" else "",
                                  service_tier=service_tier if self.kind == "codex" else "")
                if self.kind == "codex":
                    argv[-1:-1] = ["--cd", cwd]
                if timeout_seconds is None:
                    rc, out, err = self._run(argv, cwd)
                else:
                    rc, out, err = self._run(argv, cwd, timeout_seconds)
        else:
            argv = build_argv(prompt, self.kind)
            if timeout_seconds is None:
                rc, out, err = self._run(argv)
            else:
                rc, out, err = self._run(argv, timeout_seconds=timeout_seconds)
        if rc != 0:
            diagnostic_source = err or ""
            if self.kind == "claude_code":
                try:
                    payload = json.loads(out or "")
                except (TypeError, ValueError):
                    payload = None
                result = payload.get("result") if isinstance(payload, dict) else None
                if isinstance(result, str) and result:
                    diagnostic_source = f"{diagnostic_source}\n{result}"
                else:
                    diagnostic_source = f"{diagnostic_source}\n{out or ''}"
            diagnostic = safe_cli_diagnostic(diagnostic_source)
            raise RuntimeError(f"CLI({self.kind}) 退出码 {rc}: {diagnostic}")
        if self.kind == "codex":
            reply = codex_reply(out)
        elif self.kind == "claude_code":
            reply = claude_reply(out)
        elif self.kind == "hermes":
            reply = hermes_reply(out)
        else:
            reply = normalize_reply(out)
        usage = {"total_tokens": 0, "cli": self.kind}
        if self.kind == "codex":
            usage.update(codex_usage(out))
        elif self.kind == "claude_code":
            usage.update(claude_usage(out))
        return reply, usage

    def _run(self, argv: list[str], cwd: str | None = None,
             timeout_seconds: float | None = None) -> tuple[int, str, str]:
        timeout = float(config.RSI_CLI_TIMEOUT_SECONDS)
        if timeout_seconds is not None:
            timeout_seconds = float(timeout_seconds)
            if timeout_seconds <= 0:
                raise ValueError("CLI 剩余时限必须大于 0")
            timeout = min(timeout, timeout_seconds)
        if self._runner is not None:
            return self._runner(argv, timeout)
        child_env = build_cli_child_env()
        if self.kind in ("codex", "claude_code"):
            proc = None
            try:
                proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        text=True, cwd=cwd, start_new_session=True, env=child_env)
                deadline = time.monotonic() + timeout
                while True:
                    check_cancelled()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(argv, config.RSI_CLI_TIMEOUT_SECONDS)
                    try:
                        out, err = proc.communicate(timeout=min(.1, remaining))
                        return proc.returncode, out, err
                    except subprocess.TimeoutExpired:
                        continue
            except (ExecutionCancelled, subprocess.TimeoutExpired) as exc:
                if proc is not None:
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                        proc.communicate(timeout=.5)
                    except (ProcessLookupError, subprocess.TimeoutExpired):
                        if proc.poll() is None:
                            os.killpg(proc.pid, signal.SIGKILL)
                        proc.communicate()
                if isinstance(exc, subprocess.TimeoutExpired):
                    raise RuntimeError(
                        f"CLI({self.kind}) 超时（>{timeout:g}s）") from exc
                raise
            except FileNotFoundError as exc:
                raise RuntimeError(f"CLI({self.kind}) 命令不存在: {argv[0]}") from exc
        try:
            proc = subprocess.run(
                argv, capture_output=True, text=True,
                timeout=timeout, check=False, cwd=cwd, env=child_env,
            )
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(
                f"CLI({self.kind}) 超时（>{timeout:g}s）") from e
        return proc.returncode, proc.stdout, proc.stderr
