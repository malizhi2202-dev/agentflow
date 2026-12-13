import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from models.decision import DecisionModel
from models.message import Message
from services.chat_service import chat_service
from tests._auth_harness import AuthHarness


class ChatTriageRuntimeTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        self.agent = Agent(owner_id="alice", name="助手", description="", runtime="dsh",
                           model_provider="cli", model_name="", api_key_encrypted="",
                           model_config_json={}, status="running", visibility="private")
        self.db.add(self.agent)
        self.db.add(DecisionModel(owner_id="alice", name="triage-mini", track="local",
                                  base_url="http://triage.test/v1", health="healthy",
                                  bindings=["chat_triage"], enabled=True))
        self.db.commit()
        self.db.refresh(self.agent)
        self.actor = {"id": "alice", "role": "member", "active": True,
                      "custom_permissions": ["project:read", "project:write"]}

    def _send_with_intent(self, intent):
        triage = SimpleNamespace(intent=intent,
                                  probabilities={"direct_answer": 0.9 if intent == "direct_answer" else 0.05,
                                                 "workspace_action": 0.9 if intent == "workspace_action" else 0.05,
                                                 "scene_invocation": 0.9 if intent == "scene_invocation" else 0.05},
                                  confidence=0.9, model_id=7, latency_ms=14,
                                  source="cloud_api_fallback")
        captured = {}

        def generate(_agent, messages, _api_key, _tools=None):
            captured["messages"] = messages
            return "已处理", {}

        with patch("services.decision_inference.classify_chat_intent", return_value=triage) as classifier, \
             patch("services.chat_service._generate", side_effect=generate):
            result = chat_service.send_message(
                self.agent.id, {"direct_answer": "请直接回答问题", "workspace_action": "请创建项目",
                                "scene_invocation": "调用场景整理报告"}[intent],
                "alice", self.db, actor=self.actor,
                use_decision_model=True,
            )
        classifier.assert_called_once()
        return result, captured["messages"]

    def test_direct_answer_triage_disables_workspace_tools_and_persists_metadata(self):
        result, messages = self._send_with_intent("direct_answer")
        system = messages[0]["content"]
        self.assertNotIn("工作区功能：", system)
        self.assertIn("直接问答", system)
        self.assertEqual(result["agent_message"]["decision"]["intent"], "direct_answer")
        self.assertEqual(result["agent_message"]["decision"]["source"], "cloud_api_fallback")
        message = self.db.query(Message).filter_by(id=result["agent_message"]["id"]).one()
        self.assertEqual(message.decision_json["intent"], "direct_answer")

    def test_history_keeps_recent_turns_and_saves_only_older_messages(self):
        from services.context_compaction import brief_history
        history = [{'role':'assistant', 'content':str(i) * 2000} for i in range(9)]
        with patch('services.context_compaction.save_checkpoint', return_value='id') as save:
            result = brief_history(history)
            self.assertEqual(save.call_args.args[0]['messages'], history[:-4])
            self.assertEqual(result[1:], history[-4:])
            self.assertIn('get_context_checkpoint', result[0]['content'])
        with patch('services.context_compaction.save_checkpoint', return_value=None):
            self.assertEqual(brief_history(history), history)

    def test_long_skill_is_discovered_without_sending_body(self):
        from models.tool import Tool
        from models.agent_tool import AgentTool
        skill = Tool(owner_id='alice', name='审查手册', type='skill', status='active',
                     visibility='public', content_md='BIG_SKILL_CANARY' * 500)
        self.db.add(skill)
        self.db.flush()
        self.db.add(AgentTool(agent_id=self.agent.id, tool_id=skill.id))
        self.db.commit()
        _, messages = self._send_with_intent('workspace_action')
        system = messages[0]['content']
        self.assertIn('审查手册', system)
        self.assertIn('read_skill_file', system)
        self.assertNotIn('BIG_SKILL_CANARY', system)
        _, messages = self._send_with_intent('direct_answer')
        self.assertNotIn('BIG_SKILL_CANARY', messages[0]['content'])

    def test_cli_transports_share_compact_catalog(self):
        for runtime in ('codex', 'dsh', 'hermes', 'claude_code'):
            with self.subTest(runtime=runtime):
                self.agent.runtime = runtime
                self.db.commit()
                _, messages = self._send_with_intent('workspace_action')
                system = messages[0]['content']
                self.assertIn('create_project(', system)
                self.assertIn('read_skill_file(', system)
                self.assertNotIn('"properties":', system)
                self.assertEqual(messages[-1]['content'], '请创建项目')

    def test_workspace_action_triage_keeps_only_caller_authorized_tools(self):
        _result, messages = self._send_with_intent("workspace_action")
        system = messages[0]["content"]
        self.assertIn("工作区功能：", system)
        self.assertIn('create_project(', system)
        self.assertNotIn('"properties":', system)

    def test_scene_triage_guides_model_to_scene_tool(self):
        _result, messages = self._send_with_intent("scene_invocation")
        system = messages[0]["content"]
        self.assertIn("场景调用", system)
        self.assertIn("invoke_scene", system)

    def test_classified_intent_never_replaces_the_explicitly_selected_agent(self):
        from models.conversation import Conversation
        for intent in ("direct_answer", "workspace_action", "scene_invocation"):
            with self.subTest(intent=intent):
                result, _messages = self._send_with_intent(intent)
                conversation = self.db.get(Conversation, result["conversation_id"])
                self.assertEqual(conversation.agent_id, self.agent.id)
                self.assertEqual(result["agent_message"]["agent_id"], self.agent.id)

    def test_triage_fallback_is_visible_and_keeps_original_agent_tools(self):
        fallback = SimpleNamespace(
            status="fallback", fallback_reason="low_confidence", intent=None,
            probabilities={"direct_answer": 0.55, "workspace_action": 0.4,
                           "scene_invocation": 0.05}, confidence=0.55,
            model_id=7, latency_ms=14, source="primary",
        )
        captured = {}
        with patch("services.decision_inference.classify_chat_intent", return_value=fallback), \
             patch("services.chat_service._generate", side_effect=lambda _agent, messages, _key, _tools=None:
                   (captured.setdefault("system", messages[0]["content"]) and "继续处理", {})):
            result = chat_service.send_message(
                self.agent.id, "请创建项目", "alice", self.db, actor=self.actor,
                use_decision_model=True,
            )
        self.assertIn('create_project(', captured["system"])
        self.assertEqual(result["agent_message"]["decision"]["kind"], "chat_triage")
        self.assertEqual(result["agent_message"]["decision"]["status"], "fallback")
        self.assertEqual(result["agent_message"]["decision"]["fallback_reason"], "low_confidence")
        self.assertNotIn("intent", result["agent_message"]["decision"])
        self.assertEqual(result["agent_message"]["agent_id"], self.agent.id)

    def test_execution_contract_denial_happens_before_classifier_call(self):
        from services.execution_contract import ExecutionContractError
        with patch("services.execution_contract.assert_can_execute",
                   side_effect=ExecutionContractError("tier unavailable")), \
             patch("services.decision_inference.classify_chat_intent") as classifier:
            classifier.return_value = None
            with self.assertRaisesRegex(RuntimeError, "tier unavailable"):
                chat_service.send_message(
                    self.agent.id, "请创建项目", "alice", self.db, actor=self.actor,
                )
        classifier.assert_not_called()


if __name__ == "__main__":
    unittest.main()
