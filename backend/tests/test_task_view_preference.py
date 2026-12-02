"""The view bar preference is private and scoped independently of saved filters."""
import unittest

from models.project import Project
from models.workspace import Workspace, WorkspaceMember
from tests._auth_harness import AuthHarness


class TaskViewPreferenceTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def test_private_cross_device_roundtrip_and_empty_document(self):
        alice = self.client("alice")
        bob = self.client("bob")
        path = "/api/tasks/view-preference?scope_type=workspace"
        self.assertEqual(alice.get(path).json()["prefs"], {})
        prefs = {"hidden": ["view:9"], "order": ["builtin:all", "view:9"]}
        saved = alice.put("/api/tasks/view-preference", json={
            "scope_type": "workspace", "prefs": prefs,
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["prefs"], prefs)
        self.assertEqual(self.client("alice").get(path).json()["prefs"], prefs)
        self.assertEqual(bob.get(path).json()["prefs"], {})
        self.assertEqual(bob.put("/api/tasks/view-preference", json={
            "scope_type": "workspace", "prefs": {"hidden": ["builtin:all"]},
        }).status_code, 200)
        self.assertEqual(alice.get(path).json()["prefs"], prefs)
        self.assertEqual(alice.put("/api/tasks/view-preference", json={
            "scope_type": "workspace", "prefs": {},
        }).json()["prefs"], {})

    def test_scope_and_membership_boundaries(self):
        alice = self.client("alice")
        self.assertEqual(alice.put("/api/tasks/view-preference", json={
            "scope_type": "my", "prefs": {"order": ["builtin:assigned"]},
        }).status_code, 200)
        self.assertEqual(alice.get("/api/tasks/view-preference?scope_type=workspace").json()["prefs"], {})
        self.assertEqual(alice.get("/api/tasks/view-preference?scope_type=my").json()["prefs"]["order"],
                         ["builtin:assigned"])
        project = Project(owner_id="alice", name="Visible", workspace_id=1)
        self.db.add(project)
        self.db.commit()
        path = f"/api/tasks/view-preference?scope_type=project&scope_id={project.id}"
        self.assertEqual(alice.get(path).status_code, 200)
        self.assertEqual(self.client("bob").get(path).status_code, 404)
        other = Workspace(name="Other", slug="other", created_by="root")
        self.db.add(other)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=other.id, user_id="root", role="owner"))
        self.db.commit()
        self.assertEqual(alice.get("/api/tasks/view-preference?scope_type=workspace",
                                   headers={"X-Workspace-ID": str(other.id)}).status_code, 404)

    def test_bad_scope_and_payload(self):
        alice = self.client("alice")
        self.assertEqual(alice.get("/api/tasks/view-preference?scope_type=wrong").status_code, 400)
        self.assertEqual(alice.get("/api/tasks/view-preference?scope_type=project").status_code, 400)
        self.assertEqual(alice.put("/api/tasks/view-preference", json={
            "scope_type": "workspace", "prefs": ["bad"],
        }).status_code, 400)

    def test_membership_removal_clears_private_preferences(self):
        root = self.client("root")
        self.assertEqual(self.client("alice").put("/api/tasks/view-preference", json={
            "scope_type": "workspace", "prefs": {"hidden": ["view:3"]},
        }).status_code, 200)
        member = self.db.query(WorkspaceMember).filter_by(workspace_id=1, user_id="alice").one()
        self.assertEqual(root.delete(f"/api/workspaces/1/members/{member.id}").status_code, 204)
        from models.task_view_preference import TaskViewPreference
        self.db.expire_all()
        self.assertEqual(self.db.query(TaskViewPreference).filter_by(workspace_id=1,
                         user_id="alice").count(), 0)
        self.assertEqual(self.client("alice").get(
            "/api/tasks/view-preference?scope_type=workspace").status_code, 404)

    def test_project_delete_clears_scoped_preferences(self):
        alice = self.client("alice")
        project = Project(owner_id="alice", name="To delete", workspace_id=1)
        self.db.add(project)
        self.db.commit()
        project_id = project.id
        self.assertEqual(alice.put("/api/tasks/view-preference", json={
            "scope_type": "project", "scope_id": str(project_id),
            "prefs": {"order": ["builtin:all"]},
        }).status_code, 200)
        self.assertEqual(alice.delete(f"/api/projects/{project_id}").status_code, 200)
        from models.task_view_preference import TaskViewPreference
        self.db.expire_all()
        self.assertEqual(self.db.query(TaskViewPreference).filter_by(scope_type="project",
                         scope_id=str(project_id)).count(), 0)
