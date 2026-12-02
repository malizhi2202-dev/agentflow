"""Task-level emoji reactions match Mutica issue reactions (separate from comments)."""
import unittest

from models.collab import WorkItemReaction
from services.collab_service import create_item
from tests._auth_harness import AuthHarness


class TaskReactionTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.task = create_item(self.db, creator="alice", title="Task reaction")
        self.url = f"/api/tasks/{self.task.id}/reactions"

    def test_member_can_add_list_and_remove_task_reaction(self):
        added = self.alice.post(self.url, json={"emoji": "👍"})
        self.assertEqual(added.status_code, 201, added.text)
        self.assertEqual(added.json()["actor_id"], "alice")
        duplicate = self.alice.post(self.url, json={"emoji": "👍"})
        self.assertEqual(duplicate.status_code, 201, duplicate.text)
        self.assertEqual(duplicate.json()["id"], added.json()["id"])

        variant = self.alice.post(self.url, json={"emoji": "👍🏻"})
        self.assertEqual(variant.status_code, 201, variant.text)
        self.assertNotEqual(variant.json()["id"], added.json()["id"])
        reactions = self.alice.get(self.url)
        self.assertEqual(reactions.status_code, 200, reactions.text)
        self.assertEqual({row["emoji"] for row in reactions.json()["reactions"]}, {"👍", "👍🏻"})

        removed = self.alice.request("DELETE", self.url, json={"emoji": "👍"})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual([row.emoji for row in self.db.query(WorkItemReaction).all()], ["👍🏻"])

    def test_reaction_routes_reuse_task_visibility_and_reject_invalid_emoji(self):
        hidden = self.bob.post(self.url, json={"emoji": "👀"})
        self.assertEqual(hidden.status_code, 404, hidden.text)
        blank = self.alice.post(self.url, json={"emoji": " "})
        self.assertEqual(blank.status_code, 400, blank.text)

    def test_deleting_task_cascades_task_reactions(self):
        self.alice.post(self.url, json={"emoji": "🎉"})
        response = self.alice.delete(f"/api/tasks/{self.task.id}")
        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual(self.db.query(WorkItemReaction).filter_by(work_item_id=self.task.id).count(), 0)


if __name__ == "__main__":
    unittest.main()
