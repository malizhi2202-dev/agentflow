"""Mutica-visible task list multi-select and unset facet contract."""
import datetime
import unittest

from models.agent import Agent
from models.collab import WorkItem, WorkItemRun
from models.project import Project
from models.task_metadata import TaskLabel, WorkItemLabelLink
from services.collab_service import create_item
from tests._auth_harness import AuthHarness


class TaskQueryFilterParityTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.p1 = Project(owner_id="alice", name="Filter project A", visibility="private")
        self.p2 = Project(owner_id="alice", name="Filter project B", visibility="private")
        self.hidden_project = Project(owner_id="bob", name="Hidden filter project", visibility="private")
        self.db.add_all((self.p1, self.p2, self.hidden_project))
        self.db.flush()
        self.agent = Agent(owner_id="alice", name="Filter Agent", runtime="codex",
                           model_provider="openai", model_name="test", api_key_encrypted="",
                           status="standby", visibility="private")
        self.db.add(self.agent)
        self.db.flush()
        self.label_a = TaskLabel(scope_type="user", scope_id="alice", owner_id="alice",
                                 name="Filter A", normalized_name="filter-a")
        self.label_b = TaskLabel(scope_type="user", scope_id="alice", owner_id="alice",
                                 name="Filter B", normalized_name="filter-b")
        self.db.add_all((self.label_a, self.label_b))
        self.db.flush()

        self.rows = {}
        specs = [
            ("A first", "alice", "todo", "high", "member", "alice", self.p1.id, self.label_a.id),
            ("B second", "bob", "in_progress", "high", "agent", str(self.agent.id), self.p1.id, self.label_b.id),
            ("C third", "alice", "todo", "medium", "member", "bob", self.p2.id, self.label_a.id),
            ("D no assignee", "alice", "in_progress", "low", None, None, self.p1.id, self.label_b.id),
            ("E no project", "alice", "todo", "low", "member", "alice", None, None),
            ("F no project or assignee", "alice", "blocked", "medium", None, None, None, self.label_a.id),
        ]
        for title, creator, status, priority, assignee_kind, assignee_id, project_id, label_id in specs:
            item = create_item(
                self.db, creator=creator, title=title, status=status, triage_state="triaged",
                priority_level=priority, assignee_kind=assignee_kind, assignee_id=assignee_id,
                project_id=project_id,
            )
            self.rows[title] = item
            if label_id is not None:
                self.db.add(WorkItemLabelLink(
                    work_item_id=item.id, label_id=label_id, created_by="alice",
                ))

        hidden = create_item(
            self.db, creator="bob", title="Hidden task must not affect totals",
            status="todo", triage_state="triaged", priority_level="high",
            project_id=self.hidden_project.id,
        )
        self.rows["hidden"] = hidden
        self.db.commit()

    def task_ids(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        return [row["id"] for row in response.json()["tasks"]]

    def test_list_multi_value_facets_use_or_within_and_and_across_dimensions(self):
        params = [
            ("statuses", "todo"), ("statuses", "in_progress"),
            ("priorities", "high"),
            ("assignees", "member:alice"), ("assignees", f"agent:{self.agent.id}"),
            ("creators", "alice"), ("creators", "bob"),
            ("projects", str(self.p1.id)), ("projects", str(self.p2.id)),
            ("labels", str(self.label_a.id)), ("labels", str(self.label_b.id)),
            ("sort", "title"), ("direction", "asc"),
        ]
        payload = self.alice.get("/api/tasks", params=params)
        self.assertEqual(self.task_ids(payload), [self.rows["A first"].id, self.rows["B second"].id])
        self.assertEqual(payload.json()["total"], 2)

    def test_list_explicit_no_assignee_and_no_project_are_or_choices(self):
        with_no_assignee = self.alice.get("/api/tasks", params=[
            ("statuses", "in_progress"),
            ("assignees", f"agent:{self.agent.id}"), ("include_no_assignee", "true"),
            ("projects", str(self.p1.id)),
            ("sort", "title"), ("direction", "asc"),
        ])
        self.assertEqual(self.task_ids(with_no_assignee), [
            self.rows["B second"].id, self.rows["D no assignee"].id,
        ])
        self.assertEqual(with_no_assignee.json()["total"], 2)

        with_no_project = self.alice.get("/api/tasks", params=[
            ("statuses", "todo"), ("projects", str(self.p1.id)),
            ("include_no_project", "true"),
            ("sort", "title"), ("direction", "asc"),
        ])
        self.assertEqual(self.task_ids(with_no_project), [
            self.rows["A first"].id, self.rows["E no project"].id,
        ])
        self.assertEqual(with_no_project.json()["total"], 2)

    def test_multi_filter_total_and_page_window_count_only_authorized_matches(self):
        base = [
            ("statuses", "todo"), ("statuses", "in_progress"),
            ("priorities", "high"),
            ("assignees", "member:alice"), ("assignees", f"agent:{self.agent.id}"),
            ("creators", "alice"), ("creators", "bob"),
            ("projects", str(self.p1.id)), ("projects", str(self.p2.id)),
            ("labels", str(self.label_a.id)), ("labels", str(self.label_b.id)),
            ("sort", "title"), ("direction", "asc"), ("limit", "1"),
        ]
        first = self.alice.get("/api/tasks", params=[*base, ("offset", "0")])
        second = self.alice.get("/api/tasks", params=[*base, ("offset", "1")])
        self.assertEqual(first.json()["total"], 2)
        self.assertEqual(second.json()["total"], 2)
        self.assertEqual(self.task_ids(first), [self.rows["A first"].id])
        self.assertEqual(self.task_ids(second), [self.rows["B second"].id])
        self.assertNotIn(self.rows["hidden"].id, self.task_ids(first) + self.task_ids(second))

    def test_groups_and_facets_share_multi_filter_contract_and_reject_hidden_projects(self):
        common = [
            ("statuses", "todo"), ("statuses", "in_progress"), ("priorities", "high"),
            ("assignees", "member:alice"), ("assignees", f"agent:{self.agent.id}"),
            ("creators", "alice"), ("creators", "bob"),
            ("projects", str(self.p1.id)), ("projects", str(self.p2.id)),
            ("labels", str(self.label_a.id)), ("labels", str(self.label_b.id)),
        ]
        groups = self.alice.get("/api/tasks/groups", params=[("group_by", "status"), *common])
        self.assertEqual(groups.status_code, 200, groups.text)
        self.assertEqual(groups.json()["total"], 2)
        group_counts = {row["status"]: row["count"] for row in groups.json()["groups"]}
        self.assertEqual(group_counts["todo"], 1)
        self.assertEqual(group_counts["in_progress"], 1)

        facets = self.alice.get("/api/tasks/facets", params=common)
        self.assertEqual(facets.status_code, 200, facets.text)
        self.assertEqual(facets.json()["total"], 2)
        status_counts = {row["value"]: row["count"] for row in facets.json()["facets"]["status"]}
        self.assertEqual(status_counts["todo"], 1)
        self.assertEqual(status_counts["in_progress"], 1)

        hidden_project = self.alice.get("/api/tasks", params=[
            ("projects", str(self.p1.id)), ("projects", str(self.hidden_project.id)),
        ])
        self.assertEqual(hidden_project.status_code, 404, hidden_project.text)

    def test_created_and_updated_date_windows_are_utc_half_open_and_validated(self):
        self.rows["A first"].created_at = datetime.datetime(2026, 1, 1, 0, 0)
        self.rows["B second"].created_at = datetime.datetime(2026, 1, 1, 12, 0)
        self.rows["C third"].created_at = datetime.datetime(2026, 1, 2, 0, 0)
        self.rows["A first"].updated_at = datetime.datetime(2026, 1, 2, 0, 0)
        self.rows["B second"].updated_at = datetime.datetime(2026, 1, 2, 11, 59, 59)
        self.rows["C third"].updated_at = datetime.datetime(2026, 1, 2, 12, 0)
        self.db.commit()

        created = self.alice.get("/api/tasks", params=[
            ("date_field", "created_at"), ("date_start", "2026-01-01T20:00:00+08:00"),
            ("date_end", "2026-01-02T08:00:00+08:00"), ("sort", "title"), ("direction", "asc"),
        ])
        self.assertEqual(self.task_ids(created), [self.rows["B second"].id])
        common_created_window = [
            ("date_field", "created_at"), ("date_start", "2026-01-01T20:00:00+08:00"),
            ("date_end", "2026-01-02T08:00:00+08:00"),
        ]
        grouped = self.alice.get("/api/tasks/groups", params=[("group_by", "status"), *common_created_window])
        self.assertEqual(grouped.status_code, 200, grouped.text)
        self.assertEqual(grouped.json()["total"], 1)
        self.assertEqual({row["status"]: row["count"] for row in grouped.json()["groups"]}["in_progress"], 1)
        facets = self.alice.get("/api/tasks/facets", params=common_created_window)
        self.assertEqual(facets.status_code, 200, facets.text)
        self.assertEqual(facets.json()["total"], 1)
        self.assertEqual({row["value"]: row["count"] for row in facets.json()["facets"]["status"]}["in_progress"], 1)

        updated = self.alice.get("/api/tasks", params=[
            ("date_field", "updated_at"), ("date_start", "2026-01-02T00:00:00+00:00"),
            ("date_end", "2026-01-02T12:00:00+00:00"), ("sort", "title"), ("direction", "asc"),
        ])
        self.assertEqual(self.task_ids(updated), [self.rows["A first"].id, self.rows["B second"].id])

        for params in (
            [("date_field", "created_at"), ("date_start", "2026-01-01T00:00:00Z")],
            [("date_field", "created_at"), ("date_start", "2026-01-01T00:00:00"),
             ("date_end", "2026-01-02T00:00:00Z")],
            [("date_field", "created_at"), ("date_start", "2026-01-02T00:00:00Z"),
             ("date_end", "2026-01-01T00:00:00Z")],
            [("date_field", "due_date"), ("date_start", "2026-01-01T00:00:00Z"),
             ("date_end", "2026-01-02T00:00:00Z")],
        ):
            response = self.alice.get("/api/tasks", params=params)
            self.assertEqual(response.status_code, 400, response.text)

    def test_running_only_matches_active_agent_runs_and_composes_across_endpoints(self):
        empty = self.alice.get("/api/tasks", params={"running_only": "true"})
        self.assertEqual(self.task_ids(empty), [])
        self.assertEqual(empty.json()["total"], 0)

        running_item = self.rows["B second"]
        self.db.add(WorkItemRun(work_item_id=running_item.id, run_id="filter-running-agent",
                                agent_id=self.agent.id, status="running"))
        self.db.add(WorkItemRun(work_item_id=self.rows["A first"].id, run_id="filter-finished-agent",
                                agent_id=self.agent.id, status="succeeded"))
        self.db.commit()

        running = self.alice.get("/api/tasks", params=[("running_only", "true"),
                                                       ("statuses", "in_progress")])
        self.assertEqual(self.task_ids(running), [running_item.id])
        self.assertEqual(running.json()["total"], 1)
        excluded_status = self.alice.get("/api/tasks", params=[("running_only", "true"),
                                                                ("statuses", "todo")])
        self.assertEqual(excluded_status.json()["total"], 0)

        groups = self.alice.get("/api/tasks/groups", params=[
            ("group_by", "status"), ("running_only", "true"), ("statuses", "in_progress"),
        ])
        self.assertEqual(groups.status_code, 200, groups.text)
        self.assertEqual(groups.json()["total"], 1)
        self.assertEqual({row["status"]: row["count"] for row in groups.json()["groups"]}["in_progress"], 1)
        facets = self.alice.get("/api/tasks/facets", params=[
            ("running_only", "true"), ("statuses", "in_progress"),
        ])
        self.assertEqual(facets.status_code, 200, facets.text)
        self.assertEqual(facets.json()["total"], 1)

    def test_shared_sort_ties_use_created_at_then_id_and_keep_page_windows_contiguous(self):
        created = {
            "A first": datetime.datetime(2026, 11, 28, 0, 0),
            "B second": datetime.datetime(2026, 11, 27, 0, 0),
            "C third": datetime.datetime(2026, 11, 26, 0, 0),
            "D no assignee": datetime.datetime(2026, 11, 25, 0, 0),
            "E no project": datetime.datetime(2026, 11, 25, 0, 0),
            "F no project or assignee": datetime.datetime(2026, 11, 24, 0, 0),
        }
        for title, item in self.rows.items():
            if title == "hidden":
                continue
            item.created_at = created[title]
        self.rows["A first"].title = "Tie row"
        self.rows["C third"].title = "Tie row"
        self.rows["D no assignee"].title = "Equal creation tie"
        self.rows["E no project"].title = "Equal creation tie"
        self.rows["A first"].updated_at = datetime.datetime(2026, 11, 20, 0, 0)
        self.rows["C third"].updated_at = datetime.datetime(2026, 11, 20, 0, 0)
        self.rows["B second"].updated_at = datetime.datetime(2026, 11, 17, 0, 0)
        self.rows["D no assignee"].updated_at = datetime.datetime(2026, 11, 18, 0, 0)
        self.rows["E no project"].updated_at = datetime.datetime(2026, 11, 19, 0, 0)
        self.rows["F no project or assignee"].updated_at = datetime.datetime(2026, 11, 21, 0, 0)
        self.rows["A first"].position = 1
        self.rows["C third"].position = 1
        for title in ("B second", "D no assignee", "E no project", "F no project or assignee"):
            self.rows[title].position = 2
        self.db.commit()

        def assert_pages(sort, direction, expected, extra=()):
            collected = []
            for offset in range(0, len(expected), 2):
                response = self.alice.get("/api/tasks", params=[
                    ("sort", sort), ("direction", direction), ("limit", "2"), ("offset", str(offset)), *extra,
                ])
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["total"], len(expected))
                collected.extend(self.task_ids(response))
            self.assertEqual(collected, [self.rows[title].id for title in expected])

        assert_pages("title", "asc", [
            "B second", "E no project", "D no assignee", "F no project or assignee", "A first", "C third",
        ])
        assert_pages("updated_at", "desc", [
            "F no project or assignee", "A first", "C third", "E no project", "D no assignee", "B second",
        ])
        assert_pages("priority_level", "asc", [
            "A first", "B second", "C third", "F no project or assignee", "E no project", "D no assignee",
        ])
        assert_pages("position", "asc", [
            "A first", "C third", "B second", "E no project", "D no assignee", "F no project or assignee",
        ])
