import unittest

from models.agent import Agent
from models.agent_probe_latest import AgentProbeLatest
from models.scheduler_queue import SchedulerQueue
from tests._auth_harness import AuthHarness


class ControlPlaneIsolationTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.alice_agent = Agent(
            owner_id="alice", name="Alice private agent", runtime="dsh",
            model_provider="cli", model_name="alice-model", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
        )
        self.bob_agent = Agent(
            owner_id="bob", name="Bob private agent", runtime="codex",
            model_provider="cli", model_name="bob-model", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
        )
        self.db.add_all((self.alice_agent, self.bob_agent))
        self.db.flush()
        self.db.add_all((
            AgentProbeLatest(
                agent_id=self.alice_agent.id, probe_type="health", status="healthy",
                detail="alice harmless probe detail", consecutive_failures=0,
            ),
            AgentProbeLatest(
                agent_id=self.bob_agent.id, probe_type="health", status="error",
                detail="BOB_PRIVATE_PROBE_DETAIL", consecutive_failures=2,
            ),
            SchedulerQueue(
                task_id="BOB_PRIVATE_QUEUE_TASK", agent_id=self.bob_agent.id,
                kind="agent_task", priority=99, status="queued",
            ),
        ))
        self.db.commit()

    def test_probe_list_only_returns_the_callers_owned_agents(self):
        response = self.client("alice").get("/api/control-plane/probes")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["agent_id"] for row in response.json()], [self.alice_agent.id])
        self.assertNotIn("BOB_PRIVATE_PROBE_DETAIL", response.text)

    def test_global_queue_cluster_and_reconcile_are_admin_only(self):
        client = self.client("alice")

        responses = [
            client.get("/api/control-plane/queue"),
            client.get("/api/control-plane/cluster"),
            client.get("/api/control-plane/reconcile"),
        ]

        self.assertEqual([response.status_code for response in responses], [403, 403, 403])
        self.assertNotIn("BOB_PRIVATE_QUEUE_TASK", " ".join(r.text for r in responses))

    def test_agent_mutations_require_owner_or_admin(self):
        client = self.client("alice")
        endpoints = (
            "/restart", "/reschedule", "/pause",
        )

        denied = [client.post(
            f"/api/control-plane/agent/{self.bob_agent.id}{suffix}") for suffix in endpoints]
        allowed = client.post(f"/api/control-plane/agent/{self.alice_agent.id}/pause")

        self.assertEqual([response.status_code for response in denied], [404, 404, 404])
        self.assertEqual(allowed.status_code, 200, allowed.text)

    def test_admin_can_read_global_probes_and_queue(self):
        client = self.client("root")

        probes = client.get("/api/control-plane/probes")
        queue = client.get("/api/control-plane/queue")

        self.assertEqual(probes.status_code, 200, probes.text)
        self.assertIn("BOB_PRIVATE_PROBE_DETAIL", probes.text)
        self.assertEqual(queue.status_code, 200, queue.text)
        self.assertIn("BOB_PRIVATE_QUEUE_TASK", queue.text)


if __name__ == "__main__":
    unittest.main()
