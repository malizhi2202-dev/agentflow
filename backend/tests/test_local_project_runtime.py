import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


class LocalProjectRuntimeTests(unittest.TestCase):
    def test_ui_review_is_specific_to_android(self):
        from services.local_project_runtime import android_target, execution_contract, ANDROID_UI_REVIEW
        for name in ('中文Android应用','安卓客户端','Android App'):
            self.assertTrue(android_target(SimpleNamespace(name=name, requirement_raw=None)))
        self.assertFalse(android_target(SimpleNamespace(name='报表', requirement_raw='web')))
        self.assertNotIn(ANDROID_UI_REVIEW, execution_contract(dict(
            python='python',project_id=1,backend_port=8201,frontend_port=4201)))
        self.assertIn(ANDROID_UI_REVIEW, execution_contract(dict(python='python', android_target=True)))
        for check in ('长滚动页','误触','键盘弹出','实际应用前台包名','确认或撤销','不得因此扩大修改权限'):
            self.assertIn(check, ANDROID_UI_REVIEW)

    def test_android_contract_does_not_require_web_hosting(self):
        from services.local_project_runtime import execution_contract
        text = execution_contract({'python': 'python', 'android_target': True})
        self.assertIn('模拟器', text)
        self.assertIn('在本轮实际执行新的验证', text)
        self.assertIn('已有安装包的黑盒验证属于测试阶段', text)
        self.assertIn('任务登记不能代替实际结果', text)
        self.assertIn('仅复核任务保持只读', text)
        self.assertNotIn('FastAPI', text)
        self.assertNotIn('action=start', text)

    def test_delivery_contract_owns_initial_account_preparation(self):
        from services.local_project_runtime import execution_contract
        text=execution_contract({'python':'python','project_id':9,'backend_port':8209,'frontend_port':4209})
        self.assertIn('初始化',text)
        self.assertIn('不得等待用户提供全新系统尚不存在的账号',text)
        self.assertIn('不要覆盖已有用户',text)

    def test_missing_health_routes_report_actionable_contract_error(self):
        import io
        import urllib.error
        from unittest.mock import MagicMock
        from services.local_project_runtime import probe
        response=MagicMock();response.__enter__.return_value.status=200
        missing=[urllib.error.HTTPError('http://127.0.0.1'+path,404,'Not Found',{},io.BytesIO())
            for path in ('/api/health','/health')]
        with patch('urllib.request.urlopen',side_effect=[response,*missing]):
            with self.assertRaisesRegex(ValueError,'/api/health.* /health'):
                probe({'frontend_port':4209,'backend_port':8209})

    def test_probe_accepts_health_route_after_api_health_404(self):
        import threading
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        from services.local_project_runtime import probe
        paths=[]
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                self.send_response(200 if self.path in ('/','/health') else 404)
                self.end_headers()
                self.wfile.write(b'{}')
            def log_message(self,*args): pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            result=probe({'frontend_port':server.server_port,'backend_port':server.server_port})
            self.assertEqual(result['health'],200)
            self.assertEqual(paths,['/','/api/health','/health'])
        finally:
            server.shutdown();server.server_close();thread.join(2)

    def test_browser_toolchain_discovers_installed_binary_without_user_profile_access(self):
        from services.local_project_runtime import browser_executable, execution_contract
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / 'Google/Chrome/Application/chrome.exe'
            binary.parent.mkdir(parents=True); binary.write_bytes(b'not-executed')
            with patch.dict(os.environ, {'ProgramFiles':directory, 'ProgramFiles(x86)':''}), \
                    patch('shutil.which', return_value=None):
                self.assertEqual(browser_executable(), str(binary))
            text = execution_contract({'python':'python','project_id':5,'backend_port':8205,
                'frontend_port':4205,'browser_executable':str(binary)})
            self.assertIn(str(binary), text)
            self.assertIn('独立临时', text)
            self.assertIn('现有', text)
            self.assertIn('660', text)
            self.assertIn('持续轮询', text)

    def test_budget_change_preserves_old_running_prompt_snapshots(self):
        from services.local_project_runtime import task_tool_budget
        self.assertEqual(task_tool_budget(SimpleNamespace(prompt_sources_json='[]')), (24, True))
        self.assertEqual(task_tool_budget(SimpleNamespace(prompt_sources_json='[{"source_type":"remote_prompt"}]')), (12, False))
        self.assertEqual(task_tool_budget(SimpleNamespace(prompt_sources_json='[{"source_type":"tool_budget","source_id":24}]')), (24, True))

    def test_task_tool_override_is_bounded_and_does_not_change_frozen_runs(self):
        from services.local_project_runtime import task_tool_budget
        with patch.dict(os.environ,{'AF_TASK_49_TOOL_BUDGET':'64'}):
            self.assertEqual(task_tool_budget(SimpleNamespace(work_item_id=49,prompt_sources_json='[]')),(64,True))
            self.assertEqual(task_tool_budget(SimpleNamespace(work_item_id=50,prompt_sources_json='[]')),(24,True))
            self.assertEqual(task_tool_budget(SimpleNamespace(work_item_id=49,prompt_sources_json='[{"source_type":"tool_budget","source_id":24}]')),(24,True))
        with patch.dict(os.environ,{'AF_TASK_49_TOOL_BUDGET':'999'}):
            with self.assertRaises(ValueError):
                task_tool_budget(SimpleNamespace(work_item_id=49,prompt_sources_json='[]'))

    def test_host_intents_persist_no_tokens_or_commands(self):
        from services import local_project_runtime as runtime
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                'AF_LOCAL_PROJECT_ROOT': directory, 'AF_LOCAL_PROJECT_EXECUTOR_ID': 'executor'}), \
                patch.object(runtime, '_intent_file', return_value=Path(directory) / 'intents.json'):
            runtime.remember_intent(5, 'backend.main:app')
            self.assertEqual(runtime.load_intents(), {'5': 'backend.main:app'})
            runtime.remember_intent(5, None)
            self.assertEqual(runtime.load_intents(), {})

    def test_contract_requires_agents_to_prepare_and_repair_their_own_artifacts(self):
        from services.local_project_runtime import execution_contract
        text = execution_contract({'python': 'C:/runtime/python.exe', 'backend_port': 8210,
                                   'frontend_port': 4210, 'project_id': 5})
        for word in ('TASK', '自行', 'project_runtime', 'inference', '禁止', '8210'):
            self.assertIn(word, text)

    def test_hosting_contract_does_not_add_question_answering_to_unrelated_goals(self):
        from services.local_project_runtime import execution_contract
        text=execution_contract({'python':'python','backend_port':8209,'frontend_port':4209,'project_id':9})
        self.assertIn('仅当项目原始需求包含',text)
        self.assertNotIn('再使用上述Python从终端向本项目/api/ask提交真实问题',text)
        self.assertNotIn('auto表示用户已授权自动执行',text)

    def test_module_cannot_escape_project_or_execute_inline_code(self):
        from services.local_project_runtime import validate_module
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'backend').mkdir()
            (root / 'backend/main.py').write_text('')
            self.assertEqual(validate_module(root, 'backend.main:app'), 'backend.main:app')
            for module in ('../outside:app', '-c', 'os:system', 'backend.main:app;whoami'):
                with self.subTest(module=module), self.assertRaises(ValueError):
                    validate_module(root, module)

    def test_inference_credentials_are_project_scoped_and_never_in_tool_status(self):
        from services import local_project_runtime as runtime
        runtime._hosts.clear()
        runtime._hosts[5] = {'token': 'private-token', 'project_id': 5, 'services': {}}
        try:
            self.assertTrue(runtime.inference_authorized(5, 'private-token'))
            self.assertFalse(runtime.inference_authorized(6, 'private-token'))
            self.assertFalse(runtime.inference_authorized(5, 'wrong'))
            self.assertNotIn('private-token', str(runtime.public_status(5)))
        finally:
            runtime._hosts.clear()

    def test_catalog_exposes_only_explicit_workspace_opt_in_and_bounded_runtime(self):
        from services.agent_chat_tools import capabilities
        with patch('services.agent_chat_tools.has_permission', return_value=True):
            tools = {row['name']: row for row in capabilities({'id': 'alice'})}
        self.assertIn('local_workspace', tools['create_project']['parameters']['properties'])
        self.assertIn('project_runtime', tools)
        self.assertNotIn('command', tools['project_runtime']['parameters']['properties'])

    def test_hosting_rejects_other_owner_and_paths_outside_configured_root(self):
        from unittest.mock import MagicMock
        from services.local_project_runtime import project_info
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                'AF_LOCAL_PROJECT_ROOT': directory, 'AF_LOCAL_PROJECT_EXECUTOR_ID': 'executor-1'}):
            db = MagicMock()
            db.get.return_value = SimpleNamespace(owner_id='alice', workspace_id=3)
            with self.assertRaises(ValueError):
                project_info(db, {'id': 'bob', 'workspace_id': 3}, 5)
            db.query.return_value.filter_by.return_value.first.return_value = SimpleNamespace(url=str(Path(directory).parent))
            with self.assertRaises(ValueError):
                project_info(db, {'id': 'alice', 'workspace_id': 3}, 5)

    def test_inference_route_rejects_wrong_token_without_a_model_call(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routes.local_project_runtime_api import router
        from services import local_project_runtime as runtime
        app = FastAPI(); app.include_router(router)
        runtime._hosts[88] = {'token': 'only-project-88', 'services': {}}
        try:
            from services.observability import TraceContext
            with TestClient(app) as client, patch('services.cli_provider.CliProvider.chat', return_value=('real fixture', {})) as chat, \
                    patch('services.observability.observe_call',side_effect=lambda factory,*,call,**kwargs:call()), \
                    patch('routes.local_project_runtime_api._project_context',return_value=TraceContext(trace_id='8'*32,owner_id='alice',workspace_id=1,project_id=88)):
                self.assertEqual(client.post('/api/local-project-inference/88', json={'prompt': 'q'}).status_code, 404)
                self.assertEqual(client.post('/api/local-project-inference/89', json={'prompt': 'q'}, headers={'Authorization': 'Bearer only-project-88'}).status_code, 404)
                chat.assert_not_called()
                response = client.post('/api/local-project-inference/88', json={'prompt': 'q'}, headers={'Authorization': 'Bearer only-project-88'})
                self.assertEqual(response.json(), {'answer': 'real fixture'})
                chat.assert_called_once()
        finally:
            runtime._hosts.pop(88, None)

    def test_host_lifetime_is_separate_and_only_project_inference_token_is_injected(self):
        from unittest.mock import MagicMock
        from services import local_project_runtime as runtime
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for file in ('backend/main.py', 'node_modules/vite/bin/vite.js', 'dist/index.html'):
                path = root / file; path.parent.mkdir(parents=True, exist_ok=True); path.write_text('')
            processes = []
            def spawn(argv, cwd, env, log):
                self.assertEqual(cwd, directory)
                self.assertNotIn('AF_EXECUTOR_TOKEN', env)
                self.assertNotIn('DATABASE_URL', env)
                self.assertNotIn('CODEX_APP_TOOLS_PIPE_PATH', env)
                self.assertTrue(runtime.inference_authorized(77, env['AF_PROJECT_INFERENCE_TOKEN']))
                process = MagicMock(); process.poll.return_value = None; process.pid = 123
                processes.append(process)
                return process
            try:
                with patch.dict(os.environ, {'AF_EXECUTOR_TOKEN': 'executor-secret', 'DATABASE_URL': 'db-secret',
                                            'CODEX_APP_TOOLS_PIPE_PATH': 'desktop-pipe'}), \
                        patch.object(runtime, '_spawn', side_effect=spawn):
                    result = runtime.start({'directory': directory, 'python': 'python', 'project_id': 77,
                        'backend_port': 8277, 'frontend_port': 4277, 'inference_url': 'http://127.0.0.1:8000/api/local-project-inference/77'}, 'backend.main:app')
                self.assertEqual(len(processes), 2)
                self.assertTrue(result['services']['backend']['running'])
                self.assertEqual(result['frontend_url'],'http://localhost:4277')
                self.assertEqual(result['backend_url'],'http://localhost:8277')
                for process in processes: process.stop_scope.assert_not_called()
                runtime.stop(77)
                for process in processes: process.stop_scope.assert_called_once()
            finally:
                runtime.stop(77)

    def test_host_supports_frontend_subdirectory_without_rewriting_application(self):
        from unittest.mock import MagicMock
        from services import local_project_runtime as runtime
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for file in ('backend/main.py', 'frontend/node_modules/vite/bin/vite.js', 'frontend/dist/index.html'):
                path = root / file; path.parent.mkdir(parents=True, exist_ok=True); path.write_text('')
            process = MagicMock(); process.poll.return_value = None; process.pid = 123
            try:
                with patch.object(runtime, '_spawn', return_value=process) as spawn:
                    runtime.start({'directory': directory, 'python': 'python', 'project_id': 78,
                        'backend_port': 8278, 'frontend_port': 4278, 'inference_url': 'http://127.0.0.1:8000/api/local-project-inference/78'}, 'backend.main:app')
                self.assertEqual(spawn.call_args_list[1].args[1], str(root / 'frontend'))
            finally:
                runtime.stop(78)
