import unittest
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor

from models.collab import InboxItem, WorkItem
from models.workspace import Workspace
from tests._auth_harness import AuthHarness


class NotificationPreferencesTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")

    def test_preferences_are_workspace_scoped_and_patch_merges(self):
        first = self.alice.get("/api/notification-preferences")
        self.assertEqual(200, first.status_code, first.text)
        self.assertEqual({}, first.json()["preferences"])

        replaced = self.alice.put("/api/notification-preferences", json={
            "preferences": {"comments": "muted", "assignments": "all"},
        })
        self.assertEqual(200, replaced.status_code, replaced.text)
        patched = self.alice.patch("/api/notification-preferences", json={
            "preferences": {"mentions": "muted"},
        })
        self.assertEqual(200, patched.status_code, patched.text)
        self.assertEqual({"comments": "muted", "assignments": "all", "mentions": "muted"},
                         patched.json()["preferences"])
        invalid = self.alice.patch("/api/notification-preferences", json={
            "preferences": {"unknown_group": "muted"},
        })
        self.assertEqual(400, invalid.status_code, invalid.text)
        invalid_value = self.alice.patch("/api/notification-preferences", json={
            "preferences": {"comments": "sometimes"},
        })
        self.assertEqual(400, invalid_value.status_code, invalid_value.text)

        created = self.alice.post("/api/workspaces", json={"name": "偏好隔离"})
        self.assertEqual(201, created.status_code, created.text)
        workspace_id = created.json()["workspace"]["id"]
        self.assertEqual(201, self.alice.post(
            f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"}).status_code)
        in_other_workspace = self.alice.get(
            "/api/notification-preferences", headers={"X-Workspace-ID": str(workspace_id)})
        self.assertEqual({}, in_other_workspace.json()["preferences"])
        bob_default = self.bob.get("/api/notification-preferences")
        self.assertEqual({}, bob_default.json()["preferences"])

    def test_muted_assignment_notifications_are_not_created(self):
        self.alice.put("/api/notification-preferences", json={
            "preferences": {"assignments": "muted"},
        })
        item = WorkItem(title="Mutica parity preference", creator_id="alice",
                        assignee_kind="member", assignee_id="bob", triage_state="triaged")
        self.db.add(item)
        self.db.commit()

        from services.collab_service import notify
        touched = notify(self.db, item, "assigned", actor="root", action_required=True)
        self.assertEqual(1, touched)
        recipients = {row.user_id for row in self.db.query(InboxItem).filter_by(work_item_id=item.id)}
        self.assertEqual({"bob"}, recipients)

    def test_concurrent_patches_preserve_both_changed_groups(self):
        self.alice.put("/api/notification-preferences", json={"preferences": {}})
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        barrier = Barrier(2)

        def patch_one(group):
            db = self.Session()
            try:
                barrier.wait(timeout=5)
                from services.notification_preferences import patch
                return patch(db, workspace_id, "alice", {group: "muted"})
            finally:
                db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(patch_one, ("comments", "mentions")))
        current = self.alice.get("/api/notification-preferences").json()["preferences"]
        self.assertEqual("muted", current["comments"])
        self.assertEqual("muted", current["mentions"])


if __name__ == "__main__":
    unittest.main()
