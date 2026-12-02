"""Admin-managed account email used as workspace invitation identity."""
import unittest

from tests._auth_harness import AuthHarness


class UserEmailApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.admin = self.client("root")

    def test_admin_can_set_unique_email_for_created_and_existing_users(self):
        created = self.admin.post("/api/auth/users", json={
            "id": "bob", "name": "Bob", "email": " Bob@Example.com ",
            "password": "long-test-password-123",
        })
        self.assertEqual(200, created.status_code, created.text)
        self.assertEqual("bob@example.com", created.json()["user"]["email"])

        duplicate = self.admin.post("/api/auth/users", json={
            "id": "carol", "name": "Carol", "email": "bob@example.com",
            "password": "long-test-password-123",
        })
        self.assertEqual(409, duplicate.status_code, duplicate.text)
        updated = self.admin.put("/api/auth/users/bob", json={"email": "new@example.com"})
        self.assertEqual(200, updated.status_code, updated.text)
        self.assertEqual("new@example.com", updated.json()["user"]["email"])

    def test_admin_rejects_invalid_account_email(self):
        response = self.admin.post("/api/auth/users", json={
            "id": "bob", "name": "Bob", "email": "bad email",
            "password": "long-test-password-123",
        })
        self.assertEqual(400, response.status_code, response.text)
