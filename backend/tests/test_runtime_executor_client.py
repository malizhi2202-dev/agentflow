"""Protocol framing and CLI command construction for the local task executor."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "runtime_executor.py"
SPEC = importlib.util.spec_from_file_location("af_runtime_executor", SCRIPT)
executor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(executor)


def _write_detached_codex(binary: Path, child_pid_file: Path, *, keep_leader: bool,
                          exit_code: int = 0) -> None:
    binary.write_text(
        f"#!{sys.executable}\n"
        "import json, os, signal, sys, time\n"
        f"child_pid_file = {str(child_pid_file)!r}\n"
        "pid = os.fork()\n"
        "if pid == 0:\n"
        "    os.setsid()\n"
        "    signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "    with open(child_pid_file, 'w', encoding='ascii') as handle:\n"
        "        handle.write(str(os.getpid()))\n"
        "    while True:\n"
        "        time.sleep(1)\n"
        "deadline = time.monotonic() + 3\n"
        "while not os.path.exists(child_pid_file) and time.monotonic() < deadline:\n"
        "    time.sleep(0.01)\n"
        "if not os.path.exists(child_pid_file):\n"
        "    raise RuntimeError('detached child did not publish its pid')\n"
        + ("while True: time.sleep(1)\n" if keep_leader else "")
        + (f"raise SystemExit({exit_code})\n" if exit_code else
           "print(json.dumps({'type': 'item.completed', 'item': {\n"
           "    'type': 'agent_message', 'text': 'local detached-process probe complete'\n"
           "}}), flush=True)\n"),
        encoding="utf-8",
    )
    binary.chmod(0o700)


def _detached_child_pid(pid_file: Path) -> int:
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if pid_file.exists():
            return int(pid_file.read_text(encoding="ascii"))
        time.sleep(0.01)
    raise AssertionError("fake Codex CLI did not start its detached child")


def _proc_state(pid: int) -> str | None:
    try:
        return Path(f"/proc/{pid}/stat").read_text(encoding="ascii").split()[2]
    except FileNotFoundError:
        return None


def _assert_process_stopped(test: unittest.TestCase, pid: int) -> None:
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if _proc_state(pid) in (None, "Z"):
            return
        time.sleep(0.02)
    test.fail(f"setsid descendant {pid} survived runtime cleanup")


def _cleanup_detached_child(test: unittest.TestCase, pid_file: Path) -> None:
    if not pid_file.exists():
        return
    try:
        pid = int(pid_file.read_text(encoding="ascii"))
        os.kill(pid, signal.SIGKILL)
    except (FileNotFoundError, ProcessLookupError, ValueError):
        return
    _assert_process_stopped(test, pid)


class FakeTaskWorkspaceLock:
    def __init__(self, *_args, **_kwargs):
        pass

    def try_acquire(self):
        return True

    def release(self):
        pass

    def inherited_fds(self):
        return ()

    def touch_manifest(self):
        pass


class FakeTaskWorkspaceLockGroup(FakeTaskWorkspaceLock):
    def __init__(self, *_args, resource_ids, **_kwargs):
        self.resource_ids = tuple(resource_ids)


class RuntimeExecutorClientTests(unittest.TestCase):
    def setUp(self):
        if os.name != 'nt':
            return
        # Windows does not interpret test shebangs. Keep the real Job and pipes.
        spawn = executor._spawn_runtime_process

        def launch(argv, options, **kwargs):
            path = Path(argv[0])
            if path.is_file() and path.suffix.lower() != '.exe':
                with path.open('rb') as stream:
                    if stream.readline(256).startswith(b'#!/usr/bin/env python3'):
                        argv = [sys.executable, *argv]
            if argv[0] == sys.executable:
                options = dict(options, env={**options['env'], 'PYTHONIOENCODING':'utf-8'})
            return spawn(argv, options, **kwargs)

        launcher = patch.object(executor, '_spawn_runtime_process', launch)
        launcher.start()
        self.addCleanup(launcher.stop)

    def test_sharing_violation_retries_only_cleanup(self):
        error = PermissionError('directory in use')
        error.winerror = 32
        with patch.object(executor.tempfile, 'TemporaryDirectory') as factory:
            directory = factory.return_value
            directory.cleanup.side_effect = [error, None]
            with executor._run_directory() as cwd:
                self.assertEqual(cwd, directory.name)
            factory.assert_called_once()
            self.assertEqual(directory.cleanup.call_count, 2)

    def test_unverified_tool_gap_excludes_evidence_and_permission_denial(self):
        report = dict(state='partial', reason='当前没有可用的终端或文件工具', evidence='')
        def gap(**updates):
            return executor.unverified_tool_gap('说明\nAF_RESULT ' + json.dumps({**report,**updates}))
        self.assertTrue(gap())
        self.assertFalse(gap(evidence='actual error'))
        self.assertFalse(gap(access={'operation':'read'}))
        self.assertFalse(gap(reason='终端权限被拒绝，无法访问'))
        self.assertFalse(gap(reason='未能完成验收'))
        self.assertFalse(gap(state='blocked'))
        self.assertFalse(executor.unverified_tool_gap('AF_RESULT {'))

    def test_windows_npm_launcher_resolves_native_codex(self):
        with tempfile.TemporaryDirectory() as temp:
            shim = Path(temp) / "codex.CMD"
            native = (Path(temp) / "node_modules/@openai/codex/node_modules/@openai"
                      / "codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe")
            with patch.object(shutil, "which", return_value=str(shim)), patch("platform.machine", return_value="AMD64"):
                self.assertEqual(executor._windows_codex_binary(temp), "codex")
                native.parent.mkdir(parents=True)
                native.touch()
                self.assertEqual(executor._windows_codex_binary(temp), str(native))

    def test_codex_protocol_rejects_oversized_complete_frame_before_decoding(self):
        app=executor.CodexAppServer.__new__(executor.CodexAppServer)
        app._buffer=b'x'*8000001+b'\n'
        with self.assertRaisesRegex(RuntimeError,'protocol frame'):
            app._read_message(1)

    def test_protocol_drains_final_frame_after_process_exit(self):
        import subprocess
        app = executor.CodexAppServer.__new__(executor.CodexAppServer)
        app._buffer = b''
        with subprocess.Popen([sys.executable, '-c', 'print(\'{"id":42}\')'],
                              stdout=subprocess.PIPE) as app.proc:
            self.assertEqual(app.proc.wait(timeout=10), 0)
            self.assertEqual(app._read_message(2), {'id': 42})
            with self.assertRaises(RuntimeError):
                app._read_message(2)

    def test_codex_protocol_metadata_can_exceed_user_output_limit(self):
        import subprocess
        app=executor.CodexAppServer.__new__(executor.CodexAppServer)
        app._buffer=b''
        app.proc=subprocess.Popen([sys.executable,'-u','-c',
            "import json; print(json.dumps({'id':1,'result':{'metadata':'x'*1500000}})); print(json.dumps({'id':2}))"],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        try:
            self.assertEqual(len(app._read_message(10)['result']['metadata']),1500000)
            self.assertEqual(app._read_message(10)['id'],2)
            self.assertEqual(executor.MAX_OUTPUT_BYTES,1000000)
        finally:
            if app.proc.poll() is None:app.proc.terminate()
            app.proc.wait(timeout=5)
            app.proc.stdout.close()

    def test_checkpoint_context_epoch_starts_fresh_without_erasing_previous_thread(self):
        with tempfile.TemporaryDirectory() as directory:
            env={'AF_RUNTIME_CODEX_SESSION_ROOT':directory}
            base={'task':{'id':1},'caller':{'id':'alice'},'agent':{'id':7}}
            old={**base,'run_id':'first','context_epoch':'first'}
            new={**base,'run_id':'next','context_epoch':'next'}
            first=executor.codex_session_path(old,env,'executor')
            executor.save_codex_thread(first,'old-thread',usage_total={'input_tokens':10,'output_tokens':1})
            second=executor.codex_session_path(new,env,'executor')
            self.assertNotEqual(first,second)
            self.assertEqual(executor.load_codex_thread(first),'old-thread')
            self.assertIsNone(executor.load_codex_thread(second))
            self.assertEqual(executor.codex_session_path({**base,'run_id':'a'},env,'executor'),
                             executor.codex_session_path({**base,'run_id':'b'},env,'executor'))

    def test_resumed_codex_thread_requires_counter_checkpoint_for_exact_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'thread.json'
            executor.save_codex_thread(path, 'thread-id', 'tools')
            self.assertIsNone(executor.load_codex_thread(path, 'tools', require_usage_checkpoint=True))
            totals = {'input_tokens':100, 'output_tokens':15, 'cache_read_tokens':40}
            executor.save_codex_thread(path, 'thread-id', 'tools', usage_total=totals)
            self.assertEqual(executor.load_codex_thread(path, 'tools', require_usage_checkpoint=True), 'thread-id')
            self.assertEqual(executor.load_codex_usage(path, 'tools'), totals)
            self.assertIsNone(executor.load_codex_usage(path, 'changed-tools'))
    def test_checkpoint_only_uses_explicit_final_answer_from_current_turn(self):
        app = executor.CodexAppServer.__new__(executor.CodexAppServer)
        app.thread_id, app.cwd, app.thinking_level, app.service_tier = "thread", ".", "", ""
        app.request = lambda *args: {"turn": {"id": "current"}}
        for turn, expected in (("current", "结果"), ("other", "进度结果")):
            app._notifications = [
                {"method": "item/agentMessage/delta", "params": {"delta": "进度"}},
                {"method": "item/agentMessage/delta", "params": {"delta": "结果"}},
                {"method": "item/completed", "params": {"turnId": turn, "item": {
                    "type": "agentMessage", "phase": "final_answer", "text": "结果"}}},
                {"method": "turn/completed", "params": {"turn": {"id": "current", "status": "completed"}}},
            ]
            self.assertEqual(app.run_turn("goal", lambda text: None, lambda: False)[0], expected)

    def test_codex_turn_usage_uses_cumulative_total_deltas_not_last_response(self):
        app = executor.CodexAppServer.__new__(executor.CodexAppServer)
        app.thread_id, app.cwd, app.thinking_level, app.service_tier = 'usage-thread', '.', '', ''
        app._notifications = []
        app.request = lambda *args: {'turn': {'id': 'usage-turn'}}
        def execute(total, last):
            data = {'last': last}
            if total is not None:
                data['total'] = total
            messages = [
                {'method': 'thread/tokenUsage/updated', 'params': {'tokenUsage': data}},
                {'method': 'turn/completed', 'params': {'turn': {'id': 'usage-turn', 'status': 'completed'}}},
            ]
            app._read_message = lambda timeout: messages.pop(0)
            return app.run_turn('goal', lambda text: None, lambda: False)[2]
        self.assertEqual(execute({'inputTokens':100, 'outputTokens':15, 'cachedInputTokens':40}, {'inputTokens':10}),
                         {'input_tokens':100, 'output_tokens':15, 'cache_read_tokens':40})
        self.assertEqual(execute({'inputTokens':150, 'outputTokens':25, 'cachedInputTokens':60}, {'inputTokens':5}),
                         {'input_tokens':50, 'output_tokens':10, 'cache_read_tokens':20})
        self.assertEqual(execute(None, {'inputTokens':9, 'outputTokens':1}), {})
        self.assertEqual(execute({'inputTokens':190, 'outputTokens':30}, {}), {})

    def test_codex_startup_rpc_keeps_lease_tick_running(self):
        import io
        from types import SimpleNamespace
        app = executor.CodexAppServer.__new__(executor.CodexAppServer)
        app._next_id = 0
        app._notifications = []
        app.proc = SimpleNamespace(stdin=io.BytesIO())
        ticks = []
        app._on_tick = lambda: ticks.append(True) and False
        with patch.object(app, '_read_message', side_effect=[None, {'id':1,'result':{}}]) as read:
            self.assertEqual(app.request('initialize', {}), {})
        self.assertEqual(len(ticks), 2)
        self.assertTrue(all(call.args[0] <= 0.5 for call in read.call_args_list))

    def test_output_cap_interrupts_before_provider_usage(self):
        import io
        from services.runtime_budget_adapter import contract
        app = executor.CodexAppServer.__new__(executor.CodexAppServer)
        app.thread_id, app.cwd, app.thinking_level, app.service_tier = 'th', '.', '', ''
        app._next_id, app._notifications = 0, []
        app.proc = SimpleNamespace(stdin=io.BytesIO())
        app.request = lambda *args: {'turn': {'id':'round'}}
        app.loop_guard = contract().RunGuard({'output_tokens': 2})
        messages = [
            {'method':'item/agentMessage/delta','params':{'delta':'你'}},
            {'method':'item/agentMessage/delta','params':{'delta':'好'}},
            {'method':'thread/tokenUsage/updated','params':{'tokenUsage':{'total':{'inputTokens':11,'outputTokens':5}}}},
            {'method':'turn/completed','params':{'turn':{'id':'round','status':'interrupted'}}}]
        def read(timeout):
            if len(messages) == 2:
                self.assertEqual(json.loads(app.proc.stdin.getvalue())['method'],'turn/interrupt')
            return messages.pop(0)
        app._read_message = read
        with patch.object(contract(), 'visible_tokens', side_effect=len):
            _, status, usage = app.run_turn('goal',lambda text:None,lambda:False)
        self.assertEqual(status, 'interrupted')
        self.assertTrue(app.budget_paused)
        self.assertEqual(usage, {'input_tokens':11,'output_tokens':5})
        self.assertEqual(app.proc.stdin.getvalue().count(b'turn/interrupt'), 1)

    def test_budget_steers_only_supported_entry_and_preserves_real_usage(self):
        import io
        from types import SimpleNamespace
        app=executor.CodexAppServer.__new__(executor.CodexAppServer)
        app.thread_id,app.cwd,app.thinking_level,app.service_tier='budget-thread','.', '', ''
        app._next_id=0;app._notifications=[]
        app.proc=SimpleNamespace(stdin=io.BytesIO())
        app.budget_capabilities=['steer_rpc']
        app.request=lambda *args:{'turn':{'id':'budget-turn'}}
        def report(usage):
            app.budget_policy={'action':'checkpoint'}
        app.on_usage=report
        messages=[{'method':'thread/tokenUsage/updated','params':{'tokenUsage':{'total':{'inputTokens':80,'outputTokens':10}}}},
            {'method':'turn/completed','params':{'turn':{'id':'budget-turn','status':'completed'}}}]
        app._read_message=lambda timeout:messages.pop(0)
        _,status,usage=app.run_turn('goal',lambda text:None,lambda:False)
        self.assertEqual(status,'completed')
        self.assertEqual(usage,{'input_tokens':80,'output_tokens':10})
        sent=json.loads(app.proc.stdin.getvalue().decode().splitlines()[0])
        self.assertEqual(sent['method'],'turn/steer')
        self.assertEqual(sent['params']['expectedTurnId'],'budget-turn')
        self.assertTrue(app.budget_paused)

    def test_only_missing_process_before_start_returns_zero_usage(self):
        def protocol(_api, path, payload, _headers):
            return payload if path.endswith("/complete") else {"ok": True}
        for target, expected in (("_spawn_runtime_process", {"input_tokens": 0, "output_tokens": 0}),
                                 ("CodexAppServer", None)):
            with self.subTest(target=target), patch.object(executor, target, side_effect=FileNotFoundError()):
                result = executor.execute_claim(
                    "http://isolated", "exec-1", "secret", {
                        "run_id": "missing-bin", "run_token": "token", "fencing_token": 1,
                        "agent": {"runtime": "codex"}, "prompt": "test", "task": {"id": 1},
                    }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "app-server"}, protocol=protocol)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result.get("usage"), expected)

    def test_app_server_preserves_profile_wrapper_and_budget_argv(self):
        import io
        from types import SimpleNamespace
        process=SimpleNamespace(stdin=io.BytesIO())
        with patch.object(executor,'_spawn_runtime_process',return_value=process) as spawn, \
                patch.object(executor.CodexAppServer,'request',side_effect=[{}, {'thread':{'id':'profile-thread'}}]):
            executor.CodexAppServer('python','.',{},launch_prefix=['python','company-codex.py'],
                budget_options=['--config','model_auto_compact_token_limit=45000'])
        self.assertEqual(spawn.call_args.args[0],['python','company-codex.py','--config','model_auto_compact_token_limit=45000','app-server'])

    def _fake_scoped_process(self):
        class FakePopen:
            def __init__(self):
                self.returncode = None
                self.wait_calls = 0

            def poll(self):
                return None

            def wait(self, timeout=None):
                self.wait_calls += 1
                self.returncode = -15
                return self.returncode

        child = FakePopen()
        return executor.ScopedRuntimeProcess(child, "fake-systemctl", "fake.scope", {}), child

    def test_codex_exec_keyboard_interrupt_stops_active_scope(self):
        scope, child = self._fake_scoped_process()

        def protocol(_api, path, payload, _headers):
            if path.endswith("/heartbeat"):
                raise KeyboardInterrupt("simulated interrupt")
            return {"event": {"sequence": payload.get("sequence", 1)}}

        with patch.object(executor, "build_cli_argv", return_value=["fake-codex"]), \
                patch.object(executor, "_spawn_runtime_process", return_value=scope), \
                patch.object(executor, "_stop_systemd_scope") as stop_scope, \
                patch.object(executor, "HEARTBEAT_SECONDS", 0):
            with self.assertRaises(KeyboardInterrupt):
                executor.execute_claim(
                    "http://isolated", "exec-1", "secret", {
                        "run_id": "keyboard-interrupt-run", "run_token": "token",
                        "fencing_token": 1, "agent": {"runtime": "codex"},
                        "prompt": "fake only", "task": {"id": 1},
                    }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec"}, protocol=protocol,
                )

        self.assertTrue(scope._scope_stopped)
        stop_scope.assert_called_once_with("fake-systemctl", "fake.scope", {})
        self.assertEqual(child.wait_calls, 1)

    def test_shutdown_stops_scope_before_complete_api_failure(self):
        scope, child = self._fake_scoped_process()
        shutdown = {"requested": False}

        def protocol(_api, path, payload, _headers):
            if path.endswith("/heartbeat"):
                shutdown["requested"] = True
                return {"cancel_requested": False}
            if path.endswith("/complete"):
                self.assertTrue(scope._scope_stopped)
                raise executor.ExecutorProtocolError("simulated completion write failure")
            return {"event": {"sequence": payload.get("sequence", 1)}}

        with patch.object(executor, "build_cli_argv", return_value=["fake-codex"]), \
                patch.object(executor, "_spawn_runtime_process", return_value=scope), \
                patch.object(executor, "_stop_systemd_scope") as stop_scope, \
                patch.object(executor, "HEARTBEAT_SECONDS", 0):
            with self.assertRaisesRegex(executor.ExecutorProtocolError, "completion write failure"):
                executor.execute_claim(
                    "http://isolated", "exec-1", "secret", {
                        "run_id": "shutdown-before-complete", "run_token": "token",
                        "fencing_token": 1, "agent": {"runtime": "codex"},
                        "prompt": "fake only", "task": {"id": 1},
                    }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec"},
                    protocol=protocol, shutdown_requested=lambda: shutdown["requested"],
                )

        self.assertTrue(scope._scope_stopped)
        stop_scope.assert_called_once_with("fake-systemctl", "fake.scope", {})
        self.assertGreaterEqual(child.wait_calls, 1)

    def test_dsh_tool_process_scope_stops_on_keyboard_interrupt(self):
        scope, child = self._fake_scoped_process()
        with tempfile.TemporaryDirectory() as cwd, \
                patch.object(executor, "build_cli_argv", return_value=["fake-dsh"]), \
                patch.object(executor, "_spawn_runtime_process", return_value=scope), \
                patch.object(executor, "_stop_systemd_scope") as stop_scope, \
                patch.object(executor, "HEARTBEAT_SECONDS", 1000), \
                patch.object(executor.time, "sleep", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                executor.run_dsh_tool_rounds(
                    "http://isolated", "/runs/fake", {}, lambda *_args: {},
                    "fake only", cwd, {}, object(),
                )

        self.assertTrue(scope._scope_stopped)
        stop_scope.assert_called_once_with("fake-systemctl", "fake.scope", {})
        self.assertEqual(child.wait_calls, 1)

    @unittest.skipUnless(sys.platform == 'linux', 'requires Linux systemd isolation')
    def test_scope_launch_keyboard_interrupt_stops_scope_before_propagating(self):
        def interrupted_popen(*_args, **_kwargs):
            raise KeyboardInterrupt("interrupted while attaching the runtime scope")

        with patch.object(executor, "_systemd_user_scope_backend",
                          return_value=("fake-systemd-run", "fake-systemctl", {})), \
                patch.object(executor, "_stop_systemd_scope") as stop_scope:
            with self.assertRaises(KeyboardInterrupt):
                executor._spawn_runtime_process(
                    ["fake-cli"], {"env": {}, "pass_fds": ()}, popen=interrupted_popen,
                )

        stop_scope.assert_called_once()

    def test_dsh_tool_process_scope_stops_on_ordinary_exception(self):
        scope, child = self._fake_scoped_process()
        with tempfile.TemporaryDirectory() as cwd, \
                patch.object(executor, "build_cli_argv", return_value=["fake-dsh"]), \
                patch.object(executor, "_spawn_runtime_process", return_value=scope), \
                patch.object(executor, "_stop_systemd_scope") as stop_scope, \
                patch.object(executor, "HEARTBEAT_SECONDS", 1000), \
                patch.object(executor.time, "sleep", side_effect=RuntimeError("loop failed")):
            with self.assertRaisesRegex(RuntimeError, "loop failed"):
                executor.run_dsh_tool_rounds(
                    "http://isolated", "/runs/fake", {}, lambda *_args: {},
                    "fake only", cwd, {}, object(),
                )

        self.assertTrue(scope._scope_stopped)
        stop_scope.assert_called_once_with("fake-systemctl", "fake.scope", {})
        self.assertEqual(child.wait_calls, 1)

    def test_dsh_tool_cancel_stops_local_scope(self):
        scope, child = self._fake_scoped_process()

        def protocol(_api, path, _payload, _headers):
            if path.endswith("/heartbeat"):
                return {"cancel_requested": True}
            return {"ok": True}

        with tempfile.TemporaryDirectory() as cwd, \
                patch.object(executor, "build_cli_argv", return_value=["fake-dsh"]), \
                patch.object(executor, "_spawn_runtime_process", return_value=scope), \
                patch.object(executor, "_stop_systemd_scope") as stop_scope, \
                patch.object(executor, "HEARTBEAT_SECONDS", 0):
            result = executor.run_dsh_tool_rounds(
                "http://isolated", "/runs/fake", {}, protocol,
                "fake only", cwd, {}, object(),
            )

        self.assertEqual(result, ("", "", True, {}))
        self.assertTrue(scope._scope_stopped)
        stop_scope.assert_called_once_with("fake-systemctl", "fake.scope", {})
        self.assertGreaterEqual(child.wait_calls, 1)

    def test_execute_one_claim_skips_claim_when_shutdown_is_already_requested(self):
        calls = []

        def protocol(*args, **kwargs):
            calls.append((args, kwargs))
            return {"claim": None}

        result = executor.execute_one_claim(
            "http://isolated", "exec-1", "secret", protocol=protocol,
            shutdown_requested=lambda: True,
        )

        self.assertFalse(result)
        self.assertEqual(calls, [])

    def test_execute_one_claim_signal_after_start_boundary_finalizes_inflight_claim(self):
        shutdown = {"requested": False}
        calls = []
        real_begin = executor._begin_shutdown_sensitive_operation

        def begin_then_signal(shutdown_requested):
            allowed = real_begin(shutdown_requested)
            if allowed and not shutdown["requested"]:
                shutdown["requested"] = True
            return allowed

        claim = {
            "run_id": "claim-started-before-shutdown", "run_token": "token",
            "fencing_token": 1, "agent": {"runtime": "codex"},
            "prompt": "fake only", "task": {"id": 1},
        }

        def protocol(_api, path, payload, _headers):
            calls.append((path, payload))
            if path.endswith("/claim"):
                return {"claim": claim}
            if path.endswith("/events"):
                return {"event": {"sequence": payload["sequence"]}}
            if path.endswith("/complete"):
                return {"ok": True, "status": payload["status"]}
            return {"ok": True}

        with patch.object(executor, "_begin_shutdown_sensitive_operation",
                          side_effect=begin_then_signal):
            result = executor.execute_one_claim(
                "http://isolated", "exec-1", "secret", protocol=protocol,
                shutdown_requested=lambda: shutdown["requested"],
            )

        self.assertTrue(result)
        claim_index = next(i for i, (path, _payload) in enumerate(calls) if path.endswith("/claim"))
        complete_index = next(i for i, (path, _payload) in enumerate(calls) if path.endswith("/complete"))
        self.assertLess(claim_index, complete_index)
        self.assertEqual(calls[complete_index][1]["status"], "failed")
        self.assertIn("关闭", calls[complete_index][1]["summary"])

    def test_execute_one_file_operation_skips_claim_and_write_when_shutdown_is_set(self):
        calls = []
        writes = []

        def protocol(*args, **kwargs):
            calls.append((args, kwargs))
            return {"operation": None}

        fake_workspace = SimpleNamespace(
            LocalDirectoryLock=FakeTaskWorkspaceLock,
            create_file_in_local_directory=lambda *args: writes.append(args),
        )
        with patch.dict(sys.modules, {"runtime_workspace": fake_workspace}):
            result = executor.execute_one_file_operation(
                "http://isolated", "exec-1", "secret", protocol=protocol,
                shutdown_requested=lambda: True,
            )

        self.assertFalse(result)
        self.assertEqual(calls, [])
        self.assertEqual(writes, [])

    def test_execute_one_file_operation_does_not_write_if_shutdown_arrives_during_claim(self):
        shutdown = {"requested": False}
        calls = []
        writes = []

        def protocol(_api, path, payload, _headers):
            calls.append((path, payload))
            if path.endswith("/claim"):
                shutdown["requested"] = True
                return {"operation": {
                    "id": "file-op-1", "lease_token": "lease-1",
                    "local_path": "/not-used", "relative_path": "result.txt", "content": "x",
                }}
            return {"ok": True}

        fake_workspace = SimpleNamespace(
            LocalDirectoryLock=FakeTaskWorkspaceLock,
            create_file_in_local_directory=lambda *args: writes.append(args),
        )
        with patch.dict(sys.modules, {"runtime_workspace": fake_workspace}):
            result = executor.execute_one_file_operation(
                "http://isolated", "exec-1", "secret", protocol=protocol,
                shutdown_requested=lambda: shutdown["requested"],
            )

        self.assertTrue(result)
        self.assertEqual(writes, [])
        self.assertEqual(calls[-1][0], "/api/executor/project-file-operations/file-op-1/complete")
        self.assertIn("error", calls[-1][1])

    def test_file_write_signal_after_start_boundary_finishes_inflight_write(self):
        shutdown = {"requested": False}
        calls = []
        writes = []
        order = []
        real_begin = executor._begin_shutdown_sensitive_operation
        begin_count = {"value": 0}

        def begin_then_signal_before_call(shutdown_requested):
            allowed = real_begin(shutdown_requested)
            begin_count["value"] += 1
            if begin_count["value"] == 2 and allowed:
                order.append("write-start-boundary")
                shutdown["requested"] = True
                order.append("shutdown")
            return allowed

        def protocol(_api, path, payload, _headers):
            calls.append((path, payload))
            if path.endswith("/project-file-operations/claim"):
                return {"operation": {
                    "id": "file-op-inflight", "lease_token": "lease-inflight",
                    "local_path": "/not-used", "relative_path": "result.txt", "content": "x",
                }}
            return {"ok": True}

        def fake_write(*args):
            order.append("write")
            self.assertTrue(shutdown["requested"])
            writes.append(args)
            return {"ok": True}

        fake_workspace = SimpleNamespace(LocalDirectoryLock=FakeTaskWorkspaceLock, create_file_in_local_directory=fake_write)
        with patch.object(executor, "_begin_shutdown_sensitive_operation",
                          side_effect=begin_then_signal_before_call), \
                patch.dict(sys.modules, {"runtime_workspace": fake_workspace}):
            result = executor.execute_one_file_operation(
                "http://isolated", "exec-1", "secret", protocol=protocol,
                shutdown_requested=lambda: shutdown["requested"],
            )

        self.assertTrue(result)
        self.assertEqual(len(writes), 1)
        self.assertEqual(order, ["write-start-boundary", "shutdown", "write"])
        self.assertEqual(calls[-1][0], "/api/executor/project-file-operations/file-op-inflight/complete")
        self.assertIn("result", calls[-1][1])

    @unittest.skipUnless(sys.platform == 'linux', 'requires Linux systemd isolation')
    def test_codex_exec_cleans_setsid_descendant_after_leader_exits(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            child_pid_file = root / "detached-child.pid"
            binary = root / "fake-codex-detached"
            _write_detached_codex(binary, child_pid_file, keep_leader=False)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                if path.endswith("/complete"):
                    return {"ok": True, "status": payload["status"]}
                return {"ok": True, "status": "succeeded"}

            try:
                result = executor.execute_claim(
                    "http://127.0.0.1", "exec-1", "secret", {
                        "run_id": "detached-descendant-run", "run_token": "token",
                        "fencing_token": 1, "agent": {"runtime": "codex"},
                        "prompt": "return a local completion", "task": {"id": 1},
                    },
                    env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                         "AF_RUNTIME_CLI_CODEX_BIN": str(binary)},
                    protocol=protocol,
                )
                self.assertEqual(result["status"], "succeeded", calls)
                child_pid = _detached_child_pid(child_pid_file)
                _assert_process_stopped(self, child_pid)
            finally:
                _cleanup_detached_child(self, child_pid_file)

    @unittest.skipUnless(sys.platform == 'linux', 'requires Linux systemd isolation')
    def test_codex_exec_cleans_setsid_descendant_after_cancel(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            child_pid_file = root / "cancelled-child.pid"
            binary = root / "fake-codex-cancelled"
            _write_detached_codex(binary, child_pid_file, keep_leader=True)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                if path.endswith("/heartbeat"):
                    _detached_child_pid(child_pid_file)
                    return {"cancel_requested": True}
                if path.endswith("/cancel-ack"):
                    return {"ok": True, "status": "cancelled"}
                return {"ok": True}

            try:
                with patch.object(executor, "HEARTBEAT_SECONDS", 0.01):
                    result = executor.execute_claim(
                        "http://127.0.0.1", "exec-1", "secret", {
                            "run_id": "detached-descendant-cancel", "run_token": "token",
                            "fencing_token": 1, "agent": {"runtime": "codex"},
                            "prompt": "wait until cancelled", "task": {"id": 1},
                        },
                        env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                             "AF_RUNTIME_CLI_CODEX_BIN": str(binary)},
                        protocol=protocol,
                    )
                self.assertEqual(result.get("status"), "cancelled", calls)
                child_pid = _detached_child_pid(child_pid_file)
                _assert_process_stopped(self, child_pid)
            finally:
                _cleanup_detached_child(self, child_pid_file)

    @unittest.skipUnless(sys.platform == 'linux', 'requires Linux systemd isolation')
    def test_codex_exec_cleans_setsid_descendant_after_heartbeat_outage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            child_pid_file = root / "outage-child.pid"
            binary = root / "fake-codex-outage"
            _write_detached_codex(binary, child_pid_file, keep_leader=True)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                if path.endswith("/heartbeat"):
                    _detached_child_pid(child_pid_file)
                    raise OSError("simulated local heartbeat outage")
                return {"ok": True}

            try:
                with patch.object(executor, "HEARTBEAT_SECONDS", 0.01), \
                        patch.object(executor, "MAX_HEARTBEAT_OUTAGE", 0):
                    with self.assertRaises(executor.ExecutorProtocolError):
                        executor.execute_claim(
                            "http://127.0.0.1", "exec-1", "secret", {
                                "run_id": "detached-descendant-heartbeat-outage",
                                "run_token": "token", "fencing_token": 1,
                                "agent": {"runtime": "codex"},
                                "prompt": "wait through a local heartbeat outage",
                                "task": {"id": 1},
                            },
                            env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                                 "AF_RUNTIME_CLI_CODEX_BIN": str(binary)},
                            protocol=protocol,
                        )
                _assert_process_stopped(self, _detached_child_pid(child_pid_file))
            finally:
                _cleanup_detached_child(self, child_pid_file)

    @unittest.skipUnless(sys.platform == 'linux', 'requires Linux systemd isolation')
    def test_codex_exec_cleans_setsid_descendant_after_early_cli_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            child_pid_file = root / "failed-child.pid"
            binary = root / "fake-codex-failed"
            _write_detached_codex(binary, child_pid_file, keep_leader=False, exit_code=7)

            try:
                result = executor.execute_claim(
                    "http://127.0.0.1", "exec-1", "secret", {
                        "run_id": "detached-descendant-failed", "run_token": "token",
                        "fencing_token": 1, "agent": {"runtime": "codex"},
                        "prompt": "fail after starting a local child", "task": {"id": 1},
                    },
                    env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                         "AF_RUNTIME_CLI_CODEX_BIN": str(binary)},
                    protocol=lambda *_args: {"ok": True, "status": "failed"},
                )
                self.assertEqual(result["status"], "failed")
                _assert_process_stopped(self, _detached_child_pid(child_pid_file))
            finally:
                _cleanup_detached_child(self, child_pid_file)

    def test_codex_exec_fails_closed_before_cli_start_without_scope_backend(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            marker = root / "cli-started"
            binary = root / "fake-codex-no-scope"
            binary.write_text(
                f"#!{sys.executable}\nfrom pathlib import Path\n"
                f"Path({str(marker)!r}).write_text('started')\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "failed"}

            with patch.object(executor, "_systemd_user_scope_backend",
                              side_effect=executor.RuntimeContainmentError(
                                  "systemd user manager unavailable")):
                result = executor.execute_claim(
                    "http://127.0.0.1", "exec-1", "secret", {
                        "run_id": "runtime-scope-unavailable", "run_token": "token",
                        "fencing_token": 1, "agent": {"runtime": "codex"},
                        "prompt": "must not launch without containment", "task": {"id": 1},
                    },
                    env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                         "AF_RUNTIME_CLI_CODEX_BIN": str(binary)},
                    protocol=protocol,
                )

            self.assertEqual(result["status"], "failed", calls)
            self.assertFalse(marker.exists(), "CLI ran after runtime containment was unavailable")
            self.assertTrue(any(path.endswith("/complete") for path, _payload in calls))

    def test_project_file_operation_claim_writes_locally_and_completes_with_digest(self):
        from tests.test_runtime_workspace import workspace
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            root.mkdir()
            calls = []

            def protocol(_api, path, payload, headers):
                calls.append((path, payload, headers))
                if path.endswith("/claim"):
                    return {"operation": {"id": "op-1", "lease_token": "lease-secret",
                        "local_path": str(root), "relative_path": "docs/brief.md",
                        "content": "# Brief\n"}}
                return {"ok": True, "status": "succeeded"}

            with patch.dict("sys.modules", {"runtime_workspace": workspace}):
                self.assertTrue(executor.execute_one_file_operation(
                    "https://agentflow.invalid", "executor-1", "executor-secret", protocol=protocol))
            self.assertEqual((root / "docs/brief.md").read_text(encoding="utf-8"), "# Brief\n")
            complete = calls[-1]
            self.assertTrue(complete[0].endswith("/op-1/complete"))
            self.assertEqual(complete[1]["lease_token"], "lease-secret")
            self.assertEqual(complete[1]["result"]["path"], "docs/brief.md")
            self.assertNotIn("# Brief", json.dumps(complete[1]))

    def test_workspace_preparation_cancellation_acknowledges_run_without_starting_cli(self):
        from tests.test_runtime_workspace import workspace

        calls = []

        def cancel_during_prepare(*_args, on_progress=None, **_kwargs):
            if on_progress is not None and not on_progress():
                raise workspace.WorkspaceCancelled("caller access was revoked during clone")
            raise AssertionError("workspace prep did not stop after the heartbeat revocation")

        workspace.TaskWorkspaceLockGroup = FakeTaskWorkspaceLockGroup
        workspace.prepare_workspaces = cancel_during_prepare

        def protocol(_api, path, payload, _headers):
            calls.append((path, payload))
            if path.endswith("/heartbeat"):
                return {"cancel_requested": True}
            if path.endswith("/cancel-ack"):
                return {"ok": True, "status": "cancelled"}
            return {"ok": True}

        with patch.dict("sys.modules", {"runtime_workspace": workspace}), patch.object(executor, "subprocess") as spawn:
            result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "cancel-during-clone", "run_token": "token", "fencing_token": 8,
                "agent": {"runtime": "codex"}, "prompt": "prepare repositories", "task": {"id": 63},
                "project_resources": [
                    {"id": 61, "type": "github_repo"},
                    {"id": 62, "type": "github_repo"},
                ],
            }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec"}, protocol=protocol)

        self.assertEqual(result, {"ok": True, "status": "cancelled"}, calls)
        self.assertTrue(any(path.endswith("/heartbeat") for path, _payload in calls))
        self.assertTrue(any(path.endswith("/cancel-ack") for path, _payload in calls))
        self.assertFalse(any(path.endswith("/complete") for path, _payload in calls))
        spawn.Popen.assert_not_called()

    def test_platform_tool_call_parser_accepts_only_strict_complete_envelope(self):
        self.assertEqual(executor.parse_platform_tool_call(
            '{"tool_call":{"name":"list_projects","arguments":{}}}'),
            ("list_projects", {}))
        for text in ("hello", '{"tool_call":{}}',
                     '{"tool_call":{"name":"x","arguments":[],"extra":1}}',
                     '{"tool_call":{"name":"x","arguments":{}}}\nextra'):
            self.assertIsNone(executor.parse_platform_tool_call(text))

    def test_multiple_project_repositories_run_and_return_resource_scoped_diffs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            umbrella = root / "multi"
            repo_paths = {1: umbrella / "repo-1", 2: umbrella / "repo-2"}
            for path in repo_paths.values():
                path.mkdir(parents=True)
            cli = root / "codex-multi"
            cli.write_text(
                "#!/usr/bin/env python3\nfrom pathlib import Path\n"
                "assert Path('repo-1').is_dir() and Path('repo-2').is_dir()\n"
                "Path('repo-1/one.txt').write_text('one')\n"
                "Path('repo-2/two.txt').write_text('two')\n"
                "print('{\\\"type\\\":\\\"item.completed\\\",\\\"item\\\":{\\\"type\\\":\\\"agent_message\\\",\\\"text\\\":\\\"完成双仓库\\\"}}')\n",
                encoding="utf-8",
            )
            cli.chmod(0o700)
            prepared = []
            removed = []

            def prepare(resources, task, run_id, _root, resume=None, on_progress=None):
                prepared.append((resources, task, run_id, resume, on_progress))
                return {"path": str(umbrella), "mode": "multi_worktree", "workspaces": [
                    {"path": str(repo_paths[resource_id]), "mode": "worktree",
                     "resource_id": resource_id, "branch": f"agentflow/task-9-{resource_id}",
                     "commit": "a" * 40, "base_commit": "b" * 40,
                     "source_commit": "c" * 40,
                     "diff_prefix": f"repo-{resource_id}/"}
                    for resource_id in (1, 2)
                ]}

            def collect(item, diff_prefix=None):
                resource_id = item["resource_id"]
                return {"branch": item["branch"], "commit": "d" * 40,
                        "base_commit": "b" * 40, "resource_id": resource_id,
                        "changed_files": [f"repo-{resource_id}/result.txt"],
                        "diff": f"diff --git a/{diff_prefix}result.txt b/{diff_prefix}result.txt\\n+repo {resource_id}\\n"}

            workspace = SimpleNamespace(
                TaskWorkspaceLock=FakeTaskWorkspaceLock,
                TaskWorkspaceLockGroup=FakeTaskWorkspaceLockGroup,
                prepare_workspaces=prepare, collect_changes=collect,
                remove_workspaces=lambda checkout: removed.append(checkout),
            )
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "succeeded"} if path.endswith("/complete") else {"ok": True}

            with patch.dict("sys.modules", {"runtime_workspace": workspace}):
                result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                    "run_id": "multi-run", "run_token": "token", "fencing_token": 1,
                    "agent": {"runtime": "codex"}, "prompt": "同时修改两个仓库",
                    "task": {"id": 9}, "project_resources": [
                        {"id": 1, "type": "github_repo"},
                        {"id": 2, "type": "github_repo"},
                    ],
                }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                        "AF_RUNTIME_CLI_CODEX_BIN": str(cli),
                        "AF_RUNTIME_WORKSPACE_ROOT": str(root / "workspaces")}, protocol=protocol)
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(len(prepared), 1)
            self.assertEqual(len(removed), 1, calls)
            events = [payload for path, payload in calls if path.endswith("/events")]
            checkpoints = [row["data"] for row in events if row["type"] == "workspace_checkpoint"]
            self.assertEqual({row["resource_id"] for row in checkpoints}, {1, 2})
            diffs = [row["data"] for row in events if row["type"] == "workspace_diff"]
            self.assertEqual({row["resource_id"] for row in diffs}, {1, 2})
            self.assertTrue(any("repo-1/result.txt" in row["text"] for row in diffs))
            self.assertTrue(any("repo-2/result.txt" in row["text"] for row in diffs))

    def test_codex_app_server_request_envelopes_and_deltas_are_protocol_framed(self):
        app = executor.CodexAppServer.__new__(executor.CodexAppServer)
        app._next_id = 0
        request = app.make_request("initialize", {"clientInfo": {"name": "agentflow", "version": "1"}})
        self.assertEqual(request, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"clientInfo": {"name": "agentflow", "version": "1"}},
        })
        self.assertEqual(executor.codex_app_server_message({
            "method": "item/agentMessage/delta",
            "params": {"delta": "你好", "threadId": "t1", "turnId": "r1", "itemId": "i1"},
        }), ("delta", "你好"))
        self.assertEqual(executor.codex_app_server_message({
            "method": "turn/completed", "params": {"turn": {"status": "completed"}},
        }), ("completed", "completed"))

    def test_codex_app_server_executes_task_and_persists_caller_scoped_thread(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            binary = root / "fake-codex"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "def send(value): print(json.dumps(value), flush=True)\n"
                "for line in sys.stdin:\n"
                " m=json.loads(line); method=m.get('method'); ident=m.get('id')\n"
                " if method == 'initialize': send({'jsonrpc':'2.0','id':ident,'result':{}})\n"
                " elif method == 'thread/start':\n"
                "  assert m['params']['model'] == 'codex-model-7'\n"
                "  assert m['params']['serviceTier'] == 'priority'\n"
                "  send({'jsonrpc':'2.0','id':ident,'result':{'thread':{'id':'thread-safe-1'}}})\n"
                " elif method == 'thread/resume':\n"
                "  assert m['params']['model'] == 'codex-model-7'\n"
                "  assert m['params']['serviceTier'] == 'priority'\n"
                "  send({'jsonrpc':'2.0','id':ident,'result':{'thread':{'id':m['params']['threadId']}}})\n"
                " elif method == 'turn/start':\n"
                "  assert m['params']['effort'] == 'high'\n"
                "  assert m['params']['serviceTier'] == 'priority'\n"
                "  send({'jsonrpc':'2.0','id':ident,'result':{'turn':{'id':'turn-1','status':'inProgress'}}})\n"
                "  send({'jsonrpc':'2.0','method':'thread/tokenUsage/updated','params':{'tokenUsage':{'total':{'inputTokens':11,'outputTokens':7,'cachedInputTokens':4}}}})\n"
                "  send({'jsonrpc':'2.0','method':'item/agentMessage/delta','params':{'delta':'本机 Codex 完成','threadId':'thread-safe-1','turnId':'turn-1','itemId':'item-1'}})\n"
                "  send({'jsonrpc':'2.0','method':'turn/completed','params':{'threadId':'thread-safe-1','turn':{'id':'turn-1','status':'completed'}}})\n"
                " elif method == 'turn/interrupt':\n"
                "  send({'jsonrpc':'2.0','id':ident,'result':{}})\n"
                "  send({'jsonrpc':'2.0','method':'turn/completed','params':{'threadId':'thread-safe-1','turn':{'id':'turn-1','status':'interrupted'}}})\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "succeeded"}

            result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "app-server-run", "run_token": "token", "fencing_token": 6,
                "agent": {"id": 7, "runtime": "codex", "model_name": "codex-model-7",
                          "thinking_level": "high", "service_tier": "priority"}, "prompt": "请修改项目",
                "task": {"id": 9}, "caller": {"id": 11},
            }, env={"AF_RUNTIME_CLI_CODEX_BIN": str(binary),
                    "AF_RUNTIME_CODEX_SESSION_ROOT": str(root / "sessions")}, protocol=protocol)

            self.assertEqual(result["status"], "succeeded")
            event_rows = [payload for path, payload in calls if path.endswith("/events")]
            self.assertTrue(any(row["data"].get("text") == "本机 Codex 完成" for row in event_rows))
            completion = next(payload for path, payload in calls if path.endswith("/complete"))
            self.assertEqual(completion["summary"], "本机 Codex 完成")
            self.assertEqual(completion["usage"], {
                "input_tokens": 11, "output_tokens": 7, "cache_read_tokens": 4,
                "aggregation": "thread_total_delta", "model": "codex-model-7", "model_source": "requested"})
            session_files = list((root / "sessions").glob("*.json"))
            self.assertEqual(len(session_files), 1)
            self.assertEqual(json.loads(session_files[0].read_text()), {"thread_id": "thread-safe-1",
                "usage_total": {"input_tokens":11, "output_tokens":7, "cache_read_tokens":4}})
            if os.name == 'posix':
                self.assertEqual(session_files[0].stat().st_mode & 0o777, 0o600)
            resumed = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "app-server-resumed-run", "run_token": "token-2", "fencing_token": 7,
                "agent": {"id": 7, "runtime": "codex", "model_name": "codex-model-7",
                          "thinking_level": "high", "service_tier": "priority"}, "prompt": "继续刚才的任务",
                "task": {"id": 9}, "caller": {"id": 11},
            }, env={"AF_RUNTIME_CLI_CODEX_BIN": str(binary),
                    "AF_RUNTIME_CODEX_SESSION_ROOT": str(root / "sessions")}, protocol=protocol)
            self.assertEqual(resumed["status"], "succeeded")
            self.assertEqual(len(list((root / "sessions").glob("*.json"))), 1)

    def test_codex_app_server_round_trips_caller_scoped_platform_tool_request(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            binary = root / "fake-codex-tools"
            binary.write_text(
                "#!/usr/bin/env python3\nimport json, sys\n"
                "def send(value): print(json.dumps(value), flush=True)\n"
                "turns=0\n"
                "for line in sys.stdin:\n"
                " m=json.loads(line); method=m.get('method'); ident=m.get('id')\n"
                " if method == 'initialize': send({'jsonrpc':'2.0','id':ident,'result':{}})\n"
                " elif method == 'thread/start':\n"
                "  assert m['params']['dynamicTools'][0]['name'] == 'list_projects'\n"
                "  send({'jsonrpc':'2.0','id':ident,'result':{'thread':{'id':'tool-thread'}}})\n"
                " elif method == 'turn/start':\n"
                "  turns+=1\n"
                "  send({'jsonrpc':'2.0','id':ident,'result':{'turn':{'id':str(turns),'status':'inProgress'}}})\n"
                "  if turns == 1: send({'jsonrpc':'2.0','id':900,'method':'item/tool/call','params':{'tool':'list_projects','arguments':{},'callId':'call-1','threadId':'tool-thread','turnId':str(turns)}})\n"
                "  else:\n"
                "   send({'jsonrpc':'2.0','method':'item/agentMessage/delta','params':{'delta':'已根据项目查询结果完成任务'}})\n"
                "   send({'jsonrpc':'2.0','method':'turn/completed','params':{'turn':{'id':str(turns),'status':'completed'}}})\n"
                " elif ident == 900:\n"
                "  assert m['result']['success'] is True\n"
                "  assert 'Caller project' in m['result']['contentItems'][0]['text']\n"
                "  send({'jsonrpc':'2.0','method':'item/agentMessage/delta','params':{'delta':'已根据项目查询结果完成任务'}})\n"
                "  send({'jsonrpc':'2.0','method':'turn/completed','params':{'turn':{'id':'1','status':'completed'}}})\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                if path.endswith("/tools"):
                    return {"result": {"projects": [{"id": 4, "name": "Caller project"}]}}
                if path.endswith("/heartbeat"):
                    return {"cancel_requested": False}
                return {"ok": True, "status": "succeeded"}

            with patch.object(executor, "HEARTBEAT_SECONDS", 0):
                result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                    "run_id": "app-server-tool-run", "run_token": "token", "fencing_token": 6,
                    "agent": {"id": 7, "runtime": "codex"}, "prompt": "按需查询项目并总结",
                    "tool_catalog": [{"name": "list_projects", "description": "列项目",
                                      "parameters": {"type": "object", "properties": {}, "required": []}}],
                    "task": {"id": 9}, "caller": {"id": 11},
                }, env={"AF_RUNTIME_CLI_CODEX_BIN": str(binary),
                        "AF_RUNTIME_CODEX_SESSION_ROOT": str(root / "sessions")}, protocol=protocol)

            self.assertEqual(result["status"], "succeeded")
            tool_request = next(payload for path, payload in calls if path.endswith("/tools"))
            self.assertEqual(tool_request, {"name": "list_projects", "arguments": {}})
            self.assertTrue(any(path.endswith("/heartbeat") for path, _ in calls), calls)
            completion = next(payload for path, payload in calls if path.endswith("/complete"))
            self.assertEqual(completion["summary"], "已根据项目查询结果完成任务")

    def test_dsh_headless_round_trips_caller_scoped_platform_tool_request(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            binary = root / "fake-dsh"
            binary.write_text(
                "#!/usr/bin/env python3\nimport sys\n"
                "prompt=sys.argv[-1]\n"
                "print('已根据项目查询结果完成任务' if '之前已执行的 AgentFlow 工具请求与结果' in prompt else '{\"tool_call\":{\"name\":\"list_projects\",\"arguments\":{}}}')\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []
            server_sequence = 0

            def protocol(_api, path, payload, _headers):
                nonlocal server_sequence
                calls.append((path, payload))
                if path.endswith("/events"):
                    expected = server_sequence + 1
                    if payload["sequence"] != expected:
                        raise executor.ExecutorProtocolError(
                            f'HTTP 409: {{"detail":"事件序号必须为 {expected}"}}')
                    server_sequence = expected
                if path.endswith("/tools"):
                    server_sequence += 2  # tool_call and tool_result are server-generated
                    return {"result": {"projects": [{"id": 4, "name": "Caller project"}]}}
                return {"ok": True, "status": "succeeded"}

            result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "dsh-tool-run", "run_token": "token", "fencing_token": 6,
                "agent": {"id": 7, "runtime": "dsh"}, "prompt": "按需查询项目并总结",
                "task": {"id": 9}, "caller": {"id": 11},
            }, env={"AF_RUNTIME_CLI_DSH_BIN": str(binary),
                    "AF_RUNTIME_CLI_DSH_NODE": sys.executable}, protocol=protocol)

            self.assertEqual(result["status"], "succeeded")
            tool_request = next(payload for path, payload in calls if path.endswith("/tools"))
            self.assertEqual(tool_request, {"name": "list_projects", "arguments": {}})
            event_sequences = [payload["sequence"] for path, payload in calls if path.endswith("/events")]
            self.assertEqual(event_sequences, [1, 2, 3, 5])
            completion = next(payload for path, payload in calls if path.endswith("/complete"))
            self.assertEqual(completion["summary"], "已根据项目查询结果完成任务")

    def test_dsh_headless_applies_agent_model_with_a_per_run_profile_patch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            binary = root / "fake-dsh-model"
            capture = root / "model-patch.yml"
            binary.write_text(
                "#!/usr/bin/env python3\nimport os, sys\nfrom pathlib import Path\n"
                "args=sys.argv[1:]\npatch=args[args.index('--patch')+1]\n"
                "Path(os.environ['AF_TEST_MODEL_PATCH_CAPTURE']).write_text("
                "Path(patch).read_text(encoding='utf-8'), encoding='utf-8')\n"
                "print('DSh selected the Agent model')\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "succeeded"}

            result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "dsh-agent-model-run", "run_token": "token", "fencing_token": 7,
                "agent": {
                    "id": 7, "runtime": "dsh",
                    "model_name": "deepseek-official/deepseek-v4-flash",
                },
                "prompt": "use the configured model",
                "tool_catalog": [{"name": "list_projects", "parameters": {"type": "object"}}],
                "task": {"id": 9}, "caller": {"id": 11},
            }, env={"AF_RUNTIME_CLI_DSH_BIN": str(binary),
                    "AF_RUNTIME_CLI_DSH_NODE": sys.executable,
                    "AF_TEST_MODEL_PATCH_CAPTURE": str(capture)}, protocol=protocol)

            self.assertTrue(capture.exists(), "DSh task runner dropped the Agent model configuration")
            self.assertEqual(result["status"], "succeeded", result)
            patch_text = capture.read_text(encoding="utf-8")
            self.assertIn("- id: agent-default-model", patch_text)
            self.assertIn('provider: "deepseek-official"', patch_text)
            self.assertIn('model: "deepseek-v4-flash"', patch_text)
            self.assertIn("- insert:", patch_text)
            self.assertIn("id: agentflow-task-tools", patch_text)
            self.assertTrue(any(path.endswith("/complete") for path, _ in calls), calls)

    def test_local_directory_runs_in_place_and_releases_lock_after_completion(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            directory = Path(temp) / "project"
            directory.mkdir()
            cli = Path(temp) / "codex-local-dir"
            cli.write_text("#!/usr/bin/env python3\n"
                           "from pathlib import Path\n"
                           "assert Path.cwd() == Path(" + repr(str(directory)) + ")\n"
                           "Path('local-result.txt').write_text('saved in place')\n"
                           "print('{\\\"type\\\":\\\"item.completed\\\",\\\"item\\\":{\\\"type\\\":\\\"agent_message\\\",\\\"text\\\":\\\"完成\\\"}}')\n",
                           encoding="utf-8")
            cli.chmod(0o700)
            from tests.test_runtime_workspace import workspace
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "succeeded"}

            resource = {"id": 7, "type": "local_directory", "url": str(directory),
                        "executor_id": "exec-local", "execution_mode": "in_place"}
            with patch.dict("sys.modules", {"runtime_workspace": workspace}):
                result = executor.execute_claim("http://127.0.0.1", "exec-local", "secret", {
                    "run_id": "local-run", "run_token": "run-token", "fencing_token": 3,
                    "agent": {"runtime": "codex"}, "prompt": "写文件",
                    "task": {"id": 1}, "project_resources": [resource],
                }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                        "AF_RUNTIME_CLI_CODEX_BIN": str(cli),
                        "AF_RUNTIME_WORKSPACE_ROOT": str(Path(temp) / "runtime")},
                    protocol=protocol)
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual((directory / "local-result.txt").read_text(), "saved in place")
            event_types = [payload["type"] for path, payload in calls if path.endswith("/events")]
            self.assertNotIn("workspace", event_types)
            lock = workspace.LocalDirectoryLock(
                workspace.validate_local_directory(str(directory)), Path(temp) / "runtime")
            self.assertTrue(lock.try_acquire())
            lock.release()

    def test_local_directory_lock_wait_heartbeats_and_honors_stop(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            directory = Path(temp) / "project"
            directory.mkdir()
            from tests.test_runtime_workspace import workspace
            lock = workspace.LocalDirectoryLock(directory, Path(temp) / "runtime")
            self.assertTrue(lock.try_acquire())
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append(path)
                if path.endswith("/heartbeat"):
                    return {"cancel_requested": True}
                if path.endswith("/cancel-ack"):
                    return {"ok": True, "status": "cancelled"}
                return {"ok": True}

            with patch.dict("sys.modules", {"runtime_workspace": workspace}), \
                 patch.object(executor, "HEARTBEAT_SECONDS", 0), \
                 patch.object(executor, "subprocess") as spawn:
                result = executor.execute_claim("http://127.0.0.1", "exec-local", "secret", {
                    "run_id": "waiting-run", "run_token": "run-token", "fencing_token": 4,
                    "agent": {"runtime": "codex"}, "prompt": "等待目录",
                    "task": {"id": 1}, "project_resources": [{
                        "id": 8, "type": "local_directory", "url": str(directory),
                        "executor_id": "exec-local", "execution_mode": "in_place",
                    }],
                }, env={"AF_RUNTIME_WORKSPACE_ROOT": str(Path(temp) / "runtime")}, protocol=protocol)
            self.assertEqual(result["status"], "cancelled")
            self.assertIn("/heartbeat", calls[-2])
            self.assertIn("/cancel-ack", calls[-1])
            spawn.Popen.assert_not_called()
            self.assertTrue(lock.try_acquire())
            lock.release()
            lock.release()

    def test_local_directory_absolute_path_is_redacted_from_events_and_completion(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            directory = Path(temp) / "private-project"
            directory.mkdir()
            cli = Path(temp) / "codex-path-output"
            event = {"type":"item.completed", "item":{"type":"agent_message","text":f"Done: {directory}/README"}}
            cli.write_text("#!/usr/bin/env python3\n" + f"print({json.dumps(event)!r})\n",
                           encoding="utf-8")
            cli.chmod(0o700)
            from tests.test_runtime_workspace import workspace
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "succeeded"}

            with patch.dict("sys.modules", {"runtime_workspace": workspace}):
                executor.execute_claim("http://127.0.0.1", "exec-local", "secret", {
                    "run_id": "path-run", "run_token": "run-token", "fencing_token": 5,
                    "agent": {"runtime": "codex"}, "prompt": "只执行任务",
                    "task": {"id": 2}, "project_resources": [{
                        "id": 9, "type": "local_directory", "url": str(directory),
                        "executor_id": "exec-local", "execution_mode": "in_place",
                    }],
                }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                        "AF_RUNTIME_CLI_CODEX_BIN": str(cli),
                        "AF_RUNTIME_WORKSPACE_ROOT": str(Path(temp) / "runtime")}, protocol=protocol)
            serialized = json.dumps(calls, ensure_ascii=False)
            self.assertNotIn(str(directory), serialized)
            self.assertNotIn(json.dumps(str(directory))[1:-1], serialized)
            self.assertIn("项目本机目录", serialized)

    def test_builds_allowlisted_cli_argv_without_shell_interpolation(self):
        prompt = "task; touch /tmp/should-not-run"
        dsh = executor.build_cli_argv("dsh", prompt, "/tmp/work", {
            "AF_RUNTIME_CLI_DSH_BIN": "/opt/dsh/bin.js", "AF_RUNTIME_CLI_DSH_NODE": "node",
            "AF_RUNTIME_DSH_PROFILE": "headless",
        })
        self.assertEqual(dsh, ["node", "/opt/dsh/bin.js", "--profile", "headless", prompt])
        dsh_with_patch = executor.build_cli_argv("dsh", prompt, "/tmp/work", {
            "AF_RUNTIME_CLI_DSH_BIN": "/opt/dsh/bin.js", "AF_RUNTIME_CLI_DSH_NODE": "node",
            "AF_RUNTIME_DSH_PROFILE": "headless", "AF_RUNTIME_DSH_MCP_PATCH": "/tmp/run.cordis.yml",
        })
        self.assertEqual(dsh_with_patch[:4], ["node", "/opt/dsh/bin.js", "--patch", "/tmp/run.cordis.yml"])
        self.assertEqual(dsh_with_patch[-1], prompt)
        codex = executor.build_cli_argv("codex", prompt, "/tmp/work", {"CODEX_BIN": "/opt/codex"})
        self.assertIn("/tmp/work", codex)
        self.assertEqual(codex[codex.index("--sandbox") + 1], "workspace-write")
        self.assertIn("sandbox_workspace_write.network_access=false", codex)
        self.assertEqual(codex[-1], prompt)
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", codex)
        with self.assertRaises(ValueError):
            executor.build_cli_argv("unknown", prompt, "/tmp/work", {})

    def test_workspace_profile_launch_uses_resolved_command_and_fixed_args(self):
        profile = {
            "id": "profile-1", "runtime_type": "codex", "protocol_family": "codex",
            "binary_path": str(ROOT / "company codex"), "fixed_args": ["--tenant", "team-a"],
        }
        argv = executor.build_cli_argv(
            "codex", "do work", "/tmp/work", {}, runtime_profile=profile,
        )
        self.assertEqual(argv[:3], [str(ROOT / "company codex"), "--tenant", "team-a"])
        self.assertEqual(argv[argv.index("--sandbox") + 1], "workspace-write")
        self.assertEqual(argv[-1], "do work")

        with self.assertRaisesRegex(ValueError, "profile"):
            executor.build_cli_argv("dsh", "x", "/tmp/work", {}, runtime_profile=profile)

    def test_task_codex_argv_uses_agent_model_and_custom_args(self):
        argv = executor.build_cli_argv(
            "codex", "complete task", "/tmp/work", {}, model_name="codex-model-7",
            custom_args=["--reasoning-effort", "low"],
            thinking_level="high", service_tier="priority",
        )

        self.assertEqual(argv[argv.index("--model") + 1], "codex-model-7")
        self.assertIn("--reasoning-effort", argv)
        self.assertEqual(argv[argv.index("--reasoning-effort") + 1], "low")
        self.assertIn("model_reasoning_effort=high", argv)
        self.assertIn("service_tier=priority", argv)
        self.assertEqual(argv[-1], "complete task")
        with self.assertRaisesRegex(ValueError, "安全参数"):
            executor.build_cli_argv(
                "codex", "complete task", "/tmp/work", {},
                custom_args=["--dangerously-bypass-approvals-and-sandbox"],
            )

    def test_custom_args_do_not_hide_invalid_codex_execution_mode(self):
        calls = []

        def protocol(_api, path, payload, _headers):
            calls.append((path, payload))
            return {"ok": True, "status": "failed"} if path.endswith("/complete") else {"ok": True}

        with patch.object(executor.subprocess, "Popen") as spawn:
            result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "invalid-codex-mode", "run_token": "run-secret", "fencing_token": 1,
                "agent": {"runtime": "codex", "custom_args": ["--reasoning-effort", "low"]},
                "prompt": "complete task",
            }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "unsupported"}, protocol=protocol)

        self.assertEqual(result["status"], "failed")
        completion = next(payload for path, payload in calls if path.endswith("/complete"))
        self.assertIn("AF_RUNTIME_CODEX_EXECUTION_MODE", completion["summary"])
        spawn.assert_not_called()

    def test_task_custom_environment_is_validated_and_redacted_from_events(self):
        child = executor.build_child_env("codex", {"PATH": "/usr/bin"}, {
            "PROVIDER_TOKEN": "task-secret-value",
        })
        self.assertEqual(child["PROVIDER_TOKEN"], "task-secret-value")
        self.assertEqual(executor._redact_runtime_secrets({
            "text": "tool echoed task-secret-value",
            "nested": ["task-secret-value"],
        }, {"PROVIDER_TOKEN": "task-secret-value"}), {
            "text": "tool echoed [redacted]", "nested": ["[redacted]"],
        })
        with self.assertRaisesRegex(ValueError, "受保护"):
            executor.build_child_env("codex", {"PATH": "/usr/bin"}, {
                "CODEX_HOME": "/tmp/other-codex-home",
            })

    def test_runtime_cli_environment_drops_database_credentials_without_mutating_daemon_env(self):
        source = {
            "PATH": "/usr/bin",
            "DATABASE_URL": "mysql+pymysql://acceptance:secret@127.0.0.1/af_test_only",
            "AGENTFLOW_TEST_DATABASE_URL": "mysql+pymysql://acceptance:secret@127.0.0.1/af_test_only",
            "MYSQL_PWD": "mysql-password",
            "DB_PASSWORD": "generic-db-password",
            "PGPASSWORD": "postgres-password",
            "REDIS_URL": "redis://user:password@127.0.0.1/0",
            "CONTEXT_REDIS_URL": "redis://localhost/1",
            "CONTEXT_CACHE_KEY": "context-test",
            "CONTEXT_SENTINEL_PASSWORD": "sentinel-test",
            "ENCRYPTION_KEY": "test",
            "APP_MODE": "acceptance",
        }
        database_keys = {
            "DATABASE_URL", "AGENTFLOW_TEST_DATABASE_URL", "MYSQL_PWD",
            "DB_PASSWORD", "PGPASSWORD", "REDIS_URL", "CONTEXT_REDIS_URL",
            "CONTEXT_CACHE_KEY", "CONTEXT_SENTINEL_PASSWORD", "ENCRYPTION_KEY",
        }

        for runtime in ("dsh", "codex"):
            with self.subTest(runtime=runtime):
                child = executor.build_child_env(runtime, source)

                self.assertFalse(database_keys & child.keys())
                self.assertEqual(child["PATH"], source["PATH"])
                self.assertEqual(child["APP_MODE"], source["APP_MODE"])
                # The API/daemon retains its own database environment; only the
                # copied environment passed to the runtime process is filtered.
                self.assertIn("DATABASE_URL", source)
                self.assertIn("AGENTFLOW_TEST_DATABASE_URL", source)
                self.assertEqual(source["DATABASE_URL"],
                                 "mysql+pymysql://acceptance:secret@127.0.0.1/af_test_only")

        with self.assertRaisesRegex(ValueError, "数据库凭据"):
            executor.build_child_env("codex", {"PATH": "/usr/bin"}, {
                "MYSQL_PASSWORD": "custom-db-password",
            })

    def test_task_dsh_model_requires_runner_owned_profile_patch(self):
        with self.assertRaisesRegex(ValueError, "per-run headless profile patch"):
            executor.build_cli_argv(
                "dsh", "complete task", "/tmp/work", {},
                model_name="deepseek-official/deepseek-v4-flash",
            )

        argv = executor.build_cli_argv(
            "dsh", "complete task", "/tmp/work",
            {"AF_RUNTIME_DSH_MCP_PATCH": "/tmp/task-config.yml",
             "AF_RUNTIME_CLI_DSH_BIN": "/tmp/fake-dsh"},
            model_name="deepseek-official/deepseek-v4-flash",
        )
        self.assertEqual(argv[argv.index("--patch") + 1], "/tmp/task-config.yml")

    def test_task_dsh_custom_args_fail_closed_without_headless_option_contract(self):
        with self.assertRaisesRegex(ValueError, "DSh headless custom_args"):
            executor.build_cli_argv(
                "dsh", "complete task", "/tmp/work", {}, custom_args=["--reasoning", "high"],
            )

    def test_pins_dsh_workspace_sandbox_and_rejects_full_access_override(self):
        child = executor.build_child_env("dsh", {
            "DSH_PERMISSION_MODE": "danger-full-access", "AF_EXECUTOR_ID": "private-id",
            "AF_EXECUTOR_TOKEN": "private-token", "AF_DAEMON_TOKEN": "legacy-token",
            "AF_PAT_TOKEN": "user-pat-secret",
        })
        self.assertEqual(child["DSH_PERMISSION_MODE"], "workspace-write")
        self.assertFalse({"AF_EXECUTOR_ID", "AF_EXECUTOR_TOKEN", "AF_DAEMON_TOKEN",
                          "AF_PAT_TOKEN"} & child.keys())
        self.assertEqual(executor.build_child_env("dsh", {"AF_RUNTIME_DSH_SANDBOX": "read-only"})[
            "DSH_PERMISSION_MODE"], "read-only")
        with self.assertRaises(ValueError):
            executor.build_child_env("dsh", {"AF_RUNTIME_DSH_SANDBOX": "danger-full-access"})
        with self.assertRaisesRegex(ValueError, "受保护"):
            executor.build_child_env("codex", {"PATH": "/usr/bin"}, {
                "AF_PAT_TOKEN": "attempted-token-override",
            })

    def test_extracts_only_codex_agent_message_and_usage(self):
        lines = '\n'.join([
            '{"type":"item.completed","item":{"type":"reasoning","text":"private"}}',
            '{"type":"item.completed","item":{"type":"agent_message","text":"已完成"}}',
            '{"type":"turn.completed","usage":{"input_tokens":11,"cached_input_tokens":4,"output_tokens":7}}',
        ])
        self.assertEqual(executor.parse_codex_output(lines), ("已完成", {
            "input_tokens": 11, "output_tokens": 7, "cache_read_tokens": 4}))

    def test_dsh_json_final_and_complete_step_usage(self):
        stream = '\n'.join(json.dumps(row) for row in (
            {"type": "session", "sessionId": "private"},
            {"type": "thinking", "text": "private reasoning"},
            {"type": "status", "phase": "step_end", "usage": {
                "inputTokens": 12, "outputTokens": 3,
                "cacheReadTokens": 4, "cacheWriteTokens": 2}},
            {"type": "status", "phase": "step_end", "usage": {
                "inputTokens": 9, "outputTokens": 5,
                "cacheReadTokens": 1, "cacheWriteTokens": 0}},
            {"type": "final", "text": "完成"},
        ))
        self.assertEqual(executor.parse_dsh_output(stream), ("完成", {
            "input_tokens": 21, "output_tokens": 8,
            "cache_read_tokens": 5, "cache_write_tokens": 2}))
        missing_sample = '\n'.join((
            '{"type":"status","phase":"step_end"}',
            '{"type":"final","text":"完成"}',
        ))
        self.assertEqual(executor.parse_dsh_output(missing_sample), ("完成", {}))
        self.assertEqual(executor.parse_dsh_output('plain answer'), ('plain answer', {}))
        with self.assertRaisesRegex(RuntimeError, 'final'):
            executor.parse_dsh_output('{"type":"session","sessionId":"x"}')

    def test_dsh_json_usage_reaches_completion(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "fake-dsh-json"
            binary.write_text(
                "#!/usr/bin/env python3\nimport json, sys\n"
                "print(json.dumps({'type':'status','phase':'step_end','usage':"
                "{'inputTokens':8,'outputTokens':2,'cacheReadTokens':3}}))\n"
                "print(json.dumps({'type':'final','text':'任务完成'}))\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "succeeded"}

            executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "dsh-json-run", "run_token": "token", "fencing_token": 1,
                "agent": {"runtime": "dsh"}, "prompt": "完成任务",
            }, env={"AF_RUNTIME_CLI_DSH_BIN": str(binary),
                    "AF_RUNTIME_CLI_DSH_NODE": sys.executable}, protocol=protocol)
            completion = next(payload for path, payload in calls if path.endswith("/complete"))
            self.assertEqual(completion["summary"], "任务完成")
            self.assertEqual(completion["usage"], {
                "input_tokens": 8, "output_tokens": 2, "cache_read_tokens": 3})

    def test_text_chunks_stay_below_event_byte_limit_for_cjk_and_escaped_controls(self):
        for content in ("中" * 30000, "\n\t\0" * 10000):
            chunks = list(executor.text_chunks(content))
            self.assertGreater(len(chunks), 1)
            for chunk in chunks:
                payload = {"text": chunk}
                import json
                self.assertLessEqual(len(json.dumps(payload, ensure_ascii=False,
                                                   separators=(",", ":")).encode("utf-8")),
                                     executor.MAX_EVENT_TEXT_BYTES + 16)

    def test_rejects_claim_missing_runtime_or_prompt(self):
        with self.assertRaises(ValueError):
            executor.validate_claim({"run_id": "r1", "agent": {"runtime": "ollama"}, "prompt": "x"})
        with self.assertRaises(ValueError):
            executor.validate_claim({"run_id": "r1", "agent": {"runtime": "codex"}, "prompt": ""})

    def test_rejects_malformed_codex_thinking_or_service_tier_before_launch(self):
        base = {"run_id": "r1", "run_token": "token", "fencing_token": 1,
                "agent": {"runtime": "codex", "model_name": "gpt-6.2-sol"}, "prompt": "hello"}
        for field, value in (("thinking_level", "high\nservice_tier=priority"),
                             ("service_tier", "priority;override"),
                             ("thinking_level", 7)):
            claim = {**base, "agent": {**base["agent"], field: value}}
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                executor.validate_claim(claim)

    def test_runs_local_codex_and_returns_ordered_events_and_completion(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "codex-fake"
            binary.write_text("#!/usr/bin/env python3\n"
                              "print('{\\\"type\\\":\\\"item.completed\\\",\\\"item\\\":{\\\"type\\\":\\\"agent_message\\\",\\\"text\\\":\\\"本机已完成\\\"}}')\n"
                              "print('{\\\"type\\\":\\\"turn.completed\\\",\\\"usage\\\":{\\\"input_tokens\\\":2,\\\"output_tokens\\\":3}}')\n",
                              encoding="utf-8")
            binary.chmod(0o700)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True}

            result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "run/one", "run_token": "run-secret", "fencing_token": 9,
                "agent": {"runtime": "codex"}, "prompt": "请完成任务",
            }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec", "AF_RUNTIME_CLI_CODEX_BIN": str(binary)}, protocol=protocol)
            self.assertEqual(result, {"ok": True})
            event_calls = [(path, payload) for path, payload in calls if path.endswith("/events")]
            self.assertEqual([payload["sequence"] for _, payload in event_calls], [1, 2, 3])
            self.assertEqual(event_calls[1][1]["data"]["text"], "本机已完成")
            completion = next(payload for path, payload in calls if path.endswith("/complete"))
            self.assertEqual(completion["status"], "succeeded")
            self.assertEqual(completion["usage"], {"input_tokens": 2, "output_tokens": 3})

    def test_custom_env_reaches_task_cli_but_secret_is_redacted_from_events_and_result(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "codex-secret-output"
            binary.write_text(
                "#!/usr/bin/env python3\nimport json, os\n"
                "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
                "'text':'observed '+os.environ['PROVIDER_TOKEN']}}))\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "succeeded"} if path.endswith("/complete") else {"ok": True}

            result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                "run_id": "run-secret-redaction", "run_token": "run-secret",
                "fencing_token": 10,
                "agent": {"runtime": "codex", "custom_env": {
                    "PROVIDER_TOKEN": "task-secret-value",
                }},
                "prompt": "complete safely",
            }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                    "AF_RUNTIME_CLI_CODEX_BIN": str(binary)}, protocol=protocol)

            serialized = json.dumps(calls, ensure_ascii=False)
            self.assertNotIn("task-secret-value", serialized)
            self.assertIn("observed [redacted]", serialized)
            self.assertEqual(result["status"], "succeeded")

    def test_project_checkout_diff_returns_through_events_for_local_dsh_and_codex(self):
        for runtime in ("dsh", "codex"):
            with self.subTest(runtime=runtime), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                checkout = root / "checkout"
                checkout.mkdir()
                cli = root / "fake-cli.py"
                if runtime == "codex":
                    cli.write_text(
                        "#!/usr/bin/env python3\n"
                        "from pathlib import Path\n"
                        "Path('result.txt').write_text('created by local runtime\\n')\n"
                        "print('{\\\"type\\\":\\\"item.completed\\\",\\\"item\\\":{\\\"type\\\":\\\"agent_message\\\",\\\"text\\\":\\\"完成\\\"}}')\n",
                        encoding="utf-8",
                    )
                    cli.chmod(0o700)
                else:
                    cli.write_text("require('fs').writeFileSync('result.txt', 'created by local runtime\\n'); console.log('完成')\n",
                                   encoding="utf-8")
                workspace = SimpleNamespace(
                    TaskWorkspaceLock=FakeTaskWorkspaceLock,
                    prepare_workspace=lambda *_args, **_kwargs: {
                        "path": str(checkout), "branch": "agentflow/task-1-run",
                        "mode": "worktree", "base_commit": "base123",
                        "commit": "base123", "resource_id": 2,
                    },
                    collect_changes=lambda _checkout: {"branch": "agentflow/task-1-run", "commit": "abc123",
                                                        "base_commit": "base123",
                                                        "source_commit": "c" * 40,
                                                        "resource_id": 2,
                                                        "changed_files": ["result.txt"],
                                                        "diff": "diff --git a/result.txt b/result.txt\\n+created by local runtime\\n"},
                )
                calls = []

                def protocol(_api, path, payload, _headers):
                    calls.append((path, payload))
                    return {"ok": True}

                env = ({"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec", "AF_RUNTIME_CLI_CODEX_BIN": str(cli)} if runtime == "codex" else
                       {"AF_RUNTIME_CLI_DSH_BIN": str(cli), "AF_RUNTIME_CLI_DSH_NODE": shutil.which("node")})
                with patch.dict("sys.modules", {"runtime_workspace": workspace}):
                    executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                        "run_id": f"run-{runtime}", "run_token": "token", "fencing_token": 1,
                        "agent": {"runtime": runtime}, "prompt": "实现任务",
                        "task": {"id": 1}, "project_resources": [{"id": 2, "type": "github_repo"}],
                    }, env=env, protocol=protocol)
                events = [payload for path, payload in calls if path.endswith("/events")]
                workspace_event = next(row for row in events if row["type"] == "workspace")
                self.assertEqual(workspace_event["data"]["source_commit"], "c" * 40)
                self.assertTrue(any(row["type"] == "workspace_checkpoint" for row in events))
                self.assertTrue(any(row["type"] == "workspace_diff" and
                                    "created by local runtime" in row["data"]["text"] for row in events))
                self.assertEqual((checkout / "result.txt").read_text(), "created by local runtime\n")

    def test_heartbeat_cancellation_persists_partial_workspace_before_ack_then_cleans_worktree(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "codex-sleep"
            checkout = Path(temp) / "checkout"
            checkout.mkdir()
            marker = checkout / "partial.txt"
            marker.write_text("partial change", encoding="utf-8")
            binary.write_text(
                "#!/usr/bin/env python3\nimport time\ntime.sleep(5)\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []
            workspace = SimpleNamespace(
                TaskWorkspaceLock=FakeTaskWorkspaceLock,
                prepare_workspace=lambda *_args, **_kwargs: {
                    "path": str(checkout), "branch": "agentflow/task-1-cancelled",
                    "mode": "worktree", "base_commit": "base123",
                    "commit": "base123", "resource_id": 9,
                    "bare_repo": str(Path(temp) / "repo.git"),
                },
                collect_changes=lambda _checkout: {
                    "branch": "agentflow/task-1-cancelled", "commit": "abc123",
                    "base_commit": "base123", "resource_id": 9,
                    "changed_files": ["partial.txt"],
                    "diff": "diff --git a/partial.txt b/partial.txt\n+partial change\n",
                },
                remove_workspace=lambda _checkout: calls.append(("remove_workspace", None)),
            )

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                if path.endswith("/heartbeat"):
                    return {"cancel_requested": True}
                if path.endswith("/cancel-ack"):
                    return {"ok": True, "status": "cancelled"}
                return {"ok": True}

            with patch.object(executor, "HEARTBEAT_SECONDS", 0.01), \
                    patch.dict("sys.modules", {"runtime_workspace": workspace}):
                result = executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                    "run_id": "run-2", "run_token": "token", "fencing_token": 2,
                    "agent": {"runtime": "codex"}, "prompt": "sleep", "task": {"id": 1},
                    "project_resources": [{"id": 9, "type": "github_repo"}],
                }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec", "AF_RUNTIME_CLI_CODEX_BIN": str(binary)}, protocol=protocol)
            self.assertEqual(result.get("status"), "cancelled", calls)
            event_calls = [(path, payload) for path, payload in calls if path.endswith("/events")]
            kinds = [payload["type"] for _, payload in event_calls]
            self.assertIn("workspace", kinds)
            self.assertIn("workspace_diff", kinds)
            ack_index = next(i for i, (path, _) in enumerate(calls) if path.endswith("/cancel-ack"))
            diff_index = next(i for i, (path, payload) in enumerate(calls)
                              if path.endswith("/events") and payload["type"] == "workspace_diff")
            self.assertLess(diff_index, ack_index)
            self.assertFalse(any(path.endswith("/complete") for path, _ in calls))
            remove_index = next(i for i, (path, _) in enumerate(calls) if path == "remove_workspace")
            self.assertLess(ack_index, remove_index)

    def test_failed_project_run_persists_diff_and_cleans_committed_worktree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            checkout = root / "checkout"
            checkout.mkdir()
            binary = root / "codex-fails"
            binary.write_text(
                "#!/usr/bin/env python3\nfrom pathlib import Path\nimport sys\n"
                "Path('partial.txt').write_text('partial failure')\n"
                "print('failed after edit')\nsys.stderr.write('model failed')\nsys.exit(2)\n",
                encoding="utf-8",
            )
            binary.chmod(0o700)
            calls = []
            workspace = SimpleNamespace(
                TaskWorkspaceLock=FakeTaskWorkspaceLock,
                prepare_workspace=lambda *_args, **_kwargs: {
                    "path": str(checkout), "branch": "agentflow/task-1-failed",
                    "mode": "worktree", "bare_repo": str(root / "repo.git"), "base_commit": "base456",
                    "commit": "base456", "resource_id": 9,
                },
                collect_changes=lambda _checkout: {
                    "branch": "agentflow/task-1-failed", "commit": "def456",
                    "base_commit": "base456", "resource_id": 9,
                    "changed_files": ["partial.txt"],
                    "diff": "diff --git a/partial.txt b/partial.txt\n+partial failure\n",
                },
                remove_workspace=lambda _checkout: calls.append(("remove_workspace", None)),
            )

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "failed"} if path.endswith("/complete") else {"ok": True}

            with patch.dict("sys.modules", {"runtime_workspace": workspace}):
                executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                    "run_id": "run-failed", "run_token": "token", "fencing_token": 3,
                    "agent": {"runtime": "codex"}, "prompt": "make a change", "task": {"id": 1},
                    "project_resources": [{"id": 9, "type": "github_repo"}],
                }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec", "AF_RUNTIME_CLI_CODEX_BIN": str(binary)}, protocol=protocol)

            events = [payload for path, payload in calls if path.endswith("/events")]
            self.assertTrue(any(row["type"] == "workspace" for row in events))
            self.assertTrue(any(row["type"] == "workspace_diff" and
                                "partial failure" in row["data"]["text"] for row in events))
            completion = next(payload for path, payload in calls if path.endswith("/complete"))
            self.assertEqual(completion["status"], "failed")
            complete_index = next(i for i, (path, _) in enumerate(calls) if path.endswith("/complete"))
            remove_index = next(i for i, (path, _) in enumerate(calls) if path == "remove_workspace")
            self.assertLess(complete_index, remove_index)

    def test_failed_project_run_keeps_worktree_when_diff_commit_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            checkout = root / "checkout"
            checkout.mkdir()
            binary = root / "codex-fails"
            binary.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(2)\n", encoding="utf-8")
            binary.chmod(0o700)
            calls = []
            workspace = SimpleNamespace(
                TaskWorkspaceLock=FakeTaskWorkspaceLock,
                prepare_workspace=lambda *_args, **_kwargs: {
                    "path": str(checkout), "branch": "agentflow/task-1-failed",
                    "mode": "worktree", "bare_repo": str(root / "repo.git"), "base_commit": "base456",
                    "commit": "base456", "resource_id": 9,
                },
                collect_changes=lambda _checkout: (_ for _ in ()).throw(RuntimeError("git commit failed")),
                remove_workspace=lambda _checkout: calls.append(("remove_workspace", None)),
            )

            def protocol(_api, path, payload, _headers):
                calls.append((path, payload))
                return {"ok": True, "status": "failed"} if path.endswith("/complete") else {"ok": True}

            with patch.dict("sys.modules", {"runtime_workspace": workspace}):
                executor.execute_claim("http://127.0.0.1", "exec-1", "secret", {
                    "run_id": "run-commit-failed", "run_token": "token", "fencing_token": 4,
                    "agent": {"runtime": "codex"}, "prompt": "make a change", "task": {"id": 1},
                    "project_resources": [{"id": 9, "type": "github_repo"}],
                }, env={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec", "AF_RUNTIME_CLI_CODEX_BIN": str(binary)}, protocol=protocol)

            self.assertFalse(any(path == "remove_workspace" for path, _ in calls))


if __name__ == "__main__":
    unittest.main()
