"""Web chat submits a durable run immediately and the worker writes its reply."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from models.chat_run import ChatRun
from models.collab import WorkItem
from models.conversation import Conversation
from models.message import Message
from models.runtime_registry import RuntimeRegistry
from services import runtime_exec
from services.chat_queue import consume_one_queued_chat
from tests._auth_harness import AuthHarness
from time_utils import utcnow
import datetime


class AsyncWebChatTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        self.agent = Agent(owner_id="alice", name="在线助手", runtime="custom",
                           model_provider="openai", model_name="test",
                           api_key_encrypted="", model_config_json={}, status="running")
        self.db.add(self.agent)
        self.db.commit()
        self.db.refresh(self.agent)
        self.client_alice = self.client("alice")

    def test_web_send_returns_durable_pending_run_without_waiting_for_model(self):
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch("services.chat_service._generate") as generate:
            generate.return_value = ("同步结果", {})
            response = self.client_alice.post(
                f"/api/agents/{self.agent.id}/chat", json={"content": "异步处理我", "async": True})

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["agent_message"]["status"], "pending")
        self.assertEqual(self.db.query(ChatRun).one().status, "queued")
        self.assertEqual(self.db.query(Message).count(), 2)
        self.assertEqual(self.db.query(WorkItem).count(), 0)
        generate.assert_not_called()

    def test_message_placeholder_and_run_commit_atomically_for_existing_conversation(self):
        from services.chat_service import chat_service
        conversation = Conversation(agent_id=self.agent.id, owner_id="alice", channel_type="web",
                                    title="原子提交")
        self.db.add(conversation)
        self.db.commit()
        self.db.refresh(conversation)
        commit_count = 0
        original_commit = self.db.commit

        def count_commit():
            nonlocal commit_count
            commit_count += 1
            original_commit()

        with patch.object(self.db, "commit", side_effect=count_commit), \
             patch.object(runtime_exec, "enabled", return_value=False):
            result = chat_service.send_message(
                self.agent.id, "同事务保存", "alice", self.db,
                conversation_id=conversation.id, actor={"id": "alice", "role": "member"},
                channel_type="web", _enqueue_web=True,
            )

        self.assertEqual(commit_count, 1)
        self.assertEqual(result["agent_message"]["status"], "pending")
        self.assertEqual(self.db.query(ChatRun).one().status, "queued")

    def test_worker_completes_the_queued_web_run_and_persists_reply(self):
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch("services.chat_service._generate") as generate:
            generate.return_value = ("后台完成", {})
            sent = self.client_alice.post(
                f"/api/agents/{self.agent.id}/chat", json={"content": "给我结果", "async": True})
            self.assertEqual(sent.status_code, 200, sent.text)
            generate.assert_not_called()
            self.assertTrue(consume_one_queued_chat(self.Session))

        self.db.expire_all()
        run = self.db.query(ChatRun).one()
        answer = self.db.query(Message).filter_by(id=run.agent_message_id).one()
        self.assertEqual(run.status, "done")
        self.assertEqual(answer.status, "done")
        self.assertEqual(answer.content, "后台完成")
        self.assertEqual(self.db.query(WorkItem).count(), 0)

    def test_decision_triage_is_not_called_by_default_and_choice_survives_queue(self):
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch("services.chat_service._generate", return_value=("普通答复", {})), \
             patch("services.decision_inference.classify_chat_intent", return_value=None) as classify:
            response = self.client_alice.post(
                f"/api/agents/{self.agent.id}/chat", json={"content": "默认关闭", "async": True})
            self.assertEqual(response.status_code, 200, response.text)
            run = self.db.query(ChatRun).one()
            self.assertFalse(run.decision_model_enabled)
            self.assertTrue(consume_one_queued_chat(self.Session))
            classify.assert_not_called()

    def test_opted_in_but_unbound_decision_model_performs_no_inference_request(self):
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch("services.chat_service._generate", return_value=("普通答复", {})), \
             patch("services.decision_inference._completion",
                   side_effect=AssertionError("未绑定模型不得请求推理端点")) as completion:
            response = self.client_alice.post(
                f"/api/agents/{self.agent.id}/chat",
                json={"content": "没有绑定模型", "async": True, "use_decision_model": True})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(consume_one_queued_chat(self.Session))
            completion.assert_not_called()

    def test_explicit_turn_choice_is_frozen_in_run_and_session_false_can_override(self):
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch("services.chat_service._generate", return_value=("普通答复", {})), \
             patch("services.decision_inference.classify_chat_intent", return_value=None) as classify:
            response = self.client_alice.post(
                f"/api/agents/{self.agent.id}/chat",
                json={"content": "本轮开启", "async": True, "use_decision_model": True})
            self.assertEqual(response.status_code, 200, response.text)
            run = self.db.query(ChatRun).one()
            self.assertTrue(run.decision_model_enabled)
            self.assertTrue(consume_one_queued_chat(self.Session))
            classify.assert_called_once()

            conversation = Conversation(agent_id=self.agent.id, owner_id="alice", channel_type="web",
                                       title="默认开启", decision_model_enabled=True)
            self.db.add(conversation)
            self.db.commit()
            self.db.refresh(conversation)
            classify.reset_mock()
            response = self.client_alice.post(
                f"/api/agents/{self.agent.id}/chat",
                json={"content": "本轮关闭", "async": True,
                      "conversation_id": conversation.id, "use_decision_model": False})
            self.assertEqual(response.status_code, 200, response.text)
            run = self.db.query(ChatRun).order_by(ChatRun.id.desc()).first()
            self.assertFalse(run.decision_model_enabled)
            self.assertTrue(consume_one_queued_chat(self.Session))
            classify.assert_not_called()

    def test_provider_run_is_not_blocked_by_cli_registry_state_changing_after_enqueue(self):
        self.agent.runtime = "dsh"
        self.agent.model_provider = "cli"
        self.db.add(RuntimeRegistry(machine_id="machine-1", cli="dsh", protocol_family="stdio",
                                    owner_id="alice", last_seen=utcnow() - datetime.timedelta(days=1)))
        self.db.commit()
        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch("services.chat_service._generate") as generate:
            sent = self.client_alice.post(
                f"/api/agents/{self.agent.id}/chat", json={"content": "继续用provider", "async": True})
            self.assertEqual(sent.status_code, 200, sent.text)
            generate.assert_not_called()

        with patch.object(runtime_exec, "enabled", return_value=True), \
             patch("services.chat_service._generate", return_value=("provider完成", {})) as generate:
            self.assertTrue(consume_one_queued_chat(self.Session))
        self.db.expire_all()
        run = self.db.query(ChatRun).one()
        self.assertEqual(run.execution_mode, "provider")
        self.assertEqual(run.status, "done")
        self.assertEqual(generate.call_args.args[-1], "provider")


if __name__ == "__main__":
    unittest.main()
