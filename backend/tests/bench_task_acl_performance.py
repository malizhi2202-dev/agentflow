"""Reproducible T14 task API performance probe on random disposable MySQL schemas.

Run with: python scripts/run_backend_mysql_tests.py -m unittest tests.bench_task_acl_performance
This is a reporting probe, not a timing assertion. It never connects to a non-af_test schema.
"""
from __future__ import annotations

import json
import os
import statistics
import tempfile
import time
import unittest
from unittest.mock import patch

from sqlalchemy import event, text
from sqlalchemy.orm import sessionmaker

import auth
import config
import database
import migrations
from models import Base
from models.collab import WorkItem
from models.project import Project
from models.teams import Team, TeamMember
from models.workspace import WorkspaceMember
from passwords import hash_password
from services import cluster_store, runtime_tracer, session_service, user_store
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection


class TaskAclPerformanceProbe(unittest.TestCase):
    """Populate 5k then 50k tasks and report SQL/API observations by ACL shape."""

    def setUp(self):  # noqa: N802
        self.database_context = disposable_mysql_database()
        self.engine = self.database_context.__enter__()
        Base.metadata.create_all(bind=self.engine)
        migration_conn = MySQLConnection(self.engine.raw_connection())
        try:
            migrations.apply_migrations(migration_conn, "mysql")
        finally:
            migration_conn.close()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        with self.Session.begin() as db:
            db.add_all([
                WorkspaceMember(workspace_id=1, user_id="alice", role="owner"),
                WorkspaceMember(workspace_id=1, user_id="bob", role="member"),
            ])
        self.tmp = tempfile.TemporaryDirectory()
        self.users_file = os.path.join(self.tmp.name, "users.json")
        users = []
        for uid, role in (("root", "admin"), ("alice", "member"), ("bob", "member")):
            users.append({"id": uid, "name": uid, "role": role,
                          "password_hash": hash_password("correct-horse-battery-staple"),
                          "must_change_password": False, "project_ids": [],
                          "custom_permissions": [], "active": True})
        with open(self.users_file, "w", encoding="utf-8") as handle:
            json.dump({"users": users}, handle)
        self.patchers = [
            patch.object(auth, "_users_file", return_value=self.users_file),
            patch.object(auth, "_audit_file", return_value=os.path.join(self.tmp.name, "audit.jsonl")),
            patch.object(session_service, "SessionLocal", self.Session),
            patch.object(cluster_store, "SessionLocal", self.Session),
            patch.object(user_store, "SessionLocal", self.Session),
            patch.object(database, "SessionLocal", self.Session),
            patch.object(runtime_tracer, "SessionLocal", self.Session),
            patch.object(config, "DEPLOY_MODE", "localhost"),
            patch.object(config, "AUTH_DEBUG_HEADER_ENABLED", False),
        ]
        for patcher in self.patchers:
            patcher.start()
        from database import get_db
        from fastapi.testclient import TestClient
        from main import app

        def override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        self.app = app
        self.get_db = get_db
        app.dependency_overrides[get_db] = override_db
        self.clients = {}
        for uid in ("alice", "bob"):
            client = TestClient(app, client=("127.0.0.1", 50000))
            response = client.post("/api/auth/login", json={
                "user_id": uid, "password": "correct-horse-battery-staple",
            })
            self.assertEqual(response.status_code, 200, response.text)
            self.clients[uid] = client
        self.report = []

    def tearDown(self):  # noqa: N802
        self.app.dependency_overrides.pop(self.get_db, None)
        for patcher in reversed(self.patchers):
            patcher.stop()
        self.tmp.cleanup()
        self.engine.dispose()
        self.database_context.__exit__(None, None, None)

    def _seed_projects(self):
        with self.Session.begin() as db:
            high = Project(owner_id="alice", name="high-visible-project")
            low = Project(owner_id="bob", name="low-visible-project")
            high_team = Team(slug="bench-high-team", name="High ACL team", owner_user_id="other")
            low_team = Team(slug="bench-low-team", name="Low ACL team", owner_user_id="other")
            db.add_all([high, low, high_team, low_team])
            db.flush()
            db.add_all([
                TeamMember(team_id=high_team.id, user_id="bob", role="member"),
                TeamMember(team_id=low_team.id, user_id="alice", role="member"),
            ])
            return high.id, low.id, high_team.id, low_team.id

    def _seed_tasks(self, start: int, count: int, high_project: int, low_project: int,
                    high_team: int, low_team: int):
        """Seed with executemany; 80% Alice-visible, 1% Bob-visible in default ACL."""
        now = "2026-11-18 10:00:00"
        rows = []
        for offset in range(count):
            n = start + offset
            # Default ACL: Alice sees 80% by creator; Bob sees 1% by creator.
            if n % 100 == 89:
                creator, assignee, project = "bob", None, low_project
            elif n % 10 < 8:
                # Keep project ACL aligned with the task's intended principal;
                # project membership must not turn the low-visibility cohort public.
                creator, assignee = "alice", None
                project = high_project if n % 5 == 0 else None
            else:
                creator, assignee, project = "other", None, None
            team_id = None
            if n % 100 == 99:
                # Team-assigned tasks have no project and should be visible to
                # a Team member via the item ACL, independently of creator ACL.
                creator, project = "other", None
                team_id = str(high_team if n % 1000 < 100 else low_team)
            rows.append({
                "workspace_id": 1, "number": n + 1, "identifier_prefix": "TASK",
                "title": f"bench task {n}", "description": "synthetic acceptance row",
                "creator_id": creator, "assignee_kind": "member" if assignee else None,
                "assignee_id": assignee, "project_id": project,
                "team_id": team_id, "status": ("todo" if n % 2 else "in_progress"),
                "triage_state": "triaged", "priority": 50,
                "priority_level": "medium", "revision": 1,
                "evidence_json": "[]", "evidence_warned": 0,
                "originator_id": creator, "accountable_id": creator,
                "created_at": now, "updated_at": now,
                "due_date": "2026-12-18" if n % 2 else None,
            })
        with self.engine.begin() as conn:
            conn.execute(WorkItem.__table__.insert(), rows)

    def _team_acl_probe(self, team_id: int):
        with self.engine.connect() as conn:
            task_id, title = conn.execute(text(
                "SELECT id, title FROM work_items WHERE team_id = :team_id ORDER BY id LIMIT 1"
            ), {"team_id": str(team_id)}).one()
        detail = self.clients["bob"].get(f"/api/tasks/{task_id}")
        listed, _elapsed, _statements = self._request("bob", "/api/tasks", {"q": title, "limit": 10})
        listed_ids = {row["id"] for row in listed["tasks"]}
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertIn(task_id, listed_ids)
        print("TASK_ACL_TEAM_PROBE " + json.dumps({
            "task_id": task_id, "member": "bob", "detail_status": detail.status_code,
            "appears_in_filtered_list": task_id in listed_ids,
            "list_total": listed["total"],
            "observation": "Team-member detail visibility compared with a title-filtered list query",
        }, sort_keys=True))

    def _request(self, uid, path, params):
        statements = []
        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().lower().startswith("select"):
                statements.append(statement)
        event.listen(self.engine, "before_cursor_execute", record)
        started = time.perf_counter()
        try:
            response = self.clients[uid].get(path, params=params)
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            event.remove(self.engine, "before_cursor_execute", record)
        self.assertEqual(response.status_code, 200, response.text[:500])
        return response.json(), elapsed_ms, statements

    def _explain(self, uid, params):
        # Capture the endpoint's actual page SELECT after SQLAlchemy compilation.
        statements = []
        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            low = statement.lower()
            if low.lstrip().startswith("select") and "from work_items" in low and "limit" in low:
                statements.append((statement, _parameters))
        event.listen(self.engine, "before_cursor_execute", record)
        try:
            self.clients[uid].get("/api/tasks", params=params)
        finally:
            event.remove(self.engine, "before_cursor_execute", record)
        page = next(((sql, params) for sql, params in statements
                     if "count(" not in sql.lower()), None)
        if not page:
            return "page SELECT not captured"
        sql, parameters = page
        # EXPLAIN with the exact bound parameters; SQLAlchemy's MySQL driver accepts positional tuples.
        with self.engine.connect() as conn:
            result = conn.exec_driver_sql("EXPLAIN " + sql, parameters).mappings().all()
            actual = conn.exec_driver_sql("EXPLAIN ANALYZE " + sql, parameters).scalar_one()
        return {
            "estimated": [{key: row.get(key) for key in ("table", "type", "key", "rows", "Extra")}
                          for row in result if row.get("table") == "work_items"],
            "actual": actual,
        }

    def _measure(self, size, uid, scope, filters):
        params = {"limit": 50, **filters}
        requests = [
            ("list", "/api/tasks", params),
            ("groups", "/api/tasks/groups", {**params, "group_by": "status"}),
            ("facets", "/api/tasks/facets", params),
        ]
        for label, path, query in requests:
            durations, counts = [], []
            for _ in range(3):
                body, elapsed, statements = self._request(uid, path, query)
                durations.append(round(elapsed, 2))
                counts.append(len(statements))
            total = body.get("total")
            row = {"size": size, "user": uid, "visibility": scope,
                   "filters": filters, "endpoint": label, "total": total,
                   "query_counts": counts, "elapsed_ms": durations,
                   "median_ms": round(statistics.median(durations), 2)}
            self.report.append(row)
            print("TASK_ACL_BENCH " + json.dumps(row, sort_keys=True))
        plans = {
            "default": self._explain(uid, {"limit": 50}),
            "filtered": self._explain(uid, params),
        }
        print("TASK_ACL_EXPLAIN " + json.dumps({"size": size, "user": uid,
              "visibility": scope, "plans": plans}, sort_keys=True, default=str))

    def test_acl_list_groups_facets_5k_50k(self):
        high_project, low_project, high_team, low_team = self._seed_projects()
        self._seed_tasks(0, 5000, high_project, low_project, high_team, low_team)
        visibility = {}
        for uid in ("alice", "bob"):
            body, _elapsed, _statements = self._request(uid, "/api/tasks", {"limit": 1})
            visibility[uid] = body["total"]
        self.assertGreaterEqual(visibility["alice"] / 5000, 0.80)
        self.assertLess(visibility["alice"] / 5000, 0.82)
        self.assertGreaterEqual(visibility["bob"] / 5000, 0.01)
        self.assertLess(visibility["bob"] / 5000, 0.012)
        print("TASK_ACL_VISIBILITY " + json.dumps({"size": 5000, "visible": visibility,
              "ratios": {uid: count / 5000 for uid, count in visibility.items()}}, sort_keys=True))
        self._team_acl_probe(high_team)
        # Default owner/assignee ACL yields intentionally high and low visible ratios.
        self._measure(5000, "alice", "high-visible-default", {"status": "todo", "scheduled": "true"})
        self._measure(5000, "bob", "low-visible-default", {"status": "todo", "scheduled": "true"})
        self._measure(5000, "alice", "high-volume-project", {
            "project_id": high_project, "status": "todo", "scheduled": "true",
        })
        self._measure(5000, "bob", "low-volume-project", {
            "project_id": low_project, "status": "todo", "scheduled": "true",
        })
        self._seed_tasks(5000, 45000, high_project, low_project, high_team, low_team)
        self._measure(50000, "alice", "high-visible-default", {"status": "todo", "scheduled": "true"})
        self._measure(50000, "bob", "low-visible-default", {"status": "todo", "scheduled": "true"})
        self._measure(50000, "alice", "high-volume-project", {
            "project_id": high_project, "status": "todo", "scheduled": "true",
        })
        self._measure(50000, "bob", "low-volume-project", {
            "project_id": low_project, "status": "todo", "scheduled": "true",
        })


if __name__ == "__main__":
    unittest.main()
