"""Per-machine executor credentials are distinct from public CLI discovery."""
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from unittest.mock import patch

from models.runtime_registry import RuntimeRegistry
from tests._auth_harness import AuthHarness


class TestRuntimeExecutorIdentity(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        import routes.runtimes_api as runtimes_api
        import config
        import routes.daemon_api as daemon_api
        self._runtime_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        self._runtime_patch.start()
        self._daemon_patches = [
            patch.object(daemon_api, "SessionLocal", self.Session),
            patch.object(config, "AF_DAEMON_TOKEN", "legacy-global-token"),
            patch.object(config, "AF_DAEMON_OWNER", "alice"),
        ]
        for item in self._daemon_patches:
            item.start()

    def tearDown(self):  # noqa: N802
        for item in reversed(self._daemon_patches):
            item.stop()
        self._runtime_patch.stop()
        super().tearDown()

    def register(self, client=None):
        return (client or self.client("alice")).post(
            "/api/runtimes/executors", json={"name": "工作站 A"})

    def report(self, executor, token, *, cli="dsh", machine_id="spoofed-machine"):
        return self.client("alice").post(
            "/api/executor/report",
            headers={"X-Executor-ID": executor["id"], "X-Executor-Token": token},
            json={"machine": {"id": machine_id, "name": "伪造机器"}, "runtimes": [{
                "cli": cli, "protocol_family": "stdio", "version": "test",
                "capabilities": ["task_execute"],
            }]},
        )

    def test_executor_secret_is_returned_once_and_only_digest_is_stored(self):
        response = self.register()
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.headers.get("cache-control"), "no-store")
        body = response.json()
        self.assertTrue(body["token"])
        self.assertEqual(body["executor"]["name"], "工作站 A")
        from models.runtime_executor import RuntimeExecutor
        saved = self.db.get(RuntimeExecutor, body["executor"]["id"])
        self.assertEqual(saved.token_digest, hashlib.sha256(body["token"].encode()).hexdigest())
        listed = self.client("alice").get("/api/runtimes/executors").json()["executors"][0]
        self.assertNotIn("token", listed)
        self.assertNotIn("token_digest", listed)
        self.assertNotIn(body["token"], str(listed))

    def test_executor_changes_refresh_owner_only_and_revoke_refreshes_registry(self):
        from services import declarative

        body = self.register().json()
        executor_id = body["executor"]["id"]
        self.assertEqual(self.report(body["executor"], body["token"]).status_code, 200)
        runtime_id = self.db.query(RuntimeRegistry).one().id
        self.assertEqual(self.client("alice").post(
            f"/api/runtimes/executors/{executor_id}/rotate").status_code, 200)
        self.assertEqual(self.client("alice").delete(
            f"/api/runtimes/executors/{executor_id}").status_code, 200)

        owner_events = declarative.list_visible_changes(
            self.db, {"id": "alice", "role": "member"})[0]
        executor_events = [event for event in owner_events
                           if event["resource_type"] == "executor"]
        self.assertEqual([event["action"] for event in executor_events],
                         ["create", "rotate", "revoke"])
        self.assertTrue(all(event["payload"] == {"id": executor_id}
                            for event in executor_events))
        self.assertTrue(any(event["resource_type"] == "runtime"
                            and event["resource_id"] == str(runtime_id)
                            for event in owner_events))
        self.assertTrue(all(declarative.can_view_change(
            self.db, event, {"id": "alice", "role": "member"})
                            for event in executor_events))
        self.assertFalse(any(event["resource_type"] == "executor" for event in
                             declarative.list_visible_changes(
                                 self.db, {"id": "bob", "role": "member"})[0]))
        from routes import watch_api
        with patch.object(watch_api, "SessionLocal", self.Session):
            owner_stream = self.client("alice").get("/api/watch?since=0&max_polls=0")
            other_stream = self.client("bob").get("/api/watch?since=0&max_polls=0")
        self.assertEqual(owner_stream.status_code, 200, owner_stream.text)
        self.assertIn("event: runtime:updated", owner_stream.text)
        self.assertIn(executor_id, owner_stream.text)
        self.assertEqual(other_stream.status_code, 200, other_stream.text)
        self.assertNotIn(executor_id, other_stream.text)

    def test_executor_report_uses_credential_identity_not_payload_machine_id(self):
        body = self.register().json()
        response = self.report(body["executor"], body["token"])
        self.assertEqual(response.status_code, 200, response.text)
        row = self.db.query(RuntimeRegistry).one()
        self.assertEqual(row.machine_id, body["executor"]["machine_id"])
        self.assertNotEqual(row.machine_id, "spoofed-machine")
        self.assertEqual(row.executor_id, body["executor"]["id"])
        self.assertEqual(row.owner_id, "alice")
        runtime = self.client("alice").get("/api/runtimes").json()["runtimes"][0]
        # The client-supplied capability list cannot claim server task support.
        self.assertFalse(runtime["task_execution_ready"])

    def test_shared_legacy_report_is_not_executable(self):
        body = self.register().json()
        self.assertEqual(self.report(body["executor"], body["token"]).status_code, 200)
        # A legacy registry row created by /api/daemon/report has no executor identity.
        response = self.client("alice").post("/api/daemon/report", headers={
            "X-Daemon-Token": "legacy-global-token",
        }, json={"machine": {"id": "legacy", "name": "legacy"},
                "runtimes": [{"cli": "codex", "protocol_family": "exec"}]})
        self.assertEqual(response.status_code, 200, response.text)
        legacy = self.db.query(RuntimeRegistry).filter_by(machine_id="legacy").one()
        self.assertIsNone(legacy.executor_id)
        from models.runtime_executor import RuntimeExecutor
        self.assertEqual(self.db.query(RuntimeExecutor).count(), 1)

    def test_rotate_revokes_old_token_and_revoke_disables_report(self):
        body = self.register().json()
        old_token = body["token"]
        rotated = self.client("alice").post(
            f"/api/runtimes/executors/{body['executor']['id']}/rotate")
        self.assertEqual(rotated.status_code, 200, rotated.text)
        self.assertEqual(rotated.headers.get("cache-control"), "no-store")
        new_token = rotated.json()["token"]
        self.assertNotEqual(new_token, old_token)
        self.assertEqual(self.report(body["executor"], old_token).status_code, 401)
        self.assertEqual(self.report(body["executor"], new_token).status_code, 200)
        revoked = self.client("alice").delete(f"/api/runtimes/executors/{body['executor']['id']}")
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.assertEqual(self.report(body["executor"], new_token).status_code, 401)
        runtime = self.client("alice").get("/api/runtimes").json()["runtimes"][0]
        self.assertEqual(runtime["status"], "offline")
        self.assertFalse(runtime["task_execution_ready"])

    def test_other_owner_cannot_read_rotate_or_revoke_executor(self):
        body = self.register().json()
        executor_id = body["executor"]["id"]
        self.assertEqual(self.client("bob").get("/api/runtimes/executors").json()["executors"], [])
        self.assertEqual(self.client("bob").post(f"/api/runtimes/executors/{executor_id}/rotate").status_code, 404)
        self.assertEqual(self.client("bob").delete(f"/api/runtimes/executors/{executor_id}").status_code, 404)

    def test_executor_report_does_not_invent_task_execution_capability(self):
        body = self.register().json()
        response = self.client("alice").post(
            "/api/executor/report",
            headers={"X-Executor-ID": body["executor"]["id"],
                     "X-Executor-Token": body["token"]},
            json={"runtimes": [{"cli": "dsh", "protocol_family": "stdio",
                                "capabilities": ["model_list"]}]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        runtime = self.client("alice").get("/api/runtimes").json()["runtimes"][0]
        self.assertFalse(runtime["task_execution_ready"])


if __name__ == "__main__":
    unittest.main()
