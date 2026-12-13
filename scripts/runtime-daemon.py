#!/usr/bin/env python3
"""AgentFlow 运行时 daemon（v22 · PRODUCT-DESIGN §6.28）。

每台要接入的机器跑一个：扫本机 PATH / 已知位置探测外部 AI 编码 CLI，
把「机器 × CLI × 协议族」上报给平台注册表，15s 一次心跳。

用法：
    python scripts/runtime-daemon.py --once --dry-run     # 只看探到什么，不上报
    AF_EXECUTOR_ID=<id> AF_EXECUTOR_TOKEN=<secret> python scripts/runtime-daemon.py --once
    AF_EXECUTOR_ID=<id> AF_EXECUTOR_TOKEN=<secret> python scripts/runtime-daemon.py  # 常驻（15s 心跳）
    python scripts/runtime-daemon.py --api http://127.0.0.1:8000 --token <legacy-token>

环境变量：
    AF_EXECUTOR_ID       AgentFlow 为本机创建的执行器 ID（推荐）
    AF_EXECUTOR_TOKEN    创建时显示的一次性凭据（推荐，撤销/轮换即时生效）
    AF_DAEMON_TOKEN      兼容旧发现协议的共享 token（不可证明机器执行身份）
    AF_PAT_TOKEN         可选的个人 PAT；仅用于续期，不替代执行器凭据
    AF_DAEMON_API        平台地址，默认 http://127.0.0.1:8000
    AF_RUNTIME_CLI_<CLI>_BIN   覆盖某个 CLI 的可执行体（例如 AF_RUNTIME_CLI_DSH_BIN=/usr/local/bin/dsh）

**边界（与平台契约一致）**：
- 只读版本、模型目录（Codex 用 app-server `model/list`）的响应；**不上报任何凭据**（账号/OAuth/Key 留本机）；
- 探测不到 / 解析不出 → 显式记录原因，不猜、不假装空目录 = 没模型；
- machine_id 落 `~/.agentflow/daemon.json` 复用，daemon 重启只更新既有记录、不新建。
- 执行器凭据只通过专用身份端点使用；执行器模式会领取并执行绑定给本机的 DSh/Codex 任务。
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import platform
from pathlib import Path
import re
import queue
import signal
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import runtime_local_skills

HOME = os.path.expanduser("~")
STATE_DIR = os.path.join(HOME, ".agentflow")
STATE_FILE = os.path.join(STATE_DIR, "daemon.json")
PROBE_TIMEOUT = 8
HERMES_MODEL_DISCOVERY_TIMEOUT = 40
MODEL_CACHE_SECONDS = 600
DEFAULT_INTERVAL = 15
PAT_RENEW_INTERVAL_SECONDS = 3 * 24 * 60 * 60
PAT_RENEW_TIMEOUT_SECONDS = 15
_DATABASE_ENV_PREFIXES = (
    "DATABASE_", "DB_", "MYSQL_", "MARIADB_", "POSTGRES_", "POSTGRESQL_",
    "PG", "REDIS_", "CONTEXT_REDIS_", "CONTEXT_CACHE_KEY", "CONTEXT_SENTINEL_PASSWORD", "ENCRYPTION_KEY", "MONGO", "ELASTICSEARCH_",
)
_DATABASE_ENV_NAMES = frozenset({
    "AGENTFLOW_TEST_DATABASE_URL", "SQLALCHEMY_DATABASE_URI",
})
_DATABASE_ENV_SUFFIXES = (
    "_DATABASE_URL", "_DATABASE_URI", "_DATABASE_DSN", "_DB_URL", "_DB_URI", "_DB_DSN",
)

# 探测名单：cli → (协议族, 已知安装位置候选)
_codex_candidates = [os.path.expanduser("~/.local/bin/codex"), *glob.glob(
    os.path.expanduser("~/.vscode-server/extensions/openai.chatgpt-*/bin/linux-x86_64/codex"))]
_codex_candidates = sorted((path for path in _codex_candidates if os.path.isfile(path)),
                           key=os.path.getmtime, reverse=True)
PROBES: dict[str, tuple[str, list[list[str]]]] = {
    "hermes": ("stdio", [[os.path.join(HOME, ".hermes/hermes-agent/venv/bin/hermes")]]),
    "dsh": ("stdio", [["node", os.path.join(HOME, "ai/deepseek-harness/apps/cli/lib/bin.js")]]),
    "codex": ("exec", [[path] for path in _codex_candidates]),
    "claude": ("exec", []),
    "cursor-agent": ("jsonrpc", []),
    "qwen": ("exec", []),
    "mcode": ("exec", []),
    "copilot": ("jsonrpc", []),
}


def _log(msg: str) -> None:
    print(f"[daemon] {msg}", flush=True)


def _state() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001 — 无状态文件/坏文件一律重建
        return {}


def _save_state(state: dict) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)  # 原子替换：写坏了不留半截文件


def machine_identity(state: dict) -> dict:
    """稳定 machine_id：hostname#<8hex>，落盘复用（重启不新建记录 → AC-1）。"""
    if not state.get("machine_id"):
        state["machine_id"] = f"{socket.gethostname()}#{os.urandom(4).hex()}"
        state["machine_name"] = socket.gethostname()
        _save_state(state)
    return {"id": state["machine_id"], "name": state.get("machine_name") or socket.gethostname()}


def _probe_env() -> dict[str, str]:
    """Local CLI probes need login state, never platform bearer credentials."""
    env = dict(os.environ, NO_COLOR="1", TERM="dumb")
    for name in ("AF_PAT_TOKEN", "AF_EXECUTOR_TOKEN", "AF_DAEMON_TOKEN"):
        env.pop(name, None)
    for key in tuple(env):
        normalized = key.upper()
        if (normalized in _DATABASE_ENV_NAMES
                or normalized.startswith(_DATABASE_ENV_PREFIXES)
                or normalized.endswith(_DATABASE_ENV_SUFFIXES)):
            env.pop(key, None)
    return env


def _run(argv: list[str]) -> tuple[str, str]:
    """跑一次探测命令：返回 (stdout, error)。非零退出/超时/不可执行都落 error。"""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True,
                              encoding='utf-8', errors='replace',
                              timeout=PROBE_TIMEOUT, env=_probe_env())
    except FileNotFoundError:
        return "", "命令不存在"
    except subprocess.TimeoutExpired:
        return "", f"超时（>{PROBE_TIMEOUT}s）"
    except Exception as exc:  # noqa: BLE001
        return "", f"探测失败：{type(exc).__name__}"
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip().splitlines()
        return "", (err[0][:120] if err else f"退出码 {proc.returncode}")
    return proc.stdout, ""


