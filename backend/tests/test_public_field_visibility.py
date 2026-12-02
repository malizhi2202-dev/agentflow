import unittest
from types import SimpleNamespace

from models.agent import Agent
from models.project import Project, ProjectMember
from models.project_resource import ProjectResource
from models.memory_space import MemorySpace
from models.teams import Team, TeamAgentMember, TeamMember
from routes.projects_api import _project_dict
from routes.teams_api import get_team
from services.team_service import _team_dict
from tests._auth_harness import AuthHarness


def request(user_id: str):
    return SimpleNamespace(state=SimpleNamespace(user={"id": user_id, "role": "member"}))


class PublicFieldVisibilityTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member"), ("carol", "member"), ("root", "admin")]

    def test_public_team_hides_internal_fields_from_outsider_but_keeps_them_for_owner(self):
        agent = Agent(owner_id="alice", name="Private worker", runtime="codex",
                      model_provider="openai", model_name="test", api_key_encrypted="")
        team = Team(slug="public-team", name="Public Team", owner_user_id="alice",
                    visibility="public", leader_agent_id=None, token_soft_limit=1234)
        self.db.add_all([agent, team])
        self.db.flush()
        team.leader_agent_id = agent.id
        self.db.add_all([
            TeamMember(team_id=team.id, user_id="alice", role="owner"),
            TeamMember(team_id=team.id, user_id="carol", role="member"),
            TeamAgentMember(team_id=team.id, agent_id=agent.id, role="leader"),
        ])
        self.db.commit()

        outsider = get_team("public-team", request("bob"), self.db)["team"]
        for field in ("owner_user_id", "leader_agent_id", "leader_name", "leader_status",
                      "quota", "member_count", "agent_count", "asset_counts"):
            self.assertNotIn(field, outsider)
        self.assertEqual(outsider["name"], "Public Team")
        self.assertEqual(outsider["visibility"], "public")

        owner = _team_dict(self.db, team, viewer={"id": "alice", "role": "member"})
        self.assertEqual(owner["owner_user_id"], "alice")
        self.assertEqual(owner["leader_agent_id"], agent.id)
        self.assertEqual(owner["quota"]["token_soft_limit"], 1234)
        self.assertEqual(owner["agent_count"], 1)

        member = _team_dict(self.db, team, viewer={"id": "carol", "role": "member"})
        self.assertEqual(member["owner_user_id"], "alice")
        self.assertIsNone(member["leader_agent_id"])
        self.assertIsNone(member["leader_name"])
        self.assertIsNone(member["leader_status"])
        self.assertEqual(member["quota"]["token_soft_limit"], 1234)

    def test_public_project_hides_internal_ids_and_repository_urls_from_outsider(self):
        agent = Agent(owner_id="alice", name="Project agent", runtime="codex",
                      model_provider="openai", model_name="test", api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        project = Project(owner_id="alice", name="Public project", visibility="public",
                          lead_kind="agent", lead_id=str(agent.id), agent_id=agent.id)
        self.db.add(project)
        self.db.flush()
        resource = ProjectResource(project_id=project.id, type="github_repo",
                                   url="https://github.com/acme/private-repo.git",
                                   ref="main", executor_id="executor-secret",
                                   created_by="alice")
        local = ProjectResource(project_id=project.id, type="local_directory",
                                url="/home/alice/secret/worktree", ref="",
                                executor_id="executor-local", created_by="alice")
        space = MemorySpace(project_id=project.id, owner_id="alice", name="Public context",
                            visibility="public")
        self.db.add_all([resource, local, space])
        self.db.commit()

        outsider = _project_dict(self.db, project, {"id": "bob", "role": "member"})
        for field in ("owner_id", "lead_id", "agent_id"):
            self.assertNotIn(field, outsider)
        self.assertEqual(outsider["name"], "Public project")
        self.assertEqual(outsider["resources"][0]["url"], "")
        self.assertNotIn("executor_id", outsider["resources"][0])
        self.assertNotIn("created_by", outsider["resources"][0])
        self.assertEqual(outsider["resources"][1]["url"], "")
        self.assertNotIn("owner_id", outsider["memory_space"])

        owner = _project_dict(self.db, project, {"id": "alice", "role": "member"})
        self.assertEqual(owner["owner_id"], "alice")
        self.assertEqual(owner["agent_id"], agent.id)
        self.assertEqual(owner["resources"][0]["url"], resource.url)
        self.assertEqual(owner["resources"][1]["url"], local.url)
        self.assertEqual(owner["memory_space"]["owner_id"], "alice")

    def test_project_member_keeps_existing_non_path_resource_visibility(self):
        agent = Agent(owner_id="alice", name="Shared agent", runtime="codex",
                      model_provider="openai", model_name="test", api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        project = Project(owner_id="alice", name="Shared project", visibility="public",
                          agent_id=agent.id)
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
        resource = ProjectResource(project_id=project.id, type="github_repo",
                                   url="https://github.com/acme/shared.git", ref="main",
                                   created_by="alice")
        self.db.add(resource)
        self.db.commit()

        member = _project_dict(self.db, project, {"id": "bob", "role": "member"})
        self.assertEqual(member["owner_id"], "alice")
        self.assertEqual(member["agent_id"], agent.id)
        self.assertEqual(member["resources"][0]["url"], resource.url)

    def test_project_resource_list_respects_project_detail_visibility(self):
        project = Project(owner_id="alice", name="Shared project", visibility="public")
        self.db.add(project)
        self.db.flush()
        project_id = project.id
        repo_url = "https://github.com/acme/shared.git"
        local_path = "/home/alice/secret/worktree"
        self.db.add_all([
            ProjectMember(project_id=project_id, user_id="carol", added_by="alice"),
            ProjectResource(project_id=project_id, type="github_repo", url=repo_url,
                            ref="main", created_by="alice"),
            ProjectResource(project_id=project_id, type="local_directory", url=local_path,
                            executor_id="executor-local", created_by="alice"),
        ])
        self.db.commit()

        for user_id, urls, internal_fields in (
            ("bob", ["", ""], False),
            ("carol", [repo_url, ""], True),
            ("alice", [repo_url, local_path], True),
            ("root", [repo_url, local_path], True),
        ):
            with self.subTest(user=user_id):
                client = self.client(user_id)
                endpoint = f"/api/projects/{project_id}"
                response = client.get(f"{endpoint}/resources")
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertEqual(payload["total"], 2)
                self.assertEqual([row["url"] for row in payload["resources"]], urls)
                for row in payload["resources"]:
                    for field in ("id", "executor_id", "created_by"):
                        self.assertEqual(field in row, internal_fields, field)
                self.assertEqual(payload["resources"], client.get(endpoint).json()["resources"])


if __name__ == "__main__":
    unittest.main()
