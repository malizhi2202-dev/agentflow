"""RT-03: runtime update request lifecycle over authenticated MySQL APIs."""
import unittest
import datetime
from threading import Barrier
from unittest.mock import patch

from time_utils import utcnow
from models.runtime_executor import RuntimeExecutor
from models.runtime_registry import RuntimeRegistry
from models.runtime_update import RuntimeUpdateRequest
from services import runtime_update
from tests._auth_harness import AuthHarness


class RuntimeUpdateTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        from routes import runtimes_api

        self.route_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        self.route_patch.start()
        created = self.client("alice").post(
            "/api/runtimes/executors", json={"name": "update-host"})
        self.assertEqual(created.status_code, 201, created.text)
        self.executor = created.json()["executor"]
        self.executor_token = created.json()["token"]
        report = self.client("alice").post(
            "/api/executor/report",
            headers=self.owner_headers,
            json={"machine": {"id": "update-host"}, "runtimes": [
                {"cli": "codex", "protocol_family": "exec", "version": "1.0.0"},
            ]},
        )
        self.assertEqual(report.status_code, 200, report.text)
        self.runtime = self.db.query(RuntimeRegistry).filter_by(cli="codex").one()

    def tearDown(self):
        self.route_patch.stop()
        super().tearDown()

    @property
    def owner_headers(self):
        return {"X-Executor-ID": self.executor["id"],
                "X-Executor-Token": self.executor_token}

    def test_owner_can_create_and_poll_only_their_update_request(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"
        self.runtime.visibility = "public"
        self.db.commit()

        self.assertEqual(self.client("bob").post(
            path, json={"target_version": "2.0.0"}).status_code, 404)
        self.assertEqual(self.client("root").post(
            path, json={"target_version": "2.0.0"}).status_code, 404)

        created = owner.post(path, json={"target_version": "2.0.0"})

        self.assertEqual(created.status_code, 201, created.text)
        body = created.json()
        self.assertEqual(body["runtime_id"], self.runtime.id)
        self.assertEqual(body["target_version"], "2.0.0")
        self.assertEqual(body["status"], "pending")
        self.assertNotIn("initiator_id", body)
        request_id = body["id"]
        self.assertEqual(owner.get(f"{path}/{request_id}").json(), body)
        self.assertEqual(self.client("bob").get(f"{path}/{request_id}").status_code, 404)
        self.assertEqual(self.client("root").get(f"{path}/{request_id}").status_code, 404)

    def test_runtime_accepts_only_one_active_update_request(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"

        first = owner.post(path, json={"target_version": "2.0.0"})
        second = owner.post(path, json={"target_version": "2.1.0"})

        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 409, second.text)

    def test_legacy_or_revoked_executor_cannot_accept_update_requests(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"
        executor_id = self.runtime.executor_id

        self.runtime.executor_id = None
        self.db.commit()
        legacy = owner.post(path, json={"target_version": "2.0.0"})
        self.assertEqual(legacy.status_code, 503, legacy.text)

        self.runtime.executor_id = executor_id
        executor = self.db.get(RuntimeExecutor, executor_id)
        executor.revoked_at = utcnow()
        self.db.commit()
        revoked = owner.post(path, json={"target_version": "2.0.0"})
        self.assertEqual(revoked.status_code, 503, revoked.text)
        claim = self.client("alice").post(
            f"/api/executor/runtimes/{self.runtime.id}/update/claim",
            headers=self.owner_headers)
        self.assertEqual(claim.status_code, 401, claim.text)

    def test_exact_executor_claims_reports_and_terminal_report_is_idempotent(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"
        created = owner.post(path, json={"target_version": "2.0.0"})
        self.assertEqual(created.status_code, 201, created.text)
        request_id = created.json()["id"]

        claimed = self.client("alice").post(
            f"/api/executor/runtimes/{self.runtime.id}/update/claim", headers=self.owner_headers)

        self.assertEqual(claimed.status_code, 200, claimed.text)
        self.assertEqual(claimed.json()["request"]["id"], request_id)
        self.assertEqual(claimed.json()["request"]["status"], "running")
        bob_executor = self.client("bob").post(
            "/api/runtimes/executors", json={"name": "other-update-host"})
        self.assertEqual(bob_executor.status_code, 201, bob_executor.text)
        wrong_executor_headers = {
            "X-Executor-ID": bob_executor.json()["executor"]["id"],
            "X-Executor-Token": bob_executor.json()["token"],
        }
        self.assertEqual(self.client("bob").post(
            f"/api/executor/runtimes/{self.runtime.id}/update/claim",
            headers=wrong_executor_headers).status_code, 404)
        self.assertEqual(self.client("alice").post(
            f"/api/executor/runtimes/{self.runtime.id + 999}/update/{request_id}/result",
            headers=self.owner_headers,
            json={"status": "completed", "output": "wrong runtime"}).status_code, 404)
        self.assertIsNone(self.client("alice").post(
            f"/api/executor/runtimes/{self.runtime.id}/update/claim",
            headers=self.owner_headers).json()["request"])

        result_path = f"/api/executor/runtimes/{self.runtime.id}/update/{request_id}/result"
        progress = self.client("alice").post(
            result_path, headers=self.owner_headers,
            json={"status": "running", "output": "download started"})
        self.assertEqual(progress.status_code, 200, progress.text)
        self.assertEqual(owner.get(f"{path}/{request_id}").json()["status"], "running")
        completed = self.client("alice").post(
            result_path, headers=self.owner_headers,
            json={"status": "completed", "output": "x" * 5000})
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(owner.get(f"{path}/{request_id}").json()["status"], "completed")
        self.assertEqual(len(owner.get(f"{path}/{request_id}").json()["output"]), 4000)

        duplicate = self.client("alice").post(
            result_path, headers=self.owner_headers,
            json={"status": "failed", "error": "stale duplicate"})
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        self.assertEqual(owner.get(f"{path}/{request_id}").json()["status"], "completed")

    def test_expired_running_update_is_not_reclaimed_or_overwritten(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"
        created = owner.post(path, json={"target_version": "2.0.0"})
        request_id = created.json()["id"]
        claim_path = f"/api/executor/runtimes/{self.runtime.id}/update/claim"
        self.assertEqual(self.client("alice").post(
            claim_path, headers=self.owner_headers).status_code, 200)
        row = self.db.get(RuntimeUpdateRequest, request_id)
        row.run_started_at = utcnow() - datetime.timedelta(seconds=151)
        self.db.commit()

        polled = owner.get(f"{path}/{request_id}")

        self.assertEqual(polled.json()["status"], "timeout")
        self.assertIsNone(self.client("alice").post(
            claim_path, headers=self.owner_headers).json()["request"])
        result_path = f"/api/executor/runtimes/{self.runtime.id}/update/{request_id}/result"
        stale = self.client("alice").post(
            result_path, headers=self.owner_headers,
            json={"status": "completed", "output": "late report"})
        self.assertEqual(stale.status_code, 200, stale.text)
        self.assertEqual(owner.get(f"{path}/{request_id}").json()["status"], "timeout")

    def test_failed_update_result_is_persisted_for_owner(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"
        created = owner.post(path, json={"target_version": "2.0.0"})
        request_id = created.json()["id"]
        self.client("alice").post(
            f"/api/executor/runtimes/{self.runtime.id}/update/claim",
            headers=self.owner_headers)

        result_path = f"/api/executor/runtimes/{self.runtime.id}/update/{request_id}/result"
        invalid = self.client("alice").post(
            result_path, headers=self.owner_headers, json={"status": "unknown"})
        self.assertEqual(invalid.status_code, 400)
        failed = self.client("alice").post(
            result_path, headers=self.owner_headers,
            json={"status": "failed", "error": "installer exited 1", "output": "stderr"})

        self.assertEqual(failed.status_code, 200, failed.text)
        body = owner.get(f"{path}/{request_id}").json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error"], "installer exited 1")
        self.assertEqual(body["output"], "stderr")

    def test_target_version_and_result_payload_are_bounded_and_validated(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"
        for target in ("", "  ", "x" * 65, "1.0\n--unsafe"):
            self.assertEqual(owner.post(path, json={"target_version": target}).status_code, 400)
        self.assertEqual(owner.post(path, json={"target_version": "2.0.0"}).status_code, 201)

    def test_offline_request_waits_then_times_out_without_claim(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"
        self.runtime.last_seen = utcnow() - datetime.timedelta(hours=1)
        self.db.commit()

        created = owner.post(path, json={"target_version": "2.0.0"})

        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["status"], "pending")
        claim_path = f"/api/executor/runtimes/{self.runtime.id}/update/claim"
        self.assertEqual(self.client("alice").post(
            claim_path, headers=self.owner_headers).status_code, 503)
        row = self.db.get(RuntimeUpdateRequest, created.json()["id"])
        row.created_at = utcnow() - datetime.timedelta(seconds=121)
        self.db.commit()
        self.assertEqual(owner.get(f"{path}/{row.id}").json()["status"], "timeout")

    def test_concurrent_owner_requests_create_only_one_active_update(self):
        from threading import Thread

        barrier = Barrier(2)
        outcomes = []

        def create(target_version):
            db = self.Session()
            try:
                barrier.wait(timeout=5)
                outcomes.append(runtime_update.initiate(
                    db, self.runtime.id, "alice", target_version))
            except runtime_update.UpdateInProgress:
                outcomes.append("conflict")
            finally:
                db.close()

        threads = [Thread(target=create, args=(version,))
                   for version in ("2.0.0", "2.1.0")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(sum(isinstance(value, dict) for value in outcomes), 1)
        self.assertEqual(outcomes.count("conflict"), 1)
        self.assertEqual(self.db.query(RuntimeUpdateRequest).filter(
            RuntimeUpdateRequest.runtime_id == self.runtime.id,
            RuntimeUpdateRequest.status.in_(("pending", "running")),
        ).count(), 1)

    def test_owner_can_start_new_update_after_old_request_retention_expires(self):
        owner = self.client("alice")
        path = f"/api/runtimes/{self.runtime.id}/update"
        first = owner.post(path, json={"target_version": "2.0.0"})
        self.assertEqual(first.status_code, 201, first.text)
        row = self.db.get(RuntimeUpdateRequest, first.json()["id"])
        row.created_at = utcnow() - datetime.timedelta(seconds=301)
        row.status = "completed"
        self.db.commit()

        second = owner.post(path, json={"target_version": "2.1.0"})

        self.assertEqual(second.status_code, 201, second.text)
        self.assertNotEqual(second.json()["id"], first.json()["id"])
        self.assertIsNone(self.db.get(RuntimeUpdateRequest, first.json()["id"]))