class _PipeReader:
    """One bounded reader per process; callers share it across RPC exchanges."""
    def __init__(self, stream):
        self.stream = stream
        self.chunks = queue.Queue(maxsize=16)
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _put(self, value):
        while not self.stopped.is_set():
            try:
                self.chunks.put(value, timeout=0.1)
                return
            except queue.Full:
                pass

    def _read(self):
        try:
            while not self.stopped.is_set():
                chunk = os.read(self.stream.fileno(), 65536)
                self._put(chunk)
                if not chunk:
                    return
        except OSError as exc:
            self._put(exc)

    def read(self, timeout):
        try:
            chunk = self.chunks.get(timeout=max(0, timeout))
        except queue.Empty:
            return None
        if isinstance(chunk, OSError):
            raise chunk
        return chunk

    def close(self):
        # The process must be terminated/waited before joining its pipe reader.
        self.stopped.set()
        self.thread.join(timeout=3)


def _codex_app_server_models(argv: list[str]) -> dict:
    """Ask the installed Codex app-server for its current, caller-scoped catalog."""
    process = None
    reader = None
    try:
        process = subprocess.Popen(argv + ["app-server"], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   env=_probe_env())
        reader = _PipeReader(process.stdout)
        pending = b""
        deadline = time.monotonic() + 45

        def exchange(request: dict) -> dict:
            nonlocal pending
            process.stdin.write(json.dumps(request, ensure_ascii=False).encode() + b"\n")
            process.stdin.flush()
            if "id" not in request:
                return {}
            while time.monotonic() < deadline:
                if b"\n" not in pending:
                    chunk = reader.read(min(1, max(0, deadline - time.monotonic())))
                    if chunk is None:
                        continue
                    if not chunk:
                        raise ValueError("Codex app-server 已关闭")
                    pending += chunk
                    if len(pending) > 1_000_000:
                        raise ValueError("Codex 模型目录响应过大")
                    continue
                line, pending = pending.split(b"\n", 1)
                response = json.loads(line)
                if not isinstance(response, dict):
                    raise ValueError("Codex 协议响应无效")
                if response.get("id") != request["id"]:
                    continue
                if response.get("error"):
                    raise ValueError("Codex model/list 拒绝请求")
                result = response.get("result")
                if not isinstance(result, dict):
                    raise ValueError("Codex 模型目录响应无效")
                return result
            raise TimeoutError("Codex 模型目录超时")

        exchange({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "agentflow-runtime-daemon", "version": "1"}}})
        exchange({"method": "initialized", "params": {}})
        models, unavailable, cursor, seen = [], [], None, set()
        for page in range(4):
            result = exchange({"id": page + 2, "method": "model/list", "params": {
                "includeHidden": True, "limit": 100, "cursor": cursor}})
            rows = result.get("data")
            if not isinstance(rows, list):
                raise ValueError("Codex 模型目录缺少 data")
            for item in rows:
                if not isinstance(item, dict):
                    raise ValueError("Codex 模型条目无效")
                model_id = item.get("model") or item.get("id")
                if not isinstance(model_id, str) or not model_id or model_id in seen:
                    continue
                seen.add(model_id)
                if len(seen) > 200:
                    raise ValueError("Codex 模型目录超过 200 项")
                label = item.get("displayName") or model_id
                if item.get("hidden"):
                    unavailable.append({"id": model_id, "label": label,
                                        "reason": "运行时目录标记为隐藏"})
                    continue
                efforts = item.get("supportedReasoningEfforts") or []
                tiers = item.get("serviceTiers") or []
                models.append({
                    "id": model_id, "label": label, "default": bool(item.get("isDefault")),
                    "thinking": {"supported": [option["reasoningEffort"] for option in efforts
                                                if isinstance(option, dict)
                                                and isinstance(option.get("reasoningEffort"), str)],
                                 "default": item.get("defaultReasoningEffort")},
                    "service_tiers": [tier["id"] for tier in tiers if isinstance(tier, dict)
                                      and isinstance(tier.get("id"), str)],
                    "supports_explicit_standard_service_tier": any(
                        isinstance(tier, dict) and tier.get("id") == "standard" for tier in tiers),
                })
            cursor = result.get("nextCursor")
            if not cursor:
                break
        if cursor:
            raise ValueError("Codex 模型目录分页超过限制")
        if not models:
            raise ValueError("Codex 没有返回可选模型")
        return {"status": "completed", "supported": True, "fallback": False,
                "models": models, "unavailable_models": unavailable}
    except (OSError, ValueError, TimeoutError, json.JSONDecodeError) as exc:
        return {"status": "failed", "error": str(exc)[:500]}
    finally:
        if process is not None:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            if reader is not None:
                reader.close()
            process.stdin.close()
            process.stdout.close()


def resolve(cli: str, known: list[list[str]]) -> tuple[list[str] | None, str]:
    """三处来源（DESIGN D4）：env 覆盖 → PATH → 已知安装位置。返回 (argv, source)。"""
    env_key = f"AF_RUNTIME_CLI_{cli.upper().replace('-', '_')}_BIN"
    override = os.environ.get(env_key, "").strip()
    if override:
        return (override.split() if " " in override else [override]), "env"
    from shutil import which

    found = which(cli)
    if found:
        return [found], "path"
    for argv in known:
        if os.path.exists(argv[-1]):
            return argv, "known"
    return None, ""


def _parse_models(stdout: str) -> list[str]:
    """把 `--list-models` 输出解析成模型名数组：只收「看起来是 id」的行，去重保序。"""
    out: list[str] = []
    for line in stdout.splitlines():
        s = line.strip().strip("-*•").strip()
        if not s or " " in s and "/" not in s:
            continue
        token = s.split()[0]
        if not token or token[0].isupper() and token.isalpha():
            continue                                            # 跳过 Available / Models 这类表头
        if token.endswith(":"):
            continue                                            # 跳过 "Available:" 这类带冒号的表头
        if token not in out:
            out.append(token[:120])
    return out[:50]


