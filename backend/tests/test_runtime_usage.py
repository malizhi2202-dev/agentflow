"""Runtime usage is derived from exact accepted remote run reports."""
import datetime
import unittest
from unittest.mock import patch

from models.collab import WorkItemRun
from models.runtime_registry import RuntimeRegistry
from tests._auth_harness import AuthHarness


class RuntimeUsageTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        import routes.runtimes_api as runtimes_api
        self.route_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        self.route_patch.start()
        self.now_patch = patch("services.runtime_usage.utcnow", return_value=datetime.datetime(
            2026, 11, 28, 12, 0))
        self.now_patch.start()

    def tearDown(self):  # noqa: N802
        self.now_patch.stop()
        self.route_patch.stop()
        super().tearDown()

    def test_daily_agent_hourly_cost_split_timezone_and_acl(self):
        first = RuntimeRegistry(machine_id="usage-machine", cli="codex", owner_id="alice",
                                visibility="private")
        second = RuntimeRegistry(machine_id="usage-machine", cli="dsh", owner_id="alice")
        self.db.add_all((first, second))
        self.db.flush()
        self.db.add_all((
            WorkItemRun(work_item_id=1, run_id="usage-a", agent_id=10, status="succeeded",
                        runtime_registry_id=first.id, finished_at=datetime.datetime(2026, 11, 28, 0, 30),
                        usage_provider="OpenAI", usage_model="o3", usage_input_tokens=100,
                        usage_output_tokens=20, usage_cache_read_tokens=30,
                        usage_cache_write_tokens=0, usage_cost_usd_ticks=None),
            WorkItemRun(work_item_id=2, run_id="usage-b", agent_id=10, status="failed",
                        runtime_registry_id=first.id, finished_at=datetime.datetime(2026, 11, 27, 16, 30),
                        usage_provider="openai", usage_model="o3", usage_input_tokens=50,
                        usage_output_tokens=10, usage_cache_read_tokens=0,
                        usage_cache_write_tokens=0, usage_cost_usd_ticks=250),
            WorkItemRun(work_item_id=3, run_id="usage-c", agent_id=11, status="succeeded",
                        runtime_registry_id=first.id, finished_at=datetime.datetime(2026, 11, 27, 15, 30),
                        usage_provider="openai", usage_model="o3", usage_input_tokens=7,
                        usage_output_tokens=3, usage_cache_read_tokens=0,
                        usage_cache_write_tokens=0),
            WorkItemRun(work_item_id=4, run_id="usage-other-runtime", agent_id=10, status="succeeded",
                        runtime_registry_id=second.id, finished_at=datetime.datetime(2026, 11, 28, 1),
                        usage_provider="openai", usage_model="o3", usage_input_tokens=999,
                        usage_output_tokens=999),
            WorkItemRun(work_item_id=5, run_id="usage-unreported", agent_id=10, status="succeeded",
                        runtime_registry_id=first.id, finished_at=datetime.datetime(2026, 11, 28, 2)),
        ))
        self.db.commit()
        alice = self.client("alice")
        bob = self.client("bob")
        self.assertEqual(bob.get(f"/api/runtimes/{first.id}/usage").status_code, 404)
        self.assertEqual(alice.get("/api/runtimes/999999/usage/by-agent").status_code, 404)
        daily = alice.get(f"/api/runtimes/{first.id}/usage?days=1&tz=Asia/Shanghai")
        self.assertEqual(daily.status_code, 200, daily.text)
        rows = daily.json()
        self.assertEqual([row["date"] for row in rows], ["2026-11-28", "2026-11-27"])
        self.assertEqual(rows[0]["input_tokens"], 150)
        self.assertEqual(rows[0]["output_tokens"], 30)
        self.assertEqual(rows[0]["cost_usd_ticks"], 250)
        self.assertEqual(rows[0]["uncosted_input_tokens"], 100)
        self.assertEqual(rows[0]["provider"], "openai")
        by_agent = alice.get(f"/api/runtimes/{first.id}/usage/by-agent?days=1&tz=Asia/Shanghai")
        self.assertEqual(by_agent.status_code, 200, by_agent.text)
        self.assertEqual([(row["agent_id"], row["task_count"]) for row in by_agent.json()],
                         [("10", 2), ("11", 1)])
        hourly = alice.get(f"/api/runtimes/{first.id}/usage/by-hour?days=1&tz=Asia/Shanghai")
        self.assertEqual([(row["hour"], row["input_tokens"]) for row in hourly.json()],
                         [(0, 50), (8, 100), (23, 7)])
        self.db.add(WorkItemRun(work_item_id=6, run_id="usage-bob-owned", agent_id=12,
                                originator_id="bob", status="succeeded",
                                runtime_registry_id=first.id,
                                finished_at=datetime.datetime(2026, 11, 28, 2),
                                usage_provider="openai", usage_model="o3",
                                usage_input_tokens=5, usage_output_tokens=1))
        first.visibility = "public"
        self.db.commit()
        public = bob.get(f"/api/runtimes/{first.id}/usage")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(len(public.json()), 1)
        self.assertEqual(public.json()[0]["input_tokens"], 5)

    def test_empty_and_invalid_window_falls_back(self):
        runtime = RuntimeRegistry(machine_id="empty-usage", cli="codex", owner_id="alice")
        self.db.add(runtime)
        self.db.commit()
        alice = self.client("alice")
        for suffix in ("usage", "usage/by-agent", "usage/by-hour"):
            self.assertEqual(alice.get(f"/api/runtimes/{runtime.id}/{suffix}?days=bad&tz=Bad/Zone").json(), [])
