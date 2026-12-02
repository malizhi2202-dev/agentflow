"""Five-level task priority parity with the legacy numeric API kept intact."""
from __future__ import annotations

import unittest

from tests._auth_harness import AuthHarness


class TaskPriorityApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")

    def _create(self, title: str, **fields) -> dict:
        response = self.alice.post("/api/tasks", json={"title": title, **fields})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["task"]

    def test_five_levels_round_trip_and_legacy_numeric_writes_remain_compatible(self):
        urgent = self._create("urgent", priority_level="urgent")
        none = self._create("none", priority_level="none")
        legacy = self._create("legacy high", priority=72)

        self.assertEqual((urgent["priority_level"], urgent["priority"]), ("urgent", 100))
        self.assertEqual((none["priority_level"], none["priority"]), ("none", 50))
        self.assertEqual((legacy["priority_level"], legacy["priority"]), ("high", 72))

        updated_legacy = self.alice.put(f"/api/tasks/{legacy['id']}", json={"priority": 20})
        self.assertEqual(updated_legacy.status_code, 200, updated_legacy.text)
        self.assertEqual(updated_legacy.json()["task"]["priority_level"], "low")

        updated_level = self.alice.put(f"/api/tasks/{legacy['id']}", json={"priority_level": "medium"})
        self.assertEqual(updated_level.status_code, 200, updated_level.text)
        self.assertEqual(updated_level.json()["task"]["priority"], 50)

    def test_exact_level_filter_facet_and_groups_include_all_five_values(self):
        rows = {level: self._create(level, priority_level=level)
                for level in ("urgent", "high", "medium", "low", "none")}

        exact = self.alice.get("/api/tasks", params={"priority_level": "urgent"})
        self.assertEqual(exact.status_code, 200, exact.text)
        self.assertEqual([row["id"] for row in exact.json()["tasks"]], [rows["urgent"]["id"]])

        catalog = self.alice.get("/api/tasks/groups", params={"group_by": "priority_level"})
        self.assertEqual(catalog.status_code, 200, catalog.text)
        self.assertEqual([row["key"] for row in catalog.json()["groups"]],
                         ["urgent", "high", "medium", "low", "none"])
        self.assertEqual([row["count"] for row in catalog.json()["groups"]], [1, 1, 1, 1, 1])

        medium_group = self.alice.get("/api/tasks", params={
            "group_by": "priority_level", "group_key": "medium",
        })
        self.assertEqual(medium_group.status_code, 200, medium_group.text)
        self.assertEqual([row["id"] for row in medium_group.json()["tasks"]], [rows["medium"]["id"]])

        facets = self.alice.get("/api/tasks/facets")
        self.assertEqual(facets.status_code, 200, facets.text)
        counts = {row["value"]: row["count"] for row in facets.json()["facets"]["priority_level"]}
        self.assertTrue(all(counts.get(level) == 1 for level in rows))

    def test_old_priority_filter_and_group_still_use_legacy_numeric_ranges(self):
        urgent = self._create("urgent", priority_level="urgent")
        high = self._create("high", priority_level="high")
        medium = self._create("medium", priority_level="medium")

        filtered = self.alice.get("/api/tasks", params={"priority": "high"})
        self.assertEqual(filtered.status_code, 200, filtered.text)
        self.assertEqual({row["id"] for row in filtered.json()["tasks"]}, {urgent["id"], high["id"]})

        grouped = self.alice.get("/api/tasks", params={"group_by": "priority", "group_key": "normal"})
        self.assertEqual(grouped.status_code, 200, grouped.text)
        self.assertEqual([row["id"] for row in grouped.json()["tasks"]], [medium["id"]])

    def test_invalid_level_and_batch_level_update(self):
        invalid = self.alice.post("/api/tasks", json={"title": "invalid", "priority_level": "critical"})
        self.assertEqual(invalid.status_code, 400, invalid.text)

        task = self._create("batch")
        batch = self.alice.post("/api/tasks/batch", json={
            "ids": [task["id"]], "updates": {"priority_level": "urgent"},
        })
        self.assertEqual(batch.status_code, 200, batch.text)
        self.assertEqual(batch.json()["tasks"][0]["priority_level"], "urgent")

    def test_new_tasks_default_to_none_in_api_and_internal_creation(self):
        from services import collab_service

        api_task = self._create("API default")
        internal_default = collab_service.create_item(
            self.db, creator="alice", title="internal default",
        )
        internal_medium = collab_service.create_item(
            self.db, creator="alice", title="explicit numeric medium", priority=50,
        )
        self.assertEqual((api_task["priority_level"], api_task["priority"]), ("none", 50))
        self.assertEqual((internal_default.priority_level, internal_default.priority), ("none", 50))
        self.assertEqual((internal_medium.priority_level, internal_medium.priority), ("medium", 50))


class TaskPriorityMigrationTests(unittest.TestCase):
    def test_legacy_numeric_buckets_backfill_without_fabricating_urgent_or_none(self):
        from sqlalchemy import text
        from tests._mysql_harness import disposable_mysql_database
        import migrations

        with disposable_mysql_database() as engine:
            with engine.begin() as connection:
                connection.execute(text(
                    "CREATE TABLE work_items ("
                    "id INT PRIMARY KEY, priority INT NOT NULL DEFAULT 50, "
                    "status VARCHAR(24) NOT NULL)"
                ))
                connection.execute(text(
                    "INSERT INTO work_items (id, priority, status) VALUES "
                    "(1, 100, 'todo'), (2, 70, 'todo'), (3, 69, 'todo'), "
                    "(4, 30, 'todo'), (5, 29, 'todo'), (6, 0, 'todo')"
                ))
                conn = connection.connection
                migration = next(row[2] for row in migrations.MIGRATIONS
                                 if row[0] == "104_task_priority_level")
                migration(conn, "mysql")
                rows = connection.execute(text(
                    "SELECT id, priority, priority_level FROM work_items ORDER BY id"
                )).all()
                self.assertEqual(rows, [
                    (1, 100, "high"), (2, 70, "high"), (3, 69, "medium"),
                    (4, 30, "medium"), (5, 29, "low"), (6, 0, "low"),
                ])
                migration(conn, "mysql")
                self.assertEqual(connection.execute(text(
                    "SELECT priority_level FROM work_items WHERE id=1"
                )).scalar_one(), "high")
