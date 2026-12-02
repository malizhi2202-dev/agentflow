"""Authenticated Web client usage privacy boundary and daily idempotency."""
import unittest
from datetime import timedelta

from fastapi.testclient import TestClient

from tests._auth_harness import AuthHarness
from models.client_usage import ClientUsageDaily
from time_utils import utcnow


class TestClientUsageAPI(AuthHarness, unittest.TestCase):
    install_id = "7d444840-9dc0-11d1-b245-5ffdce74fad2"

    def test_requires_login_and_accepts_only_install_id(self):
        from main import app
        anonymous = TestClient(app, client=("127.0.0.1", 50000))
        self.assertEqual(anonymous.post("/api/client-usage", json={"install_id": self.install_id}).status_code, 401)
        client = self.client("alice")
        self.assertEqual(client.post("/api/client-usage", json={"install_id": "invalid"}).status_code, 400)
        self.assertEqual(client.post("/api/client-usage", json={
            "install_id": self.install_id, "email": "should not be accepted",
        }).status_code, 400)

    def test_one_row_per_user_install_and_utc_day(self):
        client = self.client("alice")
        for _ in range(2):
            response = client.post("/api/client-usage", json={"install_id": self.install_id})
            self.assertEqual(response.status_code, 204, response.text)
        row = self.db.query(ClientUsageDaily).one()
        self.assertEqual(row.user_id, "alice")
        self.assertEqual(row.client_type, "web")
        self.assertEqual(row.install_id, self.install_id)
        self.assertEqual(row.activity_date, utcnow().date())
        self.assertGreaterEqual(row.last_active_at, row.first_active_at)

        other_user = self.client("root")
        self.assertEqual(other_user.post("/api/client-usage", json={"install_id": self.install_id}).status_code, 204)
        self.assertEqual(self.db.query(ClientUsageDaily).count(), 2)

    def test_old_activity_is_deleted_as_part_of_retention(self):
        self.db.add(ClientUsageDaily(user_id="alice", client_type="web", install_id=self.install_id,
                                     activity_date=(utcnow() - timedelta(days=91)).date(),
                                     first_active_at=utcnow(), last_active_at=utcnow()))
        self.db.commit()
        response = self.client("alice").post("/api/client-usage", json={"install_id": self.install_id})
        self.assertEqual(response.status_code, 204, response.text)
        dates = [row.activity_date for row in self.db.query(ClientUsageDaily).all()]
        self.assertEqual(dates, [utcnow().date()])

    def test_user_can_delete_only_own_activity_history(self):
        alice = self.client("alice")
        root = self.client("root")
        for client in (alice, root):
            self.assertEqual(client.post("/api/client-usage", json={"install_id": self.install_id}).status_code, 204)
        self.assertEqual(alice.delete("/api/client-usage").status_code, 204)
        rows = self.db.query(ClientUsageDaily).all()
        self.assertEqual([row.user_id for row in rows], ["root"])


if __name__ == "__main__":
    unittest.main()
