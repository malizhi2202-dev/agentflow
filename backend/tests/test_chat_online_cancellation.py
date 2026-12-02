import os
import sys
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from models.chat_run import ChatRun
from models.message import Message
from models.metrics import SessionMetric
from services.chat_service import chat_service
from services.chat_queue import stop_chat_run
from tests._auth_harness import AuthHarness


class OnlineChatCancellationTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        self.agent = Agent(owner_id="alice", name="在线助手", runtime="dsh",
                           model_provider="cli", model_name="", api_key_encrypted="",
                           model_config_json={}, status="running", visibility="private")
        self.db.add(self.agent)
        self.db.commit()
        self.db.refresh(self.agent)
        self.actor = {"id": "alice", "role": "member", "active": True,
                      "custom_permissions": []}

    def test_online_web_message_has_persistent_run_and_can_be_stopped(self):
        generating = threading.Event()
        release = threading.Event()
        output = {}

        def slow_generate(*_args, **_kwargs):
            generating.set()
            release.wait(5)
            return "不应保存的迟到回复", {}

        def send():
            db = self.Session()
            try:
                output["result"] = chat_service.send_message(
                    self.agent.id, "正在生成时停止我", "alice", db,
                    actor=self.actor, channel_type="web",
                )
            except Exception as exc:
                output["error"] = exc
            finally:
                db.close()

        with patch("services.chat_service._generate", side_effect=slow_generate):
            worker = threading.Thread(target=send)
            worker.start()
            self.assertTrue(generating.wait(3), "在线模型调用没有启动")
            deadline = time.monotonic() + 3
            run = None
            while time.monotonic() < deadline:
                run = self.db.query(ChatRun).order_by(ChatRun.id.desc()).first()
                if run:
                    break
                time.sleep(.02)
            self.assertIsNotNone(run, "在线消息没有持久运行记录")
            self.assertEqual(run.status, "running")
            prompt_message_id = run.user_message_id
            result = stop_chat_run(self.db, run.agent_message_id, "alice")
            self.assertEqual(result["status"], "stopping")
            release.set()
            worker.join(5)

        self.assertFalse(worker.is_alive())
        self.assertNotIn("error", output)
        answer = self.db.query(Message).filter_by(id=run.agent_message_id).one()
        self.db.refresh(run)
        self.assertEqual(answer.status, "stopped")
        self.assertNotEqual(answer.content, "不应保存的迟到回复")
        self.assertEqual(run.status, "cancelled")
        self.assertIsNone(run.user_message_id)
        self.assertIsNone(self.db.get(Message, prompt_message_id))

        client = self.client("alice")
        restores = client.get(f"/api/chat/conversations/{run.conversation_id}/draft-restores")
        self.assertEqual(restores.status_code, 200, restores.text)
        self.assertEqual(len(restores.json()["restores"]), 1)
        restore = restores.json()["restores"][0]
        self.assertEqual(restore["content"], "正在生成时停止我")
        self.assertEqual(self.client("bob").get(
            f"/api/chat/conversations/{run.conversation_id}/draft-restores").status_code, 404)
        consumed = client.delete(
            f"/api/chat/conversations/{run.conversation_id}/draft-restores/{restore['id']}")
        self.assertEqual(consumed.status_code, 204)
        self.assertEqual(client.get(
            f"/api/chat/conversations/{run.conversation_id}/draft-restores").json()["restores"], [])

    def test_completed_online_web_message_closes_run_as_done(self):
        with patch("services.chat_service._generate", return_value=("回复完成", {})):
            result = chat_service.send_message(
                self.agent.id, "请回复", "alice", self.db, actor=self.actor,
                channel_type="web",
            )
        run = self.db.query(ChatRun).filter_by(agent_message_id=result["agent_message"]["id"]).one()
        self.assertEqual(result["agent_message"]["status"], "done")
        self.assertEqual(run.status, "done")
        self.assertIsNotNone(run.finished_at)

    def test_chat_telemetry_uses_the_isolated_test_database(self):
        with patch("services.chat_service._generate", return_value=("已完成", {})):
            chat_service.send_message(
                self.agent.id, "记录在测试库", "alice", self.db,
                actor=self.actor, channel_type="web",
            )
        metrics = self.db.query(SessionMetric).filter_by(
            entity_type="agent", entity_id=self.agent.id, owner_id="alice",
            tool_name="chat",
        ).all()
        self.assertEqual(len(metrics), 1)

    def test_http_stop_endpoint_cancels_online_request(self):
        generating = threading.Event()
        release = threading.Event()
        output = {}

        def slow_generate(*_args, **_kwargs):
            generating.set()
            release.wait(5)
            return "迟到结果", {}

        def send_http():
            client = self.client("alice")
            try:
                output["response"] = client.post(
                    f"/api/agents/{self.agent.id}/chat", json={"content": "请执行时停止"})
            finally:
                client.close()

        with patch("services.chat_service._generate", side_effect=slow_generate):
            worker = threading.Thread(target=send_http)
            worker.start()
            self.assertTrue(generating.wait(3), "HTTP 在线模型调用没有启动")
            run = self.db.query(ChatRun).order_by(ChatRun.id.desc()).first()
            self.assertIsNotNone(run)
            stopper = self.client("alice")
            stopped = stopper.post(f"/api/chat/runs/{run.agent_message_id}/stop")
            stopper.close()
            self.assertEqual(stopped.status_code, 200, stopped.text)
            self.assertFalse(stopped.json()["restore_to_input"])
            release.set()
            worker.join(5)

        self.assertFalse(worker.is_alive())
        self.assertEqual(output["response"].status_code, 200, output["response"].text)
        self.assertEqual(output["response"].json()["agent_message"]["status"], "stopped")
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, "cancelled")

    def test_external_channel_message_creates_and_finishes_inline_chat_run(self):
        with patch("services.chat_service._generate", return_value=("回复完成", {})):
            chat_service.send_message(
                self.agent.id, "频道消息", "alice", self.db, actor=self.actor,
                channel_type="telegram",
            )
        run = self.db.query(ChatRun).one()
        self.assertEqual(run.status, "done")

    def test_unexpected_context_error_closes_run_and_message(self):
        with patch("services.agent_execution_context.skill_context", side_effect=RuntimeError("context failed")):
            with self.assertRaisesRegex(RuntimeError, "context failed"):
                chat_service.send_message(
                    self.agent.id, "会话上下文异常", "alice", self.db,
                    actor=self.actor, channel_type="web",
                )
        run = self.db.query(ChatRun).one()
        answer = self.db.query(Message).filter_by(id=run.agent_message_id).one()
        self.assertEqual(run.status, "failed")
        self.assertEqual(answer.status, "error")
        self.assertIn("运行异常结束", answer.content)


if __name__ == "__main__":
    unittest.main()
