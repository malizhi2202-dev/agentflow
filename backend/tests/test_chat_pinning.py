"""Private chat session pinning matches Mutica's creator-scoped behavior."""
import unittest

from models.agent import Agent
from models.conversation import Conversation
from tests._auth_harness import AuthHarness


class ChatPinningTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member"), ("admin", "admin")]

    def setUp(self):
        super().setUp()
        self.agent = Agent(owner_id="alice", name="公开助手", runtime="custom",
                          model_provider="openai", model_name="test",
                          api_key_encrypted="", model_config_json={}, status="running",
                          visibility="public")
        self.db.add(self.agent)
        self.db.commit()
        self.db.refresh(self.agent)
        self.first = Conversation(agent_id=self.agent.id, owner_id="alice", workspace_id=1,
                                  channel_type="web", title="较早会话")
        self.second = Conversation(agent_id=self.agent.id, owner_id="alice", workspace_id=1,
                                   channel_type="web", title="较新会话")
        self.db.add_all([self.first, self.second])
        self.db.commit()

    def test_pin_is_owner_only_persisted_and_sorts_ahead_without_touching_activity(self):
        alice = self.client("alice")
        before_updated_at = self.first.updated_at
        pinned = alice.put(f"/api/chat/conversations/{self.first.id}/pin", json={"pinned": True})
        self.assertEqual(pinned.status_code, 200, pinned.text)
        self.assertTrue(pinned.json()["pinned"])
        self.assertIsNotNone(pinned.json()["pinned_at"])
        self.db.expire(self.first)
        self.assertEqual(self.db.get(Conversation, self.first.id).updated_at, before_updated_at)

        listed = alice.get("/api/chat/conversations")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([row["id"] for row in listed.json()[:2]], [self.first.id, self.second.id])

        denied = self.client("bob").put(
            f"/api/chat/conversations/{self.first.id}/pin", json={"pinned": False})
        self.assertEqual(denied.status_code, 404)
        self.db.expire(self.first)
        self.assertTrue(self.db.get(Conversation, self.first.id).pinned_at)

        unpinned = alice.put(f"/api/chat/conversations/{self.first.id}/pin", json={"pinned": False})
        self.assertEqual(unpinned.status_code, 200, unpinned.text)
        self.assertFalse(unpinned.json()["pinned"])
        self.assertIsNone(unpinned.json()["pinned_at"])

    def test_pin_requires_a_boolean(self):
        response = self.client("alice").put(
            f"/api/chat/conversations/{self.first.id}/pin", json={"pinned": "true"})
        self.assertEqual(response.status_code, 400, response.text)


if __name__ == "__main__":
    unittest.main()
