"""Owner-scoped fine-tune evaluation queue and worker integration on MySQL."""
import os
import sys
import tempfile
import unittest
import hashlib
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pathlib import Path

from models.decision import FinetuneBatch
from models.domain import Domain
from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.message import Message
from models.finetune_source_consent import FinetuneSourceConsent
from models.finetune_training_label import FinetuneTrainingLabel
from models.rsi import GoldenSet
from tests._auth_harness import AuthHarness


class FineTuneEvaluationApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._root = Path(self._tmp.name)
        self._env = patch.dict(os.environ, {"AGENTFLOW_FINETUNE_ROOT": str(self._root)})
        self._env.start()
        self.addCleanup(self._env.stop)
        owner_dir = hashlib.sha256(b"alice").hexdigest()[:24]
        artifact = self._root / owner_dir / "batch-1-attempt-1-deadbeef" / "adapter"
        artifact.mkdir(parents=True)
        (artifact / "adapter_config.json").write_text("{}", encoding="utf-8")
        (artifact / "adapter_model.safetensors").write_bytes(b"weights")
        self.domain = Domain(name="evaluation domain", owner_id="alice", finetune_enabled=True)
        self.db.add(self.domain)
        self.db.flush()
        self.batch = FinetuneBatch(
            owner_id="alice", domain_id=self.domain.id, task_name="trained candidate",
            base_model="Qwen/Qwen3.5-2B", status="trained", hw_ok=True,
            training_artifact_dir=str(artifact), dataset_jsonl='{"messages": []}\n',
        )
        self.db.add(self.batch)
        agent = Agent(owner_id="alice", name="evaluation source", description="", runtime="custom",
                      model_provider="openai", model_name="test", api_key_encrypted="",
                      model_config_json={}, status="running", domain_id=self.domain.id)
        self.db.add(agent)
        self.db.flush()
        conversation = Conversation(owner_id="alice", agent_id=agent.id, channel_type="web")
        self.db.add(conversation)
        self.db.flush()
        source_message = Message(conversation_id=conversation.id, role="user", content="source",
                                 status="done")
        self.db.add(source_message)
        self.db.flush()
        self.training_label = FinetuneTrainingLabel(
            owner_id="alice", domain_id=self.domain.id,
            source_message_id=source_message.id, intent_label="direct_answer",
        )
        self.db.add_all([
            self.training_label,
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="conversation", source_id=conversation.id, allowed=True),
        ])
        self.db.flush()
        self.batch.source_manifest_json = {
            "version": 2, "sample_count": 1,
            "conversation_ids": [conversation.id], "message_ids": [source_message.id],
            "memory_ids": [], "training_label_ids": [self.training_label.id],
        }
        self.db.commit()
        self.db.refresh(self.batch)

    def test_api_queues_only_real_server_evaluation_and_rejects_client_metrics(self):
        endpoint = f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate"
        client = self.client("alice")
        forged = client.post(endpoint, json={
            "acc": 100, "ece": 0, "agree": 100,
        })
        self.assertEqual(forged.status_code, 400, forged.text)
        self.assertIn("指标均由服务端确定", forged.text)

        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            queued = client.post(endpoint, json={})
        self.assertEqual(queued.status_code, 202, queued.text)
        body = queued.json()["batch"]
        self.assertEqual(body["evaluation_status"], "queued")
        self.assertEqual(body["gate_verdict"], "blocked")
        self.assertIsNone(body["evaluation_report"])

    def test_api_accepts_only_frozen_decision_evaluation_set_ids(self):
        from services import rsi_service

        cases = [{"id": "replay-1", "prompt": "Choose yes or no", "expected": "yes",
                  "options": {"yes": "Yes", "no": "No"}}]
        valid = rsi_service.create_golden_set(
            self.db, name="alice replay eval", cases=cases, kind="decision_eval", owner_id="alice",
            domain_id=self.domain.id)
        rsi_service.freeze_golden_set(self.db, valid.id, actor="alice")
        invalid = rsi_service.create_golden_set(
            self.db, name="alice unfrozen eval", cases=cases, kind="decision_eval", owner_id="alice",
            domain_id=self.domain.id)

        endpoint = f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate"
        client = self.client("alice")
        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            good = client.post(endpoint, json={"evaluation_set_ids": [valid.id]})
        self.assertEqual(good.status_code, 202, good.text)
        self.db.refresh(self.batch)
        self.assertEqual(self.batch.evaluation_set_ids_json, [valid.id])

        self.batch.evaluation_status = "none"
        self.db.commit()
        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            unfrozen = client.post(endpoint, json={"evaluation_set_ids": [invalid.id]})
        self.assertEqual(unfrozen.status_code, 409, unfrozen.text)
        self.assertIn("冻结", unfrozen.text)

    def test_evaluation_set_id_cannot_select_another_users_private_cases(self):
        from services import rsi_service

        other = rsi_service.create_golden_set(
            self.db, name="bob private replay", cases=[
                {"id": "private", "prompt": "secret input", "expected": "yes",
                 "options": {"yes": "Yes", "no": "No"}},
            ], kind="decision_eval", owner_id="bob")
        rsi_service.freeze_golden_set(self.db, other.id, actor="bob")
        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            response = self.client("alice").post(
                f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate",
                json={"evaluation_set_ids": [other.id]},
            )
        self.assertEqual(response.status_code, 404, response.text)

    def test_user_can_create_private_frozen_replay_set(self):
        payload = {"name": "My replay cases", "cases": [
            {"id": "r1", "prompt": "Classify", "expected": "positive",
             "options": {"positive": "Positive", "negative": "Negative"}},
        ], "domain_id": self.domain.id}
        response = self.client("alice").post(
            "/api/decision-models/finetune/evaluation-sets", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()["evaluation_set"]
        self.assertTrue(result["frozen"])
        self.assertEqual(result["owner_id"], "alice")
        alice = self.client("alice").get(
            f"/api/decision-models/finetune/evaluation-sets?domain_id={self.domain.id}")
        bob = self.client("bob").get(
            f"/api/decision-models/finetune/evaluation-sets?domain_id={self.domain.id}")
        self.assertEqual([row["id"] for row in alice.json()["evaluation_sets"]], [result["id"]])
        self.assertEqual(bob.json()["evaluation_sets"], [])
        legacy_bob = self.client("bob").get("/api/rsi/golden-sets")
        self.assertNotIn(result["id"], [row["id"] for row in legacy_bob.json()["golden_sets"]])
        malformed = self.client("alice").post("/api/decision-models/finetune/evaluation-sets", json={
            "domain_id": self.domain.id, "name": "bad case", "cases": [{"id": "bad", "prompt": "x", "options": {"a": "A", "b": "B"},
                                            "expected": {"unhashable": True}}],
        })
        self.assertEqual(malformed.status_code, 400, malformed.text)

    def test_eval_sets_are_domain_scoped_even_for_the_same_owner(self):
        from services import rsi_service

        other_domain = Domain(name="alice second domain", owner_id="alice", finetune_enabled=True)
        self.db.add(other_domain)
        self.db.flush()
        other_agent = Agent(owner_id="alice", name="second domain agent", description="",
                            runtime="custom", model_provider="openai", model_name="test",
                            api_key_encrypted="", model_config_json={}, status="running",
                            domain_id=other_domain.id)
        self.db.add(other_agent)
        self.db.flush()
        other_conversation = Conversation(owner_id="alice", agent_id=other_agent.id,
                                           channel_type="web")
        self.db.add(other_conversation)
        self.db.flush()
        other_message = Message(conversation_id=other_conversation.id, role="user",
                                content="other domain prompt", status="done")
        self.db.add(other_message)
        self.db.flush()
        other_label = FinetuneTrainingLabel(owner_id="alice", domain_id=other_domain.id,
                                            source_message_id=other_message.id,
                                            intent_label="direct_answer")
        self.db.add_all([
            other_label,
            FinetuneSourceConsent(owner_id="alice", domain_id=other_domain.id,
                                  source_type="conversation", source_id=other_conversation.id,
                                  allowed=True),
        ])
        self.db.flush()
        other_batch = FinetuneBatch(
            owner_id="alice", domain_id=other_domain.id, task_name="other domain candidate",
            base_model="Qwen/Qwen3.5-2B", status="trained", hw_ok=True,
            training_artifact_dir=self.batch.training_artifact_dir,
            dataset_jsonl='{"messages": []}\n', source_manifest_json={
                "version": 2, "sample_count": 1,
                "conversation_ids": [other_conversation.id],
                "message_ids": [other_message.id], "memory_ids": [],
                "training_label_ids": [other_label.id],
            },
        )
        self.db.add(other_batch)
        self.db.flush()
        replay = rsi_service.create_golden_set(
            self.db, name="domain one replay", kind="decision_eval", owner_id="alice",
            domain_id=self.domain.id,
            cases=[{"id": "one", "prompt": "private domain one", "expected": "yes",
                    "options": {"yes": "Yes", "no": "No"}}],
        )
        rsi_service.freeze_golden_set(self.db, replay.id, actor="alice")

        listed = self.client("alice").get(
            f"/api/decision-models/finetune/evaluation-sets?domain_id={other_domain.id}")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["evaluation_sets"], [])
        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            response = self.client("alice").post(
                f"/api/decision-models/finetune/batches/{other_batch.id}/evaluate",
                json={"evaluation_set_ids": [replay.id]},
            )
        self.assertEqual(response.status_code, 404, response.text)

    def test_source_revocation_during_real_evaluation_discards_report(self):
        from services.finetune_dataset import set_source_consent
        from services.finetune_evaluation import EvaluationInvalid, EVALUATION_CASES, evaluate_batch

        agent = Agent(owner_id="alice", name="training source", description="", runtime="custom",
                      model_provider="openai", model_name="test", api_key_encrypted="",
                      model_config_json={}, status="running", domain_id=self.domain.id)
        self.db.add(agent)
        self.db.flush()
        conversation = Conversation(owner_id="alice", agent_id=agent.id, channel_type="web")
        self.db.add(conversation)
        self.db.flush()
        source_message = Message(conversation_id=conversation.id, role="user",
                                 content="authorized sample", status="done")
        self.db.add_all([
            source_message,
            Message(conversation_id=conversation.id, role="agent", content="answer", status="done"),
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="conversation", source_id=conversation.id, allowed=True),
        ])
        self.db.flush()
        training_label = FinetuneTrainingLabel(owner_id="alice", domain_id=self.domain.id,
                                               source_message_id=source_message.id,
                                               intent_label="direct_answer")
        self.db.add(training_label)
        self.db.flush()
        self.batch.dataset_jsonl = '{"messages": []}\\n'
        self.batch.source_manifest_json = {
            "sample_count": 1, "conversation_ids": [conversation.id],
            "message_ids": [source_message.id], "memory_ids": [],
            "training_label_ids": [training_label.id],
        }
        self.db.commit()
        calls = []

        def predictor(_batch, _adapter):
            calls.append(True)
            if len(calls) == 2:
                set_source_consent(self.db, "alice", "conversation", conversation.id, False)
            return {
                case["id"]: {key: (1.0 if index == 0 else 0.0)
                              for index, key in enumerate(case["options"])}
                for case in EVALUATION_CASES
            }

        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            with self.assertRaisesRegex(EvaluationInvalid, "授权已撤回"):
                evaluate_batch(self.db, "alice", self.batch.id, model_runner=predictor)

        self.db.refresh(self.batch)
        self.assertIsNone(self.batch.evaluation_report_json)
        self.assertIsNotNone(self.batch.cancel_requested_at)

    def test_owner_can_explicitly_assign_legacy_unbound_eval_set_to_one_domain(self):
        from services import rsi_service

        legacy = rsi_service.create_golden_set(
            self.db, name="legacy unbound replay", kind="decision_eval", owner_id="alice",
            cases=[{"id": "legacy", "prompt": "old private replay", "expected": "yes",
                    "options": {"yes": "Yes", "no": "No"}}],
        )
        endpoint = f"/api/decision-models/finetune/evaluation-sets/{legacy.id}/assign-domain"
        self.assertEqual(self.client("alice").post(endpoint, json={
            "domain_id": self.domain.id,
        }).status_code, 200)
        self.db.refresh(legacy)
        self.assertEqual(legacy.domain_id, self.domain.id)
        self.assertEqual(self.client("bob").post(endpoint, json={
            "domain_id": self.domain.id,
        }).status_code, 404)
        self.assertEqual(self.client("alice").post(endpoint, json={
            "domain_id": self.domain.id,
        }).status_code, 404)

    def test_history_candidates_are_domain_scoped_redacted_and_require_human_labels(self):
        agent = Agent(
            owner_id="alice", name="triage agent", description="", runtime="dsh",
            model_provider="cli", model_name="", api_key_encrypted="", model_config_json={},
            status="running", visibility="private", domain_id=self.domain.id,
        )
        self.db.add(agent)
        self.db.flush()
        conversation = Conversation(agent_id=agent.id, owner_id="alice", channel_type="web")
        self.db.add(conversation)
        self.db.flush()
        user_message = Message(
            conversation_id=conversation.id, role="user", content="email me at alice@example.com",
            status="done",
        )
        answer = Message(
            conversation_id=conversation.id, role="agent", content="Done", status="done",
            decision_json={"intent": "workspace_action", "confidence": 0.91,
                           "probabilities": {"workspace_action": 0.91}},
        )
        self.db.add_all([user_message, answer])
        self.db.flush()
        self.db.add(ChatRun(
            conversation_id=conversation.id, user_message_id=user_message.id,
            agent_message_id=answer.id, runtime_name="platform", execution_mode="sync",
            status="done", attempts=1,
        ))
        self.db.commit()

        client = self.client("alice")
        candidates_url = f"/api/decision-models/finetune/evaluation-candidates?domain_id={self.domain.id}"
        private_history = client.get(candidates_url)
        self.assertEqual(private_history.status_code, 200, private_history.text)
        self.assertEqual(private_history.json()["candidates"], [])
        consent = client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": conversation.id, "allowed": True,
        })
        self.assertEqual(consent.status_code, 200, consent.text)

        response = client.get(candidates_url)
        self.assertEqual(response.status_code, 200, response.text)
        candidates = response.json()["candidates"]
        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertIn("[EMAIL]", candidate["prompt"])
        self.assertNotIn("alice@example.com", candidate["prompt"])
        self.assertEqual(candidate["model_label_hint"], "workspace_action")
        self.assertNotIn("expected", candidate)
        client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": conversation.id, "allowed": False,
        })
        revoked = client.get(candidates_url)
        self.assertEqual(revoked.json()["candidates"], [])

    def test_other_users_and_admin_cannot_evaluate_the_batch(self):
        url = f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate"
        for user in ("bob", "root"):
            self.assertEqual(self.client(user).post(url, json={}).status_code, 404)

    def test_disabled_domain_is_rejected_before_queue(self):
        self.domain.finetune_enabled = False
        self.db.commit()
        response = self.client("alice").post(
            f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate", json={},
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.batch.evaluation_status, "none")

    def test_requeue_invalidates_old_metrics_until_new_report_finishes(self):
        self.batch.status = "evaluated"
        self.batch.acc = 95.0
        self.batch.ece = 0.01
        self.batch.agree = 90.0
        self.batch.evaluation_status = "completed"
        self.batch.evaluation_report_json = {"accuracy": 95.0, "ece": 0.01}
        self.batch.gate_verdict = "promote"
        self.db.commit()
        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            response = self.client("alice").post(
                f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate", json={},
            )
        self.assertEqual(response.status_code, 202, response.text)
        self.db.expire_all()
        row = self.db.query(FinetuneBatch).filter_by(id=self.batch.id).one()
        self.assertIsNone(row.acc)
        self.assertIsNone(row.ece)
        self.assertIsNone(row.agree)
        self.assertIsNone(row.evaluation_report_json)
        self.assertEqual(row.gate_verdict, "blocked")

    def test_worker_calculates_and_persists_metrics_without_prompts(self):
        from services import rsi_service
        from services.finetune_evaluation import EVALUATION_CASES
        from services.finetune_evaluation_executor import execute_evaluation_batch

        replay = rsi_service.create_golden_set(
            self.db, name="alice worker replay", kind="decision_eval", owner_id="alice",
            domain_id=self.domain.id,
            cases=[{"id": "r1", "prompt": "Classify: nice work", "expected": "positive",
                    "options": {"positive": "Positive", "negative": "Negative"}}],
        )
        rsi_service.freeze_golden_set(self.db, replay.id, actor="alice")

        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            self.assertEqual(self.client("alice").post(
                f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate",
                json={"evaluation_set_ids": [replay.id]},
            ).status_code, 202)

        def run_model(batch, adapter, cases=EVALUATION_CASES):
            results = {}
            for case in cases:
                winner = case["expected"] if adapter is not None else list(case["options"])[0]
                results[case["id"]] = {key: 0.99 if key == winner else
                                        0.01 / (len(case["options"]) - 1) for key in case["options"]}
            return results

        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"), \
             patch("services.finetune_evaluation._run_model", side_effect=run_model):
            self.assertTrue(execute_evaluation_batch(self.batch.id, session_factory=self.Session))

        self.db.expire_all()
        row = self.db.query(FinetuneBatch).filter_by(id=self.batch.id).one()
        report = row.evaluation_report_json
        self.assertEqual(row.evaluation_status, "completed", row.evaluation_error)
        self.assertEqual(row.status, "evaluated")
        self.assertEqual(report["sample_count"], len(EVALUATION_CASES) + 1)
        self.assertEqual(report["public_benchmark_sample_count"], 64)
        self.assertEqual(report["smoke_sample_count"], 12)
        self.assertEqual(report["public_benchmark_metrics"]["sample_count"], 64)
        self.assertEqual(report["public_benchmark_metrics"]["accuracy"], 100.0)
        self.assertEqual(report["replay_sample_count"], 1)
        self.assertEqual(report["evaluation_set_ids"], [replay.id])
        self.assertEqual(report["probability_source"], "model_generated_distribution")
        self.assertEqual(report["accuracy"], 100.0)
        self.assertEqual(report["baseline_agreement"], 48.0519)
        self.assertEqual(row.gate_verdict, "promote")
        self.assertNotIn("prompt", str(report))
        self.assertTrue(all("input_sha256" in case for case in report["cases"]))

    def test_endpoint_failure_is_terminal_blocked_and_does_not_keep_partial_metrics(self):
        from services.finetune_evaluation_executor import execute_evaluation_batch

        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            self.client("alice").post(
                f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate", json={},
            )
        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"), \
             patch("services.finetune_evaluation._run_model",
                   side_effect=RuntimeError("do not persist prompt or endpoint secret")):
            self.assertTrue(execute_evaluation_batch(self.batch.id, session_factory=self.Session))
        self.db.expire_all()
        row = self.db.query(FinetuneBatch).filter_by(id=self.batch.id).one()
        self.assertEqual(row.evaluation_status, "failed")
        self.assertEqual(row.gate_verdict, "blocked")
        self.assertIsNone(row.evaluation_report_json)
        self.assertIsNone(row.acc)
        self.assertNotIn("secret", row.evaluation_error.lower())
        self.assertNotIn("http", row.evaluation_error.lower())


if __name__ == "__main__":
    unittest.main()
