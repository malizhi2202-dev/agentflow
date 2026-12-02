"""MySQL task labels and typed properties enforce task/scope permissions."""
import unittest
import json
import re
from unittest.mock import patch

from sqlalchemy import event

from models.project import Project, ProjectMember
from models.task_metadata import TaskLabel, TaskPropertyDefinition, WorkItemLabelLink, WorkItemPropertyValue
from models.teams import Team, TeamMember
from services.collab_service import create_item
from services.task_metadata import available_scopes
from tests._auth_harness import AuthHarness


OPTION_ID = "00000000-0000-4000-8000-000000000001"


class TaskMetadataTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.task = create_item(self.db, creator="alice", title="metadata task")

    def create_property(self, name, prop_type, *, client=None, task_id=None, config=None):
        response = (client or self.alice).post("/api/tasks/properties", json={
            "task_id": task_id or self.task.id,
            "name": name,
            "type": prop_type,
            "config": config or {},
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["property"]

    def set_property(self, task, definition, value, *, client=None):
        response = (client or self.alice).put(
            f"/api/tasks/{task.id}/properties/{definition['id']}", json={"value": value},
        )
        self.assertEqual(response.status_code, 200, response.text)

    def use_repeatable_read_sessions(self):
        from sqlalchemy.orm import sessionmaker

        # Production leaves isolation at the MySQL server default. Exercise the
        # observed REPEATABLE READ behavior instead of the harness's RC setting.
        rr_engine = self.engine.execution_options(isolation_level="REPEATABLE READ")
        self.Session = sessionmaker(bind=rr_engine, autocommit=False, autoflush=False)

    def test_labels_are_scoped_attached_rendered_and_filterable(self):
        created = self.alice.post("/api/tasks/labels", json={
            "task_id": self.task.id, "name": "bug", "description": "缺陷", "color": "#C02040",
        })
        self.assertEqual(created.status_code, 201, created.text)
        label = created.json()["label"]
        self.assertEqual(label["color"], "#c02040")

        attach = self.alice.put(f"/api/tasks/{self.task.id}/labels", json={"label_ids": [label["id"]]})
        self.assertEqual(attach.status_code, 200, attach.text)
        task = self.alice.get(f"/api/tasks/{self.task.id}").json()["task"]
        self.assertTrue(task["metadata_scope_manageable"])
        self.assertEqual([row["name"] for row in task["labels"]], ["bug"])
        listed = self.alice.get("/api/tasks", params={"label_id": label["id"]})
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([row["id"] for row in listed.json()["tasks"]], [self.task.id])

        self.assertEqual(self.bob.get(f"/api/tasks/{self.task.id}").status_code, 404)
        self.assertEqual(self.bob.put(f"/api/tasks/{self.task.id}/labels", json={"label_ids": []}).status_code, 404)

    def test_task_list_fetches_labels_in_one_query_and_keeps_each_task_scope(self):
        project = Project(owner_id="alice", name="label scope project")
        self.db.add(project)
        self.db.flush()
        project_task = create_item(self.db, creator="alice", title="project task",
                                   project_id=project.id)
        private_task = create_item(self.db, creator="alice", title="private task")
        second_private_task = create_item(self.db, creator="alice", title="second private task")
        self.db.commit()

        user_label = self.alice.post("/api/tasks/labels", json={
            "task_id": private_task.id, "name": "user label",
        }).json()["label"]
        project_label = self.alice.post("/api/tasks/labels", json={
            "task_id": project_task.id, "name": "project label",
        }).json()["label"]
        for task, label in ((private_task, user_label),
                            (second_private_task, user_label),
                            (project_task, project_label)):
            attached = self.alice.put(f"/api/tasks/{task.id}/labels", json={
                "label_ids": [label["id"]],
            })
            self.assertEqual(attached.status_code, 200, attached.text)

        # A malformed cross-scope legacy link must not make another scope's label
        # appear on this task when the list response is built in bulk.
        from models.task_metadata import WorkItemLabelLink
        self.db.add(WorkItemLabelLink(
            work_item_id=private_task.id, label_id=project_label["id"], created_by="alice",
        ))
        self.db.commit()

        label_selects = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            lowered = statement.lower()
            if "select" in lowered and "task_labels" in lowered:
                label_selects.append(lowered)

        event.listen(self.engine, "before_cursor_execute", record)
        try:
            response = self.alice.get("/api/tasks", params={"limit": 50})
        finally:
            event.remove(self.engine, "before_cursor_execute", record)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(label_selects), 1, label_selects)
        labels_by_id = {row["id"]: row["labels"] for row in response.json()["tasks"]}
        self.assertEqual([row["name"] for row in labels_by_id[private_task.id]], ["user label"])
        self.assertEqual([row["name"] for row in labels_by_id[second_private_task.id]], ["user label"])
        self.assertEqual([row["name"] for row in labels_by_id[project_task.id]], ["project label"])
        self.assertEqual(labels_by_id[self.task.id], [])

    def test_task_list_resolves_shared_team_scopes_without_per_task_team_queries(self):
        team = Team(slug="label-page-team", name="Label page team", owner_user_id="alice",
                    legacy_squad_id=424242)
        self.db.add(team)
        self.db.commit()
        tasks = [
            create_item(self.db, creator="alice", title="team_id task one", team_id=str(team.id)),
            create_item(self.db, creator="alice", title="team_id task two", team_id=str(team.id)),
            create_item(self.db, creator="alice", title="team assignee task",
                        assignee_kind="team", assignee_id=str(team.id)),
            create_item(self.db, creator="alice", title="legacy squad task",
                        assignee_kind="squad", assignee_id=str(team.legacy_squad_id)),
        ]
        label = TaskLabel(scope_type="team", scope_id=str(team.id), owner_id="alice",
                          name="team label", normalized_name="team label")
        self.db.add(label)
        self.db.flush()
        self.db.add_all(WorkItemLabelLink(
            work_item_id=task.id, label_id=label.id, created_by="alice",
        ) for task in tasks)
        self.db.commit()

        team_scope_selects = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            lowered = statement.lower()
            if "select" in lowered and "teams" in lowered:
                team_scope_selects.append(lowered)

        event.listen(self.engine, "before_cursor_execute", record)
        try:
            response = self.alice.get("/api/tasks", params={"limit": 50})
        finally:
            event.remove(self.engine, "before_cursor_execute", record)

        self.assertEqual(response.status_code, 200, response.text)
        standalone_team_selects = [statement for statement in team_scope_selects
                                   if statement.lstrip().startswith("select teams.")]
        mapping_selects = [statement for statement in standalone_team_selects
                           if "where teams.id in (" in statement and "for update" not in statement]
        final_grant_locks = [statement for statement in standalone_team_selects
                             if "where teams.id in (" in statement and "for update" in statement]
        access_selects = [statement for statement in standalone_team_selects
                          if "where teams.owner_user_id" in statement]
        self.assertEqual(len(mapping_selects), 1, team_scope_selects)
        self.assertEqual(len(final_grant_locks), 1, team_scope_selects)
        # The page snapshots implicit grants before querying tasks, then locks
        # current grant rows before returning. These reads are page-level.
        self.assertEqual(len(access_selects), 3, team_scope_selects)
        task_rows = {row["id"]: row for row in response.json()["tasks"]}
        for task in tasks:
            self.assertEqual([row["name"] for row in task_rows[task.id]["labels"]],
                             ["team label"])

    def test_label_color_name_and_duplicate_validation(self):
        invalid = self.alice.post("/api/tasks/labels", json={
            "task_id": self.task.id, "name": "bad", "color": "red;url(javascript:alert(1))",
        })
        self.assertEqual(invalid.status_code, 400, invalid.text)
        payload = {"task_id": self.task.id, "name": "bug", "color": "abcdef"}
        self.assertEqual(self.alice.post("/api/tasks/labels", json=payload).status_code, 201)
        self.assertEqual(self.alice.post("/api/tasks/labels", json=payload).status_code, 409)

    def test_typed_select_property_round_trips_and_archived_definition_rejects_writes(self):
        created = self.alice.post("/api/tasks/properties", json={
            "task_id": self.task.id,
            "name": "区域",
            "type": "select",
            "description": "发布区域",
            "config": {"options": [
                {"id": OPTION_ID, "name": "灰度", "color": "#2474d2"},
                {"id": "00000000-0000-4000-8000-000000000002", "name": "正式", "color": "#14804a"},
            ]},
        })
        self.assertEqual(created.status_code, 201, created.text)
        prop = created.json()["property"]
        value = self.alice.put(f"/api/tasks/{self.task.id}/properties/{prop['id']}",
                               json={"value": OPTION_ID})
        self.assertEqual(value.status_code, 200, value.text)
        task = self.alice.get(f"/api/tasks/{self.task.id}").json()["task"]
        stored = next(row for row in task["properties"] if row["definition"]["id"] == prop["id"])
        self.assertEqual(stored["value"], OPTION_ID)
        self.assertEqual(stored["definition"]["type"], "select")

        invalid = self.alice.put(f"/api/tasks/{self.task.id}/properties/{prop['id']}",
                                 json={"value": "not-an-option"})
        self.assertEqual(invalid.status_code, 400, invalid.text)
        archive = self.alice.patch(f"/api/tasks/properties/{prop['id']}", json={"archived": True})
        self.assertEqual(archive.status_code, 200, archive.text)
        rejected = self.alice.put(f"/api/tasks/{self.task.id}/properties/{prop['id']}",
                                  json={"value": OPTION_ID})
        self.assertEqual(rejected.status_code, 409, rejected.text)
        retained = self.alice.get(f"/api/tasks/{self.task.id}").json()["task"]["properties"]
        self.assertEqual(next(row for row in retained if row["definition"]["id"] == prop["id"])["value"], OPTION_ID)

    def test_private_task_metadata_catalog_and_definition_are_not_visible_to_other_users(self):
        created = self.alice.post("/api/tasks/properties", json={
            "task_id": self.task.id, "name": "备注", "type": "text",
        })
        self.assertEqual(created.status_code, 201, created.text)
        prop_id = created.json()["property"]["id"]
        self.assertEqual(self.bob.get("/api/tasks/properties", params={"task_id": self.task.id}).status_code, 404)
        self.assertEqual(self.bob.patch(f"/api/tasks/properties/{prop_id}", json={"name": "越权"}).status_code, 404)

    def test_properties_filter_is_typed_or_within_property_and_and_across_properties(self):
        alpha = self.task
        beta = create_item(self.db, creator="alice", title="beta")
        gamma = create_item(self.db, creator="alice", title="gamma")
        number = self.create_property("score", "number")
        text = self.create_property("summary", "text")
        for item, score, summary in ((alpha, 3, "Release Alpha"),
                                     (beta, 5, "Draft Beta"),
                                     (gamma, 10, "Release Gamma")):
            self.set_property(item, number, score)
            self.set_property(item, text, summary)

        response = self.alice.get("/api/tasks", params={
            "properties": json.dumps({
                str(number["id"]): ["3", "10"],
                str(text["id"]): [{"op": "contains", "value": "release"}],
            }),
            "limit": 1,
            "offset": 1,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total"], 2)
        self.assertEqual(len(response.json()["tasks"]), 1)
        self.assertIn(response.json()["tasks"][0]["id"], {alpha.id, gamma.id})

        numeric_range = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(number["id"]): [{"op": "gt", "value": "4"}]}),
        })
        self.assertEqual(numeric_range.status_code, 200, numeric_range.text)
        self.assertEqual({row["id"] for row in numeric_range.json()["tasks"]}, {beta.id, gamma.id})

        nonfinite_equality = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(number["id"]): ["NaN"]}),
        })
        self.assertEqual(nonfinite_equality.status_code, 200, nonfinite_equality.text)
        self.assertEqual(nonfinite_equality.json()["total"], 0)

        invalid_operator = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(number["id"]): [{"op": "contains", "value": "1"}]}),
        })
        self.assertEqual(invalid_operator.status_code, 400, invalid_operator.text)

    def test_properties_filter_supports_date_comparison_and_unset(self):
        dated = self.task
        unset = create_item(self.db, creator="alice", title="unset")
        prop = self.create_property("ship date", "date")
        self.set_property(dated, prop, "2026-01-15")

        response = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(prop["id"]): [{"op": "before", "value": "2026-02-01"}]}),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()["tasks"]], [dated.id])

        response = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(prop["id"]): ["__none__"]}),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn(unset.id, {row["id"] for row in response.json()["tasks"]})
        self.assertNotIn(dated.id, {row["id"] for row in response.json()["tasks"]})

    def test_properties_filter_supports_checkbox_select_and_multi_select_equality(self):
        selected = self.task
        other = create_item(self.db, creator="alice", title="other")
        option_a = OPTION_ID
        option_b = "00000000-0000-4000-8000-000000000002"
        config = {"options": [
            {"id": option_a, "name": "A"},
            {"id": option_b, "name": "B"},
        ]}
        checkbox = self.create_property("ready", "checkbox")
        single = self.create_property("single", "select", config=config)
        multiple = self.create_property("multiple", "multi_select", config=config)
        self.set_property(selected, checkbox, True)
        self.set_property(other, checkbox, False)
        self.set_property(selected, single, option_b)
        self.set_property(other, single, option_a)
        self.set_property(selected, multiple, [option_a, option_b])
        self.set_property(other, multiple, [option_a])

        response = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(checkbox["id"]): ["true"]}),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()["tasks"]], [selected.id])

        response = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(single["id"]): [option_a, option_b]}),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual({row["id"] for row in response.json()["tasks"]}, {selected.id, other.id})

        response = self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(multiple["id"]): [option_b]}),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()["tasks"]], [selected.id])

    def test_property_sort_is_typed_sparse_values_last_and_rejects_archived(self):
        low = self.task
        high = create_item(self.db, creator="alice", title="high")
        missing = create_item(self.db, creator="alice", title="missing")
        prop = self.create_property("rank", "number")
        self.set_property(low, prop, 2)
        self.set_property(high, prop, 10)

        response = self.alice.get("/api/tasks", params={
            "sort": f"property:{prop['id']}", "direction": "asc",
        })
        self.assertEqual(response.status_code, 200, response.text)
        ids = [row["id"] for row in response.json()["tasks"]]
        self.assertLess(ids.index(low.id), ids.index(high.id))
        self.assertGreater(ids.index(missing.id), max(ids.index(low.id), ids.index(high.id)))

        option_a = OPTION_ID
        option_b = "00000000-0000-4000-8000-000000000002"
        select = self.create_property("ordered choice", "select", config={"options": [
            {"id": option_a, "name": "first"},
            {"id": option_b, "name": "second"},
        ]})
        self.set_property(low, select, option_b)
        self.set_property(high, select, option_a)
        response = self.alice.get("/api/tasks", params={
            "sort": f"property:{select['id']}", "direction": "asc",
        })
        self.assertEqual(response.status_code, 200, response.text)
        select_ids = [row["id"] for row in response.json()["tasks"]]
        self.assertLess(select_ids.index(high.id), select_ids.index(low.id))

        archived = self.alice.patch(f"/api/tasks/properties/{prop['id']}", json={"archived": True})
        self.assertEqual(archived.status_code, 200, archived.text)
        self.assertEqual(self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(prop["id"]): ["2"]}),
        }).status_code, 404)
        self.assertEqual(self.alice.get("/api/tasks", params={
            "sort": f"property:{prop['id']}",
        }).status_code, 404)

    def test_property_filter_and_sort_fail_closed_across_task_scopes(self):
        alice_prop = self.create_property("private", "text")
        bob_task = create_item(self.db, creator="bob", title="bob task")
        bob_prop = self.create_property("private", "text", client=self.bob, task_id=bob_task.id)
        self.set_property(bob_task, bob_prop, "secret", client=self.bob)

        # Simulate stale/corrupt cross-scope data. It must not make Alice's task
        # match a definition whose scope is Bob's private task catalog.
        self.db.add(WorkItemPropertyValue(
            work_item_id=self.task.id, property_id=bob_prop["id"],
            value_json='"secret"', updated_by="alice",
        ))
        self.db.commit()

        self.assertEqual(self.alice.get("/api/tasks", params={
            "properties": json.dumps({str(bob_prop["id"]): ["secret"]}),
        }).status_code, 404)
        self.assertEqual(self.alice.get("/api/tasks", params={
            "sort": f"property:{bob_prop['id']}",
        }).status_code, 404)

        response = self.client("root").get("/api/tasks", params={
            "properties": json.dumps({str(bob_prop["id"]): ["secret"]}),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()["tasks"]], [bob_task.id])
        self.assertNotEqual(alice_prop["id"], bob_prop["id"])

    def test_team_property_filter_does_not_match_corrupt_values_from_another_team(self):
        team_a = Team(slug="filter-scope-a", name="Scope A", owner_user_id="alice")
        team_b = Team(slug="filter-scope-b", name="Scope B", owner_user_id="root")
        self.db.add_all([team_a, team_b])
        self.db.commit()
        task_a = create_item(self.db, creator="alice", title="team A task")
        task_b = create_item(self.db, creator="alice", title="team B task")
        task_a.team_id = str(team_a.id)
        task_b.team_id = str(team_b.id)
        self.db.commit()
        prop = self.create_property("team note", "text", task_id=task_a.id)
        self.set_property(task_a, prop, "scope value")
        self.db.add(WorkItemPropertyValue(
            work_item_id=task_b.id, property_id=prop["id"],
            value_json='"scope value"', updated_by="alice",
        ))
        self.db.commit()

        response = self.client("root").get("/api/tasks", params={
            "properties": json.dumps({str(prop["id"]): ["scope value"]}),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()["tasks"]], [task_a.id])

    def test_saved_team_property_filter_fails_closed_after_member_access_is_revoked(self):
        team = Team(slug="metadata-revoke-team", name="Metadata revoke", owner_user_id="alice")
        self.db.add(team)
        self.db.commit()
        membership = TeamMember(team_id=team.id, user_id="bob", role="member")
        self.db.add(membership)
        task = create_item(self.db, creator="alice", title="team-owned property task")
        task.team_id = str(team.id)
        self.db.commit()

        prop = self.create_property("team private field", "text", task_id=task.id)
        self.set_property(task, prop, "sensitive")
        label_response = self.alice.post("/api/tasks/labels", json={
            "task_id": task.id, "name": "team-private",
        })
        self.assertEqual(label_response.status_code, 201, label_response.text)
        label_id = label_response.json()["label"]["id"]

        property_filters = {str(prop["id"]): ["sensitive"]}
        self.assertEqual(self.bob.get("/api/tasks", params={
            "properties": json.dumps(property_filters),
        }).status_code, 200)
        self.assertEqual(self.bob.get("/api/tasks", params={"label_id": label_id}).status_code, 200)
        saved = self.bob.post("/api/tasks/views", json={
            "name": "team custom field",
            "filters": {"propertyFilters": property_filters},
        })
        self.assertEqual(saved.status_code, 201, saved.text)

        self.db.delete(membership)
        self.db.commit()
        self.db.expire_all()

        self.assertEqual(self.bob.get("/api/tasks/properties", params={"task_id": task.id}).status_code, 404)
        self.assertEqual(self.bob.get("/api/tasks", params={
            "properties": json.dumps(property_filters),
        }).status_code, 404)
        self.assertEqual(self.bob.get("/api/tasks", params={"label_id": label_id}).status_code, 404)
        retained_view = self.bob.get(f"/api/tasks/views/{saved.json()['view']['id']}")
        self.assertEqual(retained_view.status_code, 200, retained_view.text)
        self.assertEqual(retained_view.json()["view"]["filters"]["propertyFilters"], property_filters)

    def test_revoked_team_and_project_scope_metadata_is_hidden_from_retained_task_creator(self):
        from models.project import Project, ProjectMember

        scenarios = []
        team = Team(slug="metadata-revoke-retained-team", name="Retained team", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        team_membership = TeamMember(team_id=team.id, user_id="bob", role="member")
        self.db.add(team_membership)
        team_task = create_item(self.db, creator="bob", title="Bob team task")
        team_task.team_id = str(team.id)
        self.db.commit()
        scenarios.append(("team", team.id, team_task, team_membership, "team"))

        project = Project(owner_id="alice", name="Retained project", visibility="private")
        self.db.add(project)
        self.db.flush()
        project_membership = ProjectMember(project_id=project.id, user_id="bob", added_by="alice")
        self.db.add(project_membership)
        project_task = create_item(self.db, creator="bob", title="Bob project task", project_id=project.id)
        self.db.commit()
        scenarios.append(("project", project.id, project_task, project_membership, "project"))

        saved_views = []
        hidden_names = set()
        for scope_name, scope_id, task, membership, scope_type in scenarios:
            prop = self.create_property(f"{scope_name} private field", "text", task_id=task.id)
            self.set_property(task, prop, f"{scope_name} secret", client=self.alice)
            label_response = self.alice.post("/api/tasks/labels", json={
                "task_id": task.id, "name": f"{scope_name} private label",
            })
            self.assertEqual(label_response.status_code, 201, label_response.text)
            label = label_response.json()["label"]
            attached = self.alice.put(f"/api/tasks/{task.id}/labels", json={
                "label_ids": [label["id"]],
            })
            self.assertEqual(attached.status_code, 200, attached.text)
            self.assertEqual(self.bob.get(f"/api/tasks/{task.id}").json()["task"]["properties"][0]["value"],
                             f"{scope_name} secret")

            property_filters = {str(prop["id"]): [f"{scope_name} secret"]}
            saved = self.bob.post("/api/tasks/views", json={
                "name": f"{scope_name} saved metadata",
                "filters": {"propertyFilters": property_filters, "labelId": str(label["id"])},
            })
            self.assertEqual(saved.status_code, 201, saved.text)
            saved_views.append((saved.json()["view"]["id"], property_filters, label["id"]))
            hidden_names.update({prop["name"], label["name"]})

        # The task itself remains readable to its creator. Losing the Team/Project
        # membership must nevertheless revoke that scope's labels and property data.
        for _kind, _scope_id, _task, membership, _scope_type in scenarios:
            self.db.delete(membership)
        self.db.commit()
        self.db.expire_all()

        for scope_name, _scope_id, task, _membership, _scope_type in scenarios:
            detail = self.bob.get(f"/api/tasks/{task.id}")
            self.assertEqual(detail.status_code, 200, detail.text)
            self.assertEqual(detail.json()["task"]["labels"], [])
            self.assertEqual(detail.json()["task"]["properties"], [])
            self.assertEqual(self.bob.get("/api/tasks/labels", params={"task_id": task.id}).status_code, 404)
            self.assertEqual(self.bob.get("/api/tasks/properties", params={"task_id": task.id}).status_code, 404)

        listed = self.bob.get("/api/tasks", params={"limit": 50})
        self.assertEqual(listed.status_code, 200, listed.text)
        retained_tasks = {row["id"]: row for row in listed.json()["tasks"]}
        for _scope_name, _scope_id, task, _membership, _scope_type in scenarios:
            self.assertIn(task.id, retained_tasks)
            self.assertEqual(retained_tasks[task.id]["labels"], [])

        facets = self.bob.get("/api/tasks/facets")
        self.assertEqual(facets.status_code, 200, facets.text)
        facet_names = {row["name"] for row in facets.json()["facets"]["label"]}
        property_names = {row["name"] for row in facets.json()["facets"]["property"]}
        self.assertTrue(hidden_names.isdisjoint(facet_names | property_names))
        label_catalog = self.bob.get("/api/tasks/labels")
        property_catalog = self.bob.get("/api/tasks/properties")
        self.assertEqual(label_catalog.status_code, 200, label_catalog.text)
        self.assertEqual(property_catalog.status_code, 200, property_catalog.text)
        self.assertTrue(hidden_names.isdisjoint({row["name"] for row in label_catalog.json()["labels"]}))
        self.assertTrue(hidden_names.isdisjoint({row["name"] for row in property_catalog.json()["properties"]}))
        groups = self.bob.get("/api/tasks/groups", params={"group_by": "label"})
        self.assertEqual(groups.status_code, 200, groups.text)
        self.assertTrue(hidden_names.isdisjoint({row["label"] for row in groups.json()["groups"]}))

        for (view_id, property_filters, label_id) in saved_views:
            retained = self.bob.get(f"/api/tasks/views/{view_id}")
            self.assertEqual(retained.status_code, 200, retained.text)
            self.assertEqual(retained.json()["view"]["filters"]["propertyFilters"], property_filters)
            self.assertEqual(self.bob.get("/api/tasks", params={
                "properties": json.dumps(property_filters),
            }).status_code, 404)
            self.assertEqual(self.bob.get("/api/tasks", params={"label_id": label_id}).status_code, 404)

    def test_detail_metadata_rechecks_team_scope_when_membership_is_revoked_mid_request(self):
        from unittest.mock import patch

        team = Team(slug="metadata-mid-request-team", name="Mid request", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        task = create_item(self.db, creator="bob", title="Bob team task during revoke")
        task.team_id = str(team.id)
        self.db.commit()
        prop = self.create_property("mid-request secret", "text", task_id=task.id)
        self.set_property(task, prop, "secret value", client=self.alice)
        self.use_repeatable_read_sessions()

        import routes.tasks_api as tasks_api
        original_metadata = tasks_api._task_metadata
        revoked = []

        def revoke_then_serialize(db, user, item):
            if not revoked:
                other = self.Session()
                try:
                    other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
                    other.commit()
                finally:
                    other.close()
                revoked.append(True)
            return original_metadata(db, user, item)

        with patch.object(tasks_api, "_task_metadata", side_effect=revoke_then_serialize):
            response = self.bob.get(f"/api/tasks/{task.id}")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["task"]["properties"], [])

        # Re-add the member and revoke after the list has resolved task scopes,
        # but before its batched label query is built. The response must not
        # serialize the now-private Team label.
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()
        original_scopes = tasks_api.task_scopes

        def resolve_scopes_then_revoke(db, items):
            scopes = original_scopes(db, items)
            other = self.Session()
            try:
                other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
                other.commit()
            finally:
                other.close()
            return scopes

        with patch.object(tasks_api, "task_scopes", side_effect=resolve_scopes_then_revoke):
            listed = self.bob.get("/api/tasks", params={"limit": 50})

        self.assertEqual(listed.status_code, 200, listed.text)
        listed_task = next(row for row in listed.json()["tasks"] if row["id"] == task.id)
        self.assertEqual(listed_task["labels"], [])

    def test_detail_metadata_rechecks_project_scope_when_membership_is_revoked_mid_request(self):
        from unittest.mock import patch

        project = Project(owner_id="alice", name="Project mid-request", visibility="private")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
        task = create_item(self.db, creator="bob", title="Bob project task during revoke",
                           project_id=project.id)
        self.db.commit()
        prop = self.create_property("project mid-request secret", "text", task_id=task.id)
        self.set_property(task, prop, "project secret value", client=self.alice)
        self.use_repeatable_read_sessions()

        import routes.tasks_api as tasks_api
        original_metadata = tasks_api._task_metadata

        def revoke_then_serialize(db, user, item):
            other = self.Session()
            try:
                other.query(ProjectMember).filter_by(project_id=project.id, user_id="bob").delete()
                other.commit()
            finally:
                other.close()
            return original_metadata(db, user, item)

        with patch.object(tasks_api, "_task_metadata", side_effect=revoke_then_serialize):
            response = self.bob.get(f"/api/tasks/{task.id}")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["task"]["properties"], [])

    def test_facets_and_groups_fail_closed_if_metadata_scope_changes_mid_request(self):
        from unittest.mock import patch

        team = Team(slug="metadata-facet-race-team", name="Facet race", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        task = create_item(self.db, creator="bob", title="Bob facet task")
        task.team_id = str(team.id)
        self.db.commit()
        prop = self.create_property("private select", "select", task_id=task.id, config={
            "options": [{"id": OPTION_ID, "name": "Secret option"}],
        })
        self.set_property(task, prop, OPTION_ID, client=self.alice)
        label = self.alice.post("/api/tasks/labels", json={
            "task_id": task.id, "name": "private race label",
        }).json()["label"]
        self.assertEqual(self.alice.put(f"/api/tasks/{task.id}/labels", json={
            "label_ids": [label["id"]],
        }).status_code, 200)
        self.use_repeatable_read_sessions()

        import routes.tasks_api as tasks_api
        original_available_scopes = tasks_api.available_scopes

        def scope_snapshot_then_revoke(db, user):
            scopes = original_available_scopes(db, user)
            other = self.Session()
            try:
                other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
                other.commit()
            finally:
                other.close()
            return scopes

        with patch.object(tasks_api, "available_scopes", side_effect=scope_snapshot_then_revoke):
            facets = self.bob.get("/api/tasks/facets")
        self.assertEqual(facets.status_code, 404, facets.text)

        # A property group also validates its definition before doing its count
        # query, so revocation after that validation must be caught at response time.
        other = self.Session()
        try:
            other.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
            other.commit()
        finally:
            other.close()
        original_visible_property = tasks_api._visible_task_property
        revoked = []

        def property_check_then_revoke(db, user, property_id):
            definition = original_visible_property(db, user, property_id)
            if not revoked:
                other = self.Session()
                try:
                    other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
                    other.commit()
                finally:
                    other.close()
                revoked.append(True)
            return definition

        with patch.object(tasks_api, "_visible_task_property", side_effect=property_check_then_revoke):
            grouped = self.bob.get("/api/tasks/groups", params={
                "group_by": f"property:{prop['id']}",
            })
        self.assertEqual(grouped.status_code, 404, grouped.text)

        other = self.Session()
        try:
            other.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
            other.commit()
        finally:
            other.close()
        with patch.object(tasks_api, "available_scopes", side_effect=scope_snapshot_then_revoke):
            label_groups = self.bob.get("/api/tasks/groups", params={"group_by": "label"})
        self.assertEqual(label_groups.status_code, 404, label_groups.text)

    def test_metadata_catalogs_allow_new_visible_scopes_added_mid_request(self):
        from unittest.mock import patch

        import routes.tasks_api as tasks_api
        original_available_scopes = tasks_api.available_scopes
        project_number = 0

        def snapshot_then_add_project(db, user):
            nonlocal project_number
            scopes = original_available_scopes(db, user)
            project_number += 1
            other = self.Session()
            try:
                other.add(Project(owner_id=user["id"], name=f"new metadata scope {project_number}"))
                other.commit()
            finally:
                other.close()
            return scopes

        requests = (
            ("/api/tasks/labels", {}),
            ("/api/tasks/properties", {}),
            ("/api/tasks/facets", {}),
            ("/api/tasks/groups", {"group_by": "label"}),
        )
        for path, params in requests:
            with self.subTest(path=path), patch.object(
                    tasks_api, "available_scopes", side_effect=snapshot_then_add_project):
                response = self.bob.get(path, params=params)
            self.assertEqual(response.status_code, 200, f"{path}: {response.text}")

    def test_task_metadata_catalogs_return_404_if_scope_is_revoked_during_catalog_read(self):
        from unittest.mock import patch

        team = Team(slug="metadata-catalog-race-team", name="Catalog race", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        task = create_item(self.db, creator="bob", title="Bob catalog task")
        task.team_id = str(team.id)
        self.db.commit()
        prop = self.create_property("catalog private", "text", task_id=task.id)
        label = self.alice.post("/api/tasks/labels", json={
            "task_id": task.id, "name": "catalog label",
        }).json()["label"]
        self.use_repeatable_read_sessions()

        import routes.tasks_api as tasks_api
        original_scope_for_task = tasks_api._metadata_scope_from_task

        def scope_then_revoke(db, user, task_id):
            result = original_scope_for_task(db, user, task_id)
            other = self.Session()
            try:
                other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
                other.commit()
            finally:
                other.close()
            return result

        with patch.object(tasks_api, "_metadata_scope_from_task", side_effect=scope_then_revoke):
            properties = self.bob.get("/api/tasks/properties", params={"task_id": task.id})
        self.assertEqual(properties.status_code, 404, properties.text)

        other = self.Session()
        try:
            other.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
            other.commit()
        finally:
            other.close()
        with patch.object(tasks_api, "_metadata_scope_from_task", side_effect=scope_then_revoke):
            labels = self.bob.get("/api/tasks/labels", params={"task_id": task.id})
        self.assertEqual(labels.status_code, 404, labels.text)

        # Values and definitions remain owned by the original scope; the API
        # never substitutes them with the creator's personal scope.
        self.assertEqual(prop["scope_type"], "team")
        self.assertEqual(label["scope_type"], "team")

    def test_many_property_filters_use_batched_current_scope_acl_reads(self):
        team = Team(slug="metadata-many-filters-team", name="Many filters", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        task = create_item(self.db, creator="bob", title="Bob many filters")
        task.team_id = str(team.id)
        definitions = [TaskPropertyDefinition(
            scope_type="team", scope_id=str(team.id), owner_id="alice",
            name=f"filter {index:02d}", normalized_name=f"filter {index:02d}",
            type="text", config_json="{}",
        ) for index in range(20)]
        self.db.add_all(definitions)
        self.db.commit()

        properties = {str(row.id): ["needle"] for row in definitions}
        team_selects = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            lowered = statement.lower()
            if re.match(r"\s*select\s+teams\.id(?:\s+as\s+teams_id)?", lowered):
                team_selects.append(lowered)

        event.listen(self.engine, "before_cursor_execute", record)
        try:
            response = self.bob.get("/api/tasks", params={"properties": json.dumps(properties)})
        finally:
            event.remove(self.engine, "before_cursor_execute", record)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["tasks"], [])
        self.assertEqual(len(team_selects), 4, team_selects)

        team_selects.clear()
        event.listen(self.engine, "before_cursor_execute", record)
        try:
            facets = self.bob.get("/api/tasks/facets", params={"properties": json.dumps(properties)})
        finally:
            event.remove(self.engine, "before_cursor_execute", record)

        self.assertEqual(facets.status_code, 200, facets.text)
        # The facets endpoint builds a fixed set of disjunctive queries, including
        # one per catalog property. It must reuse the already validated 20-ID
        # filter instead of opening a fresh ACL Session per facet/property.
        # The two additional reads snapshot and revalidate implicit grants.
        self.assertEqual(len(team_selects), 6, team_selects)

    def test_saved_views_round_trip_typed_property_filters_and_sort(self):
        text = self.create_property("summary", "text")
        filters = {
            "sort": f"property:{text['id']}",
            "direction": "asc",
            "propertyFilters": {str(text["id"]): ["release", {"op": "contains", "value": "ship"}]},
        }
        created = self.alice.post("/api/tasks/views", json={"name": "custom properties", "filters": filters})
        self.assertEqual(created.status_code, 201, created.text)
        view_id = created.json()["view"]["id"]
        fetched = self.alice.get(f"/api/tasks/views/{view_id}")
        self.assertEqual(fetched.status_code, 200, fetched.text)
        self.assertEqual(fetched.json()["view"]["filters"], filters)

        invalid = self.alice.post("/api/tasks/views", json={
            "name": "bad operator",
            "filters": {"propertyFilters": {str(text["id"]): [{"op": "gt", "value": "1"}]}},
        })
        self.assertEqual(invalid.status_code, 400, invalid.text)

        archived = self.alice.patch(f"/api/tasks/properties/{text['id']}", json={"archived": True})
        self.assertEqual(archived.status_code, 200, archived.text)
        hidden = self.alice.post("/api/tasks/views", json={
            "name": "archived property",
            "filters": {"sort": f"property:{text['id']}"},
        })
        self.assertEqual(hidden.status_code, 404, hidden.text)

    def test_available_scopes_uses_bounded_queries_and_keeps_task_acl_semantics(self):
        projects = [
            Project(owner_id="bob", name="owned project"),
            Project(owner_id="alice", name="member project"),
            Project(owner_id="root", name="unrelated project"),
            Project(owner_id="alice", name="public project", visibility="public"),
        ]
        teams = [
            Team(slug="scope-owned-team", name="Owned", owner_user_id="bob"),
            Team(slug="scope-member-team", name="Member", owner_user_id="alice"),
            Team(slug="scope-unrelated-team", name="Unrelated", owner_user_id="root"),
            Team(slug="scope-public-team", name="Public", owner_user_id="alice", visibility="public"),
        ]
        self.db.add_all([*projects, *teams])
        self.db.flush()
        self.db.add_all([
            ProjectMember(project_id=projects[1].id, user_id="bob", added_by="alice"),
            TeamMember(team_id=teams[1].id, user_id="bob", role="member"),
        ])
        self.db.commit()
        self.db.expire_all()
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            lowered = statement.lower()
            if any(re.search(rf"\b{table}\b", lowered) for table in (
                "projects", "project_members", "teams", "team_members",
            )):
                statements.append(lowered)

        event.listen(self.engine, "before_cursor_execute", record)
        try:
            scopes = available_scopes(self.db, {"id": "bob", "role": "member"})
        finally:
            event.remove(self.engine, "before_cursor_execute", record)

        self.assertEqual(set(scopes), {
            ("user", "bob"), ("project", str(projects[0].id)),
            ("project", str(projects[1].id)), ("team", str(teams[0].id)),
            ("team", str(teams[1].id)),
        })
        self.assertLessEqual(len(statements), 4, statements)
        admin_scopes = available_scopes(self.db, {"id": "root", "role": "admin"})
        self.assertEqual(set(admin_scopes), {
            ("user", "root"),
            *(('project', str(project.id)) for project in projects),
            *(('team', str(team.id)) for team in teams),
        })

    def test_task_metadata_value_writes_reject_revoked_cookie_or_pat_before_mutating(self):
        from models.collab import WorkItem
        from models.session import SessionToken
        from services import session_service
        from routes import tasks_api
        from fastapi.testclient import TestClient
        from main import app

        label = self.alice.post("/api/tasks/labels", json={
            "task_id": self.task.id, "name": "write-race label",
        }).json()["label"]
        operations = (
            "labels", "set-property", "delete-property",
        )
        original_visible = tasks_api._visible
        for name in operations:
            for credential_kind in ("cookie", "pat"):
                with self.subTest(operation=name, credential=credential_kind):
                    task = create_item(self.db, creator="alice", title=f"write race {name} {credential_kind}")
                    client = self.client("alice") if credential_kind == "cookie" else None
                    prop = None
                    if name != "labels":
                        prop = self.create_property(f"race {name} {credential_kind}", "text",
                                                    task_id=task.id, client=client)
                        self.set_property(task, prop, "before", client=client)
                    old_revision = self.db.query(WorkItem.revision).filter_by(id=task.id).scalar()
                    path = (f"/api/tasks/{task.id}/labels" if name == "labels" else
                            f"/api/tasks/{task.id}/properties/{prop['id']}")
                    method = "DELETE" if name == "delete-property" else "PUT"
                    payload = ({"label_ids": [label["id"]]} if name == "labels" else
                               {"value": "after"} if name == "set-property" else {})
                    if credential_kind == "cookie":
                        credential_id = self.db.query(SessionToken.id).filter_by(user_id="alice").order_by(
                            SessionToken.id.desc()).first()[0]
                        headers = None
                    else:
                        from models.session import PatToken
                        issued = session_service.create_pat("alice", "metadata write race", [])
                        credential_id = self.db.query(PatToken.id).filter_by(user_id="alice").order_by(
                            PatToken.id.desc()).first()[0]
                        headers = {"Authorization": f"Bearer {issued['token']}"}
                        client = TestClient(app, client=("127.0.0.1", 50000))
                    revoked = []

                    def visible_then_revoke(db, user, task_id):
                        item = original_visible(db, user, task_id)
                        if credential_kind == "cookie":
                            revoked.append(session_service.revoke_session(session_id=credential_id))
                        else:
                            revoked.append(session_service.revoke_pat("alice", credential_id))
                        return item

                    with patch.object(tasks_api, "_visible", side_effect=visible_then_revoke):
                        if method == "DELETE":
                            response = client.request("DELETE", path, json=payload, headers=headers)
                        else:
                            response = client.put(path, json=payload, headers=headers)

                    self.assertEqual(revoked, [True])
                    self.assertEqual(response.status_code, 401, response.text[:500])
                    self.db.expire_all()
                    self.assertEqual(
                        self.db.query(WorkItem.revision).filter_by(id=task.id).scalar(),
                        old_revision,
                    )
                    if name == "labels":
                        self.assertEqual(
                            self.db.query(WorkItemLabelLink).filter_by(work_item_id=task.id).count(), 0,
                        )
                    else:
                        stored_value = self.db.query(WorkItemPropertyValue).filter_by(
                            work_item_id=task.id, property_id=prop["id"],
                        ).one_or_none()
                        self.assertIsNotNone(stored_value)
                        self.assertEqual(json.loads(stored_value.value_json), "before")

    def test_metadata_catalog_writes_reject_revoked_cookie_or_pat_before_mutating(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItem
        from models.session import PatToken, SessionToken
        from services import session_service
        from routes import tasks_api

        operations = ("create-label", "update-label", "delete-label", "create-property", "archive-property")
        original_manageable = tasks_api.scope_manageable
        for operation in operations:
            for credential_kind in ("cookie", "pat"):
                with self.subTest(operation=operation, credential=credential_kind):
                    setup_client = self.client("alice")
                    task = create_item(self.db, creator="alice", title=f"catalog race {operation}")
                    label = None
                    prop = None
                    if operation in ("update-label", "delete-label"):
                        label = setup_client.post("/api/tasks/labels", json={
                            "task_id": task.id, "name": f"label {operation} {credential_kind}",
                        }).json()["label"]
                    if operation == "delete-label":
                        attached = setup_client.put(f"/api/tasks/{task.id}/labels", json={
                            "label_ids": [label["id"]],
                        })
                        self.assertEqual(attached.status_code, 200, attached.text)
                    if operation == "archive-property":
                        prop = self.create_property(f"archive {credential_kind}", "text",
                                                    client=setup_client, task_id=task.id)

                    if credential_kind == "cookie":
                        client = self.client("alice")
                        credential_id = self.db.query(SessionToken.id).filter_by(
                            user_id="alice").order_by(SessionToken.id.desc()).first()[0]
                        headers = None
                    else:
                        issued = session_service.create_pat("alice", "metadata catalog race", [])
                        credential_id = self.db.query(PatToken.id).filter_by(
                            user_id="alice").order_by(PatToken.id.desc()).first()[0]
                        client = TestClient(app, client=("127.0.0.1", 50000))
                        headers = {"Authorization": f"Bearer {issued['token']}"}

                    if operation == "create-label":
                        path, method, body = "/api/tasks/labels", "POST", {
                            "task_id": task.id, "name": f"new {credential_kind}",
                        }
                    elif operation in ("update-label", "delete-label"):
                        path = f"/api/tasks/labels/{label['id']}"
                        method, body = ("PATCH", {"name": f"renamed {credential_kind}"}) if operation == "update-label" else (
                            "DELETE", {},
                        )
                    elif operation == "create-property":
                        path, method, body = "/api/tasks/properties", "POST", {
                            "task_id": task.id, "name": f"new {credential_kind}", "type": "text",
                        }
                    else:
                        path, method, body = f"/api/tasks/properties/{prop['id']}", "PATCH", {"archived": True}
                    before_label_count = self.db.query(TaskLabel.id).count()
                    before_property_count = self.db.query(TaskPropertyDefinition.id).count()
                    before_revision = self.db.query(WorkItem.revision).filter_by(id=task.id).scalar()
                    revoked = []

                    def manageable_then_revoke(db, user, scope_type, scope_id):
                        result = original_manageable(db, user, scope_type, scope_id)
                        if not revoked:
                            if credential_kind == "cookie":
                                revoked.append(session_service.revoke_session(session_id=credential_id))
                            else:
                                revoked.append(session_service.revoke_pat("alice", credential_id))
                        return result

                    with patch.object(tasks_api, "scope_manageable", side_effect=manageable_then_revoke):
                        response = client.request(method, path, json=body, headers=headers)

                    self.assertEqual(revoked, [True])
                    self.assertEqual(response.status_code, 401, response.text[:500])
                    self.db.expire_all()
                    self.assertEqual(self.db.query(TaskLabel.id).count(), before_label_count)
                    self.assertEqual(self.db.query(TaskPropertyDefinition.id).count(), before_property_count)
                    self.assertEqual(
                        self.db.query(WorkItem.revision).filter_by(id=task.id).scalar(), before_revision,
                    )
                    if label is not None:
                        saved_label = self.db.query(TaskLabel).filter_by(id=label["id"]).one_or_none()
                        self.assertIsNotNone(saved_label)
                        self.assertEqual(saved_label.name, label["name"])
                    if prop is not None:
                        saved_prop = self.db.query(TaskPropertyDefinition).filter_by(id=prop["id"]).one()
                        self.assertIsNone(saved_prop.archived_at)

    def test_metadata_catalog_writes_recheck_project_and_team_owner(self):
        from models.collab import WorkItem
        from services import session_service
        from routes import tasks_api

        project = Project(owner_id="alice", name="catalog owner race")
        team = Team(slug="catalog-owner-race", name="Catalog owner race", owner_user_id="alice")
        self.db.add_all([project, team])
        self.db.commit()
        project_task = create_item(self.db, creator="alice", title="project catalog task",
                                   project_id=project.id)
        team_task = create_item(self.db, creator="alice", title="team catalog task")
        team_task.team_id = str(team.id)
        self.db.commit()
        project_label = self.alice.post("/api/tasks/labels", json={
            "task_id": project_task.id, "name": "owner race label",
        }).json()["label"]
        team_property = self.create_property("owner race property", "text", task_id=team_task.id)
        original_manageable = tasks_api.scope_manageable
        scenarios = (
            ("project", str(project.id), project_label["id"], "label", project_task.id),
            ("team", str(team.id), team_property["id"], "property", team_task.id),
        )
        for scope_type, scope_id, resource_id, resource_kind, task_id in scenarios:
            with self.subTest(scope=scope_type):
                transferred = []
                before_revision = self.db.query(WorkItem.revision).filter_by(id=task_id).scalar()

                def transfer_after_initial_check(db, user, kind, ref):
                    result = original_manageable(db, user, kind, ref)
                    if not transferred:
                        owner_db = session_service.SessionLocal()
                        try:
                            if scope_type == "project":
                                owner_db.query(Project).filter_by(id=project.id).update(
                                    {Project.owner_id: "root"}, synchronize_session=False,
                                )
                            else:
                                owner_db.query(Team).filter_by(id=team.id).update(
                                    {Team.owner_user_id: "root"}, synchronize_session=False,
                                )
                            owner_db.commit()
                        finally:
                            owner_db.close()
                        transferred.append(True)
                    return result

                with patch.object(tasks_api, "scope_manageable", side_effect=transfer_after_initial_check):
                    if resource_kind == "label":
                        response = self.alice.patch(f"/api/tasks/labels/{resource_id}", json={
                            "name": "renamed owner race",
                        })
                        self.assertEqual(
                            self.db.query(TaskLabel.name).filter_by(id=resource_id).scalar(),
                            "owner race label",
                        )
                    else:
                        response = self.alice.patch(f"/api/tasks/properties/{resource_id}", json={
                            "archived": True,
                        })
                        self.assertIsNone(self.db.query(TaskPropertyDefinition.archived_at).filter_by(
                            id=resource_id,
                        ).scalar())
                self.assertEqual(transferred, [True])
                self.assertEqual(response.status_code, 403, response.text[:500])
                self.db.expire_all()
                self.assertEqual(
                    self.db.query(WorkItem.revision).filter_by(id=task_id).scalar(), before_revision,
                )
