"""Private, replayable lifecycle events for web conversations."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from models.chat_event import ChatEvent
from models.conversation import Conversation
from models.workspace import WorkspaceMember
from migrations import MIGRATIONS, apply_migrations
from services import runtime_exec
from services.chat_queue import consume_one_queued_chat
from tests._auth_harness import AuthHarness
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection, _columns


class ChatEventStreamTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member"), ("admin", "admin")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        event_session_patch = patch("routes.chat_api.SessionLocal", self.Session)
        event_session_patch.start()
        self.addCleanup(event_session_patch.stop)
        self.agent = Agent(owner_id="alice", name="事件助手", runtime="custom",
                           model_provider="openai", model_name="test",
                           api_key_encrypted="", model_config_json={}, status="running")
        self.db.add(self.agent)
        self.db.commit()
        self.db.refresh(self.agent)
        self.alice = self.client("alice")

    def test_event_stream_replays_lifecycle_for_owner_only(self):
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch("services.chat_service._generate", return_value=("后台答复", {})):
            submitted = self.alice.post(f"/api/agents/{self.agent.id}/chat",
                                        json={"content": "触发生命周期", "async": True})
            self.assertEqual(submitted.status_code, 200, submitted.text)
            self.assertTrue(consume_one_queued_chat(self.Session))

        conversation_id = submitted.json()["conversation_id"]
        stream = self.alice.get(
            f"/api/chat/conversations/{conversation_id}/events?since_id=0&max_polls=0")
        self.assertEqual(stream.status_code, 200, stream.text)
        self.assertEqual(stream.headers["content-type"].split(";")[0], "text/event-stream")
        self.assertIn("event: chat:message", stream.text)
        self.assertIn("event: chat:running", stream.text)
        self.assertIn("event: chat:done", stream.text)

        last_event_id = int([line[4:] for line in stream.text.splitlines()
                             if line.startswith("id: ")][-1])
        replay = self.alice.get(
            f"/api/chat/conversations/{conversation_id}/events?since_id={last_event_id}&max_polls=0")
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertNotIn("event: chat:", replay.text)
        reconnect = self.alice.get(
            f"/api/chat/conversations/{conversation_id}/events?max_polls=0",
            headers={"Last-Event-ID": str(last_event_id)},
        )
        self.assertEqual(reconnect.status_code, 200, reconnect.text)
        self.assertNotIn("event: chat:", reconnect.text)

    def test_other_user_and_admin_cannot_subscribe_to_private_conversation(self):
        sent = self.alice.post(f"/api/agents/{self.agent.id}/chat",
                               json={"content": "只属于Alice", "async": True})
        self.assertEqual(sent.status_code, 200, sent.text)
        conversation_id = sent.json()["conversation_id"]
        for uid in ("bob", "admin"):
            response = self.client(uid).get(
                f"/api/chat/conversations/{conversation_id}/events?max_polls=0")
            self.assertEqual(response.status_code, 404, response.text)

    def test_new_subscription_starts_at_current_tail_instead_of_replaying_old_chat(self):
        sent = self.alice.post(f"/api/agents/{self.agent.id}/chat",
                               json={"content": "历史内容", "async": True})
        conversation_id = sent.json()["conversation_id"]
        stream = self.alice.get(
            f"/api/chat/conversations/{conversation_id}/events?max_polls=0")
        self.assertEqual(stream.status_code, 200, stream.text)
        self.assertNotIn("event: chat:message", stream.text)

    def test_open_event_stream_stops_after_workspace_membership_revocation(self):
        conversation = Conversation(agent_id=self.agent.id, owner_id="alice",
                                    workspace_id=1, channel_type="web",
                                    title="撤权流测试")
        self.db.add(conversation)
        self.db.flush()
        self.db.add(ChatEvent(conversation_id=conversation.id, owner_id="alice",
                              event_type="chat:before-revoke", payload={"marker": "before"}))
        self.db.commit()
        conversation_id = conversation.id

        async def revoke_and_append():
            db = self.Session()
            try:
                db.query(WorkspaceMember).filter_by(
                    workspace_id=1, user_id="alice"
                ).delete()
                db.add(ChatEvent(conversation_id=conversation_id, owner_id="alice",
                                 event_type="chat:after-revoke",
                                 payload={"marker": "after-revoke"}))
                db.commit()
            finally:
                db.close()

        with patch("routes.chat_api._chat_event_poll_sleep", side_effect=revoke_and_append):
            stream = self.alice.get(
                f"/api/chat/conversations/{conversation_id}/events?since_id=0&max_polls=1")
        self.assertEqual(stream.status_code, 200, stream.text)
        self.assertIn("before-revoke", stream.text)
        self.assertNotIn("after-revoke", stream.text)

    def test_stopping_queued_turn_publishes_cancelled_lifecycle(self):
        sent = self.alice.post(f"/api/agents/{self.agent.id}/chat",
                               json={"content": "停止我", "async": True})
        self.assertEqual(sent.status_code, 200, sent.text)
        answer_id = sent.json()["agent_message"]["id"]
        stopped = self.alice.post(f"/api/chat/runs/{answer_id}/stop")
        self.assertEqual(stopped.status_code, 200, stopped.text)
        stream = self.alice.get(
            f"/api/chat/conversations/{sent.json()['conversation_id']}/events?since_id=0&max_polls=0")
        self.assertIn("event: chat:message", stream.text)
        self.assertIn("event: chat:cancelled", stream.text)


class ChatEventMigrationTests(unittest.TestCase):
    def test_chat_events_migration_is_idempotent(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute("CREATE TABLE conversations (id INT PRIMARY KEY)")
            migration = [item for item in MIGRATIONS if item[0] == "067_chat_events"]
            self.assertEqual(apply_migrations(conn, "mysql", migration), ["067_chat_events"])
            self.assertEqual(apply_migrations(conn, "mysql", migration), [])
            columns = _columns(conn, "chat_events")
            self.assertEqual(columns, {"id", "conversation_id", "owner_id", "event_type", "payload", "created_at"})
            conn.close()
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