def _heartbeat_models(cli: str, argv: list[str]) -> tuple[list[str], str]:
    """Read the runtime's lightweight heartbeat catalog through its native interface."""
    if cli == "codex":
        result = _codex_app_server_models(argv)
        if result.get("status") != "completed":
            return [], str(result.get("error") or "Codex 模型目录读取失败")[:200]
        models = result.get("models")
        if not isinstance(models, list):
            return [], "Codex 模型目录格式无效"
        return [item["id"] for item in models if isinstance(item, dict)
                and isinstance(item.get("id"), str) and item["id"]][:200], ""
    output, error = _run(argv + ["--list-models"])
    return (_parse_models(output) if not error else []), error


# ── 模型目录：`--list-models` 不成立时的兜底 ────────────────────────────
# 周期心跳路径在本机实测两个 CLI 都没有可用的 `--list-models` CLI 命令，
# 所以只读运行时**自己**的轻量配置来源：
#   hermes → 它自己 `hermes model --refresh` 落盘的 provider 模型缓存
#   dsh    → 它自己的组合配置里 `agent-default-model` 段（与平台执行模板同一 profile）
# 按需用户目录接口走另一条路径：Hermes ACP session/new，DSh versioned JSONL models 帧；
# 不将以上心跳快照或单个默认模型冒充为实时选择目录。
# 解析函数都是纯函数（便于单测），IO 只在 `_fallback_models` 里做。
HERMES_CACHE_FILE = os.path.join(HOME, ".hermes", "provider_models_cache.json")
# 与 backend/config.py 的 RUNTIME_CMD_DSH 模板保持同一 profile：探的必须是**真跑时**用的那份配置
DSH_PROFILE = (os.environ.get("AF_RUNTIME_DSH_PROFILE") or "headless").strip() or "headless"
PROVIDER_RE = re.compile(r"'provider'\s*:\s*'([^']+)'")
DSH_PROVIDER_RE = re.compile(r"^\s*provider:\s*(\S+)\s*$")
DSH_MODEL_RE = re.compile(r"^\s*model:\s*(\S+)\s*$")


def _models_from_hermes_cache(cache, provider: str | None) -> list[str]:
    """从 hermes 的 provider 模型缓存里拼 `provider/model`。

    只取默认 provider（`hermes config show` 里那一个）；默认值不认识时退回全部 provider。
    非字符串/空项跳过，去重保序，上限 50（与注册表服务端的规范化口径一致）。
    """
    if not isinstance(cache, dict):
        return []
    names = [k for k, v in cache.items() if isinstance(v, dict)]
    if provider and provider in names:
        names = [provider]
    out: list[str] = []
    for name in names:
        models = (cache.get(name) or {}).get("models")
        if not isinstance(models, list):
            continue
        for m in models:
            if not isinstance(m, str) or not m.strip():
                continue
            item = f"{name}/{m.strip()}"[:120]
            if item not in out:
                out.append(item)
    return out[:50]


def provider_from_hermes_config(text: str) -> str | None:
    """从 `hermes config show` 的 Model 行取默认 provider（Python dict 字面量，只认这一个键）。

    格式不认识就返回 None（由调用方退回全部 provider），不猜。
    """
    for line in (text or "").splitlines():
        if "'provider'" not in line:
            continue
        m = PROVIDER_RE.search(line)
        if m:
            return m.group(1).strip() or None
    return None


def models_from_dsh_dump(text: str) -> list[str]:
    """从 `dsh --profile <p> --dump-config` 的 `agent-default-model` 段取 `provider/model`。

    dsh headless 没有 `--model` 参数（实测 `dsh --profile headless --help` 只有 -h），
    所以**一个**默认模型就是它当下可作用的全部模型——不编造更多。
    """
    lines = (text or "").splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == "- id: agent-default-model":
            start = i
            break
    if start is None:
        return []
    provider = model = None
    for line in lines[start + 1:start + 12]:
        stripped = line.strip()
        if stripped.startswith("- id:") and provider is None and model is None:
            break                      # 已经走完这一段（下一行插件块开始）
        if provider is None:
            m = DSH_PROVIDER_RE.match(line)
            if m:
                provider = m.group(1).strip("'\"")
                continue
        if model is None:
            m = DSH_MODEL_RE.match(line)
            if m:
                model = m.group(1).strip("'\"")
    if not model:
        return []
    return [f"{provider or 'runtime'}/{model}"][:1]


def _fallback_models(cli: str, argv: list[str]) -> tuple[list[str], str]:
    """`--list-models` 不可用时的兜底：返回 (models, error)。

    读到了 → error 为空（这是「读到了」，不该写 models_error）；读不到 → error 写真实原因。
    """
    if cli == "hermes":
        try:
            with open(HERMES_CACHE_FILE, encoding="utf-8") as fh:
                cache = json.load(fh)
        except FileNotFoundError:
            return [], f"无模型缓存（{HERMES_CACHE_FILE}），且 hermes 不支持 --list-models"
        except Exception as exc:  # noqa: BLE001 — 坏缓存按读不到处理，不抛
            return [], f"hermes 模型缓存读取失败：{type(exc).__name__}"
        cfg_out, cfg_err = _run(argv + ["config", "show"])
        models = _models_from_hermes_cache(cache, provider_from_hermes_config(cfg_out))
        if models:
            return models, ""
        return [], (f"hermes 模型缓存里没有默认 provider 的模型（config show: {cfg_err or 'ok'}）"[:200])
    if cli == "dsh":
        out, err = _run(argv + ["--profile", DSH_PROFILE, "--dump-config"])
        if err:
            return [], f"dsh --dump-config 失败：{err}"
        models = models_from_dsh_dump(out)
        if models:
            return models, ""
        return [], f"dsh 组合配置（profile={DSH_PROFILE}）里没有 agent-default-model 段"
    return [], f"{cli} 不支持 --list-models，且没有已知的模型来源"


