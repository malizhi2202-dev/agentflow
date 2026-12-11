"""本地 CLI 通道（dsh / hermes）：argv 白名单、不经过 shell、超时与错误要响亮。"""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

import config
from services import cli_provider, judge_adapter


class TestArgv(unittest.TestCase):
    def test_dsh_argv_puts_prompt_as_single_arg(self):
        argv = cli_provider.build_argv("hello {world}", "dsh")
        self.assertEqual(argv[:4], [config.RSI_CLI_NODE, config.RSI_CLI_DSH_BIN,
                                    "--profile", config.RSI_CLI_DSH_PROFILE])
        self.assertEqual(argv[-1], "hello {world}")   # 原样作为单个参数，不做 shell 展开
        self.assertEqual(len(argv), 5)

    def test_hermes_argv(self):
        argv = cli_provider.build_argv("hi", "hermes")
        self.assertEqual(argv, [config.RSI_CLI_HERMES_BIN, "-z", "hi"])

    def test_codex_argv_is_ephemeral_read_only_and_ignores_user_mcp_config(self):
        argv = cli_provider.build_argv("hi", "codex")
        self.assertEqual(argv[0], config.RSI_CLI_CODEX_BIN)
        self.assertEqual(argv[1:3], ["exec", "--ignore-user-config"])
        self.assertIn("--ephemeral", argv)
        self.assertIn("--sandbox", argv)
        self.assertIn("read-only", argv)
        self.assertIn("--json", argv)
        self.assertEqual(argv[-1], "hi")

    def test_codex_model_reasoning_and_tier_are_cli_options(self):
        argv = cli_provider.build_argv("hi", "codex", "gpt-6.2-sol",
                                       thinking_level="high", service_tier="priority")
        self.assertEqual(argv[-1], "hi")
        self.assertIn("gpt-6.2-sol", argv)
        self.assertIn("model_reasoning_effort=high", argv)
        self.assertIn("service_tier=priority", argv)

    def test_claude_code_argv_is_noninteractive_toolless_and_does_not_persist_sessions(self):
        with patch.object(config, "RSI_CLI_CLAUDE_BIN", "/usr/bin/claude", create=True):
            argv = cli_provider.build_argv("hi", "claude_code", "claude-sonnet-4-5")
        self.assertEqual(argv[0], "/usr/bin/claude")
        for flag in ("--print", "--output-format", "json", "--no-session-persistence",
                     "--safe-mode", "--tools", "", "--permission-mode", "dontAsk",
                     "--permission-prompts", "none"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[-1], "hi")
        self.assertEqual(argv[argv.index("--model") + 1], "claude-sonnet-4-5")

    def test_unknown_cli_rejected(self):
        with self.assertRaises(ValueError):
            cli_provider.build_argv("x", "bash")


class TestNormalize(unittest.TestCase):
    def test_ansi_stripped(self):
        self.assertEqual(cli_provider.normalize_reply("\x1b[32m1\x1b[0m\n"), "1")

    def test_last_line_skips_logs(self):
        self.assertEqual(cli_provider.last_line("loading...\nready\n1\n"), "1")

    def test_codex_jsonl_extracts_final_agent_message(self):
        events = '\n'.join([
            '{"type":"thread.started","thread_id":"t"}',
            '{"type":"item.completed","item":{"type":"agent_message","text":"first"}}',
            '{"type":"item.completed","item":{"type":"agent_message","text":"42"}}',
            '{"type":"turn.completed","usage":{"output_tokens":1}}',
        ])
        self.assertEqual(cli_provider.codex_reply(events), "42")

    def test_codex_jsonl_extracts_token_usage(self):
        events = '{"type":"turn.completed","usage":{"input_tokens":120,"cached_input_tokens":80,"output_tokens":7}}'
        self.assertEqual(cli_provider.codex_usage(events), {
            "prompt_tokens": 120, "completion_tokens": 7, "total_tokens": 127,
            "cache_read_tokens": 80,
        })

    def test_claude_json_extracts_result_and_usage(self):
        result = '{"type":"result","subtype":"success","is_error":false,"result":"hello",' \
                 '"usage":{"input_tokens":13,"output_tokens":5}}'
        self.assertEqual(cli_provider.claude_reply(result), "hello")
        self.assertEqual(cli_provider.claude_usage(result), {
            "prompt_tokens": 13, "completion_tokens": 5, "total_tokens": 18,
        })


