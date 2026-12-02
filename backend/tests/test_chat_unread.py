"""Chat unread counters follow Mutica's assistant-message read cursor semantics."""
import datetime
import unittest

from models.agent import Agent
from models.chat_event import ChatEvent
from models.conversation import Conversation
from models.message import Message
from tests._auth_harness import AuthHarness


class ChatUnreadTests(AuthHarness, unittest.TestCase):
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
        read_at = datetime.datetime(2026, 1, 1, 10, 0, 0)
        self.conversation = Conversation(agent_id=self.agent.id, owner_id="alice", workspace_id=1,
                                         channel_type="web", title="未读计数",
                                         last_read_at=read_at)
        self.db.add(self.conversation)
        self.db.flush()
        self.db.add_all([
            Message(conversation_id=self.conversation.id, role="agent", content="回复一",
                    status="done", created_at=read_at + datetime.timedelta(seconds=1)),
            Message(conversation_id=self.conversation.id, role="agent", content="回复二",
                    status="done", created_at=read_at + datetime.timedelta(seconds=2)),
            Message(conversation_id=self.conversation.id, role="user", content="用户消息",
                    status="done", created_at=read_at + datetime.timedelta(seconds=3)),
        ])
        self.db.commit()

    def test_lists_unread_assistant_message_count_and_mark_read_clears_cursor(self):
        alice = self.client("alice")
        listed = alice.get("/api/chat/conversations")
        self.assertEqual(listed.status_code, 200, listed.text)
        row = next(item for item in listed.json() if item["id"] == self.conversation.id)
        self.assertEqual(row["unread_count"], 2)
        self.assertTrue(row["has_unread"])

        before_updated_at = self.conversation.updated_at
        marked = alice.post(f"/api/chat/conversations/{self.conversation.id}/read")
        self.assertEqual(marked.status_code, 204, marked.text)
        self.assertTrue(self.db.query(ChatEvent).filter_by(
            conversation_id=self.conversation.id, event_type="chat:session_read",
        ).first())
        self.db.expire(self.conversation)
        self.assertEqual(self.conversation.updated_at, before_updated_at)
        self.assertGreaterEqual(self.conversation.last_read_at,
                                datetime.datetime(2026, 1, 1, 10, 0, 2))
        refreshed = alice.get("/api/chat/conversations")
        row = next(item for item in refreshed.json() if item["id"] == self.conversation.id)
        self.assertEqual(row["unread_count"], 0)
        self.assertFalse(row["has_unread"])

    def test_archived_session_hides_unread_but_unarchive_restores_it(self):
        alice = self.client("alice")
        archived = alice.put(f"/api/chat/conversations/{self.conversation.id}/archive",
                             json={"archived": True})
        self.assertEqual(archived.status_code, 200, archived.text)
        row = next(item for item in alice.get("/api/chat/conversations").json()
                   if item["id"] == self.conversation.id)
        self.assertEqual(row["unread_count"], 0)
        restored = alice.put(f"/api/chat/conversations/{self.conversation.id}/archive",
                             json={"archived": False})
        self.assertEqual(restored.status_code, 200, restored.text)
        row = next(item for item in alice.get("/api/chat/conversations").json()
                   if item["id"] == self.conversation.id)
        self.assertEqual(row["unread_count"], 2)

    def test_another_user_cannot_advance_the_private_read_cursor(self):
        denied = self.client("bob").post(
            f"/api/chat/conversations/{self.conversation.id}/read")
        self.assertEqual(denied.status_code, 404)


if __name__ == "__main__":
    unittest.main()
