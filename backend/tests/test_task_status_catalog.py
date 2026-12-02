"""Workspace-owned status catalog APIs and task status validation."""
import unittest

from tests._auth_harness import AuthHarness
from models.task_status import TaskStatusCatalog
from models.workspace import Workspace, WorkspaceMember
from models.collab import WorkItem
from services import collab_service


class TaskStatusCatalogApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.root = self.client("root")
        self.alice = self.client("alice")
        self.workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        self.headers = {"X-Workspace-ID": str(self.workspace_id)}

    def test_catalog_exposes_exactly_seven_immutable_builtins_by_default(self):
        response = self.alice.get("/api/task-statuses", headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        statuses = response.json()["statuses"]
        self.assertEqual([row["key"] for row in statuses], [
            "backlog", "todo", "in_progress", "in_review", "blocked", "done", "cancelled",
        ])
        self.assertEqual([row["category"] for row in statuses], [
            "unstarted", "unstarted", "started", "started", "started", "done", "closed",
        ])
        self.assertTrue(all(row["is_system"] for row in statuses))

    def test_only_workspace_manager_can_create_custom_status_and_task_uses_it(self):
        denied = self.alice.post("/api/task-statuses", headers=self.headers, json={
            "key": "qa_review", "name": "QA Review", "category": "started",
        })
        self.assertEqual(denied.status_code, 403, denied.text)

        created = self.root.post("/api/task-statuses", headers=self.headers, json={
            "key": "qa_review", "name": "QA Review", "category": "started",
            "color": "#7c3aed",
        })
        self.assertEqual(created.status_code, 201, created.text)
        task = self.alice.post("/api/tasks", headers=self.headers, json={
            "title": "自定义状态任务", "status": "qa_review",
        })
        self.assertEqual(task.status_code, 200, task.text)
        self.assertEqual(task.json()["task"]["status"], "qa_review")
        self.assertEqual(self.db.query(WorkItem).filter_by(status="qa_review").count(), 1)

    def test_status_key_is_derived_from_name_and_disambiguated_under_workspace_lock(self):
        first = self.root.post("/api/task-statuses", headers=self.headers, json={
            "name": "待客户确认", "category": "started",
        })
        second = self.root.post("/api/task-statuses", headers=self.headers, json={
            "name": "待供应商确认", "category": "started",
        })
        readable = self.root.post("/api/task-statuses", headers=self.headers, json={
            "name": "Human Review", "category": "started",
        })

        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(readable.status_code, 201, readable.text)
        self.assertEqual(first.json()["status"]["key"], "started_2")
        self.assertEqual(second.json()["status"]["key"], "started_3")
        self.assertEqual(readable.json()["status"]["key"], "human_review")

    def test_status_presentation_values_follow_mutica_contract(self):
        created = self.root.post("/api/task-statuses", headers=self.headers, json={
            "name": "审阅中", "category": "started", "color": "aabbcc",
            "icon": "three_quarters", "description": "x" * 256,
        })
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["status"]["color"], "#aabbcc")
        self.assertEqual(created.json()["status"]["icon"], "three_quarters")
        self.assertEqual(len(created.json()["status"]["description"]), 256)
        invalid = self.root.post("/api/task-statuses", headers=self.headers, json={
            "name": "无效图标状态", "category": "started", "icon": "arbitrary-css",
        })
        self.assertEqual(invalid.status_code, 400, invalid.text)

    def test_builtin_cannot_be_renamed_and_in_use_custom_status_cannot_be_archived(self):
        changed = self.root.patch("/api/task-statuses/backlog", headers=self.headers, json={
            "name": "Renamed",
        })
        self.assertEqual(changed.status_code, 400, changed.text)
        created = self.root.post("/api/task-statuses", headers=self.headers, json={
            "key": "qa_review", "name": "QA Review", "category": "started",
        })
        self.assertEqual(created.status_code, 201, created.text)
        self.alice.post("/api/tasks", headers=self.headers, json={
            "title": "自定义状态任务", "status": "qa_review",
        })
        archived = self.root.delete("/api/task-statuses/qa_review", headers=self.headers)
        self.assertEqual(archived.status_code, 409, archived.text)
        self.assertIsNotNone(self.db.query(TaskStatusCatalog).filter_by(
            workspace_id=self.workspace_id, status_key="qa_review", archived_at=None,
        ).one_or_none())

    def test_custom_status_catalog_is_workspace_scoped(self):
        created = self.root.post("/api/workspaces", json={"name": "第二状态空间"})
        self.assertEqual(created.status_code, 201, created.text)
        second_id = created.json()["workspace"]["id"]
        custom = self.root.post("/api/task-statuses", headers=self.headers, json={
            "key": "qa_review", "name": "QA Review", "category": "started",
        })
        self.assertEqual(custom.status_code, 201, custom.text)
        second_statuses = self.alice.get("/api/task-statuses", headers={
            "X-Workspace-ID": str(second_id),
        })
        self.assertEqual(second_statuses.status_code, 404,
                         "nonmember cannot read another workspace's status catalog")
        # The creator is a member of the newly-created workspace.
        self.db.add(WorkspaceMember(workspace_id=second_id, user_id="alice", role="member"))
        self.db.commit()
        second_statuses = self.alice.get("/api/task-statuses", headers={
            "X-Workspace-ID": str(second_id),
        })
        self.assertEqual(second_statuses.status_code, 200, second_statuses.text)
        self.assertEqual(len(second_statuses.json()["statuses"]), 7)
        rejected = self.alice.post("/api/tasks", headers={"X-Workspace-ID": str(second_id)}, json={
            "title": "不跨工作区复用状态", "status": "qa_review",
        })
        self.assertEqual(rejected.status_code, 400, rejected.text)

    def test_custom_done_category_does_not_cancel_already_queued_runs(self):
        row = TaskStatusCatalog(
            workspace_id=self.workspace_id, status_key="verified_done", name="Verified",
            category="done", is_system=False, position=7,
        )
        self.db.add(row)
        self.db.commit()
        task = collab_service.create_item(
            self.db, creator="alice", title="自定义终态", status="backlog",
            workspace_id=self.workspace_id,
        )
        run = collab_service.record_run(self.db, task, "custom-terminal-run", status="queued", agent_id=1)
        collab_service.change_status(self.db, task, "alice", "verified_done")
        self.db.refresh(run)
        self.assertEqual(task.status, "verified_done")
        self.assertEqual(run.status, "queued")

    def test_custom_terminal_categories_are_reflected_in_child_stage_summary(self):
        for key, name, category in (
            ("verified", "已验收", "done"),
            ("wont_do", "不再处理", "closed"),
        ):
            created = self.root.post("/api/task-statuses", headers=self.headers, json={
                "key": key, "name": name, "category": category,
            })
            self.assertEqual(created.status_code, 201, created.text)
        parent = self.alice.post("/api/tasks", headers=self.headers, json={
            "title": "阶段父任务",
        }).json()["task"]
        done = self.alice.post("/api/tasks", headers=self.headers, json={
            "title": "已验收子任务", "parent_id": parent["id"], "stage": 1,
            "status": "verified",
        }).json()["task"]
        closed = self.alice.post("/api/tasks", headers=self.headers, json={
            "title": "关闭子任务", "parent_id": parent["id"], "stage": 2,
            "status": "wont_do",
        }).json()["task"]

        response = self.alice.get(f"/api/tasks/{parent['id']}/children", headers=self.headers)

        self.assertEqual(response.status_code, 200, response.text)
        stages = response.json()["stages"]
        self.assertEqual(stages["items"], [
            {"stage": 1, "total": 1, "done": 1, "cancelled": 0, "open": 0},
            {"stage": 2, "total": 1, "done": 0, "cancelled": 1, "open": 0},
        ])
        self.assertEqual(done["status"], "verified")
        self.assertEqual(closed["status"], "wont_do")
