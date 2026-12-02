"""Authenticated product feedback submission and abuse controls."""
import unittest

from tests._auth_harness import AuthHarness
from models.workspace import Workspace


class TestFeedbackAPI(AuthHarness, unittest.TestCase):
    def test_submission_persists_user_workspace_kind_and_optional_error_context(self):
        client = self.client("alice")
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id

        response = client.post("/api/feedback", json={
            "message": "The project picker loses my selection.",
            "kind": "bug",
            "url": "http://localhost:5173/projects",
            "workspace_id": str(workspace_id),
            "context": {
                "kind": "desktop_route_error",
                "trigger": "route-errorElement",
                "error": {"name": "TypeError", "message": "Cannot read property", "stack": "stack"},
            },
        })

        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertTrue(body["id"])
        from models.feedback import Feedback
        row = self.db.query(Feedback).filter_by(id=body["id"]).one()
        self.assertEqual(row.user_id, "alice")
        self.assertEqual(row.workspace_id, workspace_id)
        self.assertEqual(row.kind, "bug")
        self.assertEqual(row.message, "The project picker loses my selection.")
        self.assertEqual(row.metadata_json["url"], "http://localhost:5173/projects")
        self.assertEqual(row.metadata_json["context"]["error"]["name"], "TypeError")

    def test_feedback_requires_login_and_nonempty_bounded_message(self):
        from main import app
        from fastapi.testclient import TestClient
        anonymous = TestClient(app, client=("127.0.0.1", 50000))
        self.assertEqual(anonymous.post("/api/feedback", json={"message": "hi"}).status_code, 401)

        client = self.client("alice")
        self.assertEqual(client.post("/api/feedback", json={"message": "  "}).status_code, 400)
        self.assertEqual(client.post("/api/feedback", json={"message": "x" * 10001}).status_code, 400)

    def test_context_shape_and_workspace_membership_are_validated(self):
        client = self.client("alice")
        malformed = client.post("/api/feedback", json={
            "message": "route problem",
            "context": {"kind": "arbitrary", "trigger": "x", "error": {"name": "E", "message": "m"}},
        })
        self.assertEqual(malformed.status_code, 400, malformed.text)

        owner = self.client("root")
        foreign = owner.post("/api/workspaces", json={"name": "Private feedback workspace"})
        self.assertEqual(foreign.status_code, 201, foreign.text)
        foreign_workspace_id = self.db.query(Workspace).filter_by(
            name="Private feedback workspace").one().id
        denied = client.post("/api/feedback", json={
            "message": "cross workspace",
            "workspace_id": str(foreign_workspace_id),
        })
        self.assertEqual(denied.status_code, 404, denied.text)

    def test_rate_limit_is_ten_submissions_per_user_per_hour(self):
        client = self.client("alice")
        for index in range(10):
            response = client.post("/api/feedback", json={"message": f"feedback {index}"})
            self.assertEqual(response.status_code, 201, response.text)
        limited = client.post("/api/feedback", json={"message": "one too many"})
        self.assertEqual(limited.status_code, 429, limited.text)


if __name__ == "__main__":
    unittest.main()
