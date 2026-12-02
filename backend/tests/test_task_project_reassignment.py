"""Task project reassignment must respect project ACL and hierarchy boundaries."""
import unittest
from sqlalchemy.exc import IntegrityError

from models.project import Project, ProjectMember
from models.task_metadata import TaskLabel, TaskPropertyDefinition
from models.workspace import Workspace, WorkspaceMember
from models.collab import WorkItem
from services.collab_service import create_item
from tests._auth_harness import AuthHarness


class TaskProjectReassignmentTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")

    def test_task_manager_can_move_standalone_task_into_accessible_project(self):
        project = Project(owner_id="alice", name="Alice project")
        self.db.add(project)
        self.db.flush()
        task = create_item(self.db, creator="alice", title="Move me")
        self.db.commit()

        response = self.alice.put(f"/api/tasks/{task.id}", json={
            "project_id": project.id,
            "expected_revision": task.revision,
        })

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["task"]["project_id"], project.id)
        self.assertEqual(response.json()["task"]["revision"], task.revision + 1)

    def test_task_manager_cannot_move_task_into_unavailable_private_project(self):
        project = Project(owner_id="bob", name="Bob private project")
        self.db.add(project)
        self.db.flush()
        task = create_item(self.db, creator="alice", title="Stay private")
        self.db.commit()

        response = self.alice.put(f"/api/tasks/{task.id}", json={
            "project_id": project.id,
            "expected_revision": task.revision,
        })

        self.assertEqual(response.status_code, 404, response.text)
        self.db.refresh(task)
        self.assertIsNone(task.project_id)

    def test_project_member_revocation_hides_tasks_and_blocks_status_mutation(self):
        project = Project(owner_id="alice", name="Revoked project task access")
        self.db.add(project)
        self.db.flush()
        membership = ProjectMember(project_id=project.id, user_id="bob", added_by="alice")
        self.db.add(membership)
        task = create_item(self.db, creator="alice", title="Project member task",
                           project_id=project.id)
        self.db.commit()
        bob = self.client("bob")

        self.assertEqual(bob.get(f"/api/tasks/{task.id}").status_code, 200)
        self.assertEqual(bob.get("/api/tasks", params={"project_id": project.id}).json()["total"], 1)
        self.db.delete(membership)
        self.db.commit()

        self.assertEqual(bob.get(f"/api/tasks/{task.id}").status_code, 404)
        self.assertEqual(bob.get("/api/tasks", params={"project_id": project.id}).status_code, 404)
        facets = bob.get("/api/tasks/facets")
        self.assertEqual(facets.status_code, 200, facets.text)
        self.assertNotIn(project.id, [row["project_id"] for row in facets.json()["facets"]["project"]])
        groups = bob.get("/api/tasks/groups", params={"group_by": "project"})
        self.assertEqual(groups.status_code, 200, groups.text)
        self.assertNotIn(project.id, [row["project_id"] for row in groups.json()["groups"]])
        denied_status = bob.put(f"/api/tasks/{task.id}", json={
            "status": "in_progress", "expected_revision": task.revision,
        })
        self.assertEqual(denied_status.status_code, 404, denied_status.text)
        self.db.refresh(task)
        self.assertEqual(task.status, "backlog")

    def test_project_cannot_change_for_only_one_task_in_a_parent_tree(self):
        project = Project(owner_id="alice", name="Target project")
        self.db.add(project)
        self.db.flush()
        parent = create_item(self.db, creator="alice", title="Parent")
        child = create_item(self.db, creator="alice", title="Child")
        child.parent_id = parent.id
        self.db.commit()

        response = self.alice.put(f"/api/tasks/{parent.id}", json={
            "project_id": project.id,
            "expected_revision": parent.revision,
        })

        self.assertEqual(response.status_code, 409, response.text)
        self.db.refresh(parent)
        self.assertIsNone(parent.project_id)

    def test_project_workspace_cannot_change_while_tasks_reference_it(self):
        workspace = Workspace(name="Reassignment target", slug="project-reassignment-target",
                              created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        project = Project(owner_id="alice", name="Referenced project")
        self.db.add(project)
        self.db.flush()
        task = create_item(self.db, creator="alice", title="Project-linked task",
                           project_id=project.id)
        self.db.commit()

        with self.assertRaises(IntegrityError):
            self.db.query(Project).filter_by(id=project.id).update(
                {Project.workspace_id: workspace.id}, synchronize_session=False,
            )
            self.db.flush()
        self.db.rollback()
        self.db.refresh(project)
        self.db.refresh(task)
        self.assertEqual(project.workspace_id, 1)
        self.assertEqual((task.workspace_id, task.project_id), (1, project.id))

    def test_task_cannot_move_to_project_after_project_workspace_changes(self):
        workspace = Workspace(name="Moved project workspace", slug="moved-project-workspace",
                              created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        project = Project(owner_id="alice", name="Unreferenced project")
        self.db.add(project)
        self.db.flush()
        task = create_item(self.db, creator="alice", title="Standalone before project move")
        self.db.commit()

        project.workspace_id = workspace.id
        self.db.commit()
        response = self.alice.put(f"/api/tasks/{task.id}", json={
            "project_id": project.id, "expected_revision": task.revision,
        })
        self.assertEqual(response.status_code, 404, response.text)
        self.db.refresh(task)
        self.assertIsNone(task.project_id)

        task.project_id = project.id
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()
        self.db.refresh(task)
        self.assertEqual((task.workspace_id, task.project_id), (1, None))

    def test_task_metadata_catalogs_do_not_leak_projects_from_another_workspace(self):
        workspace = Workspace(name="Other workspace", slug="other-metadata-scope",
                              created_by="bob")
        self.db.add(workspace)
        self.db.flush()
        self.db.add_all((
            WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"),
            WorkspaceMember(workspace_id=workspace.id, user_id="bob", role="member"),
        ))
        project = Project(owner_id="bob", workspace_id=workspace.id,
                          name="Other workspace project")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="alice", added_by="bob"))
        self.db.add(TaskLabel(scope_type="project", scope_id=str(project.id), owner_id="bob",
                              name="FOREIGN_WORKSPACE_LABEL", normalized_name="foreign-workspace-label"))
        self.db.add(TaskPropertyDefinition(
            scope_type="project", scope_id=str(project.id), owner_id="bob",
            name="FOREIGN_WORKSPACE_PROPERTY", normalized_name="foreign-workspace-property",
            type="text", config_json="{}",
        ))
        foreign_task = create_item(self.db, creator="bob", title="Other workspace task",
                                   project_id=project.id, workspace_id=workspace.id)
        local_project = Project(owner_id="alice", name="Local workspace project")
        self.db.add(local_project)
        self.db.flush()
        local_task = create_item(self.db, creator="alice", title="Local workspace task",
                                 project_id=local_project.id)
        self.db.commit()

        labels = self.alice.get("/api/tasks/labels")
        self.assertEqual(labels.status_code, 200, labels.text)
        self.assertNotIn("FOREIGN_WORKSPACE_LABEL", labels.text)

        properties = self.alice.get("/api/tasks/properties")
        self.assertEqual(properties.status_code, 200, properties.text)
        self.assertNotIn("FOREIGN_WORKSPACE_PROPERTY", properties.text)
        default_tasks = self.alice.get("/api/tasks")
        self.assertEqual(default_tasks.status_code, 200, default_tasks.text)
        self.assertEqual([row["id"] for row in default_tasks.json()["tasks"]], [local_task.id])
        default_facets = self.alice.get("/api/tasks/facets")
        self.assertEqual(default_facets.status_code, 200, default_facets.text)
        self.assertNotIn(project.id, [row["project_id"] for row in
                                     default_facets.json()["facets"]["project"]])
        default_groups = self.alice.get("/api/tasks/groups", params={"group_by": "project"})
        self.assertEqual(default_groups.status_code, 200, default_groups.text)
        self.assertNotIn(project.id, [row["project_id"] for row in
                                     default_groups.json()["groups"]])
        self.assertEqual(self.alice.get("/api/tasks", params={"project_id": project.id}).status_code, 404)
        self.assertEqual(self.alice.get(f"/api/tasks/{foreign_task.id}").status_code, 404)
        denied_status = self.alice.put(f"/api/tasks/{foreign_task.id}", json={
            "status": "in_progress", "expected_revision": foreign_task.revision,
        })
        self.assertEqual(denied_status.status_code, 404, denied_status.text)
        self.db.refresh(foreign_task)
        self.assertEqual(foreign_task.status, "backlog")
        self.assertEqual(self.alice.get("/api/tasks/facets", params={
            "project_id": project.id,
        }).status_code, 404)
        self.assertEqual(self.alice.get("/api/tasks/groups", params={
            "group_by": "project", "project_id": project.id,
        }).status_code, 404)
        denied_create = self.alice.post("/api/tasks", json={
            "title": "Wrong workspace assignment", "project_id": project.id,
        })
        self.assertEqual(denied_create.status_code, 404, denied_create.text)
        standalone = create_item(self.db, creator="alice", title="Wrong workspace move")
        self.db.commit()
        denied_move = self.alice.put(f"/api/tasks/{standalone.id}", json={
            "project_id": project.id, "expected_revision": standalone.revision,
        })
        self.assertEqual(denied_move.status_code, 404, denied_move.text)
        self.db.refresh(standalone)
        self.assertIsNone(standalone.project_id)

        selected = {"X-Workspace-ID": str(workspace.id)}
        selected_labels = self.alice.get("/api/tasks/labels", headers=selected)
        self.assertEqual(selected_labels.status_code, 200, selected_labels.text)
        self.assertIn("FOREIGN_WORKSPACE_LABEL", selected_labels.text)
        selected_properties = self.alice.get("/api/tasks/properties", headers=selected)
        self.assertEqual(selected_properties.status_code, 200, selected_properties.text)
        self.assertIn("FOREIGN_WORKSPACE_PROPERTY", selected_properties.text)
        selected_tasks = self.alice.get("/api/tasks", params={"project_id": project.id}, headers=selected)
        self.assertEqual(selected_tasks.status_code, 200, selected_tasks.text)
        self.assertEqual([row["id"] for row in selected_tasks.json()["tasks"]], [foreign_task.id])
        selected_groups = self.alice.get("/api/tasks/groups", params={
            "group_by": "project", "project_id": project.id,
        }, headers=selected)
        self.assertEqual(selected_groups.status_code, 200, selected_groups.text)
        self.assertEqual(selected_groups.json()["total"], 1)
        allowed_create = self.alice.post("/api/tasks", json={
            "title": "Selected workspace assignment", "project_id": project.id,
        }, headers=selected)
        self.assertEqual(allowed_create.status_code, 200, allowed_create.text)
        created_id = allowed_create.json()["task"]["id"]
        self.db.expire_all()
        created = self.db.query(WorkItem).filter_by(id=created_id).one()
        self.assertEqual((created.workspace_id, created.project_id), (workspace.id, project.id))


if __name__ == "__main__":
    unittest.main()