class TestChat(unittest.TestCase):
    def test_requested_model_is_recorded_only_when_forwarded_and_not_runtime_reported(self):
        output='\n'.join((
            '{"type":"item.completed","item":{"type":"agent_message","text":"answer"}}',
            '{"type":"turn.completed","usage":{"input_tokens":2,"output_tokens":1}}'))
        provider=cli_provider.CliProvider('codex',runner=lambda *args:(0,output,''))
        _,usage=provider.chat([{'role':'user','content':'q'}],'','gpt-6-luna')
        self.assertEqual((usage.get('model'),usage.get('model_source')),('gpt-6-luna','requested'))
        provider=cli_provider.CliProvider('codex',runner=lambda *args:(0,output,'model: actual-model\n'))
        _,usage=provider.chat([{'role':'user','content':'q'}],'','gpt-6-luna')
        self.assertEqual((usage.get('model'),usage.get('model_source')),('actual-model','runtime'))
        provider=cli_provider.CliProvider('dsh',runner=lambda *args:(0,'answer',''))
        _,usage=provider.chat([{'role':'user','content':'q'}],'','not-forwarded')
        self.assertNotIn('model',usage)

    def test_agent_chat_passes_codex_model_reasoning_and_tier(self):
        from services import chat_service, runtime_exec
        seen = {}
        def runner(argv, timeout):
            seen["argv"] = argv
            return 0, ('{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}\n'
                       '{"type":"turn.completed","usage":{}}'), ""
        agent = SimpleNamespace(runtime="codex", model_provider="cli", model_name="gpt-6.2-sol",
                                thinking_level="high", service_tier="priority", model_config_json={})
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch.object(chat_service, "get_provider", return_value=self._provider(runner, "codex")):
            reply, _usage = chat_service._generate(agent, [{"role": "user", "content": "hi"}], "")
        self.assertEqual(reply, "ok")
        self.assertIn("gpt-6.2-sol", seen["argv"])
        self.assertIn("model_reasoning_effort=high", seen["argv"])
        self.assertIn("service_tier=priority", seen["argv"])

    def test_agent_chat_runtime_exec_receives_codex_choices(self):
        from services import chat_service, runtime_exec
        agent = SimpleNamespace(runtime="codex", model_name="gpt-6.2-sol",
                                thinking_level="high", service_tier="priority",
                                custom_args=[], custom_env={})
        with patch.object(runtime_exec, "enabled", return_value=True), \
             patch.object(runtime_exec, "execute", return_value={"reply": "ok", "usage": {}}) as run:
            reply, _usage = chat_service._generate(agent, [{"role": "user", "content": "hi"}], "")
        self.assertEqual(reply, "ok")
        self.assertEqual(run.call_args.kwargs["model_name"], "gpt-6.2-sol")
        self.assertEqual(run.call_args.kwargs["thinking_level"], "high")
        self.assertEqual(run.call_args.kwargs["service_tier"], "priority")

    def _provider(self, runner, kind="dsh"):
        return cli_provider.CliProvider(kind=kind, runner=runner)

    def test_success_runs_runner_with_timeout(self):
        seen = {}

        def runner(argv, timeout):
            seen["argv"], seen["timeout"] = argv, timeout
            return 0, "ok\n1\n", ""

        reply, usage = self._provider(runner).chat([{"role": "user", "content": "q"}], "", "m")
        self.assertEqual(reply, "ok\n1")
        self.assertEqual(usage["cli"], "dsh")
        self.assertEqual(seen["timeout"], config.RSI_CLI_TIMEOUT_SECONDS)

    def test_swarm_deadline_reaches_cli_process_timeout(self):
        seen = {}
        events = '\n'.join((
            '{"type":"item.completed","item":{"type":"agent_message","text":"bounded"}}',
            '{"type":"turn.completed","usage":{"input_tokens":2,"output_tokens":1}}',
        ))

        def runner(argv, timeout):
            seen["timeout"] = timeout
            return 0, events, ""

        reply, usage = self._provider(runner, kind="codex").chat(
            [{"role": "user", "content": "q"}], "", "codex", timeout_seconds=1.25)
        self.assertEqual(reply, "bounded")
        self.assertEqual(usage["completion_tokens"], 1)
        self.assertGreater(seen["timeout"], 1.2)
        self.assertLessEqual(seen["timeout"], 1.25)

    def test_swarm_deadline_terminates_blocked_cli_process(self):
        started = time.monotonic()
        provider = cli_provider.CliProvider(kind="codex")
        with patch("services.cli_provider.build_argv", return_value=[
                sys.executable, "-c", "import time; time.sleep(10)", "prompt"]), \
             self.assertRaisesRegex(RuntimeError, "超时"):
            provider.chat([{"role": "user", "content": "q"}], "", "codex",
                          timeout_seconds=.2)
        self.assertLess(time.monotonic() - started, 2)

    def test_hermes_zero_exit_with_http_error_is_not_reported_as_success(self):
        provider = self._provider(
            lambda argv, timeout: (0, "HTTP 402: Insufficient Balance (request_id: abc-123)", ""),
            kind="hermes",
        )
        with self.assertRaises(RuntimeError) as ctx:
            provider.chat([{"role": "user", "content": "q"}], "", "")
        self.assertIn("HTTP 402: Insufficient Balance", str(ctx.exception))

    def test_codex_success_parses_jsonl_final_message(self):
        events = '{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}'
        reply, usage = self._provider(lambda argv, timeout: (0, events, ""), kind="codex").chat(
            [{"role": "user", "content": "q"}], "", "m")
        self.assertEqual(reply, "ok")
        self.assertEqual(usage["cli"], "codex")

    def test_claude_success_parses_json_and_uses_isolated_workdir(self):
        seen = {}
        output = '{"type":"result","subtype":"success","is_error":false,"result":"ok","usage":{}}'
        provider = cli_provider.CliProvider(kind="claude_code")
        def run(argv, cwd=None):
            seen.update(argv=argv, cwd=cwd)
            return 0, output, ""
        with patch.object(provider, "_run", side_effect=run):
            reply, usage = provider.chat([{"role": "user", "content": "q"}], "", "claude-sonnet-4-5")
        self.assertEqual(reply, "ok")
        self.assertEqual(usage["cli"], "claude_code")
        self.assertIn("--no-session-persistence", seen["argv"])
        self.assertIn("--tools", seen["argv"])
        self.assertEqual(seen["argv"][seen["argv"].index("--model") + 1], "claude-sonnet-4-5")
        self.assertTrue(seen["cwd"])
        self.assertNotIn("/home/malizhi/ai/agentflow", seen["cwd"])

    def test_real_cli_child_environment_does_not_include_database_credentials(self):
        import json
        database_keys = (
            "DATABASE_URL", "AGENTFLOW_TEST_DATABASE_URL", "MYSQL_PWD",
            "DB_PASSWORD", "PGPASSWORD", "REDIS_URL",
        )
        marker_env = {key: f"marker-{key}" for key in database_keys}
        marker_env.update({"DEEPSEEK_API_KEY": "provider-credential", "APP_MODE": "acceptance"})
        script = (
            "import json, os; print(json.dumps({"
            "'database_keys': [key for key in " + repr(database_keys) + " if key in os.environ], "
            "'provider_key_present': 'DEEPSEEK_API_KEY' in os.environ, "
            "'app_mode': os.environ.get('APP_MODE')}))"
        )

        with patch.dict(os.environ, marker_env, clear=False):
            for runtime in ("dsh", "codex", "claude_code"):
                with self.subTest(runtime=runtime):
                    rc, output, error = cli_provider.CliProvider(kind=runtime)._run(
                        [sys.executable, "-c", script])
                    self.assertEqual(rc, 0, error)
                    observed = json.loads(output)
                    self.assertEqual(observed["database_keys"], [])
                    self.assertTrue(observed["provider_key_present"])
                    self.assertEqual(observed["app_mode"], "acceptance")

    def test_nonzero_exit_is_loud(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._provider(lambda a, t: (2, "", "boom")).chat([{"role": "user", "content": "q"}], "", "m")
        self.assertIn("退出码 2", str(ctx.exception))
        self.assertIn("boom", str(ctx.exception))

    def test_claude_nonzero_exit_includes_json_api_error_from_stdout(self):
        output = '{"type":"result","is_error":true,"result":"API Error: arrearage"}'
        provider = self._provider(lambda argv, timeout: (1, output, "[claude-code:request-failed]"),
                                  kind="claude_code")
        with self.assertRaises(RuntimeError) as ctx:
            provider.chat([{"role": "user", "content": "q"}], "", "")
        self.assertIn("API Error: arrearage", str(ctx.exception))

    def test_cli_failure_diagnostic_keeps_leading_cause_and_redacts_credentials(self):
        from services.cli_provider import safe_cli_diagnostic
        diagnostic = safe_cli_diagnostic(
            "policy rejected command; API_KEY=secret-value\n" + ("trace line\\n" * 200))
        self.assertIn("policy rejected command", diagnostic)
        self.assertIn("API_KEY=[REDACTED]", diagnostic)
        self.assertNotIn("secret-value", diagnostic)
        self.assertLessEqual(len(diagnostic), 800)

    def test_timeout_is_loud(self):
        def runner(argv, timeout):
            raise RuntimeError("CLI(dsh) 超时")
        with self.assertRaises(RuntimeError):
            self._provider(runner).chat([{"role": "user", "content": "q"}], "", "m")

    def test_codex_and_claude_processes_are_terminated_when_chat_is_cancelled(self):
        from services.execution_control import execution_scope, ExecutionCancelled
        for kind in ("codex", "claude_code"):
            with self.subTest(kind=kind):
                cancel = threading.Event()
                def stop():
                    time.sleep(.15)
                    cancel.set()
                threading.Thread(target=stop, daemon=True).start()
                with tempfile.TemporaryDirectory() as cwd, execution_scope(cancel), \
                     self.assertRaises(ExecutionCancelled):
                    cli_provider.CliProvider(kind=kind)._run(
                        [sys.executable, "-c", "import time; time.sleep(10)"], cwd=cwd)


class TestJudgeWithCli(unittest.TestCase):
    def test_cli_needs_no_key(self):
        with patch.object(config, "RSI_JUDGE_PROVIDER", "cli"), \
             patch.object(config, "RSI_JUDGE_MODEL", "dsh-headless"), \
             patch.object(config, "RSI_JUDGE_API_KEY", ""), \
             patch.object(config, "RSI_JUDGE_MAX_CALLS", 2):
            self.assertTrue(judge_adapter.configured())

    def test_judge_reads_last_line(self):
        class P:
            def chat(self, *a, **k):
                return "loading...\n1\n", {}
        self.assertEqual(judge_adapter.judge_cases(
            [{"expected": "a", "actual": "a"}], provider=P(), max_calls=2), 1.0)


if __name__ == "__main__":
    unittest.main()
