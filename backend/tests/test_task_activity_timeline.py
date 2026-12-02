"""MySQL-backed API contract for the task activity feed."""
import datetime
import unittest

from models.agent import Agent
from models.collab import (
    WorkItemComment,
    WorkItemRun,
    WorkItemStatusEvent,
)
from models.execution_event import ExecutionEvent
from services.collab_service import create_item
from tests._auth_harness import AuthHarness


class TaskActivityTimelineTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.agent = Agent(owner_id="alice", name="timeline agent", status="standby",
                           model_provider="deepseek", model_name="deepseek-chat",
                           api_key_encrypted="x")
        self.db.add(self.agent)
        self.db.flush()
        self.task = create_item(self.db, creator="alice", title="timeline task")
        base = datetime.datetime(2026, 11, 17, 10, 0, 0)
        self.db.add(WorkItemStatusEvent(
            work_item_id=self.task.id, actor_id="alice", from_status="backlog",
            to_status="todo", created_at=base,
        ))
        self.db.add(WorkItemComment(
            work_item_id=self.task.id, author_kind="member", author_id="alice",
            originator_id="alice", body="开始处理", created_at=base + datetime.timedelta(seconds=1),
        ))
        self.db.add(WorkItemRun(
            work_item_id=self.task.id, run_id="timeline-run", agent_id=self.agent.id,
            status="failed", summary="执行失败", originator_id="alice",
            accountable_id="alice", created_at=base + datetime.timedelta(seconds=2),
            started_at=base + datetime.timedelta(seconds=3),
            finished_at=base + datetime.timedelta(seconds=4),
        ))
        self.db.add_all([
            ExecutionEvent(run_id="timeline-run", sequence=1, event_type="text",
                           payload_json='{"text":"输出一行"}',
                           created_at=base + datetime.timedelta(seconds=5)),
            # Internal workspace checkpoints are deliberately not user-facing log entries.
            ExecutionEvent(run_id="timeline-run", sequence=2, event_type="workspace_checkpoint",
                           payload_json='{"path":"private-checkpoint"}',
                           created_at=base + datetime.timedelta(seconds=6)),
        ])
        self.db.commit()

    def test_timeline_merges_persisted_sources_pages_stably_and_enforces_task_visibility(self):
        url = f"/api/tasks/{self.task.id}/timeline"
        first = self.alice.get(url, params={"limit": 2, "offset": 0})
        self.assertEqual(first.status_code, 200, first.text)
        payload = first.json()
        self.assertEqual(payload["total"], 4)
        self.assertEqual(payload["limit"], 2)
        self.assertEqual(payload["offset"], 0)
        self.assertTrue(payload["has_more"])
        self.assertEqual([entry["type"] for entry in payload["events"]], ["status", "comment"])
        self.assertEqual(payload["events"][0]["data"], {
            "from_status": "backlog", "to_status": "todo",
        })
        self.assertEqual(payload["events"][1]["data"]["body"], "开始处理")

        second = self.alice.get(url, params={"limit": 2, "offset": 2})
        self.assertEqual(second.status_code, 200, second.text)
        second_payload = second.json()
        self.assertEqual(second_payload["total"], 4)
        self.assertFalse(second_payload["has_more"])
        self.assertEqual([entry["type"] for entry in second_payload["events"]], ["run", "execution"])
        self.assertEqual(second_payload["events"][0]["data"]["status"], "failed")
        self.assertEqual(second_payload["events"][0]["occurred_at"],
                         "2026-11-17T10:00:04")
        self.assertEqual(second_payload["events"][1]["data"]["text"], "输出一行")
        self.assertNotIn("private-checkpoint", second.text)

        self.assertEqual(self.bob.get(url).status_code, 404)

    def test_equal_timestamps_are_stable_and_past_end_page_is_empty(self):
        base = datetime.datetime(2026, 11, 17, 10, 0, 7)
        self.db.add_all([
            ExecutionEvent(run_id="timeline-run", sequence=3, event_type="text",
                           payload_json='{"text":"并行输出 A"}', created_at=base),
            ExecutionEvent(run_id="timeline-run", sequence=4, event_type="text",
                           payload_json='{"text":"并行输出 B"}', created_at=base),
        ])
        self.db.commit()
        url = f"/api/tasks/{self.task.id}/timeline"
        first = self.alice.get(url, params={"limit": 100}).json()
        second = self.alice.get(url, params={"limit": 100}).json()
        tie_ids = [entry["id"] for entry in first["events"] if entry["occurred_at"] == base.isoformat()]
        repeated_tie_ids = [entry["id"] for entry in second["events"] if entry["occurred_at"] == base.isoformat()]
        self.assertEqual(tie_ids, repeated_tie_ids)
        self.assertEqual(len(tie_ids), 2)

        empty = self.alice.get(url, params={"limit": 2, "offset": first["total"] + 3}).json()
        self.assertEqual(empty["events"], [])
        self.assertFalse(empty["has_more"])

