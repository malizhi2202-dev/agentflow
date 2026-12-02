"""Task identifiers and workspace prefix updates follow workspace scope."""
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event

from services.collab_service import create_item
from models.collab import WorkItem
from models.task_identifier_config import TaskIdentifierConfig
from models.workspace import Workspace
from tests._auth_harness import AuthHarness


class TaskIdentifierConfigTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.admin = self.client("root")
        self.alice = self.client("alice")

    def test_prefix_change_recomputes_existing_and_future_identifiers(self):
        first = create_item(self.db, creator="alice", title="旧任务")
        self.assertEqual(first.to_dict()["number"], 1)
        self.assertEqual(first.to_dict()["identifier"], "TASK-1")

        changed = self.admin.put("/api/admin/task-identifier-config", json={"prefix": "abc9"})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["prefix"], "ABC9")

        old_view = self.alice.get("/api/tasks").json()["tasks"]
        self.assertEqual(next(row for row in old_view if row["id"] == first.id)["identifier"],
                         f"ABC9-{first.id}")
        second = create_item(self.db, creator="alice", title="新任务")
        self.assertEqual(second.to_dict()["number"], 2)
        self.assertEqual(second.to_dict()["identifier"], "ABC9-2")

    def test_task_numbers_are_independent_per_workspace(self):
        first = create_item(self.db, creator="alice", title="默认空间任务")
        second_workspace = Workspace(name="研发", slug="engineering", description="",
                                     issue_prefix="ENG", issue_counter=0, created_by="alice")
        self.db.add(second_workspace)
        self.db.commit()

        second = create_item(self.db, creator="alice", title="研发空间任务",
                             workspace_id=second_workspace.id)
        self.assertEqual((first.number, first.to_dict()["identifier"]), (1, "TASK-1"))
        self.assertEqual((second.number, second.to_dict()["identifier"]), (1, "ENG-1"))

    def test_prefix_change_requires_admin_and_valid_prefix(self):
        forbidden = self.alice.put("/api/admin/task-identifier-config", json={"prefix": "ALICE"})
        self.assertEqual(forbidden.status_code, 403)
        for prefix in ("", "bad-prefix", "12345678901", "TASK 2"):
            response = self.admin.put("/api/admin/task-identifier-config", json={"prefix": prefix})
            self.assertEqual(response.status_code, 400, (prefix, response.text))

    def test_authenticated_users_can_read_current_prefix(self):
        response = self.alice.get("/api/admin/task-identifier-config")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["prefix"], "TASK")

    def test_task_creation_waits_for_prefix_update_and_uses_the_new_prefix(self):
        self.db.add(TaskIdentifierConfig(id=1, prefix="TASK", updated_by="root"))
        self.db.commit()
        writer = self.Session()
        creator = self.Session()
        prefix_lock_held = threading.Event()
        release_prefix_update = threading.Event()
        create_select_sent = threading.Event()
        creator_thread_id = None

        def observe_create_lock(_conn, _cursor, statement, _parameters, _context, _executemany):
            if (threading.get_ident() == creator_thread_id
                    and "task_identifier_configs" in statement.lower()):
                create_select_sent.set()

        event.listen(self.engine, "before_cursor_execute", observe_create_lock)
        try:
            def update_prefix():
                config = writer.query(TaskIdentifierConfig).filter_by(id=1).with_for_update().one()
                config.prefix = "NEXT"
                workspace = writer.query(Workspace).filter_by(slug="default").with_for_update().one()
                workspace.issue_prefix = "NEXT"
                prefix_lock_held.set()
                self.assertTrue(release_prefix_update.wait(5))
                writer.query(WorkItem).update(
                    {"identifier_prefix": "NEXT"}, synchronize_session=False)
                writer.commit()

            def create_task():
                nonlocal creator_thread_id
                creator_thread_id = threading.get_ident()
                return create_item(creator, creator="alice", title="并发新任务").to_dict()["identifier"]

            with ThreadPoolExecutor(max_workers=2) as pool:
                update_future = pool.submit(update_prefix)
                self.assertTrue(prefix_lock_held.wait(2))
                create_future = pool.submit(create_task)
                self.assertTrue(create_select_sent.wait(2))
                self.assertFalse(create_future.done())
                release_prefix_update.set()
                update_future.result(timeout=5)
                identifier = create_future.result(timeout=5)
            self.assertTrue(identifier.startswith("NEXT-"), identifier)
        finally:
            event.remove(self.engine, "before_cursor_execute", observe_create_lock)
            writer.close()
            creator.close()
