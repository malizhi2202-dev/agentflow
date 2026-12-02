"""Real automation run lifecycle through the existing Agent conversation pipeline."""
import datetime
import os
import sys
import time
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models.agent import Agent  # noqa: E402
from models.automation import AutomationRun, AutomationTrigger  # noqa: E402
from models.collab import WorkItem, WorkItemRun  # noqa: E402
from services import automation_service as svc  # noqa: E402
from tests._auth_harness import AuthHarness  # noqa: E402


class TestAutomationExecutor(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def test_terminal_run_opens_breaker_when_rolling_gate_is_met(self):
        from services.automation_executor import _finish

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "熔断验收", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "验收熔断"},
        })
        now = svc.utcnow()
        rows = [AutomationRun(
            automation_id=auto.id, requested_by_id="alice", status="failed" if i < 44 else "completed",
            started_at=now - datetime.timedelta(minutes=i + 1),
        ) for i in range(49)]
        self.db.add_all(rows)
        terminal = AutomationRun(automation_id=auto.id, requested_by_id="alice", status="running", started_at=now)
        self.db.add(terminal)
        self.db.commit()

        _finish(self.db, terminal, "failed", error="runtime error", error_kind="work")

        self.db.refresh(auto)
        self.assertTrue(auto.breaker_open)
        self.assertFalse(auto.enabled)
        self.assertEqual(auto.status, "paused")
        self.assertIn("45/50", auto.breaker_reason)
        self.assertEqual(svc.run_gate(auto)[1], "breaker_open")

    def test_terminal_run_does_not_open_breaker_below_failure_threshold(self):
        from services.automation_executor import _finish

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "熔断边界", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "验收阈值"},
        })
        now = svc.utcnow()
        self.db.add_all([AutomationRun(
            automation_id=auto.id, requested_by_id="alice", status="failed" if i < 43 else "completed",
            started_at=now - datetime.timedelta(minutes=i + 1),
        ) for i in range(49)])
        terminal = AutomationRun(automation_id=auto.id, requested_by_id="alice", status="running", started_at=now)
        self.db.add(terminal)
        self.db.commit()

        _finish(self.db, terminal, "failed", error="runtime error", error_kind="work")

        self.db.refresh(auto)
        self.assertFalse(auto.breaker_open)
        self.assertTrue(auto.enabled)

    def test_stale_run_recovery_counts_toward_failure_breaker(self):
        from services.automation_executor import recover_stuck_runs

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "崩溃熔断", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "恢复器失败计数"},
        })
        now = svc.utcnow()
        self.db.add_all([AutomationRun(
            automation_id=auto.id, requested_by_id="alice", status="failed" if i < 44 else "completed",
            started_at=now - datetime.timedelta(minutes=i + 2),
        ) for i in range(49)])
        stale = AutomationRun(automation_id=auto.id, requested_by_id="alice", status="running",
                              started_at=now - datetime.timedelta(hours=1))
        self.db.add(stale)
        self.db.commit()

        self.assertEqual(recover_stuck_runs(self.db), 1)

        self.db.refresh(auto)
        self.assertEqual(stale.status, "failed")
        self.assertTrue(auto.breaker_open)

    def test_stale_schedule_run_retries_same_run_with_bounded_backoff(self):
        from services.automation_executor import recover_stuck_runs, pending_run_ids

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "定时崩溃重试", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "保持 slot 幂等"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "* * * * *", "timezone": "UTC",
        })
        run = AutomationRun(automation_id=auto.id, trigger_id=trigger.id, requested_by_id="alice", status="running",
                            schedule_slot="2026-11-17T01:00+00:00", started_at=svc.utcnow() -
                            datetime.timedelta(hours=1))
        self.db.add(run)
        self.db.commit()
        original_id = run.id

        for expected_attempt in (1, 2, 3):
            self.assertEqual(recover_stuck_runs(self.db), 1)
            self.db.refresh(run)
            self.assertEqual(run.id, original_id)
            self.assertEqual(run.schedule_slot, "2026-11-17T01:00+00:00")
            self.assertEqual(run.attempt_count, expected_attempt)
            self.assertIsNotNone(run.next_retry_at)
            run.status = "running"
            run.started_at = svc.utcnow() - datetime.timedelta(hours=1)
            self.db.commit()

        self.assertEqual(recover_stuck_runs(self.db), 1)
        self.db.refresh(run)
        self.assertEqual(run.status, "failed")
        self.assertEqual(run.attempt_count, 3)
        self.assertIsNone(run.next_retry_at)
        self.assertEqual(self.db.query(AutomationRun).filter_by(
            trigger_id=trigger.id, schedule_slot="2026-11-17T01:00+00:00").count(), 1)

    def test_concurrent_stale_schedule_recovery_claims_run_once(self):
        from services import automation_executor

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "并发崩溃恢复", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "同一失效运行只恢复一次"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "* * * * *", "timezone": "UTC",
        })
        stale = AutomationRun(automation_id=auto.id, trigger_id=trigger.id, requested_by_id="alice", status="running",
                              schedule_slot="2026-11-17T02:00+00:00",
                              started_at=svc.utcnow() - datetime.timedelta(hours=1))
        self.db.add(stale)
        self.db.commit()
        self.db.refresh(stale)
        start = threading.Barrier(2)

        def recover():
            db = self.Session()
            try:
                start.wait(timeout=5)
                return automation_executor.recover_stuck_runs(db)
            finally:
                db.close()

        # Keep both workers inside the stale-run processing window after they
        # have read candidates. Without a row claim/lock both report recovery.
        with patch.object(automation_executor, "_restore_task_link",
                          side_effect=lambda *_args: (time.sleep(0.25), None)[1]):
            with ThreadPoolExecutor(max_workers=2) as pool:
                recovered = list(pool.map(lambda _: recover(), range(2)))

        self.db.refresh(stale)
        self.assertEqual(sum(recovered), 1)
        self.assertEqual(stale.attempt_count, 1)

    def test_stale_webhook_run_only_recovers_same_run_without_duplicate_task(self):
        from services.automation_executor import (
            execute_automation_run, pending_run_ids, recover_stuck_runs,
        )

        agent = Agent(owner_id="alice", name="Webhook 恢复 Agent", runtime="dsh",
                      model_provider="cli", model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "webhook可恢复", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "同一运行安全恢复"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {"kind": "webhook"})
        run = AutomationRun(automation_id=auto.id, trigger_id=trigger.id, requested_by_id="alice",
                            status="running", spec_version=auto.spec_version,
                            input_encrypted="", started_at=svc.utcnow() - datetime.timedelta(hours=1))
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        original_run_id = run.id

        self.assertEqual(recover_stuck_runs(self.db), 1)
        self.db.refresh(run)
        self.assertEqual(run.status, "failed")
        self.assertEqual(run.attempt_count, 1)
        self.assertIsNotNone(run.next_retry_at)
        self.assertEqual(run.id, original_run_id)

        run.next_retry_at = svc.utcnow() - datetime.timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(pending_run_ids(self.db), [original_run_id])
        self.assertTrue(execute_automation_run(original_run_id, session_factory=self.Session))
        self.db.refresh(run)
        self.assertEqual(run.status, "running")
        self.assertEqual(run.id, original_run_id)
        self.assertIsNotNone(run.task_id)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 1)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=run.task_id).count(), 1)

        # A second recovery pass sees the same active task run and does not
        # enqueue a replacement task or task run.
        self.assertEqual(recover_stuck_runs(self.db), 0)
        self.db.refresh(run)
        self.assertEqual(run.status, "running")
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 1)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=run.task_id).count(), 1)

    def test_stale_webhook_run_only_repairs_task_created_before_worker_crash(self):
        from services.automation_executor import (
            execute_automation_run, reconcile_linked_task_runs, recover_stuck_runs,
        )

        agent = Agent(owner_id="alice", name="Webhook 已建任务 Agent", runtime="dsh",
                      model_provider="cli", model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "webhook任务恢复", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "复用已提交任务"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {"kind": "webhook"})
        run = AutomationRun(automation_id=auto.id, trigger_id=trigger.id, requested_by_id="alice",
                            status="running", spec_version=auto.spec_version,
                            started_at=svc.utcnow() - datetime.timedelta(hours=1))
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        existing_task = WorkItem(
            title="已提交任务", description="worker 在记录任务运行前中断", creator_id="alice",
            status="todo", triage_state="triaged", assignee_kind="agent",
            assignee_id=str(agent.id), automation_run_id=run.id,
        )
        self.db.add(existing_task)
        self.db.commit()
        self.db.refresh(existing_task)

        # The production loop reconciles linked tasks before stale-run recovery.
        self.assertEqual(reconcile_linked_task_runs(self.db), 0)
        self.db.refresh(run)
        self.assertEqual(run.status, "running")
        self.assertEqual(recover_stuck_runs(self.db), 1)
        self.db.refresh(run)
        self.assertEqual(run.task_id, existing_task.id)
        self.assertEqual(run.attempt_count, 1)
        self.assertIsNotNone(run.next_retry_at)

        run.next_retry_at = svc.utcnow() - datetime.timedelta(seconds=1)
        self.db.commit()
        self.assertTrue(execute_automation_run(run.id, session_factory=self.Session))
        self.db.refresh(run)
        self.assertEqual(run.status, "running")
        self.assertEqual(run.task_id, existing_task.id)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 1)
        task_runs = self.db.query(WorkItemRun).filter_by(work_item_id=existing_task.id).all()
        self.assertEqual(len(task_runs), 1)

    def test_stale_webhook_create_issue_finishes_from_existing_task_link(self):
        from services.automation_executor import reconcile_linked_task_runs, recover_stuck_runs

        agent = Agent(owner_id="alice", name="Webhook issue Agent", runtime="dsh",
                      model_provider="cli", model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "webhook已建任务", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "create_issue", "runbook": {"goal": "只修复运行关联"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {"kind": "webhook"})
        run = AutomationRun(automation_id=auto.id, trigger_id=trigger.id, requested_by_id="alice",
                            status="running", spec_version=auto.spec_version,
                            started_at=svc.utcnow() - datetime.timedelta(hours=1))
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        existing_task = WorkItem(
            title="已创建任务", description="副作用已提交", creator_id="alice",
            status="todo", triage_state="triaged", assignee_kind="agent",
            assignee_id=str(agent.id), automation_run_id=run.id,
        )
        self.db.add(existing_task)
        self.db.commit()

        # Recovery loop order is reconciliation first, stale recovery second.
        self.assertEqual(reconcile_linked_task_runs(self.db), 1)
        self.db.refresh(run)
        self.assertEqual(run.status, "completed")
        self.assertEqual(run.task_id, existing_task.id)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 1)
        self.assertEqual(recover_stuck_runs(self.db), 0)

    def test_breaker_notice_targets_creator_and_fallback_admin(self):
        from models.collab import InboxItem
        from services.automation_executor import _notify_automation_paused

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "告警收件人", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "通知创建者"},
        })
        stats = {"window_days": 7, "failed": 45, "sample": 50, "rate": 0.9}

        _notify_automation_paused(self.db, auto, stats)
        rows = self.db.query(InboxItem).filter_by(event_type="automation").all()
        self.assertEqual([row.user_id for row in rows], ["alice"])
        self.assertIn("45/50", rows[0].body)
        self.assertTrue(rows[0].action_required)

        auto.created_by = "deleted-user"
        self.db.commit()
        _notify_automation_paused(self.db, auto, stats)
        rows = self.db.query(InboxItem).filter_by(event_type="automation").order_by(
            InboxItem.id.asc()).all()
        self.assertEqual([row.user_id for row in rows], ["alice", "root"])

        # A later breaker cycle after manual recovery is a new event, not deduped
        # against the previous identical failure summary.
        _notify_automation_paused(self.db, auto, stats)
        self.assertEqual(self.db.query(InboxItem).filter_by(
            user_id="root", event_type="automation").count(), 2)

    def test_run_only_creates_linked_task_and_does_not_create_an_issue(self):
        from services.automation_executor import execute_automation_run

        agent = Agent(owner_id="alice", name="日常助手", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "日会总结", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only",
            "runbook": {"goal": "汇总待审 PR", "background": "仓库 Alpha",
                        "constraints": "不修改代码", "steps": "拉取并总结"},
        })
        run = AutomationRun(automation_id=auto.id, trigger_id=None, requested_by_id="alice", status="queued",
                            summary="等待执行", spec_version=auto.spec_version)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        with patch("services.chat_service.chat_service.send_message") as send:
            execute_automation_run(run.id, session_factory=self.Session)
            self.assertFalse(execute_automation_run(run.id, session_factory=self.Session))

        self.db.refresh(run)
        self.assertEqual(run.status, "running", run.error)
        self.assertIsNotNone(run.task_id)
        item = self.db.query(WorkItem).filter_by(id=run.task_id).one()
        self.assertIn("汇总待审 PR", item.description)
        self.assertEqual(item.automation_run_id, run.id)
        self.assertEqual(item.assignee_kind, "agent")
        self.assertEqual(item.assignee_id, str(agent.id))
        self.assertEqual(item.triage_state, "triaged")
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=item.id).count(), 1)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 1)
        send.assert_not_called()

        from services.automation_executor import reconcile_linked_task_runs
        task_run = self.db.query(WorkItemRun).filter_by(work_item_id=item.id).one()
        task_run.status = "succeeded"
        item.status = "in_review"
        self.db.commit()
        self.assertEqual(reconcile_linked_task_runs(self.db), 1)
        self.db.refresh(run)
        self.assertEqual(run.status, "completed")

    def test_project_binding_is_copied_to_tasks_for_both_execution_modes(self):
        from models.project import Project
        from services.automation_executor import _ensure_automation_task

        project = Project(owner_id="alice", workspace_id=1, name="Dispatch project",
                          requirement_raw="", requirement_type="text", parsed_summary="",
                          status="pending", visibility="private")
        agent = Agent(owner_id="alice", name="Project runner", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add_all([project, agent])
        self.db.commit()
        self.db.refresh(project)
        self.db.refresh(agent)

        for mode in ("create_issue", "run_only"):
            auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
                "name": f"Project task {mode}", "owner_track": "agent",
                "owner_id_ref": str(agent.id), "exec_mode": mode,
                "runbook": {"goal": f"{mode} project task"}, "project_id": project.id,
            })
            run = AutomationRun(automation_id=auto.id, requested_by_id="alice",
                                workspace_id=1, status="running", spec_version=auto.spec_version)
            self.db.add(run)
            self.db.commit()
            task_id = _ensure_automation_task(
                self.db, auto, run, agent,
                {"exec_mode": mode, "runbook": {"goal": f"{mode} project task"},
                 "project_id": project.id}, {},
                actor={"id": "alice", "role": "member", "workspace_id": 1},
            )
            task = self.db.get(WorkItem, task_id)
            self.assertEqual(task.project_id, project.id)

    def test_project_access_revocation_after_enqueue_fails_before_task_creation(self):
        import json
        from models.automation import RuleVersion
        from models.project import Project, ProjectMember
        from services.automation_executor import execute_automation_run

        project = Project(owner_id="bob", workspace_id=1, name="Revoked project",
                          requirement_raw="", requirement_type="text", parsed_summary="",
                          status="pending", visibility="private")
        agent = Agent(owner_id="alice", name="Project runner", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add_all([project, agent])
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="alice", added_by="bob"))
        self.db.commit()
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "Revoked project run", "owner_track": "agent",
            "owner_id_ref": str(agent.id), "exec_mode": "create_issue",
            "runbook": {"goal": "Must not create after revocation"},
        })
        version = self.db.query(RuleVersion).filter_by(
            automation_id=auto.id, version=1).one()
        spec = json.loads(version.spec_json)
        spec["project_id"] = project.id
        version.spec_json = json.dumps(spec)
        run = AutomationRun(automation_id=auto.id, requested_by_id="alice", workspace_id=1,
                            status="queued", spec_version=1)
        self.db.add(run)
        self.db.query(ProjectMember).filter_by(project_id=project.id, user_id="alice").delete()
        self.db.commit()

        self.assertTrue(execute_automation_run(run.id, session_factory=self.Session))
        self.db.refresh(run)
        self.assertEqual(run.status, "failed")
        self.assertIn("项目", run.error)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 0)

    def test_manual_run_dispatches_task_in_the_request_workspace(self):
        from services.automation_executor import execute_automation_run

        agent = Agent(owner_id="alice", name="工作区助手", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "自定义工作区自动化", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "在选择的工作区派发"},
        })
        workspace_response = self.client("alice").post(
            "/api/workspaces", json={"name": "自动化执行上下文"})
        self.assertEqual(workspace_response.status_code, 201, workspace_response.text)
        workspace_id = workspace_response.json()["workspace"]["id"]
        run = AutomationRun(automation_id=auto.id, trigger_id=None, requested_by_id="alice",
                            workspace_id=workspace_id, status="queued", spec_version=auto.spec_version)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)

        with patch("services.chat_service.chat_service.send_message"):
            self.assertTrue(execute_automation_run(run.id, session_factory=self.Session))

        task = self.db.query(WorkItem).filter_by(automation_run_id=run.id).one()
        self.assertEqual(task.workspace_id, workspace_id)
        self.assertEqual(run.workspace_id, workspace_id)

    def test_manual_run_fails_closed_when_workspace_membership_is_revoked(self):
        from models.workspace import WorkspaceMember
        from services.automation_executor import execute_automation_run

        agent = Agent(owner_id="alice", name="撤权工作区助手", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "撤权后拒绝自动化", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "撤权后不得派发"},
        })
        workspace_response = self.client("alice").post(
            "/api/workspaces", json={"name": "撤权执行上下文"})
        self.assertEqual(workspace_response.status_code, 201, workspace_response.text)
        workspace_id = workspace_response.json()["workspace"]["id"]
        run = AutomationRun(automation_id=auto.id, trigger_id=None, requested_by_id="alice",
                            workspace_id=workspace_id, status="queued", spec_version=auto.spec_version)
        self.db.add(run)
        self.db.commit()
        self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="alice").delete()
        self.db.commit()

        with patch("services.chat_service.chat_service.send_message") as send:
            self.assertTrue(execute_automation_run(run.id, session_factory=self.Session))

        self.db.refresh(run)
        self.assertEqual(run.status, "failed")
        self.assertIn("发起人已失效", run.error)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 0)
        send.assert_not_called()

    def test_run_only_rejects_offline_runtime_without_creating_a_task(self):
        from services.automation_executor import execute_automation_run, pending_run_ids

        agent = Agent(owner_id="alice", name="本地助手", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "离线后续跑", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "恢复后执行"},
        })
        run = AutomationRun(automation_id=auto.id, trigger_id=None, requested_by_id="alice", status="queued",
                            summary="等待执行", spec_version=auto.spec_version)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)

        with patch("services.chat_queue.runtime_is_offline", return_value=True), \
             patch("services.chat_service.chat_service.send_message") as send:
            self.assertEqual(pending_run_ids(self.db), [run.id])
            self.assertTrue(execute_automation_run(run.id, session_factory=self.Session))
            self.assertEqual(pending_run_ids(self.db), [])
        send.assert_not_called()
        self.db.refresh(run)
        self.assertEqual(run.status, "skipped")
        self.assertIsNotNone(run.finished_at)
        self.assertIn("运行时离线", run.error)
        self.assertIsNone(run.task_id)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 0)
        self.assertEqual(self.db.query(WorkItemRun).join(
            WorkItem, WorkItemRun.work_item_id == WorkItem.id
        ).filter(WorkItem.automation_run_id == run.id).count(), 0)

    def test_create_issue_keeps_task_queued_when_runtime_is_offline(self):
        from services.automation_executor import execute_automation_run

        agent = Agent(owner_id="alice", name="离线任务助手", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "离线仍可跟进", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "create_issue", "runbook": {"goal": "留下可追踪任务"},
        })
        run = AutomationRun(automation_id=auto.id, requested_by_id="alice", status="queued", spec_version=auto.spec_version)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)

        with patch("services.chat_queue.runtime_is_offline", return_value=True), \
             patch("services.chat_service.chat_service.send_message") as send:
            self.assertTrue(execute_automation_run(run.id, session_factory=self.Session))
        send.assert_not_called()
        self.db.refresh(run)
        self.assertEqual(run.status, "completed")
        item = self.db.query(WorkItem).filter_by(automation_run_id=run.id).one()
        self.assertEqual(item.assignee_id, str(agent.id))
        task_run = self.db.query(WorkItemRun).filter_by(work_item_id=item.id).one()
        self.assertEqual(task_run.status, "queued")

    def test_queued_task_run_does_not_start_while_agent_runtime_is_offline(self):
        from services.collab_service import execute_queued_task_run

        agent = Agent(owner_id="alice", name="离线助手", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.flush()
        item = WorkItem(title="离线任务", description="恢复后执行", creator_id="alice",
                        originator_id="alice", assignee_kind="agent", assignee_id=str(agent.id),
                        status="todo", triage_state="triaged")
        self.db.add(item)
        self.db.flush()
        task_run = WorkItemRun(work_item_id=item.id, agent_id=agent.id, run_id="offline-run",
                               status="queued", originator_id="alice")
        self.db.add(task_run)
        self.db.commit()

        with patch("database.SessionLocal", return_value=self.Session()), \
             patch("services.chat_queue.runtime_is_offline", return_value=True), \
             patch("services.chat_service.ChatService.send_message") as send:
            execute_queued_task_run("offline-run", item.id, agent.id)

        self.db.refresh(task_run)
        self.assertEqual(task_run.status, "queued")
        self.assertEqual(item.status, "todo")
        self.assertIsNone(task_run.worker_id)
        send.assert_not_called()

    def test_run_only_task_executes_through_normal_worker_and_closes_automation_run(self):
        from services.automation_executor import execute_automation_run, reconcile_linked_task_runs
        from services.collab_service import execute_queued_task_run
        from models.conversation import Conversation

        agent = Agent(owner_id="alice", name="自动化任务 Agent", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "巡检自动化", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "检查服务状态", "steps": "读取健康检查"},
        })
        workspace_response = self.client("alice").post(
            "/api/workspaces", json={"name": "自动化任务对话工作区"})
        self.assertEqual(workspace_response.status_code, 201, workspace_response.text)
        workspace_id = workspace_response.json()["workspace"]["id"]
        run = AutomationRun(automation_id=auto.id, trigger_id=None, requested_by_id="alice", status="queued",
                            workspace_id=workspace_id, spec_version=auto.spec_version)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)

        with patch("services.chat_service.ChatService.send_message", side_effect=lambda **kwargs: {
            "conversation_id": kwargs["conversation_id"],
            "agent_message": {"status": "done", "content": "服务健康"},
        }), patch("services.llm_providers.get_provider", return_value=object()), \
             patch("database.SessionLocal", self.Session):
            self.assertTrue(execute_automation_run(run.id, session_factory=self.Session))
            self.db.refresh(run)
            item = self.db.query(WorkItem).filter_by(id=run.task_id).one()
            task_run = self.db.query(WorkItemRun).filter_by(work_item_id=item.id).one()
            execute_queued_task_run(task_run.run_id, item.id, agent.id)
            self.db.expire_all()
            self.assertEqual(reconcile_linked_task_runs(self.db), 1)

        self.db.refresh(run)
        self.assertEqual(run.status, "completed")
        self.assertEqual(run.task_id, item.id)
        self.assertEqual(self.db.get(WorkItem, item.id).status, "in_review")
        self.assertEqual(self.db.query(WorkItemRun).filter_by(id=task_run.id).one().status, "succeeded")
        task_conversation = self.db.query(Conversation).filter_by(
            id=task_run.conversation_id).one()
        self.assertEqual(task_conversation.workspace_id, workspace_id)
        self.assertNotIn("service status", run.error)

    def test_reconciliation_preserves_failed_and_cancelled_task_outcomes(self):
        from services.automation_executor import _ensure_automation_task, _resolve_agent, _version_spec, reconcile_linked_task_runs

        agent = Agent(owner_id="alice", name="任务执行者", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "任务终态", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "执行并记录终态"},
        })
        failed = AutomationRun(automation_id=auto.id, requested_by_id="alice", status="running", spec_version=auto.spec_version)
        cancelled = AutomationRun(automation_id=auto.id, requested_by_id="alice", status="running", spec_version=auto.spec_version)
        self.db.add_all([failed, cancelled])
        self.db.commit()
        self.db.refresh(failed)
        self.db.refresh(cancelled)
        spec = _version_spec(self.db, failed)
        for row, state in ((failed, "failed"), (cancelled, "cancelled")):
            task_id = _ensure_automation_task(self.db, auto, row, agent, spec, {})
            row.task_id = task_id
            task = self.db.get(WorkItem, task_id)
            task.status = "in_progress"
            task_run = self.db.query(WorkItemRun).filter_by(work_item_id=task_id).one()
            task_run.status = state
        self.db.commit()

        self.assertEqual(reconcile_linked_task_runs(self.db), 2)
        self.db.refresh(failed)
        self.db.refresh(cancelled)
        self.assertEqual(failed.status, "failed")
        self.assertEqual(cancelled.status, "cancelled")

    def test_active_linked_task_is_not_failed_by_stale_automation_recovery(self):
        from services.automation_executor import _ensure_automation_task, _version_spec, recover_stuck_runs

        agent = Agent(owner_id="alice", name="长任务 Agent", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "长运行", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "执行较长任务"},
        })
        run = AutomationRun(automation_id=auto.id, requested_by_id="alice", status="running", spec_version=auto.spec_version,
                            started_at=svc.utcnow() - datetime.timedelta(hours=1))
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        task_id = _ensure_automation_task(self.db, auto, run, agent, _version_spec(self.db, run), {})
        queued_task_run = self.db.query(WorkItemRun).filter_by(work_item_id=task_id).one()
        self.assertIn(queued_task_run.status, ("queued", "running"), queued_task_run.status)

        self.assertEqual(recover_stuck_runs(self.db), 0)
        self.db.refresh(run)
        self.assertEqual(run.status, "running")
        self.assertEqual(run.task_id, task_id)

    def test_retry_repairs_task_commit_crash_without_creating_duplicate_task_or_run(self):
        from services.automation_executor import execute_automation_run

        agent = Agent(owner_id="alice", name="恢复 Agent", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "恢复任务", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "重试不重复派发"},
        })
        run = AutomationRun(automation_id=auto.id, requested_by_id="alice", status="queued", spec_version=auto.spec_version)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        existing = WorkItem(title="恢复任务", description="已提交的任务", creator_id="alice",
                             status="todo", triage_state="triaged", assignee_kind="agent",
                             assignee_id=str(agent.id), automation_run_id=run.id)
        self.db.add(existing)
        self.db.commit()
        self.db.refresh(existing)

        self.assertTrue(execute_automation_run(run.id, session_factory=self.Session))
        self.db.refresh(run)
        self.assertEqual(run.status, "running")
        self.assertEqual(run.task_id, existing.id)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run.id).count(), 1)
        task_runs = self.db.query(WorkItemRun).filter_by(work_item_id=existing.id).all()
        self.assertEqual(len(task_runs), 1)
        self.assertEqual(task_runs[0].status, "queued")

    def test_queued_chat_message_is_consumed_without_sending_automation_twice(self):
        from models.conversation import Conversation
        from models.message import Message
        from services.automation_executor import execute_automation_run, pending_run_ids

        agent = Agent(owner_id="alice", name="本地助手", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "排队恢复", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "run_only", "runbook": {"goal": "只提交一次"},
        })
        run = AutomationRun(automation_id=auto.id, trigger_id=None, requested_by_id="alice", status="queued",
                            summary="等待执行", spec_version=auto.spec_version)
        conversation = Conversation(agent_id=agent.id, owner_id="alice", channel_type="automation")
        self.db.add_all([run, conversation])
        self.db.commit()
        self.db.refresh(run)
        self.db.refresh(conversation)
        pending = Message(conversation_id=conversation.id, role="agent", content="等待运行时", status="pending")
        self.db.add(pending)
        self.db.commit()
        self.db.refresh(pending)
        run.agent_message_id = pending.id
        self.db.commit()

        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.chat_service.chat_service.send_message", return_value={
                 "queued": True, "agent_message": {"id": pending.id, "status": "pending", "content": "等待运行时"},
             }) as send:
            execute_automation_run(run.id, session_factory=self.Session)
        self.db.refresh(run)
        self.assertEqual(run.status, "queued")
        self.assertEqual(run.agent_message_id, pending.id)
        self.assertEqual(pending_run_ids(self.db), [])

        pending.status = "done"
        pending.content = "恢复后完成"
        self.db.commit()
        with patch("services.chat_queue.runtime_is_offline", return_value=True), \
             patch("services.chat_service.chat_service.send_message") as send_again:
            self.assertEqual(pending_run_ids(self.db), [run.id])
            execute_automation_run(run.id, session_factory=self.Session)
        send_again.assert_not_called()
        send.assert_not_called()
        self.db.refresh(run)
        self.assertEqual(run.status, "completed")
        self.assertEqual(run.summary, "恢复后完成")

    def test_schedule_trigger_enqueues_only_one_run_per_utc_minute(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "每分钟巡检", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "巡检"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "* * * * *", "timezone": "Asia/Shanghai",
        })
        trigger.created_at = datetime.datetime(2026, 11, 16, 2, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()
        now = datetime.datetime(2026, 11, 16, 2, 3, tzinfo=datetime.timezone.utc)

        first = enqueue_due_schedules(self.db, now)
        second = enqueue_due_schedules(self.db, now)

        rows = self.db.query(AutomationRun).filter_by(
            automation_id=auto.id, trigger_id=trigger.id,
        ).all()
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].status, "queued")
        self.assertEqual(rows[0].schedule_slot, "2026-11-16T02:03+00:00")

    def test_schedule_run_inherits_automation_workspace(self):
        from services.automation_executor import enqueue_due_schedules

        workspace = self.client("alice").post(
            "/api/workspaces", json={"name": "Scheduled automation workspace"})
        self.assertEqual(workspace.status_code, 201, workspace.text)
        workspace_id = workspace.json()["workspace"]["id"]
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "Workspace schedule", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "workspace inheritance"},
        }, workspace_id=workspace_id)
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "* * * * *", "timezone": "UTC",
        })
        trigger.created_at = datetime.datetime(2026, 11, 16, 2, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()

        self.assertEqual(enqueue_due_schedules(
            self.db, datetime.datetime(2026, 11, 16, 2, 3, tzinfo=datetime.timezone.utc)), 1)
        run = self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).one()
        self.assertEqual(run.workspace_id, workspace_id)

    def test_schedule_with_missing_creator_does_not_inherit_automation_owner(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "无创建者触发器", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "检查"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "* * * * *", "timezone": "Asia/Shanghai",
        })
        trigger.created_by = ""
        trigger.created_at = datetime.datetime(2026, 11, 16, 2, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()

        self.assertEqual(enqueue_due_schedules(
            self.db, datetime.datetime(2026, 11, 16, 2, 3, tzinfo=datetime.timezone.utc)), 1)
        run = self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).one()
        self.assertEqual(run.requested_by_id, "")

    def test_schedule_catches_up_latest_occurrence_after_dispatcher_pause(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "漏点补发", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "补发"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "0 * * * *", "timezone": "UTC",
        })
        trigger.created_at = datetime.datetime(2026, 11, 16, 8, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()

        added = enqueue_due_schedules(
            self.db, datetime.datetime(2026, 11, 16, 12, 10, tzinfo=datetime.timezone.utc),
        )

        rows = self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).all()
        self.assertEqual(added, 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].schedule_slot, "2026-11-16T12:00+00:00")

    def test_schedule_catches_up_occurrence_within_mutica_24_hour_window(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "24 小时内补发", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "补发"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC",
        })
        trigger.created_at = datetime.datetime(2026, 11, 16, 8, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()

        added = enqueue_due_schedules(
            self.db, datetime.datetime(2026, 11, 17, 8, 59, tzinfo=datetime.timezone.utc),
        )

        rows = self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).all()
        self.assertEqual(added, 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].schedule_slot, "2026-11-16T09:00+00:00")

    def test_schedule_does_not_catch_up_occurrence_older_than_mutica_24_hour_window(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "过期不补发", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "不补发"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC",
        })
        trigger.created_at = datetime.datetime(2026, 11, 16, 8, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()

        added = enqueue_due_schedules(
            self.db, datetime.datetime(2026, 11, 17, 9, 1, tzinfo=datetime.timezone.utc),
        )

        self.assertEqual(added, 0)
        self.assertEqual(self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).count(), 0)

    def test_schedule_skips_nonexistent_spring_forward_wall_time(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "夏令时跳过不存在的时间", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "不存在的 02:30 不运行"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "30 2 * * *", "timezone": "America/New_York",
        })
        trigger.created_at = datetime.datetime(2026, 3, 6, 0, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()

        before_gap = enqueue_due_schedules(
            self.db, datetime.datetime(2026, 3, 7, 7, 31, tzinfo=datetime.timezone.utc),
        )
        after_gap = enqueue_due_schedules(
            self.db, datetime.datetime(2026, 3, 8, 7, 29, tzinfo=datetime.timezone.utc),
        )

        rows = self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).order_by(
            AutomationRun.schedule_slot.asc(),
        ).all()
        self.assertEqual(before_gap, 1)
        self.assertEqual(after_gap, 0)
        self.assertEqual([row.schedule_slot for row in rows], ["2026-03-07T07:30+00:00"])

    def test_schedule_treats_fall_back_repeated_wall_time_as_distinct_utc_slots(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "夏令时回拨的两个 UTC 槽", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "验证重复小时"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "30 1 * * *", "timezone": "America/New_York",
        })
        trigger.created_at = datetime.datetime(2026, 10, 31, 0, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()

        first_fold = enqueue_due_schedules(
            self.db, datetime.datetime(2026, 11, 1, 5, 31, tzinfo=datetime.timezone.utc),
        )
        second_fold = enqueue_due_schedules(
            self.db, datetime.datetime(2026, 11, 1, 6, 31, tzinfo=datetime.timezone.utc),
        )

        rows = self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).order_by(
            AutomationRun.schedule_slot.asc(),
        ).all()
        self.assertEqual(first_fold, 1)
        self.assertEqual(second_fold, 1)
        self.assertEqual(
            [row.schedule_slot for row in rows],
            ["2026-11-01T05:30+00:00", "2026-11-01T06:30+00:00"],
        )

    def test_schedule_does_not_backfill_occurrence_before_trigger_creation(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "创建前不补发", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "不补发"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC",
        })
        trigger.created_at = datetime.datetime(2026, 11, 16, 9, 5, tzinfo=datetime.timezone.utc)
        self.db.commit()

        added = enqueue_due_schedules(
            self.db, datetime.datetime(2026, 11, 16, 9, 10, tzinfo=datetime.timezone.utc),
        )

        self.assertEqual(added, 0)
        self.assertEqual(self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).count(), 0)

    def test_concurrent_schedule_catch_up_creates_one_canonical_occurrence(self):
        from services.automation_executor import enqueue_due_schedules

        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "并发补发去重", "owner_track": "agent", "owner_id_ref": "1",
            "exec_mode": "run_only", "runbook": {"goal": "只补一次"},
        })
        trigger, _ = svc.add_trigger(self.db, auto, {
            "kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC",
        })
        trigger.created_at = datetime.datetime(2026, 11, 16, 8, 0, tzinfo=datetime.timezone.utc)
        self.db.commit()
        now = datetime.datetime(2026, 11, 16, 9, 10, tzinfo=datetime.timezone.utc)

        def enqueue():
            with self.Session() as db:
                return enqueue_due_schedules(db, now)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _idx: enqueue(), range(2)))

        rows = self.db.query(AutomationRun).filter_by(trigger_id=trigger.id).all()
        self.assertEqual(sum(results), 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].schedule_slot, "2026-11-16T09:00+00:00")

    def test_ensure_automation_task_mode_creates_and_dispatches_a_real_task_once(self):
        from services.automation_executor import execute_automation_run

        agent = Agent(owner_id="alice", name="任务执行者", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        auto = svc.create(self.db, {"id": "alice", "role": "member"}, {
            "name": "每日巡检", "owner_track": "agent", "owner_id_ref": str(agent.id),
            "exec_mode": "create_issue",
            "runbook": {"goal": "检查服务健康", "background": "生产环境", "steps": "读取健康检查"},
        })
        run = AutomationRun(automation_id=auto.id, trigger_id=None, requested_by_id="alice", status="queued",
                            summary="等待执行", spec_version=auto.spec_version)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)

        with patch("services.chat_service.chat_service.send_message") as send_chat:
            execute_automation_run(run.id, session_factory=self.Session)
            self.assertFalse(execute_automation_run(run.id, session_factory=self.Session))
        send_chat.assert_not_called()

        self.db.refresh(run)
        self.assertEqual(run.status, "completed")
        item = self.db.query(WorkItem).filter_by(automation_run_id=run.id).one()
        self.assertEqual(run.task_id, item.id)
        self.assertEqual(item.assignee_kind, "agent")
        self.assertEqual(item.assignee_id, str(agent.id))
        self.assertEqual(item.triage_state, "triaged")
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=item.id).count(), 1)


if __name__ == "__main__":
    unittest.main()
