import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from models.metrics import MetricRaw, SessionMetric
from models.project import Project
from models.workspace import Workspace, WorkspaceMember
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class MetricsOwnerIsolationTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        with open(self.users_file, encoding="utf-8") as f:
            data = json.load(f)
        for user in data["users"]:
            user["custom_permissions"] = ["project:read"]
        with open(self.users_file, "w", encoding="utf-8") as f:
            json.dump(data, f)

        alice_agent = Agent(
            owner_id="alice", name="Alice agent", runtime="dsh",
            model_provider="cli", model_name="", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
        )
        bob_agent = Agent(
            owner_id="bob", name="Bob agent", runtime="dsh",
            model_provider="cli", model_name="", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
            total_tokens_used=500,
        )
        self.db.add_all([alice_agent, bob_agent])
        self.db.flush()
        now = utcnow()
        self.db.add_all([
            SessionMetric(
                session_id="alice-session", entity_type="agent", entity_id=alice_agent.id,
                owner_id="alice", model_name="local", total_tokens=7,
                tool_name="Alice agent", timestamp=now,
            ),
            SessionMetric(
                session_id="bob-session", entity_type="agent", entity_id=bob_agent.id,
                owner_id="bob", model_name="local", total_tokens=100,
                tool_name="Bob agent", timestamp=now,
            ),
        ])
        self.db.add_all([
            MetricRaw(entity_type="tool", entity_id=0, owner_id="alice", model_name="local",
                      token_count=11, tool_hit_count=1, execution_time_ms=10, status="success", timestamp=now),
            MetricRaw(entity_type="tool", entity_id=0, owner_id="bob", model_name="local",
                      token_count=100, tool_hit_count=1, execution_time_ms=10, status="success", timestamp=now),
        ])
        self.alice_agent_id = alice_agent.id
        self.bob_agent_id = bob_agent.id
        self.db.commit()

    def test_live_metrics_only_include_the_authenticated_members_rows(self):
        response = self.client("alice").get("/api/metrics/live?minutes=60")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total_tokens"], 7)
        self.assertEqual(response.json()["total_sessions"], 1)
        self.assertEqual(response.json()["models"], [{"name": "local", "tokens": 7,
            "calls": 1, "total_ms": 0}])

        sessions = self.client("alice").get("/api/metrics/sessions?minutes=60")
        self.assertEqual(sessions.status_code, 200, sessions.text)
        self.assertEqual(sessions.json()["total"], 1)
        self.assertEqual({row["owner_id"] for row in sessions.json()["sessions"]}, {"alice"})

        ranking = self.client("alice").get("/api/metrics/rankings?dimension=agent&minutes=60")
        self.assertEqual(ranking.status_code, 200, ranking.text)
        self.assertEqual(sum(row["tokens"] for row in ranking.json()), 7)

        breakdown = self.client("alice").get("/api/metrics/entity-breakdown?minutes=60")
        self.assertEqual(breakdown.status_code, 200, breakdown.text)
        self.assertEqual(sum(row["tokens"] for row in breakdown.json()["agents"]), 7)

        entity_metrics = self.client("alice").get("/api/metrics/tool/0?minutes=60")
        self.assertEqual(entity_metrics.status_code, 200, entity_metrics.text)
        self.assertEqual(entity_metrics.json()["total_tokens"], 11)

    def test_private_foreign_agent_metrics_are_not_readable(self):
        response = self.client("alice").get(f"/api/metrics/agent/{self.bob_agent_id}")

        self.assertEqual(response.status_code, 404, response.text)

        sessions = self.client("alice").get(
            f"/api/metrics/sessions?entity_type=agent&entity_id={self.bob_agent_id}&minutes=60",
        )
        self.assertEqual(sessions.status_code, 404, sessions.text)

        detail = self.client("alice").get(
            f"/api/metrics/entity/agent/{self.bob_agent_id}/breakdown?minutes=60",
        )
        self.assertEqual(detail.status_code, 404, detail.text)

    def test_agent_breakdown_groups_by_agent_identity_including_no_tool(self):
        for tool, tokens in [("read", 3), ("", 5)]:
            self.db.add(SessionMetric(session_id="additional-" + tool,
                entity_type="agent", entity_id=self.alice_agent_id, owner_id="alice",
                model_name="local", total_tokens=tokens, tool_name=tool, timestamp=utcnow()))
        self.db.commit()
        response = self.client("alice").get("/api/metrics/entity-breakdown")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["agents"], [{"id": self.alice_agent_id,
            "name": "Alice agent", "tokens": 15, "calls": 3, "total_ms": 0}])

    def test_sessions_pagination_reports_filtered_total_and_stable_pages(self):
        for index in range(3):
            self.db.add(SessionMetric(session_id=f"page-{index}", entity_type="agent",
                entity_id=self.alice_agent_id, owner_id="alice", model_name="local",
                total_tokens=index, timestamp=utcnow()))
        self.db.commit()
        client = self.client("alice")
        first = client.get("/api/metrics/sessions?limit=2&offset=0").json()
        second = client.get("/api/metrics/sessions?limit=2&offset=2").json()
        self.assertEqual(first["total"], 4)
        self.assertEqual(second["total"], 4)
        self.assertEqual(len(second["sessions"]), 2)
        self.assertFalse({s["id"] for s in first["sessions"]} &
                         {s["id"] for s in second["sessions"]})
        self.assertEqual(client.get("/api/metrics/sessions?offset=-1").status_code, 422)

    def test_public_foreign_agent_does_not_expose_owner_usage_counters(self):
        agent = self.db.query(Agent).filter_by(id=self.bob_agent_id).one()
        agent.visibility = "public"
        self.db.commit()

        response = self.client("alice").get(f"/api/metrics/agent/{self.bob_agent_id}")

        self.assertEqual(response.status_code, 404, response.text)

    def test_project_metrics_are_scoped_to_the_selected_workspace(self):
        second = Workspace(name="Alice metrics workspace", slug="alice-metrics-workspace",
                           created_by="alice")
        self.db.add(second)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=second.id, user_id="alice", role="member"))
        project = Project(owner_id="alice", workspace_id=second.id,
                          name="Second workspace metrics", visibility="private")
        self.db.add(project)
        self.db.flush()
        self.db.add(MetricRaw(
            entity_type="project", entity_id=project.id, owner_id="alice", model_name="local",
            token_count=91, tool_hit_count=1, execution_time_ms=20, status="success",
        ))
        self.db.add(SessionMetric(
            session_id="alice-second-workspace-project-session", entity_type="project",
            entity_id=project.id, owner_id="alice", model_name="local", total_tokens=91,
            tool_name="Second workspace private project", timestamp=utcnow(),
        ))
        self.db.commit()

        client = self.client("alice")
        metric_url = f"/api/metrics/project/{project.id}"
        breakdown_url = f"/api/metrics/project/{project.id}/breakdown"
        self.assertEqual(client.get(metric_url).status_code, 404)
        self.assertEqual(client.get(breakdown_url).status_code, 404)
        default_ranking = client.get("/api/metrics/rankings?dimension=project")
        self.assertEqual(default_ranking.status_code, 200, default_ranking.text)
        self.assertNotIn(project.id, [row["id"] for row in default_ranking.json()])
        default_breakdown = client.get("/api/metrics/entity-breakdown")
        self.assertEqual(default_breakdown.status_code, 200, default_breakdown.text)
        self.assertNotIn("Second workspace private project",
                         str(default_breakdown.json()["projects"]))

        selected = {"X-Workspace-ID": str(second.id)}
        metric = client.get(metric_url, headers=selected)
        self.assertEqual(metric.status_code, 200, metric.text)
        self.assertEqual(metric.json()["total_tokens"], 91)
        breakdown = client.get(breakdown_url, headers=selected)
        self.assertEqual(breakdown.status_code, 200, breakdown.text)
        selected_ranking = client.get("/api/metrics/rankings?dimension=project", headers=selected)
        self.assertEqual(selected_ranking.status_code, 200, selected_ranking.text)
        self.assertIn(project.id, [row["id"] for row in selected_ranking.json()])
        selected_breakdown = client.get("/api/metrics/entity-breakdown", headers=selected)
        self.assertEqual(selected_breakdown.status_code, 200, selected_breakdown.text)
        self.assertIn("Second workspace metrics",
                      str(selected_breakdown.json()["projects"]))

    def test_global_metrics_remain_admin_only(self):
        response = self.client("alice").get("/api/metrics/global?minutes=60")

        self.assertEqual(response.status_code, 403, response.text)

    def test_admin_live_metrics_can_aggregate_all_members(self):
        response = self.client("root").get("/api/metrics/live?minutes=60")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total_tokens"], 107)
        self.assertEqual(response.json()["total_sessions"], 2)

        queue = self.client("root").get("/api/metrics/orchestration/queue/depth")
        self.assertEqual(queue.status_code, 200, queue.text)

    def test_global_host_and_queue_metrics_are_admin_only(self):
        client = self.client("alice")
        host = client.get("/api/metrics/host")
        queue = client.get("/api/metrics/orchestration/queue/depth")

        self.assertEqual(host.status_code, 403, host.text)
        self.assertEqual(queue.status_code, 403, queue.text)


if __name__ == "__main__":
    unittest.main()
