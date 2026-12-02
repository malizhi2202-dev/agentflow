"""Production CLI assignment logic against authenticated FastAPI + disposable MySQL."""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import unittest
from urllib.error import HTTPError
from urllib.parse import urlsplit
from unittest.mock import patch

from models.agent import Agent
from models.collab import WorkItemRun
from tests._auth_harness import AuthHarness


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("agentflow_cli_mysql_test", ROOT / "scripts" / "agentflow_cli.py")
CLI = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(CLI)


class _Response(io.BytesIO):
    def __init__(self, status: int, body: bytes):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


class IssueAssignCliMySQLTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        from models.workspace import Workspace

        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        self.workspace_id = workspace.id
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.http_errors = []
        self.agent = Agent(owner_id="alice", workspace_id=workspace.id, name="CLI Agent",
                           model_provider="openai", model_name="test",
                           api_key_encrypted="x", status="standby")
        self.db.add(self.agent)
        self.db.commit()
        self.db.refresh(self.agent)

    def _create_accepted_task(self, title: str) -> dict:
        response = self.alice.post("/api/tasks", json={
            "title": title, "status": "todo", "triage_state": "triaged",
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["task"]

    def _bridge_cli_http(self, request, *, timeout=15):
        parsed = urlsplit(request.full_url)
        target = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        payload = json.loads(request.data.decode("utf-8")) if request.data else None
        response = self.alice.request(
            request.get_method(), target, json=payload,
            headers={"X-Workspace-ID": str(self.workspace_id)},
        )
        if response.status_code >= 400:
            error = HTTPError(request.full_url, response.status_code, "API error",
                              response.headers, io.BytesIO(response.content))
            self.http_errors.append(error)
            raise error
        return _Response(response.status_code, response.content)

    def test_cli_no_start_persists_assignment_without_run_and_default_queues_once(self):
        parked = self._create_accepted_task("CLI 暂不启动")
        queued = self._create_accepted_task("CLI 自动派发")

        with patch.object(CLI, "urlopen", side_effect=self._bridge_cli_http), \
                patch("services.collab_service.execute_queued_task_run") as execute:
            parked_result = json.loads(CLI.issue_assign(
                parked["id"], base_url="http://agentflow.test", token="test-pat",
                workspace_id=self.workspace_id, to=None, to_id=str(self.agent.id),
                unassign=False, no_start=True, expected_revision=parked["revision"], output="json",
            ))
            unassigned_result = json.loads(CLI.issue_assign(
                parked["id"], base_url="http://agentflow.test", token="test-pat",
                workspace_id=self.workspace_id, to=None, to_id=None,
                unassign=True, no_start=False,
                expected_revision=parked_result["task"]["revision"], output="json",
            ))
            queued_result = json.loads(CLI.issue_assign(
                queued["id"], base_url="http://agentflow.test", token="test-pat",
                workspace_id=self.workspace_id, to="CLI Agent", to_id=None,
                unassign=False, no_start=False, expected_revision=queued["revision"], output="json",
            ))

        self.assertEqual(parked_result["task"]["assignee_id"], str(self.agent.id))
        self.assertNotIn("run", parked_result)
        self.assertIsNone(unassigned_result["task"]["assignee_kind"])
        self.assertIsNone(unassigned_result["task"]["assignee_id"])
        self.assertEqual(queued_result["task"]["assignee_id"], str(self.agent.id))
        self.assertEqual(queued_result["run"]["status"], "queued")
        self.assertEqual(queued_result["run"]["agent_id"], self.agent.id)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=parked["id"]).count(), 0)
        stored_runs = self.db.query(WorkItemRun).filter_by(work_item_id=queued["id"]).all()
        self.assertEqual([(row.status, row.agent_id) for row in stored_runs], [("queued", self.agent.id)])
        self.assertEqual(execute.call_count, 1)

    def test_cli_stale_revision_rejects_assignment_without_side_effects(self):
        task = self._create_accepted_task("CLI stale assignment")
        updated = self.alice.put(f"/api/tasks/{task['id']}", json={
            "title": "newer title", "expected_revision": task["revision"],
        })
        self.assertEqual(updated.status_code, 200, updated.text)

        with patch.object(CLI, "urlopen", side_effect=self._bridge_cli_http):
            with self.assertRaisesRegex(ValueError, "HTTP 409"):
                CLI.issue_assign(
                    task["id"], base_url="http://agentflow.test", token="test-pat",
                    workspace_id=self.workspace_id, to=None, to_id=str(self.agent.id),
                    unassign=False, no_start=False, expected_revision=task["revision"], output="json",
                )
        self.assertTrue(self.http_errors[-1].fp.closed)

        current = self.alice.get(f"/api/tasks/{task['id']}").json()["task"]
        self.assertEqual(current["title"], "newer title")
        self.assertEqual(current["revision"], task["revision"] + 1)
        self.assertIsNone(current["assignee_id"])
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task["id"]).count(), 0)

    def test_cli_cannot_assign_task_outside_callers_visibility(self):
        task_response = self.bob.post("/api/tasks", json={
            "title": "Bob private task", "status": "todo", "triage_state": "triaged",
        })
        self.assertEqual(task_response.status_code, 200, task_response.text)
        task = task_response.json()["task"]

        with patch.object(CLI, "urlopen", side_effect=self._bridge_cli_http):
            with self.assertRaisesRegex(ValueError, "HTTP (403|404)"):
                CLI.issue_assign(
                    task["id"], base_url="http://agentflow.test", token="test-pat",
                    workspace_id=self.workspace_id, to=None, to_id=str(self.agent.id),
                    unassign=False, no_start=False, expected_revision=task["revision"], output="json",
                )

        hidden_to_owner = self.bob.get(f"/api/tasks/{task['id']}").json()["task"]
        self.assertIsNone(hidden_to_owner["assignee_id"])
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task["id"]).count(), 0)

    def test_cli_team_assignment_queues_one_leader_child_and_run(self):
        created = self.alice.post("/api/teams", json={
            "slug": "cli-team", "name": "CLI Team",
        })
        self.assertEqual(created.status_code, 200, created.text)
        self.agent.status = "active"
        self.db.commit()
        configured = self.alice.put("/api/teams/cli-team/execution", json={
            "leader_agent_id": self.agent.id, "instructions": "派发团队任务",
        })
        self.assertEqual(configured.status_code, 200, configured.text)
        task = self._create_accepted_task("CLI Team assignment")

        with patch.object(CLI, "urlopen", side_effect=self._bridge_cli_http), \
                patch("services.collab_service.execute_queued_task_run") as execute:
            result = json.loads(CLI.issue_assign(
                task["id"], base_url="http://agentflow.test", token="test-pat",
                workspace_id=self.workspace_id, to="CLI Team", to_id=None,
                unassign=False, no_start=False, expected_revision=task["revision"], output="json",
            ))

        self.assertEqual(result["task"]["assignee_kind"], "team")
        self.assertEqual(result["task"]["assignee_id"], str(created.json()["team"]["id"]))
        leader_task_id = result["leader_task"]["id"]
        self.assertEqual(result["run"]["status"], "queued")
        self.assertEqual(result["run"]["agent_id"], self.agent.id)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(
            work_item_id=leader_task_id, agent_id=self.agent.id, status="queued",
        ).count(), 1)
        self.assertEqual(execute.call_count, 1)


if __name__ == "__main__":
    unittest.main()
