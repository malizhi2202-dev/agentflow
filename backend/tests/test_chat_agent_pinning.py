"""User-scoped Agent pins in the conversation center."""
import unittest

from models.agent import Agent
from models.chat_agent_pin import ChatAgentPin
from models.workspace import Workspace, WorkspaceMember
from tests._auth_harness import AuthHarness


class ChatAgentPinningTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member"), ("admin", "admin")]

    def setUp(self):
        super().setUp()
        self.public_agent = Agent(
            owner_id="bob", name="公开 Agent", runtime="custom",
            model_provider="openai", model_name="test", api_key_encrypted="",
            model_config_json={}, status="running", visibility="public",
        )
        self.private_agent = Agent(
            owner_id="bob", name="私有 Agent", runtime="custom",
            model_provider="openai", model_name="test", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
        )
        self.db.add_all([self.public_agent, self.private_agent])
        self.db.commit()
        self.db.refresh(self.public_agent)
        self.db.refresh(self.private_agent)

    def test_pins_are_private_per_user_and_allow_public_agents(self):
        alice = self.client("alice")
        bob = self.client("bob")

        pinned = alice.put(f"/api/chat/pinned-agents/{self.public_agent.id}")
        self.assertEqual(pinned.status_code, 201, pinned.text)
        self.assertEqual(alice.put(f"/api/chat/pinned-agents/{self.public_agent.id}").status_code, 201)
        self.assertEqual(self.db.query(ChatAgentPin).filter_by(
            owner_id="alice", agent_id=self.public_agent.id).count(), 1)
        self.assertEqual([row["id"] for row in alice.get("/api/chat/pinned-agents").json()["agents"]],
                         [self.public_agent.id])
        self.assertEqual(bob.get("/api/chat/pinned-agents").json()["agents"], [])

        bob_pin = bob.put(f"/api/chat/pinned-agents/{self.public_agent.id}")
        self.assertEqual(bob_pin.status_code, 201, bob_pin.text)
        self.assertEqual(bob.get("/api/chat/pinned-agents").json()["agents"][0]["id"],
                         self.public_agent.id)
        removed = bob.delete(f"/api/chat/pinned-agents/{self.public_agent.id}")
        self.assertEqual(removed.status_code, 204, removed.text)
        self.assertEqual(bob.get("/api/chat/pinned-agents").json()["agents"], [])
        self.assertEqual(len(alice.get("/api/chat/pinned-agents").json()["agents"]), 1)

    def test_private_agent_cannot_be_pinned_and_revoked_public_pin_is_hidden_but_removable(self):
        alice = self.client("alice")
        denied = alice.put(f"/api/chat/pinned-agents/{self.private_agent.id}")
        self.assertEqual(denied.status_code, 404)

        pinned = alice.put(f"/api/chat/pinned-agents/{self.public_agent.id}")
        self.assertEqual(pinned.status_code, 201, pinned.text)
        self.public_agent.visibility = "private"
        self.db.commit()
        self.assertEqual(alice.get("/api/chat/pinned-agents").json()["agents"], [])
        self.assertEqual(alice.delete(
            f"/api/chat/pinned-agents/{self.public_agent.id}").status_code, 204)
        self.assertEqual(alice.get("/api/chat/pinned-agents").json()["agents"], [])

    def test_deleted_agent_cascades_only_its_pin_rows(self):
        alice = self.client("alice")
        self.assertEqual(alice.put(f"/api/chat/pinned-agents/{self.public_agent.id}").status_code, 201)
        self.assertEqual(alice.put(f"/api/chat/pinned-agents/{self.private_agent.id}").status_code, 404)
        self.db.delete(self.public_agent)
        self.db.commit()
        self.assertEqual(alice.get("/api/chat/pinned-agents").json()["agents"], [])
        self.assertEqual(self.db.query(ChatAgentPin).count(), 0)

    def test_admin_can_pin_an_agent_visible_in_the_agent_directory(self):
        admin = self.client("admin")
        self.assertEqual(admin.put(
            f"/api/chat/pinned-agents/{self.private_agent.id}").status_code, 201)
        self.assertEqual(admin.get("/api/chat/pinned-agents").json()["agents"][0]["id"],
                         self.private_agent.id)

    def test_pins_are_scoped_to_workspace_and_keep_append_order(self):
        default = self.db.query(Workspace).filter_by(slug="default").one()
        second = Workspace(name="Alice second", slug="alice-second", created_by="alice")
        self.db.add(second)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=second.id, user_id="alice", role="member"))
        second_agent = Agent(
            owner_id="bob", name="第二个公开 Agent", runtime="custom",
            model_provider="openai", model_name="test", api_key_encrypted="",
            model_config_json={}, status="running", visibility="public",
        )
        self.db.add(second_agent)
        self.db.commit()
        alice = self.client("alice")

        self.assertEqual(alice.put(
            f"/api/chat/pinned-agents/{self.public_agent.id}",
            headers={"X-Workspace-ID": str(default.id)}).status_code, 201)
        self.assertEqual(alice.put(
            f"/api/chat/pinned-agents/{second_agent.id}",
            headers={"X-Workspace-ID": str(default.id)}).status_code, 201)
        self.assertEqual(alice.put(
            f"/api/chat/pinned-agents/{second_agent.id}",
            headers={"X-Workspace-ID": str(second.id)}).status_code, 201)

        default_pins = alice.get("/api/chat/pinned-agents",
                                 headers={"X-Workspace-ID": str(default.id)})
        second_pins = alice.get("/api/chat/pinned-agents",
                                headers={"X-Workspace-ID": str(second.id)})
        self.assertEqual([row["id"] for row in default_pins.json()["agents"]],
                         [self.public_agent.id, second_agent.id])
        self.assertEqual([row["id"] for row in second_pins.json()["agents"]],
                         [second_agent.id])

        self.assertEqual(alice.delete(
            f"/api/chat/pinned-agents/{second_agent.id}",
            headers={"X-Workspace-ID": str(default.id)}).status_code, 204)
        self.assertEqual([row["id"] for row in alice.get(
            "/api/chat/pinned-agents", headers={"X-Workspace-ID": str(second.id)}
        ).json()["agents"]], [second_agent.id])
        self.db.delete(second)
        self.db.commit()
        self.assertEqual(self.db.query(ChatAgentPin).filter_by(workspace_id=second.id).count(), 0)

    def test_pin_cap_is_five_per_workspace_and_existing_pin_is_idempotent(self):
        agents = [self.public_agent]
        agents.extend(Agent(
            owner_id="bob", name=f"公开 Agent {index}", runtime="custom",
            model_provider="openai", model_name="test", api_key_encrypted="",
            model_config_json={}, status="running", visibility="public",
        ) for index in range(2, 7))
        self.db.add_all(agents[1:])
        self.db.commit()
        alice = self.client("alice")

        for agent in agents[:5]:
            response = alice.put(f"/api/chat/pinned-agents/{agent.id}")
            self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(alice.put(f"/api/chat/pinned-agents/{agents[0].id}").status_code, 201)
        self.assertEqual(alice.put(f"/api/chat/pinned-agents/{agents[5].id}").status_code, 409)
        second = Workspace(name="Alice second", slug="alice-pin-cap-second", created_by="alice")
        self.db.add(second)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=second.id, user_id="alice", role="member"))
        self.db.commit()
        self.assertEqual(alice.put(f"/api/chat/pinned-agents/{agents[5].id}",
                                   headers={"X-Workspace-ID": str(second.id)}).status_code, 201)
        self.assertEqual(alice.delete(f"/api/chat/pinned-agents/{agents[1].id}").status_code, 204)
        self.assertEqual(alice.put(f"/api/chat/pinned-agents/{agents[5].id}").status_code, 201)


if __name__ == "__main__":
    unittest.main()
