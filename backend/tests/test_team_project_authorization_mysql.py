"""MySQL regressions for explicit project access and canonical Team task management."""
import unittest
import hashlib

from fastapi import HTTPException

from models.collab import WorkItem
from models.memory_space import MemorySpace, MemorySpaceEntry
from models.project import Project, ProjectMember
from models.project_resource import ProjectResource
from models.teams import Team, TeamMember
from models.workspace import Workspace, WorkspaceMember
from routes.tasks_api import _require_task_manager
from services.project_access import can_read_project, can_use_project
from tests._auth_harness import AuthHarness


class TeamProjectAuthorizationTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member"),
             ("carol", "member"), ("dave", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        self.team = Team(slug="authorization", name="Authorization", owner_user_id="bob",
                         legacy_squad_id=9001)
        self.db.add(self.team)
        self.db.flush()
        self.db.add_all([TeamMember(team_id=self.team.id, user_id="carol", role="member"),
                         TeamMember(team_id=self.team.id, user_id="dave", role="admin")])
        self.db.commit()

    def project(self, lead_kind="team", lead_id=None):
        project = Project(owner_id="alice", name="Private project", visibility="private",
                          lead_kind=lead_kind, lead_id=lead_id or str(self.team.id))
        self.db.add(project)
        self.db.flush()
        self.db.commit()
        return project

    def other_workspace(self, *, members=("alice", "bob")):
        slug = "second-" + hashlib.sha1(self._testMethodName.encode()).hexdigest()[:12]
        workspace = Workspace(name="Second workspace", slug=slug,
                               created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add_all(WorkspaceMember(
            workspace_id=workspace.id, user_id=user_id, role="member",
        ) for user_id in members)
        self.db.commit()
        return workspace

    def task(self, **fields):
        task = WorkItem(title="Private task", creator_id="alice", originator_id="alice",
                        accountable_id="alice", **fields)
        self.db.add(task)
        self.db.commit()
        return task

    def test_team_lead_never_implicitly_grants_private_project_access(self):
        for kind, ref in (("team", str(self.team.id)), ("squad", "9001"), ("member", "carol")):
            project = self.project(kind, ref)
            for uid in ("bob", "carol", "dave"):
                with self.subTest(kind=kind, user=uid):
                    user = {"id": uid, "role": "member"}
                    self.assertFalse(can_read_project(self.db, project, user))
                    self.assertFalse(can_use_project(self.db, project, user))
                    client = self.client(uid)
                    response = client.get(f"/api/projects/{project.id}")
                    self.assertEqual(response.status_code, 404, response.text)
                    ids = [row["id"] for row in client.get("/api/projects").json()["projects"]]
                    self.assertNotIn(project.id, ids)
                    self.assertEqual(client.post("/api/tasks", json={
                        "title": "Intrusion", "project_id": project.id,
                    }).status_code, 404)

    def test_team_membership_does_not_expose_private_project_tasks(self):
        project = self.project()
        for fields in ({}, {"team_id": str(self.team.id)},
                       {"assignee_kind": "team", "assignee_id": str(self.team.id)}):
            task = self.task(project_id=project.id, **fields)
            for uid in ("bob", "carol", "dave"):
                with self.subTest(fields=fields, user=uid):
                    client = self.client(uid)
                    self.assertEqual(client.get(f"/api/tasks/{task.id}").status_code, 404)
                    self.assertEqual(client.get(f"/api/tasks?project_id={project.id}").status_code, 404)

    def test_team_task_list_filters_private_project_tasks_before_pagination(self):
        from datetime import timedelta
        from services import team_service
        from time_utils import utcnow

        # Bob is only a TeamMember for this team. The private Project belongs
        # to Alice; Carol is its explicit ProjectMember.
        team = team_service.create_team(
            self.db, {"id": "alice"}, "private-project-list", "Private project list",
        )
        team_service.add_member(self.db, team, "bob")
        team_service.add_member(self.db, team, "carol")
        project = self.project(lead_id=str(team.id))
        self.db.add(ProjectMember(project_id=project.id, user_id="carol", added_by="alice"))

        private_task = self.task(project_id=project.id, team_id=str(team.id))
        private_task.title = "PRIVATE_PROJECT_TASK_TITLE_CANARY"
        private_task.description = "PRIVATE_PROJECT_TASK_DESCRIPTION_CANARY"
        normal_first = self.task(team_id=str(team.id))
        normal_first.title = "Ordinary team task first"
        normal_second = self.task(team_id=str(team.id))
        normal_second.title = "Ordinary team task second"
        now = utcnow()
        normal_first.updated_at = now + timedelta(seconds=10)
        normal_second.updated_at = now + timedelta(seconds=20)
        private_task.updated_at = now + timedelta(seconds=30)
        self.db.commit()

        bob = self.client("bob")
        base = f"/api/teams/{team.slug}/tasks"
        first = bob.get(f"{base}?limit=1&offset=0")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertNotIn("PRIVATE_PROJECT_TASK_TITLE_CANARY", first.text)
        self.assertNotIn("PRIVATE_PROJECT_TASK_DESCRIPTION_CANARY", first.text)
        self.assertEqual((first.json()["total"], [row["id"] for row in first.json()["tasks"]]),
                         (2, [normal_second.id]))

        second = bob.get(f"{base}?limit=1&offset=1")
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual((second.json()["total"], [row["id"] for row in second.json()["tasks"]]),
                         (2, [normal_first.id]))
        exhausted = bob.get(f"{base}?limit=1&offset=2")
        self.assertEqual(exhausted.status_code, 200, exhausted.text)
        self.assertEqual((exhausted.json()["total"], exhausted.json()["tasks"]), (2, []))

        private_only = bob.get(f"{base}?project_id={project.id}")
        self.assertEqual(private_only.status_code, 200, private_only.text)
        self.assertEqual((private_only.json()["total"], private_only.json()["tasks"]), (0, []))

        carol = self.client("carol")
        authorized = carol.get(f"{base}?project_id={project.id}")
        self.assertEqual(authorized.status_code, 200, authorized.text)
        self.assertEqual((authorized.json()["total"],
                          [row["id"] for row in authorized.json()["tasks"]]),
                         (1, [private_task.id]))
        self.assertIn("PRIVATE_PROJECT_TASK_TITLE_CANARY", authorized.text)

    def test_project_access_predicates_fail_closed_without_workspace_context(self):
        project = self.project()
        project.visibility = "public"
        self.db.commit()
        owner = {"id": "alice", "role": "member"}
        # Alice has one workspace, so the service can infer it unambiguously.
        self.assertTrue(can_read_project(self.db, project, owner))
        self.assertTrue(can_use_project(self.db, project, owner))
        from models.workspace import Workspace, WorkspaceMember
        other = Workspace(name="Alice other", slug="alice-other-acl", created_by="alice")
        self.db.add(other)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=other.id, user_id="alice", role="member"))
        self.db.commit()
        self.assertFalse(can_read_project(self.db, project, owner))
        self.assertFalse(can_use_project(self.db, project, owner))
        self.assertTrue(can_read_project(self.db, project, {**owner, "workspace_id": 1}))
        self.assertFalse(can_read_project(self.db, project, {**owner, "workspace_id": other.id}))

    def test_project_access_predicates_require_matching_workspace_when_context_is_present(self):
        from models.workspace import Workspace, WorkspaceMember
        project = self.project()
        workspace = Workspace(name="Other", slug="project-acl-other", created_by="bob")
        self.db.add(workspace)
        self.db.flush()
        self.db.add_all((
            WorkspaceMember(workspace_id=workspace.id, user_id="bob", role="member"),
            WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"),
        ))
        project.workspace_id = workspace.id
        self.db.commit()
        bob = {"id": "bob", "role": "member", "workspace_id": 1}
        self.assertFalse(can_read_project(self.db, project, bob))
        self.assertFalse(can_use_project(self.db, project, bob))
        self.assertFalse(can_read_project(self.db, project, {**bob, "workspace_id": workspace.id}))
        self.assertTrue(can_read_project(self.db, project, {**bob, "workspace_id": workspace.id, "id": "alice"}))

    def test_explicit_project_owner_member_and_public_read_remain_effective(self):
        project = self.project()
        task = self.task(project_id=project.id)
        self.db.add(ProjectMember(project_id=project.id, user_id="carol", added_by="alice"))
        self.db.commit()
        for uid in ("alice", "carol", "root"):
            client = self.client(uid)
            self.assertEqual(client.get(f"/api/projects/{project.id}").status_code, 200)
            self.assertEqual(client.get(f"/api/tasks/{task.id}").status_code, 200)
        project.visibility = "public"
        self.db.commit()
        self.assertTrue(can_read_project(self.db, project, {"id": "bob", "role": "member", "workspace_id": 1}))
        self.assertFalse(can_use_project(self.db, project, {"id": "bob", "role": "member", "workspace_id": 1}))

    def test_project_routes_are_isolated_by_selected_workspace(self):
        workspace = self.other_workspace()
        project = Project(owner_id="alice", workspace_id=workspace.id,
                          name="Workspace isolated project", visibility="private")
        self.db.add(project)
        self.db.flush()
        resource = ProjectResource(project_id=project.id, type="github_repo",
                                   url="https://example.invalid/private/repo", ref="main",
                                   created_by="alice")
        self.db.add(resource)
        space = MemorySpace(project_id=project.id, owner_id="alice", name="isolated memory")
        self.db.add(space)
        self.db.flush()
        entry = MemorySpaceEntry(memory_space_id=space.id, owner_id="alice",
                                 title="Private entry", content="Private content")
        self.db.add(entry)
        self.db.commit()

        alice = self.client("alice")
        # The same owner is a member of both workspaces. Omitting the selected
        # workspace must stay in the default workspace and must not leak this
        # Project through list, search, detail, or nested resource reads.
        listing = alice.get("/api/projects")
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertNotIn(project.id, [row["id"] for row in listing.json()["projects"]])
        search = alice.get("/api/projects/search?q=Workspace%20isolated")
        self.assertEqual(search.status_code, 200, search.text)
        self.assertNotIn(project.id, [row["id"] for row in search.json()["projects"]])
        read_routes = (
            ("GET", f"/api/projects/{project.id}"),
            ("GET", f"/api/projects/{project.id}/members"),
            ("GET", f"/api/projects/{project.id}/resources"),
            ("GET", f"/api/projects/{project.id}/memory-space/entries"),
            ("GET", f"/api/projects/{project.id}/memory-space/documents"),
            ("POST", f"/api/projects/{project.id}/parse"),
        )
        for method, path in read_routes:
            with self.subTest(method=method, path=path):
                response = alice.get(path) if method == "GET" else alice.post(path)
                self.assertEqual(response.status_code, 404, response.text)

        denied = [
            alice.put(f"/api/projects/{project.id}", json={"name": "cross-workspace mutation"}),
            alice.delete(f"/api/projects/{project.id}"),
            alice.post(f"/api/projects/{project.id}/members", json={"user_id": "carol"}),
            alice.delete(f"/api/projects/{project.id}/members/bob"),
            alice.post(f"/api/projects/{project.id}/resources", json={"type": "github_repo", "url": "https://example.invalid/x"}),
            alice.put(f"/api/projects/{project.id}/resources/{resource.id}", json={"ref": "changed"}),
            alice.delete(f"/api/projects/{project.id}/resources/{resource.id}"),
            alice.put(f"/api/projects/{project.id}/memory-space", json={"name": "changed"}),
            alice.post(f"/api/projects/{project.id}/memory-space/entries", json={"title": "intrusion", "content": "intrusion"}),
            alice.post(f"/api/projects/{project.id}/invoke-scene", json={"input": {}}),
            alice.post(f"/api/projects/{project.id}/parse", json={}),
        ]
        self.assertEqual([response.status_code for response in denied], [404] * len(denied),
                         [response.text for response in denied])
        self.db.expire_all()
        self.assertEqual(self.db.query(Project).filter_by(id=project.id).one().name,
                         "Workspace isolated project")
        self.assertEqual(self.db.query(ProjectResource).filter_by(id=resource.id).count(), 1)
        self.assertEqual(self.db.query(MemorySpaceEntry).filter_by(id=entry.id).count(), 1)

        selected = {"X-Workspace-ID": str(workspace.id)}
        visible = alice.get(f"/api/projects/{project.id}", headers=selected)
        self.assertEqual(visible.status_code, 200, visible.text)
        self.assertEqual(visible.json()["workspace_id"], workspace.id)
        self.assertEqual(alice.get(f"/api/projects/{project.id}/resources", headers=selected).status_code, 200)
        self.assertEqual(alice.get(f"/api/projects/{project.id}/memory-space/entries", headers=selected).status_code, 200)
        in_scope_list = alice.get("/api/projects", headers=selected)
        self.assertIn(project.id, [row["id"] for row in in_scope_list.json()["projects"]])
        in_scope_search = alice.get("/api/projects/search?q=Workspace%20isolated", headers=selected)
        self.assertIn(project.id, [row["id"] for row in in_scope_search.json()["projects"]])
        created = alice.post("/api/projects", headers=selected,
                             json={"name": "Created in selected workspace"})
        self.assertEqual(created.status_code, 200, created.text)
        created_id = created.json()["id"]
        self.assertEqual(created.json()["workspace_id"], workspace.id)
        updated = alice.put(f"/api/projects/{created_id}", headers=selected,
                            json={"name": "Updated in selected workspace"})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["name"], "Updated in selected workspace")
        self.assertEqual(alice.delete(f"/api/projects/{created_id}", headers=selected).status_code, 200)
        self.assertEqual(alice.get(f"/api/projects/{created_id}", headers=selected).status_code, 404)

    def test_public_and_project_member_reads_do_not_cross_workspace(self):
        workspace = self.other_workspace()
        public_project = Project(owner_id="alice", workspace_id=workspace.id,
                                 name="Public workspace project", visibility="public")
        member_project = Project(owner_id="alice", workspace_id=workspace.id,
                                 name="Member workspace project", visibility="private")
        self.db.add_all((public_project, member_project))
        self.db.flush()
        self.db.add(ProjectMember(project_id=member_project.id, user_id="bob", added_by="alice"))
        public_space = MemorySpace(project_id=public_project.id, owner_id="alice", name="public project memory")
        self.db.add(public_space)
        self.db.flush()
        self.db.add(MemorySpaceEntry(memory_space_id=public_space.id, owner_id="alice",
                                     title="Still private", content="Project visibility does not expose private memory"))
        self.db.commit()

        bob = self.client("bob")
        for project in (public_project, member_project):
            self.assertEqual(bob.get(f"/api/projects/{project.id}", headers={
                "X-Workspace-ID": str(workspace.id),
            }).status_code, 200)
            # Public and explicit ProjectMember access are read access only.
            self.assertEqual(bob.put(f"/api/projects/{project.id}", headers={
                "X-Workspace-ID": str(workspace.id),
            }, json={"name": "must not change"}).status_code, 404)
            # The same access grants nothing when the caller selects another
            # workspace, even if that project is public or explicitly shared.
            self.assertEqual(bob.get(f"/api/projects/{project.id}").status_code, 404)
        self.assertEqual(bob.get(f"/api/projects/{public_project.id}/memory-space/entries", headers={
            "X-Workspace-ID": str(workspace.id),
        }).status_code, 404)

    def test_canonical_assignee_owner_and_platform_admin_can_manage_without_team_id(self):
        task = self.task(assignee_kind="team", assignee_id=str(self.team.id))
        for uid in ("bob", "root"):
            with self.subTest(user=uid):
                response = self.client(uid).put(f"/api/tasks/{task.id}", json={"title": uid})
                self.assertEqual(response.status_code, 200, response.text)

    def test_canonical_assignment_blocks_creator_and_legacy_team_admin_management(self):
        for creator in ("carol", "dave"):
            task = self.task(assignee_kind="team", assignee_id=str(self.team.id))
            task.creator_id = creator
            self.db.commit()
            response = self.client(creator).put(f"/api/tasks/{task.id}", json={"title": "Intrusion"})
            self.assertEqual(response.status_code, 403, response.text)
            self.db.refresh(task)
            self.assertEqual(task.title, "Private task")

    def test_inactive_canonical_team_blocks_every_manager(self):
        task = self.task(assignee_kind="team", assignee_id=str(self.team.id))
        for state in ("paused", "archived"):
            self.team.status = state
            self.db.commit()
            for user in ({"id": "bob", "role": "member"}, {"id": "root", "role": "admin"},
                         {"id": "alice", "role": "member"}):
                with self.subTest(state=state, user=user):
                    with self.assertRaises(HTTPException) as error:
                        _require_task_manager(self.db, user, task)
                    self.assertEqual(error.exception.status_code, 409)
