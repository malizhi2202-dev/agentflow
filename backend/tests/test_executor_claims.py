"""Authenticated remote task claims preserve task caller identity and lease fencing."""
import hashlib
import unittest
from unittest.mock import patch
import datetime
import json
import threading
import time

from tests._auth_harness import AuthHarness


class ExecutorClaimTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        import routes.runtimes_api as runtimes_api
        self._runtime_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        self._runtime_patch.start()
        self.alice_client = self.client("alice")
        self.bob_client = self.client("bob")
        self.alice_executor = self.alice_client.post(
            "/api/runtimes/executors", json={"name": "Alice DSh"}).json()
        self.bob_executor = self.bob_client.post(
            "/api/runtimes/executors", json={"name": "Bob Codex"}).json()
        from models.agent import Agent
        from models.runtime_registry import RuntimeRegistry
        from services.collab_service import create_item, record_run
        from time_utils import utcnow

        executor = self.alice_executor["executor"]
        self.runtime = RuntimeRegistry(
            machine_id=executor["machine_id"], machine_name=executor["name"],
            cli="dsh", protocol_family="stdio", capabilities_json='["task_execute"]',
            executor_id=executor["id"], owner_id="alice", visibility="private",
            last_seen=utcnow(),
        )
        self.db.add(self.runtime)
        self.db.flush()
        self.agent = Agent(owner_id="alice", name="Bound DSh", runtime="dsh",
                           model_provider="cli", model_name="headless", api_key_encrypted="",
                           runtime_registry_id=self.runtime.id, status="standby")
        self.db.add(self.agent)
        self.db.flush()
        self.item = create_item(self.db, creator="alice", title="远程执行测试",
                                assignee_kind="agent", assignee_id=str(self.agent.id),
                                status="todo", triage_state="triaged")
        self.run = record_run(self.db, self.item, "executor-run-1", agent_id=self.agent.id)
        self.run.originator_id = "alice"
        self.db.commit()

    def tearDown(self):  # noqa: N802
        self._runtime_patch.stop()
        super().tearDown()

    def _auth(self, result):
        return {"X-Executor-ID": result["executor"]["id"],
                "X-Executor-Token": result["token"]}

    def test_duplicate_task_claim_does_not_deadlock_running_heartbeat(self):
        from sqlalchemy import event
        from models.collab import WorkItemRun, WorkItemRunLease
        from services.task_execution_policy import save_policy
        from time_utils import utcnow
        self.run.status='cancelled'
        self.db.commit()
        save_policy(self.db,self.item,{'effects':[{'kind':'cache','scope':['app','test'],'access':'read'}]})
        from services.collab_service import record_run
        record_run(self.db,self.item,'heartbeat-owner',agent_id=self.agent.id,originator_id='alice')
        self.db.commit()
        first=self.alice_client.post('/api/executor/claim',headers=self._auth(self.alice_executor)).json()['claim']
        run_id=first['run_id']
        self.db.add(WorkItemRun(work_item_id=self.item.id,run_id='duplicate-queued',
            agent_id=self.agent.id,status='queued',originator_id='alice'))
        self.db.commit()
        lease_held, slot_requested=threading.Event(),threading.Event()
        errors=[]
        def observe(conn,cursor,statement,parameters,context,many):
            if ('FROM work_item_run_leases' in statement and 'work_item_run_leases.work_item_id =' in statement
                    and 'FOR UPDATE' in statement):
                slot_requested.set()
        def pulse():
            db=self.Session()
            try:
                db.query(WorkItemRunLease).filter_by(run_id=run_id).with_for_update().one()
                lease_held.set()
                if not slot_requested.wait(15): raise RuntimeError('claim did not request slot')
                db.query(WorkItemRun).filter_by(run_id=run_id).update({'heartbeat_at':utcnow()})
                db.commit()
            except Exception as exc: errors.append(exc)
            finally: db.close()
        worker=threading.Thread(target=pulse)
        event.listen(self.engine,'before_cursor_execute',observe)
        try:
            worker.start()
            self.assertTrue(lease_held.wait(10))
            response=self.alice_client.post('/api/executor/claim',headers=self._auth(self.alice_executor))
            worker.join(20)
        finally:
            event.remove(self.engine,'before_cursor_execute',observe)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors,[])
        self.assertEqual(response.status_code,200,response.text)
        self.assertIsNone(response.json()['claim'])

    def test_transient_identity_database_failure_never_cancels_task(self):
        from sqlalchemy.exc import TimeoutError
        from services.executor_queue import _caller_and_task
        with patch('services.memory_run_snapshots._current_actor',side_effect=TimeoutError('pool busy')):
            with self.assertRaises(TimeoutError):
                _caller_and_task(self.db,self.run,self.item,self.agent)
        self.db.refresh(self.run)
        self.assertEqual(self.run.status,'queued')

    def test_same_project_disjoint_sandbox_directories_can_claim_concurrently(self):
        from models.project import Project
        from models.project_resource import ProjectResource
        from services.collab_service import create_item, record_run
        from services.task_execution_policy import save_policy
        self.agent.runtime, self.runtime.cli = 'codex','codex'
        self.runtime.capabilities_json = '["task_execute_v1","local_directory_v1","bounded_directory_write_v1"]'
        project=Project(owner_id='alice',name='scoped parallel')
        self.db.add(project);self.db.flush()
        self.db.add(ProjectResource(project_id=project.id,type='local_directory',url='D:/scoped',
            executor_id=self.alice_executor['executor']['id'],execution_mode='in_place',created_by='alice'))
        self.item.project_id=project.id
        self.run.status='cancelled';self.db.commit()
        save_policy(self.db,self.item,{'effects':[{'kind':'file','scope':['backend/main.py'],'access':'write'}]})
        self.db.commit()
        record_run(self.db,self.item,'bounded-backend',agent_id=self.agent.id)
        first=self.alice_client.post('/api/executor/claim',headers=self._auth(self.alice_executor)).json()['claim']
        self.assertEqual(first['execution_write_scope'],{'subdirectory':'backend'})
        for name,path in [('frontend','frontend/src/App.tsx'),('root','README.md')]:
            task=create_item(self.db,creator='alice',title=name,project_id=project.id,
                assignee_kind='agent',assignee_id=str(self.agent.id),status='todo',triage_state='triaged')
            save_policy(self.db,task,{'effects':[{'kind':'file','scope':[path],'access':'write'}]})
            self.db.commit()
            record_run(self.db,task,'bounded-'+name,agent_id=self.agent.id)
        second=self.alice_client.post('/api/executor/claim',headers=self._auth(self.alice_executor)).json()['claim']
        self.assertEqual(second['run_id'],'bounded-frontend')
        self.assertEqual(second['execution_write_scope'],{'subdirectory':'frontend'})
        self.assertIsNone(self.alice_client.post('/api/executor/claim',headers=self._auth(self.alice_executor)).json()['claim'])

    def test_progress_failure_never_loses_claim_credentials_and_remains_retryable(self):
        from models.execution_progress_outbox import ExecutionProgressOutbox
        from models.collab import WorkItemRunLease
        with patch('services.task_group_progress.publish', side_effect=RuntimeError('notification unavailable')):
            response = self.alice_client.post('/api/executor/claim',headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code,200,response.text)
        claim = response.json()['claim']
        self.assertTrue(claim['run_token'])
        self.assertEqual(claim['run_id'],self.run.run_id)
        self.db.expire_all()
        self.assertIsNotNone(self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).first())
        pending = self.db.get(ExecutionProgressOutbox,self.run.run_id)
        self.assertIsNotNone(pending)
        self.assertEqual(pending.attempts,1)

    def test_shared_directory_waits_without_blocking_another_project(self):
        from models.project import Project
        from models.project_resource import ProjectResource
        from services.collab_service import create_item, record_run
        self.runtime.capabilities_json = '["task_execute_v1","local_directory_v1"]'
        executor_id = self.alice_executor['executor']['id']
        projects = [Project(owner_id='alice', name=name) for name in ('shared', 'independent')]
        self.db.add_all(projects)
        self.db.flush()
        for project, directory in zip(projects, ('D:/project-a', 'D:/project-b')):
            self.db.add(ProjectResource(project_id=project.id, type='local_directory', url=directory,
                executor_id=executor_id, execution_mode='in_place', created_by='alice'))
        self.item.project_id = projects[0].id
        self.db.commit()
        first = self.alice_client.post('/api/executor/claim', headers=self._auth(self.alice_executor)).json()['claim']
        self.assertEqual(first['run_id'], self.run.run_id)
        for index, project in enumerate(projects):
            item = create_item(self.db, creator='alice', title=f'Next{index}',
                assignee_kind='agent', assignee_id=str(self.agent.id), status='todo', triage_state='triaged')
            item.project_id = project.id
            self.db.commit()
            record_run(self.db, item, f'next-project-{index}', agent_id=self.agent.id)
        second = self.alice_client.post('/api/executor/claim', headers=self._auth(self.alice_executor)).json()['claim']
        self.assertEqual(second['run_id'], 'next-project-1')
        from models.collab import WorkItemRun
        blocked = self.db.query(WorkItemRun).filter_by(run_id='next-project-0').one()
        self.db.refresh(blocked)
        self.assertEqual(blocked.status, 'queued')
        self.assertIn('[write_scope_wait]', blocked.summary)
        from services.agent_chat_tools import _queue_feedback
        self.assertEqual(_queue_feedback(self.db, blocked)['state'], 'waiting_write_scope')

    def test_parallel_claims_use_current_read_for_shared_directory(self):
        from models.project import Project
        from models.project_resource import ProjectResource
        from services.collab_service import create_item, record_run
        from services import executor_queue
        from sqlalchemy.orm import sessionmaker
        from concurrent.futures import ThreadPoolExecutor
        import routes.runtimes_api as api
        self.runtime.capabilities_json = '["task_execute_v1","local_directory_v1"]'
        project = Project(owner_id='alice', name='race')
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectResource(project_id=project.id, type='local_directory', url='D:/race',
            executor_id=self.alice_executor['executor']['id'], execution_mode='in_place', created_by='alice'))
        self.item.project_id = project.id
        self.db.commit()
        item = create_item(self.db, creator='alice', title='Concurrent', assignee_kind='agent',
            assignee_id=str(self.agent.id), status='todo', triage_state='triaged')
        item.project_id = project.id
        self.db.commit()
        record_run(self.db, item, 'parallel-shared', agent_id=self.agent.id)
        barrier, lock, calls = threading.Barrier(2), threading.Lock(), []
        original = executor_queue._claim_prompt_is_current

        def synchronized(*args, **kwargs):
            result = original(*args, **kwargs)
            with lock:
                calls.append(1)
                first_pair = len(calls) <= 2
            if first_pair:
                barrier.wait(10)
            return result

        rr_session = sessionmaker(bind=self.engine.execution_options(isolation_level='REPEATABLE READ'))
        def claim():
            response = self.alice_client.post('/api/executor/claim', headers=self._auth(self.alice_executor))
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()['claim']
        with patch.object(api, 'SessionLocal', rr_session), patch.object(executor_queue, '_claim_prompt_is_current', side_effect=synchronized):
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _:claim(), range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)

    def test_long_poll_is_woken_by_committed_dispatch_signal(self):
        from services.dispatch_wakeup import signal
        from services import executor_queue
        from concurrent.futures import ThreadPoolExecutor
        queried, available = threading.Event(), threading.Event()

        def next_claim(*args):
            queried.set()
            return {'run_id':'committed-dispatch'} if available.is_set() else None

        with patch.object(executor_queue, 'claim_next', side_effect=next_claim):
            with ThreadPoolExecutor(1) as pool:
                future = pool.submit(self.alice_client.post, '/api/executor/claim?wait_seconds=5',
                                     headers=self._auth(self.alice_executor))
                self.assertTrue(queried.wait(3))
                available.set()
                signal.notify()
                response = future.result(timeout=3)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['claim']['run_id'], 'committed-dispatch')

    def test_exhausted_budget_is_visible_once_and_resumes_same_run_after_authorized_change(self):
        from models.execution_event import ExecutionEvent
        from services.agent_chat_tools import _queue_feedback
        self.agent.token_hard_limit = self.agent.total_tokens_used = 10
        self.db.commit()
        for _ in range(2):
            response = self.alice_client.post('/api/executor/claim', headers=self._auth(self.alice_executor))
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIsNone(response.json()['claim'])
        self.db.refresh(self.run)
        self.assertIn('[agent_token_budget_exhausted]', self.run.summary)
        self.assertEqual(_queue_feedback(self.db, self.run)['state'], 'agent_token_budget_exhausted')
        self.assertEqual(self.db.query(ExecutionEvent).filter_by(run_id=self.run.run_id, event_type='warning').count(), 1)
        self.agent.token_hard_limit = 20
        self.db.commit()
        resumed = self.alice_client.post('/api/executor/claim', headers=self._auth(self.alice_executor))
        self.assertIsNone(resumed.json()['claim'])  # Positive balance still needs handoff headroom.
        self.agent.token_hard_limit = 40000
        self.db.commit()
        resumed = self.alice_client.post('/api/executor/claim', headers=self._auth(self.alice_executor))
        self.assertIsNone(resumed.json()['claim'])  # Still below useful native execution floor.
        from services.token_budgets import NATIVE_MINIMUM
        self.agent.token_hard_limit = self.agent.total_tokens_used + NATIVE_MINIMUM
        self.db.commit()
        resumed = self.alice_client.post('/api/executor/claim', headers=self._auth(self.alice_executor))
        self.assertEqual(resumed.status_code, 200, resumed.text)
        self.assertEqual(resumed.json()['claim']['run_id'], self.run.run_id)
        self.db.refresh(self.run)
        self.assertNotIn('[agent_token_budget_exhausted]', self.run.summary)

    def test_admitted_checkpoint_does_not_replay_old_budget_wait_instruction(self):
        self.run.summary='[budget_handoff]\n已有真实文件，须先核对\n[hierarchical_budget_wait] 429: old budget wait'
        self.db.commit()
        response=self.alice_client.post('/api/executor/claim',headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code,200,response.text)
        claim=response.json()['claim']
        self.assertIsNotNone(claim)
        self.assertEqual(claim['context_epoch'],self.run.run_id)
        self.assertIn('已有真实文件，须先核对',claim['prompt'])
        self.assertNotIn('old budget wait',claim['prompt'])
        self.assertIn('上一轮的预算收尾或预算暂停指令不适用于本轮',claim['prompt'])
        self.assertIn('仍须遵守当前人类暂停或取消以及权限限制',claim['prompt'])

    def test_only_bound_executor_claims_and_receives_short_scoped_run_token(self):
        from models.declarative import ChangeLog
        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code, 200, response.text)
        claim = response.json()["claim"]
        self.assertEqual(claim["run_id"], self.run.run_id)
        self.assertEqual(claim["task"]["id"], self.item.id)
        self.assertEqual(claim["agent"]["id"], self.agent.id)
        self.assertEqual(claim["agent"]["custom_args"], [])
        self.assertEqual(claim["agent"]["custom_env"], {})
        self.assertEqual(claim["caller"]["id"], "alice")
        self.assertTrue(claim["run_token"])
        self.assertGreater(claim["fencing_token"], 0)
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "running")
        self.assertEqual(self.db.query(ChangeLog).filter_by(
            resource_type="run", resource_id=str(self.run.id), action="update",
        ).count(), 1)
        self.assertEqual(self.run.runtime_registry_id, self.runtime.id)
        from models.collab import WorkItemRunLease
        lease = self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).one()
        self.assertEqual(lease.executor_id, self.alice_executor["executor"]["id"])
        self.assertEqual(lease.run_token_digest,
                         hashlib.sha256(claim["run_token"].encode()).hexdigest())
        self.assertNotEqual(lease.run_token_digest, claim["run_token"])
        # Polling again must not issue the same run twice.
        second = self.alice_client.post("/api/executor/claim",
                                        headers=self._auth(self.alice_executor))
        self.assertEqual(second.status_code, 200, second.text)
        self.assertIsNone(second.json()["claim"])

    def test_remote_claim_prompt_uses_current_project_description(self):
        project = self.alice_client.post("/api/projects", json={
            "name": "Remote brief", "description": "STALE_REMOTE_PROJECT_BRIEF",
        })
        self.assertEqual(project.status_code, 200, project.text)
        project_id = project.json()["id"]
        self.item.project_id = project_id
        self.db.commit()
        changed = self.alice_client.put(f"/api/projects/{project_id}", json={
            "description": "CURRENT_REMOTE_PROJECT_BRIEF",
        })
        self.assertEqual(changed.status_code, 200, changed.text)

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code, 200, response.text)
        claim = response.json()["claim"]
        self.assertEqual(claim["run_id"], self.run.run_id)
        self.assertIn("项目描述：CURRENT_REMOTE_PROJECT_BRIEF", claim["prompt"])
        self.assertNotIn("STALE_REMOTE_PROJECT_BRIEF", claim["prompt"])

    def test_remote_claim_discards_description_changed_during_prompt_render(self):
        from models.collab import WorkItemRunLease
        from models.project import Project
        from models.runtime_executor import RuntimeExecutor
        from services import executor_queue

        project = Project(owner_id="alice", name="Concurrent brief", description="OLD_BRIEF")
        self.db.add(project)
        self.db.flush()
        self.item.project_id = project.id
        self.db.commit()
        executor = self.db.get(RuntimeExecutor, self.alice_executor["executor"]["id"])
        original_render = executor_queue._run_prompt
        rendered = 0

        def render_then_edit(*args, **kwargs):
            nonlocal rendered
            prompt = original_render(*args, **kwargs)
            rendered += 1
            if rendered == 1:
                other = self.Session()
                try:
                    other.query(Project).filter_by(id=project.id).update({
                        "description": "NEW_BRIEF",
                    })
                    other.commit()
                finally:
                    other.close()
            return prompt

        with patch.object(executor_queue, "_run_prompt", side_effect=render_then_edit):
            claim = executor_queue.claim_next(self.db, executor)

        self.assertIsNone(claim)
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(
            run_id=self.run.run_id).count(), 0)

    def test_remote_claim_omits_empty_project_description(self):
        from models.project import Project

        project = Project(owner_id="alice", name="No description", description="   ")
        self.db.add(project)
        self.db.flush()
        self.item.project_id = project.id
        self.db.commit()

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code, 200, response.text)
        prompt = response.json()["claim"]["prompt"]
        self.assertIn("当前项目：No description", prompt)
        self.assertNotIn("项目描述：", prompt)

    def test_remote_result_is_discarded_when_project_description_changes_in_flight(self):
        from models.project import Project

        project = Project(owner_id="alice", name="Mutable brief", description="ORIGINAL_BRIEF")
        self.db.add(project)
        self.db.flush()
        self.item.project_id = project.id
        self.db.commit()
        claimed = self.alice_client.post("/api/executor/claim",
                                         headers=self._auth(self.alice_executor))
        self.assertEqual(claimed.status_code, 200, claimed.text)
        claim = claimed.json()["claim"]
        self.assertIn("ORIGINAL_BRIEF", claim["prompt"])
        changed = self.alice_client.put(f"/api/projects/{project.id}", json={
            "description": "REVOKED_BRIEF",
        })
        self.assertEqual(changed.status_code, 200, changed.text)

        headers = self._auth(self.alice_executor) | {
            "X-Run-Token": claim["run_token"],
            "X-Fencing-Token": str(claim["fencing_token"]),
        }
        beat = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/heartbeat", headers=headers)
        self.assertEqual(beat.status_code, 200, beat.text)
        self.assertTrue(beat.json()["cancel_requested"])
        late = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/complete", headers=headers,
            json={"status": "succeeded", "summary": "STALE_PROJECT_RESULT"},
        )
        self.assertEqual(late.status_code, 200, late.text)
        self.assertEqual(late.json()["status"], "cancelled")
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.run.cancel_reason, "context_revoked")
        self.assertNotIn("STALE_PROJECT_RESULT", self.run.summary or "")

    def test_profile_backed_claim_contains_server_resolved_launch_spec(self):
        from models.workspace import Workspace
        from models.runtime_registry import RuntimeRegistry
        from models.runtime_executor import RuntimeExecutor
        from services import runtime_registry

        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        profile_response = self.client("root").post(
            f"/api/workspaces/{workspace_id}/runtime-profiles", json={
                "display_name": "Alice managed DSh", "runtime_type": "dsh",
                "command_name": "company-dsh", "fixed_args": ["--profile", "workspace"],
            })
        self.assertEqual(profile_response.status_code, 201, profile_response.text)
        profile_id = profile_response.json()["id"]
        runtime_registry.report(self.db, "alice", {"runtimes": [{
            "cli": "dsh", "protocol_family": "dsh", "profile_id": profile_id,
            "binary_path": "/opt/agentflow/company-dsh",
            "capabilities": ["task_execute_v1"],
        }]}, executor_id=self.alice_executor["executor"]["id"])
        profile_runtime = self.db.query(RuntimeRegistry).filter_by(profile_id=profile_id).one()
        self.agent.workspace_id = workspace_id
        self.agent.runtime_profile_id = profile_id
        self.agent.runtime_registry_id = None
        self.db.commit()
        executor = self.db.query(RuntimeExecutor).filter_by(
            id=self.alice_executor["executor"]["id"],
        ).one()
        from services.executor_queue import claim_next
        claim = claim_next(self.db, executor)
        self.assertIsNotNone(claim)
        self.assertEqual(claim["agent"]["runtime_profile"], {
            "id": profile_id, "workspace_id": workspace_id,
            "runtime_type": "dsh", "protocol_family": "dsh",
            "command_name": "company-dsh", "binary_path": "/opt/agentflow/company-dsh",
            "fixed_args": ["--profile", "workspace"],
        })
        from models.workspace_runtime_profile import WorkspaceRuntimeProfile
        profile = self.db.query(WorkspaceRuntimeProfile).filter_by(id=profile_id).one()
        profile.fixed_args = ["--profile", "changed"]
        self.db.commit()
        heartbeat = self.alice_client.post(
            f"/api/executor/runs/{claim['run_id']}/heartbeat",
            headers={**self._auth(self.alice_executor),
                     "X-Run-Token": claim["run_token"],
                     "X-Fencing-Token": str(claim["fencing_token"])},
        )
        self.assertEqual(heartbeat.status_code, 200, heartbeat.text)
        self.assertTrue(heartbeat.json()["cancel_requested"])

    def test_remote_claim_waits_for_workspace_teardown_lock(self):
        from sqlalchemy.orm import sessionmaker
        from models.runtime_executor import RuntimeExecutor
        from models.workspace import Workspace
        from services import executor_queue
        from services import collab_service

        workspace = Workspace(name="远程认领删除并发", slug="remote-claim-delete-race",
                              created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        from models.workspace import WorkspaceMember
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        self.run.status = "succeeded"
        self.db.commit()
        item = collab_service.create_item(
            self.db, creator="alice", title="删除期间远程任务认领",
            assignee_kind="agent", assignee_id=str(self.agent.id),
            workspace_id=workspace.id, status="todo", triage_state="triaged",
        )
        run = collab_service.record_run(
            self.db, item, "executor-workspace-delete-race", agent_id=self.agent.id,
            originator_id="alice",
        )
        workspace_id, item_id = workspace.id, item.id
        self.db.commit()
        self.db.rollback()
        workspace = self.db.query(Workspace).filter_by(id=workspace_id).with_for_update().one()
        session_factory = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        started, ready_to_claim, lock_requested, completed = (
            threading.Event(), threading.Event(), threading.Event(), threading.Event())
        outcome: list[object] = []
        executor_id = self.alice_executor["executor"]["id"]

        def claim():
            db = session_factory()
            try:
                executor = db.get(RuntimeExecutor, executor_id)
                started.set()
                outcome.append(executor_queue.claim_next(db, executor))
            except Exception as exc:
                outcome.append(exc)
            finally:
                db.close()
                completed.set()

        thread = threading.Thread(target=claim, daemon=True)
        original_prompt_check = executor_queue._claim_prompt_is_current
        from services import workspaces as workspace_service
        original_workspace_lock = workspace_service.lock_workspace_for_admission

        def mark_ready(*args, **kwargs):
            result = original_prompt_check(*args, **kwargs)
            ready_to_claim.set()
            return result

        def track_workspace_lock(db, target_workspace_id):
            lock_requested.set()
            return original_workspace_lock(db, target_workspace_id)

        try:
            with patch.object(executor_queue, "_claim_prompt_is_current", side_effect=mark_ready), \
                 patch.object(workspace_service, "lock_workspace_for_admission",
                              side_effect=track_workspace_lock):
                thread.start()
                self.assertTrue(started.wait(timeout=2))
                self.assertTrue(ready_to_claim.wait(timeout=10), "claim did not reach the final claim check")
                self.assertTrue(lock_requested.wait(timeout=3),
                                "remote claim skipped the workspace admission fence")
                completed.wait(timeout=2)
                self.assertFalse(completed.is_set(), "remote task claim must wait behind workspace teardown lock")
                from sqlalchemy import text
                self.db.execute(text("DELETE FROM work_item_run_leases WHERE work_item_id=:id"),
                                {"id": item_id})
                self.db.execute(text("DELETE FROM work_item_runs WHERE work_item_id=:id"),
                                {"id": item_id})
                for table in ("inbox_items", "work_item_comments", "work_item_status_events",
                              "work_item_subscriptions", "work_item_action_receipts",
                              "work_item_label_links", "work_item_property_values"):
                    self.db.execute(text(f"DELETE FROM {table} WHERE work_item_id=:id"),
                                    {"id": item_id})
                self.db.execute(text("DELETE FROM scheduler_queue WHERE task_id=:id"),
                                {"id": str(item_id)})
                self.db.execute(text("DELETE FROM work_items WHERE id=:id"), {"id": item_id})
                self.db.execute(text("DELETE FROM task_status_catalog WHERE workspace_id=:id"),
                                {"id": workspace_id})
                self.db.execute(text("DELETE FROM workspace_members WHERE workspace_id=:id"),
                                {"id": workspace_id})
                self.db.execute(text("DELETE FROM workspaces WHERE id=:id"), {"id": workspace_id})
                self.db.commit()
        finally:
            self.db.rollback()
            thread.join(timeout=10)

        self.assertFalse(thread.is_alive(), "remote task claim did not resolve after workspace lock release")
        self.assertEqual(len(outcome), 1)
        self.assertIsNone(outcome[0])
        self.db.expire_all()
        self.assertIsNone(self.db.get(Workspace, workspace_id))

    def test_remote_executor_can_claim_comment_followup_for_completed_task(self):
        self.item.status = "done"
        self.run.run_id = f"assignee-comment-123-{self.agent.id}"
        self.run.summary = "负责人评论触发"
        self.db.commit()

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["claim"]["run_id"], self.run.run_id)

    def test_prompt_build_failure_leaves_run_queued_without_remote_lease(self):
        from models.collab import WorkItemRunLease
        from models.runtime_executor import RuntimeExecutor
        from services import executor_queue

        executor = self.db.query(RuntimeExecutor).filter_by(
            id=self.alice_executor["executor"]["id"]).one()
        with patch.object(executor_queue, "_run_prompt",
                          side_effect=RuntimeError("source resolver failed")):
            with self.assertRaisesRegex(RuntimeError, "source resolver failed"):
                executor_queue.claim_next(self.db, executor)

        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")
        self.assertIsNone(self.run.executor_id)
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(
            run_id=self.run.run_id).count(), 0)
        self.assertEqual(self.item.status, "todo")

    def test_claim_cancels_queued_run_after_caller_workspace_revocation(self):
        from models.workspace import WorkspaceMember
        from services import executor_queue
        from models.runtime_executor import RuntimeExecutor

        workspace_id = self.item.workspace_id
        self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="alice",
        ).delete(synchronize_session=False)
        self.db.commit()
        executor = self.db.get(RuntimeExecutor, self.alice_executor["executor"]["id"])

        self.assertIsNone(executor_queue.claim_next(self.db, executor))

        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.run.cancel_reason, "context_revoked")
        self.assertIsNotNone(self.run.finished_at)

    def test_project_task_claim_preserves_selected_workspace_for_context(self):
        from models.collab import WorkItemRun
        from models.project import Project
        from models.runtime_executor import RuntimeExecutor
        from models.workspace import Workspace, WorkspaceMember
        from services import collab_service, executor_queue

        workspace = Workspace(name="Alice 任务工作区", slug="remote-project-task-workspace",
                              created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        project = Project(owner_id="alice", workspace_id=workspace.id,
                          name="远程执行项目", requirement_raw="项目上下文应可读取")
        self.db.add(project)
        self.db.flush()
        self.run.status = "succeeded"
        item = collab_service.create_item(
            self.db, creator="alice", title="第二工作区项目任务",
            assignee_kind="agent", assignee_id=str(self.agent.id),
            project_id=project.id, workspace_id=workspace.id,
            status="todo", triage_state="triaged",
        )
        run = collab_service.record_run(
            self.db, item, "executor-project-workspace-run", agent_id=self.agent.id,
            originator_id="alice",
        )
        executor = self.db.get(RuntimeExecutor, self.alice_executor["executor"]["id"])

        claim = executor_queue.claim_next(self.db, executor)

        self.assertIsNotNone(claim)
        self.assertEqual(claim["run_id"], run.run_id)
        self.assertIn("项目上下文应可读取", claim["prompt"])
        self.db.refresh(run)
        self.assertEqual(run.status, "running")
        self.assertNotEqual(run.cancel_reason, "context_revoked")

    def test_claim_rechecks_prompt_sources_after_render_before_returning_prompt(self):
        """A source revoked after prompt render must never be returned in the claim."""
        from models.agent_tool import AgentTool
        from models.collab import WorkItemRunLease
        from models.runtime_executor import RuntimeExecutor
        from models.tool import Tool
        from services import executor_queue

        skill = Tool(owner_id="alice", type="skill", name="claim race skill",
                     content_md="CLAIM_RACE_PRIVATE_SKILL", status="active",
                     visibility="private")
        self.db.add(skill)
        self.db.flush()
        mount = AgentTool(agent_id=self.agent.id, tool_id=skill.id)
        self.db.add(mount)
        self.db.commit()

        executor = self.db.get(RuntimeExecutor, self.alice_executor["executor"]["id"])
        original_render = executor_queue._run_prompt
        rendered = 0

        def render_then_revoke(*args, **kwargs):
            nonlocal rendered
            prompt = original_render(*args, **kwargs)
            rendered += 1
            if rendered == 1:
                other = self.Session()
                try:
                    other.query(AgentTool).filter_by(
                        agent_id=self.agent.id, tool_id=skill.id,
                    ).delete(synchronize_session=False)
                    other.commit()
                finally:
                    other.close()
            return prompt

        with patch.object(executor_queue, "_run_prompt", side_effect=render_then_revoke):
            claim = executor_queue.claim_next(self.db, executor)

        self.assertIsNone(claim)
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")
        self.assertIsNone(self.run.executor_id)
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(
            run_id=self.run.run_id).count(), 0)
        self.assertEqual(self.item.status, "todo")

    def test_bound_claim_carries_agent_model_and_runtime_options_without_api_key(self):
        self.agent.model_name = "codex-model-7"
        self.agent.thinking_level = "high"
        self.agent.service_tier = "priority"
        self.agent.custom_args = ["--reasoning-effort", "low"]
        self.agent.custom_env = {"PROVIDER_TOKEN": "claim-only-secret"}
        self.db.commit()

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))

        self.assertEqual(response.status_code, 200, response.text)
        claim = response.json()["claim"]
        self.assertEqual(claim["agent"]["model_name"], "codex-model-7")
        self.assertEqual(claim["agent"]["thinking_level"], "high")
        self.assertEqual(claim["agent"]["service_tier"], "priority")
        self.assertEqual(claim["agent"]["custom_args"], ["--reasoning-effort", "low"])
        self.assertEqual(claim["agent"]["custom_env"], {"PROVIDER_TOKEN": "claim-only-secret"})
        self.assertNotIn("api_key", claim["agent"])

    def test_deleted_task_keeps_remote_cancel_lease_until_executor_acknowledges(self):
        claimed = self.alice_client.post("/api/executor/claim",
                                         headers=self._auth(self.alice_executor)).json()["claim"]
        deleted = self.alice_client.delete(f"/api/tasks/{self.item.id}")
        self.assertEqual(deleted.status_code, 204, deleted.text)
        from models.collab import WorkItemRunLease
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).count(), 1)

        headers = {**self._auth(self.alice_executor),
                   "X-Run-Token": claimed["run_token"],
                   "X-Fencing-Token": str(claimed["fencing_token"])}
        heartbeat = self.alice_client.post(f"/api/executor/runs/{self.run.run_id}/heartbeat",
                                           headers=headers)
        self.assertEqual(heartbeat.status_code, 200, heartbeat.text)
        self.assertTrue(heartbeat.json()["cancel_requested"])
        ack = self.alice_client.post(f"/api/executor/runs/{self.run.run_id}/cancel-ack",
                                     headers=headers)
        self.assertEqual(ack.status_code, 200, ack.text)
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).count(), 0)

    def test_remote_claim_prompt_contains_each_coalesced_comment_input(self):
        from services.collab_service import add_comment
        first = add_comment(self.db, self.item, "alice", "远程合并输入一")
        second = add_comment(self.db, self.item, "alice", "远程合并输入二")
        self.run.trigger_comment_ids_json = json.dumps([
            first["comment"]["id"], second["comment"]["id"],
        ])
        self.db.commit()

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))

        self.assertEqual(response.status_code, 200, response.text)
        prompt = response.json()["claim"]["prompt"]
        self.assertIn("远程合并输入一", prompt)
        self.assertIn("远程合并输入二", prompt)

    def test_other_user_and_same_owner_unbound_executor_cannot_claim_run(self):
        """An online executor still only receives runs bound to its exact identity."""
        from models.runtime_registry import RuntimeRegistry
        from time_utils import utcnow

        # Bob has a valid executor credential, but it must not disclose Alice's
        # task or move its queued run into a lease.
        bob_claim = self.bob_client.post("/api/executor/claim",
                                         headers=self._auth(self.bob_executor))
        self.assertEqual(bob_claim.status_code, 200, bob_claim.text)
        self.assertIsNone(bob_claim.json()["claim"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")
        from models.collab import WorkItemRunLease
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).count(), 0)

        # Even another online executor owned by Alice cannot claim an Agent
        # explicitly bound to Alice's first machine.
        second = self.alice_client.post(
            "/api/runtimes/executors", json={"name": "Alice second workstation"}).json()
        second_executor = second["executor"]
        self.db.add(RuntimeRegistry(
            machine_id=second_executor["machine_id"], machine_name=second_executor["name"],
            cli="dsh", protocol_family="stdio", capabilities_json='["task_execute_v1"]',
            executor_id=second_executor["id"], owner_id="alice", visibility="private",
            last_seen=utcnow(),
        ))
        self.db.commit()
        second_claim = self.alice_client.post("/api/executor/claim",
                                              headers=self._auth(second))
        self.assertEqual(second_claim.status_code, 200, second_claim.text)
        self.assertIsNone(second_claim.json()["claim"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).count(), 0)

        primary_claim = self.alice_client.post("/api/executor/claim",
                                               headers=self._auth(self.alice_executor))
        self.assertEqual(primary_claim.status_code, 200, primary_claim.text)
        self.assertEqual(primary_claim.json()["claim"]["run_id"], self.run.run_id)

    def test_remote_task_claim_includes_live_caller_authorized_skills_and_agent_memory(self):
        self._check_claim_skills(can_fetch=False)

    def test_remote_claim_fetches_skill_contents_only_on_demand(self):
        with open(self.users_file, encoding="utf-8") as src:
            data = json.load(src)
        alice = next(user for user in data["users"] if user["id"] == "alice")
        alice["custom_permissions"] = ["project:read"]
        with open(self.users_file, "w", encoding="utf-8") as dst:
            json.dump(data, dst)
        self._check_claim_skills(can_fetch=True)

    def _check_claim_skills(self, can_fetch):
        from models.agent_memory import AgentMemory
        from models.agent_tool import AgentTool
        from models.teams import Team, TeamAgentMember, TeamMember
        from models.tool import Tool

        skill = Tool(
            owner_id="alice", type="skill", name="Repository conventions",
            description="Repository-specific review rules",
            content_md="Always run the focused test suite and preserve public API compatibility.",
            files_json=[{"path": "references/TESTING.md",
                         "content": "Use pytest -q backend/tests/test_api.py for service changes."}],
            status="active", visibility="private",
        )
        self.db.add(skill)
        self.db.flush()
        self.db.add(AgentTool(agent_id=self.agent.id, tool_id=skill.id))
        self.db.add(AgentMemory(
            agent_id=self.agent.id, owner_id="alice", key="repo architecture",
            value="Use the backend/services package for service-layer changes.",
            memory_type="fact", priority=8,
        ))
        team = Team(slug="claim-context", name="Claim Context", owner_user_id="alice",
                    leader_agent_id=self.agent.id,
                    instructions="Summarize member work before reporting to the owner.")
        self.db.add(team)
        self.db.flush()
        self.db.add_all([
            TeamMember(team_id=team.id, user_id="alice", role="owner"),
            TeamAgentMember(team_id=team.id, agent_id=self.agent.id, role="leader"),
        ])
        self.item.team_id = str(team.id)
        self.item.title = "Refactor repository architecture"
        self.item.description = "Move the repo architecture helper into the service layer."
        self.db.commit()

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code, 200, response.text)
        prompt = response.json()["claim"]["prompt"]
        self.assertIn("Repository conventions", prompt)
        self.assertIn("references/TESTING.md", prompt)
        self.assertIn("repo architecture", prompt)
        self.assertIn("backend/services package", prompt)
        self.assertIn("Summarize member work", prompt)
        self.assertIn("<team_actions>", prompt)
        if not can_fetch:
            self.assertNotIn("read_skill_file", prompt)
            self.assertIn("Always run the focused test suite", prompt)
            self.assertIn("pytest -q backend/tests/test_api.py", prompt)
            return
        self.assertNotIn("Always run the focused test suite", prompt)
        self.assertNotIn("pytest -q backend/tests/test_api.py", prompt)
        claim = response.json()["claim"]
        self.assertIn("read_skill_file", [tool["name"] for tool in claim["tool_catalog"]])
        for path, expected in (("SKILL.md", skill.content_md),
                               ("references/TESTING.md", skill.files_json[0]["content"])):
            result = self.alice_client.post(
                f"/api/executor/runs/{self.run.run_id}/tools",
                headers={"X-Run-Token": claim["run_token"],
                         "X-Fencing-Token": str(claim["fencing_token"])},
                json={"name": "read_skill_file", "arguments": {"skill_id": skill.id, "path": path}})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["result"]["content"], expected)

    def test_claim_provides_caller_scoped_tool_catalog_and_run_tool_rechecks_caller(self):
        catalog = [{"name": "list_projects", "description": "列项目", "mode": "read",
                    "parameters": {"type": "object", "properties": {}, "required": []}}]
        with patch("services.agent_chat_tools.capabilities", return_value=catalog):
            claim_response = self.alice_client.post(
                "/api/executor/claim", headers=self._auth(self.alice_executor))
        self.assertEqual(claim_response.status_code, 200, claim_response.text)
        claim = claim_response.json()["claim"]
        self.assertEqual(claim["tool_catalog"], catalog)
        self.assertNotIn('"properties"', claim["prompt"])
        headers = {**self._auth(self.alice_executor),
                   "X-Run-Token": claim["run_token"],
                   "X-Fencing-Token": str(claim["fencing_token"])}
        with patch("services.agent_chat_tools.capabilities", return_value=catalog), \
                patch("services.agent_chat_tools.execute",
                   return_value={"projects": [{"id": 1, "name": "Alice project"}]}) as execute:
            result = self.alice_client.post(
                f"/api/executor/runs/{self.run.run_id}/tools",
                headers=headers, json={"name": "list_projects", "arguments": {}})
            delegated = self.alice_client.post(
                f"/api/executor/runs/{self.run.run_id}/tools",
                headers={"X-Run-Token": claim["run_token"],
                         "X-Fencing-Token": str(claim["fencing_token"])},
                json={"name": "list_projects", "arguments": {}})
            from fastapi.testclient import TestClient
            anonymous = TestClient(self._app, client=("127.0.0.1", 50001))
            try:
                no_cookie = anonymous.post(
                    f"/api/executor/runs/{self.run.run_id}/tools",
                    headers={"X-Run-Token": claim["run_token"],
                             "X-Fencing-Token": str(claim["fencing_token"])},
                    json={"name": "list_projects", "arguments": {}})
            finally:
                anonymous.close()
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["result"]["projects"][0]["name"], "Alice project")
        self.assertEqual(execute.call_args.kwargs["user"]["id"], "alice")
        self.assertEqual(delegated.status_code, 200, delegated.text)
        self.assertEqual(delegated.json()["result"]["projects"][0]["name"], "Alice project")
        self.assertEqual(no_cookie.status_code, 200, no_cookie.text)
        denied = self.bob_client.post(
            f"/api/executor/runs/{self.run.run_id}/tools",
            headers={**self._auth(self.bob_executor), "X-Run-Token": claim["run_token"],
                     "X-Fencing-Token": str(claim["fencing_token"])},
            json={"name": "list_projects", "arguments": {}})
        self.assertIn(denied.status_code, (401, 404, 409))

    def test_cancelled_project_run_branch_is_attached_to_the_next_claim(self):
        from models.collab import WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.project import Project
        from models.project_resource import ProjectResource
        from services.collab_service import record_run
        from time_utils import utcnow

        project = Project(owner_id="alice", name="source project")
        self.db.add(project)
        self.db.flush()
        resource = ProjectResource(project_id=project.id, type="github_repo",
                                   url="https://github.com/example/repo.git", ref="main",
                                   default_branch_hint="main", created_by="alice")
        self.db.add(resource)
        self.db.flush()
        self.item.project_id = project.id
        self.run.status = "cancelled"
        self.run.executor_id = self.alice_executor["executor"]["id"]
        self.run.finished_at = utcnow()
        self.db.add(ExecutionEvent(
            run_id=self.run.run_id, sequence=1, event_type="workspace_checkpoint",
            payload_json=json.dumps({"branch": "agentflow/task-1-first", "commit": "a" * 40,
                                     "base_commit": "b" * 40, "source_commit": "c" * 40,
                                     "resource_id": resource.id}),
        ))
        next_run = record_run(self.db, self.item, "executor-run-next", agent_id=self.agent.id,
                              originator_id="alice")
        self.db.commit()
        self.assertEqual(self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id, event_type="workspace_checkpoint").count(), 1)
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.run.executor_id, self.alice_executor["executor"]["id"])
        self.assertIsNone(self.db.query(WorkItemRun.id).filter(
            WorkItemRun.work_item_id == self.item.id, WorkItemRun.id != next_run.id,
            WorkItemRun.status.in_(("queued", "running"))).first())
        self.assertIsNotNone(self.db.query(ExecutionEvent.payload_json)
                             .join(WorkItemRun, WorkItemRun.run_id == ExecutionEvent.run_id)
                             .filter(WorkItemRun.work_item_id == self.item.id,
                                     WorkItemRun.executor_id == self.alice_executor["executor"]["id"],
                                     WorkItemRun.status.in_(("succeeded", "failed", "cancelled")),
                                     ExecutionEvent.event_type == "workspace_checkpoint").first())
        saved_workspace = json.loads(self.db.query(ExecutionEvent.payload_json)
                                     .filter_by(run_id=self.run.run_id,
                                                event_type="workspace_checkpoint").one()[0])
        self.assertEqual(saved_workspace["resource_id"], resource.id)

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code, 200, response.text)
        claim = response.json()["claim"]
        self.assertEqual(claim["run_id"], next_run.run_id)
        self.assertEqual(claim["project_resources"], [{
            "id": resource.id, "type": "github_repo", "url": resource.url,
            "ref": "main", "default_branch_hint": "main", "executor_id": None,
            "execution_mode": "in_place",
        }])
        self.assertEqual(claim["workspace_resume"], {
            "branch": "agentflow/task-1-first", "commit": "a" * 40,
            "base_commit": "b" * 40, "source_commit": "c" * 40,
        }, claim)

    def test_multi_repository_claim_resumes_every_repository_from_latest_run(self):
        from models.execution_event import ExecutionEvent
        from models.project import Project
        from models.project_resource import ProjectResource
        from services.collab_service import record_run
        from time_utils import utcnow

        project = Project(owner_id="alice", name="multi source project")
        self.db.add(project)
        self.db.flush()
        resources = []
        for name in ("frontend", "backend"):
            resource = ProjectResource(
                project_id=project.id, type="github_repo",
                url=f"https://github.com/example/{name}.git", ref="main",
                default_branch_hint="main", created_by="alice",
            )
            self.db.add(resource)
            resources.append(resource)
        self.db.flush()
        self.item.project_id = project.id
        self.run.status = "failed"
        self.run.executor_id = self.alice_executor["executor"]["id"]
        self.run.finished_at = utcnow()
        for sequence, resource in enumerate(resources, start=1):
            self.db.add(ExecutionEvent(
                run_id=self.run.run_id, sequence=sequence,
                event_type="workspace_checkpoint",
                payload_json=json.dumps({
                    "resource_id": resource.id,
                    "branch": f"agentflow/task-{self.item.id}-resource-{resource.id}",
                    "commit": str(sequence) * 40, "base_commit": "b" * 40,
                    "source_commit": "c" * 40,
                }),
            ))
        next_run = record_run(self.db, self.item, "multi-repo-next", agent_id=self.agent.id,
                              originator_id="alice")
        self.db.commit()

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code, 200, response.text)
        claim = response.json()["claim"]
        self.assertEqual(claim["run_id"], next_run.run_id)
        self.assertEqual(set(claim["workspace_resume"]), {str(row.id) for row in resources})
        for sequence, resource in enumerate(resources, start=1):
            saved = claim["workspace_resume"][str(resource.id)]
            self.assertEqual(saved["branch"], f"agentflow/task-{self.item.id}-resource-{resource.id}")
            self.assertEqual(saved["commit"], str(sequence) * 40)

    def test_worktree_claim_waits_for_executor_capability(self):
        from models.project import Project
        from models.project_resource import ProjectResource
        from models.runtime_executor import RuntimeExecutor
        from services.executor_queue import claim_next

        project = Project(owner_id="alice", name="worktree project")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectResource(
            project_id=project.id, type="local_directory", url="/home/alice/source",
            executor_id=self.alice_executor["executor"]["id"], execution_mode="worktree",
            created_by="alice",
        ))
        self.item.project_id = project.id
        self.runtime.capabilities_json = '["task_execute_v1"]'
        self.db.commit()
        executor = self.db.query(RuntimeExecutor).filter_by(
            id=self.alice_executor["executor"]["id"]).one()
        self.assertIsNone(claim_next(self.db, executor))
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")

        self.runtime.capabilities_json = '["task_execute_v1","local_directory_v1"]'
        self.db.commit()
        self.assertIsNone(claim_next(self.db, executor))
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")

        self.runtime.capabilities_json = '["task_execute_v1","local_directory_worktree_v1"]'
        self.db.commit()
        self.assertIsNone(claim_next(self.db, executor))
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")

        self.runtime.capabilities_json = '["task_execute_v1","local_directory_v1","local_directory_worktree_v1"]'
        self.db.commit()
        claim = claim_next(self.db, executor)
        self.assertEqual(claim["project_resources"][0]["execution_mode"], "worktree")

    def test_local_directory_claim_discloses_only_the_matching_executor_path(self):
        from models.project import Project
        from models.project_resource import ProjectResource

        self.runtime.capabilities_json = '["task_execute_v1","local_directory_v1"]'
        project = Project(owner_id="alice", name="local source project")
        self.db.add(project)
        self.db.flush()
        own = ProjectResource(
            project_id=project.id, type="local_directory", url="/home/alice/source",
            executor_id=self.alice_executor["executor"]["id"], execution_mode="in_place",
            created_by="alice",
        )
        other = ProjectResource(
            project_id=project.id, type="local_directory", url="/home/bob/private",
            executor_id=self.bob_executor["executor"]["id"], execution_mode="worktree",
            created_by="alice",
        )
        self.db.add_all([own, other])
        self.db.flush()
        self.item.project_id = project.id
        self.db.commit()

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))
        self.assertEqual(response.status_code, 200, response.text)
        claim = response.json()["claim"]
        self.assertEqual(claim["project_resources"], [{
            "id": own.id, "type": "local_directory", "url": "/home/alice/source",
            "ref": "", "default_branch_hint": "", "executor_id": self.alice_executor["executor"]["id"],
            "execution_mode": "in_place",
        }])
        self.assertNotIn("/home/bob/private", response.text)

    def test_multi_repository_claim_includes_github_and_requires_local_worktree_mode(self):
        from models.project import Project
        from models.project_resource import ProjectResource
        from models.runtime_executor import RuntimeExecutor

        project = Project(owner_id="alice", name="mixed sources")
        self.db.add(project)
        self.db.flush()
        local = ProjectResource(
            project_id=project.id, type="local_directory", url="/home/alice/source",
            executor_id=self.alice_executor["executor"]["id"], execution_mode="in_place",
            created_by="alice",
        )
        remote = ProjectResource(
            project_id=project.id, type="github_repo",
            url="https://github.com/example/shared.git", ref="main",
            default_branch_hint="main", created_by="alice",
        )
        self.db.add_all([local, remote])
        self.db.flush()
        self.item.project_id = project.id
        self.runtime.capabilities_json = (
            '["task_execute_v1","local_directory_v1","local_directory_worktree_v1"]'
        )
        self.db.commit()
        executor = self.db.query(RuntimeExecutor).filter_by(
            id=self.alice_executor["executor"]["id"]).one()

        from services.executor_queue import claim_next
        self.assertIsNone(claim_next(self.db, executor))
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")

        local.execution_mode = "worktree"
        self.db.commit()
        claim = claim_next(self.db, executor)
        self.assertEqual([row["id"] for row in claim["project_resources"]],
                         [local.id, remote.id])
        self.assertEqual({row["type"] for row in claim["project_resources"]},
                         {"github_repo", "local_directory"})

    def test_unbound_executor_cannot_claim_another_machines_agent(self):
        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.bob_executor))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["claim"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")

    def test_offline_or_mismatched_cli_is_not_claimed(self):
        from time_utils import utcnow
        self.runtime.last_seen = utcnow() - datetime.timedelta(minutes=10)
        self.db.commit()
        offline = self.alice_client.post("/api/executor/claim",
                                         headers=self._auth(self.alice_executor))
        self.assertIsNone(offline.json()["claim"])
        self.runtime.last_seen = utcnow()
        self.agent.runtime = "codex"
        self.db.commit()
        mismatch = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))
        self.assertIsNone(mismatch.json()["claim"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")

    def test_expired_remote_lease_fails_old_run_before_claiming_next_run(self):
        from time_utils import utcnow
        from models.collab import WorkItemRun, WorkItemRunLease
        from services.collab_service import record_run

        first = self.alice_client.post("/api/executor/claim",
                                       headers=self._auth(self.alice_executor)).json()["claim"]
        old_lease = self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).one()
        old_lease.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
        self.db.commit()
        next_run = record_run(self.db, self.item, "executor-run-2", agent_id=self.agent.id,
                              originator_id="alice")
        claim = self.alice_client.post("/api/executor/claim",
                                       headers=self._auth(self.alice_executor)).json()["claim"]
        self.assertEqual(claim["run_id"], next_run.run_id)
        self.assertGreater(claim["fencing_token"], first["fencing_token"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "failed")
        stale = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/heartbeat",
            headers=self._auth(self.alice_executor) | {
                "X-Run-Token": first["run_token"],
                "X-Fencing-Token": str(first["fencing_token"]),
            },
        )
        self.assertEqual(stale.status_code, 409)

    def test_local_worker_does_not_claim_agent_bound_to_remote_runtime(self):
        from services import collab_service

        with patch("database.SessionLocal", self.Session), \
             patch("services.chat_service.ChatService.send_message") as send:
            collab_service.execute_queued_task_run(self.run.run_id, self.item.id, self.agent.id)
        send.assert_not_called()
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")

    def test_local_worker_does_not_claim_agent_bound_to_workspace_runtime_profile(self):
        from models.workspace import Workspace
        from services import collab_service

        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        response = self.client("root").post(
            f"/api/workspaces/{workspace_id}/runtime-profiles", json={
                "display_name": "Alice profile worker gate", "runtime_type": "dsh",
                "command_name": "dsh-workspace", "fixed_args": [],
            })
        self.assertEqual(response.status_code, 201, response.text)
        self.agent.workspace_id = workspace_id
        self.agent.runtime_profile_id = response.json()["id"]
        self.agent.runtime_registry_id = None
        self.db.commit()

        with patch("database.SessionLocal", self.Session), \
             patch("services.chat_service.ChatService.send_message") as send:
            collab_service.execute_queued_task_run(self.run.run_id, self.item.id, self.agent.id)
        send.assert_not_called()
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "queued")

    def test_remote_executor_can_claim_run_after_task_becomes_terminal(self):
        from services import collab_service
        collab_service.change_status(self.db, self.item, "alice", "cancelled")

        response = self.alice_client.post("/api/executor/claim",
                                          headers=self._auth(self.alice_executor))

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["claim"]["run_id"], self.run.run_id)

    def test_heartbeat_checks_run_token_and_fencing_generation(self):
        claim_response = self.alice_client.post("/api/executor/claim",
                                                headers=self._auth(self.alice_executor))
        self.assertEqual(claim_response.status_code, 200, claim_response.text)
        claim = claim_response.json()["claim"]
        path = f"/api/executor/runs/{self.run.run_id}/heartbeat"
        headers = self._auth(self.alice_executor) | {
            "X-Run-Token": claim["run_token"],
            "X-Fencing-Token": str(claim["fencing_token"]),
        }
        beat = self.alice_client.post(path, headers=headers)
        self.assertEqual(beat.status_code, 200, beat.text)
        self.assertIn("lease_expires_at", beat.json())
        invalid = self.alice_client.post(path, headers=self._auth(self.alice_executor) | {
            "X-Run-Token": "wrong", "X-Fencing-Token": str(claim["fencing_token"]),
        })
        self.assertEqual(invalid.status_code, 401, invalid.text)
        stale = self.alice_client.post(path, headers=self._auth(self.alice_executor) | {
            "X-Run-Token": claim["run_token"],
            "X-Fencing-Token": str(claim["fencing_token"] + 1),
        })
        self.assertEqual(stale.status_code, 409, stale.text)

    def test_revoked_tool_permission_during_execution_discards_result_and_stops_run(self):
        from auth import get_user
        from models.execution_event import ExecutionEvent
        from models.runtime_executor import RuntimeExecutor
        from services import executor_queue, user_store

        caller = {**get_user("alice"),
                  "custom_permissions": ["project:read", "project:write"]}
        revoked_caller = {**caller, "custom_permissions": ["project:read"]}
        user_store.upsert(caller, self.db)
        claim = self.alice_client.post("/api/executor/claim",
                                       headers=self._auth(self.alice_executor)).json()["claim"]
        executor = self.db.query(RuntimeExecutor).filter_by(
            id=self.alice_executor["executor"]["id"]).one()

        with patch("services.memory_run_snapshots._current_actor",
                   side_effect=[caller, caller, revoked_caller]), \
             patch("services.agent_chat_tools.execute", return_value={"project": {"id": 9}}) as execute:
            with self.assertRaises(executor_queue.LeaseConflict):
                executor_queue.execute_tool(
                    self.db, executor, claim["run_id"], claim["run_token"],
                    claim["fencing_token"], "create_project", {"name": "must not be returned"},
                )

        execute.assert_called_once()
        self.db.refresh(self.run)
        self.assertIsNotNone(self.run.cancel_requested_at)
        result_count = self.db.query(ExecutionEvent.id).filter_by(
            run_id=self.run.run_id, event_type="tool_result").count()
        self.assertEqual(result_count, 0)

    def test_cancel_request_is_delivered_on_heartbeat_without_reclaiming_run(self):
        claim_response = self.alice_client.post("/api/executor/claim",
                                                headers=self._auth(self.alice_executor))
        claim = claim_response.json()["claim"]
        self.run.cancel_requested_at = self.run.created_at
        self.db.commit()
        response = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/heartbeat",
            headers=self._auth(self.alice_executor) | {
                "X-Run-Token": claim["run_token"],
                "X-Fencing-Token": str(claim["fencing_token"]),
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["cancel_requested"])
        ack = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/cancel-ack",
            headers=self._auth(self.alice_executor) | {
                "X-Run-Token": claim["run_token"],
                "X-Fencing-Token": str(claim["fencing_token"]),
            },
        )
        self.assertEqual(ack.status_code, 200, ack.text)
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "cancelled")
        from models.execution_event import ExecutionEvent
        event = self.db.query(ExecutionEvent).filter_by(run_id=self.run.run_id).order_by(
            ExecutionEvent.sequence.desc()).first()
        self.assertEqual(event.event_type, "cancelled")

    def test_executor_revocation_stops_running_run_but_preserves_partial_output(self):
        claim = self.alice_client.post("/api/executor/claim",
                                       headers=self._auth(self.alice_executor)).json()["claim"]
        self.run.summary = "已经返回的部分结果"
        self.db.commit()

        revoked = self.alice_client.delete(
            f"/api/runtimes/executors/{self.alice_executor['executor']['id']}")
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.db.refresh(self.run)
        self.assertIsNotNone(self.run.cancel_requested_at)
        self.assertEqual(self.run.cancel_reason, "executor_revoked")

        run_headers = self._auth(self.alice_executor) | {
            "X-Run-Token": claim["run_token"],
            "X-Fencing-Token": str(claim["fencing_token"]),
        }
        invalid_control = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/heartbeat",
            headers=run_headers | {"X-Run-Token": "wrong-run-token"})
        self.assertEqual(invalid_control.status_code, 401)
        heartbeat = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/heartbeat", headers=run_headers)
        self.assertEqual(heartbeat.status_code, 200, heartbeat.text)
        self.assertTrue(heartbeat.json()["cancel_requested"])
        late_event = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/events",
            headers=run_headers,
            json={"sequence": 999, "type": "text", "data": {"text": "late result"}})
        self.assertEqual(late_event.status_code, 401)
        self.assertEqual(self.alice_client.get(
            "/api/executor/runtime-profiles", headers=self._auth(self.alice_executor)).status_code, 401)
        ack = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/cancel-ack", headers=run_headers)
        self.assertEqual(ack.status_code, 200, ack.text)
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "cancelled")
        self.assertIn("已经返回的部分结果", self.run.summary)
        self.assertEqual(self.alice_client.post(
            "/api/executor/claim", headers=self._auth(self.alice_executor)).status_code, 401)

    def test_executor_revocation_cancels_bound_queued_runs(self):
        from services.collab_service import create_item, record_run
        queued_item = create_item(
            self.db, creator="alice", title="撤销后不得领取", assignee_kind="agent",
            assignee_id=str(self.agent.id), status="todo", triage_state="triaged")
        queued_run = record_run(self.db, queued_item, "executor-revoke-queued", agent_id=self.agent.id)
        queued_run.originator_id = "alice"
        self.db.commit()

        revoked = self.alice_client.delete(
            f"/api/runtimes/executors/{self.alice_executor['executor']['id']}")
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.db.refresh(queued_run)
        self.assertEqual(queued_run.status, "cancelled")
        self.assertEqual(queued_run.cancel_reason, "executor_revoked")

    def test_agent_access_revocation_during_run_requests_remote_cancel(self):
        self.item.creator_id = "bob"
        self.item.originator_id = "bob"
        self.run.originator_id = "bob"
        self.agent.visibility = "public"
        self.db.commit()
        claim = self.alice_client.post("/api/executor/claim",
                                       headers=self._auth(self.alice_executor)).json()["claim"]
        self.agent.visibility = "private"
        self.db.commit()
        response = self.alice_client.post(
            f"/api/executor/runs/{self.run.run_id}/heartbeat",
            headers=self._auth(self.alice_executor) | {
                "X-Run-Token": claim["run_token"],
                "X-Fencing-Token": str(claim["fencing_token"]),
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["cancel_requested"])
        self.db.refresh(self.run)
        self.assertIsNotNone(self.run.cancel_requested_at)


if __name__ == "__main__":
    unittest.main()
