"""MySQL grouping catalogs and task group membership honor task visibility."""
import json
import datetime
import unittest

from models.teams import Team
from models.project import Project
from services.collab_service import create_item
from tests._auth_harness import AuthHarness


class TaskGroupingTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")

    def test_board_pages_keep_per_status_order_totals_and_visibility(self):
        for creator, stage, title in [('alice', 'todo', 'B'), ('alice', 'todo', 'A'),
                                      ('alice', 'done', 'C'), ('bob', 'todo', 'hidden')]:
            create_item(self.db, creator=creator, title=title).status = stage
        self.db.commit()
        params = {'board_pages': '{"todo":1}', 'limit': 1, 'sort': 'title', 'direction': 'asc'}
        response = self.alice.get('/api/tasks', params=params)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['status_totals'], {'todo': 2, 'done': 1})
        self.assertEqual(sorted(t['title'] for t in response.json()['tasks']), ['B', 'C'])
        self.assertEqual(self.alice.get('/api/tasks', params={'board_pages': '{"todo":-1}'}).status_code, 422)

    def test_status_group_catalog_and_group_rows_are_scoped_and_count_complete_membership(self):
        todo = create_item(self.db, creator="alice", title="visible todo")
        todo.status = "todo"
        doing = create_item(self.db, creator="alice", title="visible in progress")
        doing.status = "in_progress"
        hidden = create_item(self.db, creator="bob", title="hidden todo")
        hidden.status = "todo"
        self.db.commit()

        groups = self.alice.get("/api/tasks/groups", params={"group_by": "status", "limit": 50})
        self.assertEqual(groups.status_code, 200, groups.text)
        body = groups.json()
        self.assertEqual(body["total"], 2)
        self.assertEqual({row["key"]: row["count"] for row in body["groups"]}, {
            "backlog": 0,
            "todo": 1,
            "in_progress": 1,
            "in_review": 0,
            "blocked": 0,
            "done": 0,
            "cancelled": 0,
        })

        rows = self.alice.get("/api/tasks", params={
            "group_by": "status", "group_key": "todo", "limit": 50,
        })
        self.assertEqual(rows.status_code, 200, rows.text)
        self.assertEqual(rows.json()["total"], 1)
        self.assertEqual([row["id"] for row in rows.json()["tasks"]], [todo.id])

    def test_compound_swimlane_cell_query_filters_lane_and_status_before_count_and_pagination(self):
        project = Project(owner_id="alice", name="Project lane", visibility="private")
        self.db.add(project)
        self.db.flush()
        project_lane = []
        for index in range(15):
            item = create_item(self.db, creator="alice", title=f"project todo {index:02}")
            item.project_id = project.id
            item.status = "todo"
            item.position = index
            project_lane.append(item)
        project_other_status = create_item(self.db, creator="alice", title="project blocked")
        project_other_status.project_id = project.id
        project_other_status.status = "blocked"

        parent = create_item(self.db, creator="alice", title="parent lane")
        parent_child = create_item(self.db, creator="alice", title="parent todo")
        parent_child.parent_id = parent.id
        parent_child.status = "todo"
        parent_blocked = create_item(self.db, creator="alice", title="parent blocked")
        parent_blocked.parent_id = parent.id
        parent_blocked.status = "blocked"

        assignee_todo = create_item(self.db, creator="alice", title="assignee todo")
        assignee_todo.assignee_kind = "member"
        assignee_todo.assignee_id = "alice"
        assignee_todo.status = "todo"
        assignee_done = create_item(self.db, creator="alice", title="assignee done")
        assignee_done.assignee_kind = "member"
        assignee_done.assignee_id = "alice"
        assignee_done.status = "done"
        self.db.commit()

        cases = [
            ({"group_by": "project", "group_key": str(project.id), "status": "todo"},
             {"limit": 12, "offset": 12}, [item.id for item in reversed(project_lane[:3])], 15),
            ({"group_by": "parent", "group_key": str(parent.id), "status": "todo"},
             {"limit": 12, "offset": 0}, [parent_child.id], 1),
            ({"group_by": "assignee", "group_key": "member:alice", "status": "todo"},
             {"limit": 12, "offset": 0}, [assignee_todo.id], 1),
        ]
        for lane_params, page_params, expected_ids, expected_total in cases:
            with self.subTest(lane=lane_params["group_by"]):
                response = self.alice.get("/api/tasks", params={**lane_params, **page_params})
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                self.assertEqual(body["total"], expected_total)
                self.assertEqual([row["id"] for row in body["tasks"]], expected_ids)
                self.assertTrue(all(row["status"] == "todo" for row in body["tasks"]))

    def test_scheduled_filter_and_start_date_sort_match_mutica(self):
        early = create_item(self.db, creator="alice", title="early scheduled")
        early.start_date = datetime.date(2026, 3, 1)
        late = create_item(self.db, creator="alice", title="late scheduled")
        late.start_date = datetime.date(2026, 9, 1)
        due_only = create_item(self.db, creator="alice", title="due only")
        due_only.due_date = "2026-12-01"
        unscheduled = create_item(self.db, creator="alice", title="unscheduled")
        hidden = create_item(self.db, creator="bob", title="hidden scheduled")
        hidden.start_date = datetime.date(2026, 1, 1)
        self.db.commit()

        ascending = self.alice.get("/api/tasks", params={
            "scheduled": "true", "sort": "start_date", "direction": "asc", "limit": 20,
        })
        self.assertEqual(ascending.status_code, 200, ascending.text)
        self.assertEqual([row["id"] for row in ascending.json()["tasks"]], [
            early.id, late.id, due_only.id,
        ])
        self.assertNotIn(unscheduled.id, {row["id"] for row in ascending.json()["tasks"]})
        self.assertNotIn(hidden.id, {row["id"] for row in ascending.json()["tasks"]})

        descending = self.alice.get("/api/tasks", params={
            "scheduled": "true", "sort": "start_date", "direction": "desc", "limit": 20,
        })
        self.assertEqual(descending.status_code, 200, descending.text)
        self.assertEqual([row["id"] for row in descending.json()["tasks"]], [
            late.id, early.id, due_only.id,
        ])

        facets = self.alice.get("/api/tasks/facets", params={"scheduled": "true"})
        self.assertEqual(facets.status_code, 200, facets.text)
        self.assertEqual(facets.json()["total"], 3)
        groups = self.alice.get("/api/tasks/groups", params={
            "group_by": "status", "scheduled": "true",
        })
        self.assertEqual(groups.status_code, 200, groups.text)
        self.assertEqual(groups.json()["total"], 3)

    def test_parent_swimlane_groups_and_group_rows_follow_visible_task_scope(self):
        parent = create_item(self.db, creator="alice", title="Visible parent")
        child = create_item(self.db, creator="alice", title="Visible child")
        child.parent_id = parent.id
        standalone = create_item(self.db, creator="alice", title="No parent")
        hidden_parent = create_item(self.db, creator="bob", title="Private parent")
        hidden_child = create_item(self.db, creator="bob", title="Private child")
        hidden_child.parent_id = hidden_parent.id
        self.db.commit()

        catalog = self.alice.get("/api/tasks/groups", params={"group_by": "parent"})
        self.assertEqual(catalog.status_code, 200, catalog.text)
        groups = catalog.json()["groups"]
        self.assertEqual({row["key"]: row["count"] for row in groups}, {
            "__none__": 2,
            str(parent.id): 1,
        })
        self.assertEqual(next(row for row in groups if row["key"] == str(parent.id))["label"], "Visible parent")

        child_rows = self.alice.get("/api/tasks", params={
            "group_by": "parent", "group_key": str(parent.id),
        })
        self.assertEqual(child_rows.status_code, 200, child_rows.text)
        self.assertEqual([row["id"] for row in child_rows.json()["tasks"]], [child.id])

        root_rows = self.alice.get("/api/tasks", params={
            "group_by": "parent", "group_key": "__none__",
        })
        self.assertEqual(root_rows.status_code, 200, root_rows.text)
        self.assertEqual({row["id"] for row in root_rows.json()["tasks"]}, {parent.id, standalone.id})
        self.assertNotIn(hidden_parent.id, {row["id"] for row in child_rows.json()["tasks"]})

    def test_parent_swimlane_does_not_disclose_invisible_parent_title(self):
        alice_child = create_item(self.db, creator="alice", title="Visible child")
        hidden_parent = create_item(self.db, creator="bob", title="Private parent title")
        alice_child.parent_id = hidden_parent.id
        self.db.commit()

        catalog = self.alice.get("/api/tasks/groups", params={"group_by": "parent"})
        self.assertEqual(catalog.status_code, 200, catalog.text)
        row = next(row for row in catalog.json()["groups"] if row["key"] == str(hidden_parent.id))
        self.assertEqual(row["label"], "不可见父任务")
        self.assertNotIn("Private parent title", catalog.text)

    def test_group_catalog_rejects_unknown_and_private_property_groups(self):
        response = self.alice.get("/api/tasks/groups", params={"group_by": "made-up"})
        self.assertEqual(response.status_code, 400, response.text)

        bob = self.client("bob")
        private_task = create_item(self.db, creator="bob", title="private task")
        created = bob.post("/api/tasks/properties", json={
            "task_id": private_task.id,
            "name": "private grouping",
            "type": "select",
            "config": {"options": [{"id": "00000000-0000-4000-8000-000000000099", "name": "Private"}]},
        })
        self.assertEqual(created.status_code, 201, created.text)
        property_id = created.json()["property"]["id"]
        hidden = self.alice.get("/api/tasks/groups", params={"group_by": f"property:{property_id}"})
        self.assertEqual(hidden.status_code, 404, hidden.text)

    def test_select_property_groups_keep_option_order_zero_counts_and_unset(self):
        first = create_item(self.db, creator="alice", title="first option")
        second = create_item(self.db, creator="alice", title="same option")
        unset = create_item(self.db, creator="alice", title="unset option")
        option_a = "00000000-0000-4000-8000-000000000011"
        option_b = "00000000-0000-4000-8000-000000000012"
        created = self.alice.post("/api/tasks/properties", json={
            "task_id": first.id,
            "name": "risk",
            "type": "select",
            "config": {"options": [
                {"id": option_a, "name": "High"},
                {"id": option_b, "name": "Low"},
            ]},
        })
        self.assertEqual(created.status_code, 201, created.text)
        property_id = created.json()["property"]["id"]
        for task in (first, second):
            response = self.alice.put(f"/api/tasks/{task.id}/properties/{property_id}", json={"value": option_a})
            self.assertEqual(response.status_code, 200, response.text)

        group_by = f"property:{property_id}"
        response = self.alice.get("/api/tasks/groups", params={"group_by": group_by})
        self.assertEqual(response.status_code, 200, response.text)
        groups = response.json()["groups"]
        self.assertEqual([row["key"] for row in groups], [option_a, option_b, "__none__"])
        self.assertEqual([row["count"] for row in groups], [2, 0, 1])

        rows = self.alice.get("/api/tasks", params={"group_by": group_by, "group_key": option_a})
        self.assertEqual(rows.status_code, 200, rows.text)
        self.assertEqual({row["id"] for row in rows.json()["tasks"]}, {first.id, second.id})
        self.assertEqual(self.client("bob").get("/api/tasks/groups", params={
            "group_by": group_by,
        }).status_code, 404)

    def test_priority_groups_keep_all_buckets_and_filter_rows(self):
        high = create_item(self.db, creator="alice", title="high", priority=90)
        normal = create_item(self.db, creator="alice", title="normal", priority=50)
        low = create_item(self.db, creator="alice", title="low", priority=10)
        hidden = create_item(self.db, creator="bob", title="hidden high", priority=99)

        catalog = self.alice.get("/api/tasks/groups", params={"group_by": "priority"})
        self.assertEqual(catalog.status_code, 200, catalog.text)
        self.assertEqual([row["key"] for row in catalog.json()["groups"]], ["high", "normal", "low"])
        self.assertEqual([row["count"] for row in catalog.json()["groups"]], [1, 1, 1])

        rows = self.alice.get("/api/tasks", params={"group_by": "priority", "group_key": "normal"})
        self.assertEqual(rows.status_code, 200, rows.text)
        self.assertEqual([row["id"] for row in rows.json()["tasks"]], [normal.id])
        self.assertNotIn(hidden.id, {row["id"] for row in rows.json()["tasks"]})
        self.assertEqual(self.alice.get("/api/tasks", params={
            "group_by": "priority", "group_key": "urgent",
        }).status_code, 400)

    def test_label_groups_include_empty_visible_labels_and_unlabeled_tasks_without_leaking_scopes(self):
        labeled = create_item(self.db, creator="alice", title="labeled")
        unlabeled = create_item(self.db, creator="alice", title="unlabeled")
        unused_task = create_item(self.db, creator="alice", title="unused label scope")
        bob_task = create_item(self.db, creator="bob", title="bob private")
        first = self.alice.post("/api/tasks/labels", json={
            "task_id": labeled.id, "name": "bug", "color": "#cc2233",
        }).json()["label"]
        empty = self.alice.post("/api/tasks/labels", json={
            "task_id": unused_task.id, "name": "unused",
        }).json()["label"]
        self.assertEqual(self.alice.put(f"/api/tasks/{labeled.id}/labels", json={
            "label_ids": [first["id"]],
        }).status_code, 200)
        private = self.client("bob").post("/api/tasks/labels", json={
            "task_id": bob_task.id, "name": "private",
        }).json()["label"]

        catalog = self.alice.get("/api/tasks/groups", params={"group_by": "label"})
        self.assertEqual(catalog.status_code, 200, catalog.text)
        rows = catalog.json()["groups"]
        self.assertEqual([row["key"] for row in rows], [str(first["id"]), str(empty["id"]), "__none__"])
        self.assertEqual([row["count"] for row in rows], [1, 0, 2])
        self.assertEqual(rows[0]["label"], "bug")
        self.assertEqual(rows[0]["color"], "#cc2233")
        self.assertNotIn(str(private["id"]), {row["key"] for row in rows})

        grouped = self.alice.get("/api/tasks", params={
            "group_by": "label", "group_key": str(first["id"]),
        })
        self.assertEqual(grouped.status_code, 200, grouped.text)
        self.assertEqual([row["id"] for row in grouped.json()["tasks"]], [labeled.id])
        self.assertEqual(self.alice.get("/api/tasks", params={
            "group_by": "label", "group_key": str(private["id"]),
        }).status_code, 404)
        no_label = self.alice.get("/api/tasks", params={
            "group_by": "label", "group_key": "__none__",
        })
        self.assertEqual(no_label.status_code, 200, no_label.text)
        self.assertEqual({row["id"] for row in no_label.json()["tasks"]}, {unlabeled.id, unused_task.id})

    def test_facets_are_disjunctive_and_keep_other_filters(self):
        create_item(self.db, creator="alice", title="todo high", status="todo", priority=85)
        create_item(self.db, creator="alice", title="todo low", status="todo", priority=10)
        create_item(self.db, creator="alice", title="doing high", status="in_progress", priority=90)
        create_item(self.db, creator="bob", title="hidden todo high", status="todo", priority=99)

        response = self.alice.get("/api/tasks/facets", params={"status": "todo", "priority": "high"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual({row["value"]: row["count"] for row in body["facets"]["status"]}, {
            "backlog": 0, "todo": 1, "in_progress": 1, "in_review": 0,
            "blocked": 0, "done": 0, "cancelled": 0,
        })
        self.assertEqual({row["value"]: row["count"] for row in body["facets"]["priority"]}, {
            "high": 1, "normal": 0, "low": 1,
        })
        self.assertEqual(body["facets"]["creator"], [{"value": "alice", "count": 1}])

    def test_select_property_facet_omits_its_own_filter_and_respects_scope(self):
        first = create_item(self.db, creator="alice", title="first")
        second = create_item(self.db, creator="alice", title="second")
        unset = create_item(self.db, creator="alice", title="unset")
        option_a = "00000000-0000-4000-8000-000000000021"
        option_b = "00000000-0000-4000-8000-000000000022"
        created = self.alice.post("/api/tasks/properties", json={
            "task_id": first.id, "name": "risk level", "type": "select",
            "config": {"options": [{"id": option_a, "name": "A"}, {"id": option_b, "name": "B"}]},
        })
        self.assertEqual(created.status_code, 201, created.text)
        property_id = created.json()["property"]["id"]
        self.alice.put(f"/api/tasks/{first.id}/properties/{property_id}", json={"value": option_a})
        self.alice.put(f"/api/tasks/{second.id}/properties/{property_id}", json={"value": option_b})

        response = self.alice.get("/api/tasks/facets", params={
            "properties": json.dumps({str(property_id): [option_a]}),
        })
        self.assertEqual(response.status_code, 200, response.text)
        facet = next(row for row in response.json()["facets"]["property"] if row["property_id"] == property_id)
        self.assertEqual([row["count"] for row in facet["values"]], [1, 1, 1])
        self.assertEqual(response.json()["total"], 1)
        self.assertIsNotNone(unset)

    def test_personal_property_unset_facet_excludes_visible_team_tasks(self):
        personal = create_item(self.db, creator="alice", title="personal property task")
        team = Team(slug="facet-scope-team", name="Facet scope", owner_user_id="alice")
        self.db.add(team)
        self.db.commit()
        team_task = create_item(self.db, creator="alice", title="team task")
        team_task.team_id = str(team.id)
        self.db.commit()

        created = self.alice.post("/api/tasks/properties", json={
            "task_id": personal.id, "name": "private note", "type": "text",
        })
        self.assertEqual(created.status_code, 201, created.text)
        property_id = created.json()["property"]["id"]
        saved = self.alice.put(f"/api/tasks/{personal.id}/properties/{property_id}", json={"value": "set"})
        self.assertEqual(saved.status_code, 200, saved.text)

        facets = self.alice.get("/api/tasks/facets")
        self.assertEqual(facets.status_code, 200, facets.text)
        facet = next(row for row in facets.json()["facets"]["property"]
                     if row["property_id"] == property_id)
        unset = next(row for row in facet["values"] if row.get("value_state") == "unset")
        self.assertEqual(unset["count"], 0)

        filtered = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(property_id): ["__none__"]}),
        })
        self.assertEqual(filtered.status_code, 200, filtered.text)
        self.assertEqual(filtered.json()["total"], 0)
        self.assertNotIn(team_task.id, {row["id"] for row in filtered.json()["tasks"]})

