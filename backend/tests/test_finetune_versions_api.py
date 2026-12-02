"""MySQL API tests for decision-model version registration and promotion."""
import os
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.decision import DecisionModel
from tests._auth_harness import AuthHarness


class FineTuneVersionsApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        from models.decision import FinetuneBatch
        from models.domain import Domain
        from models.agent import Agent
        from models.conversation import Conversation
        from models.message import Message
        from models.finetune_source_consent import FinetuneSourceConsent
        from models.finetune_training_label import FinetuneTrainingLabel
        self.domain = Domain(name="version domain", owner_id="alice", finetune_enabled=True)
        self.db.add(self.domain)
        self.db.flush()
        agent = Agent(owner_id="alice", name="version source", description="", runtime="custom",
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
        label = FinetuneTrainingLabel(owner_id="alice", domain_id=self.domain.id,
                                      source_message_id=source_message.id,
                                      intent_label="direct_answer")
        self.db.add_all([
            label,
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="conversation", source_id=conversation.id,
                                  allowed=True),
        ])
        self.db.flush()
        self.model = DecisionModel(
            owner_id="alice", domain_id=self.domain.id, name="base-model", track="local",
            base_url="http://127.0.0.1:9000/v1", health="healthy", bindings=["route"],
        )
        self.db.add(self.model)
        self.db.flush()
        self._finetune_tmp = tempfile.TemporaryDirectory(prefix="af-version-artifact-")
        self.addCleanup(self._finetune_tmp.cleanup)
        self._finetune_env = patch.dict(os.environ, {
            "AGENTFLOW_FINETUNE_ROOT": self._finetune_tmp.name,
        })
        self._finetune_env.start()
        self.addCleanup(self._finetune_env.stop)
        owner_dir = hashlib.sha256(b"alice").hexdigest()[:24]
        artifact = Path(self._finetune_tmp.name) / owner_dir / "batch-1-attempt-1-deadbeef" / "adapter"
        artifact.mkdir(parents=True)
        (artifact / "adapter_config.json").write_text("{}", encoding="utf-8")
        (artifact / "adapter_model.safetensors").write_bytes(b"weights")
        self.batch = FinetuneBatch(
            owner_id="alice", domain_id=self.domain.id, task_name="candidate",
            base_model="Qwen/Qwen3.5-2B", status="evaluated", hw_ok=True,
            training_artifact_dir=str(artifact), fingerprint="a" * 64,
            dataset_jsonl='{"messages": []}\n', source_manifest_json={
                "version": 2, "sample_count": 1, "conversation_ids": [conversation.id],
                "message_ids": [source_message.id], "memory_ids": [],
                "training_label_ids": [label.id],
            },
            evaluation_status="completed", evaluation_report_json={
                "accuracy": 91.0, "ece": 0.02, "agreement": 88.0,
            }, acc=91.0, ece=0.02, agree=88.0, gate_verdict="promote",
        )
        self.db.add(self.batch)
        self.db.commit()
        self.db.refresh(self.model)
        self.db.refresh(self.batch)

    def test_register_promote_and_rollback_restore_routed_model(self):
        client = self.client("alice")
        prefix = f"/api/decision-models/{self.model.id}/versions"
        with patch("services.finetune_versions._probe_served_model", return_value=True):
            created = client.post(prefix, json={
                "batch_id": self.batch.id, "served_model_name": "candidate-v1",
            })
        self.assertEqual(created.status_code, 201, created.text)
        candidate = created.json()["version"]
        self.assertEqual(candidate["state"], "candidate")
        self.assertEqual(candidate["fingerprint"], "a" * 64)

        with patch("services.finetune_versions._probe_version", return_value=True):
            promoted = client.post(f"{prefix}/{candidate['id']}/promote", json={})
        self.assertEqual(promoted.status_code, 200, promoted.text)
        self.db.refresh(self.model)
        self.assertEqual(self.model.name, "candidate-v1")
        self.assertEqual(promoted.json()["version"]["state"], "production")
        from services.decision_inference import _eligible_model
        self.assertEqual(_eligible_model(self.db, "alice", self.domain.id).name, "candidate-v1")
        self.assertNotIn("model_config_json", promoted.json()["version"])

        versions = client.get(prefix)
        self.assertEqual(versions.status_code, 200, versions.text)
        baseline = next(row for row in versions.json()["versions"] if row["kind"] == "baseline")
        with patch("services.finetune_versions._probe_version", return_value=True):
            rolled_back = client.post(f"{prefix}/{baseline['id']}/rollback", json={})
        self.assertEqual(rolled_back.status_code, 200, rolled_back.text)
        self.db.refresh(self.model)
        self.assertEqual(self.model.name, "base-model")
        self.assertEqual(rolled_back.json()["version"]["state"], "production")
        self.assertEqual(_eligible_model(self.db, "alice", self.domain.id).name, "base-model")

    def test_rejects_batch_that_does_not_pass_server_gate(self):
        self.batch.gate_verdict = "blocked"
        self.db.commit()
        response = self.client("alice").post(
            f"/api/decision-models/{self.model.id}/versions",
            json={"batch_id": self.batch.id, "served_model_name": "candidate-v1"},
        )
        self.assertEqual(response.status_code, 409, response.text)

    def test_version_is_hidden_from_other_user(self):
        response = self.client("bob").get(f"/api/decision-models/{self.model.id}/versions")
        self.assertEqual(response.status_code, 404, response.text)

    def test_requeued_evaluation_invalidates_candidate_promotion(self):
        prefix = f"/api/decision-models/{self.model.id}/versions"
        client = self.client("alice")
        with patch("services.finetune_versions._probe_served_model", return_value=True):
            created = client.post(prefix, json={
                "batch_id": self.batch.id, "served_model_name": "candidate-v1",
            })
        self.assertEqual(created.status_code, 201, created.text)
        version_id = created.json()["version"]["id"]
        with patch("services.finetune_evaluation.llamafactory_cli_path", return_value="/bin/true"):
            queued = client.post(
                f"/api/decision-models/finetune/batches/{self.batch.id}/evaluate", json={},
            )
        self.assertEqual(queued.status_code, 202, queued.text)
        with patch("services.finetune_versions._probe_version", return_value=True):
            promoted = client.post(f"{prefix}/{version_id}/promote", json={})
        self.assertEqual(promoted.status_code, 409, promoted.text)
        self.db.refresh(self.model)
        self.db.refresh(self.batch)
        self.assertEqual(self.model.name, "base-model")
        self.assertEqual(self.batch.gate_verdict, "blocked")

    def test_unhealthy_candidate_endpoint_is_not_registered(self):
        with patch("services.finetune_versions._probe_served_model", return_value=False):
            response = self.client("alice").post(
                f"/api/decision-models/{self.model.id}/versions",
                json={"batch_id": self.batch.id, "served_model_name": "missing-model"},
            )
        self.assertEqual(response.status_code, 409, response.text)
        from models.decision import DecisionModelVersion
        self.assertEqual(self.db.query(DecisionModelVersion).count(), 0)

    def test_rejects_model_that_router_does_not_currently_select(self):
        shadow = DecisionModel(
            owner_id="alice", domain_id=self.domain.id, name="shadow-route", track="cloud",
            base_url="http://127.0.0.1:9001/v1", health="healthy", bindings=["route"],
        )
        self.db.add(shadow)
        self.db.commit()
        with patch("services.finetune_versions._probe_served_model", return_value=True):
            response = self.client("alice").post(
                f"/api/decision-models/{shadow.id}/versions",
                json={"batch_id": self.batch.id, "served_model_name": "candidate-v1"},
            )
        self.assertEqual(response.status_code, 409, response.text)

    def test_client_cannot_supply_metrics_or_endpoint(self):
        response = self.client("alice").post(
            f"/api/decision-models/{self.model.id}/versions",
            json={"batch_id": self.batch.id, "served_model_name": "candidate-v1",
                  "metrics": {"accuracy": 100}, "base_url": "http://attacker.invalid"},
        )
        self.assertEqual(response.status_code, 409, response.text)


if __name__ == "__main__":
    unittest.main()
