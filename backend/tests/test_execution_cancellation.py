import sys
import os
import shlex
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from services import runtime_exec
from tests._auth_harness import AuthHarness


class ExecutionCancellationTests(unittest.TestCase):
    def test_runtime_cli_respects_shorter_swarm_deadline(self):
        import time
        start = time.monotonic()
        with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
             patch.dict(config.RUNTIME_CMD_TEMPLATES, {
                 "codex": f'{sys.executable} -c "import time; time.sleep(10)" {{prompt}}'}), \
             self.assertRaisesRegex(runtime_exec.RuntimeExecError, "超时"):
            runtime_exec.execute("codex", "deadline", timeout_seconds=.2)
        self.assertLess(time.monotonic() - start, 2)

    def test_guard_rejects_provider_call_before_it_starts(self):
        from services.execution_control import execution_scope, invoke, ExecutionCancelled
        called = threading.Event()

        def guard():
            raise ExecutionCancelled("授权已撤回")

        with execution_scope(threading.Event()), self.assertRaisesRegex(ExecutionCancelled, "授权已撤回"):
            invoke(lambda: called.set(), guard=guard)
        self.assertFalse(called.is_set())

    def test_guard_stops_waiting_for_a_provider_after_resource_revocation(self):
        from services.execution_control import execution_scope, invoke, ExecutionCancelled
        started = threading.Event()
        release = threading.Event()
        checks = 0

        def guard():
            nonlocal checks
            checks += 1
            if checks >= 2:
                raise ExecutionCancelled("授权已撤回")

        def blocked_call():
            started.set()
            release.wait(5)
            return "迟到回复"

        try:
            with execution_scope(threading.Event()), self.assertRaisesRegex(ExecutionCancelled, "授权已撤回"):
                invoke(blocked_call, guard=guard)
            self.assertTrue(started.is_set())
        finally:
            release.set()

    def test_cancel_stops_waiting_for_blocked_provider(self):
        from services.execution_control import execution_scope, invoke, ExecutionCancelled
        stopped = threading.Event()
        release = threading.Event()
        timer = threading.Timer(.1, stopped.set)
        timer.start()
        start = time.monotonic()
        try:
            with execution_scope(stopped), self.assertRaises(ExecutionCancelled):
                invoke(lambda: release.wait(10))
            self.assertLess(time.monotonic() - start, 2)
        finally:
            release.set()
            timer.join()

    def test_cancel_terminates_real_cli_process(self):
        from services.execution_control import execution_scope, ExecutionCancelled
        stopped = threading.Event()
        timer = threading.Timer(.2, stopped.set)
        timer.start()
        start = time.monotonic()
        try:
            with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
                 patch.dict(config.RUNTIME_CMD_TEMPLATES, {"codex": f'{sys.executable} -c "import time; time.sleep(10)" {{prompt}}'}), \
                 execution_scope(stopped), self.assertRaises(ExecutionCancelled):
                runtime_exec.execute("codex", "hello")
            self.assertLess(time.monotonic() - start, 2)
        finally:
            timer.join()


class AgentRevocationRuntimeCancellationTests(AuthHarness, unittest.TestCase):
    def test_agent_revocation_kills_a_blocked_local_cli_and_fences_the_late_result(self):
        from services.execution_control import ExecutionCancelled, execution_scope, invoke
        from services.memory_run_snapshots import assert_execution_memory_current
        from services import collab_service
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.workspace import Workspace

        owner = self.client("root")
        caller = self.client("alice")
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        agent_response = owner.post("/api/agents", json={
            "name": "Revocable CLI Agent", "runtime": "codex",
            "model_name": "test-model", "workspace_id": workspace_id,
        })
        self.assertEqual(agent_response.status_code, 200, agent_response.text)
        agent_id = agent_response.json()["id"]
        self.assertEqual(owner.put(f"/api/agents/{agent_id}", json={
            "visibility": "public",
        }).status_code, 200)
        task_response = caller.post("/api/tasks", json={
            "title": "Block local CLI while access is revoked",
            "status": "todo", "triage_state": "triaged",
        })
        self.assertEqual(task_response.status_code, 200, task_response.text)
        task_id = task_response.json()["task"]["id"]
        task = self.db.query(WorkItem).filter_by(id=task_id).one()
        run = collab_service.record_run(
            self.db, task, "revoked-local-cli-run", status="running",
            agent_id=agent_id, originator_id="alice",
        )
        self.db.commit()

        with tempfile.TemporaryDirectory(prefix="agentflow-revocation-cli-") as directory:
            pid_file = Path(directory) / "pid"
            marker_file = Path(directory) / "started"
            script = (
                "import os,pathlib,time; "
                f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid())); "
                f"pathlib.Path({str(marker_file)!r}).write_text('started'); "
                "time.sleep(30)"
            )
            command = f"{shlex.quote(sys.executable)} -c {shlex.quote(script)} {{prompt}}"
            revoke = threading.Event()
            result = []
            errors = []
            caller_actor = {"id": "alice", "role": "member", "workspace_id": workspace_id}

            def current_authorization():
                assert_execution_memory_current(
                    agent_id=agent_id, agent_owner_id="root", caller_id="alice",
                    rsi_sources=[], memory_sources=[], actor=caller_actor,
                    db_bind=self.engine, check_identity=True,
                )

            def run_cli():
                try:
                    with execution_scope(revoke, task_run_id=run.run_id):
                        result.append(invoke(
                            lambda: runtime_exec.execute("codex", "blocking local CLI prompt"),
                            guard=current_authorization,
                        ))
                except BaseException as exc:  # capture the exact cancellation from the worker thread
                    errors.append(exc)

            with patch.object(config, "RUNTIME_EXEC_ENABLED", True), \
                 patch.object(config, "RUNTIME_CMD_TEMPLATES", {"codex": command}), \
                 patch.object(config, "RUNTIME_EXEC_TIMEOUT_SECONDS", 45):
                worker = threading.Thread(target=run_cli, daemon=True)
                worker.start()
                deadline = time.monotonic() + 8
                while not marker_file.exists() and worker.is_alive() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(marker_file.exists(), "local CLI subprocess did not reach its blocking point")
                pid = int(pid_file.read_text())
                self.db.query(Agent).filter_by(id=agent_id).update(
                    {"visibility": "private"}, synchronize_session=False,
                )
                self.db.commit()
                worker.join(timeout=4)
                self.assertFalse(worker.is_alive(), "permission revocation did not stop the local CLI wait")
                self.assertTrue(revoke.is_set(), "revocation guard did not signal the shared cancel event")

        self.assertEqual(len(result), 0, "a late CLI reply must not escape the revoked guard")
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], ExecutionCancelled)
        process_alive = True
        process_deadline = time.monotonic() + 2
        while process_alive and time.monotonic() < process_deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                process_alive = False
            else:
                time.sleep(.02)
        if process_alive:
            # Clean up a subprocess if the regression is present so a red test
            # never leaves a local CLI fixture running in the test environment.
            try:
                os.killpg(pid, 9)
            except ProcessLookupError:
                pass
        self.assertFalse(process_alive, "revoked CLI subprocess remained alive after the run stopped")
        self.db.expire_all()
        current_run = self.db.query(WorkItemRun).filter_by(run_id=run.run_id).one()
        self.assertIsNotNone(current_run.cancel_requested_at)
        self.assertEqual(current_run.cancel_reason, "context_revoked")
