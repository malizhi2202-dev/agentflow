"""Explicit follow-up suggestions are private UI data, never chat turns."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.message import Message
from tests._auth_harness import AuthHarness


class ChatSuggestionPromptTests(unittest.TestCase):
    def test_context_is_bounded_before_being_sent_to_the_provider(self):
        agent = SimpleNamespace(
            runtime="custom", model_provider="openai", model_name="test", model_config_json={},
            custom_env={}, custom_args=[], api_key_encrypted="",
        )
        history = [{"role": "user" if index % 2 == 0 else "agent", "content": "x" * 10000}
                   for index in range(6)]
        with patch("services.chat_service._generate", return_value=(
            '{"actions":[{"label":"下一步","prompt":"请继续分析。","primary":true}]}', {},
        )) as generate:
            from services.chat_suggestions import generate_chat_suggestions
            generate_chat_suggestions(agent, history)
        provider_messages = generate.call_args.args[1]
        self.assertLess(len(provider_messages[1]["content"]), 8000)


class ChatSuggestionsTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.agent = Agent(
            owner_id="alice", name="助理", runtime="custom", model_provider="openai",
            model_name="test-model", api_key_encrypted="", model_config_json={},
            status="running", visibility="private",
        )
        self.db.add(self.agent)
        self.db.flush()
        self.conversation = Conversation(
            agent_id=self.agent.id, owner_id="alice", workspace_id=1,
            channel_type="web", title="分析方案",
        )
        self.db.add(self.conversation)
        self.db.flush()
        self.user_message = Message(
            conversation_id=self.conversation.id, role="user", content="分析部署方案",
            status="done",
        )
        self.assistant_message = Message(
            conversation_id=self.conversation.id, role="agent", content="可以先比较成本和风险。",
            status="done",
        )
        self.db.add_all([self.user_message, self.assistant_message])
        self.db.commit()

    def test_owner_can_regenerate_suggestions_without_creating_chat_message_or_run(self):
        with patch("services.chat_service._generate", return_value=(
            '{"actions":[{"label":"比较成本","prompt":"请比较这两个方案的长期成本。"},'
            '{"label":"列出风险","prompt":"请列出部署方案的主要风险。"}]}', {},
        )) as generate:
            response = self.client("alice").post(
                f"/api/chat/conversations/{self.conversation.id}/suggestions/regenerate",
                json={"message_id": self.assistant_message.id},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["message_id"], self.assistant_message.id)
        self.assertEqual([item["label"] for item in response.json()["suggestions"]], ["比较成本", "列出风险"])
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.conversation.id).count(), 2)
        self.assertEqual(self.db.query(ChatRun).filter_by(conversation_id=self.conversation.id).count(), 0)
        history = self.client("alice").get(
            f"/api/chat/{self.conversation.id}/messages?limit=100",
        )
        self.assertEqual(history.status_code, 200, history.text)
        persisted = next(row for row in history.json() if row["id"] == self.assistant_message.id)
        self.assertEqual(persisted["quick_actions"], response.json()["suggestions"])

    def test_regeneration_replaces_suggestions_on_the_same_assistant_message(self):
        client = self.client("alice")
        endpoint = f"/api/chat/conversations/{self.conversation.id}/suggestions/regenerate"
        with patch("services.chat_service._generate", return_value=(
            '{"actions":[{"label":"初始建议","prompt":"第一次"}]}', {},
        )):
            first = client.post(endpoint, json={"message_id": self.assistant_message.id})
        self.assertEqual(first.status_code, 200, first.text)

        with patch("services.chat_service._generate", return_value=(
            '{"actions":[{"label":"新建议","prompt":"第二次"}]}', {},
        )):
            second = client.post(endpoint, json={"message_id": self.assistant_message.id})
        self.assertEqual(second.status_code, 200, second.text)
        history = client.get(f"/api/chat/{self.conversation.id}/messages?limit=100")
        persisted = next(row for row in history.json() if row["id"] == self.assistant_message.id)
        self.assertEqual(persisted["quick_actions"], [{"label": "新建议", "prompt": "第二次", "primary": True}])

    def test_other_user_cannot_regenerate_private_conversation_suggestions(self):
        response = self.client("bob").post(
            f"/api/chat/conversations/{self.conversation.id}/suggestions/regenerate",
            json={"message_id": self.assistant_message.id},
        )
        self.assertEqual(response.status_code, 404)
        history = self.client("bob").get(
            f"/api/chat/{self.conversation.id}/messages?limit=100",
        )
        self.assertEqual(history.status_code, 404)

    def test_stale_assistant_message_is_rejected(self):
        stale = self.assistant_message.id
        prior_actions = [{"label": "原建议", "prompt": "只属于旧回复。", "primary": True}]
        self.assistant_message.quick_actions_json = prior_actions
        newer = Message(conversation_id=self.conversation.id, role="agent",
                        content="更新后的答复", status="done")
        self.db.add(newer)
        self.db.commit()
        response = self.client("alice").post(
            f"/api/chat/conversations/{self.conversation.id}/suggestions/regenerate",
            json={"message_id": stale},
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.db.refresh(self.assistant_message)
        self.assertEqual(self.assistant_message.quick_actions_json, prior_actions)

    def test_provider_failure_has_explicit_error_and_does_not_change_history(self):
        prior_actions = [{"label": "原建议", "prompt": "保留这条建议。", "primary": True}]
        self.assistant_message.quick_actions_json = prior_actions
        self.db.commit()
        with patch("services.chat_service._generate", side_effect=RuntimeError("provider unavailable")):
            response = self.client("alice").post(
                f"/api/chat/conversations/{self.conversation.id}/suggestions/regenerate",
                json={"message_id": self.assistant_message.id},
            )
        self.assertEqual(response.status_code, 502)
        self.assertIn("快捷建议生成失败", response.json()["detail"])
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.conversation.id).count(), 2)
        self.assertEqual(self.db.query(ChatRun).filter_by(conversation_id=self.conversation.id).count(), 0)
        self.db.refresh(self.assistant_message)
        self.assertEqual(self.assistant_message.quick_actions_json, prior_actions)

    def test_agent_revoked_during_generation_is_rechecked_before_returning_suggestions(self):
        prior_actions = [{"label": "原建议", "prompt": "不能被撤权请求覆盖。", "primary": True}]
        self.assistant_message.quick_actions_json = prior_actions
        self.db.commit()

        def generate_then_archive(*_args, **_kwargs):
            fresh = self.Session()
            try:
                agent = fresh.query(Agent).filter_by(id=self.agent.id).one()
                agent.status = "archived"
                fresh.commit()
            finally:
                fresh.close()
            return ('{"actions":[{"label":"继续","prompt":"请继续。","primary":true}]}', {})

        with patch("services.chat_service._generate", side_effect=generate_then_archive):
            response = self.client("alice").post(
                f"/api/chat/conversations/{self.conversation.id}/suggestions/regenerate",
                json={"message_id": self.assistant_message.id},
            )
        self.assertEqual(response.status_code, 403, response.text)
        self.db.refresh(self.assistant_message)
        self.assertEqual(self.assistant_message.quick_actions_json, prior_actions)

    def test_active_chat_run_blocks_suggestion_refresh(self):
        pending_user = Message(conversation_id=self.conversation.id, role="user",
                               content="还有一个问题", status="done")
        pending_agent = Message(conversation_id=self.conversation.id, role="agent",
                                content="", status="processing")
        self.db.add_all([pending_user, pending_agent])
        self.db.flush()
        self.db.add(ChatRun(
            conversation_id=self.conversation.id, user_message_id=pending_user.id,
            agent_message_id=pending_agent.id, runtime_name="custom", execution_mode="provider",
            status="running",
        ))
        self.db.commit()
        response = self.client("alice").post(
            f"/api/chat/conversations/{self.conversation.id}/suggestions/regenerate",
            json={"message_id": self.assistant_message.id},
        )
        self.assertEqual(response.status_code, 409, response.text)


if __name__ == "__main__":
    unittest.main()
