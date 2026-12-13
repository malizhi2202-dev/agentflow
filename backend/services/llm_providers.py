"""LLM 提供者适配器模块 — 多 Provider 支持.

支持: openai, ollama, anthropic, hermes, deepseek, gemini, codex, claude_code
扩展: 新增 provider 只需实现 BaseProvider 并注册到 provider_registry.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from typing import Any

import httpx


def _output_limit(explicit=None):
    from services.token_budgets import current_budget, BudgetDenied
    budget = current_budget()
    if not budget:
        return explicit
    cap = min(budget['output_tokens'], budget['remaining_tokens'],
              budget.get('loop_tokens', budget['remaining_tokens']))
    if cap <= 0:
        raise BudgetDenied('输出额度不足，未发起模型请求')
    return min(cap, explicit) if explicit is not None else cap


def _bounded_payload(provider, payload):
    limit = _output_limit(payload.get('max_tokens'))
    if limit is not None:
        payload.pop('max_tokens', None)
        field = ('max_completion_tokens' if provider.BASE_URL.rstrip('/') == 'https://api.openai.com/v1'
                 else 'max_tokens')
        payload[field] = limit
    return payload


class IncompleteToolReply(ValueError):
    def __init__(self, data):
        super().__init__("模型回复被截断或拦截，未执行不完整的工具请求")
        self.provider_usage = _response_usage(data)


def _response_usage(data):
    usage = dict(data.get('usage') or {})
    if any(c.get('finish_reason') == 'length' for c in data.get('choices') or []):
        usage['output_truncated'] = True
    if isinstance(data.get('model'), str) and data['model'].strip():
        usage['model'] = data['model'].strip()[:128]
    details = usage.get('prompt_tokens_details')
    if isinstance(details, dict) and type(details.get('cached_tokens')) is int:
        usage['cache_read_tokens'] = details['cached_tokens']
    return usage


class BaseProvider(ABC):
    """LLM 提供者抽象基类."""

    @abstractmethod
    def chat(
        self,
        messages: list[dict[str, str]],
        api_key: str,
        model_name: str,
        timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """调用 LLM 并返回 (reply_text, usage_dict).

        usage_dict 格式: {"prompt_tokens": int, "completion_tokens": int, "total_tokens": int}
        """
        ...


# ──────────────────────────────────────────────
# 内置提供者
# ──────────────────────────────────────────────


class NativeToolProvider:
    """Function-calling transport for compatible chat-completion endpoints."""

    def chat_with_tools(self, messages, api_key, model_name, options, tools,
                        timeout_seconds: float | None = None):
        payload = {"model": model_name, "messages": messages,
                   "tools": tools, "tool_choice": "auto" if tools else "none"}
        if "max_output_tokens" in options:
            limit = options["max_output_tokens"]
            if type(limit) is not int or not 1 <= limit <= 32768:
                raise ValueError("max_output_tokens 必须为 1–32768 的整数")
            payload["max_tokens"] = limit
        if "temperature" in options:
            temperature = options["temperature"]
            if type(temperature) not in (int, float) or not 0 <= temperature <= 2:
                raise ValueError("temperature 必须在 0–2 之间")
            payload["temperature"] = temperature
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        with httpx.Client(timeout=httpx.Timeout(_bounded_timeout(120.0, timeout_seconds))) as client:
            response = client.post(f"{self.BASE_URL}/chat/completions", json=_bounded_payload(self, payload), headers=headers)
            response.raise_for_status()
            data = response.json()
        choice = data["choices"][0]
        if choice.get("finish_reason") in ("length", "content_filter"):
            raise IncompleteToolReply(data)
        message = choice["message"]
        calls = message.get("tool_calls") or []
        if not isinstance(calls, list) or len(calls) > 32:
            raise ValueError("模型工具请求数量或格式无效")
        normalized, seen_ids = [], set()
        for index, call in enumerate(calls):
            if not isinstance(call, dict) or call.get("type", "function") != "function":
                raise ValueError("模型工具请求类型无效")
            function = call.get("function")
            if not isinstance(function, dict) or not isinstance(function.get("name"), str) or not function["name"].strip():
                raise ValueError("模型工具请求缺少功能名")
            arguments = function.get("arguments", "{}")
            if isinstance(arguments, str):
                arguments = json.loads(arguments)
            if not isinstance(arguments, dict):
                raise ValueError("模型工具参数必须是对象")
            call_id = call.get("id") or f"call_{index}"
            if not isinstance(call_id, str) or call_id in seen_ids:
                raise ValueError("模型工具请求标识重复或无效")
            seen_ids.add(call_id)
            normalized.append({"id": call_id, "type": "function", "function": {
                "name": function["name"], "arguments": json.dumps(arguments, ensure_ascii=False)}})
        content = message.get("content") or ""
        if not isinstance(content, str) or (not content.strip() and not normalized):
            raise ValueError("模型没有返回正文或工具请求")
        usage = _response_usage(data)
        usage.update({"_native_tools": True, "tool_calls": normalized})
        return content, usage


class OpenAIProvider(NativeToolProvider, BaseProvider):
    """OpenAI / 兼容 API 提供者 (httpx 同步)."""

    BASE_URL = "https://api.openai.com/v1"

    def chat(
        self,
        messages: list[dict[str, str]],
        api_key: str,
        model_name: str,
        timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        with httpx.Client(timeout=httpx.Timeout(_bounded_timeout(60.0, timeout_seconds))) as client:
            resp = client.post(
                f"{self.BASE_URL}/chat/completions",
                json=_bounded_payload(self, {"model": model_name, "messages": messages}),
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

        reply = data["choices"][0]["message"]["content"]
        usage = _response_usage(data)
        return reply, usage


class OllamaProvider(NativeToolProvider, BaseProvider):
    """Ollama 本地提供者 (OpenAI 兼容 API)."""

    BASE_URL = "http://localhost:11434/v1"

    def chat(
        self,
        messages: list[dict[str, str]],
        api_key: str,
        model_name: str,
        timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        return self.chat_with_options(messages, api_key, model_name, {}, timeout_seconds)

    def chat_with_options(self, messages, api_key, model_name, options,
                          timeout_seconds: float | None = None):
        payload = {"model": model_name, "messages": messages}
        if "max_output_tokens" in options:
            limit = options["max_output_tokens"]
            if type(limit) is not int or not 1 <= limit <= 32768:
                raise ValueError("max_output_tokens 必须为 1–32768 的整数")
            payload["max_tokens"] = limit
        if "temperature" in options:
            temperature = options["temperature"]
            if not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2:
                raise ValueError("temperature 必须在 0–2 之间")
            payload["temperature"] = temperature
        with httpx.Client(timeout=httpx.Timeout(_bounded_timeout(120.0, timeout_seconds))) as client:
            resp = client.post(
                f"{self.BASE_URL}/chat/completions",
                json=_bounded_payload(self, payload),
            )
            resp.raise_for_status()
            data = resp.json()

        reply = data["choices"][0]["message"]["content"]
        usage = _response_usage(data)
        return reply, usage


class AnthropicProvider(BaseProvider):
    """Anthropic Claude 提供者 (anthropic SDK).

    依赖: pip install anthropic
    注意: Anthropic Messages API 不支持 system role 在 messages 中，
          需通过 system 参数单独传入。
    """

    def chat(
        self,
        messages: list[dict[str, str]],
        api_key: str,
        model_name: str,
        timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        try:
            from anthropic import Anthropic
        except ImportError:
            raise RuntimeError(
                "anthropic 库未安装，请执行: pip install anthropic"
            )

        # 分离 system 消息
        system_prompt = None
        chat_messages: list[dict[str, Any]] = []
        for m in messages:
            if m["role"] == "system":
                # 多条 system 合并
                if system_prompt is None:
                    system_prompt = m["content"]
                else:
                    system_prompt += "\n\n" + m["content"]
            else:
                chat_messages.append({"role": m["role"], "content": m["content"]})

        client_options = {"api_key": api_key}
        if timeout_seconds is not None:
            client_options["timeout"] = _bounded_timeout(600.0, timeout_seconds)
            client_options["max_retries"] = 0
        client = Anthropic(**client_options)
        kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": chat_messages,
            "max_tokens": _output_limit(4096),
        }
        if system_prompt:
            kwargs["system"] = system_prompt

        response = client.messages.create(**kwargs)

        # Anthropic 返回的 content 是 TextBlock 列表
        reply = ""
        for block in response.content:
            if hasattr(block, "text"):
                reply += block.text

        usage = {
            "prompt_tokens": response.usage.input_tokens,
            "completion_tokens": response.usage.output_tokens,
            "total_tokens": response.usage.input_tokens + response.usage.output_tokens,
        }
        return reply, usage


class HermesProvider(BaseProvider):
    """本地 Hermes Agent 端点提供者.

    默认端点: http://localhost:8080/v1/chat/completions
    可通过环境变量 HERMES_ENDPOINT 覆盖。
    """

    def chat(
        self,
        messages: list[dict[str, str]],
        api_key: str,
        model_name: str,
        timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        base_url = os.environ.get("HERMES_ENDPOINT", "http://localhost:8080")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        with httpx.Client(timeout=httpx.Timeout(_bounded_timeout(120.0, timeout_seconds))) as client:
            resp = client.post(
                f"{base_url}/v1/chat/completions",
                json=_bounded_payload(self, {"model": model_name, "messages": messages}),
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

        reply = data["choices"][0]["message"]["content"]
        usage = _response_usage(data)
        return reply, usage


class DeepSeekProvider(NativeToolProvider, BaseProvider):
    """DeepSeek 提供者 (OpenAI 兼容 API).

    端点: https://api.deepseek.com/v1
    """

    BASE_URL = "https://api.deepseek.com/v1"

    def chat(
        self,
        messages: list[dict[str, str]],
        api_key: str,
        model_name: str,
        timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        with httpx.Client(timeout=httpx.Timeout(_bounded_timeout(120.0, timeout_seconds))) as client:
            resp = client.post(
                f"{self.BASE_URL}/chat/completions",
                json=_bounded_payload(self, {"model": model_name, "messages": messages}),
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

        reply = data["choices"][0]["message"]["content"]
        usage = _response_usage(data)
        return reply, usage


class GeminiProvider(BaseProvider):
    """Google Gemini 提供者 (google-generativeai SDK).

    依赖: pip install google-generativeai
    注意: Gemini 的 system_instruction 通过 GenerationConfig 传入。
    """

    def chat(
        self,
        messages: list[dict[str, str]],
        api_key: str,
        model_name: str,
        timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        try:
            import google.generativeai as genai
        except ImportError:
            raise RuntimeError(
                "google-generativeai 库未安装，请执行: pip install google-generativeai"
            )

        genai.configure(api_key=api_key)

        # 分离 system 消息
        system_prompt: str | None = None
        history: list[dict[str, Any]] = []
        for m in messages:
            if m["role"] == "system":
                if system_prompt is None:
                    system_prompt = m["content"]
                else:
                    system_prompt += "\n\n" + m["content"]
            else:
                # Gemini 使用 "user" / "model" 角色
                role = "model" if m["role"] == "assistant" else m["role"]
                history.append({"role": role, "parts": [m["content"]]})

        # 最后一条作为当前消息
        current_message = ""
        if history:
            current_message = history.pop()["parts"][0]

        model = genai.GenerativeModel(
            model_name=model_name,
            system_instruction=system_prompt,
        )

        chat_session = model.start_chat(history=history)
        send_options = ({"request_options": {
            "timeout": _bounded_timeout(300.0, timeout_seconds), "retry": None,
        }}
                        if timeout_seconds is not None else {})
        limit = _output_limit()
        if limit is not None:
            send_options['generation_config'] = {'max_output_tokens': limit}
        response = chat_session.send_message(current_message, **send_options)

        reply = response.text
        usage = {
            "prompt_tokens": response.usage_metadata.prompt_token_count,
            "completion_tokens": response.usage_metadata.candidates_token_count,
            "total_tokens": response.usage_metadata.total_token_count,
        }
        return reply, usage


class CodexProvider(BaseProvider):
    """OpenAI Codex CLI 提供者 (OpenAI 兼容 API).

    端点: 可通过 CODEX_BASE_URL 环境变量覆盖。
    默认: https://api.openai.com/v1
    """

    BASE_URL = os.environ.get("CODEX_BASE_URL", "https://api.openai.com/v1")

    def chat(
        self,
        messages: list[dict[str, str]],
        api_key: str,
        model_name: str,
        timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        with httpx.Client(timeout=httpx.Timeout(_bounded_timeout(180.0, timeout_seconds))) as client:
            resp = client.post(
                f"{self.BASE_URL}/chat/completions",
                json=_bounded_payload(self, {"model": model_name, "messages": messages}),
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

        reply = data["choices"][0]["message"]["content"]
        usage = _response_usage(data)
        return reply, usage


# ──────────────────────────────────────────────
# 注册表 & 工厂函数
# ──────────────────────────────────────────────

provider_registry: dict[str, type[BaseProvider]] = {
    "openai": OpenAIProvider,
    "ollama": OllamaProvider,
    "anthropic": AnthropicProvider,
    "hermes": HermesProvider,
    "deepseek": DeepSeekProvider,
    "gemini": GeminiProvider,
    "codex": CodexProvider,
}

SUPPORTED_PROVIDERS = frozenset(provider_registry.keys())


def _bounded_timeout(default_seconds: float, requested_seconds: float | None) -> float:
    """Respect each adapter's normal cap while honoring a shorter run deadline."""
    if requested_seconds is None:
        return float(default_seconds)
    requested = float(requested_seconds)
    if requested <= 0:
        raise ValueError("模型请求剩余时限必须大于 0")
    return min(float(default_seconds), requested)

