"""Task position ordering contracts for manual status-column moves."""
from __future__ import annotations

import unittest
import math
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from tests._auth_harness import AuthHarness
from models.collab import WorkItem, WorkItemRun, WorkItemStatusEvent
from models.project import Project
from models.agent import Agent
from models.teams import Team


class TaskPositionApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")

    def _create(self, title: str, status: str = "backlog") -> dict:
        response = self.alice.post("/api/tasks", json={"title": title, "status": status})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["task"]

    def _project(self, name: str = "Move target", owner: str = "alice") -> Project:
        project = Project(owner_id=owner, name=name, visibility="private")
        self.db.add(project)
        self.db.commit()
        self.db.refresh(project)
        return project

    def test_manual_position_sort_is_ascending_even_when_direction_is_descending(self):
        first = self._create("first")
        second = self._create("second")
        self.assertIn("position", first)
        self.assertIn("position", second)

        moved_first = self.alice.put(f"/api/tasks/{first['id']}", json={"position": 8.5})
        moved_second = self.alice.put(f"/api/tasks/{second['id']}", json={"position": 2.5})
        self.assertEqual(moved_first.status_code, 200, moved_first.text)
        self.assertEqual(moved_second.status_code, 200, moved_second.text)

        response = self.alice.get("/api/tasks", params={"sort": "position", "direction": "desc"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()["tasks"]],
                         [second["id"], first["id"]])

    def test_creating_task_inserts_at_top_of_its_status_column(self):
        first = self._create("first")
        second = self._create("second")
        self.assertLess(second["position"], first["position"])

        response = self.alice.get("/api/tasks", params={
            "status": "backlog", "sort": "position", "limit": 20,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()["tasks"]],
                         [second["id"], first["id"]])

    def test_task_contract_exposes_workspace_number_and_identifier(self):
        created = self._create("numbered task")

        self.assertEqual(created["number"], created["id"])
        self.assertEqual(created["identifier"], f"TASK-{created['number']}")

        detail = self.alice.get(f"/api/tasks/{created['id']}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["task"]["number"], created["number"])
        self.assertEqual(detail.json()["task"]["identifier"], created["identifier"])

    def test_internal_task_creation_inserts_at_top_of_its_status_column(self):
        from services import collab_service

        existing = self._create("existing todo", status="todo")
        created = collab_service.create_item(
            self.db, creator="alice", title="internal todo", status="todo",
        )

        self.assertLess(created.position, existing["position"])

    def test_equal_positions_use_updated_time_then_descending_id_as_stable_ties(self):
        rows = [self._create(f"tie {index}") for index in range(3)]
        for row in rows:
            response = self.alice.put(f"/api/tasks/{row['id']}", json={"position": 4.0})
            self.assertEqual(response.status_code, 200, response.text)
        common_time = self.db.query(WorkItem).filter(WorkItem.id == rows[0]["id"]).one().created_at
        for row in rows:
            item = self.db.get(WorkItem, row["id"])
            item.updated_at = common_time
        self.db.commit()

        response = self.alice.get("/api/tasks", params={
            "status": "backlog", "sort": "position", "limit": 20,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()["tasks"]],
                         sorted((row["id"] for row in rows), reverse=True))

    def test_status_change_inserts_at_top_and_update_can_move_atomically(self):
        existing = self._create("existing todo", status="todo")
        moving = self._create("moving task")
        moved = self.alice.post(f"/api/tasks/{moving['id']}/status", json={"status": "todo"})
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()["task"]["status"], "todo")
        self.assertLess(moved.json()["task"]["position"], existing["position"])

        explicit = self.alice.put(f"/api/tasks/{moving['id']}", json={
            "status": "in_progress", "position": 42.25,
        })
        self.assertEqual(explicit.status_code, 200, explicit.text)
        self.assertEqual(explicit.json()["task"]["status"], "in_progress")
        self.assertEqual(explicit.json()["task"]["position"], 42.25)

    def test_internal_status_transition_moves_task_to_target_column_top(self):
        from services import collab_service

        existing = self._create("existing todo", status="todo")
        moving = self._create("internal move")
        item = self.db.get(WorkItem, moving["id"])
        item.position = 99.0
        self.db.commit()

        collab_service.change_status(self.db, item, "alice", "todo")
        self.db.refresh(item)

        self.assertEqual(item.status, "todo")
        self.assertLess(item.position, existing["position"])

    def test_position_rejects_boolean_string_nan_and_infinity(self):
        task = self._create("position validation")
        for value in (True, "3.5"):
            response = self.alice.put(f"/api/tasks/{task['id']}", json={"position": value})
            self.assertEqual(response.status_code, 400, (value, response.text))
        for raw_value in ("NaN", "Infinity", "-Infinity"):
            response = self.alice.put(f"/api/tasks/{task['id']}",
                content=f'{{"position":{raw_value}}}',
                headers={"Content-Type": "application/json"})
            self.assertEqual(response.status_code, 400, (raw_value, response.text))

    def test_relative_move_uses_neighbor_anchors_and_advances_revision(self):
        first = self._create("first")
        moving = self._create("moving")
        last = self._create("last")

        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "before_id": first["id"], "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertGreater(moved.json()["task"]["position"], first["position"])
        self.assertEqual(moved.json()["task"]["revision"], moving["revision"] + 1)

    def test_relative_move_changes_project_lane_and_orders_in_destination_lane(self):
        project = self._project()
        moving = self._create("move into project")
        anchor_response = self.alice.post("/api/tasks", json={
            "title": "project anchor", "project_id": project.id,
        })
        self.assertEqual(anchor_response.status_code, 200, anchor_response.text)
        anchor = anchor_response.json()["task"]

        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "project_id": project.id,
            "before_id": anchor["id"], "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()["task"]["project_id"], project.id)
        self.assertGreater(moved.json()["task"]["position"], anchor["position"])
        self.assertEqual(moved.json()["task"]["revision"], moving["revision"] + 1)

    def test_project_lane_order_includes_tasks_from_other_team_scopes(self):
        project = self._project()
        team = Team(slug="project-lane-scope", name="Project lane scope",
                    owner_user_id="alice", status="active")
        self.db.add(team)
        self.db.commit()
        self.db.refresh(team)
        moving = self._create("move into project from team scope")
        moving_row = self.db.get(WorkItem, moving["id"])
        moving_row.team_id = str(team.id)
        self.db.commit()
        self.db.refresh(moving_row)
        anchor_response = self.alice.post("/api/tasks", json={
            "title": "project anchor in default scope", "project_id": project.id,
        })
        self.assertEqual(anchor_response.status_code, 200, anchor_response.text)
        anchor = anchor_response.json()["task"]

        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "project_id": project.id,
            "before_id": anchor["id"], "after_id": None,
            "expected_revision": moving_row.revision,
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()["task"]["team_id"], str(team.id))
        self.assertGreater(moved.json()["task"]["position"], anchor["position"])

    def test_relative_move_explicit_null_clears_project_lane(self):
        project = self._project()
        moving_response = self.alice.post("/api/tasks", json={
            "title": "clear project", "project_id": project.id,
        })
        anchor = self._create("no project anchor")
        self.assertEqual(moving_response.status_code, 200, moving_response.text)
        moving = moving_response.json()["task"]

        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "project_id": None,
            "before_id": anchor["id"], "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertIsNone(moved.json()["task"]["project_id"])
        self.assertGreater(moved.json()["task"]["position"], anchor["position"])

    def test_relative_move_rejects_project_lane_without_project_access(self):
        private_project = self._project(owner="root")
        moving = self._create("private project lane")

        refused = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "project_id": private_project.id,
            "before_id": None, "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(refused.status_code, 404, refused.text)
        unchanged = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual((unchanged["project_id"], unchanged["revision"]),
                         (None, moving["revision"]))

    def test_relative_move_changes_assignee_lane_with_explicit_null_support(self):
        moving = self._create("assign from swimlane")
        team = Team(slug="assignee-lane-scope", name="Assignee lane scope",
                    owner_user_id="alice", status="active")
        self.db.add(team)
        self.db.commit()
        self.db.refresh(team)
        assigned_anchor_response = self.alice.post("/api/tasks", json={
            "title": "assigned lane anchor", "assignee_kind": "member", "assignee_id": "alice",
        })
        self.assertEqual(assigned_anchor_response.status_code, 200, assigned_anchor_response.text)
        anchor = assigned_anchor_response.json()["task"]
        self.db.get(WorkItem, anchor["id"]).team_id = str(team.id)
        self.db.commit()
        self.db.refresh(self.db.get(WorkItem, anchor["id"]))

        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "assignee_kind": "member", "assignee_id": "alice",
            "before_id": anchor["id"], "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual((moved.json()["task"]["assignee_kind"], moved.json()["task"]["assignee_id"]),
                         ("member", "alice"))
        self.assertGreater(moved.json()["task"]["position"], anchor["position"])

        cleared = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "assignee_kind": None, "assignee_id": None,
            "before_id": None, "after_id": None,
            "expected_revision": moved.json()["task"]["revision"],
        })
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertIsNone(cleared.json()["task"]["assignee_kind"])
        self.assertIsNone(cleared.json()["task"]["assignee_id"])

    def test_relative_move_assignment_dispatches_when_status_also_changes(self):
        agent = Agent(name="Lane move agent", owner_id="alice", runtime="codex",
                      model_provider="openai", model_name="gpt-test", api_key_encrypted="",
                      status="active")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        moving_response = self.alice.post("/api/tasks", json={
            "title": "move and assign", "status": "todo", "triage_state": "triaged",
        })
        self.assertEqual(moving_response.status_code, 200, moving_response.text)
        moving = moving_response.json()["task"]

        from unittest.mock import patch
        with patch("routes.tasks_api.collab_service.execute_queued_task_run"):
            moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
                "assignee_kind": "agent", "assignee_id": str(agent.id),
                "status": "in_progress",
                "before_id": None, "after_id": None,
                "expected_revision": moving["revision"],
            })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertIsNotNone(moved.json().get("run"))
        queued = self.db.query(WorkItemRun).filter_by(work_item_id=moving["id"], status="queued").one()
        self.assertEqual(queued.agent_id, agent.id)

    def test_relative_move_to_team_lane_creates_leader_task_in_same_transaction(self):
        agent = Agent(name="Team leader", owner_id="alice", runtime="codex",
                      model_provider="openai", model_name="gpt-test", api_key_encrypted="",
                      status="active")
        self.db.add(agent)
        self.db.flush()
        team = Team(slug="move-target", name="Move target team", owner_user_id="alice",
                    leader_agent_id=agent.id, status="active")
        self.db.add(team)
        self.db.commit()
        self.db.refresh(team)
        moving = self._create("move to team")

        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "assignee_kind": "team", "assignee_id": str(team.id),
            "before_id": None, "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual((moved.json()["task"]["assignee_kind"], moved.json()["task"]["assignee_id"]),
                         ("team", str(team.id)))
        leader_task = self.db.query(WorkItem).filter_by(parent_id=moving["id"], is_leader_task=1).one()
        self.assertEqual(leader_task.assignee_id, str(agent.id))

    def test_relative_move_changes_parent_lane_and_rejects_cycles(self):
        first_parent = self._create("first parent")
        second_parent = self._create("second parent")
        child_response = self.alice.post("/api/tasks", json={
            "title": "move child", "parent_id": first_parent["id"],
        })
        anchor_response = self.alice.post("/api/tasks", json={
            "title": "second parent child", "parent_id": second_parent["id"],
            "assignee_kind": "member", "assignee_id": "alice",
        })
        self.assertEqual(child_response.status_code, 200, child_response.text)
        self.assertEqual(anchor_response.status_code, 200, anchor_response.text)
        child = child_response.json()["task"]
        anchor = anchor_response.json()["task"]

        moved = self.alice.post(f"/api/tasks/{child['id']}/move", json={
            "parent_id": second_parent["id"],
            "before_id": anchor["id"], "after_id": None,
            "expected_revision": child["revision"],
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()["task"]["parent_id"], second_parent["id"])
        self.assertGreater(moved.json()["task"]["position"], anchor["position"])

        cycle = self.alice.post(f"/api/tasks/{second_parent['id']}/move", json={
            "parent_id": child["id"],
            "before_id": None, "after_id": None,
            "expected_revision": second_parent["revision"],
        })
        self.assertIn(cycle.status_code, (400, 409), cycle.text)
        self.assertEqual(self.alice.get(f"/api/tasks/{second_parent['id']}").json()["task"]["parent_id"], None)

    def test_relative_move_rejects_parent_from_different_project(self):
        project = self._project()
        parent_response = self.alice.post("/api/tasks", json={
            "title": "project parent", "project_id": project.id,
        })
        moving = self._create("unprojected child candidate")
        self.assertEqual(parent_response.status_code, 200, parent_response.text)
        parent = parent_response.json()["task"]

        refused = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "parent_id": parent["id"],
            "before_id": None, "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(refused.status_code, 400, refused.text)
        unchanged = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual((unchanged["parent_id"], unchanged["revision"]),
                         (None, moving["revision"]))

    def test_relative_lane_move_rejects_stale_revision_without_changing_lane(self):
        project = self._project()
        moving = self._create("stale lane move")
        changed = self.alice.put(f"/api/tasks/{moving['id']}", json={
            "title": "changed concurrently", "expected_revision": moving["revision"],
        })
        self.assertEqual(changed.status_code, 200, changed.text)

        refused = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "project_id": project.id,
            "before_id": None, "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(refused.status_code, 409, refused.text)
        unchanged = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual((unchanged["project_id"], unchanged["revision"]),
                         (None, moving["revision"] + 1))

    def test_relative_move_rejects_stale_revision_and_does_not_change_position(self):
        first = self._create("first")
        moving = self._create("moving")
        last = self._create("last")
        changed = self.alice.put(f"/api/tasks/{moving['id']}", json={
            "title": "new title", "expected_revision": moving["revision"],
        })
        self.assertEqual(changed.status_code, 200, changed.text)

        stale = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "before_id": first["id"], "after_id": last["id"],
            "expected_revision": moving["revision"],
        })

        self.assertEqual(stale.status_code, 409, stale.text)
        current = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual(current["position"], moving["position"])
        self.assertEqual(current["revision"], moving["revision"] + 1)

    def test_relative_move_rejects_cross_status_and_cross_project_anchors(self):
        moving = self._create("moving", status="backlog")
        wrong_status = self._create("wrong status", status="todo")
        wrong_project = self._create("wrong project", status="backlog")
        other_project = self._project("other project")
        row = self.db.get(WorkItem, wrong_project["id"])
        row.project_id = other_project.id
        self.db.commit()
        self.db.refresh(row)
        first = self._create("first", status="backlog")

        cross_status = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "before_id": wrong_status["id"], "after_id": first["id"],
            "expected_revision": moving["revision"],
        })
        cross_project = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "before_id": wrong_project["id"], "after_id": first["id"],
            "expected_revision": moving["revision"],
        })

        self.assertEqual(cross_status.status_code, 400, cross_status.text)
        self.assertEqual(cross_project.status_code, 400, cross_project.text)

    def test_cross_status_move_updates_status_position_and_revision_together(self):
        first = self._create("first todo", status="todo")
        last = self._create("last todo", status="todo")
        moving = self._create("moving backlog", status="backlog")

        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "status": "todo", "before_id": last["id"], "after_id": first["id"],
            "expected_revision": moving["revision"],
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        task = moved.json()["task"]
        self.assertEqual(task["status"], "todo")
        self.assertGreater(task["position"], last["position"])
        self.assertLess(task["position"], first["position"])
        self.assertEqual(task["revision"], moving["revision"] + 1)
        event = self.db.query(WorkItemStatusEvent).filter_by(work_item_id=moving["id"]).one()
        self.assertEqual((event.from_status, event.to_status), ("backlog", "todo"))

    def test_cross_status_move_rejects_hidden_anchor_without_changing_task(self):
        moving = self._create("moving backlog", status="backlog")
        root = self.client("root")
        hidden_response = root.post("/api/tasks", json={"title": "hidden target neighbor", "status": "todo"})
        self.assertEqual(hidden_response.status_code, 200, hidden_response.text)
        hidden = hidden_response.json()["task"]

        refused = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "status": "todo", "before_id": hidden["id"], "after_id": None,
            "expected_revision": moving["revision"],
        })

        self.assertEqual(refused.status_code, 404, refused.text)
        current = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual((current["status"], current["position"], current["revision"]),
                         ("backlog", moving["position"], moving["revision"]))

    def test_cross_status_move_to_empty_column_and_rejects_stale_revision(self):
        moving = self._create("moving backlog", status="backlog")
        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "status": "done", "before_id": None, "after_id": None,
            "expected_revision": moving["revision"],
        })
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()["task"]["status"], "done")
        self.assertEqual(moved.json()["task"]["revision"], moving["revision"] + 1)

        stale = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "status": "cancelled", "before_id": None, "after_id": None,
            "expected_revision": moving["revision"],
        })
        self.assertEqual(stale.status_code, 409, stale.text)
        current = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual((current["status"], current["revision"]), ("done", moving["revision"] + 1))

    def test_relative_move_rejects_duplicate_and_stale_non_adjacent_anchors(self):
        first = self._create("first")
        middle = self._create("middle")
        moving = self._create("moving")
        last = self._create("last")

        duplicate = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "before_id": first["id"], "after_id": first["id"],
            "expected_revision": moving["revision"],
        })
        stale = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "before_id": first["id"], "after_id": last["id"],
            "expected_revision": moving["revision"],
        })

        self.assertEqual(duplicate.status_code, 400, duplicate.text)
        self.assertEqual(stale.status_code, 409, stale.text)
        self.assertNotEqual(middle["id"], moving["id"])

    def test_relative_move_rebalances_deterministically_when_float_gap_is_exhausted(self):
        first = self._create("first")
        moving = self._create("moving")
        last = self._create("last")
        first_row = self.db.get(WorkItem, first["id"])
        moving_row = self.db.get(WorkItem, moving["id"])
        last_row = self.db.get(WorkItem, last["id"])
        first_row.position = 1.0
        last_row.position = math.nextafter(1.0, 2.0)
        moving_row.position = 9.0
        self.db.commit()
        self.db.refresh(moving_row)

        moved = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "before_id": first["id"], "after_id": last["id"],
            "expected_revision": moving_row.revision,
        })

        self.assertEqual(moved.status_code, 200, moved.text)
        self.db.expire_all()
        rows = self.db.query(WorkItem).filter(
            WorkItem.id.in_([first["id"], moving["id"], last["id"]]),
        ).order_by(WorkItem.position.asc()).all()
        self.assertEqual([row.id for row in rows], [first["id"], moving["id"], last["id"]])
        self.assertEqual([row.position for row in rows], [0.0, 1024.0, 2048.0])

    def test_rebalance_refuses_to_rewrite_an_invisible_task(self):
        first = self._create("first")
        moving = self._create("moving")
        last = self._create("last")
        root = self.client("root")
        hidden_response = root.post("/api/tasks", json={"title": "other owner's task"})
        self.assertEqual(hidden_response.status_code, 200, hidden_response.text)
        hidden = hidden_response.json()["task"]

        first_row = self.db.get(WorkItem, first["id"])
        moving_row = self.db.get(WorkItem, moving["id"])
        last_row = self.db.get(WorkItem, last["id"])
        hidden_row = self.db.get(WorkItem, hidden["id"])
        first_row.position = 1.0
        last_row.position = math.nextafter(1.0, 2.0)
        moving_row.position = 9.0
        hidden_row.position = 0.0
        self.db.commit()
        self.db.refresh(moving_row)

        refused = self.alice.post(f"/api/tasks/{moving['id']}/move", json={
            "before_id": first["id"], "after_id": last["id"],
            "expected_revision": moving_row.revision,
        })

        self.assertEqual(refused.status_code, 409, refused.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(WorkItem, first["id"]).position, 1.0)
        self.assertEqual(self.db.get(WorkItem, last["id"]).position, math.nextafter(1.0, 2.0))
        self.assertEqual(self.db.get(WorkItem, moving["id"]).position, 9.0)
        self.assertEqual(self.db.get(WorkItem, hidden["id"]).position, 0.0)

    def test_concurrent_relative_moves_with_same_revision_have_one_winner(self):
        first = self._create("first")
        moving = self._create("moving")
        last = self._create("last")
        other_client = self.client("alice")
        def move(client):
            return client.post(f"/api/tasks/{moving['id']}/move", json={
                "before_id": first["id"], "after_id": None,
                "expected_revision": moving["revision"],
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(move, (self.alice, other_client)))

        self.assertEqual(sorted(response.status_code for response in responses), [200, 409])
        current = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual(current["revision"], moving["revision"] + 1)

    def test_concurrent_cross_status_moves_with_same_revision_have_one_winner(self):
        target = self._create("target todo", status="todo")
        moving = self._create("moving backlog", status="backlog")
        other_client = self.client("alice")
        def move(client):
            return client.post(f"/api/tasks/{moving['id']}/move", json={
                "status": "todo", "before_id": target["id"], "after_id": None,
                "expected_revision": moving["revision"],
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(move, (self.alice, other_client)))

        self.assertEqual(sorted(response.status_code for response in responses), [200, 409])
        current = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual((current["status"], current["revision"]),
                         ("todo", moving["revision"] + 1))

    def test_create_racing_with_move_does_not_let_move_use_stale_head_anchor(self):
        from routes import tasks_api
        from services import collab_service

        moving = self._create("move to head", status="todo")
        anchor = self._create("existing head", status="todo")
        row = self.db.get(WorkItem, moving["id"])
        row.position = 100.0
        anchor_row = self.db.get(WorkItem, anchor["id"])
        anchor_row.position = 0.0
        self.db.commit()
        self.db.refresh(row)
        moving["revision"] = row.revision
        other_client = self.client("alice")
        move_snapshot_ready = Event()
        release_move = Event()
        create_entered_service = Event()
        original_move_position = tasks_api._move_position
        original_create_item = collab_service.create_item

        def pause_after_move_snapshot(before, after):
            move_snapshot_ready.set()
            if not release_move.wait(timeout=10):
                raise TimeoutError("test did not release the relative move")
            return original_move_position(before, after)

        def observe_create_item(*args, **kwargs):
            create_entered_service.set()
            return original_create_item(*args, **kwargs)

        def move_task():
            return self.alice.post(f"/api/tasks/{moving['id']}/move", json={
                "before_id": None, "after_id": anchor["id"],
                "expected_revision": moving["revision"],
            })

        def create_task():
            return other_client.post("/api/tasks", json={"title": "racing new head", "status": "todo"})

        with patch("routes.tasks_api._move_position", side_effect=pause_after_move_snapshot), \
                patch("services.collab_service.create_item", side_effect=observe_create_item):
            with ThreadPoolExecutor(max_workers=2) as pool:
                move_future = pool.submit(move_task)
                self.assertTrue(move_snapshot_ready.wait(timeout=10), "move did not reach its locked snapshot")
                create_future = pool.submit(create_task)
                try:
                    self.assertTrue(create_entered_service.wait(timeout=10),
                                    "concurrent create did not reach the serialized creation path")
                    try:
                        create_future.result(timeout=0.5)
                    except TimeoutError:
                        pass
                    else:
                        self.fail("same-status creation passed an in-flight move ordering lock")
                finally:
                    release_move.set()
                moved = move_future.result(timeout=10)
                created = create_future.result(timeout=10)

        self.assertEqual(created.status_code, 200, created.text)
        current_moving = self.alice.get(f"/api/tasks/{moving['id']}").json()["task"]
        self.assertEqual(moved.status_code, 200, moved.text)
        tasks = self.alice.get("/api/tasks", params={
            "status": "todo", "sort": "position", "limit": 20,
        }).json()["tasks"]
        self.assertEqual([task["id"] for task in tasks[:3]],
                         [created.json()["task"]["id"], moving["id"], anchor["id"]])


class TaskPositionMigrationTests(unittest.TestCase):
    def test_migration_backfills_per_status_order_and_is_idempotent(self):
        from sqlalchemy import text
        from tests._mysql_harness import disposable_mysql_database
        import migrations

        with disposable_mysql_database() as engine:
            with engine.begin() as connection:
                connection.execute(text(
                    "CREATE TABLE work_items ("
                    "id INT AUTO_INCREMENT PRIMARY KEY, status VARCHAR(24) NOT NULL, "
                    "updated_at DATETIME NULL)"
                ))
                connection.execute(text(
                    "INSERT INTO work_items (id, status, updated_at) VALUES "
                    "(1, 'todo', '2026-01-01 00:00:00'), "
                    "(2, 'todo', '2026-01-02 00:00:00'), "
                    "(3, 'backlog', '2026-01-03 00:00:00')"
                ))
            raw = engine.raw_connection()
            try:
                migration = [row for row in migrations.MIGRATIONS if row[0] == "103_task_position"]
                self.assertEqual(len(migration), 1, "task position migration must be registered")
                self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), ["103_task_position"])
                self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), [])
                raw.commit()
            finally:
                raw.close()
            with engine.connect() as connection:
                rows = connection.execute(text(
                    "SELECT id, status, position FROM work_items ORDER BY status, position"
                )).all()
            self.assertEqual(rows, [(3, "backlog", 0.0),
                                    (2, "todo", 0.0), (1, "todo", 1.0)])