def _budget_capabilities(cli,argv):
    import importlib.util
    spec=importlib.util.spec_from_file_location('af_daemon_budget_contract',Path(__file__).with_name('runtime_budget_contract.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    runtime='claude_code' if cli=='claude' else cli
    entries=('exec','app-server') if runtime=='codex' else ('print',) if runtime=='claude_code' else ('exec',)
    result=['budget_contract_v1','platform_context_handoff']
    for entry in entries:
        result += ['budget.'+entry+'.'+cap for cap in module.probe_capabilities(argv,runtime,entry,env=_probe_env())]
    return result


def probe_one(cli: str, state: dict, refresh_models: bool) -> dict | None:
    protocol, known = PROBES[cli]
    argv, source = resolve(cli, known)
    if not argv:
        return None
    version_out, version_err = _run(argv + ["--version"])
    if version_err:
        return None
    version = (version_out.strip().splitlines() or [""])[0][:64] if version_out else ""

    cache = state.setdefault("models_cache", {}).get(cli) or {}
    fresh = (time.time() - float(cache.get("at") or 0)) < MODEL_CACHE_SECONDS
    if cache and fresh and not refresh_models:
        models, models_error, capabilities = cache.get("models") or [], cache.get("error", ""), cache.get("caps") or []
    else:
        models, models_error = _heartbeat_models(cli, argv)
        if not models and cli != "codex":
            # 兜底读运行时自己的模型来源；读到了就不该再报「不可读」
            fb_models, fb_error = _fallback_models(cli, argv)
            if fb_models:
                models, models_error = fb_models, ""
            elif fb_error:
                models_error = fb_error
        capabilities = ["model_list"] if models else []
        state["models_cache"][cli] = {"at": time.time(), "models": models,
                                      "error": models_error, "caps": capabilities}

    if 'budget_contract_v1' not in capabilities:
        capabilities=list(capabilities)+_budget_capabilities(cli,argv)
        state['models_cache'][cli]['caps']=capabilities
    _save_state(state)   # 每轮都落：machine_id / 模型缓存都要在重启后复用
    item = {
        "cli": cli,
        "protocol_family": protocol,
        "binary_path": " ".join(argv)[:512],
        "source_file": source,
        "version": version or (version_err[:64] if version_err else ""),
        "models": models,
        "capabilities": capabilities,
    }
    if models_error:
        item["models_error"] = models_error[:200]
    return item


def collect(state: dict, refresh_models: bool = False) -> list[dict]:
    found = []
    for cli in PROBES:
        item = probe_one(cli, state, refresh_models)
        if item:
            found.append(item)
    return found


def _resolve_profile_command(command_name: str) -> str | None:
    if (not isinstance(command_name, str) or not command_name or "\x00" in command_name
            or any(char.isspace() for char in command_name)):
        return None
    if os.path.isabs(command_name) and os.path.isfile(command_name) and os.access(command_name, os.X_OK):
        return command_name
    from shutil import which
    return which(command_name)


def probe_profile(profile: dict, state: dict, refresh_models: bool = False) -> dict | None:
    """Discover a workspace profile using argv only; never invoke a shell."""
    if not isinstance(profile, dict):
        return None
    profile_id = profile.get("id")
    runtime_type = str(profile.get("runtime_type") or "").strip().lower()
    protocol = str(profile.get("protocol_family") or "").strip().lower()
    command_name = profile.get("command_name")
    fixed_args = profile.get("fixed_args", [])
    if (not isinstance(profile_id, str) or not profile_id or len(profile_id) > 36
            or runtime_type not in {"dsh", "codex"} or protocol != runtime_type
            or not isinstance(fixed_args, list) or len(fixed_args) > 64
            or not all(isinstance(arg, str) and arg.strip() and "\x00" not in arg for arg in fixed_args)
            or sum(len(arg.encode("utf-8")) for arg in fixed_args) > 8192):
        return None
    binary = _resolve_profile_command(command_name)
    if not binary:
        return None
    argv = [binary, *fixed_args]
    version_out, version_err = _run(argv + ["--version"])
    if version_err:
        return None
    signature = hashlib.sha256(json.dumps(
        [command_name, fixed_args], ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    cache_key = f"profile:{profile_id}:{signature}"
    cache = state.setdefault("models_cache", {}).get(cache_key) or {}
    fresh = (time.time() - float(cache.get("at") or 0)) < MODEL_CACHE_SECONDS
    if cache and fresh and not refresh_models:
        models, models_error, capabilities = (
            cache.get("models") or [], cache.get("error", ""), cache.get("caps") or [],
        )
    else:
        if runtime_type == "codex":
            models, models_error = _heartbeat_models(runtime_type, argv)
        else:
            out, models_error = _run(argv + ["--list-models"])
            models = _parse_models(out) if out else []
        capabilities = ["model_list"] if models else []
        state["models_cache"][cache_key] = {
            "at": time.time(), "models": models, "error": models_error, "caps": capabilities,
        }
    if 'budget_contract_v1' not in capabilities:
        capabilities=list(capabilities)+_budget_capabilities(runtime_type,argv)
        state['models_cache'][cache_key]['caps']=capabilities
    _save_state(state)
    return {
        "cli": runtime_type,
        "protocol_family": protocol,
        "profile_id": profile_id,
        "binary_path": binary[:512],
        "source_file": "runtime_profile",
        "version": (version_out.strip().splitlines() or [""])[0][:64],
        "models": models,
        "models_error": models_error[:200] if models_error else "",
        "capabilities": capabilities,
    }


def fetch_runtime_profiles(api: str, executor_id: str, executor_token: str,
                           *, opener=None) -> list[dict]:
    """Fetch the executor owner's enabled workspace profiles over its identity token."""
    if not executor_id or not executor_token:
        return []
    request = urllib.request.Request(
        api.rstrip("/") + "/api/executor/runtime-profiles",
        headers={"X-Executor-ID": executor_id, "X-Executor-Token": executor_token},
        method="GET",
    )
    with (opener or urllib.request.urlopen)(request, timeout=20) as response:
        payload = json.loads(response.read(1_000_001).decode("utf-8"))
    if (not isinstance(payload, dict) or not isinstance(payload.get("runtime_profiles"), list)
            or len(payload["runtime_profiles"]) > 500):
        raise ValueError("runtime profile response is invalid")
    return [profile for profile in payload["runtime_profiles"] if isinstance(profile, dict)]


def collect_profile_runtimes(profiles: list[dict], state: dict,
                             refresh_models: bool = False) -> list[dict]:
    runtimes = []
    for profile in profiles:
        runtime = probe_profile(profile, state, refresh_models)
        if runtime:
            runtimes.append(runtime)
    return runtimes


def collect_executor_runtimes(api: str, executor_id: str, executor_token: str,
                              state: dict, refresh_models: bool = False) -> list[dict]:
    runtimes = collect(state, refresh_models)
    if not executor_id or not executor_token:
        return runtimes
    try:
        profiles = fetch_runtime_profiles(api, executor_id, executor_token)
    except Exception as exc:  # Keep built-in discovery running during a profile API outage.
        _log(f"工作区运行时配置拉取失败：{type(exc).__name__}")
        return runtimes
    return runtimes + collect_profile_runtimes(profiles, state, refresh_models)


def discover_models_for_runtime(runtime: dict, profiles: list[dict]) -> dict:
    """Probe the exact registered runtime; never turn a static fallback into a catalog."""
    cli = str(runtime.get("cli") or "")
    protocol = str(runtime.get("protocol_family") or "")
    profile_id = runtime.get("profile_id")
    if profile_id:
        profile = next((item for item in profiles if item.get("id") == profile_id), None)
        if (not profile or profile.get("runtime_type") != cli
                or profile.get("protocol_family") != protocol):
            return {"status": "failed", "error": "运行时配置已撤销或与注册记录不匹配"}
        fixed_args = profile.get("fixed_args", [])
        if (not isinstance(fixed_args, list) or len(fixed_args) > 64
                or not all(isinstance(arg, str) and arg.strip() and "\x00" not in arg
                           for arg in fixed_args)
                or sum(len(arg.encode("utf-8")) for arg in fixed_args) > 8192):
            return {"status": "failed", "error": "运行时固定参数无效"}
        binary = _resolve_profile_command(profile.get("command_name"))
        if not binary:
            return {"status": "failed", "error": "运行时命令不存在"}
        argv = [binary, *fixed_args]
    else:
        probe = PROBES.get(cli)
        if not probe or probe[0] != protocol:
            return {"status": "failed", "error": "运行时协议不支持模型发现"}
        argv, _source = resolve(cli, probe[1])
        if not argv:
            return {"status": "failed", "error": "运行时命令不存在"}
    if cli == "codex":
        return _codex_app_server_models(argv)
    if cli == "hermes":
        return _hermes_acp_models(argv)
    if cli == "dsh":
        return _dsh_model_catalog(argv, use_profile=not bool(profile_id))
    output, error = _run(argv + ["--list-models"])
    if error:
        return {"status": "failed", "error": error[:500]}
    model_ids = _parse_models(output)
    if not model_ids:
        return {"status": "failed", "error": "运行时没有返回可用模型目录"}
    return {"status": "completed", "supported": True, "fallback": False,
            "models": [{"id": model_id, "label": model_id} for model_id in model_ids],
            "unavailable_models": []}


def _dsh_model_catalog(argv: list[str], *, use_profile: bool) -> dict:
    """Read DSh's versioned JSONL catalog from the same profile it executes."""
    command = list(argv)
    if use_profile:
        command.extend(["--profile", DSH_PROFILE])
    output, error = _run(command + ["--list-models"])
    if error:
        return {"status": "failed", "error": f"DSh 模型目录发现失败：{error[:400]}"}
    models, seen = [], set()
    for line in output.splitlines()[:1000]:
        try:
            frame = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(frame, dict) or frame.get("v") != 1 or frame.get("type") != "models":
            continue
        rows = frame.get("models")
        if not isinstance(rows, list):
            continue
        for item in rows:
            if not isinstance(item, dict):
                continue
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id.strip() or model_id in seen:
                continue
            seen.add(model_id)
            entry = {
                "id": model_id[:200],
                "label": str(item.get("label") or model_id)[:200],
                "default": item.get("default") is True,
            }
            provider = item.get("provider")
            if isinstance(provider, str) and provider.strip():
                entry["provider"] = provider[:120]
            thinking = item.get("thinking")
            if isinstance(thinking, dict):
                supported = thinking.get("supported_levels")
                default = thinking.get("default_level")
                if isinstance(supported, list):
                    levels = [level for level in supported if isinstance(level, dict)
                              and isinstance(level.get("value"), str) and level["value"].strip()]
                    entry["thinking"] = {
                        "supported": [level["value"][:80] for level in levels[:32]],
                        "default": default[:80] if isinstance(default, str) else None,
                    }
            models.append(entry)
            if len(models) >= 200:
                break
        if models:
            break
    if not models:
        return {"status": "failed", "error": "DSh 未返回可选择的 models JSONL 帧"}
    if sum(bool(model.get("default")) for model in models) > 1:
        return {"status": "failed", "error": "DSh 模型目录包含多个默认模型"}
    return {"status": "completed", "supported": True, "fallback": False,
            "models": models, "unavailable_models": []}


def _hermes_acp_models(argv: list[str]) -> dict:
    """Use Hermes ACP session/new, which advertises the runtime's real catalog."""
    process = None
    reader = None
    cwd = tempfile.mkdtemp(prefix="agentflow-hermes-models-")
    try:
        env = _probe_env()
        env["HERMES_YOLO_MODE"] = "1"
        process = subprocess.Popen(
            list(argv) + ["acp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, cwd=cwd, env=env, start_new_session=True,
        )
        reader = _PipeReader(process.stdout)
        pending = b""
        deadline = time.monotonic() + HERMES_MODEL_DISCOVERY_TIMEOUT

        def exchange(request_id: int, method: str, params: dict) -> dict:
            nonlocal pending
            request = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
            process.stdin.write(json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n")
            process.stdin.flush()
            while time.monotonic() < deadline:
                if b"\n" not in pending:
                    chunk = reader.read(min(1, max(0, deadline - time.monotonic())))
                    if chunk is None:
                        continue
                    if not chunk:
                        raise ValueError("Hermes ACP 已关闭输出")
                    pending += chunk
                    if len(pending) > 1_000_000:
                        raise ValueError("Hermes ACP 响应超过限制")
                    continue
                line, pending = pending.split(b"\n", 1)
                try:
                    response = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                if not isinstance(response, dict) or response.get("id") != request_id:
                    continue
                if response.get("error"):
                    error = response["error"]
                    message = error.get("message") if isinstance(error, dict) else "协议错误"
                    raise ValueError(f"{method}: {str(message or '协议错误')[:300]}")
                result = response.get("result")
                if not isinstance(result, dict):
                    raise ValueError(f"{method}: 响应缺少 result")
                return result
            raise TimeoutError(f"{method}: 超过 {HERMES_MODEL_DISCOVERY_TIMEOUT} 秒")

        exchange(1, "initialize", {
            "protocolVersion": 1,
            "clientInfo": {"name": "agentflow-model-discovery", "version": "1"},
            "clientCapabilities": {},
        })
        result = exchange(2, "session/new", {"cwd": cwd, "mcpServers": []})
        block = result.get("models")
        models, seen = [], set()
        if isinstance(block, dict):
            rows = block.get("availableModels")
            if not isinstance(rows, list):
                rows = block.get("available_models")
            current = block.get("currentModelId") or block.get("current_model_id")
            if isinstance(rows, list):
                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    model_id = item.get("modelId") or item.get("model_id")
                    label = item.get("name") or item.get("label")
                    if not isinstance(model_id, str) or not model_id.strip() or model_id in seen:
                        continue
                    seen.add(model_id)
                    models.append(_hermes_model_entry(model_id, label, current))
        if not models:
            options = result.get("configOptions")
            if not isinstance(options, list):
                options = result.get("config_options")
            for option in options if isinstance(options, list) else []:
                if not isinstance(option, dict):
                    continue
                if (str(option.get("id") or "").strip().lower() != "model"
                        and str(option.get("category") or "").strip().lower() != "model"):
                    continue
                current = option.get("currentValue") or option.get("current_value")
                choices = option.get("options")
                for choice in choices if isinstance(choices, list) else []:
                    if not isinstance(choice, dict):
                        continue
                    model_id = choice.get("value")
                    label = choice.get("name") or choice.get("label")
                    if not isinstance(model_id, str) or not model_id.strip() or model_id in seen:
                        continue
                    seen.add(model_id)
                    models.append(_hermes_model_entry(model_id, label, current))
                if models:
                    break
        if not models:
            return {"status": "failed", "error": "Hermes ACP availableModels 为空或格式无效"}
        return {"status": "completed", "supported": True, "fallback": False,
                "models": models, "unavailable_models": []}
    except Exception as exc:  # noqa: BLE001 — report protocol failure, not a fake catalog
        return {"status": "failed", "error": f"Hermes ACP 模型目录发现失败：{type(exc).__name__}: {str(exc)[:300]}"}
    finally:
        if process is not None:
            try:
                if os.name == "nt":
                    if process.poll() is None:
                        process.terminate()
                else:
                    os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
            try:
                if os.name == "nt":
                    if process.poll() is None:
                        process.kill()
                else:
                    os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            if process.poll() is None:
                process.wait(timeout=3)
            if reader is not None:
                reader.close()
            for stream in (process.stdin, process.stdout):
                if stream is not None:
                    stream.close()
        shutil.rmtree(cwd, ignore_errors=True)


def _hermes_model_entry(model_id: str, label: object, current: object) -> dict:
    entry = {"id": model_id[:200],
             "label": str(label or model_id)[:200],
             "default": model_id == current}
    if ":" in model_id:
        provider = model_id.split(":", 1)[0].strip()
        if provider:
            entry["provider"] = provider[:120]
    return entry


def _executor_model_request(api: str, executor_id: str, executor_token: str,
                            endpoint: str, *, method: str = "GET", body: dict | None = None) -> dict:
    payload = json.dumps(body or {}).encode("utf-8") if method == "POST" else None
    request = urllib.request.Request(
        api.rstrip("/") + endpoint, data=payload,
        headers={"X-Executor-ID": executor_id, "X-Executor-Token": executor_token,
                 "Content-Type": "application/json"}, method=method,
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.loads(response.read(1_200_001).decode("utf-8"))
    if not isinstance(result, dict):
        raise ValueError("模型发现接口响应无效")
    return result


def execute_model_discovery_requests(api: str, executor_id: str, executor_token: str) -> bool:
    """Claim at most one request per registered runtime after a successful report."""
    if not executor_id or not executor_token:
        return False
    runtimes = _executor_model_request(api, executor_id, executor_token,
                                       "/api/executor/runtimes").get("runtimes")
    if not isinstance(runtimes, list) or len(runtimes) > 500:
        raise ValueError("运行时注册列表响应无效")
    # A built-in CLI has no workspace profile dependency. A profile pull outage
    # must not prevent its pending model requests from being processed.
    profiles = []
    profile_rows = [item for item in runtimes if isinstance(item, dict) and item.get("profile_id")]
    if profile_rows:
        try:
            profiles = fetch_runtime_profiles(api, executor_id, executor_token)
        except Exception as exc:
            _log(f"模型发现运行时配置拉取失败：{type(exc).__name__}")
            profiles = None
    claimed_any = False
    for runtime in runtimes:
        if not isinstance(runtime, dict) or runtime.get("status") != "online":
            continue
        if runtime.get("profile_id") and profiles is None:
            continue
        runtime_id = runtime.get("id")
        if not isinstance(runtime_id, int) or runtime_id <= 0:
            continue
        endpoint = f"/api/executor/runtimes/{runtime_id}/models"
        result = _executor_model_request(api, executor_id, executor_token,
                                         endpoint + "/claim", method="POST")
        pending = result.get("request")
        if not isinstance(pending, dict) or not isinstance(pending.get("id"), str):
            continue
        claimed_any = True
        report_body = discover_models_for_runtime(runtime, profiles or [])
        report_endpoint = endpoint + f"/{pending['id']}/result"
        for attempt in range(3):
            try:
                _executor_model_request(api, executor_id, executor_token,
                                        report_endpoint, method="POST", body=report_body)
                break
            except urllib.error.HTTPError as exc:
                exc.close()
                if exc.code < 500:
                    _log(f"模型目录回报被拒 HTTP {exc.code} runtime={runtime_id}")
                    break
            except (urllib.error.URLError, TimeoutError):
                pass
            if attempt < 2:
                time.sleep(1 << attempt)
        else:
            _log(f"模型目录回报失败，等待服务端超时 runtime={runtime_id}")
    return claimed_any


def execute_local_skill_requests(api: str, executor_id: str, executor_token: str) -> bool:
    """Run one owner-requested scan/import on each online registered runtime."""
    if not executor_id or not executor_token:
        return False
    runtimes = _executor_model_request(api, executor_id, executor_token,
                                       "/api/executor/runtimes").get("runtimes")
    if not isinstance(runtimes, list) or len(runtimes) > 500:
        raise ValueError("运行时注册列表响应无效")
    claimed_any = False
    for runtime in runtimes:
        if not isinstance(runtime, dict) or runtime.get("status") != "online":
            continue
        runtime_id = runtime.get("id")
        provider = runtime.get("cli")
        if not isinstance(runtime_id, int) or runtime_id <= 0 or not isinstance(provider, str):
            continue
        base = f"/api/executor/runtimes/{runtime_id}/local-skills"
        claimed = _executor_model_request(api, executor_id, executor_token,
                                          base + "/claim", method="POST").get("request")
        if not isinstance(claimed, dict) or not isinstance(claimed.get("id"), str):
            continue
        claimed_any = True
        request_id = claimed["id"]
        try:
            if claimed.get("kind") == "discover":
                skills, supported = runtime_local_skills.list_local_skills(provider)
                result = {"status": "completed", "skills": skills, "supported": supported}
            elif claimed.get("kind") == "import":
                bundle, supported = runtime_local_skills.load_local_skill_bundle(
                    provider, claimed.get("skill_key", ""))
                if not supported or bundle is None:
                    result = {"status": "failed", "error": "该运行时不支持本机 Skill 导入"}
                else:
                    result = {"status": "completed", "skill": bundle}
            else:
                result = {"status": "failed", "error": "本机 Skill 请求类型无效"}
        except Exception as exc:
            result = {"status": "failed", "error": f"本机 Skill 操作失败：{type(exc).__name__}"}
        endpoint = base + f"/{request_id}/result"
        for attempt in range(3):
            try:
                _executor_model_request(api, executor_id, executor_token,
                                        endpoint, method="POST", body=result)
                break
            except urllib.error.HTTPError as exc:
                exc.close()
                if exc.code < 500:
                    _log(f"本机 Skill 回报被拒 HTTP {exc.code} runtime={runtime_id}")
                    break
            except (urllib.error.URLError, TimeoutError):
                pass
            if attempt < 2:
                time.sleep(1 << attempt)
        else:
            _log(f"本机 Skill 回报失败，等待服务端超时 runtime={runtime_id}")
    return claimed_any


def report(api: str, token: str, machine: dict, runtimes: list[dict], dry_run: bool,
           *, executor_id: str = "", executor_token: str = "") -> int:
    executor_auth = bool(executor_id and executor_token)
    if bool(executor_id) != bool(executor_token):
        _log("上报配置错误：executor id 和 token 必须同时提供")
        return 3
    reported_runtimes = [dict(runtime) for runtime in runtimes]
    if executor_auth and os.path.isfile(os.path.join(os.path.dirname(__file__), "runtime_executor.py")):
        for runtime in reported_runtimes:
            if runtime.get("cli") in ("dsh", "codex"):
                capabilities = list(runtime.get("capabilities") or [])
                if "task_execute_v1" not in capabilities:
                    capabilities.append("task_execute_v1")
                if "local_directory_v1" not in capabilities:
                    capabilities.append("local_directory_v1")
                if "local_directory_worktree_v1" not in capabilities:
                    capabilities.append("local_directory_worktree_v1")
                verified=False
                proof_path=os.environ.get('AF_RUNTIME_BOUNDED_WRITES_PROOF')
                if proof_path:
                    try:
                        proof=json.loads(Path(proof_path).read_text(encoding='utf-8'))
                        verified=(proof.get('platform')==platform.system() and
                            0<=time.time()-float(proof.get('created_epoch',0))<=86400 and
                            proof.get('profiles',{}).get(str(runtime.get('profile_id') or 'default'))==runtime.get('version'))
                    except (OSError,ValueError,TypeError):
                        pass
                if (verified and runtime.get('cli')=='codex'
                        and os.environ.get('AF_RUNTIME_CODEX_EXECUTION_MODE','app-server')=='app-server'):
                    capabilities.append('bounded_directory_write_v1')
                runtime["capabilities"] = capabilities
    body = ({"runtimes": reported_runtimes} if executor_auth else
            {"machine": machine, "runtimes": runtimes})
    if dry_run:
        _log("dry-run，不上报：" + json.dumps(body, ensure_ascii=False))
        return 0
    headers = {"Content-Type": "application/json"}
    if executor_auth:
        endpoint = "/api/executor/report"
        headers["X-Executor-ID"] = executor_id
        headers["X-Executor-Token"] = executor_token
    else:
        endpoint = "/api/daemon/report"
        headers["X-Daemon-Token"] = token
    req = urllib.request.Request(
        api.rstrip("/") + endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            _log(f"上报成功：registered={data.get('registered')} machine={data.get('machine_id')}")
            return 0
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:200]
        _log(f"上报被拒 HTTP {exc.code}：{detail}")
        return 2
    except Exception as exc:  # noqa: BLE001 — 网络问题不退出常驻循环
        _log(f"上报失败：{type(exc).__name__}: {exc}")
        return 1


def _renew_pat(api: str, token: str) -> None:
    """Best-effort renewal of an optional user PAT, separate from executor auth."""
    token = (token or "").strip()
    if not token:
        return
    req = urllib.request.Request(
        api.rstrip("/") + "/api/auth/tokens/current/renew",
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=PAT_RENEW_TIMEOUT_SECONDS) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        expires_at = data.get("expires_at") if isinstance(data, dict) else None
        renewed = data.get("renewed") if isinstance(data, dict) else None
        if not isinstance(expires_at, str) or not isinstance(renewed, bool):
            _log("PAT 续期响应无效，稍后重试")
        elif renewed:
            _log(f"PAT 已续期：expires_at={expires_at}")
        else:
            _log(f"PAT 尚未进入续期窗口：expires_at={expires_at}")
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code in (400, 401):
            _log(f"PAT 被拒绝 HTTP {exc.code}：请创建有效个人 PAT，更新 AF_PAT_TOKEN 后重启 daemon")
        else:
            _log(f"PAT 续期 HTTP {exc.code} 失败，稍后重试")
    except Exception as exc:  # noqa: BLE001 — renewal must not stop executor work
        _log(f"PAT 续期失败：{type(exc).__name__}，稍后重试")


def _pat_renewal_loop(api: str, token: str, shutdown_event: threading.Event) -> None:
    """Renew every three days independently of potentially long-running tasks."""
    while not shutdown_event.wait(PAT_RENEW_INTERVAL_SECONDS):
        _renew_pat(api, token)


def main() -> int:
    ap = argparse.ArgumentParser(description="AgentFlow 运行时 daemon")
    ap.add_argument("--api", default=os.environ.get("AF_DAEMON_API", "http://127.0.0.1:8000"))
    ap.add_argument("--token", default=os.environ.get("AF_DAEMON_TOKEN", ""))
    ap.add_argument("--executor-id", default=os.environ.get("AF_EXECUTOR_ID", ""),
                    help="平台创建本机执行器后提供的 ID")
    ap.add_argument("--executor-token", default=os.environ.get("AF_EXECUTOR_TOKEN", ""),
                    help="本机执行器一次性凭据；建议通过环境变量传递")
    ap.add_argument("--interval", type=int, default=DEFAULT_INTERVAL)
    ap.add_argument("--once", action="store_true", help="只上报一次就退出")
    ap.add_argument("--dry-run", action="store_true", help="只打印探测结果，不上报")
    ap.add_argument("--refresh-models", action="store_true", help="忽略 10min 模型缓存，重新探测")
    args = ap.parse_args()

    state = _state()
    machine = machine_identity(state)
    has_executor_id = bool(args.executor_id)
    has_executor_token = bool(args.executor_token)
    if has_executor_id != has_executor_token:
        print("✖ executor id 和 token 必须同时提供", file=sys.stderr)
        return 3
    if not args.dry_run and not (has_executor_id and has_executor_token) and not args.token:
        print("✖ 缺凭据：设 AF_EXECUTOR_ID 与 AF_EXECUTOR_TOKEN，或使用旧版 AF_DAEMON_TOKEN", file=sys.stderr)
        return 3

    runtimes = (collect(state, args.refresh_models) if args.dry_run else
                collect_executor_runtimes(args.api, args.executor_id, args.executor_token,
                                          state, args.refresh_models))
    _log(f"探测到 {len(runtimes)} 个运行时：" + ", ".join(
        f"{r['cli']}({r['version'] or '版本未知'})" for r in runtimes) or "（无）")
    pat_token = os.environ.get("AF_PAT_TOKEN", "").strip()
    if pat_token and not args.dry_run:
        _renew_pat(args.api, pat_token)
    if args.once or args.dry_run:
        return report(args.api, args.token, machine, runtimes, args.dry_run,
                      executor_id=args.executor_id, executor_token=args.executor_token)

    shutdown_event = threading.Event()

    def request_shutdown(_signum, _frame):
        # Keep the signal handler limited to an event write. Active execution
        # observes it from its polling loop and stops the scoped process first.
        shutdown_event.set()

    previous_handlers = {
        signum: signal.signal(signum, request_shutdown)
        for signum in (signal.SIGTERM, signal.SIGINT)
    }
    pat_renewal_thread = None
    execution_workers = None
    execution_shutdown_ok = True
    if pat_token:
        pat_renewal_thread = threading.Thread(
            target=_pat_renewal_loop,
            args=(args.api, pat_token, shutdown_event),
            name="af-pat-renewal",
            daemon=True,
        )
    try:
        if pat_renewal_thread is not None:
            pat_renewal_thread.start()
        backoff = 1
        last_workspace_gc = 0.0
        while not shutdown_event.is_set():
            # Pull profiles before every report. A profile can be disabled or
            # revoked between heartbeats; reporting stale identity would make
            # the whole batch fail and prevent the daemon from converging.
            runtimes = collect_executor_runtimes(
                args.api, args.executor_id, args.executor_token, state,
            )
            rc = report(args.api, args.token, machine, runtimes, False,
                        executor_id=args.executor_id, executor_token=args.executor_token)
            if shutdown_event.is_set():
                break
            if rc == 0:
                backoff = 1
                if time.monotonic() - last_workspace_gc >= 6 * 60 * 60:
                    try:
                        from runtime_workspace import gc_stale_workspaces
                        workspace_root = os.environ.get("AF_RUNTIME_WORKSPACE_ROOT") or os.path.expanduser(
                            "~/.agentflow/workspaces")
                        result = gc_stale_workspaces(workspace_root)
                        if result["removed"] or result["errors"]:
                            _log("工作区清理：" + ", ".join(f"{key}={value}" for key, value in result.items()))
                        last_workspace_gc = time.monotonic()
                    except Exception as exc:
                        _log(f"工作区清理失败：{type(exc).__name__}")
                if shutdown_event.is_set():
                    break
                if has_executor_id and execution_workers is None:
                    from runtime_dispatch import ExecutionWorkers
                    from runtime_executor import execute_one_claim
                    try:
                        capacity = int(os.environ.get('AF_EXECUTOR_CONCURRENCY', '2'))
                    except ValueError:
                        capacity = 2
                    capacity = min(8, max(1, capacity))

                    def execute_slot():
                        return execute_one_claim(
                            args.api, args.executor_id, args.executor_token,
                            shutdown_requested=shutdown_event.is_set, long_poll=True)

                    execution_workers = ExecutionWorkers(execute_slot, shutdown_event,
                        capacity=capacity, on_error=lambda name: _log('任务执行循环异常：'+name))
                    execution_workers.start()
                    _log(f'独立任务执行槽已启动：{capacity}')
                if has_executor_id:
                    try:
                        if execute_local_skill_requests(
                            args.api, args.executor_id, args.executor_token,
                        ):
                            continue
                        if execute_model_discovery_requests(
                            args.api, args.executor_id, args.executor_token,
                        ):
                            continue
                        from runtime_executor import execute_one_claim, execute_one_file_operation
                        last_refresh = time.monotonic()

                        def refresh_runtime_registry():
                            nonlocal last_refresh
                            if time.monotonic() - last_refresh >= args.interval:
                                report(args.api, args.token, machine, runtimes, False,
                                       executor_id=args.executor_id, executor_token=args.executor_token)
                                last_refresh = time.monotonic()

                        # Task execution belongs to independent slots. Metadata
                        # heartbeats and control operations stay responsive.
                        claimed = False
                        if not claimed and not shutdown_event.is_set():
                            claimed = execute_one_file_operation(args.api, args.executor_id,
                                                                 args.executor_token,
                                                                 shutdown_requested=shutdown_event.is_set)
                    except Exception as exc:  # daemon remains alive; lease expiry fences failed clients
                        _log(f"任务执行循环异常：{type(exc).__name__}")
                        claimed = False
                    if shutdown_event.is_set():
                        break
                    if claimed:
                        continue
            else:
                backoff = min(backoff * 2, args.interval)
                _log(f"{backoff}s 后重试")
            shutdown_event.wait(backoff if rc else args.interval)
    finally:
        shutdown_event.set()
        if execution_workers is not None:
            execution_shutdown_ok = execution_workers.join(30)
            if not execution_shutdown_ok:
                _log('执行槽尚未确认全部停止；退出码2，保留服务端租约和检查点以供核对。')
        if pat_renewal_thread is not None and pat_renewal_thread.is_alive():
            pat_renewal_thread.join(timeout=PAT_RENEW_TIMEOUT_SECONDS + 1)
        for signum, previous in previous_handlers.items():
            signal.signal(signum, previous)
    return 0 if execution_shutdown_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
