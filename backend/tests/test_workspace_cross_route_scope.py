"""Workspace context also gates task references outside the task router."""
import unittest
from unittest.mock import patch

from models.agent import Agent
from models.collab import WorkItem, WorkItemRun
from models.conversation import Conversation
from models.message import Message
from models.teams import Squad, Team, TeamMember, TeamAgentMember
from models.workspace import Workspace, WorkspaceMember
from tests._auth_harness import AuthHarness


class WorkspaceCrossRouteScopeTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.chat_session_patch = patch("routes.chat_api.SessionLocal", self.Session)
        self.chat_session_patch.start()
        self.addCleanup(self.chat_session_patch.stop)

        self.workspace = Workspace(name="研发", slug="engineering", description="",
                                   issue_prefix="ENG", issue_counter=0, created_by="alice")
        self.db.add(self.workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=self.workspace.id, user_id="alice", role="owner"))
        self.agent = Agent(owner_id="alice", name="workspace agent", runtime="custom",
                           model_provider="openai", model_name="test", api_key_encrypted="",
                           model_config_json={}, status="running")
        self.team = Team(slug="workspace-team", name="Workspace Team", owner_user_id="alice")
        self.db.add_all([self.agent, self.team])
        self.db.flush()
        self.team.leader_agent_id = self.agent.id
        self.db.add(TeamMember(team_id=self.team.id, user_id="alice", role="owner"))
        self.db.add(TeamAgentMember(team_id=self.team.id, agent_id=self.agent.id, role="leader"))
        self.task = WorkItem(
            workspace_id=self.workspace.id, number=1, identifier_prefix="ENG",
            creator_id="alice", title="研发任务", status="in_progress",
            team_id=str(self.team.id), assignee_kind="agent", assignee_id=str(self.agent.id),
        )
        self.db.add(self.task)
        self.db.flush()
        self.conversation = Conversation(agent_id=self.agent.id, owner_id="alice",
                                         channel_type="task", title="研发任务运行",
                                         workspace_id=self.workspace.id)
        self.db.add(self.conversation)
        self.db.flush()
        self.db.add_all([
            WorkItemRun(work_item_id=self.task.id, run_id="workspace-task-run",
                        agent_id=self.agent.id, conversation_id=self.conversation.id,
                        status="running"),
            Message(conversation_id=self.conversation.id, role="agent",
                    content="workspace private output", status="done"),
        ])
        self.db.add(WorkItem(
            workspace_id=self.workspace.id, number=2, identifier_prefix="ENG",
            creator_id="alice", title="同工作区的非团队任务", status="backlog",
        ))
        self.db.commit()
        self.alice = self.client("alice")

    def _workspace_headers(self):
        return {"X-Workspace-ID": str(self.workspace.id)}

    def test_team_task_list_uses_selected_workspace_and_filters_before_paging(self):
        default = self.alice.get(f"/api/teams/{self.team.id}/tasks")
        self.assertEqual(default.status_code, 200, default.text)
        self.assertEqual(default.json()["total"], 0)

        selected = self.alice.get(f"/api/teams/{self.team.id}/tasks",
                                  headers=self._workspace_headers())
        self.assertEqual(selected.status_code, 200, selected.text)
        self.assertEqual(selected.json()["total"], 1)
        self.assertEqual(selected.json()["tasks"][0]["id"], self.task.id)

    def test_team_assignment_cannot_target_task_outside_selected_workspace(self):
        default = self.alice.post(
            f"/api/teams/{self.team.id}/assign", json={"task_id": self.task.id},
        )
        self.assertEqual(default.status_code, 404, default.text)
        self.db.refresh(self.task)
        self.assertNotEqual(self.task.assignee_kind, "team")
        self.assertEqual(self.db.query(WorkItem).filter_by(parent_id=self.task.id).count(), 0)

        selected = self.alice.post(
            f"/api/teams/{self.team.id}/assign", json={"task_id": self.task.id},
            headers=self._workspace_headers(),
        )
        self.assertEqual(selected.status_code, 200, selected.text)
        self.db.refresh(self.task)
        self.assertEqual(self.task.assignee_kind, "team")
        self.assertEqual(self.db.query(WorkItem).filter_by(parent_id=self.task.id).count(), 1)

    def test_legacy_squad_assignment_cannot_target_task_outside_selected_workspace(self):
        squad = Squad(slug="workspace-legacy-squad", name="旧小队兼容",
                      leader_agent_id=self.agent.id, created_by="alice")
        self.db.add(squad)
        self.db.flush()
        self.team.legacy_squad_id = squad.id
        self.db.commit()
        default = self.alice.post(
            f"/api/squads/{squad.id}/assign", json={"task_id": self.task.id},
        )
        self.assertEqual(default.status_code, 404, default.text)
        self.db.refresh(self.task)
        self.assertNotEqual(self.task.assignee_kind, "team")
        self.assertEqual(self.db.query(WorkItem).filter_by(parent_id=self.task.id).count(), 0)

        selected = self.alice.post(
            f"/api/squads/{squad.id}/assign", json={"task_id": self.task.id},
            headers=self._workspace_headers(),
        )
        self.assertEqual(selected.status_code, 200, selected.text)
        self.db.refresh(self.task)
        self.assertEqual(self.task.assignee_kind, "team")
        self.assertEqual(self.db.query(WorkItem).filter_by(parent_id=self.task.id).count(), 1)

    def test_task_conversation_list_and_messages_require_the_selected_workspace(self):
        default_list = self.alice.get("/api/chat/conversations")
        self.assertEqual(default_list.status_code, 200, default_list.text)
        self.assertEqual(default_list.json(), [])
        default_messages = self.alice.get(f"/api/chat/{self.conversation.id}/messages")
        self.assertEqual(default_messages.status_code, 404, default_messages.text)

        selected_list = self.alice.get("/api/chat/conversations", headers=self._workspace_headers())
        self.assertEqual(selected_list.status_code, 200, selected_list.text)
        self.assertEqual([row["id"] for row in selected_list.json()], [self.conversation.id])
        selected_messages = self.alice.get(
            f"/api/chat/{self.conversation.id}/messages", headers=self._workspace_headers(),
        )
        self.assertEqual(selected_messages.status_code, 200, selected_messages.text)
        self.assertEqual(selected_messages.json()[0]["content"], "workspace private output")

    def test_agent_approval_task_reference_uses_selected_workspace(self):
        default = self.alice.post(f"/api/agents/{self.agent.id}/approval-request",
                                  json={"task_id": self.task.id})
        self.assertEqual(default.status_code, 404, default.text)

        selected = self.alice.post(f"/api/agents/{self.agent.id}/approval-request",
                                   json={"task_id": self.task.id},
                                   headers=self._workspace_headers())
        self.assertEqual(selected.status_code, 200, selected.text)
        approval_id = selected.json()["approval"]["id"]
        self.assertEqual(selected.json()["approval"]["task_id"], str(self.task.id))
        self.assertEqual(self.alice.get("/api/approvals").json()["total"], 0)
        selected_list = self.alice.get("/api/approvals", headers=self._workspace_headers())
        self.assertEqual(selected_list.json()["total"], 1)
        denied = self.alice.post(f"/api/approvals/{approval_id}/respond", json={"status": "approved"})
        self.assertEqual(denied.status_code, 404, denied.text)
        accepted = self.alice.post(f"/api/approvals/{approval_id}/respond",
                                   json={"status": "approved"}, headers=self._workspace_headers())
        self.assertEqual(accepted.status_code, 200, accepted.text)


if __name__ == "__main__":
    unittest.main()
