"""Domain scoped, redacted data source selection for fine-tuning."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.agent import Agent
from models.agent_memory import AgentMemory
from models.conversation import Conversation
from models.decision import FinetuneBatch
from models.finetune_source_consent import FinetuneSourceConsent
from models.finetune_training_label import FinetuneTrainingLabel
from models.domain import Domain
from models.message import Message
from tests._auth_harness import AuthHarness


class FineTuneDatasetTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        self.domain = Domain(name="alice-domain", owner_id="alice", finetune_enabled=True)
        other_domain = Domain(name="bob-domain", owner_id="bob", finetune_enabled=True)
        self.db.add_all((self.domain, other_domain))
        self.db.flush()
        self.agent = Agent(owner_id="alice", name="Alice Agent", description="", runtime="custom",
                           model_provider="openai", model_name="test", api_key_encrypted="",
                           model_config_json={}, status="running", domain_id=self.domain.id)
        self.other_agent = Agent(owner_id="bob", name="Bob Agent", description="", runtime="custom",
                                 model_provider="openai", model_name="test", api_key_encrypted="",
                                 model_config_json={}, status="running", domain_id=other_domain.id,
                                 visibility="public")
        self.db.add_all((self.agent, self.other_agent))
        self.db.flush()
        self.batch = FinetuneBatch(owner_id="alice", domain_id=self.domain.id,
                                   task_name="domain dataset", base_model="base")
        self.db.add(self.batch)
        self.db.flush()

    def _conversation(self, owner, agent, channel="web", title="Sample"):
        row = Conversation(owner_id=owner, agent_id=agent.id, channel_type=channel, title=title)
        self.db.add(row)
        self.db.flush()
        return row

    def _message(self, conversation, role, content, status="done"):
        row = Message(conversation_id=conversation.id, role=role, content=content, status=status)
        self.db.add(row)
        self.db.flush()
        return row

    def test_redacts_pii_before_deterministic_snapshot_and_tracks_only_eligible_sources(self):
        from services.finetune_dataset import build_dataset_snapshot, redact_pii

        self.assertEqual(
            redact_pii("联系 me@example.com，电话 13812345678，身份证 11010519491231002X，密钥 sk-abcdefghijklmnopqrstuvwxyz"),
            "联系 [EMAIL]，电话 [PHONE]，身份证 [CN_ID]，密钥 [SECRET]",
        )
        self.assertEqual(redact_pii('{"api_key":"secret-value-123"}'), '{"api_key":"[SECRET]"}')
        own = self._conversation("alice", self.agent)
        user = self._message(own, "user", "整理客户 me@example.com 的说明，电话 13812345678")
        answer = self._message(own, "agent", "收到，联系地址为 me@example.com")
        internal = self._conversation("alice", self.agent, "scene", "internal scene")
        self._message(internal, "user", "never train this")
        self._message(internal, "agent", "internal answer")
        other_user = self._conversation("bob", self.agent, "web", "shared agent, private caller")
        self._message(other_user, "user", "bob-private@example.com")
        self._message(other_user, "agent", "private answer")
        other_domain = self._conversation("bob", self.other_agent, "web", "public agent, other domain")
        self._message(other_domain, "user", "other-domain prompt")
        self._message(other_domain, "agent", "other-domain answer")
        memory = AgentMemory(agent_id=self.agent.id, owner_id="alice", domain_id=self.domain.id,
                             channel="web", key="release_contact", value='{"contact":"me@example.com"}',
                             memory_type="fact")
        self.db.add_all([
            memory,
            AgentMemory(agent_id=self.other_agent.id, owner_id="bob", domain_id=self.other_agent.domain_id,
                        channel="web", key="private", value="other domain memory", memory_type="fact"),
        ])
        self.db.flush()
        self.db.add_all([
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="conversation", source_id=own.id, allowed=True),
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="memory", source_id=memory.id, allowed=True),
            FinetuneTrainingLabel(owner_id="alice", domain_id=self.domain.id,
                                  source_message_id=user.id, intent_label="direct_answer"),
        ])
        self.db.commit()

        snapshot = build_dataset_snapshot(self.db, self.domain.id, "alice")
        records = [json.loads(line) for line in snapshot["jsonl"].splitlines()]
        self.assertEqual(snapshot["data_sessions"], 1)
        self.assertEqual(snapshot["data_memories"], 1)
        self.assertEqual(snapshot["manifest"]["conversation_ids"], [own.id])
        self.assertEqual(snapshot["manifest"]["message_ids"], [user.id])
        self.assertEqual(snapshot["manifest"]["memory_ids"], [memory.id])
        self.assertEqual(len(snapshot["manifest"]["training_label_ids"]), 1)
        self.assertEqual(len(records), 1)
        self.assertEqual(json.loads(records[0]["messages"][1]["content"]),
                         {"intent": "direct_answer"})
        serialized = snapshot["jsonl"]
        self.assertIn("[EMAIL]", serialized)
        self.assertIn("[PHONE]", serialized)
        self.assertIn("release_contact", serialized)
        for secret in ("me@example.com", "13812345678", "bob-private@example.com",
                       "never train this", "other-domain memory"):
            self.assertNotIn(secret, serialized)
        repeated = build_dataset_snapshot(self.db, self.domain.id, "alice")
        self.assertEqual(snapshot["fingerprint"], repeated["fingerprint"])
        self.assertEqual(len(snapshot["fingerprint"]), 64)

    def test_sources_without_current_owner_consent_are_excluded_and_revoke_is_immediate(self):
        from services.finetune_dataset import build_dataset_snapshot

        conversation = self._conversation("alice", self.agent)
        user = self._message(conversation, "user", "must remain private")
        self._message(conversation, "agent", "private answer")
        memory = AgentMemory(agent_id=self.agent.id, owner_id="alice", domain_id=self.domain.id,
                             channel="web", key="private", value="private memory",
                             memory_type="fact")
        self.db.add(memory)
        self.db.flush()
        permitted = self._conversation("alice", self.agent, title="permitted")
        permitted_user = self._message(permitted, "user", "authorized prompt")
        self._message(permitted, "agent", "authorized answer")
        self.db.commit()

        empty = build_dataset_snapshot(self.db, self.domain.id, "alice")
        self.assertEqual(empty["data_sessions"], 0)
        self.assertEqual(empty["data_memories"], 0)
        self.db.add_all([
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="conversation", source_id=conversation.id, allowed=True),
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="memory", source_id=memory.id, allowed=True),
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="conversation", source_id=permitted.id, allowed=True),
            FinetuneTrainingLabel(owner_id="alice", domain_id=self.domain.id,
                                  source_message_id=user.id, intent_label="workspace_action"),
            FinetuneTrainingLabel(owner_id="alice", domain_id=self.domain.id,
                                  source_message_id=permitted_user.id, intent_label="direct_answer"),
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="conversation", source_id=conversation.id, allowed=False),
        ])
        self.db.commit()
        revoked = build_dataset_snapshot(self.db, self.domain.id, "alice")
        self.assertEqual(revoked["data_sessions"], 1)
        self.assertEqual(revoked["data_memories"], 1)
        self.assertNotIn("must remain private", revoked["jsonl"])
        self.assertNotIn(conversation.id, revoked["manifest"]["conversation_ids"])
        self.assertIn("private memory", revoked["jsonl"])

    def test_rejects_non_owner_even_for_enabled_domain(self):
        from services.finetune_dataset import DatasetAccessDenied, build_dataset_snapshot
        with self.assertRaises(DatasetAccessDenied):
            build_dataset_snapshot(self.db, self.domain.id, "bob")

    def test_snapshot_fields_are_not_in_ordinary_batch_dict(self):
        self.batch.dataset_jsonl = '{"messages": []}'
        self.batch.source_manifest_json = {"conversation_ids": [23]}
        self.db.commit()
        self.assertNotIn("dataset_jsonl", self.batch.to_dict())
        self.assertNotIn("source_manifest_json", self.batch.to_dict())
