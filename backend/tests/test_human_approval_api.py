import unittest
from unittest.mock import patch

from fastapi import HTTPException
from models.agent import Agent
from models.collab import WorkItem, WorkItemRun
from models.human_approval import HumanApproval
from models.declarative import ChangeLog
from routes.human_approval_api import _approval_task_id
from tests._auth_harness import AuthHarness


class HumanApprovalApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.public_agent = Agent(
            owner_id="alice", name="Alice public agent", visibility="public",
            runtime="codex", model_provider="openai", model_name="gpt-4o",
            api_key_encrypted="",
        )
        self.other_agent = Agent(
            owner_id="bob", name="Bob private agent", visibility="private",
            runtime="codex", model_provider="openai", model_name="gpt-4o",
            api_key_encrypted="",
        )
        self.db.add_all([self.public_agent, self.other_agent])
        self.db.commit()
        self.db.refresh(self.public_agent)
        self.db.refresh(self.other_agent)

    def _task(self, *, creator="bob", agent_id=None):
        task = WorkItem(
            title="Approval task", creator_id=creator, status="in_progress",
            assignee_kind="agent" if agent_id is not None else None,
            assignee_id=str(agent_id) if agent_id is not None else None,
        )
        self.db.add(task)
        self.db.flush()
        if agent_id is not None:
            self.db.add(WorkItemRun(
                work_item_id=task.id, run_id=f"approval-run-{task.id}",
                agent_id=agent_id, status="running",
            ))
        self.db.commit()
        self.db.refresh(task)
        return task

    def test_public_agent_request_belongs_to_invoking_user_and_matching_task_run(self):
        task = self._task(agent_id=self.public_agent.id)

        response = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request",
            json={"task_id": task.id, "form_data": {"action": "publish"}},
        )

        self.assertEqual(response.status_code, 200, response.text)
        approval = response.json()["approval"]
        self.assertEqual(approval["agent_id"], self.public_agent.id)
        self.assertEqual(approval["owner_id"], "bob")
        self.assertEqual(approval["task_id"], str(task.id))
        self.assertEqual(approval["form_data"], {"action": "publish"})
        stored = self.db.query(HumanApproval).filter_by(id=approval["id"]).one()
        self.assertEqual(stored.owner_id, "bob")
        self.assertEqual(stored.agent_id, self.public_agent.id)

    def test_private_agent_owner_can_create_approval(self):
        response = self.client("bob").post(
            f"/api/agents/{self.other_agent.id}/approval-request", json={"form_data": {"action": "review"}},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["approval"]["owner_id"], "bob")

    def test_approval_changes_reach_only_the_owner_watch_stream(self):
        created = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request",
            json={"form_data": {"action": "review"}},
        )
        self.assertEqual(created.status_code, 200, created.text)
        approval_id = created.json()["approval"]["id"]
        first = self.db.query(ChangeLog).filter_by(resource_type="approval", resource_id=str(approval_id)).one()
        with patch("routes.watch_api.SessionLocal", self.Session):
            owner_stream = self.client("bob").get(f"/api/watch?since={first.id - 1}&max_polls=0")
            other_stream = self.client("alice").get(f"/api/watch?since={first.id - 1}&max_polls=0")
        self.assertIn("event: approval:updated", owner_stream.text)
        self.assertNotIn("event: approval:updated", other_stream.text)

        responded = self.client("bob").post(
            f"/api/approvals/{approval_id}/respond", json={"status": "approved"},
        )
        self.assertEqual(responded.status_code, 200, responded.text)
        with patch("routes.watch_api.SessionLocal", self.Session):
            after_response = self.client("bob").get(f"/api/watch?since={first.id}&max_polls=0")
        self.assertIn("event: approval:updated", after_response.text)

    def test_admin_can_create_approval_for_private_agent_without_becoming_agent_owner(self):
        response = self.client("root").post(
            f"/api/agents/{self.other_agent.id}/approval-request", json={"form_data": {"action": "review"}},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["approval"]["owner_id"], "root")

    def test_unknown_agent_cannot_create_approval(self):
        response = self.client("bob").post(
            "/api/agents/999999/approval-request", json={"form_data": {"action": "publish"}},
        )

        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.db.query(HumanApproval).count(), 0)

    def test_private_foreign_agent_cannot_create_approval(self):
        self.public_agent.visibility = "private"
        self.db.commit()

        response = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request", json={},
        )

        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.db.query(HumanApproval).count(), 0)

    def test_inaccessible_task_cannot_be_attached_to_approval(self):
        task = self._task(creator="alice", agent_id=self.public_agent.id)

        response = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request", json={"task_id": task.id},
        )

        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.db.query(HumanApproval).count(), 0)

    def test_task_run_for_another_agent_cannot_be_attached(self):
        task = self._task(agent_id=self.other_agent.id)

        response = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request", json={"task_id": task.id},
        )

        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.db.query(HumanApproval).count(), 0)

    def test_task_without_matching_agent_run_cannot_be_attached(self):
        task = self._task()

        response = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request", json={"task_id": task.id},
        )

        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.db.query(HumanApproval).count(), 0)

    def test_malformed_task_id_is_rejected(self):
        response = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request", json={"task_id": "not-a-task"},
        )

        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(self.db.query(HumanApproval).count(), 0)

    def test_numeric_string_task_id_is_accepted_and_empty_optional_id_is_omitted(self):
        task = self._task(agent_id=self.public_agent.id)
        string_id = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request", json={"task_id": str(task.id)},
        )
        self.assertEqual(string_id.status_code, 200, string_id.text)
        self.assertEqual(string_id.json()["approval"]["task_id"], str(task.id))

        for optional_id in (None, ""):
            with self.subTest(task_id=optional_id):
                response = self.client("bob").post(
                    f"/api/agents/{self.public_agent.id}/approval-request", json={"task_id": optional_id},
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertIsNone(response.json()["approval"]["task_id"])

    def test_approval_list_and_response_are_limited_to_requesting_user(self):
        created = self.client("bob").post(
            f"/api/agents/{self.public_agent.id}/approval-request", json={"form_data": {"action": "publish"}},
        )
        self.assertEqual(created.status_code, 200, created.text)
        approval_id = created.json()["approval"]["id"]

        hidden = self.client("alice").get("/api/approvals")
        self.assertEqual(hidden.status_code, 200, hidden.text)
        self.assertEqual(hidden.json()["total"], 0)
        self.assertEqual(hidden.json()["approvals"], [])
        denied_response = self.client("alice").post(
            f"/api/approvals/{approval_id}/respond", json={"status": "approved"},
        )
        self.assertEqual(denied_response.status_code, 404, denied_response.text)
        self.assertEqual(self.client("bob").get("/api/approvals").json()["total"], 1)

    def test_approval_list_filters_status_and_returns_server_pagination(self):
        for status in ("pending", "approved", "rejected", "approved", "pending"):
            self.db.add(HumanApproval(
                agent_id=self.public_agent.id, owner_id="bob", workspace_id=1,
                status=status, form_data={"action": status},
            ))
        self.db.commit()

        first = self.client("bob").get("/api/approvals?status=approved&limit=1&offset=0")
        second = self.client("bob").get("/api/approvals?status=approved&limit=1&offset=1")

        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["total"], 2)
        self.assertEqual(first.json()["limit"], 1)
        self.assertEqual(first.json()["offset"], 0)
        self.assertEqual(len(first.json()["approvals"]), 1)
        self.assertEqual(second.json()["total"], 2)
        self.assertEqual(second.json()["offset"], 1)
        self.assertEqual(len(second.json()["approvals"]), 1)
        self.assertNotEqual(first.json()["approvals"][0]["id"], second.json()["approvals"][0]["id"])

        all_statuses = self.client("bob").get("/api/approvals?status=all&limit=3&offset=0")
        self.assertEqual(all_statuses.json()["total"], 5)
        self.assertEqual(len(all_statuses.json()["approvals"]), 3)
        self.assertEqual({row["status"] for row in all_statuses.json()["approvals"]},
                         {"pending", "approved", "rejected"})
        matching = self.client("bob").get(
            f"/api/approvals?status=all&q={self.public_agent.id}&limit=20&offset=0",
        )
        self.assertEqual(matching.json()["total"], 5)

    def test_approval_list_rejects_unknown_status_and_caps_pagination(self):
        invalid = self.client("bob").get("/api/approvals?status=consumed")
        oversized = self.client("bob").get("/api/approvals?limit=101")

        self.assertEqual(invalid.status_code, 422, invalid.text)
        self.assertEqual(oversized.status_code, 422, oversized.text)


class ApprovalTaskIdValidationTests(unittest.TestCase):
    def test_task_id_with_excessive_digits_returns_bad_request(self):
        with self.assertRaises(HTTPException) as raised:
            _approval_task_id(None, {}, 1, "9" * 5000)

        self.assertEqual(raised.exception.status_code, 400)

    def test_boolean_and_nonpositive_task_ids_return_bad_request(self):
        for value in (True, 0, -1, "0", "-1"):
            with self.subTest(value=value):
                with self.assertRaises(HTTPException) as raised:
                    _approval_task_id(None, {}, 1, value)
                self.assertEqual(raised.exception.status_code, 400)

    def test_task_id_outside_signed_integer_range_returns_bad_request(self):
        with self.assertRaises(HTTPException) as raised:
            _approval_task_id(None, {}, 1, "2147483648")

        self.assertEqual(raised.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
