"""Task execution preserves the initiating human's identity and current access."""
import unittest
from unittest.mock import patch

from sqlalchemy.orm import sessionmaker

from models import Base
from models.agent import Agent
from services import collab_service as cs
from tests._mysql_harness import reset_mysql_test_engine


class TaskExecutionIdentityTests(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.sessions = sessionmaker(bind=self.engine)
        self.db = self.sessions()
        from models.workspace import Workspace, WorkspaceMember
        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        self.db.commit()
        self.agent = Agent(owner_id="bob", name="Shared worker", visibility="public",
                           model_provider="openai", model_name="test", api_key_encrypted="", status="standby")
        self.db.add(self.agent)
        self.db.commit()
        self.item = cs.create_item(self.db, creator="alice", title="Alice's task",
                                  assignee_kind="agent", assignee_id=str(self.agent.id),
                                  status="todo", triage_state="triaged")
        self.run = cs.record_run(self.db, self.item, "identity-run", agent_id=self.agent.id)

    def tearDown(self):
        self.db.close()

    def execute(self, user):
        with patch("database.SessionLocal", self.sessions), patch("auth.get_user", return_value=user), \
             patch("services.llm_providers.get_provider"), \
             patch("services.chat_service.ChatService.send_message", return_value={
                 "agent_message": {"content": "Result", "status": "done"}
             }) as send:
            cs.execute_queued_task_run(self.run.run_id, self.item.id, self.agent.id)
        self.db.expire_all()
        return send

    def test_shared_agent_runs_as_initiator(self):
        user = {"id": "alice", "role": "member", "active": True}
        send = self.execute(user)
        self.assertEqual(send.call_args.kwargs["owner_id"], "alice")
        self.assertEqual(send.call_args.kwargs["actor"], {**user, "workspace_id": 1})
        self.assertEqual(self.run.status, "succeeded")

    def test_disabled_initiator_cannot_execute_queued_work(self):
        send = self.execute({"id": "alice", "role": "member", "active": False})
        send.assert_not_called()
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.run.cancel_reason, "context_revoked")

    def test_revoked_public_agent_cannot_execute_queued_work(self):
        self.agent.visibility = "private"
        self.db.commit()
        send = self.execute({"id": "alice", "role": "member", "active": True})
        send.assert_not_called()
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.run.cancel_reason, "context_revoked")

    def test_archived_agent_cancels_queued_work_before_runtime_start(self):
        self.agent.status = "archived"
        self.db.commit()
        send = self.execute({"id": "alice", "role": "member", "active": True})
        send.assert_not_called()
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.run.cancel_reason, "context_revoked")

    def test_cancel_queued_run_keeps_task_and_prevents_execution(self):
        cs.cancel_task_run(self.db, self.run)
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.item.status, "todo")
        self.execute({"id": "alice", "role": "member", "active": True}).assert_not_called()

    def test_task_parked_after_enqueue_preserves_admitted_run(self):
        self.item.status = "blocked"
        self.db.commit()
        send = self.execute({"id": "alice", "role": "member", "active": True})
        send.assert_called_once()
        self.assertEqual(self.run.status, "succeeded")

    def test_project_access_is_rechecked_before_execution(self):
        from models.project import Project
        project = Project(owner_id="bob", name="私有项目", visibility="private")
        self.db.add(project)
        self.db.flush()
        self.item.project_id = project.id
        self.db.commit()
        self.execute({"id": "alice", "role": "member", "active": True}).assert_not_called()
        self.assertEqual(self.run.status, "cancelled")
        self.assertEqual(self.run.cancel_reason, "context_revoked")

    def test_retry_creates_new_run_and_preserves_failure(self):
        self.run.status = "failed"
        self.run.summary = "original failure"
        self.db.commit()
        retried = cs.retry_task_run(self.db, self.item, self.run, "alice")
        self.assertNotEqual(retried.run_id, self.run.run_id)
        self.assertEqual(retried.action_scope_id, self.run.run_id)
        self.assertEqual(retried.status, "queued")
        self.assertEqual(self.run.status, "failed")
        self.assertEqual(self.run.summary, "original failure")

        retried.status = "failed"
        self.db.commit()
        retried_again = cs.retry_task_run(self.db, self.item, retried, "alice")
        self.assertEqual(retried_again.action_scope_id, self.run.run_id)

    def test_successful_execution_requests_review_instead_of_leaving_task_running(self):
        self.execute({"id": "alice", "role": "member", "active": True})
        self.assertEqual(self.run.status, "succeeded")
        self.assertEqual(self.item.status, "in_review")

    def test_agent_can_submit_own_task_for_review_without_cancelling_run(self):
        self._transition_during_execution("in_review", own=True, expected="succeeded")

    def test_agent_can_complete_own_task_and_keep_result(self):
        self._transition_during_execution("done", own=True, expected="succeeded")

    def test_agent_can_report_blocked_without_losing_explanation(self):
        self._transition_during_execution("blocked", own=True, expected="succeeded")

    def test_human_review_transition_does_not_stop_running_agent(self):
        self._transition_during_execution("in_review", own=False, expected="succeeded")

    def test_human_completion_does_not_stop_running_agent(self):
        self._transition_during_execution("done", own=False, expected="succeeded")

    def _transition_during_execution(self, status, own, expected):
        from services.execution_control import execution_scope
        import threading
        def send(**kwargs):
            db = kwargs["db"]
            item = db.get(type(self.item), self.item.id)
            if own:
                cs.change_status(db, item, "alice", status)
            else:
                # An HTTP request has no current worker execution context.
                with execution_scope(threading.Event()):
                    cs.change_status(db, item, "alice", status)
            return {"agent_message": {"content": "Delivered result", "status": "done"}}
        with patch("database.SessionLocal", self.sessions), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider"), \
             patch("services.chat_service.ChatService.send_message", side_effect=send):
            cs.execute_queued_task_run(self.run.run_id, self.item.id, self.agent.id)
        self.db.expire_all()
        self.assertEqual(self.run.status, expected)
        self.assertEqual(self.item.status, status)
        if own:
            from models.collab import WorkItemComment
            self.assertTrue(self.db.query(WorkItemComment).filter_by(
                work_item_id=self.item.id, body="Delivered result").first())

    def test_team_action_failure_is_recorded_as_failed_with_output_preserved(self):
        with patch("services.team_agent_actions.apply_run_actions", side_effect=ValueError("协作动作被拒绝")):
            self.execute({"id": "alice", "role": "member", "active": True})
        self.assertEqual(self.run.status, "failed")
        self.assertIn("Result", self.run.summary)
        self.assertIn("协作动作被拒绝", self.run.summary)
        self.assertEqual(self.item.status, "in_progress")

    def test_run_is_not_successful_until_all_team_actions_finish(self):
        observed = []
        def apply(db, run_id, item, agent, reply):
            db.expire_all()
            observed.append(db.query(type(self.run)).filter_by(run_id=run_id).one().status)
            return []
        with patch("services.team_agent_actions.apply_run_actions", side_effect=apply):
            self.execute({"id": "alice", "role": "member", "active": True})
        self.assertEqual(observed, ["running"])
        self.assertEqual(self.run.status, "succeeded")

    def test_user_revoked_after_generation_cannot_apply_team_actions(self):
        active = {"id": "alice", "role": "member", "active": True}
        inactive = dict(active, active=False)
        with patch("database.SessionLocal", self.sessions), \
             patch("auth.get_user", side_effect=[active, inactive]), \
             patch("services.llm_providers.get_provider"), \
             patch("services.chat_service.ChatService.send_message", return_value={
                 "agent_message": {"content": "Result", "status": "done"}}), \
             patch("services.team_agent_actions.apply_run_actions", return_value=[]) as actions:
            cs.execute_queued_task_run(self.run.run_id, self.item.id, self.agent.id)
        self.db.expire_all()
        actions.assert_not_called()
        self.assertEqual(self.run.status, "failed")
