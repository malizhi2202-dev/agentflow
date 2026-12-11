"""daemon 周期上报模型目录解析与按需模型发现回归。

周期心跳在 CLI 不提供 `--list-models` 时，可读取运行时自己的轻量来源；按需用户目录发现
则遵循 Mutica 的真实协议：Hermes ACP `session/new`，DSh `--list-models` JSONL 帧。
本机 Hermes v0.18.0 已实测返回 ACP 目录；当前 DSh v0.1.3-alpha.2 仍不支持该选项，必须
明确报告不可用，不能把单个 profile 默认模型伪装成可选目录。

fixture 覆盖协议解析；真实 CLI 联调由显式 live acceptance 和本地手动验收记录覆盖。
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import io
import http.server
import subprocess
import textwrap
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "runtime-daemon.py")

_spec = importlib.util.spec_from_file_location("af_runtime_daemon", SCRIPT)
daemon = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(daemon)   # 顶层只有常量与函数定义，无副作用


HERMES_CACHE = {
    "deepseek": {"fp": "f9", "at": 1, "models": ["deepseek-chat", "deepseek-reasoner", "deepseek-chat"]},
    "minimax": {"fp": "a1", "at": 1, "models": ["minimax-m1"]},
}

HERMES_CONFIG_SHOW = """
◆ Model
  Model:        {'provider': 'deepseek', 'default': 'deepseek-flash', 'base_url': 'https://api.deepseek.com', 'model_name': 'deepseek-v4-pro'}
  Max turns:    150
"""

DSH_DUMP = """# == @deepseek-ai/dsh-base
- id: llm
  name: '@deepseek-ai/dsh-llm'
# == @deepseek-ai/dsh-base, patched by /home/u/.dsh/profiles/headless/cordis.patch.yml
- id: agent-default-model
  name: '@deepseek-ai/dsh-agent-default-model'
  config:
    provider: deepseek-official
    model: deepseek-v4-flash
- id: jobs
  name: '@deepseek-ai/dsh-jobs-local'
"""


class TestHermesCache(unittest.TestCase):
    def test_only_default_provider(self):
        """RD-01：只取默认 provider 的模型，id 统一 `provider/model`，去重保序。"""
        models = daemon._models_from_hermes_cache(HERMES_CACHE, "deepseek")
        self.assertEqual(models, ["deepseek/deepseek-chat", "deepseek/deepseek-reasoner"])

    def test_unknown_provider_falls_back_to_all(self):
        """RD-02：默认 provider 不在缓存里 → 退回全部 provider，不报错也不空。"""
        models = daemon._models_from_hermes_cache(HERMES_CACHE, "openai-api")
        self.assertEqual(models, [
            "deepseek/deepseek-chat", "deepseek/deepseek-reasoner", "minimax/minimax-m1",
        ])

    def test_no_provider_given_uses_all(self):
        """RD-03：没有默认 provider 信息 → 全部 provider。"""
        models = daemon._models_from_hermes_cache(HERMES_CACHE, None)
        self.assertIn("minimax/minimax-m1", models)

    def test_bad_shape_returns_empty(self):
        """RD-04：坏形状（不是 dict / models 不是 list / 元素非字符串）按空处理，不抛。"""
        for bad in (None, [], "x", {"deepseek": {"models": "nope"}}, {"deepseek": {"models": [1, None, ""]}}):
            self.assertEqual(daemon._models_from_hermes_cache(bad, "deepseek"), [])

    def test_cap_at_50(self):
        """RD-05：上限 50（与服务端 `_json_list` 的截断口径一致）。"""
        big = {"p": {"models": [f"m{i}" for i in range(120)]}}
        self.assertEqual(len(daemon._models_from_hermes_cache(big, "p")), 50)


class TestHermesConfigShow(unittest.TestCase):
    def test_parses_default_provider(self):
        """RD-06：`hermes config show` 的 Model 行能取出 provider。"""
        self.assertEqual(daemon.provider_from_hermes_config(HERMES_CONFIG_SHOW), "deepseek")

    def test_unrecognised_shape_returns_none(self):
        """RD-07：格式不认识就返回 None（调用方退回全部 provider），不猜。"""
        self.assertIsNone(daemon.provider_from_hermes_config("◆ Model\n  Model: deepseek-flash\n"))
        self.assertIsNone(daemon.provider_from_hermes_config(""))


class TestDshDump(unittest.TestCase):
    def test_parses_agent_default_model(self):
        """RD-08：从 `agent-default-model` 段取 provider/model，只给一项（dsh 无 --model）。"""
        self.assertEqual(daemon.models_from_dsh_dump(DSH_DUMP), ["deepseek-official/deepseek-v4-flash"])

    def test_missing_section_returns_empty(self):
        """RD-09：没有该段 → 空（不编造），且不会把别的插件的 provider/model 抓进来。"""
        dumped = """- id: other
  config:
    provider: foo
    model: bar
