"""Task search should include visible, non-deleted comment content."""
import datetime
import unittest

from models.collab import WorkItemComment
from models.project import Project
from services.collab_service import create_item
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class TaskCommentSearchTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")

    def test_task_search_finds_visible_comment_and_excludes_deleted_or_invisible_comments(self):
        private_project = Project(owner_id="alice", name="Comment search private project")
        self.db.add(private_project)
        self.db.flush()

        alice_item = create_item(self.db, creator="alice", title="Release implementation")
        alice_item.project_id = private_project.id
        bob_item = create_item(self.db, creator="bob", title="Independent task")
        self.db.add_all([
            WorkItemComment(
                work_item_id=alice_item.id, author_kind="member", author_id="alice",
                body="comment-only comet-keyword target",
            ),
            WorkItemComment(
                work_item_id=bob_item.id, author_kind="member", author_id="bob",
                body="comment-only comet-keyword private",
            ),
            WorkItemComment(
                work_item_id=alice_item.id, author_kind="member", author_id="alice",
                body="deleted-comment comet-deleted-keyword", deleted_at=utcnow(),
            ),
        ])
        self.db.commit()

        alice_results = self.alice.get("/api/tasks", params={"q": "comet-keyword"})
        self.assertEqual(alice_results.status_code, 200, alice_results.text)
        alice_ids = {row["id"] for row in alice_results.json()["tasks"]}
        self.assertEqual(alice_ids, {alice_item.id})

        bob_results = self.bob.get("/api/tasks", params={"q": "comet-keyword"})
        self.assertEqual(bob_results.status_code, 200, bob_results.text)
        self.assertEqual({row["id"] for row in bob_results.json()["tasks"]}, {bob_item.id})

        deleted_results = self.alice.get("/api/tasks", params={"q": "comet-deleted-keyword"})
        self.assertEqual(deleted_results.status_code, 200, deleted_results.text)
        self.assertEqual(deleted_results.json()["tasks"], [])

    def test_task_search_returns_ranked_hit_source_and_safe_comment_snippets(self):
        exact_title_item = create_item(self.db, creator="alice", title="blue comet")
        title_item = create_item(self.db, creator="alice", title="Blue comet rollout")
        description_item = create_item(
            self.db, creator="alice", title="Release notes", description="blue comet appears here",
        )
        comment_item = create_item(self.db, creator="alice", title="Discussion notes")
        split_comment_item = create_item(self.db, creator="alice", title="Distributed discussion")
        deleted_only_item = create_item(self.db, creator="alice", title="Deleted thread")
        in_progress_item = create_item(self.db, creator="alice", title="Active discussion")
        backlog_item = create_item(self.db, creator="alice", title="Backlog discussion")
        status_tie_time = utcnow() - datetime.timedelta(hours=1)
        in_progress_item.status = "in_progress"
        backlog_item.status = "backlog"
        in_progress_item.updated_at = status_tie_time
        backlog_item.updated_at = status_tie_time
        private_project = Project(owner_id="bob", name="Comment search private project")
        self.db.add(private_project)
        self.db.flush()
        hidden_item = create_item(self.db, creator="bob", title="Hidden search task")
        hidden_item.project_id = private_project.id
        self.db.add_all([
            WorkItemComment(work_item_id=comment_item.id, author_kind="member", author_id="alice",
                            body="older blue comet discussion", created_at=utcnow() - datetime.timedelta(days=1)),
            WorkItemComment(work_item_id=comment_item.id, author_kind="member", author_id="alice",
                            body="latest context says blue comet is ready"),
            WorkItemComment(work_item_id=split_comment_item.id, author_kind="member", author_id="alice",
                            body="blue is in this comment"),
            WorkItemComment(work_item_id=split_comment_item.id, author_kind="member", author_id="alice",
                            body="comet appears in another comment"),
            WorkItemComment(work_item_id=deleted_only_item.id, author_kind="member", author_id="alice",
                            body="blue comet deleted", deleted_at=utcnow()),
            WorkItemComment(work_item_id=in_progress_item.id, author_kind="member", author_id="alice",
                            body="blue comet status tie"),
            WorkItemComment(work_item_id=backlog_item.id, author_kind="member", author_id="alice",
                            body="blue comet status tie"),
            WorkItemComment(work_item_id=hidden_item.id, author_kind="member", author_id="bob",
                            body="blue comet secret"),
        ])
        self.db.commit()

        response = self.alice.get("/api/tasks", params={"q": "blue comet", "limit": 50})
        self.assertEqual(response.status_code, 200, response.text)
        tasks = response.json()["tasks"]
        ids = [task["id"] for task in tasks]
        self.assertEqual(ids[:3], [exact_title_item.id, title_item.id, description_item.id])
        self.assertIn(split_comment_item.id, ids)
        self.assertNotIn(deleted_only_item.id, ids)
        self.assertNotIn(hidden_item.id, ids)

        by_id = {task["id"]: task for task in tasks}
        self.assertEqual(by_id[exact_title_item.id]["match_source"], "title")
        self.assertEqual(by_id[title_item.id]["match_source"], "title")
        self.assertEqual(by_id[description_item.id]["match_source"], "description")
        self.assertIn("blue comet", by_id[description_item.id]["matched_description_snippet"].lower())
        self.assertEqual(by_id[comment_item.id]["match_source"], "comment")
        self.assertIn("latest context", by_id[comment_item.id]["matched_comment_snippet"])
        self.assertIsNone(by_id[split_comment_item.id].get("matched_comment_snippet"))
        self.assertLess(ids.index(in_progress_item.id), ids.index(comment_item.id))
        self.assertLess(ids.index(comment_item.id), ids.index(backlog_item.id))
