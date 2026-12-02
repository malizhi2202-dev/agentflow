"""群主和 Agent 拥有者不能通过旧私聊训练出口读取群成员内容。"""
import unittest

from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.domain import Domain
from models.finetune_source_consent import FinetuneSourceConsent
from models.finetune_training_label import FinetuneTrainingLabel
from models.message import Message
from services.finetune_dataset import (
    SourceNotOwned, build_dataset_snapshot, list_training_sources,
    set_source_consent, snapshot_sources_currently_allowed,
)
from services.finetune_history import list_candidates, save_training_label
from tests._auth_harness import AuthHarness


class GroupFinetuneIsolationTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        self.domain = Domain(name="训练域", owner_id="alice", finetune_enabled=True)
        self.db.add(self.domain)
        self.db.flush()
        self.agent = Agent(name="Alice Agent", owner_id="alice", domain_id=self.domain.id,
                           runtime="custom", model_provider="openai", model_name="test",
                           api_key_encrypted="", model_config_json={}, status="running")
        self.db.add(self.agent)
        self.db.flush()
        self.direct, self.direct_message, self.direct_label = self._turn("direct", "alice", "PRIVATE_ALLOWED")
        self.group, self.group_message, self.group_label = self._turn("group", "bob", "BOB_GROUP_SECRET")
        self.db.commit()

    def _turn(self, kind, sender, content):
        conversation = Conversation(owner_id="alice", agent_id=self.agent.id,
                                    kind=kind, channel_type="web", title=content)
        self.db.add(conversation)
        self.db.flush()
        source = Message(conversation_id=conversation.id, role="user", sender_user_id=sender,
                         content=content, status="done")
        reply = Message(conversation_id=conversation.id, role="agent", agent_id=self.agent.id,
                        content="处理完成", status="done",
                        decision_json={"intent": "direct_answer", "confidence": 0.9})
        self.db.add_all([source, reply])
        self.db.flush()
        self.db.add(ChatRun(conversation_id=conversation.id, user_message_id=source.id,
                            agent_message_id=reply.id, runtime_name="platform", status="done"))
        # 模拟历史或异常的授权/标注：读出口也必须按当前会话类型过滤。
        self.db.add(FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                         source_type="conversation", source_id=conversation.id,
                                         allowed=True))
        label = FinetuneTrainingLabel(owner_id="alice", domain_id=self.domain.id,
                                      source_message_id=source.id, intent_label="direct_answer")
        self.db.add(label)
        self.db.flush()
        return conversation, source, label

    def test_source_listing_excludes_group_owned_by_same_user(self):
        result = list_training_sources(self.db, "alice", self.domain.id)
        self.assertEqual([row["source_id"] for row in result["conversations"]], [self.direct.id])

    def test_group_owner_cannot_grant_private_training_consent(self):
        before = self.db.query(FinetuneSourceConsent).count()
        with self.assertRaises(SourceNotOwned):
            set_source_consent(self.db, "alice", "conversation", self.group.id, True)
        self.assertEqual(self.db.query(FinetuneSourceConsent).count(), before)
        consent = set_source_consent(self.db, "alice", "conversation", self.direct.id, True)
        self.assertTrue(consent.allowed)

    def test_history_candidates_ignore_stale_group_consent(self):
        result = list_candidates(self.db, owner_id="alice", domain_id=self.domain.id)
        self.assertEqual([row["source_message_id"] for row in result["candidates"]],
                         [self.direct_message.id])
        self.assertNotIn("BOB_GROUP_SECRET", str(result))

    def test_group_message_cannot_be_labelled_by_group_owner(self):
        before = self.db.query(FinetuneTrainingLabel).count()
        with self.assertRaises(LookupError):
            save_training_label(self.db, owner_id="alice", domain_id=self.domain.id,
                                source_message_id=self.group_message.id, intent_label="workspace_action")
        self.assertEqual(self.db.query(FinetuneTrainingLabel).count(), before)

    def test_snapshot_ignores_stale_group_consent_and_labels(self):
        snapshot = build_dataset_snapshot(self.db, self.domain.id, "alice")
        self.assertEqual(snapshot["manifest"]["conversation_ids"], [self.direct.id])
        self.assertEqual(snapshot["manifest"]["message_ids"], [self.direct_message.id])
        self.assertIn("PRIVATE_ALLOWED", snapshot["jsonl"])
        self.assertNotIn("BOB_GROUP_SECRET", snapshot["jsonl"])

    def test_saved_snapshot_reauthorization_rejects_group_sources(self):
        def manifest(conversation, source, label):
            return {"sample_count": 1, "conversation_ids": [conversation.id],
                    "message_ids": [source.id], "training_label_ids": [label.id], "memory_ids": []}
        self.assertTrue(snapshot_sources_currently_allowed(
            self.db, "alice", self.domain.id, manifest(self.direct, self.direct_message, self.direct_label)))
        self.assertFalse(snapshot_sources_currently_allowed(
            self.db, "alice", self.domain.id, manifest(self.group, self.group_message, self.group_label)))

    def test_authenticated_private_training_api_does_not_expose_group(self):
        client = self.client("alice")
        candidates = client.get("/api/decision-models/finetune/evaluation-candidates",
                                params={"domain_id": self.domain.id})
        self.assertEqual(candidates.status_code, 200, candidates.text)
        self.assertNotIn("BOB_GROUP_SECRET", candidates.text)
        consent = client.post("/api/decision-models/finetune/consents", json={
            "source_type": "conversation", "source_id": self.group.id, "allowed": True})
        self.assertEqual(consent.status_code, 404, consent.text)
        label = client.post("/api/decision-models/finetune/training-labels", json={
            "domain_id": self.domain.id, "source_message_id": self.group_message.id,
            "intent_label": "workspace_action"})
        self.assertEqual(label.status_code, 404, label.text)


if __name__ == "__main__":
    unittest.main()
