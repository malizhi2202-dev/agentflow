"""T-02：Agent 真实运行时执行（默认关闭 / fail-closed / 不经 shell / 错误不降级）。"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

import config
from services import runtime_exec


class TestCommand(unittest.TestCase):
    def test_unknown_runtime_rejected(self):
        with self.assertRaises(runtime_exec.RuntimeExecError):
            runtime_exec.command_for("langgraph")

    def test_missing_template_is_fail_closed(self):
        with patch.dict(config.RUNTIME_CMD_TEMPLATES, {"codex": ""}, clear=False):
            with self.assertRaises(runtime_exec.RuntimeExecError) as ctx:
                runtime_exec.command_for("codex")
            self.assertIn("未配置命令模板", str(ctx.exception))

    def test_template_without_placeholder_rejected(self):
        with patch.dict(config.RUNTIME_CMD_TEMPLATES, {"hermes": "hermes run"}, clear=False):
            with self.assertRaises(runtime_exec.RuntimeExecError):
                runtime_exec.command_for("hermes")

    def test_argv_shape_prompt_is_single_arg(self):
        with patch.dict(config.RUNTIME_CMD_TEMPLATES,
                        {"hermes": "hermes -z {prompt}"}, clear=False):
            argv = runtime_exec.command_for("hermes")
        self.assertEqual(argv, ["hermes", "-z", "{prompt}"])

    def test_enabled_requires_switch(self):
        with patch.object(config, "RUNTIME_EXEC_ENABLED", False):
            self.assertFalse(runtime_exec.enabled("hermes"))
        with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
             patch.dict(config.RUNTIME_CMD_TEMPLATES,
                        {"hermes": "hermes -z {prompt}"}, clear=False):
            self.assertTrue(runtime_exec.enabled("hermes"))


class TestExecute(unittest.TestCase):
    def test_codex_model_reasoning_and_tier_enter_runtime_command(self):
        seen = {}
        def runner(argv, timeout):
            seen["argv"] = argv
            return 0, "ok", ""
        with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
             patch.dict(config.RUNTIME_CMD_TEMPLATES, {"codex": "codex exec --json {prompt}"}):
            runtime_exec.execute("codex", "hello", runner=runner, model_name="gpt-6.2-sol",
                                 thinking_level="high", service_tier="priority")
        self.assertEqual(seen["argv"][-1], "hello")
        self.assertIn("gpt-6.2-sol", seen["argv"])
        self.assertIn("model_reasoning_effort=high", seen["argv"])
        self.assertIn("service_tier=priority", seen["argv"])

    def test_agent_env_and_args_are_used_by_real_subprocess_without_shell(self):
        import sys
        import json
        import os
        script = "import os,sys,json; print(json.dumps([os.environ['AGENTFLOW_TEST_VALUE'],sys.argv[1:]]))"
        import shlex
        template = shlex.join([sys.executable, "-c", script, "{prompt}"])
        with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
             patch.dict(config.RUNTIME_CMD_TEMPLATES, {"codex": template}):
            out = runtime_exec.execute("codex", "hi", custom_env={"AGENTFLOW_TEST_VALUE": "secret-value"},
                                       custom_args=["literal value", "$(echo must-not-run)"])
        self.assertEqual(json.loads(out["reply"]), ["secret-value", ["hi", "literal value", "$(echo must-not-run)"]])
        self.assertNotIn("AGENTFLOW_TEST_VALUE", os.environ)

    def test_runtime_exec_child_does_not_inherit_database_credentials(self):
        import json
        import shlex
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
        template = shlex.join([sys.executable, "-c", script, "{prompt}"])

        with patch.dict(os.environ, marker_env, clear=False), \
             patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
             patch.dict(config.RUNTIME_CMD_TEMPLATES, {"codex": template}):
            result = runtime_exec.execute("codex", "probe")

        observed = json.loads(result["reply"])
        self.assertEqual(observed["database_keys"], [])
        self.assertTrue(observed["provider_key_present"])
        self.assertEqual(observed["app_mode"], "acceptance")

    def test_runtime_exec_rejects_database_credentials_in_agent_custom_environment(self):
        with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
             patch.dict(config.RUNTIME_CMD_TEMPLATES, {"codex": "codex {prompt}"}):
            with self.assertRaisesRegex(runtime_exec.RuntimeExecError, "数据库凭据"):
                runtime_exec.execute("codex", "probe", runner=lambda _argv, _timeout: (0, "ok", ""),
                                     custom_env={"MYSQL_PASSWORD": "secret"})

    def test_disabled_does_not_silently_fallback(self):
        with patch.object(config, "RUNTIME_EXEC_ENABLED", False):
            with self.assertRaises(runtime_exec.RuntimeExecError):
                runtime_exec.execute("hermes", "hi")

    def _run(self, runner, runtime="hermes"):
        with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
             patch.dict(config.RUNTIME_CMD_TEMPLATES,
                        {runtime: "hermes -z {prompt}"}, clear=False):
            return runtime_exec.execute(runtime, "只回 1", runner=runner)

    def test_success_strips_ansi_and_returns_runtime(self):
        seen = {}
        def runner(argv, timeout):
            seen["argv"] = argv
            return 0, "\x1b[32m1\x1b[0m\n", ""
        out = self._run(runner)
        self.assertEqual(out["reply"], "1")
        self.assertEqual(out["runtime"], "hermes")
        self.assertEqual(seen["argv"], ["hermes", "-z", "只回 1"])   # prompt 单参数

    def test_nonzero_exit_is_fail_closed(self):
        with self.assertRaises(runtime_exec.RuntimeExecError) as ctx:
            self._run(lambda a, t: (2, "", "boom"))
        self.assertIn("退出码 2", str(ctx.exception))
        self.assertNotIn("provider", str(ctx.exception).lower())

    def test_missing_binary_is_fail_closed(self):
        with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
             patch.dict(config.RUNTIME_CMD_TEMPLATES,
                        {"hermes": "definitely-not-a-binary {prompt}"}, clear=False):
            with self.assertRaises(runtime_exec.RuntimeExecError) as ctx:
                runtime_exec.execute("hermes", "hi")
            self.assertIn("命令不存在", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
