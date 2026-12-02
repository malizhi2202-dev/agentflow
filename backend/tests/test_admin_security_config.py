import unittest

from tests._auth_harness import AuthHarness


class TestAdminSecurityConfig(AuthHarness, unittest.TestCase):
    def setUp(self):
        AuthHarness.setUp(self)

    def tearDown(self):
        AuthHarness.tearDown(self)

    def test_security_defaults_are_readable_by_authenticated_users(self):
        response = self.client("alice").get("/api/admin/security-config")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("token_soft_limit", response.json()["config"])

    def test_only_admin_can_update_security_defaults(self):
        payload = {"token_soft_limit": 1234}
        member_response = self.client("alice").put("/api/admin/security-config", json=payload)
        self.assertEqual(member_response.status_code, 403, member_response.text)

        admin_response = self.client("root").put("/api/admin/security-config", json=payload)
        self.assertEqual(admin_response.status_code, 200, admin_response.text)
        self.assertEqual(admin_response.json()["config"]["token_soft_limit"], 1234)

    def test_anonymous_cannot_read_or_update_security_defaults(self):
        from fastapi.testclient import TestClient
        from main import app

        client = TestClient(app, client=("127.0.0.1", 50001))
        self.assertEqual(client.get("/api/admin/security-config").status_code, 401)
        self.assertEqual(client.put("/api/admin/security-config", json={"token_soft_limit": 1}).status_code, 401)
