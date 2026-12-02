"""Task comment reactions are private to readers of the task and idempotent per member/emoji."""
import unittest

from models.collab import WorkItemComment, WorkItemCommentReaction
from services.collab_service import create_item
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class TaskCommentReactionTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.task = create_item(self.db, creator="alice", title="Reaction task")
        self.comment = WorkItemComment(
            work_item_id=self.task.id, author_kind="member", author_id="alice", body="Review passed",
        )
        self.db.add(self.comment)
        self.db.commit()
        self.reactions_url = f"/api/tasks/{self.task.id}/comments/{self.comment.id}/reactions"

    def test_member_can_add_and_remove_a_comment_reaction(self):
        added = self.alice.post(self.reactions_url, json={"emoji": "👍"})
        self.assertEqual(added.status_code, 201, added.text)
        self.assertEqual(added.json()["emoji"], "👍")
        self.assertEqual(added.json()["actor_id"], "alice")

        duplicate = self.alice.post(self.reactions_url, json={"emoji": "👍"})
        self.assertEqual(duplicate.status_code, 201, duplicate.text)
        self.assertEqual(duplicate.json()["id"], added.json()["id"])
        skin_tone = self.alice.post(self.reactions_url, json={"emoji": "👍🏻"})
        self.assertEqual(skin_tone.status_code, 201, skin_tone.text)
        self.assertNotEqual(skin_tone.json()["id"], added.json()["id"])

        comments = self.alice.get(f"/api/tasks/{self.task.id}/comments").json()["comments"]
        self.assertEqual(comments[0]["reactions"], [
            {"emoji": "👍", "count": 1, "reacted_by_me": True, "actors": ["alice"]},
            {"emoji": "👍🏻", "count": 1, "reacted_by_me": True, "actors": ["alice"]},
        ])

        removed = self.alice.request("DELETE", self.reactions_url, json={"emoji": "👍"})
        self.assertEqual(removed.status_code, 200, removed.text)
        comments = self.alice.get(f"/api/tasks/{self.task.id}/comments").json()["comments"]
        self.assertEqual([reaction["emoji"] for reaction in comments[0]["reactions"]], ["👍🏻"])

        removed_skin_tone = self.alice.request(
            "DELETE", self.reactions_url, json={"emoji": "👍🏻"},
        )
        self.assertEqual(removed_skin_tone.status_code, 200, removed_skin_tone.text)
        comments = self.alice.get(f"/api/tasks/{self.task.id}/comments").json()["comments"]
        self.assertEqual(comments[0]["reactions"], [])

    def test_reaction_mutation_is_scoped_to_task_visibility_and_live_comments(self):
        hidden = self.bob.post(self.reactions_url, json={"emoji": "👀"})
        self.assertEqual(hidden.status_code, 404, hidden.text)

        self.comment.deleted_at = utcnow()
        self.db.commit()
        deleted = self.alice.post(self.reactions_url, json={"emoji": "👀"})
        self.assertEqual(deleted.status_code, 404, deleted.text)

    def test_invalid_emoji_is_rejected(self):
        response = self.alice.post(self.reactions_url, json={"emoji": " "})
        self.assertEqual(response.status_code, 400, response.text)

    def test_comment_id_must_belong_to_the_task_in_the_url(self):
        other_task = create_item(self.db, creator="alice", title="Other task")
        other_comment = WorkItemComment(
            work_item_id=other_task.id, author_kind="member", author_id="alice", body="Separate thread",
        )
        self.db.add(other_comment)
        self.db.commit()

        response = self.alice.post(self.reactions_url, json={"emoji": "👀"})
        self.assertEqual(response.status_code, 201, response.text)
        wrong_scope = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{other_comment.id}/reactions", json={"emoji": "👀"},
        )
        self.assertEqual(wrong_scope.status_code, 404, wrong_scope.text)

    def test_deleting_a_comment_cascades_its_reactions(self):
        self.alice.post(self.reactions_url, json={"emoji": "❤️"})
        deleted = self.alice.delete(f"/api/tasks/{self.task.id}/comments/{self.comment.id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(self.db.query(WorkItemCommentReaction).filter_by(comment_id=self.comment.id).count(), 0)

