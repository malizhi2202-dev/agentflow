"""Task revision snapshots and optimistic-concurrency API contract."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from sqlalchemy.orm.exc import StaleDataError

from models.collab import WorkItem
from tests._auth_harness import AuthHarness


class TaskRevisionApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")

    def _create(self, title: str = "revision task") -> dict:
        response = self.alice.post("/api/tasks", json={"title": title})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["task"]

    def test_task_revision_starts_at_one_and_advances_on_each_mutation_path(self):
        task = self._create()
        self.assertEqual(task.get("revision"), 1)

        updated = self.alice.put(f"/api/tasks/{task['id']}", json={
            "title": "edited", "expected_revision": 1,
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["task"]["revision"], 2)

        moved = self.alice.post(f"/api/tasks/{task['id']}/status", json={
            "status": "todo", "expected_revision": 2,
        })
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()["task"]["revision"], 3)

        triaged = self.alice.post(f"/api/tasks/{task['id']}/triage", json={
            "triage_state": "triaged", "expected_revision": 3,
        })
        self.assertEqual(triaged.status_code, 200, triaged.text)
        self.assertEqual(triaged.json()["task"]["revision"], 4)

        assigned = self.alice.post(f"/api/tasks/{task['id']}/assign", json={
            "assignee_kind": "member", "assignee_id": "root", "start": False,
            "expected_revision": 4,
        })
        self.assertEqual(assigned.status_code, 200, assigned.text)
        self.assertEqual(assigned.json()["task"]["revision"], 5)

    def test_stale_expected_revision_returns_conflict_without_overwriting(self):
        task = self._create()
        first = self.alice.put(f"/api/tasks/{task['id']}", json={
            "title": "newer value", "expected_revision": 1,
        })
        self.assertEqual(first.status_code, 200, first.text)

        stale = self.alice.put(f"/api/tasks/{task['id']}", json={
            "title": "stale value", "expected_revision": 1,
        })
        self.assertEqual(stale.status_code, 409, stale.text)
        current = self.alice.get(f"/api/tasks/{task['id']}")
        self.assertEqual(current.status_code, 200, current.text)
        self.assertEqual(current.json()["task"]["title"], "newer value")
        self.assertEqual(current.json()["task"]["revision"], 2)

    def test_revision_is_optimistic_lock_for_non_api_orm_writers(self):
        task = self._create()
        first = self.Session()
        second = self.Session()
        try:
            stale_copy = first.get(WorkItem, task["id"])
            current_copy = second.get(WorkItem, task["id"])
            current_copy.title = "committed first"
            second.commit()

            stale_copy.description = "must not overwrite a newer snapshot"
            with self.assertRaises(StaleDataError):
                first.commit()
            first.rollback()
            persisted = second.get(WorkItem, task["id"])
            self.assertEqual(persisted.title, "committed first")
            self.assertEqual(persisted.description, "")
        finally:
            first.close()
            second.close()

    def test_concurrent_write_between_read_and_commit_returns_http_409(self):
        from routes import tasks_api

        task = self._create("race task")
        original_visible = tasks_api._visible

        def read_then_concurrent_write(db, user, task_id):
            item = original_visible(db, user, task_id)
            other = self.Session()
            try:
                concurrent = other.get(WorkItem, task_id)
                concurrent.title = "saved concurrently"
                other.commit()
            finally:
                other.close()
            return item

        with patch("routes.tasks_api._visible", side_effect=read_then_concurrent_write):
            response = self.alice.put(f"/api/tasks/{task['id']}", json={
                "title": "stale overwrite", "expected_revision": 1,
            })
        self.assertEqual(response.status_code, 409, response.text)
        current = self.alice.get(f"/api/tasks/{task['id']}").json()["task"]
        self.assertEqual((current["title"], current["revision"]), ("saved concurrently", 2))

    def test_two_concurrent_http_writers_with_same_revision_have_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        from routes import tasks_api

        task = self._create("two HTTP writers")
        other_client = self.client("alice")
        both_read = Barrier(2)
        original_visible = tasks_api._visible

        def hold_after_read(db, user, task_id):
            item = original_visible(db, user, task_id)
            if task_id == task["id"]:
                both_read.wait(timeout=10)
            return item

        def update(client, title):
            return client.put(f"/api/tasks/{task['id']}", json={
                "title": title, "expected_revision": 1,
            })

        with patch("routes.tasks_api._visible", side_effect=hold_after_read):
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(
                    lambda args: update(*args),
                    [(self.alice, "HTTP writer A"), (other_client, "HTTP writer B")],
                ))

        self.assertEqual(sorted(response.status_code for response in responses), [200, 409])
        for response in responses:
            if response.status_code == 409:
                self.assertIn("任务已被其他操作更新", response.json()["detail"])

        current = self.alice.get(f"/api/tasks/{task['id']}").json()["task"]
        self.assertIn(current["title"], {"HTTP writer A", "HTTP writer B"})
        self.assertEqual(current["revision"], 2)

    def test_batch_expected_revisions_are_rechecked_after_prior_item_commit(self):
        from routes import tasks_api

        first = self._create("batch first")
        second = self._create("batch second")
        original_notify = tasks_api.collab_service.notify
        raced = False

        def update_second_after_first_commit(db, item, *args, **kwargs):
            nonlocal raced
            if item.id == first["id"] and not raced:
                raced = True
                other = self.Session()
                try:
                    concurrent = other.get(WorkItem, second["id"])
                    concurrent.priority_level = "urgent"
                    concurrent.priority = 100
                    other.commit()
                finally:
                    other.close()
            return original_notify(db, item, *args, **kwargs)

        with patch("routes.tasks_api.collab_service.notify", side_effect=update_second_after_first_commit):
            response = self.alice.post("/api/tasks/batch", json={
                "ids": [first["id"], second["id"]],
                "updates": {"priority_level": "high"},
                "expected_revisions": {str(first["id"]): 1, str(second["id"]): 1},
            })

        self.assertTrue(raced)
        self.assertEqual(response.status_code, 409, response.text)
        current = self.alice.get(f"/api/tasks/{second['id']}").json()["task"]
        self.assertEqual((current["priority_level"], current["revision"]), ("urgent", 2))

        unchanged = self.alice.get(f"/api/tasks/{first['id']}").json()["task"]
        self.assertEqual((unchanged["priority_level"], unchanged["revision"]), ("none", 1))

    def test_batch_status_and_field_changes_are_published_together(self):
        from routes import tasks_api

        task = self._create("batch status and field")
        original_notify = tasks_api.collab_service.notify
        intermediate = []

        def inspect_after_status_commit(db, item, *args, **kwargs):
            if item.id == task["id"] and args and args[0] == "status":
                other = self.Session()
                try:
                    visible = other.get(WorkItem, task["id"])
                    intermediate.append((visible.status, visible.priority_level, visible.revision))
                finally:
                    other.close()
            return original_notify(db, item, *args, **kwargs)

        with patch("routes.tasks_api.collab_service.notify", side_effect=inspect_after_status_commit):
            response = self.alice.post("/api/tasks/batch", json={
                "ids": [task["id"]],
                "updates": {"status": "todo", "priority_level": "high"},
                "expected_revisions": {str(task["id"]): 1},
            })

        self.assertEqual(intermediate, [("backlog", "none", 1)])
        self.assertEqual(response.status_code, 200, response.text)
        current = self.alice.get(f"/api/tasks/{task['id']}").json()["task"]
        self.assertEqual((current["status"], current["priority_level"]), ("todo", "high"))
        self.assertGreater(current["revision"], 1)

    def test_legacy_update_without_revision_remains_compatible_but_advances_it(self):
        task = self._create()
        response = self.alice.put(f"/api/tasks/{task['id']}", json={"description": "legacy client"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["task"]["revision"], 2)

    def test_detaching_surviving_children_after_parent_delete_advances_child_revision(self):
        parent = self._create("parent")
        child_response = self.alice.post("/api/tasks", json={
            "title": "child", "parent_id": parent["id"],
        })
        self.assertEqual(child_response.status_code, 200, child_response.text)
        child = child_response.json()["task"]
        self.assertEqual(child["revision"], 1)

        deleted = self.alice.delete(f"/api/tasks/{parent['id']}")
        self.assertEqual(deleted.status_code, 204, deleted.text)
        current = self.alice.get(f"/api/tasks/{child['id']}").json()["task"]
        self.assertIsNone(current["parent_id"])
        self.assertEqual(current["revision"], 2)

    def test_label_and_property_value_writes_advance_task_revision_and_noops_do_not(self):
        task = self._create("metadata aggregate revision")
        label_response = self.alice.post("/api/tasks/labels", json={
            "task_id": task["id"], "name": "revision-label",
        })
        self.assertEqual(label_response.status_code, 201, label_response.text)
        label_id = label_response.json()["label"]["id"]

        attached = self.alice.put(f"/api/tasks/{task['id']}/labels", json={"label_ids": [label_id]})
        self.assertEqual(attached.status_code, 200, attached.text)
        current = self.alice.get(f"/api/tasks/{task['id']}").json()["task"]
        self.assertEqual(current["revision"], 2)

        repeated_attach = self.alice.put(f"/api/tasks/{task['id']}/labels", json={"label_ids": [label_id]})
        self.assertEqual(repeated_attach.status_code, 200, repeated_attach.text)
        self.assertEqual(self.alice.get(f"/api/tasks/{task['id']}").json()["task"]["revision"], 2)

        definition = self.alice.post("/api/tasks/properties", json={
            "task_id": task["id"], "name": "revision-score", "type": "number",
        })
        self.assertEqual(definition.status_code, 201, definition.text)
        property_id = definition.json()["property"]["id"]
        stored = self.alice.put(f"/api/tasks/{task['id']}/properties/{property_id}", json={"value": 7})
        self.assertEqual(stored.status_code, 200, stored.text)
        self.assertEqual(self.alice.get(f"/api/tasks/{task['id']}").json()["task"]["revision"], 3)

        duplicate_value = self.alice.put(f"/api/tasks/{task['id']}/properties/{property_id}", json={"value": 7})
        self.assertEqual(duplicate_value.status_code, 200, duplicate_value.text)
        self.assertEqual(self.alice.get(f"/api/tasks/{task['id']}").json()["task"]["revision"], 3)

        deleted = self.alice.delete(f"/api/tasks/{task['id']}/properties/{property_id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(self.alice.get(f"/api/tasks/{task['id']}").json()["task"]["revision"], 4)

        repeated_delete = self.alice.delete(f"/api/tasks/{task['id']}/properties/{property_id}")
        self.assertEqual(repeated_delete.status_code, 200, repeated_delete.text)
        self.assertEqual(self.alice.get(f"/api/tasks/{task['id']}").json()["task"]["revision"], 4)


class TaskRevisionMigrationTests(unittest.TestCase):
    def test_existing_tasks_start_at_revision_one_and_migration_is_idempotent(self):
        from sqlalchemy import text
        from tests._mysql_harness import disposable_mysql_database
        import migrations

        with disposable_mysql_database() as engine:
            with engine.begin() as connection:
                connection.execute(text(
                    "CREATE TABLE work_items (id INT PRIMARY KEY, title VARCHAR(255) NOT NULL)"
                ))
                connection.execute(text(
                    "INSERT INTO work_items (id, title) VALUES (1, 'legacy one'), (2, 'legacy two')"
                ))
                migration = next(row[2] for row in migrations.MIGRATIONS
                                 if row[0] == "105_task_revision")
                raw = connection.connection
                migration(raw, "mysql")
                self.assertEqual(connection.execute(text(
                    "SELECT id, revision FROM work_items ORDER BY id"
                )).all(), [(1, 1), (2, 1)])
                migration(raw, "mysql")
                self.assertEqual(connection.execute(text(
                    "SELECT COUNT(*) FROM work_items WHERE revision = 1"
                )).scalar_one(), 2)


if __name__ == "__main__":
    unittest.main()
