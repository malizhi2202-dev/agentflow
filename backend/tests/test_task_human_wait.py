from datetime import timedelta
import json
import threading
import time
import unittest
from unittest.mock import patch

from sqlalchemy import event

from models.collab import InboxItem, WorkItem, WorkItemComment
from models.agent import Agent
from models.project import Project
from models.workspace import Workspace
from models.workspace import WorkspaceMember
from services import collab_service
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class TaskHumanWaitTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        collab_service._HUMAN_WAIT_SCAN_CURSOR = 0
        collab_service._HUMAN_ENV_SCAN_CURSOR = 0
        self.addCleanup(AuthHarness.tearDown, self)

    def _parked_task(self, *, body="⏳ 等待确认：请确认是否按此方案继续。",
                     replied=False, age=timedelta(minutes=11)):
        now = utcnow()
        workspace = self.db.query(Workspace).filter_by(id=1).one()
        workspace.created_by = "root"
        item = WorkItem(workspace_id=1, title="Human decision", creator_id="alice",
                        status="in_progress", triage_state="triaged")
        self.db.add(item)
        self.db.flush()
        marker = WorkItemComment(
            work_item_id=item.id, author_kind="agent", author_id="77",
            originator_id="alice", body=body, created_at=now - age,
        )
        self.db.add(marker)
        self.db.flush()
        if replied:
            self.db.add(WorkItemComment(
                work_item_id=item.id, author_kind="member", author_id="alice",
                originator_id="alice", body="继续", created_at=now - timedelta(minutes=1),
            ))
        self.db.commit()
        return item.id, marker.id, now

    def _environment_parked_task(self, bodies, *, latest_age=timedelta(minutes=11), replied=False):
        now = utcnow()
        workspace = self.db.query(Workspace).filter_by(id=1).one()
        workspace.created_by = "root"
        agent = Agent(
            owner_id="alice", owner_kind="personal", name=f"Environment waiter {len(bodies)}",
            runtime="codex", model_provider="openai", model_name="test-model",
            api_key_encrypted="test-only", status="standby", visibility="public",
        )
        self.db.add(agent)
        self.db.flush()
        item = WorkItem(workspace_id=1, title="Environment decision", creator_id="alice",
                        originator_id="root", status="blocked", triage_state="triaged")
        self.db.add(item)
        self.db.flush()
        comments = []
        for index, body in enumerate(bodies):
            age = latest_age + timedelta(minutes=(len(bodies) - index - 1) * 2)
            comment = WorkItemComment(
                work_item_id=item.id, author_kind="agent", author_id=str(agent.id),
                originator_id="root", body=body, created_at=now - age,
            )
            self.db.add(comment)
            comments.append(comment)
        self.db.flush()
        if replied:
            self.db.add(WorkItemComment(
                work_item_id=item.id, author_kind="member", author_id="alice",
                originator_id="alice", body="使用本地 MySQL 继续", 
                created_at=now - timedelta(minutes=1),
            ))
        self.db.commit()
        return item.id, agent.id, comments[-1].id, now

    def test_stale_human_wait_notifies_workspace_owner_once(self):
        task_id, marker_id, now = self._parked_task()
        sweep = getattr(collab_service, "sweep_unanswered_human_requests", lambda *_a, **_k: 0)

        self.assertEqual(1, sweep(self.db, now=now, grace=timedelta(minutes=10)))
        self.db.expire_all()
        notifications = self.db.query(InboxItem).filter_by(
            user_id="root", work_item_id=task_id, event_type="human_wait",
        ).all()
        self.assertEqual(1, len(notifications))
        self.assertEqual(1, notifications[0].action_required)
        system_notes = self.db.query(WorkItemComment).filter_by(
            work_item_id=task_id, author_kind="system",
        ).all()
        self.assertEqual(1, len(system_notes))
        self.assertIn(f"<!-- owner-asked:{marker_id} -->", system_notes[0].body)

        self.assertEqual(0, sweep(self.db, now=now + timedelta(minutes=1),
                                  grace=timedelta(minutes=10)))
        self.assertEqual(1, self.db.query(InboxItem).filter_by(
            user_id="root", work_item_id=task_id, event_type="human_wait",
        ).count())

    def test_member_reply_suppresses_wait_notification(self):
        task_id, _marker_id, now = self._parked_task(replied=True)
        sweep = getattr(collab_service, "sweep_unanswered_human_requests", lambda *_a, **_k: 0)

        self.assertEqual(0, sweep(self.db, now=now, grace=timedelta(minutes=10)))
        self.assertEqual(0, self.db.query(InboxItem).filter_by(
            work_item_id=task_id, event_type="human_wait",
        ).count())

    def test_non_wait_agent_comment_does_not_notify_owner(self):
        task_id, _marker_id, now = self._parked_task(body="⛔ 本轮执行失败，正在整理证据。")
        sweep = getattr(collab_service, "sweep_unanswered_human_requests", lambda *_a, **_k: 0)

        self.assertEqual(0, sweep(self.db, now=now, grace=timedelta(minutes=10)))
        self.assertEqual(0, self.db.query(InboxItem).filter_by(
            work_item_id=task_id, event_type="human_wait",
        ).count())

    def test_wait_routed_to_agent_or_team_does_not_notify_workspace_owner(self):
        bodies = (
            "⏳ 等待其他 Agent：请 [@Agent](mention://agent/77) 先给结论。",
            "⛔ 需要人工审批由团队处理：[@Team](mention://squad/4)",
        )
        now = utcnow()
        item_ids = []
        for body in bodies:
            item_id, _marker_id, _ = self._parked_task(body=body, age=timedelta(minutes=11))
            item_ids.append(item_id)
        sweep = getattr(collab_service, "sweep_unanswered_human_requests", lambda *_a, **_k: 0)

        self.assertEqual(0, sweep(self.db, now=now, grace=timedelta(minutes=10)))
        self.assertEqual(0, self.db.query(InboxItem).filter(
            InboxItem.work_item_id.in_(item_ids), InboxItem.event_type == "human_wait",
        ).count())

    def test_later_unrelated_agent_comment_does_not_clear_wait_marker(self):
        task_id, _marker_id, now = self._parked_task()
        self.db.add(WorkItemComment(
            work_item_id=task_id, author_kind="agent", author_id="77",
            originator_id="alice", body="我先整理其他部分。",
            created_at=now - timedelta(minutes=2),
        ))
        self.db.commit()
        sweep = getattr(collab_service, "sweep_unanswered_human_requests", lambda *_a, **_k: 0)

        self.assertEqual(1, sweep(self.db, now=now, grace=timedelta(minutes=10)))
        self.assertEqual(1, self.db.query(InboxItem).filter_by(
            user_id="root", work_item_id=task_id, event_type="human_wait",
        ).count())

    def test_batch_cursor_reaches_waits_after_already_notified_tasks(self):
        task_ids = [self._parked_task()[0], self._parked_task()[0]]
        now = utcnow()
        sweep = getattr(collab_service, "sweep_unanswered_human_requests", lambda *_a, **_k: 0)

        for _ in range(5):
            sweep(self.db, now=now, grace=timedelta(minutes=10), limit=1)

        self.assertEqual(2, self.db.query(InboxItem).filter(
            InboxItem.user_id == "root", InboxItem.work_item_id.in_(task_ids),
            InboxItem.event_type == "human_wait",
        ).count())

    def test_persisted_owner_marker_survives_worker_state_reset(self):
        task_id, _marker_id, now = self._parked_task()
        sweep = collab_service.sweep_unanswered_human_requests
        self.assertEqual(1, sweep(self.db, now=now, grace=timedelta(minutes=10)))

        # A restarted process begins its in-memory cursor at zero; durable DB
        # markers must still prevent a duplicate owner notification.
        collab_service._HUMAN_WAIT_SCAN_CURSOR = 0
        restarted_worker_db = self.Session()
        try:
            self.assertEqual(0, sweep(
                restarted_worker_db, now=now + timedelta(minutes=1),
                grace=timedelta(minutes=10),
            ))
        finally:
            restarted_worker_db.close()
        self.db.expire_all()
        self.assertEqual(1, self.db.query(InboxItem).filter_by(
            user_id="root", work_item_id=task_id, event_type="human_wait",
        ).count())

    def test_repeated_environment_parks_create_one_default_ruling_and_followup(self):
        bodies = [
            "⏳ 等待：测试环境的 MySQL datasource 尚未登记。",
            "⏳ 等待：仍缺可连接的 MySQL 测试环境和凭据。",
        ]
        task_id, agent_id, _latest_comment_id, now = self._environment_parked_task(bodies)
        sweep = getattr(collab_service, "sweep_environment_default_rulings", lambda *_a, **_k: 0)

        self.assertEqual(1, sweep(self.db, now=now, grace=timedelta(minutes=10)))
        self.db.expire_all()
        default_notes = self.db.query(WorkItemComment).filter(
            WorkItemComment.work_item_id == task_id,
            WorkItemComment.author_kind == "system",
            WorkItemComment.body.like("%<!-- default-ruling:env:%"),
        ).all()
        self.assertEqual(1, len(default_notes))
        self.assertIn("MySQL 验收不得拿 SQLite 代替", default_notes[0].body)
        run = self.db.query(collab_service.WorkItemRun).filter_by(
            work_item_id=task_id, agent_id=agent_id,
        ).one()
        self.assertEqual("queued", run.status)
        self.assertIn("默认裁决", collab_service.comment_trigger_context(self.db, run))

        collab_service._HUMAN_ENV_SCAN_CURSOR = 0
        restarted_db = self.Session()
        try:
            self.assertEqual(0, sweep(restarted_db, now=now + timedelta(minutes=1),
                                      grace=timedelta(minutes=10)))
        finally:
            restarted_db.close()
        self.assertEqual(1, self.db.query(WorkItemComment).filter(
            WorkItemComment.work_item_id == task_id,
            WorkItemComment.body.like("%<!-- default-ruling:env:%"),
        ).count())

    def test_environment_default_ruling_requires_two_unanswered_non_redline_parks(self):
        one_park = ["⏳ 等待：MySQL 测试环境 datasource 尚未登记。"]
        redline = [
            "⏳ 等待：测试 MySQL 环境和凭据缺失。",
            "⛔ 需要人工审批：生产 MySQL 凭据未授权，禁止连接线上数据库。",
        ]
        answered = [
            "⏳ 等待：本地 MySQL 测试凭据未配置。",
            "⏳ 等待：仍缺测试 MySQL 连接。",
        ]
        task_one, *_ = self._environment_parked_task(one_park)
        task_redline, *_ = self._environment_parked_task(redline)
        task_answered, *_ = self._environment_parked_task(answered, replied=True)
        sweep = getattr(collab_service, "sweep_environment_default_rulings", lambda *_a, **_k: 0)

        self.assertEqual(0, sweep(self.db, now=utcnow(), grace=timedelta(minutes=10)))
        self.assertEqual(0, self.db.query(WorkItemComment).filter(
            WorkItemComment.work_item_id.in_([task_one, task_redline, task_answered]),
            WorkItemComment.body.like("%<!-- default-ruling:env:%"),
        ).count())

    def test_workspace_creator_without_private_project_access_is_not_notified(self):
        task_id, marker_id, now = self._parked_task()
        workspace = self.db.query(Workspace).filter_by(id=1).one()
        workspace.created_by = "root"
        root_membership = self.db.query(WorkspaceMember).filter_by(
            workspace_id=1, user_id="root",
        ).one()
        root_membership.role = "member"
        project = Project(workspace_id=1, owner_id="alice", name="Alice private project")
        self.db.add(project)
        self.db.flush()
        self.db.query(WorkItem).filter_by(id=task_id).update(
            {WorkItem.project_id: project.id}, synchronize_session=False,
        )
        self.db.commit()

        sweep = getattr(collab_service, "sweep_unanswered_human_requests", lambda *_a, **_k: 0)
        self.assertEqual(0, sweep(self.db, now=now, grace=timedelta(minutes=10)))
        self.assertEqual(0, self.db.query(InboxItem).filter_by(
            user_id="root", work_item_id=task_id, event_type="human_wait",
        ).count())
        self.assertEqual(0, self.db.query(WorkItemComment).filter_by(
            work_item_id=task_id, author_kind="system",
        ).count())

    def test_two_sweepers_racing_send_only_one_owner_notification(self):
        task_id, _marker_id, now = self._parked_task()
        first_has_task_lock = threading.Event()
        second_waiting_for_lock = threading.Event()
        release_first = threading.Event()
        original_upsert = collab_service._upsert_inbox
        results = []
        failures = []

        def pause_first_worker(*args, **kwargs):
            if threading.current_thread().name == "human-wait-worker-a":
                first_has_task_lock.set()
                if not release_first.wait(timeout=5):
                    raise TimeoutError("test did not release the first worker")
            return original_upsert(*args, **kwargs)

        def observe_second_lock(connection, cursor, statement, parameters, context, executemany):
            if (threading.current_thread().name == "human-wait-worker-b"
                    and "FOR UPDATE" in statement.upper()
                    and ("WORK_ITEMS" in statement.upper() or "WORKSPACES" in statement.upper())):
                second_waiting_for_lock.set()

        def run_sweep(name):
            db = self.Session()
            try:
                results.append(collab_service.sweep_unanswered_human_requests(
                    db, now=now, grace=timedelta(minutes=10),
                ))
            except Exception as exc:  # surface thread failures in the test thread
                failures.append(exc)
            finally:
                db.close()

        event.listen(self.engine, "before_cursor_execute", observe_second_lock)
        first = threading.Thread(target=run_sweep, args=("a",), name="human-wait-worker-a")
        second = threading.Thread(target=run_sweep, args=("b",), name="human-wait-worker-b")
        try:
            with patch.object(collab_service, "_upsert_inbox", pause_first_worker):
                first.start()
                self.assertTrue(first_has_task_lock.wait(timeout=5))
                second.start()
                self.assertTrue(second_waiting_for_lock.wait(timeout=5))
                time.sleep(0.15)
                release_first.set()
                first.join(timeout=5)
                second.join(timeout=5)
        finally:
            release_first.set()
            event.remove(self.engine, "before_cursor_execute", observe_second_lock)
        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual([], failures)
        self.assertEqual([0, 1], sorted(results))
        self.db.expire_all()
        self.assertEqual(1, self.db.query(InboxItem).filter_by(
            user_id="root", work_item_id=task_id, event_type="human_wait",
        ).count())

    def test_reply_to_owner_notification_queues_the_waiting_agent(self):
        task_id, marker_id, now = self._parked_task()
        item = self.db.query(WorkItem).filter_by(id=task_id).one()
        waiting_agent = Agent(
            owner_id="alice", owner_kind="personal", name="Waiting agent",
            runtime="codex", model_provider="openai", model_name="test-model",
            api_key_encrypted="test-only", status="standby", visibility="public",
        )
        self.db.add(waiting_agent)
        self.db.flush()
        self.db.query(WorkItemComment).filter_by(id=marker_id).update(
            {WorkItemComment.author_id: str(waiting_agent.id)}, synchronize_session=False,
        )
        self.db.add(WorkItemComment(
            work_item_id=task_id, author_kind="agent", author_id=str(waiting_agent.id),
            originator_id="alice", body="我先处理另一个无关事项。",
            created_at=now - timedelta(minutes=2),
        ))
        owner_note = WorkItemComment(
            work_item_id=task_id, author_kind="system", author_id="system",
            originator_id="root", body=f"请回复以继续。<!-- owner-asked:{marker_id} -->",
            created_at=now,
        )
        self.db.add(owner_note)
        self.db.flush()
        item.status = "in_review"
        self.db.commit()
        with patch.object(collab_service, "execute_queued_task_run", lambda *_args: None):
            response = self.client("root").post(
                f"/api/tasks/{task_id}/comment",
                json={"body": "按建议继续", "parent_id": owner_note.id},
            )
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual([waiting_agent.id], [row["agent_id"] for row in response.json()["runs"]])
        self.db.expire_all()
        item = self.db.query(WorkItem).filter_by(id=task_id).one()
        self.assertEqual("in_progress", item.status)
        run = self.db.query(collab_service.WorkItemRun).filter_by(
            work_item_id=task_id, agent_id=waiting_agent.id,
        ).order_by(collab_service.WorkItemRun.id.desc()).first()
        self.assertEqual("queued", run.status)
        self.assertEqual([response.json()["comment"]["id"]],
                         json.loads(run.trigger_comment_ids_json))
        self.assertIn("按建议继续", collab_service.comment_trigger_context(self.db, run))


if __name__ == "__main__":
    unittest.main()
