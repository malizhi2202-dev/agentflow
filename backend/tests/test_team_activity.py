"""团队成员运行态与领导者评估的 MySQL 权限回归。"""
import datetime
import json
import threading
import unittest
from models.agent import Agent
from models.collab import WorkItem, WorkItemActionReceipt, WorkItemComment, WorkItemRun
from models.execution_event import ExecutionEvent
from models.runtime_registry import RuntimeRegistry
from services import collab_service, team_service
from services.execution_control import execution_scope
from tests._auth_harness import AuthHarness
from time_utils import utcnow

class TeamActivityTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member"), ("carol", "member")]
    def setUp(self):
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.team = team_service.create_team(self.db, {"id": "alice"}, "activity-team", "Activity")
        team_service.add_member(self.db, self.team, "bob")
        self.agent = Agent(owner_id="alice", name="Leader", runtime="codex", status="standby", visibility="public", model_provider="openai", model_name="test", api_key_encrypted="")
        self.db.add(self.agent); self.db.commit()
        team_service.add_agent_member(self.db, self.team, self.agent.id, "alice")
        team_service.update_execution_profile(self.db, self.team, self.agent.id, "Coordinate")
        self.task = collab_service.create_item(self.db, creator="alice", title="Leader work", team_id=str(self.team.id),
            assignee_kind="agent", assignee_id=str(self.agent.id), status="in_progress", triage_state="triaged")
        self.task.is_leader_task = 1; self.db.commit()
        self.run = collab_service.record_run(self.db, self.task, "leader-active", status="running", agent_id=self.agent.id)
    def test_structured_status_defaults_only_missing_target_to_current_task(self):
        from services.team_agent_actions import apply_run_actions, ActionRejected
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            result = apply_run_actions(self.db, self.run.run_id, self.task, self.agent,
                '<team_actions>{"actions":[{"type":"set_status","status":"in_review"}]}</team_actions>')
        self.db.refresh(self.task)
        self.assertEqual(self.task.status, 'in_review')
        self.assertEqual(result[0]['type'], 'set_status')
        invalid_run = collab_service.record_run(self.db, self.task, self.run.run_id + '-invalid',
            status='running', agent_id=self.agent.id)
        with execution_scope(threading.Event(), task_run_id=invalid_run.run_id):
            with self.assertRaises(ActionRejected):
                apply_run_actions(self.db, invalid_run.run_id, self.task, self.agent,
                    '<team_actions>{"actions":[{"type":"set_status","task_id":0,"status":"done"}]}</team_actions>')

    def test_failed_execution_wakes_leader_once_without_replaying_worker(self):
        worker=Agent(owner_id='alice',name='Worker',runtime='codex',status='standby',
            visibility='public',model_provider='cli',model_name='test',api_key_encrypted='')
        self.db.add(worker);self.db.commit()
        team_service.add_agent_member(self.db,self.team,worker.id,'alice')
        task=collab_service.create_item(self.db,creator='alice',title='Failed business execution',
            team_id=str(self.team.id),assignee_kind='agent',assignee_id=str(worker.id),
            status='in_progress',triage_state='triaged')
        run=collab_service.record_run(self.db,task,'failed-business-run',status='failed',
            agent_id=worker.id,originator_id='alice',summary='Execution result requires verification')
        for _ in range(2):
            collab_service.finalize_run_and_task_review(self.db,run,task,worker.id)
        queued=self.db.query(WorkItemRun).filter_by(work_item_id=task.id,status='queued').all()
        from models.execution_progress_outbox import ExecutionProgressOutbox
        pending=self.db.get(ExecutionProgressOutbox,run.run_id)
        self.assertEqual(len(queued),1,{'source_leader':run.is_leader_run,'team_leader':self.team.leader_agent_id,
            'pending':(pending.attempts,str(pending.next_attempt_at)) if pending else None})
        self.assertEqual(queued[0].agent_id,self.agent.id)
        self.assertTrue(queued[0].is_leader_run)
        self.assertEqual(queued[0].originator_id,'alice')
        self.assertIn(run.run_id,queued[0].summary)
        self.assertEqual(task.status,'in_progress')

    def status(self):
        response = self.bob.get(f"/api/teams/{self.team.slug}/members/status")
        self.assertEqual(response.status_code, 200, response.text)
        return next(row for row in response.json()["members"] if row["member_type"] == "agent")
    def test_member_status_active_tasks_and_pagination(self):
        self.assertEqual(self.status()["status"], "working")
        self.assertEqual([row["issue_id"] for row in self.status()["active_issues"]], [self.task.id])
        paged = self.bob.get(f"/api/teams/{self.team.slug}/members/status?limit=1&offset=1").json()
        self.assertEqual((len(paged["members"]), paged["total"]), (1, 3))
        self.assertIsNone(paged["members"][0]["status"])
    def test_runtime_precedence_and_no_cross_team_task_leak(self):
        now = utcnow()
        runtime = RuntimeRegistry(owner_id="alice", cli="codex", machine_id="own", last_seen=now)
        self.db.add(runtime); self.db.flush()
        self.agent.runtime_registry_id = runtime.id; self.run.status = "queued"; self.db.commit()
        self.assertEqual(self.status()["status"], "idle")
        self.assertEqual(len(self.status()["active_issues"]), 1)
        runtime.last_seen = now - datetime.timedelta(minutes=4); self.db.commit()
        self.assertEqual(self.status()["status"], "unstable")
        runtime.last_seen = now - datetime.timedelta(minutes=6); self.db.commit()
        self.assertEqual(self.status()["status"], "offline")
        other = team_service.create_team(self.db, {"id": "carol"}, "other-team", "Secret")
        secret = collab_service.create_item(self.db, creator="carol", title="SECRET", team_id=str(other.id))
        collab_service.record_run(self.db, secret, "secret-run", status="running", agent_id=self.agent.id)
        self.assertEqual(self.status()["status"], "offline")
        self.assertNotIn("SECRET", json.dumps(self.status()))
        self.agent.status = "archived"; self.run.status = "running"; self.db.commit()
        self.assertEqual(self.status()["status"], "archived")
    def test_public_directory_does_not_grant_member_status_or_activity(self):
        self.team.visibility = "public"; self.db.commit()
        carol = self.client("carol")
        for suffix in ("members/status", "activity"):
            response = carol.get(f"/api/teams/{self.team.slug}/{suffix}")
            self.assertEqual(response.status_code, 404, response.text)
    def test_evaluation_idempotent_and_visible_without_comment(self):
        from services.team_activity import record_leader_evaluation, has_no_action_evaluation
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1, "custom_permissions": ["project:read", "project:write"]}
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            first = record_leader_evaluation(self.db, user, self.agent, "no_action", "Already handled")
            again = record_leader_evaluation(self.db, user, self.agent, "no_action", "Already handled")
            self.assertEqual(first["id"], again["id"])
            self.assertTrue(has_no_action_evaluation(self.db, self.run))
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, user, self.agent, "action", "changed")
        self.assertEqual(self.db.query(WorkItemComment).count(), 0)
        events = self.bob.get(f"/api/teams/{self.team.slug}/activity").json()["events"]
        self.assertEqual(events[0]["data"]["outcome"], "no_action")
        timeline = self.alice.get(f"/api/tasks/{self.task.id}/timeline").json()["events"]
        self.assertTrue(any(row["type"] == "execution" and row["data"].get("event_type") == "team_leader_evaluated" for row in timeline))
    def test_evaluation_rejects_wrong_context_agent_and_leader_role(self):
        from services.team_activity import record_leader_evaluation
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1, "custom_permissions": ["project:read", "project:write"]}
        with self.assertRaises(ValueError):
            record_leader_evaluation(self.db, user, self.agent, "no_action", "test")
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, {"id": "bob"}, self.agent, "no_action", "test")
            other = Agent(owner_id="alice", name="Other", status="standby", visibility="public", model_provider="openai", model_name="test", api_key_encrypted="")
            self.db.add(other); self.db.commit()
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, user, other, "no_action", "test")
            self.task.is_leader_task = 0; self.db.commit()
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, user, self.agent, "no_action", "test")
            self.task.is_leader_task = 1; self.team.leader_agent_id = other.id; self.db.commit()
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, user, self.agent, "no_action", "test")
            self.team.leader_agent_id = self.agent.id; self.team.status = "archived"; self.db.commit()
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, user, self.agent, "no_action", "test")
        self.assertEqual(self.db.query(ExecutionEvent).count(), 0)
    def test_evaluation_tool_requires_trusted_execution_context(self):
        from services.agent_chat_tools import execute, ToolDenied
        args = {"outcome": "no_action", "reason": "idle"}
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1, "custom_permissions": ["project:read", "project:write"]}
        with self.assertRaises(ToolDenied):
            execute("record_team_evaluation", args, user=user, agent=self.agent, db=self.db)
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            result = execute("record_team_evaluation", args, user=user, agent=self.agent, db=self.db)
            self.assertEqual(result["evaluation"]["data"]["outcome"], "no_action")
    def test_worker_no_action_keeps_task_status_and_emits_no_comment(self):
        from unittest.mock import patch
        from services.team_activity import record_leader_evaluation
        self.run.status = "queued"; self.db.commit()
        def respond(**kwargs):
            record_leader_evaluation(kwargs["db"], {"id": "alice", "role": "member", "active": True, "workspace_id": 1, "custom_permissions": ["project:read", "project:write"]}, kwargs["db"].get(Agent, self.agent.id),
                                     "no_action", "No update required")
            return {"agent_message": {"content": "No action", "status": "done"}}
        with patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", side_effect=respond):
            collab_service.execute_queued_task_run(self.run.run_id, self.task.id, self.agent.id)
        self.db.expire_all()
        self.assertEqual(self.run.status, "succeeded", self.run.summary)
        self.assertEqual(self.task.status, "in_progress")
        self.assertEqual(self.db.query(WorkItemComment).count(), 0)

    def test_comment_followup_run_executes_on_completed_task(self):
        from unittest.mock import patch
        task = collab_service.create_item(self.db, creator="alice", title="Completed follow-up",
                                          status="done", triage_state="triaged")
        comment = collab_service.add_comment(self.db, task, "alice", "完成后补充的问题")
        comment_id = comment["comment"]["id"]
        run = collab_service.record_run(
            self.db, task, f"assignee-comment-{comment_id}-{self.agent.id}",
            status="queued", agent_id=self.agent.id, summary="负责人评论触发",
            originator_id="alice", trigger_comment_ids=[comment_id],
        )

        with patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message",
                   return_value={"agent_message": {"content": "后续答复", "status": "done"}}):
            collab_service.execute_queued_task_run(run.run_id, task.id, self.agent.id)

        self.db.expire_all()
        self.assertEqual(self.db.query(WorkItemRun.status).filter_by(run_id=run.run_id).scalar(), "succeeded")
        self.assertEqual(self.db.query(WorkItem.status).filter_by(id=task.id).scalar(), "done")

    def test_worker_run_success_and_review_handoff_are_one_visible_commit(self):
        from unittest.mock import patch

        task = collab_service.create_item(self.db, creator="alice", title="Atomic review handoff",
            assignee_kind="agent", assignee_id=str(self.agent.id),
            status="in_progress", triage_state="triaged")
        run = collab_service.record_run(self.db, task, "atomic-review-handoff",
                                        status="queued", agent_id=self.agent.id)
        observed = []
        change_status = collab_service.change_status

        def observe_then_change(db, item, actor, status):
            observer = self.Session()
            try:
                observed.append((
                    observer.query(WorkItemRun.status).filter_by(run_id=run.run_id).scalar(),
                    observer.query(WorkItem.status).filter_by(id=task.id).scalar(),
                ))
            finally:
                observer.close()
            return change_status(db, item, actor, status)

        with patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message",
                   return_value={"agent_message": {"content": "42", "status": "done"}}), \
             patch("services.collab_service.change_status", side_effect=observe_then_change):
            collab_service.execute_queued_task_run(run.run_id, task.id, self.agent.id)

        self.db.expire_all()
        self.assertEqual(observed, [("running", "in_progress")])
        self.assertEqual(self.db.query(WorkItemRun.status).filter_by(run_id=run.run_id).scalar(), "succeeded")
        self.assertEqual(self.db.query(WorkItem.status).filter_by(id=task.id).scalar(), "in_review")
    def test_run_keeps_enqueue_leader_team_when_task_is_moved(self):
        from services.team_activity import record_leader_evaluation
        self.assertTrue(self.run.is_leader_run)
        self.assertEqual(self.run.leader_team_id, self.team.id)
        other = team_service.create_team(self.db, {"id": "alice"}, "second-team", "Second")
        team_service.add_agent_member(self.db, other, self.agent.id, "alice")
        team_service.update_execution_profile(self.db, other, self.agent.id, "Other")
        self.task.team_id = str(other.id); self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, {"id": "alice"}, self.agent, "no_action", "moved")
        self.assertEqual(self.db.query(ExecutionEvent).count(), 0)
    def test_worker_comment_wakeup_is_snapshotted_as_leader_run(self):
        worker = Agent(owner_id="alice", name="Worker", runtime="codex", status="standby",
                       visibility="public", model_provider="openai", model_name="test", api_key_encrypted="")
        self.db.add(worker); self.db.commit()
        team_service.add_agent_member(self.db, self.team, worker.id, "alice")
        item = collab_service.create_item(self.db, creator="alice", title="Team-owned work",
            team_id=str(self.team.id), assignee_kind="agent", assignee_id=str(worker.id),
            status="in_progress", triage_state="triaged")

        run = collab_service.queue_team_leader_after_agent_comment(
            self.db, item, worker.id, {"id": 987654, "body": "Worker result"}, "alice")

        self.assertIsNotNone(run)
        self.assertTrue(run.is_leader_run)
        self.assertEqual(run.leader_team_id, self.team.id)

    def test_worker_comment_on_completed_task_still_wakes_team_leader(self):
        worker = Agent(owner_id="alice", name="Completed Worker", runtime="codex",
                       status="standby", visibility="public", model_provider="openai",
                       model_name="test", api_key_encrypted="")
        self.db.add(worker); self.db.commit()
        team_service.add_agent_member(self.db, self.team, worker.id, "alice")
        self.team.leader_agent_id = self.agent.id
        self.task.status = "done"
        self.db.commit()

        run = collab_service.queue_team_leader_after_agent_comment(
            self.db, self.task, worker.id,
            {"id": 987657, "body": "完成任务上的补充答复"}, "alice")

        self.assertIsNotNone(run)
        self.assertTrue(run.is_leader_run)
        self.assertEqual(run.leader_team_id, self.team.id)
    def test_leader_comment_run_evaluates_team_context_task(self):
        from services.team_activity import record_leader_evaluation
        worker = Agent(owner_id="alice", name="Worker", runtime="codex", status="standby",
                       visibility="public", model_provider="openai", model_name="test", api_key_encrypted="")
        self.db.add(worker); self.db.commit()
        team_service.add_agent_member(self.db, self.team, worker.id, "alice")
        item = collab_service.create_item(self.db, creator="alice", title="Team-owned work",
            team_id=str(self.team.id), assignee_kind="agent", assignee_id=str(worker.id),
            status="in_progress", triage_state="triaged")
        run = collab_service.queue_team_leader_after_agent_comment(
            self.db, item, worker.id, {"id": 987655, "body": "Worker result"}, "alice")
        run.status = "running"; self.db.commit()
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1,
                "custom_permissions": ["project:read", "project:write"]}

        with execution_scope(threading.Event(), task_run_id=run.run_id):
            evaluation = record_leader_evaluation(self.db, user, self.agent,
                                                  "no_action", "已完整回答，无需追加")

        self.assertEqual(evaluation["data"]["outcome"], "no_action")
        moved_run = collab_service.queue_team_leader_after_agent_comment(
            self.db, item, worker.id, {"id": 987656, "body": "Another result"}, "alice")
        moved_run.status = "running"; item.team_id = str(self.team.id + 1000); self.db.commit()
        with execution_scope(threading.Event(), task_run_id=moved_run.run_id):
            with self.assertRaisesRegex(ValueError, "领导者团队已变更"):
                record_leader_evaluation(self.db, user, self.agent,
                                         "no_action", "任务已不属于此团队")

    def test_leader_evaluation_rechecks_task_workspace_membership(self):
        from services.team_activity import record_leader_evaluation

        workspace_response = self.alice.post("/api/workspaces", json={"name": "领导者评估工作区"})
        self.assertEqual(workspace_response.status_code, 201, workspace_response.text)
        workspace_id = workspace_response.json()["workspace"]["id"]
        self.task.workspace_id = workspace_id
        self.task.number = 1
        self.task.identifier_prefix = "WS"
        self.db.commit()
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1,
                "custom_permissions": ["project:read", "project:write"]}

        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            evaluation = record_leader_evaluation(
                self.db, user, self.agent, "no_action", "无需继续处理")

        self.assertEqual(evaluation["data"]["outcome"], "no_action")
    def test_queued_and_retry_runs_take_independent_leader_snapshots(self):
        self.run.status = "failed"; self.db.commit()
        retry = collab_service.retry_task_run(self.db, self.task, self.run, "alice")
        self.assertTrue(retry.is_leader_run)
        self.assertEqual(retry.leader_team_id, self.team.id)
        self.task.is_leader_task = 0; self.db.commit()
        plain = collab_service.record_run(self.db, self.task, "ordinary-run", agent_id=self.agent.id)
        self.assertFalse(plain.is_leader_run)
        self.assertIsNone(plain.leader_team_id)
    def test_remote_leader_evaluation_is_deferred_until_final_response(self):
        from unittest.mock import patch
        import auth
        import routes.runtimes_api as routes
        from services import user_store
        user = auth.get_user("alice")
        user["custom_permissions"] = ["project:read", "project:write"]
        user_store.upsert(user, self.db)
        with patch.object(routes, "SessionLocal", self.Session):
            executor_data = self.alice.post("/api/runtimes/executors", json={"name": "leader executor"}).json()
            runtime = RuntimeRegistry(machine_id=executor_data["executor"]["machine_id"], cli="codex",
                protocol_family="stdio", capabilities_json='["task_execute"]', executor_id=executor_data["executor"]["id"],
                owner_id="alice", last_seen=utcnow())
            self.db.add(runtime); self.db.flush()
            self.agent.runtime_registry_id = runtime.id
            self.run.status = "failed"; self.db.commit()
            run = collab_service.record_run(self.db, self.task, "remote-leader", agent_id=self.agent.id)
            headers = {"X-Executor-ID": executor_data["executor"]["id"], "X-Executor-Token": executor_data["token"]}
            response = self.alice.post("/api/executor/claim", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            claim = response.json()["claim"]
            self.assertNotIn("record_team_evaluation", {
                row["name"] for row in claim["tool_catalog"]
            })
            self.assertIn("最终", claim["prompt"])
            self.assertIn("<team_actions>", claim["prompt"])
            headers |= {"X-Run-Token": claim["run_token"], "X-Fencing-Token": str(claim["fencing_token"])}
            tool = self.alice.post(f"/api/executor/runs/{run.run_id}/tools", headers=headers, json={
                "name": "record_team_evaluation", "arguments": {"outcome": "no_action", "reason": "已核实，无需追加"}})
            self.assertEqual(tool.status_code, 400, tool.text)
            self.assertEqual(self.db.query(ExecutionEvent).filter_by(
                run_id=run.run_id, event_type="team_leader_evaluated").count(), 0)
            finish = self.alice.post(f"/api/executor/runs/{run.run_id}/complete", headers=headers,
                json={"status": "succeeded", "summary": 'Nothing to do <team_actions>{"actions":[{"type":"evaluate","outcome":"no_action","reason":"已核实，无需追加"}]}</team_actions>'})
            self.assertEqual(finish.status_code, 200, finish.text)
            self.db.expire_all()
            self.assertEqual(run.status, "succeeded")
            self.assertEqual(self.task.status, "in_progress")
            self.assertEqual(self.db.query(WorkItemComment).count(), 0)
            self.assertEqual(self.db.query(ExecutionEvent).filter_by(
                run_id=run.run_id, event_type="team_leader_evaluated").count(), 1)

    def test_no_action_refuses_workspace_event_with_changed_files(self):
        from services.team_activity import record_leader_evaluation
        self.db.add(ExecutionEvent(run_id=self.run.run_id, sequence=1, event_type="workspace",
            payload_json=json.dumps({"changed_files": ["src/agent.py"]})))
        self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaisesRegex(ValueError, "已执行写操作"):
                record_leader_evaluation(self.db, {"id": "alice"}, self.agent,
                    "no_action", "incorrect")
        self.assertEqual(self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id, event_type="team_leader_evaluated").count(), 0)

    def test_no_action_refuses_workspace_diff_text(self):
        from services.team_activity import record_leader_evaluation
        self.db.add(ExecutionEvent(run_id=self.run.run_id, sequence=1, event_type="workspace_diff",
            payload_json=json.dumps({"index": 0, "text": "diff --git a/a.py b/a.py\\n+changed"})))
        self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaisesRegex(ValueError, "已执行写操作"):
                record_leader_evaluation(self.db, {"id": "alice"}, self.agent,
                    "no_action", "incorrect")

    def test_no_action_ignores_empty_workspace_evidence_and_keeps_approval_pending_allowed(self):
        from services.team_activity import record_leader_evaluation
        self.db.add_all([
            ExecutionEvent(run_id=self.run.run_id, sequence=1, event_type="workspace",
                payload_json=json.dumps({"changed_files": []})),
            WorkItemActionReceipt(action_key=f"{self.run.run_id}:approval-request",
                work_item_id=self.task.id, agent_id=self.agent.id,
                action_type="approval_pending", result_ref="42"),
        ])
        self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            event = record_leader_evaluation(self.db, {"id": "alice"}, self.agent,
                "no_action", "write is waiting for approval")
        self.assertEqual(event["data"]["outcome"], "no_action")
    def test_no_action_evaluation_prevents_following_workspace_writes(self):
        from services.agent_chat_tools import execute, ToolDenied
        from services.team_activity import record_leader_evaluation
        from services.team_agent_actions import apply_run_actions, ActionRejected
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1, "custom_permissions": ["project:read", "project:write"]}
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            record_leader_evaluation(self.db, user, self.agent, "no_action", "no changes")
            with self.assertRaises(ToolDenied):
                execute("create_task", {"title": "should not exist"}, user=user, agent=self.agent, db=self.db)
            with self.assertRaises(ActionRejected):
                apply_run_actions(self.db, self.run.run_id, self.task, self.agent,
                    '<team_actions>{"actions":[{"type":"comment","body":"must stay blocked"}]}</team_actions>')

    def test_no_action_suppresses_natural_language_completion_comment(self):
        from services.team_activity import record_leader_evaluation
        from services.team_agent_actions import post_run_completion_comment
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            record_leader_evaluation(self.db, {"id": "alice"}, self.agent, "no_action", "already handled")
            result = post_run_completion_comment(self.db, self.run.run_id, self.task, self.agent,
                "This response must not become a task comment", "alice")
        self.assertIsNone(result)
        self.assertEqual(self.db.query(WorkItemComment).count(), 0)

    def test_completion_comment_receipt_blocks_later_no_action(self):
        from services.team_activity import record_leader_evaluation
        from services.team_agent_actions import post_run_completion_comment
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            result = post_run_completion_comment(self.db, self.run.run_id, self.task, self.agent,
                "The run completed with this result", "alice")
            self.assertTrue(result and result["comment"]["id"])
            with self.assertRaisesRegex(ValueError, "已执行写操作"):
                record_leader_evaluation(self.db, {"id": "alice"}, self.agent, "no_action", "too late")
        self.assertEqual(self.db.query(WorkItemComment).count(), 1)

    def test_tool_comment_is_not_duplicated_as_completion_comment(self):
        from services.agent_chat_tools import execute
        from services.team_agent_actions import post_run_completion_comment

        worker = Agent(owner_id="alice", name="Worker", runtime="codex", status="standby",
                       visibility="public", model_provider="openai", model_name="test",
                       api_key_encrypted="")
        self.db.add(worker); self.db.commit()
        team_service.add_agent_member(self.db, self.team, worker.id, "alice")
        task = collab_service.create_item(self.db, creator="alice", title="Worker task",
            team_id=str(self.team.id), assignee_kind="agent", assignee_id=str(worker.id),
            status="in_progress", triage_state="triaged")
        run = collab_service.record_run(self.db, task, "worker-comment-run", status="running",
                                        agent_id=worker.id)
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1,
                "custom_permissions": ["project:read", "project:write"]}

        with execution_scope(threading.Event(), task_run_id=run.run_id):
            execute("comment_task", {"task_id": task.id, "body": "42"},
                    user=user, agent=worker, db=self.db, source_message_id=123456)
            completion = post_run_completion_comment(
                self.db, run.run_id, task, worker, "42", "alice")

        self.assertIsNone(completion)
        comments = self.db.query(WorkItemComment).filter_by(work_item_id=task.id).all()
        self.assertEqual([comment.body for comment in comments], ["42"])
        leader_runs = self.db.query(WorkItemRun).filter_by(work_item_id=task.id,
            agent_id=self.agent.id).all()
        self.assertEqual(len(leader_runs), 1)

    def test_no_action_fence_blocks_writer_with_stale_repeatable_read_snapshot(self):
        from sqlalchemy.orm import sessionmaker
        from services.agent_chat_tools import execute, ToolDenied
        from services.team_activity import record_leader_evaluation, serialize_run_actions

        locked = threading.Event()
        writer_ready = threading.Event()
        outcomes = {}
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1,
                "custom_permissions": ["project:read", "project:write"]}
        repeatable_session = sessionmaker(
            bind=self.engine.execution_options(isolation_level="REPEATABLE READ"),
            autocommit=False, autoflush=False,
        )

        def evaluate_first():
            db = self.Session()
            try:
                agent = db.get(Agent, self.agent.id)
                with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                    with serialize_run_actions(self.run.run_id):
                        locked.set()
                        if not writer_ready.wait(3):
                            raise RuntimeError("writer did not establish its snapshot")
                        record_leader_evaluation(db, user, agent, "no_action", "nothing to change")
                outcomes["evaluation"] = "accepted"
            except Exception as exc:
                outcomes["evaluation_error"] = exc
            finally:
                db.close()

        def write_from_stale_snapshot():
            db = repeatable_session()
            try:
                agent = db.get(Agent, self.agent.id)  # establish snapshot before no_action commits
                writer_ready.set()
                with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                    execute("create_project", {"name": "must stay blocked"},
                            user=user, agent=agent, db=db)
                outcomes["write"] = "accepted"
            except Exception as exc:
                outcomes["write_error"] = exc
            finally:
                db.close()

        evaluator = threading.Thread(target=evaluate_first)
        evaluator.start()
        self.assertTrue(locked.wait(3), f"evaluation did not acquire the run fence: {outcomes!r}")
        writer = threading.Thread(target=write_from_stale_snapshot)
        writer.start()
        self.assertTrue(writer_ready.wait(3), "writer did not establish its snapshot")
        evaluator.join(5); writer.join(5)

        self.assertFalse(evaluator.is_alive())
        self.assertFalse(writer.is_alive())
        self.assertEqual(outcomes.get("evaluation"), "accepted", outcomes.get("evaluation_error"))
        self.assertIsInstance(outcomes.get("write_error"), ToolDenied)
        self.assertNotIn("write", outcomes)

    def test_duplicate_evaluation_is_idempotent_with_stale_repeatable_read_snapshot(self):
        from sqlalchemy.orm import sessionmaker
        from services.team_activity import record_leader_evaluation, serialize_run_actions

        locked = threading.Event()
        second_ready = threading.Event()
        outcomes = {}
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1,
                "custom_permissions": ["project:read", "project:write"]}
        repeatable_session = sessionmaker(
            bind=self.engine.execution_options(isolation_level="REPEATABLE READ"),
            autocommit=False, autoflush=False,
        )

        def first_evaluation():
            db = self.Session()
            try:
                agent = db.get(Agent, self.agent.id)
                with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                    with serialize_run_actions(self.run.run_id):
                        locked.set()
                        if not second_ready.wait(3):
                            raise RuntimeError("second evaluator did not establish its snapshot")
                        outcomes["first"] = record_leader_evaluation(
                            db, user, agent, "action", "A follow-up was dispatched")
            except Exception as exc:
                outcomes["first_error"] = exc
            finally:
                db.close()

        def retry_from_stale_snapshot():
            db = repeatable_session()
            try:
                agent = db.get(Agent, self.agent.id)  # establish snapshot before first evaluation commits
                second_ready.set()
                with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                    outcomes["retry"] = record_leader_evaluation(
                        db, user, agent, "action", "A follow-up was dispatched")
            except Exception as exc:
                outcomes["retry_error"] = exc
            finally:
                db.close()

        first = threading.Thread(target=first_evaluation)
        first.start()
        self.assertTrue(locked.wait(3), "first evaluation did not acquire the run fence")
        retry = threading.Thread(target=retry_from_stale_snapshot)
        retry.start()
        self.assertTrue(second_ready.wait(3), "retry did not establish its snapshot")
        first.join(5); retry.join(5)

        self.assertFalse(first.is_alive())
        self.assertFalse(retry.is_alive())
        self.assertNotIn("first_error", outcomes, outcomes.get("first_error"))
        self.assertNotIn("retry_error", outcomes, outcomes.get("retry_error"))
        self.assertEqual(outcomes["first"]["id"], outcomes["retry"]["id"])

    def test_structured_action_retry_uses_fresh_receipt_after_waiting_on_run_lock(self):
        from sqlalchemy.orm import sessionmaker
        from services.team_agent_actions import apply_run_actions
        from services.team_activity import serialize_run_actions

        locked = threading.Event()
        retry_ready = threading.Event()
        outcomes = {}
        reply = '<team_actions>{"actions":[{"type":"comment","body":"one durable result"}]}</team_actions>'
        repeatable_session = sessionmaker(
            bind=self.engine.execution_options(isolation_level="REPEATABLE READ"),
            autocommit=False, autoflush=False,
        )

        def first_apply():
            db = self.Session()
            try:
                item, agent = db.get(WorkItem, self.task.id), db.get(Agent, self.agent.id)
                with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                    with serialize_run_actions(self.run.run_id):
                        locked.set()
                        if not retry_ready.wait(3):
                            raise RuntimeError("retry did not establish its snapshot")
                        outcomes["first"] = apply_run_actions(db, self.run.run_id, item, agent, reply)
            except Exception as exc:
                outcomes["first_error"] = exc
            finally:
                db.close()

        def retry_from_stale_snapshot():
            db = repeatable_session()
            try:
                item, agent = db.get(WorkItem, self.task.id), db.get(Agent, self.agent.id)
                retry_ready.set()
                with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                    outcomes["retry"] = apply_run_actions(db, self.run.run_id, item, agent, reply)
            except Exception as exc:
                outcomes["retry_error"] = exc
            finally:
                db.close()

        first = threading.Thread(target=first_apply)
        first.start()
        self.assertTrue(locked.wait(3), "first action did not acquire the run fence")
        retry = threading.Thread(target=retry_from_stale_snapshot)
        retry.start()
        self.assertTrue(retry_ready.wait(3), "retry did not establish its snapshot")
        first.join(5); retry.join(5)

        self.assertFalse(first.is_alive())
        self.assertFalse(retry.is_alive())
        self.assertNotIn("first_error", outcomes, outcomes.get("first_error"))
        self.assertNotIn("retry_error", outcomes, outcomes.get("retry_error"))
        self.assertEqual(outcomes["first"][0]["result_ref"], outcomes["retry"][0]["result_ref"])
        self.assertTrue(outcomes["retry"][0]["deduped"])
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=self.task.id).count(), 1)

    def test_uncertain_structured_action_attempt_is_not_replayed_and_blocks_no_action(self):
        from unittest.mock import patch
        from services.team_activity import record_leader_evaluation
        from services.team_agent_actions import ActionRejected, apply_run_actions

        reply = '<team_actions>{"actions":[{"type":"comment","body":"one durable result"}]}</team_actions>'
        add_comment = collab_service.add_comment

        def commit_then_raise(*args, **kwargs):
            add_comment(*args, **kwargs)
            raise RuntimeError("injected failure after comment commit")

        with patch.object(collab_service, "add_comment", side_effect=commit_then_raise) as side_effect:
            with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                with self.assertRaisesRegex(RuntimeError, "after comment commit"):
                    apply_run_actions(self.db, self.run.run_id, self.task, self.agent, reply)

                receipt = self.db.query(WorkItemActionReceipt).filter_by(
                    action_key=f"{self.run.run_id}:0").one_or_none()
                self.assertIsNotNone(receipt)
                self.assertEqual(receipt.action_type, "tool_attempt")
                with self.assertRaisesRegex(ValueError, "已执行写操作"):
                    record_leader_evaluation(self.db, {"id": "alice"}, self.agent,
                        "no_action", "there was no write")
                with self.assertRaisesRegex(ActionRejected, "结果不确定"):
                    apply_run_actions(self.db, self.run.run_id, self.task, self.agent, reply)

        side_effect.assert_called_once()
        self.assertEqual(self.db.query(WorkItemComment).filter_by(
            work_item_id=self.task.id).count(), 1)
    def test_evaluation_rechecks_removed_human_member_and_disabled_user(self):
        from services.team_activity import record_leader_evaluation
        from models.teams import TeamMember
        import auth
        from services import user_store
        self.db.query(TeamMember).filter_by(team_id=self.team.id, user_id="alice").delete()
        self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, {"id": "alice"}, self.agent, "action", "test")
            self.db.add(TeamMember(team_id=self.team.id, user_id="alice", role="owner")); self.db.commit()
            user = auth.get_user("alice"); user["active"] = False; user_store.upsert(user, self.db)
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, {"id": "alice", "active": True}, self.agent, "action", "test")
    def test_no_action_refuses_a_run_that_already_wrote_workspace_resources(self):
        from services.team_activity import record_leader_evaluation
        self.db.add(ExecutionEvent(run_id=self.run.run_id, sequence=1, event_type="tool_result",
            payload_json=json.dumps({"name": "create_task", "is_error": False, "output": "created"})))
        self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaises(ValueError):
                record_leader_evaluation(self.db, {"id": "alice"}, self.agent, "no_action", "incorrect")

    def test_no_action_refuses_a_legacy_completion_comment_without_receipt(self):
        from services.team_activity import record_leader_evaluation
        collab_service.add_comment(self.db, self.task, str(self.agent.id), "Legacy completion output",
            author_kind="agent", originator_id="alice", source_run_id=self.run.run_id)
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaisesRegex(ValueError, "已执行写操作"):
                record_leader_evaluation(self.db, {"id": "alice"}, self.agent,
                    "no_action", "The older run already posted a task result")

    def test_no_action_allows_a_write_waiting_for_human_approval(self):
        from services.team_activity import record_leader_evaluation
        self.db.add(WorkItemActionReceipt(action_key=f"{self.run.run_id}:approval-request",
            work_item_id=self.task.id, agent_id=self.agent.id,
            action_type="approval_pending", result_ref="42"))
        self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            event = record_leader_evaluation(self.db, {"id": "alice"}, self.agent,
                "no_action", "The requested write still needs human approval")
        self.assertEqual(event["data"]["outcome"], "no_action")

    def test_no_action_allows_remote_mcp_tool_waiting_for_approval(self):
        from services.team_activity import record_leader_evaluation
        pending_result = {"approval_required": True, "approval_id": 42, "status": "pending"}
        self.db.add(WorkItemActionReceipt(action_key=f"{self.run.run_id}:mcp-approval",
            work_item_id=self.task.id, agent_id=self.agent.id,
            action_type="approval_pending", result_ref="42"))
        self.db.add(ExecutionEvent(run_id=self.run.run_id, sequence=1, event_type="tool_result",
            payload_json=json.dumps({"name": "call_mcp_tool", "output": json.dumps(pending_result),
                "is_error": False})))
        self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            event = record_leader_evaluation(self.db, {"id": "alice"}, self.agent,
                "no_action", "The MCP write is still waiting for approval")
        self.assertEqual(event["data"]["outcome"], "no_action")

    def test_no_action_refuses_successful_remote_mcp_write(self):
        from services.team_activity import record_leader_evaluation
        success_result = {"content": [{"type": "text", "text": "resource updated"}], "isError": False}
        self.db.add(ExecutionEvent(run_id=self.run.run_id, sequence=1, event_type="tool_result",
            payload_json=json.dumps({"name": "call_mcp_tool", "output": json.dumps(success_result),
                "is_error": False})))
        self.db.commit()
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaisesRegex(ValueError, "已执行写操作"):
                record_leader_evaluation(self.db, {"id": "alice"}, self.agent,
                    "no_action", "incorrect")

    def test_no_action_waits_for_in_flight_workspace_write_and_fails_closed(self):
        from unittest.mock import patch
        from services.agent_chat_tools import execute
        from services.team_activity import record_leader_evaluation
        from routes.projects_api import api_create_project
        from sqlalchemy.orm import sessionmaker

        write_entered = threading.Event()
        release_write = threading.Event()
        evaluation_started = threading.Event()
        evaluation_done = threading.Event()
        outcomes = {}
        user = {"id": "alice", "role": "member", "active": True, "workspace_id": 1,
                "custom_permissions": ["project:read", "project:write"]}
        repeatable_session = sessionmaker(
            bind=self.engine.execution_options(isolation_level="REPEATABLE READ"),
            autocommit=False, autoflush=False,
        )

        def delayed_create(payload, request, db):
            write_entered.set()
            if not release_write.wait(5):
                raise RuntimeError("write test timed out")
            return api_create_project(payload, request, db)

        def write_project():
            db = self.Session()
            try:
                agent = db.get(Agent, self.agent.id)
                with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                    outcomes["write"] = execute("create_project", {"name": "parallel write"},
                                                 user=user, agent=agent, db=db)
            except Exception as exc:
                outcomes["write_error"] = exc
            finally:
                db.close()

        def evaluate_no_action():
            # Open a repeatable-read snapshot before waiting on the run fence;
            # evaluation must still see the write committed while it waited.
            db = repeatable_session()
            try:
                agent = db.get(Agent, self.agent.id)
                evaluation_started.set()
                with execution_scope(threading.Event(), task_run_id=self.run.run_id):
                    record_leader_evaluation(db, user, agent, "no_action", "nothing else to do")
                outcomes["evaluation"] = "accepted"
            except Exception as exc:
                outcomes["evaluation_error"] = exc
            finally:
                evaluation_done.set()
                db.close()

        with patch("routes.projects_api.api_create_project", side_effect=delayed_create):
            writer = threading.Thread(target=write_project)
            writer.start()
            self.assertTrue(write_entered.wait(3), "workspace write did not reach the controlled pause")
            evaluator = threading.Thread(target=evaluate_no_action)
            evaluator.start()
            self.assertTrue(evaluation_started.wait(3), "no_action evaluation did not start")
            self.assertFalse(evaluation_done.wait(0.2), "no_action passed an in-flight workspace write")
            release_write.set()
            writer.join(5); evaluator.join(5)

        self.assertFalse(writer.is_alive())
        self.assertFalse(evaluator.is_alive())
        self.assertNotIn("write_error", outcomes, outcomes.get("write_error"))
        self.assertIsInstance(outcomes.get("evaluation_error"), ValueError)
        self.assertIn("已执行写操作", str(outcomes["evaluation_error"]))
    def test_child_barrier_wakeup_preserves_leader_run_provenance(self):
        self.run.status = "succeeded"; self.db.commit()
        collab_service.create_item(self.db, creator="alice", title="Completed child", parent_id=self.task.id,
            team_id=str(self.team.id), status="done")
        wake = collab_service.queue_child_barrier_wakeup(self.db, self.task)
        self.assertIsNotNone(wake)
        self.assertTrue(wake.is_leader_run)
        self.assertEqual(wake.leader_team_id, self.team.id)
    def test_structured_cli_evaluation_is_durable_and_silent(self):
        from unittest.mock import patch
        self.run.status = "queued"; self.db.commit()
        summary = 'No action<team_actions>{"actions":[{"type":"evaluate","outcome":"no_action","reason":"已处理"}]}</team_actions>'
        with patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", return_value={"agent_message": {"content": summary, "status": "done"}}):
            collab_service.execute_queued_task_run(self.run.run_id, self.task.id, self.agent.id)
        self.db.expire_all()
        self.assertEqual(self.run.status, "succeeded", self.run.summary)
        self.assertEqual(self.task.status, "in_progress")
        self.assertEqual(self.db.query(WorkItemComment).count(), 0)
        self.assertEqual(self.db.query(ExecutionEvent).filter_by(event_type="team_leader_evaluated").count(), 1)
