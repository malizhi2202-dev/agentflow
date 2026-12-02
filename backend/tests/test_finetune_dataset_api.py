"""Fine-tuning dataset snapshots are private, redacted, and immutable."""
import json
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from models.conversation import Conversation
from models.domain import Domain
from models.message import Message
from models.chat_run import ChatRun
from tests._auth_harness import AuthHarness


class FineTuneDatasetApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        self.domain = Domain(name="training domain", owner_id="alice", finetune_enabled=True)
        self.db.add(self.domain)
        self.db.flush()
        self.agent = Agent(owner_id="alice", name="domain agent", description="", runtime="custom",
                           model_provider="openai", model_name="test", api_key_encrypted="",
                           model_config_json={}, status="running", domain_id=self.domain.id)
        self.db.add(self.agent)
        self.db.flush()
        conversation = Conversation(owner_id="alice", agent_id=self.agent.id, channel_type="web")
        self.db.add(conversation)
        self.db.flush()
        user_message = Message(conversation_id=conversation.id, role="user",
                               content="请联系 training@example.com", status="done")
        agent_message = Message(conversation_id=conversation.id, role="agent",
                                content="好的，已记录", status="done",
                                decision_json={"intent": "direct_answer", "confidence": 0.9})
        self.db.add_all([user_message, agent_message])
        self.db.flush()
        self.db.add(ChatRun(conversation_id=conversation.id, user_message_id=user_message.id,
                            agent_message_id=agent_message.id, runtime_name="platform",
                            execution_mode="sync", status="done", attempts=1))
        self.db.commit()
        self.domain_id = self.domain.id
        self.conversation_id = conversation.id
        self.user_message_id = user_message.id

    def _create_batch(self, user="alice"):
        response = self.client(user).post("/api/decision-models/finetune/batches", json={
            "task_name": "api dataset", "domain_id": self.domain_id,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["batch"]["id"]

    def _grant_and_label(self, client):
        granted = client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": self.conversation_id, "allowed": True,
        })
        self.assertEqual(granted.status_code, 200, granted.text)
        labeled = client.post("/api/decision-models/finetune/training-labels", json={
            "domain_id": self.domain_id, "source_message_id": self.user_message_id,
            "intent_label": "direct_answer",
        })
        self.assertEqual(labeled.status_code, 200, labeled.text)
        return labeled.json()["training_label"]

    def test_owner_can_generate_and_read_redacted_dataset_and_list_omits_contents(self):
        batch_id = self._create_batch()
        client = self.client("alice")
        self._grant_and_label(client)
        created = client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        self.assertEqual(created.status_code, 200, created.text)
        payload = created.json()
        self.assertEqual(payload["dataset"]["data_sessions"], 1)
        self.assertEqual(payload["dataset"]["manifest"]["conversation_ids"], [1])
        self.assertEqual(payload["dataset"]["manifest"]["training_label_ids"], [1])
        self.assertIn("[EMAIL]", payload["dataset"]["jsonl"])
        self.assertNotIn("training@example.com", payload["dataset"]["jsonl"])
        record = json.loads(payload["dataset"]["jsonl"].splitlines()[0])
        self.assertEqual(json.loads(record["messages"][1]["content"]), {"intent": "direct_answer"})

        listed = client.get("/api/decision-models/finetune/batches").json()["batches"]
        self.assertNotIn("dataset_jsonl", listed[0])
        self.assertNotIn("source_manifest_json", listed[0])
        read = client.get(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        self.assertEqual(read.status_code, 200, read.text)
        self.assertEqual(read.json()["dataset"], payload["dataset"])

    def test_non_owner_and_admin_cannot_read_or_create_dataset(self):
        batch_id = self._create_batch()
        for user in ("bob", "root"):
            client = self.client(user)
            self.assertEqual(client.post(
                f"/api/decision-models/finetune/batches/{batch_id}/dataset").status_code, 404)
            self.assertEqual(client.get(
                f"/api/decision-models/finetune/batches/{batch_id}/dataset").status_code, 404)

    def test_dataset_requires_explicit_consent_and_owner_can_revoke(self):
        batch_id = self._create_batch()
        client = self.client("alice")
        denied = client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        self.assertEqual(denied.status_code, 400, denied.text)

        granted = client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": self.conversation_id, "allowed": True,
        })
        self.assertEqual(granted.status_code, 200, granted.text)
        label = client.post("/api/decision-models/finetune/training-labels", json={
            "domain_id": self.domain_id, "source_message_id": self.user_message_id,
            "intent_label": "direct_answer",
        })
        self.assertEqual(label.status_code, 200, label.text)
        snapshot = client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        self.assertEqual(snapshot.status_code, 200, snapshot.text)

        revoked = client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": self.conversation_id, "allowed": False,
        })
        self.assertEqual(revoked.status_code, 200, revoked.text)
        new_batch = self._create_batch()
        no_new_snapshot = client.post(f"/api/decision-models/finetune/batches/{new_batch}/dataset")
        self.assertEqual(no_new_snapshot.status_code, 400, no_new_snapshot.text)

    def test_non_owner_cannot_consent_to_another_users_source(self):
        response = self.client("bob").post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": self.conversation_id, "allowed": True,
        })
        self.assertEqual(response.status_code, 404, response.text)

    def test_training_label_requires_opted_in_source_and_only_supported_intents(self):
        client = self.client("alice")
        payload = {"domain_id": self.domain_id, "source_message_id": self.user_message_id,
                   "intent_label": "direct_answer"}
        self.assertEqual(client.post(
            "/api/decision-models/finetune/training-labels", json=payload).status_code, 404)
        self._grant_and_label(client)
        bob = self.client("bob").post("/api/decision-models/finetune/training-labels", json=payload)
        self.assertEqual(bob.status_code, 404)
        invalid = client.post("/api/decision-models/finetune/training-labels", json={
            **payload, "intent_label": "model_invented_this"})
        self.assertEqual(invalid.status_code, 400, invalid.text)
        with open(self.audit_file, encoding="utf-8") as audit_stream:
            entries = [json.loads(line) for line in audit_stream if line.strip()]
        self.assertTrue(any(
            entry.get("action") == "finetune.training_label.create"
            and f"source_message_id={self.user_message_id}" in entry.get("detail", "")
            and "label=direct_answer" in entry.get("detail", "")
            for entry in entries
        ))

    def test_relabel_invalidates_snapshot_and_rebuilds_with_latest_gold_label(self):
        client = self.client("alice")
        batch_id = self._create_batch()
        first_label = self._grant_and_label(client)
        first = client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset").json()["dataset"]
        corrected = client.post("/api/decision-models/finetune/training-labels", json={
            "domain_id": self.domain_id, "source_message_id": self.user_message_id,
            "intent_label": "workspace_action",
        })
        self.assertEqual(corrected.status_code, 200, corrected.text)
        refreshed = client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        second = refreshed.json()["dataset"]
        self.assertNotEqual(second["fingerprint"], first["fingerprint"])
        record = json.loads(second["jsonl"].splitlines()[0])
        self.assertEqual(json.loads(record["messages"][1]["content"]), {"intent": "workspace_action"})
        self.assertNotEqual(second["manifest"]["training_label_ids"], [first_label["id"]])

    def test_source_list_defaults_off_and_tracks_owner_grant(self):
        client = self.client("alice")
        listing = client.get(
            f"/api/decision-models/finetune/sources?domain_id={self.domain_id}")
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertEqual(len(listing.json()["conversations"]), 1)
        self.assertFalse(listing.json()["conversations"][0]["allowed"])
        self.assertEqual(listing.json()["conversations"][0]["sample_count"], 1)

        granted = client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": self.conversation_id, "allowed": True,
        })
        self.assertEqual(granted.status_code, 200, granted.text)
        refreshed = client.get(
            f"/api/decision-models/finetune/sources?domain_id={self.domain_id}")
        self.assertTrue(refreshed.json()["conversations"][0]["allowed"])

    def test_revoking_source_invalidates_existing_snapshot_export(self):
        client = self.client("alice")
        batch_id = self._create_batch()
        self._grant_and_label(client)
        self.assertEqual(client.post(
            f"/api/decision-models/finetune/batches/{batch_id}/dataset").status_code, 200)
        client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": self.conversation_id, "allowed": False,
        })
        exported = client.get(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        self.assertEqual(exported.status_code, 409, exported.text)

    def test_revocation_erases_snapshot_and_isolates_published_derived_model(self):
        from models.decision import DecisionModel, DecisionModelVersion, FinetuneBatch

        client = self.client("alice")
        batch_id = self._create_batch()
        self._grant_and_label(client)
        client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        model = DecisionModel(owner_id="alice", domain_id=self.domain_id, name="prod-model",
                              enabled=True, bindings=["route"])
        self.db.add(model)
        self.db.flush()
        version = DecisionModelVersion(
            decision_model_id=model.id, domain_id=self.domain_id, owner_id="alice",
            source_batch_id=batch_id, kind="finetuned", model_name="deployed-model",
            model_config_json={"name": "deployed-model"}, base_model="base",
            recipe_json={}, fingerprint="f" * 64, state="production",
        )
        self.db.add(version)
        self.db.commit()

        revoked = client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": self.conversation_id, "allowed": False,
        })
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.db.refresh(version); self.db.refresh(model)
        batch = self.db.query(FinetuneBatch).filter_by(id=batch_id).one()
        self.assertEqual(version.state, "revoked")
        self.assertFalse(model.enabled)
        self.assertEqual(batch.gate_verdict, "blocked")
        self.assertIsNone(batch.dataset_jsonl)

    def test_revocation_removes_training_input_and_adapter_files(self):
        from models.decision import FinetuneBatch

        client = self.client("alice")
        batch_id = self._create_batch()
        self._grant_and_label(client)
        client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        with tempfile.TemporaryDirectory() as temporary:
            owner_dir = Path(temporary) / hashlib.sha256(b"alice").hexdigest()[:24]
            job = owner_dir / f"batch-{batch_id}-attempt-1-deadbeef"
            adapter = job / "adapter"
            adapter.mkdir(parents=True)
            (job / "train.jsonl").write_text("private training sample")
            (adapter / "adapter_model.safetensors").write_bytes(b"model weights")
            batch = self.db.query(FinetuneBatch).filter_by(id=batch_id).one()
            batch.training_artifact_dir = str(adapter)
            batch.status = "trained"
            self.db.commit()

            with patch.dict(os.environ, {"AGENTFLOW_FINETUNE_ROOT": temporary}):
                revoked = client.post("/api/decision-models/finetune/consents", json={
                    "source_type": "conversation", "source_id": self.conversation_id,
                    "allowed": False,
                })

            self.assertEqual(revoked.status_code, 200, revoked.text)
            self.assertFalse(job.exists())
            self.db.refresh(batch)
            self.assertIsNone(batch.training_artifact_dir)

    def test_revocation_cleanup_failure_is_durable_and_worker_retries(self):
        from models.decision import FinetuneBatch
        from models.finetune_artifact_cleanup import FinetuneArtifactCleanup
        from services.finetune_artifact_cleanup import process_pending_cleanup

        client = self.client("alice")
        batch_id = self._create_batch()
        self._grant_and_label(client)
        client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset")
        with tempfile.TemporaryDirectory() as temporary:
            owner_dir = Path(temporary) / hashlib.sha256(b"alice").hexdigest()[:24]
            job = owner_dir / f"batch-{batch_id}-attempt-1-deadbeef"
            (job / "adapter").mkdir(parents=True)
            (job / "train.jsonl").write_text("private training sample")
            batch = self.db.query(FinetuneBatch).filter_by(id=batch_id).one()
            batch.training_artifact_dir = str(job / "adapter")
            batch.status = "trained"
            self.db.commit()

            with patch.dict(os.environ, {"AGENTFLOW_FINETUNE_ROOT": temporary}), \
                    patch("services.finetune_artifact_cleanup.shutil.rmtree",
                          side_effect=PermissionError("temporary file lock")):
                revoked = client.post("/api/decision-models/finetune/consents", json={
                    "source_type": "conversation", "source_id": self.conversation_id,
                    "allowed": False,
                })
            self.assertEqual(revoked.status_code, 200, revoked.text)
            cleanup = self.db.query(FinetuneArtifactCleanup).filter_by(batch_id=batch_id).one()
            self.assertEqual(cleanup.status, "pending")
            self.assertEqual(cleanup.attempts, 1)
            self.assertIn("temporary file lock", cleanup.last_error)
            self.assertTrue(job.exists())

            with patch.dict(os.environ, {"AGENTFLOW_FINETUNE_ROOT": temporary}):
                self.assertEqual(process_pending_cleanup(self.db), 1)
            self.assertFalse(job.exists())
            self.assertIsNone(self.db.query(FinetuneArtifactCleanup).filter_by(
                batch_id=batch_id,
            ).first())
    def test_existing_snapshot_is_immutable_after_source_messages_change(self):
        batch_id = self._create_batch()
        client = self.client("alice")
        self._grant_and_label(client)
        first = client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset").json()["dataset"]
        messages = self.db.query(Message).order_by(Message.id.asc()).all()
        messages[0].content = "replacement@example.com"
        self.db.commit()
        second = client.post(f"/api/decision-models/finetune/batches/{batch_id}/dataset").json()["dataset"]
        self.assertEqual(second["fingerprint"], first["fingerprint"])
        self.assertEqual(second["jsonl"], first["jsonl"])
