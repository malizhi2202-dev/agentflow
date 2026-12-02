"""Team task visibility must match detail, list, groups and facets ACLs."""
import unittest

from models.project import Project, ProjectMember
from models.teams import Team, TeamMember
from models.collab import InboxItem
from models.automation import Automation, AutomationCollaborator, AutomationRun
from services.collab_service import create_item, notify
from tests._auth_harness import AuthHarness


class TaskTeamAclVisibilityTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")

    def test_team_member_sees_projectless_team_task_across_task_queries(self):
        team = Team(slug="acl-visible-team", name="ACL visible team", owner_user_id="alice")
        private_project = Project(owner_id="alice", name="private project")
        member_project = Project(owner_id="alice", name="member project")
        self.db.add_all([team, private_project, member_project])
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.add(ProjectMember(project_id=member_project.id, user_id="bob", added_by="alice"))

        shared = create_item(self.db, creator="alice", title="team shared task")
        shared.assignee_kind = "team"
        shared.assignee_id = str(team.id)
        shared.status = "todo"

        private = create_item(self.db, creator="alice", title="private project team task")
        private.assignee_kind = "team"
        private.assignee_id = str(team.id)
        private.project_id = private_project.id
        private.status = "todo"

        project_shared = create_item(self.db, creator="alice", title="project member task")
        project_shared.project_id = member_project.id
        project_shared.status = "todo"
        self.db.commit()

        # Team membership grants access to the standalone task's detail, but
        # must not grant access to the same Team's task inside a private project.
        self.assertEqual(self.bob.get(f"/api/tasks/{shared.id}").status_code, 200)
        self.assertEqual(self.bob.get(f"/api/tasks/{private.id}").status_code, 404)
        self.assertEqual(self.bob.get(f"/api/tasks/{project_shared.id}").status_code, 200)

        listed = self.bob.get("/api/tasks", params={"limit": 500})
        self.assertEqual(listed.status_code, 200, listed.text)
        listed_body = listed.json()
        listed_ids = {task["id"] for task in listed_body["tasks"]}
        list_observation = {
            "total": listed_body["total"],
            "shared_present": shared.id in listed_ids,
            "project_shared_present": project_shared.id in listed_ids,
            "private_present": private.id in listed_ids,
        }

        groups = self.bob.get("/api/tasks/groups", params={
            "group_by": "status", "limit": 50,
        })
        self.assertEqual(groups.status_code, 200, groups.text)
        todo_group = next(row for row in groups.json()["groups"] if row["key"] == "todo")
        group_observation = {
            "total": groups.json()["total"],
            "todo_count": todo_group["count"],
        }

        facets = self.bob.get("/api/tasks/facets")
        self.assertEqual(facets.status_code, 200, facets.text)
        todo_facet = next(row for row in facets.json()["facets"]["status"] if row["value"] == "todo")
        facet_observation = {
            "total": facets.json()["total"],
            "todo_count": todo_facet["count"],
        }

        self.maxDiff = None
        self.assertEqual({"list": list_observation, "groups": group_observation,
                          "facets": facet_observation}, {
            "list": {"total": 2, "shared_present": True,
                     "project_shared_present": True, "private_present": False},
            "groups": {"total": 2, "todo_count": 2},
            "facets": {"total": 2, "todo_count": 2},
        })

    def test_inbox_hides_private_project_snapshot_after_member_revocation(self):
        project = Project(owner_id="alice", name="inbox private project", visibility="private")
        self.db.add(project)
        self.db.flush()
        membership = ProjectMember(project_id=project.id, user_id="bob", added_by="alice")
        self.db.add(membership)
        self.db.flush()
        item = create_item(self.db, creator="alice", title="private inbox snapshot")
        item.project_id = project.id
        self.db.commit()
        notify(self.db, item, "comment", actor="alice", mentions=["bob"],
               body="private project comment snapshot")
        inbox_row = self.db.query(InboxItem).filter_by(
            user_id="bob", work_item_id=item.id,
        ).one()

        before_revoke = self.bob.get("/api/inbox")
        self.assertEqual(before_revoke.status_code, 200, before_revoke.text)
        self.assertTrue(any(row["id"] == inbox_row.id for row in
                            before_revoke.json()["action_required"] + before_revoke.json()["muted"]))

        self.db.delete(membership)
        self.db.commit()

        inbox = self.bob.get("/api/inbox")
        self.assertEqual(inbox.status_code, 200, inbox.text)
        visible = inbox.json()["action_required"] + inbox.json()["muted"]
        self.assertFalse(any(row.get("title") == "private inbox snapshot"
                             or row.get("body") == "private project comment snapshot"
                             for row in visible))
        count = self.bob.get("/api/inbox/count")
        self.assertEqual(count.status_code, 200, count.text)
        self.assertEqual(count.json()["unread"], 0)
        read = self.bob.post(f"/api/inbox/{inbox_row.id}/read")
        self.assertEqual(read.status_code, 404, read.text)

    def test_inbox_hides_automation_snapshot_after_collaborator_revocation(self):
        from models.workspace import Workspace

        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        automation = Automation(owner_id="alice", name="private automation",
                                workspace_id=workspace.id)
        self.db.add(automation)
        self.db.flush()
        collaborator = AutomationCollaborator(
            automation_id=automation.id, user_id="bob", granted_by="alice",
        )
        run = AutomationRun(automation_id=automation.id, workspace_id=workspace.id)
        self.db.add_all([collaborator, run])
        self.db.flush()
        inbox_row = InboxItem(user_id="bob", automation_id=automation.id,
                              event_type="automation", title="private automation snapshot",
                              body="private automation details")
        self.db.add(inbox_row)
        self.db.commit()

        before_revoke = self.bob.get("/api/inbox")
        self.assertEqual(before_revoke.status_code, 200, before_revoke.text)
        visible_before = before_revoke.json()["action_required"] + before_revoke.json()["muted"]
        self.assertTrue(any(row["id"] == inbox_row.id for row in visible_before))

        self.db.delete(collaborator)
        self.db.commit()

        inbox = self.bob.get("/api/inbox")
        self.assertEqual(inbox.status_code, 200, inbox.text)
        visible_after = inbox.json()["action_required"] + inbox.json()["muted"]
        self.assertFalse(any(row.get("title") == "private automation snapshot"
                             or row.get("body") == "private automation details"
                             for row in visible_after))
        count = self.bob.get("/api/inbox/count")
        self.assertEqual(count.status_code, 200, count.text)
        self.assertEqual(count.json()["unread"], 0)
        read = self.bob.post(f"/api/inbox/{inbox_row.id}/read")
        self.assertEqual(read.status_code, 404, read.text)


if __name__ == "__main__":
    unittest.main()
