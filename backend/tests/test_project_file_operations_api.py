"""Authenticated MySQL HTTP boundary for local project file operations."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from models.project import Project
from models.project_resource import ProjectResource
from models.runtime_registry import RuntimeRegistry
from tests._auth_harness import AuthHarness

os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")


class ProjectFileOperationApiTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        with open(self.users_file, encoding="utf-8") as stream:
            rows = json.load(stream)
        for user in rows["users"]:
            if user["id"] == "alice":
                user["custom_permissions"] = ["project:read", "project:write"]
        with open(self.users_file, "w", encoding="utf-8") as stream:
            json.dump(rows, stream)
        import routes.runtimes_api as runtimes_api
        self.runtime_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        self.runtime_patch.start()
        self.addCleanup(self.runtime_patch.stop)
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        local_dir = tempfile.TemporaryDirectory(prefix="af-project-file-http-")
        self.addCleanup(local_dir.cleanup)
        self.local_path = Path(local_dir.name)
        created = self.alice.post("/api/runtimes/executors", json={"name": "Alice local"})
        self.assertEqual(created.status_code, 201, created.text)
        self.executor_credentials = created.json()
        executor = self.executor_credentials["executor"]
        self.project = Project(owner_id="alice", name="File operation project", visibility="private")
        self.db.add(self.project)
        self.db.flush()
        self.db.add_all([
            ProjectResource(project_id=self.project.id, type="local_directory",
                url=str(self.local_path), ref="", executor_id=executor["id"],
                execution_mode="in_place", created_by="alice"),
            RuntimeRegistry(machine_id=executor["machine_id"], machine_name=executor["name"],
                cli="codex", protocol_family="exec", executor_id=executor["id"],
                owner_id="alice", capabilities_json='["local_directory_v1"]'),
        ])
        self.db.commit()
        from services import project_file_operations
        with patch("services.runtime_registry._runtime_status", return_value="online"):
            self.operation = project_file_operations.create(
                self.db, user={"id": "alice", "role": "member", "active": True,
                               "custom_permissions": ["project:write"]},
                project_id=self.project.id, relative_path="docs/brief.md",
                content="# Brief\n", source_message_id=871234,
            )

    def _executor_headers(self):
        return {"X-Executor-ID": self.executor_credentials["executor"]["id"],
                "X-Executor-Token": self.executor_credentials["token"]}

    def test_executor_http_claim_and_complete_and_requester_only_status(self):
        claim_response = self.alice.post("/api/executor/project-file-operations/claim",
                                         headers=self._executor_headers())
        self.assertEqual(claim_response.status_code, 200, claim_response.text)
        claim = claim_response.json()["operation"]
        self.assertEqual(claim["relative_path"], "docs/brief.md")
        self.assertEqual(claim["content"], "# Brief\n")
        self.assertEqual(claim["local_path"], str(self.local_path))
        complete = self.alice.post(
            f"/api/executor/project-file-operations/{claim['id']}/complete",
            headers=self._executor_headers(), json={"lease_token": claim["lease_token"],
                "result": {"path": "docs/brief.md", "bytes": 8, "sha256": "a" * 64}},
        )
        self.assertEqual(complete.status_code, 200, complete.text)
        self.assertEqual(complete.json()["status"], "succeeded")
        visible = self.alice.get("/api/project-file-operations/messages/871234")
        self.assertEqual(visible.status_code, 200, visible.text)
        self.assertEqual(visible.json()["status"], "succeeded")
        self.assertEqual(self.bob.get("/api/project-file-operations/messages/871234").status_code, 404)

    def test_real_executor_client_writes_through_http_claim_and_complete(self):
        from tests.test_runtime_executor_client import executor as runtime_executor
        from tests.test_runtime_workspace import workspace

        def protocol(_api, path, payload, headers):
            response = self.alice.post(path, json=payload, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        with patch.dict("sys.modules", {"runtime_workspace": workspace}):
            worked = runtime_executor.execute_one_file_operation(
                "http://agentflow.test", self.executor_credentials["executor"]["id"],
                self.executor_credentials["token"], protocol=protocol,
            )
        self.assertTrue(worked)
        created = self.local_path / "docs" / "brief.md"
        self.assertEqual(created.read_text(encoding="utf-8"), "# Brief\n")
        status = self.alice.get("/api/project-file-operations/messages/871234")
        self.assertEqual(status.status_code, 200, status.text)
        self.assertEqual(status.json()["status"], "succeeded")

    def test_executor_http_boundary_rejects_missing_credentials_and_stale_lease(self):
        unauthenticated = self.alice.post("/api/executor/project-file-operations/claim")
        self.assertEqual(unauthenticated.status_code, 401)
        claim = self.alice.post("/api/executor/project-file-operations/claim",
                                headers=self._executor_headers()).json()["operation"]
        stale = self.alice.post(
            f"/api/executor/project-file-operations/{claim['id']}/complete",
            headers=self._executor_headers(), json={"lease_token": "stale-token",
                "result": {"path": "docs/brief.md", "bytes": 8, "sha256": "a" * 64}},
        )
        self.assertEqual(stale.status_code, 409, stale.text)


if __name__ == "__main__":
    unittest.main()
