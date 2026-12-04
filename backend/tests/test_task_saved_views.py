"""MySQL API contract for task views saved per user."""
import unittest

from tests._auth_harness import AuthHarness


class TaskSavedViewTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")

    def test_saved_view_crud_round_trips_filters_and_is_private_to_owner(self):
        filters = {
            "status": "in_review",
            "priority": "high",
            "labelId": "19",
            "creatorId": "alice",
            "boardGroupBy": "label",
            "tableGroupBy": "priority",
            "tableColumns": ["title", "identifier", "status", "project"],
            "tableColumnWidths": {"title": 420, "identifier": 140, "project": 220},
            "scheduled": True,
            "sort": "start_date",
            "direction": "desc",
        }
        created = self.alice.post("/api/tasks/views", json={
            "name": "需要我验收",
            "filters": filters,
        })
        self.assertEqual(created.status_code, 201, created.text)
        saved = created.json()["view"]
        self.assertEqual(saved["name"], "需要我验收")
        self.assertEqual(saved["filters"], filters)
        view_id = saved["id"]

        alice_list = self.alice.get("/api/tasks/views")
        self.assertEqual(alice_list.status_code, 200, alice_list.text)
        self.assertEqual([row["id"] for row in alice_list.json()["views"]], [view_id])
        self.assertEqual(self.bob.get("/api/tasks/views").json()["views"], [])
        self.assertEqual(self.bob.get(f"/api/tasks/views/{view_id}").status_code, 404)

        updated_filters = {"status": "blocked", "sort": "created_at", "direction": "asc"}
        updated = self.alice.put(f"/api/tasks/views/{view_id}", json={
            "name": "阻塞任务",
            "filters": updated_filters,
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["view"]["filters"], updated_filters)
        self.assertEqual(self.bob.delete(f"/api/tasks/views/{view_id}").status_code, 404)

        deleted = self.alice.delete(f"/api/tasks/views/{view_id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(self.alice.get("/api/tasks/views").json()["views"], [])

    def test_saved_view_rejects_non_object_filters_and_blank_name(self):
        response = self.alice.post("/api/tasks/views", json={
            "name": "空条件", "filters": ["in_review"],
        })
        self.assertEqual(response.status_code, 400, response.text)

        response = self.alice.post("/api/tasks/views", json={
            "name": "未知筛选", "filters": {"admin_only": True},
        })
        self.assertEqual(response.status_code, 400, response.text)

        response = self.alice.post("/api/tasks/views", json={
            "name": "无效标签", "filters": {"labelId": "0"},
        })
        self.assertEqual(response.status_code, 400, response.text)

        for columns in (["status"], ["status", "title"], ["title", "unknown"], ["title", "title"], "title"):
            response = self.alice.post("/api/tasks/views", json={
                "name": "无效表格列", "filters": {"tableColumns": columns},
            })
            self.assertEqual(response.status_code, 400, response.text)

        for widths in ({"unknown": 200}, {"title": 99}, {"title": "wide"}, []):
            response = self.alice.post("/api/tasks/views", json={
                "name": "无效列宽", "filters": {"tableColumnWidths": widths},
            })
            self.assertEqual(response.status_code, 400, response.text)

        response = self.alice.post("/api/tasks/views", json={
            "name": "  ", "filters": {},
        })
        self.assertEqual(response.status_code, 400, response.text)

    def test_current_web_filter_shape_round_trips(self):
        filters = {
            "statuses": ["todo"], "priorities": ["high"], "assignees": ["agent:1"],
            "creators": ["alice"], "projects": ["1"], "labels": [1],
            "includeNoAssignee": False, "includeNoProject": False, "runningOnly": False,
            "dateFilter": None, "sort": "position",
            "tableColumns": ["title", "project", "assignee"],
            "tableColumnWidths": {"project": 320},
        }
        response = self.alice.post("/api/tasks/views", json={"name": "当前页面完整筛选", "filters": filters})
        self.assertEqual(response.status_code, 201, response.text)
        view_id = response.json()["view"]["id"]
        fetched = self.alice.get(f"/api/tasks/views/{view_id}")
        self.assertEqual(fetched.json()["view"]["filters"], filters)

        invalid = self.alice.post("/api/tasks/views", json={
            "name": "无效多值筛选", "filters": {"assignees": "agent:1"},
        })
        self.assertEqual(invalid.status_code, 400, invalid.text)

    def test_saved_view_names_are_unique_per_owner(self):
        payload = {"name": "同名视图", "filters": {}}
        self.assertEqual(self.alice.post("/api/tasks/views", json=payload).status_code, 201)
        self.assertEqual(self.bob.post("/api/tasks/views", json=payload).status_code, 201)
        duplicate = self.alice.post("/api/tasks/views", json=payload)
        self.assertEqual(duplicate.status_code, 409, duplicate.text)

