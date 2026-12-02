"""Runtime daemon dispatches RT-05 work against its own local filesystem."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("rt05_daemon", ROOT / "scripts" / "runtime-daemon.py")
daemon = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(daemon)


class RuntimeLocalSkillDaemonTests(unittest.TestCase):
    def test_discovery_and_import_are_reported_for_each_claimed_runtime_request(self):
        calls = []
        requests = [
            {"id": "scan-1", "kind": "discover"},
            {"id": "import-1", "kind": "import", "skill_key": "codex:provider:review"},
        ]

        def request(_api, _executor_id, _token, endpoint, *, method="GET", body=None):
            calls.append((endpoint, method, body))
            if endpoint == "/api/executor/runtimes":
                return {"runtimes": [
                    {"id": 8, "cli": "codex", "status": "online"},
                    {"id": 9, "cli": "codex", "status": "online"},
                    {"id": 10, "cli": "dsh", "status": "offline"},
                ]}
            if endpoint.endswith("/claim"):
                return {"request": requests.pop(0)}
            return {"status": "ok"}

        with patch.object(daemon, "_executor_model_request", side_effect=request), \
             patch.object(daemon.runtime_local_skills, "list_local_skills",
                          return_value=([{"key": "codex:provider:review", "name": "Review"}], True)) as listing, \
             patch.object(daemon.runtime_local_skills, "load_local_skill_bundle",
                          return_value=({"name": "Review", "content_md": "# Review",
                                         "files": [{"path": "SKILL.md", "content": "# Review"}]}, True)) as loading:
            self.assertTrue(daemon.execute_local_skill_requests("http://agentflow", "executor", "token"))

        self.assertEqual(listing.call_count, 1)
        loading.assert_called_once_with("codex", "codex:provider:review")
        reports = [(endpoint, body) for endpoint, method, body in calls
                   if method == "POST" and endpoint.endswith("/result")]
        self.assertEqual([endpoint.rsplit("/", 2)[-2] for endpoint, _ in reports], ["scan-1", "import-1"])
        self.assertEqual(reports[0][1]["skills"][0]["key"], "codex:provider:review")
        self.assertEqual(reports[1][1]["skill"]["name"], "Review")

    def test_filesystem_failure_is_reported_as_failed_not_crashing_daemon(self):
        calls = []

        def request(_api, _executor_id, _token, endpoint, *, method="GET", body=None):
            calls.append((endpoint, body))
            if endpoint == "/api/executor/runtimes":
                return {"runtimes": [{"id": 8, "cli": "codex", "status": "online"}]}
            if endpoint.endswith("/claim"):
                return {"request": {"id": "import-1", "kind": "import", "skill_key": "codex:provider:gone"}}
            return {"status": "ok"}

        with patch.object(daemon, "_executor_model_request", side_effect=request), \
             patch.object(daemon.runtime_local_skills, "load_local_skill_bundle",
                          side_effect=ValueError("missing skill")):
            self.assertTrue(daemon.execute_local_skill_requests("http://agentflow", "executor", "token"))
        result = next(body for endpoint, body in calls if endpoint.endswith("/result"))
        self.assertEqual(result["status"], "failed")
        self.assertIn("ValueError", result["error"])


if __name__ == "__main__":
    unittest.main()
