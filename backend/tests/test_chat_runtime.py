"""CLI runtime routing, including Hermes/DSh failures falling back to Codex."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from services import chat_service, runtime_exec

MSG = [{"role": "system", "content": "你是助手"}, {"role": "user", "content": "你好"}]


def _agent(runtime="hermes"):
    return SimpleNamespace(runtime=runtime, model_provider="deepseek",
                           model_name="deepseek-flash")


class TestGenerate(unittest.TestCase):
    def test_cli_runtime_uses_prompt_tool_protocol_even_if_legacy_provider_is_ollama(self):
        for runtime in ("dsh", "codex", "hermes"):
            agent = _agent(runtime)
            agent.model_provider = "ollama"
            self.assertFalse(chat_service._uses_native_tool_protocol(agent))

    def test_native_tool_protocol_is_disabled_for_runtime_execution(self):
        agent = _agent("custom")
        agent.model_provider = "ollama"
        self.assertFalse(chat_service._uses_native_tool_protocol(agent, "runtime_exec"))

    def test_ollama_provider_keeps_native_tool_protocol_without_cli_runtime(self):
        agent = _agent("custom")
        agent.model_provider = "ollama"
        self.assertTrue(chat_service._uses_native_tool_protocol(agent))

    def test_ollama_uses_agent_generation_budget(self):
        from services.llm_providers import OllamaProvider
        from unittest.mock import MagicMock
        agent = _agent("custom")
        agent.model_provider = "ollama"
        agent.model_config_json = {"max_output_tokens": 256, "temperature": 0}
        client = MagicMock()
        client.__enter__.return_value = client
        client.post.return_value.json.return_value = {"choices": [{"message": {"content": "42"}}]}
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch.object(chat_service, "get_provider", return_value=OllamaProvider()), \
             patch("services.llm_providers.httpx.Client", return_value=client):
            reply, _ = chat_service._generate(agent, MSG, "")
        self.assertEqual(reply, "42")
        payload = client.post.call_args.kwargs["json"]
        self.assertEqual(payload["max_tokens"], 256)
        self.assertEqual(payload["temperature"], 0)

    def test_runtime_used_when_enabled(self):
        with patch.object(runtime_exec, "enabled", return_value=True), \
             patch.object(runtime_exec, "execute", return_value={"reply": "来自运行时", "usage": {}}) as ex, \
             patch.object(chat_service, "get_provider", side_effect=AssertionError("不该走 provider")):
            reply, usage = chat_service._generate(_agent(), MSG, "k")
        self.assertEqual(reply, "来自运行时")
        self.assertEqual(usage, {})
        self.assertIn("[user] 你好", ex.call_args[0][1])   # prompt 带上角色标记

    def test_provider_used_when_disabled(self):
        fake_provider = SimpleNamespace(chat=lambda m, k, n: ("来自 provider", {"total_tokens": 3}))
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch.object(chat_service, "get_provider", return_value=fake_provider):
            reply, usage = chat_service._generate(_agent("custom"), MSG, "k")
        self.assertEqual(reply, "来自 provider")
        self.assertEqual(usage["total_tokens"], 3)

    def test_swarm_provider_timeout_is_forwarded_to_the_transport(self):
        provider = SimpleNamespace(chat=lambda m, k, n, **kwargs: (
            "有界回复", {"transport_timeout": kwargs.get("timeout_seconds")}))
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch.object(chat_service, "get_provider", return_value=provider):
            reply, usage = chat_service._generate(
                _agent("custom"), MSG, "k", timeout_seconds=2.5)
        self.assertEqual(reply, "有界回复")
        self.assertGreater(usage["transport_timeout"], 2.4)
        self.assertLessEqual(usage["transport_timeout"], 2.5)

    def test_swarm_runtime_timeout_is_forwarded_to_the_cli(self):
        with patch.object(runtime_exec, "enabled", return_value=True), \
             patch.object(runtime_exec, "execute", return_value={"reply": "限时", "usage": {}}) as ex:
            chat_service._generate(_agent("codex"), MSG, "", timeout_seconds=2.5)
        self.assertGreater(ex.call_args.kwargs["timeout_seconds"], 2.4)
        self.assertLessEqual(ex.call_args.kwargs["timeout_seconds"], 2.5)

    def test_swarm_cli_provider_accepts_deadline_in_chat_generation_path(self):
        from services.cli_provider import CliProvider
        events = '{"type":"item.completed","item":{"type":"agent_message","text":"bounded"}}'
        seen = {}
        def runner(argv, timeout):
            seen["timeout"] = timeout
            return 0, events, ""
        provider = CliProvider(kind="codex", runner=runner)
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch.object(chat_service, "get_provider", return_value=provider):
            reply, usage = chat_service._generate(
                _agent("codex"), MSG, "", timeout_seconds=1.25)
        self.assertEqual(reply, "bounded")
        self.assertEqual(usage["cli"], "codex")
        self.assertGreater(seen["timeout"], 1.2)
        self.assertLessEqual(seen["timeout"], 1.25)

    def test_hermes_and_dsh_runtime_errors_fall_back_to_codex(self):
        codex = SimpleNamespace(chat=lambda messages, key, model: (
            "Codex 接手", {"total_tokens": 2, "cli": "codex"}))
        for runtime in ("hermes", "dsh"):
            with self.subTest(runtime=runtime), \
                 patch.object(runtime_exec, "enabled", return_value=True), \
                 patch.object(runtime_exec, "execute",
                              side_effect=runtime_exec.RuntimeExecError(f"运行时 {runtime} 超时")) as ex, \
                 patch.object(chat_service, "get_provider", return_value=codex) as get_provider:
                reply, usage = chat_service._generate(_agent(runtime), MSG, "k")
            self.assertEqual(reply, "Codex 接手")
            self.assertEqual(usage["cli"], "codex")
            self.assertEqual(usage["runtime_fallback_from"], runtime)
            self.assertEqual(ex.call_count, 1)
            get_provider.assert_called_once_with("cli", "codex")

    def test_hermes_and_dsh_process_start_errors_fall_back_to_codex(self):
        codex = SimpleNamespace(chat=lambda messages, key, model: (
            "Codex 接手", {"total_tokens": 2, "cli": "codex"}))
        for runtime in ("hermes", "dsh"):
            with self.subTest(runtime=runtime), \
                 patch.object(runtime_exec, "enabled", return_value=True), \
                 patch.object(runtime_exec, "execute",
                              side_effect=PermissionError(f"{runtime} 无执行权限")), \
                 patch.object(chat_service, "get_provider", return_value=codex):
                reply, usage = chat_service._generate(_agent(runtime), MSG, "k")
            self.assertEqual(reply, "Codex 接手")
            self.assertEqual(usage["runtime_fallback_from"], runtime)

    def test_codex_fallback_uses_local_cli_default_model(self):
        calls = []

        def codex_chat(messages, api_key, model_name):
            calls.append((messages, api_key, model_name))
            return "Codex 接手", {"cli": "codex"}

        codex = SimpleNamespace(chat=codex_chat)
        with patch.object(chat_service, "get_provider", return_value=codex):
            reply, usage = chat_service._fallback_to_codex(
                "hermes", MSG, RuntimeError("Hermes 暂不可用"))

        self.assertEqual(reply, "Codex 接手")
        self.assertEqual(calls, [(MSG, "", "")])
        self.assertEqual(usage["runtime_fallback_from"], "hermes")

    def test_runtime_error_keeps_original_failure_when_codex_is_unavailable(self):
        for runtime in ("hermes", "dsh"):
            with self.subTest(runtime=runtime), \
                 patch.object(runtime_exec, "enabled", return_value=True), \
                 patch.object(runtime_exec, "execute",
                              side_effect=runtime_exec.RuntimeExecError(f"运行时 {runtime} 超时")), \
                 patch.object(chat_service, "get_provider",
                              side_effect=RuntimeError("Codex CLI 不可用")):
                with self.assertRaisesRegex(RuntimeError, "Codex CLI 不可用"):
                    chat_service._generate(_agent(runtime), MSG, "k")

    def test_runtime_cancellation_does_not_start_codex_fallback(self):
        from services.execution_control import ExecutionCancelled
        with patch.object(runtime_exec, "enabled", return_value=True), \
             patch.object(runtime_exec, "execute",
                          side_effect=ExecutionCancelled("用户停止")), \
             patch.object(chat_service, "get_provider",
                          side_effect=AssertionError("取消后不应启动 Codex")):
            with self.assertRaisesRegex(ExecutionCancelled, "用户停止"):
                chat_service._generate(_agent("hermes"), MSG, "k")


if __name__ == "__main__":
    unittest.main()
