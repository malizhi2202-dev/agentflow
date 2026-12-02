"""Chat titles come from the opening message and manual names remain private."""
import os
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.message import Message
from models.collab import WorkItem
from tests._auth_harness import AuthHarness


class ChatTitleTests(AuthHarness, unittest.TestCase):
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

    def test_first_message_sets_a_short_title_from_its_actual_content(self):
        alice = self.client("alice")
        sent = alice.post(f"/api/agents/{self.agent.id}/chat", json={
            "content": "请帮我整理季度项目复盘会议纪要",
            "async": True,
        })
        self.assertEqual(sent.status_code, 200, sent.text)
        conversation_id = sent.json()["conversation_id"]
        conversation = next(item for item in alice.get("/api/chat/conversations").json()
                            if item["id"] == conversation_id)
        self.assertNotEqual(conversation["title"], "新对话")
        self.assertIn("季度项目复盘", conversation["title"])

    def test_title_uses_mutica_first_line_markdown_and_length_rules(self):
        alice = self.client("alice")
        sent = alice.post(f"/api/agents/{self.agent.id}/chat", json={
            "content": "\n##  修复 **登录** [问题](https://example.test)\n第二行不进入标题",
            "async": True,
        })
        self.assertEqual(sent.status_code, 200, sent.text)
        conversation_id = sent.json()["conversation_id"]
        conversation = next(item for item in alice.get("/api/chat/conversations").json()
                            if item["id"] == conversation_id)
        self.assertEqual(conversation["title"], "修复 登录 问题")

        long = alice.post(f"/api/agents/{self.agent.id}/chat", json={
            "content": "A" * 35, "async": True,
        })
        self.assertEqual(long.status_code, 200, long.text)
        long_id = long.json()["conversation_id"]
        long_conv = next(item for item in alice.get("/api/chat/conversations").json()
                         if item["id"] == long_id)
        self.assertEqual(long_conv["title"], "A" * 29 + "…")

    def test_title_skips_markdown_only_opening_line(self):
        alice = self.client("alice")
        sent = alice.post(f"/api/agents/{self.agent.id}/chat", json={
            "content": "# ***\n修复登录问题",
            "async": True,
        })
        self.assertEqual(sent.status_code, 200, sent.text)
        conversation_id = sent.json()["conversation_id"]
        conversation = next(item for item in alice.get("/api/chat/conversations").json()
                            if item["id"] == conversation_id)
        self.assertEqual(conversation["title"], "修复登录问题")

    def test_concurrent_first_messages_keep_title_from_first_committed_turn(self):
        creator, other_tab = self.client("alice"), self.client("alice")
        created = creator.post("/api/chat/conversations", json={"agent_id": self.agent.id})
        self.assertEqual(created.status_code, 200, created.text)
        conversation_id = created.json()["id"]
        barrier = threading.Barrier(2)

        def send(client, content):
            barrier.wait(timeout=10)
            return client.post(f"/api/agents/{self.agent.id}/chat", json={
                "content": content,
                "conversation_id": conversation_id,
                "async": True,
            })

        messages = ("并发首条甲", "并发首条乙")
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(send, client, content)
                       for client, content in zip((creator, other_tab), messages)]
            responses = [future.result(timeout=20) for future in futures]

        self.assertEqual([response.status_code for response in responses], [200, 200],
                         [response.text for response in responses])
        self.assertEqual({response.json()["conversation_id"] for response in responses},
                         {conversation_id})

        self.db.expire_all()
        conversation = self.db.query(Conversation).filter_by(id=conversation_id).one()
        user_messages = (self.db.query(Message).filter_by(conversation_id=conversation_id, role="user")
                         .order_by(Message.id.asc()).all())
        assistant_messages = (self.db.query(Message).filter_by(conversation_id=conversation_id,
                                                               role="agent")
                              .order_by(Message.id.asc()).all())
        runs = (self.db.query(ChatRun).filter_by(conversation_id=conversation_id)
                .order_by(ChatRun.id.asc()).all())

        self.assertCountEqual([message.content for message in user_messages], messages)
        self.assertEqual(len(assistant_messages), 2)
        self.assertEqual([message.status for message in assistant_messages], ["pending", "pending"])
        self.assertEqual(len(runs), 2)
        self.assertEqual([run.status for run in runs], ["queued", "queued"])
        self.assertEqual(conversation.title, user_messages[0].content)
        self.assertEqual(self.db.query(WorkItem).count(), 0)

    def test_manual_rename_is_owner_only_and_not_replaced_by_later_messages(self):
        alice = self.client("alice")
        sent = alice.post(f"/api/agents/{self.agent.id}/chat", json={
            "content": "讨论季度预算",
            "async": True,
        })
        conversation_id = sent.json()["conversation_id"]
        renamed = alice.put(f"/api/chat/conversations/{conversation_id}/title",
                            json={"title": "财务规划"})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        bob = self.client("bob")
        denied = bob.put(f"/api/chat/conversations/{conversation_id}/title",
                         json={"title": "改成别人的"})
        self.assertEqual(denied.status_code, 404, denied.text)
        later = alice.post(f"/api/agents/{self.agent.id}/chat", json={
            "content": "补充下季度预算细节",
            "conversation_id": conversation_id,
            "async": True,
        })
        self.assertEqual(later.status_code, 200, later.text)
        current = next(item for item in alice.get("/api/chat/conversations").json()
                       if item["id"] == conversation_id)
        self.assertEqual(current["title"], "财务规划")

    def test_public_agent_conversations_and_titles_are_isolated_by_user(self):
        alice, bob = self.client("alice"), self.client("bob")
        alice_send = alice.post(f"/api/agents/{self.agent.id}/chat", json={
            "content": "Alice 的个人周报", "async": True})
        bob_send = bob.post(f"/api/agents/{self.agent.id}/chat", json={
            "content": "Bob 的发布计划", "async": True})
        self.assertEqual(alice_send.status_code, 200, alice_send.text)
        self.assertEqual(bob_send.status_code, 200, bob_send.text)
        alice_titles = [item["title"] for item in alice.get("/api/chat/conversations").json()]
        bob_titles = [item["title"] for item in bob.get("/api/chat/conversations").json()]
        self.assertTrue(any("个人周报" in title for title in alice_titles))
        self.assertFalse(any("发布计划" in title for title in alice_titles))
        self.assertTrue(any("发布计划" in title for title in bob_titles))
        self.assertFalse(any("个人周报" in title for title in bob_titles))


if __name__ == "__main__":
    unittest.main()