"""
        self.assertEqual(daemon.models_from_dsh_dump(dumped), [])


class TestRuntimeProfiles(unittest.TestCase):
    def test_dsh_on_demand_discovery_uses_jsonl_model_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli = os.path.join(tmp, "dsh")
            with open(cli, "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent("""\
                    #!/usr/bin/env python3
                    import json, sys
                    if sys.argv[1:] != ['--profile', 'headless', '--list-models']:
                        raise SystemExit(5)
                    print(json.dumps({'v': 1, 'type': 'models', 'models': [
                        {'id': 'deepseek/model-a', 'label': 'Model A', 'provider': 'DeepSeek',
                         'default': True, 'thinking': {'supported_levels': [
                            {'value': 'high', 'label': 'High'}], 'default_level': 'high'}},
                        {'id': 'openai/model-b', 'label': 'Model B', 'provider': 'OpenAI'},
                    ]}))
                """))
            os.chmod(cli, 0o755)
            with patch.object(daemon, "DSH_PROFILE", "headless"), \
                 patch.object(daemon, "resolve", return_value=([sys.executable, cli], "test")):
                result = daemon.discover_models_for_runtime({
                    "id": 17, "cli": "dsh", "protocol_family": "stdio", "profile_id": None,
                }, [])
        self.assertEqual(result["status"], "completed", result)
        self.assertFalse(result["fallback"])
        self.assertEqual([model["id"] for model in result["models"]], [
            "deepseek/model-a", "openai/model-b",
        ])
        self.assertEqual(result["models"][0]["thinking"]["default"], "high")
        self.assertTrue(result["models"][0]["default"])

    def test_hermes_on_demand_discovery_uses_acp_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli = os.path.join(tmp, "hermes")
            with open(cli, "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent("""\
                    #!/usr/bin/env python3
                    import json, os, sys
                    if sys.argv[1:] != ['acp']:
                        raise SystemExit(5)
                    if os.environ.get('AF_EXECUTOR_TOKEN') or os.environ.get('DATABASE_URL'):
                        raise SystemExit(6)
                    for line in sys.stdin:
                        request = json.loads(line)
                        if request.get('method') == 'initialize':
                            result = {'protocolVersion': 1}
                        elif request.get('method') == 'session/new':
                            params = request['params']
                            if not os.path.isdir(params['cwd']) or params['mcpServers'] != []:
                                raise SystemExit(7)
                            result = {'sessionId': 'discovery-only', 'models': {
                                'currentModelId': 'openai:gpt-live',
                                'availableModels': [
                                    {'modelId': 'openai:gpt-live', 'name': 'GPT Live'},
                                    {'modelId': 'local:qwen', 'name': 'Qwen Local'},
                                ],
                            }}
                        else:
                            continue
                        print(json.dumps({'jsonrpc': '2.0', 'id': request['id'],
                                          'result': result}), flush=True)
                """))
            os.chmod(cli, 0o755)
            with patch.object(daemon, "resolve", return_value=([sys.executable, cli], "test")):
                result = daemon.discover_models_for_runtime({
                    "id": 17, "cli": "hermes", "protocol_family": "stdio", "profile_id": None,
                }, [])
        self.assertEqual(result["status"], "completed", result)
        self.assertFalse(result["fallback"])
        self.assertEqual([model["id"] for model in result["models"]], [
            "openai:gpt-live", "local:qwen",
        ])
        self.assertEqual([model["label"] for model in result["models"]], [
            "GPT Live", "Qwen Local",
        ])
        self.assertTrue(result["models"][0]["default"])
        self.assertFalse(result["models"][1]["default"])

    def test_hermes_on_demand_discovery_reads_model_config_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli = os.path.join(tmp, "hermes")
            with open(cli, "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent("""\
                    #!/usr/bin/env python3
                    import json, sys
                    if sys.argv[1:] != ['acp']:
                        raise SystemExit(5)
                    for line in sys.stdin:
                        request = json.loads(line)
                        result = {'protocolVersion': 1} if request.get('method') == 'initialize' else {
                            'sessionId': 'discovery-only', 'configOptions': [
                                {'id': 'thinking', 'category': 'thought_level',
                                 'currentValue': 'high', 'options': [{'value': 'high', 'name': 'High'}]},
                                {'id': 'model', 'category': 'model', 'current_value': 'kimi-code/k3',
                                 'options': [{'value': 'kimi-code/k3', 'name': 'K3'},
                                             {'value': 'kimi-code/k2', 'name': 'K2'}]},
                            ]
                        }
                        print(json.dumps({'jsonrpc': '2.0', 'id': request['id'],
                                          'result': result}), flush=True)
                """))
            os.chmod(cli, 0o755)
            with patch.object(daemon, "resolve", return_value=([sys.executable, cli], "test")):
                result = daemon.discover_models_for_runtime({
                    "id": 17, "cli": "hermes", "protocol_family": "stdio", "profile_id": None,
                }, [])
        self.assertEqual(result["status"], "completed", result)
        self.assertEqual([model["id"] for model in result["models"]], [
            "kimi-code/k3", "kimi-code/k2",
        ])
        self.assertEqual(sum(bool(model["default"]) for model in result["models"]), 1)
        self.assertFalse(any("high" == model["id"] for model in result["models"]))

    def test_codex_app_server_discovers_current_models_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli = os.path.join(tmp, "codex")
            with open(cli, "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent("""\
                    #!/usr/bin/env python3
                    import json, os, sys
                    if os.environ.get('AF_EXECUTOR_TOKEN') or os.environ.get('AF_DAEMON_TOKEN'):
                        raise SystemExit(3)
                    if sys.argv[1:] != ['app-server']:
                        raise SystemExit(2)
                    for line in sys.stdin:
                        request = json.loads(line)
                        if request.get('method') == 'initialize':
                            print(json.dumps({'id': request['id'], 'result': {'userAgent': 'test'}}), flush=True)
                        elif request.get('method') == 'model/list':
                            print(json.dumps({'id': request['id'], 'result': {'data': [
                                {'id': 'live', 'model': 'live', 'displayName': 'Live',
                                 'hidden': False, 'isDefault': True,
                                 'supportedReasoningEfforts': [{'reasoningEffort': 'low', 'description': 'Fast'}],
                                 'defaultReasoningEffort': 'low',
                                 'serviceTiers': [{'id': 'priority', 'name': 'Fast', 'description': 'Quick'}]},
                                {'id': 'hidden', 'model': 'hidden', 'displayName': 'Hidden',
                                 'hidden': True, 'isDefault': False,
                                 'supportedReasoningEfforts': [], 'defaultReasoningEffort': 'medium'},
                            ], 'nextCursor': None}}), flush=True)
                """))
            os.chmod(cli, 0o755)
            with patch.dict(os.environ, {"AF_EXECUTOR_TOKEN": "private-executor-token",
                                             "AF_DAEMON_TOKEN": "private-daemon-token"}), \
                 patch.object(daemon, "resolve", return_value=([sys.executable, cli], "test")):
                result = daemon.discover_models_for_runtime({
                    "id": 17, "cli": "codex", "protocol_family": "exec", "profile_id": None,
                }, [])
        self.assertEqual(result["status"], "completed")
        self.assertEqual([item["id"] for item in result["models"]], ["live"])
        self.assertEqual(result["models"][0]["thinking"], {
            "supported": ["low"], "default": "low",
        })
        self.assertEqual(result["models"][0]["service_tiers"], ["priority"])
        self.assertEqual([item["id"] for item in result["unavailable_models"]], ["hidden"])

    def test_on_demand_discovery_uses_exact_profile_and_never_caches_static_guess(self):
        runtime = {"id": 17, "cli": "codex", "protocol_family": "codex",
                   "profile_id": "profile-codex-1"}
        profile = {"id": "profile-codex-1", "runtime_type": "codex",
                   "protocol_family": "codex", "command_name": "company-codex",
                   "fixed_args": ["--profile", "team"]}
        seen = []

        def run(argv):
            seen.append(argv)
            return {"status": "completed", "supported": True, "fallback": False,
                    "models": [{"id": "provider/model-a"}, {"id": "provider/model-b"}]}

        with patch.object(daemon, "_resolve_profile_command", return_value="/usr/bin/company-codex"), \
             patch.object(daemon, "_codex_app_server_models", side_effect=run):
            result = daemon.discover_models_for_runtime(runtime, [profile])
        self.assertEqual(seen, [["/usr/bin/company-codex", "--profile", "team"]])
        self.assertEqual(result["status"], "completed")
        self.assertEqual([model["id"] for model in result["models"]],
                         ["provider/model-a", "provider/model-b"])
        self.assertFalse(result["fallback"])
        with patch.object(daemon, "_resolve_profile_command", return_value=None):
            missing = daemon.discover_models_for_runtime(runtime, [profile])
        self.assertEqual(missing["status"], "failed")
        self.assertNotIn("models", missing)

    def test_profile_probe_uses_fixed_args_and_reports_profile_identity(self):
        profile = {
            "id": "profile-codex-1", "runtime_type": "codex", "protocol_family": "codex",
            "command_name": "company-codex", "fixed_args": ["--profile", "team"],
        }
        calls = []

        def run(argv, timeout=daemon.PROBE_TIMEOUT):
            calls.append(argv)
            if argv[-1] == "--version":
                return "company-codex 1.2", ""
            return "", ""

        def model_list(argv):
            calls.append(["model/list", *argv])
            return {"status": "completed", "models": [{"id": "model-a"}, {"id": "model-b"}]}

        with patch.object(daemon, "_resolve_profile_command", return_value="/usr/bin/company-codex"), \
             patch.object(daemon, "_run", side_effect=run), \
             patch.object(daemon, "_codex_app_server_models", side_effect=model_list), \
             patch.object(daemon, "_save_state"):
            runtime = daemon.probe_profile(profile, {}, refresh_models=True)
        self.assertEqual(runtime["profile_id"], profile["id"])
        self.assertEqual(runtime["binary_path"], "/usr/bin/company-codex")
        self.assertEqual(calls, [
            ["/usr/bin/company-codex", "--profile", "team", "--version"],
            ["model/list", "/usr/bin/company-codex", "--profile", "team"],
        ])

    def test_profile_pull_uses_executor_auth_and_validates_payload(self):
        payload = {"runtime_profiles": [{
            "id": "profile-dsh-1", "runtime_type": "dsh", "protocol_family": "dsh",
            "command_name": "dsh-team", "fixed_args": [],
        }]}
        seen = {}

        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.close()

        def open_request(request, timeout):
            seen["request"] = request
            seen["timeout"] = timeout
            return Response(json.dumps(payload).encode())

        with patch.object(daemon.urllib.request, "urlopen", side_effect=open_request):
            profiles = daemon.fetch_runtime_profiles("http://agentflow", "exec-id", "secret")
        self.assertEqual(profiles, payload["runtime_profiles"])
        self.assertEqual(seen["request"].full_url, "http://agentflow/api/executor/runtime-profiles")
        self.assertEqual(seen["request"].get_header("X-executor-id"), "exec-id")
        self.assertEqual(seen["request"].get_header("X-executor-token"), "secret")

        with patch.object(daemon.urllib.request, "urlopen", return_value=Response(b'{"runtime_profiles":[]}')):
            self.assertEqual(daemon.fetch_runtime_profiles("http://agentflow", "exec-id", "secret"), [])
        self.assertEqual(daemon.models_from_dsh_dump(""), [])

    def test_section_without_model_returns_empty(self):
        """RD-10：段在但没 model → 空。"""
        self.assertEqual(daemon.models_from_dsh_dump("- id: agent-default-model\n  config:\n    provider: p\n"), [])

    def test_isolated_daemon_process_pulls_probes_and_reports_workspace_profile(self):
        """真实 daemon main 进程完成 profile pull → PATH probe → executor report。"""
        profile_id = "profile-process-smoke"
        received = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                received["get_path"] = self.path
                received["get_executor_id"] = self.headers.get("X-Executor-ID")
                received["get_executor_token"] = self.headers.get("X-Executor-Token")
                body = json.dumps({"runtime_profiles": [{
                    "id": profile_id, "runtime_type": "codex", "protocol_family": "codex",
                    "command_name": received["command"], "fixed_args": received.get("fixed_args", []), "enabled": True,
                }]}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

            def do_POST(self):
                received["post_path"] = self.path
                received["post_executor_id"] = self.headers.get("X-Executor-ID")
                received["post_executor_token"] = self.headers.get("X-Executor-Token")
                size = int(self.headers.get("Content-Length", "0"))
                received["report"] = json.loads(self.rfile.read(size))
                body = json.dumps({"registered": 1, "machine_id": "isolated-smoke"}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

            def log_message(self, *_args):
                return

        with tempfile.TemporaryDirectory() as tmp:
            cli = os.path.join(tmp, "profile-codex")
            with open(cli, "w", encoding="utf-8") as fh:
                fh.write("#!/usr/bin/env python3\nimport sys\n"
                         "print('codex-profile 1.2.3' if '--version' in sys.argv else 'provider/model-x')\n")
            os.chmod(cli, 0o755)
            received["command"] = sys.executable if os.name == "nt" else cli
            received["fixed_args"] = [cli] if os.name == "nt" else []
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            thread = __import__("threading").Thread(target=server.serve_forever, daemon=True)
            thread.start()
            wrapper = os.path.join(tmp, "daemon_main.py")
            api = f"http://127.0.0.1:{server.server_port}"
            with open(wrapper, "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent(f"""\
                    import importlib.util, sys
                    spec = importlib.util.spec_from_file_location('isolated_daemon', {SCRIPT!r})
                    daemon = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(daemon)
                    daemon.PROBES = {{}}
                    sys.argv = ['runtime-daemon.py', '--api', {api!r}, '--executor-id',
                                'executor-smoke', '--executor-token', 'token-smoke', '--once']
                    raise SystemExit(daemon.main())
                """))
            env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PATH=os.environ.get("PATH", "/usr/bin:/bin"))
            try:
                completed = subprocess.run([sys.executable, wrapper], env=env, text=True,encoding='utf-8',errors='replace',
                                           capture_output=True, timeout=30)
            finally:
                server.shutdown(); thread.join(timeout=2); server.server_close()

        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(received["get_path"], "/api/executor/runtime-profiles")
        self.assertEqual(received["get_executor_id"], "executor-smoke")
        self.assertEqual(received["get_executor_token"], "token-smoke")
        self.assertEqual(received["post_path"], "/api/executor/report")
        self.assertEqual(received["post_executor_id"], "executor-smoke")
        self.assertEqual(received["post_executor_token"], "token-smoke")
        reported = next(row for row in received["report"]["runtimes"] if row.get("profile_id") == profile_id)
        self.assertEqual(reported["binary_path"], sys.executable if os.name == "nt" else cli)
        self.assertEqual(reported["version"], "codex-profile 1.2.3")
        self.assertIn("task_execute_v1", reported["capabilities"])


class TestParseModelsListFlag(unittest.TestCase):
    def test_keeps_ids_and_skips_headers(self):
        """RD-11：`--list-models` 真有输出时的老口径不变（表头行丢掉、id 保留）。"""
        out = "Available:\nprovider/model-a\nprovider/model-b\nprovider/model-a\n"
        self.assertEqual(daemon._parse_models(out), ["provider/model-a", "provider/model-b"])


class TestProbeEnvironment(unittest.TestCase):
    def test_runtime_cli_probe_does_not_inherit_database_credentials(self):
        from unittest.mock import Mock

        database_keys = (
            "DATABASE_URL", "AGENTFLOW_TEST_DATABASE_URL", "MYSQL_PWD",
            "DB_PASSWORD", "PGPASSWORD", "REDIS_URL",
        )
        marker_env = {key: f"marker-{key}" for key in database_keys}
        marker_env.update({"AF_PAT_TOKEN": "private-pat", "DEEPSEEK_API_KEY": "provider-credential",
                           "APP_MODE": "acceptance"})
        process = Mock(returncode=0, stdout="version", stderr="")

        with patch.dict(os.environ, marker_env, clear=False), \
             patch.object(daemon.subprocess, "run", return_value=process) as run:
            self.assertEqual(daemon._run(["fake-cli", "--version"]), ("version", ""))

        child_env = run.call_args.kwargs["env"]
        self.assertFalse(set(database_keys) & child_env.keys())
        self.assertNotIn("AF_PAT_TOKEN", child_env)
        self.assertEqual(child_env["DEEPSEEK_API_KEY"], "provider-credential")
        self.assertEqual(child_env["APP_MODE"], "acceptance")


class TestFallbackWiring(unittest.TestCase):
    def test_hermes_reads_own_cache_not_the_platform(self):
        """RD-12：兜底读的是 hermes **自己的**缓存文件，读到了就不报 models_error。"""
        with tempfile.TemporaryDirectory() as tmp:
            cache_file = os.path.join(tmp, "provider_models_cache.json")
            with open(cache_file, "w", encoding="utf-8") as fh:
                json.dump(HERMES_CACHE, fh)
            with patch.object(daemon, "HERMES_CACHE_FILE", cache_file), \
                 patch.object(daemon, "_run", return_value=(HERMES_CONFIG_SHOW, "")):
                models, error = daemon._fallback_models("hermes", ["hermes"])
        self.assertEqual(error, "")
        self.assertEqual(models, ["deepseek/deepseek-chat", "deepseek/deepseek-reasoner"])

    def test_hermes_without_cache_reports_reason(self):
        """RD-13：连缓存都没有 → 空 + 真实原因（写进 models_error）。"""
        with patch.object(daemon, "HERMES_CACHE_FILE", "/nonexistent/provider_models_cache.json"):
            models, error = daemon._fallback_models("hermes", ["hermes"])
        self.assertEqual(models, [])
        self.assertIn("无模型缓存", error)

    def test_dsh_reads_own_composed_config(self):
        """RD-14：dsh 用**与执行模板同一 profile** 的 dump-config 读模型。"""
        captured = {}

        def fake_run(argv):
            captured["argv"] = argv
            return DSH_DUMP, ""

        with patch.object(daemon, "_run", side_effect=fake_run), \
             patch.object(daemon, "DSH_PROFILE", "headless"):
            models, error = daemon._fallback_models("dsh", ["node", "bin.js"])
        self.assertEqual(error, "")
        self.assertEqual(models, ["deepseek-official/deepseek-v4-flash"])
        self.assertEqual(captured["argv"], ["node", "bin.js", "--profile", "headless", "--dump-config"])

    def test_unknown_cli_reports_not_supported(self):
        """RD-15：没有已知模型来源的 CLI → 明确说「不支持」，不是静默空。"""
        models, error = daemon._fallback_models("claude", ["claude"])
        self.assertEqual(models, [])
        self.assertIn("claude", error)

    def test_fallback_only_used_when_list_models_fails(self):
        """RD-16：`--list-models` 成功时不得再走兜底（省一次子进程，也别覆盖真目录）。"""
        calls = []

        def fake_run(argv):
            calls.append(argv)
            return "provider/from-list-models\n", ""

        state = {}
        with patch.object(daemon, "_run", side_effect=fake_run), \
             patch.object(daemon, "_save_state", lambda _s: None), \
             patch.object(daemon, "resolve", return_value=(["fake-cli"], "path")):
            item = daemon.probe_one("hermes", state, refresh_models=True)
        self.assertEqual(item["models"], ["provider/from-list-models"])
        self.assertNotIn("models_error", item)
        # 只在第一次（--version）与 --list-models 上跑过，没有 config show / dump-config
        self.assertEqual(len(calls), 2, calls)


class TestExecutorReport(unittest.TestCase):
    def test_executor_credentials_use_identity_endpoint_without_logging_secret(self):
        import io
        from contextlib import redirect_stdout

        captured = {}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"registered":1,"machine_id":"credential-bound"}'

        def fake_open(request, timeout):
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["body"] = json.loads(request.data)
            return Response()

        output = io.StringIO()
        with patch.object(daemon.urllib.request, "urlopen", side_effect=fake_open), redirect_stdout(output):
            rc = daemon.report("http://agentflow", "", {"id": "spoof"}, [{"cli": "dsh"}], False,
                               executor_id="executor-1", executor_token="secret-one-time")

        self.assertEqual(rc, 0)
        self.assertEqual(captured["url"], "http://agentflow/api/executor/report")
        self.assertEqual(captured["headers"]["X-executor-id"], "executor-1")
        self.assertEqual(captured["headers"]["X-executor-token"], "secret-one-time")
        self.assertEqual(captured["body"], {"runtimes": [{"cli": "dsh", "capabilities": [
            "task_execute_v1", "local_directory_v1", "local_directory_worktree_v1"]}]})
        self.assertNotIn("secret-one-time", output.getvalue())


class TestPatRenewal(unittest.TestCase):
    def test_startup_without_pat_does_not_attempt_renewal(self):
        import sys

        renew = patch.object(daemon, "_renew_pat")
        patches = [
            patch.object(daemon, "_state", return_value={}),
            patch.object(daemon, "machine_identity", return_value={"id": "machine"}),
            patch.object(daemon, "collect", return_value=[]),
            patch.object(daemon, "fetch_runtime_profiles", return_value=[]),
            renew,
            patch.object(daemon, "report", return_value=0),
            patch.object(sys, "argv", ["runtime-daemon.py", "--once"]),
            patch.dict(os.environ, {
                "AF_PAT_TOKEN": "", "AF_DAEMON_TOKEN": "legacy-daemon-token",
            }, clear=False),
        ]
        active = []
        renew_mock = None
        try:
            for item in patches:
                active.append(item)
                started = item.start()
                if item is renew:
                    renew_mock = started
            self.assertEqual(daemon.main(), 0)
        finally:
            for item in reversed(active):
                item.stop()
        renew_mock.assert_not_called()

    def test_startup_renews_configured_pat_before_executor_report(self):
        import sys

        calls = []
        def fake_report(*_args, **_kwargs):
            calls.append(("report",))
            return 0

        patches = [
            patch.object(daemon, "_state", return_value={}),
            patch.object(daemon, "machine_identity", return_value={"id": "machine"}),
            patch.object(daemon, "collect", return_value=[]),
            patch.object(daemon, "fetch_runtime_profiles", return_value=[]),
            patch.object(daemon, "_renew_pat", create=True,
                         side_effect=lambda api, token: calls.append(("renew", api, token))),
            patch.object(daemon, "report", side_effect=fake_report),
            patch.object(sys, "argv", ["runtime-daemon.py", "--once"]),
            patch.dict(os.environ, {
                "AF_PAT_TOKEN": "user-pat-secret",
                "AF_EXECUTOR_ID": "executor-id",
                "AF_EXECUTOR_TOKEN": "executor-secret",
            }, clear=False),
        ]
        active = []
        try:
            for item in patches:
                active.append(item)
                item.start()
            self.assertEqual(daemon.main(), 0)
        finally:
            for item in reversed(active):
                item.stop()

        self.assertEqual(calls, [
            ("renew", "http://127.0.0.1:8000", "user-pat-secret"),
            ("report",),
        ])

    def test_dry_run_does_not_send_configured_pat(self):
        import sys

        renew = patch.object(daemon, "_renew_pat", create=True)
        patches = [
            patch.object(daemon, "_state", return_value={}),
            patch.object(daemon, "machine_identity", return_value={"id": "machine"}),
            patch.object(daemon, "collect", return_value=[]),
            patch.object(daemon, "fetch_runtime_profiles", return_value=[]),
            renew,
            patch.object(daemon, "report", return_value=0),
            patch.object(sys, "argv", ["runtime-daemon.py", "--dry-run"]),
            patch.dict(os.environ, {"AF_PAT_TOKEN": "user-pat-secret"}, clear=False),
        ]
        active = []
        renew_mock = None
        try:
            for item in patches:
                active.append(item)
                started = item.start()
                if item is renew:
                    renew_mock = started
            daemon.main()
        finally:
            for item in reversed(active):
                item.stop()

        renew_mock.assert_not_called()

    def test_pat_renewal_posts_only_to_current_token_endpoint_without_logging_secret(self):
        import io
        from contextlib import redirect_stdout

        captured = {}

        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return False
            def read(self):
                return b'{"expires_at":"2027-02-18T00:00:00Z","renewed":true}'

        def fake_open(request, timeout):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["authorization"] = request.get_header("Authorization")
            captured["body"] = json.loads(request.data)
            captured["timeout"] = timeout
            return Response()

        output = io.StringIO()
        with patch.object(daemon.urllib.request, "urlopen", side_effect=fake_open), \
                redirect_stdout(output):
            daemon._renew_pat("http://agentflow/", "user-pat-secret")

        self.assertEqual(captured["url"], "http://agentflow/api/auth/tokens/current/renew")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["authorization"], "Bearer user-pat-secret")
        self.assertEqual(captured["body"], {})
        self.assertEqual(captured["timeout"], 15)
        self.assertIn("已续期", output.getvalue())
        self.assertNotIn("user-pat-secret", output.getvalue())

    def test_pat_renewal_warns_on_401_and_retries_transient_failures(self):
        import io
        from contextlib import redirect_stdout

        unauthorized = daemon.urllib.error.HTTPError(
            "http://agentflow/api/auth/tokens/current/renew", 401, "unauthorized", {},
            io.BytesIO(b'{"detail":"user-pat-secret rejected"}'),
        )
        output = io.StringIO()
        with patch.object(daemon.urllib.request, "urlopen", side_effect=unauthorized), \
                redirect_stdout(output):
            daemon._renew_pat("http://agentflow", "user-pat-secret")
        self.assertIn("401", output.getvalue())
        self.assertIn("AF_PAT_TOKEN", output.getvalue())
        self.assertNotIn("user-pat-secret", output.getvalue())

        output = io.StringIO()
        with patch.object(daemon.urllib.request, "urlopen",
                          side_effect=daemon.urllib.error.URLError("offline")), \
                redirect_stdout(output):
            daemon._renew_pat("http://agentflow", "user-pat-secret")
        self.assertIn("稍后重试", output.getvalue())
        self.assertNotIn("user-pat-secret", output.getvalue())

    def test_periodic_pat_renewal_waits_three_days_between_requests(self):
        waits = []
        class StopAfterOneRenewal:
            def __init__(self):
                self.calls = 0
            def wait(self, timeout):
                waits.append(timeout)
                self.calls += 1
                return self.calls > 1

        stop = StopAfterOneRenewal()
        with patch.object(daemon, "_renew_pat", create=True) as renew:
            daemon._pat_renewal_loop("http://agentflow", "user-pat-secret", stop)

        self.assertEqual(renew.call_count, 1)
        self.assertEqual(waits, [259200, 259200])


class TestExecutorShutdown(unittest.TestCase):
    def test_sigterm_stops_active_scope_before_failed_completion_and_exit(self):
        import importlib.util
        import signal
        import sys
        from types import SimpleNamespace

        executor_path = os.path.join(ROOT, "scripts", "runtime_executor.py")
        executor_spec = importlib.util.spec_from_file_location("af_runtime_executor_shutdown", executor_path)
        executor = importlib.util.module_from_spec(executor_spec)
        executor_spec.loader.exec_module(executor)

        class FakePopen:
            returncode = None
            def poll(self):
                return None
            def wait(self, timeout=None):
                self.returncode = -15
                return self.returncode

        scope = executor.ScopedRuntimeProcess(
            FakePopen(), "fake-systemctl", "agentflow-runtime-fake.scope", {},
        )
        signal_handlers = {}
        shutdown_check = {"callback": None}
        lifecycle = []
        completion = []
        claim_calls = []
        file_operation_calls = []

        def fake_signal(signal_number, handler):
            if callable(handler):
                signal_handlers[signal_number] = handler
            return signal.SIG_DFL

        def protocol(_api, path, payload, _headers):
            if path.endswith("/events"):
                lifecycle.append(("event", payload["type"]))
                return {"event": {"sequence": payload["sequence"]}}
            if path.endswith("/heartbeat"):
                handler = signal_handlers.get(signal.SIGTERM)
                if handler is None:
                    raise KeyboardInterrupt("daemon did not install SIGTERM handler")
                handler(signal.SIGTERM, None)
                callback = shutdown_check["callback"]
                if callback is None or not callback():
                    raise KeyboardInterrupt("daemon did not pass shutdown state to executor")
                return {"cancel_requested": False}
            if path.endswith("/complete"):
                completion.append(payload)
                lifecycle.append(("complete", payload["status"]))
                return {"ok": True, "status": payload["status"]}
            return {"ok": True}

        claim = {
            "run_id": "daemon-shutdown-run", "run_token": "run-token", "fencing_token": 1,
            "agent": {"runtime": "codex"}, "prompt": "fake only", "task": {"id": 1},
        }

        def execute_one_claim(_api, _executor_id, _executor_token, *,
                              on_heartbeat=None, shutdown_requested=None, long_poll=False):
            claim_calls.append("claim")
            shutdown_check["callback"] = shutdown_requested
            with patch.object(executor, "build_cli_argv", return_value=["fake-codex"]), \
                    patch.object(executor, "_spawn_runtime_process", return_value=scope), \
                    patch.object(executor, "_stop_systemd_scope",
                                 side_effect=lambda *_args: lifecycle.append(("scope", "stopped"))), \
                    patch.object(executor, "HEARTBEAT_SECONDS", 0):
                options = {"env": {"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec"},
                           "protocol": protocol, "on_heartbeat": on_heartbeat}
                if shutdown_requested is not None:
                    options["shutdown_requested"] = shutdown_requested
                result = executor.execute_claim(
                    "http://isolated", _executor_id, _executor_token, claim, **options,
                )
            return bool(result)

        def execute_one_file_operation(*_args, **_kwargs):
            file_operation_calls.append(bool(_kwargs.get('shutdown_requested') and _kwargs['shutdown_requested']()))
            return False

        fake_runtime_executor = SimpleNamespace(
            execute_one_claim=execute_one_claim,
            execute_one_file_operation=execute_one_file_operation,
        )
        patches = [
            patch.object(daemon, "_state", return_value={}),
            patch.object(daemon, "machine_identity", return_value={"id": "machine"}),
            patch.object(daemon, "collect", return_value=[{"cli": "codex", "version": "fake"}]),
            patch.object(daemon, "fetch_runtime_profiles", return_value=[]),
            patch.object(daemon, "report", return_value=0),
            patch.object(daemon, "execute_model_discovery_requests", return_value=False),
            patch.object(daemon, "execute_local_skill_requests", return_value=False),
            patch.object(daemon, "_log"),
            patch.object(signal, "signal", side_effect=fake_signal),
            patch.object(sys, "argv", ["runtime-daemon.py"]),
            patch.dict(os.environ, {"AF_EXECUTOR_ID": "executor", "AF_EXECUTOR_TOKEN": "token", "AF_EXECUTOR_CONCURRENCY": "1"}),
            patch.dict(sys.modules, {"runtime_executor": fake_runtime_executor}),
        ]
        active = []
        try:
            for item in patches:
                active.append(item)
                item.start()
            result = daemon.main()
        finally:
            for item in reversed(active):
                item.stop()

        self.assertEqual(result, 0)
        self.assertTrue({signal.SIGTERM, signal.SIGINT}.issubset(signal_handlers))
        self.assertEqual(claim_calls, ["claim"], "shutdown must not trigger another claim")
        self.assertFalse(any(file_operation_calls), "shutdown must not start another queued operation")
        self.assertTrue(scope._scope_stopped)
        self.assertEqual(len(completion), 1)
        self.assertEqual(completion[0]["status"], "failed")
        self.assertIn("关闭", completion[0]["summary"])
        self.assertLess(lifecycle.index(("scope", "stopped")), lifecycle.index(("complete", "failed")))

    def test_sigterm_during_workspace_gc_skips_the_next_task_claim(self):
        import importlib.util
        import signal
        import sys
        from types import SimpleNamespace

        executor_path = os.path.join(ROOT, "scripts", "runtime_executor.py")
        executor_spec = importlib.util.spec_from_file_location("af_runtime_executor_preclaim", executor_path)
        executor = importlib.util.module_from_spec(executor_spec)
        executor_spec.loader.exec_module(executor)
        signal_handlers = {}
        api_calls = []
        gc_calls = []

        def fake_signal(signal_number, handler):
            if callable(handler):
                signal_handlers[signal_number] = handler
            return signal.SIG_DFL

        def protocol(_api, path, _payload, _headers):
            api_calls.append(path)
            return {"claim": None, "operation": None}

        def fake_gc(*_args, **_kwargs):
            gc_calls.append("gc")
            signal_handlers[signal.SIGTERM](signal.SIGTERM, None)
            return {"removed": 0, "errors": 0}

        def execute_one_claim(api, executor_id, executor_token, *,
                              on_heartbeat=None, shutdown_requested=None, long_poll=False):
            return executor.execute_one_claim(
                api, executor_id, executor_token, protocol=protocol,
                on_heartbeat=on_heartbeat, shutdown_requested=shutdown_requested,
            )

        def execute_one_file_operation(api, executor_id, executor_token, *,
                                       shutdown_requested=None):
            options = {} if shutdown_requested is None else {
                "shutdown_requested": shutdown_requested,
            }
            return executor.execute_one_file_operation(
                api, executor_id, executor_token, protocol=protocol, **options,
            )

        fake_runtime_executor = SimpleNamespace(
            execute_one_claim=execute_one_claim,
            execute_one_file_operation=execute_one_file_operation,
        )
        fake_workspace = SimpleNamespace(gc_stale_workspaces=fake_gc)
        patches = [
            patch.object(daemon, "_state", return_value={}),
            patch.object(daemon, "machine_identity", return_value={"id": "machine"}),
            patch.object(daemon, "collect", return_value=[{"cli": "codex", "version": "fake"}]),
            patch.object(daemon, "fetch_runtime_profiles", return_value=[]),
            patch.object(daemon, "report", return_value=0),
            patch.object(daemon, "execute_model_discovery_requests", return_value=False),
            patch.object(daemon, "execute_local_skill_requests", return_value=False),
            patch.object(daemon, "_log"),
            # GC is due at this simulated uptime on every host. Without this,
            # a fresh machine (< 6h uptime) skips fake_gc and the daemon loops.
            patch.object(daemon.time, "monotonic", return_value=6 * 60 * 60 + 1),
            patch.object(signal, "signal", side_effect=fake_signal),
            patch.object(sys, "argv", ["runtime-daemon.py"]),
            patch.dict(os.environ, {"AF_EXECUTOR_ID": "executor", "AF_EXECUTOR_TOKEN": "token", "AF_EXECUTOR_CONCURRENCY": "1"}),
            patch.dict(sys.modules, {
                "runtime_executor": fake_runtime_executor,
                "runtime_workspace": fake_workspace,
            }),
        ]
        active = []
        try:
            for item in patches:
                active.append(item)
                item.start()
            result = daemon.main()
        finally:
            for item in reversed(active):
                item.stop()

        self.assertEqual(result, 0)
        self.assertEqual(gc_calls, ["gc"])
        self.assertEqual(api_calls, [], "SIGTERM during housekeeping must prevent task/file-op claims")

    def test_sigterm_between_file_operation_check_and_helper_precheck_prevents_write(self):
        import importlib.util
        import signal
        import sys
        from types import SimpleNamespace

        executor_path = os.path.join(ROOT, "scripts", "runtime_executor.py")
        executor_spec = importlib.util.spec_from_file_location("af_runtime_executor_fileop", executor_path)
        executor = importlib.util.module_from_spec(executor_spec)
        executor_spec.loader.exec_module(executor)
        signal_handlers = {}
        api_calls = []
        writes = []

        def fake_signal(signal_number, handler):
            if callable(handler):
                signal_handlers[signal_number] = handler
            return signal.SIG_DFL

        def protocol(_api, path, _payload, _headers):
            api_calls.append(path)
            if path.endswith("/project-file-operations/claim"):
                return {"operation": {
                    "id": "file-op-1", "lease_token": "lease-1",
                    "local_path": "/not-used", "relative_path": "result.txt", "content": "x",
                }}
            return {"ok": True}

        def execute_one_file_operation(api, executor_id, executor_token, *,
                                       shutdown_requested=None):
            # The daemon already passed its flag check; deliver SIGTERM in the
            # narrow window before the executor helper checks/requests a claim.
            signal_handlers[signal.SIGTERM](signal.SIGTERM, None)
            options = {} if shutdown_requested is None else {
                "shutdown_requested": shutdown_requested,
            }
            return executor.execute_one_file_operation(
                api, executor_id, executor_token, protocol=protocol, **options,
            )

        fake_runtime_executor = SimpleNamespace(
            execute_one_claim=lambda *_args, **_kwargs: False,
            execute_one_file_operation=execute_one_file_operation,
        )
        fake_workspace = SimpleNamespace(
            gc_stale_workspaces=lambda *_args, **_kwargs: {"removed": 0, "errors": 0},
            create_file_in_local_directory=lambda *args: writes.append(args),
        )
        patches = [
            patch.object(daemon, "_state", return_value={}),
            patch.object(daemon, "machine_identity", return_value={"id": "machine"}),
            patch.object(daemon, "collect", return_value=[{"cli": "codex", "version": "fake"}]),
            patch.object(daemon, "fetch_runtime_profiles", return_value=[]),
            patch.object(daemon, "report", return_value=0),
            patch.object(daemon, "execute_model_discovery_requests", return_value=False),
            patch.object(daemon, "execute_local_skill_requests", return_value=False),
            patch.object(daemon, "_log"),
            patch.object(signal, "signal", side_effect=fake_signal),
            patch.object(sys, "argv", ["runtime-daemon.py"]),
            patch.dict(os.environ, {"AF_EXECUTOR_ID": "executor", "AF_EXECUTOR_TOKEN": "token", "AF_EXECUTOR_CONCURRENCY": "1"}),
            patch.dict(sys.modules, {
                "runtime_executor": fake_runtime_executor,
                "runtime_workspace": fake_workspace,
            }),
        ]
        active = []
        try:
            for item in patches:
                active.append(item)
                item.start()
            result = daemon.main()
        finally:
            for item in reversed(active):
                item.stop()

        self.assertEqual(result, 0)
        self.assertEqual(api_calls, [], "shutdown must be checked before claiming a file operation")
        self.assertEqual(writes, [])


if __name__ == "__main__":
    unittest.main()
