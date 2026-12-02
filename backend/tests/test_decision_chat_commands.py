"""Decision-model slash commands must stay inside the caller's chat/domain scope."""
import unittest
from unittest.mock import patch

from models.agent import Agent
from models.decision import DecisionModel, FinetuneBatch
from models.domain import Domain
from services.chat_service import chat_service
from tests._auth_harness import AuthHarness


class DecisionChatCommandTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        self.domain = Domain(name="alice-domain", owner_id="alice", finetune_enabled=False)
        self.db.add(self.domain)
        self.db.flush()
        self.agent = Agent(
            owner_id="alice", name="alice-agent", description="", runtime="dsh",
            model_provider="cli", model_name="", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
            domain_id=self.domain.id,
        )
        self.db.add(self.agent)
        self.db.commit()
        self.db.refresh(self.agent)
        self.actor = {"id": "alice", "role": "member", "active": True,
                      "custom_permissions": ["project:read", "project:write"]}

    def send(self, content, *, agent=None, actor=None, owner_id="alice"):
        with patch("services.chat_service._generate", side_effect=AssertionError("slash command called LLM")), \
             patch("services.decision_inference.classify_chat_intent",
                   side_effect=AssertionError("slash command called decision inference")):
            return chat_service.send_message(
                (agent or self.agent).id, content, owner_id, self.db,
                actor=actor or self.actor,
            )

    def test_help_is_discoverable_in_chat_without_calling_an_llm(self):
        result = self.send("/help")

        self.assertEqual(result["agent_message"]["status"], "done")
        self.assertIn("/决策模型 推荐", result["agent_message"]["content"])
        self.assertIn("/决策模型 状态", result["agent_message"]["content"])

    def test_help_completes_without_waiting_for_offline_runtime_or_async_worker(self):
        from models.chat_event import ChatEvent
        from models.chat_run import ChatRun

        with patch("services.chat_queue.runtime_is_offline", return_value=True), \
             patch("services.chat_service._generate", side_effect=AssertionError("slash command called LLM")), \
             patch("services.decision_inference.classify_chat_intent",
                   side_effect=AssertionError("slash command called decision inference")):
            result = chat_service.send_message(
                self.agent.id, "/help", "alice", self.db, actor=self.actor,
                channel_type="web", _enqueue_web=True,
            )

        self.assertNotIn("queued", result)
        self.assertEqual(result["agent_message"]["status"], "done")
        run = self.db.query(ChatRun).one()
        self.assertEqual((run.runtime_name, run.execution_mode, run.status),
                         ("platform", "command", "done"))
        events = self.db.query(ChatEvent).order_by(ChatEvent.id).all()
        self.assertEqual([event.event_type for event in events], ["chat:message", "chat:done"])

    def test_finetune_help_only_appears_after_domain_owner_opt_in(self):
        result = self.send("/决策模型 帮助")

        self.assertIn("显式开启微调", result["agent_message"]["content"])
        self.assertNotIn("/决策模型 微调", result["agent_message"]["content"])

    def test_status_and_recommendation_are_explicit_read_only_commands(self):
        status = self.send("/决策模型 状态")
        recommendation = self.send("/决策模型 推荐")

        self.assertIn("alice-domain", status["agent_message"]["content"])
        self.assertIn("微调授权未开启", status["agent_message"]["content"])
        self.assertIn("没有已启用且健康的决策模型", recommendation["agent_message"]["content"])

    def test_recommendation_does_not_label_single_probe_latency_as_p95(self):
        model = DecisionModel(
            owner_id="alice", domain_id=self.domain.id, name="small", track="local",
            base_url="http://127.0.0.1:11434/v1", health="healthy",
            probe_latency_ms=456, latency_p95_ms=None,
            bindings=["chat_triage"], enabled=True,
        )
        self.db.add(model)
        self.db.commit()

        result = self.send("/决策模型 推荐")

        self.assertIn("探测耗时 456 ms", result["agent_message"]["content"])
        self.assertIn("P95 未测", result["agent_message"]["content"])
        self.assertNotIn("P95 456 ms", result["agent_message"]["content"])

    def test_register_command_creates_an_unbound_local_model_in_callers_domain(self):
        result = self.send("/决策模型 登记 local-test http://127.0.0.1:9001/v1")

        model = self.db.query(DecisionModel).filter_by(owner_id="alice", name="local-test").one()
        self.assertEqual(model.domain_id, self.domain.id)
        self.assertEqual(model.bindings, [])
        self.assertEqual(result["agent_message"]["status"], "done")
        self.assertIn("未启用", result["agent_message"]["content"])

    def test_finetune_command_does_not_create_a_batch_when_domain_opt_in_is_off(self):
        result = self.send("/决策模型 微调 新批次 Qwen/Qwen3-0.6B")

        self.assertEqual(self.db.query(FinetuneBatch).count(), 0)
        self.assertIn("尚未开启", result["agent_message"]["content"])

    def test_finetune_command_creates_and_queues_only_after_domain_opt_in(self):
        self.domain.finetune_enabled = True
        self.db.commit()

        def queue_training(db, owner_id, batch_id):
            row = db.query(FinetuneBatch).filter_by(id=batch_id, owner_id=owner_id).one()
            row.status = "queued"
            db.commit()
            return row

        with patch("services.finetune.create_dataset") as create_dataset, \
             patch("services.finetune.queue_training", side_effect=queue_training):
            result = self.send("/决策模型 微调 新批次 Qwen/Qwen3-0.6B")

        create_dataset.assert_called_once()
        row = self.db.query(FinetuneBatch).one()
        self.assertEqual(row.status, "queued")
        self.assertIn("已排队", result["agent_message"]["content"])

    def test_evaluation_command_uses_only_owned_batches_and_selected_replay_ids(self):
        self.domain.finetune_enabled = True
        row = FinetuneBatch(owner_id="alice", domain_id=self.domain.id,
                            task_name="trained", base_model="Qwen/Qwen3-0.6B",
                            status="trained", gate_verdict="blocked")
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        captured = {}

        def queue_evaluation(db, owner_id, batch_id, set_ids):
            captured.update(owner_id=owner_id, batch_id=batch_id, set_ids=set_ids)
            row.evaluation_status = "queued"
            db.commit()
            return row

        with patch("services.finetune_evaluation.queue_evaluation", side_effect=queue_evaluation):
            result = self.send(f"/决策模型 评测 {row.id} 12,13")

        self.assertEqual(captured, {"owner_id": "alice", "batch_id": row.id, "set_ids": [12, 13]})
        self.assertIn("已排队", result["agent_message"]["content"])

    def test_public_agent_cannot_run_callers_decision_model_commands(self):
        public_agent = Agent(
            owner_id="bob", name="public-agent", description="", runtime="dsh",
            model_provider="cli", model_name="", api_key_encrypted="",
            model_config_json={}, status="running", visibility="public",
            domain_id=self.domain.id,
        )
        self.db.add(public_agent)
        self.db.commit()
        self.db.refresh(public_agent)

        result = self.send("/决策模型 登记 attempted http://127.0.0.1:9001/v1", agent=public_agent)

        self.assertIsNone(self.db.query(DecisionModel).filter_by(name="attempted").first())
        self.assertIn("仅限 Agent 拥有者", result["agent_message"]["content"])


if __name__ == "__main__":
    unittest.main()
