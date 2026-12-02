import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from services.chat_service import chat_service
from tests._auth_harness import AuthHarness


class SimpleTaskChatTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        self.agent = Agent(owner_id="alice", name="助手", description="", runtime="codex",
                           model_provider="cli", model_name="",
                           api_key_encrypted="", model_config_json={},
                           status="running", visibility="private")
        self.db.add(self.agent)
        self.db.commit()
        self.db.refresh(self.agent)
        self.actor = {"id": "alice", "role": "member", "active": True,
                      "custom_permissions": ["project:read", "project:write"]}

    def test_valid_simple_task_uses_result_without_calling_agent_runtime_or_tools(self):
        result = SimpleNamespace(task_type="polish", text="烦请尽快回复我。",
                                 latency_ms=23, model_id=8, fallback_required=False)
        with patch("services.decision_inference.execute_simple_task", return_value=result), \
             patch("services.chat_service.runtime_exec.enabled", return_value=True), \
             patch("services.chat_service.runtime_exec.execute") as runtime, \
             patch("services.decision_inference.classify_chat_intent") as triage:
            response = chat_service.send_message(
                self.agent.id, "润色：请尽快回复我。", "alice", self.db, actor=self.actor,
            )
        runtime.assert_not_called()
        triage.assert_not_called()
        self.assertEqual(response["agent_message"]["content"], "烦请尽快回复我。")
        self.assertEqual(response["agent_message"]["decision"]["kind"], "simple_task")
        self.assertEqual(response["agent_message"]["decision"]["status"], "completed")

    def test_schema_failure_falls_back_to_configured_codex_runtime_without_tools(self):
        result = SimpleNamespace(task_type="polish", text=None, latency_ms=31,
                                 model_id=8, fallback_required=True)
        with patch("services.decision_inference.execute_simple_task", return_value=result), \
             patch("services.chat_service.runtime_exec.enabled", return_value=True), \
             patch("services.chat_service.runtime_exec.execute", return_value={
                 "reply": "由 Codex 运行时改写。", "usage": {"prompt_tokens": 2,
                                                       "completion_tokens": 3,
                                                       "total_tokens": 5},
             }) as runtime, \
             patch("services.decision_inference.classify_chat_intent") as triage:
            response = chat_service.send_message(
                self.agent.id, "润色：请尽快回复我。", "alice", self.db, actor=self.actor,
            )
        self.assertEqual(response["agent_message"]["content"], "由 Codex 运行时改写。")
        self.assertEqual(response["agent_message"]["decision"]["status"], "fallback_to_agent_runtime")
        runtime.assert_called_once()
        triage.assert_not_called()
        prompt = runtime.call_args.args[1]
        self.assertNotIn("create_project", prompt)
        self.assertNotIn("工作区功能", prompt)

    def test_created_file_is_returned_as_a_downloadable_message_artifact(self):
        result = SimpleNamespace(task_type="create_file", text="文件已生成：说明.md",
                                 filename="说明.md", artifact_content="# 说明\n",
                                 latency_ms=23, model_id=8, fallback_required=False)
        with patch("services.decision_inference.execute_simple_task", return_value=result), \
             patch("services.chat_service.runtime_exec.enabled", return_value=True), \
             patch("services.chat_service.runtime_exec.execute") as runtime:
            response = chat_service.send_message(
                self.agent.id, "建文件：说明.md\n需求：写一份说明", "alice", self.db, actor=self.actor,
            )
        runtime.assert_not_called()
        self.assertEqual(response["agent_message"]["decision"]["artifact"], {
            "filename": "说明.md", "content": "# 说明\n",
        })


if __name__ == "__main__":
    unittest.main()