# 本地已部署 CLI 通道的 provider 名（不落平台凭据，凭据留在运行时机器上）。
# RULINGS 10-15：Provider / Base URL / Agent 级 API Key 旧宇宙已裁撤，
# 新建 Agent 的 provider 由运行时推导（CLI 运行时 → 'cli'），表单不再让人选。
CLI_PROVIDER = "cli"


def get_provider(name: str, runtime: str | None = None) -> BaseProvider:
    """根据名称获取提供者实例.

    CLI 运行时是 Agent 的实际执行目标：当 Agent runtime 属于本地 CLI 白名单，
    即使旧记录的 provider 列仍是 Ollama 等已知通道，也必须落到**这个** CLI 上。
    runtime=cli 之外的通道仍按 provider 字段选择；未指定 runtime 的 cli 通道才回退
    到全局 RSI_CLI_PROVIDER。

    Raises:
        ValueError: 未知的 provider 名称 / cli 通道无法落到该运行时.
    """
    key = (name or "").strip().lower()
    kind = (runtime or "").strip().lower().replace("-", "_")
    # Runtime wins for CLI agents, including legacy DB rows that still store a
    # vendor provider such as `ollama`. Otherwise the UI can say Codex while
    # ChatService silently sends the prompt to a different local/server model.
    from services.cli_provider import CLI_KINDS, CliProvider
    if kind in CLI_KINDS and key in (SUPPORTED_PROVIDERS | {CLI_PROVIDER}):
        return CliProvider(kind=kind)
    if key == CLI_PROVIDER:
        if not kind:
            return CliProvider()          # 未指定运行时：沿用全局 RSI_CLI_PROVIDER
        if kind not in CLI_KINDS:
            raise ValueError(
                f"cli 通道不支持运行时 '{runtime}'（只支持 {list(CLI_KINDS)}）"
            )
        return CliProvider(kind=kind)
    cls = provider_registry.get(key or name)
    if cls is None:
        raise ValueError(
            f"不支持的模型提供者: '{name}'。"
            f"支持的提供者: {sorted(SUPPORTED_PROVIDERS)}"
        )
    return cls()
