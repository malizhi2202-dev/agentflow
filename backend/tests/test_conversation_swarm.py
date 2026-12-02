"""Durable admission for explicitly requested chat swarms."""
import unittest
import threading
import datetime
import os
from unittest.mock import Mock, patch

os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.message import Message
from models.conversation_swarm import ConversationSwarm, ConversationSwarmMember
from tests._chat_database import ChatDatabaseHarness
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class ConversationSwarmAdmissionTests(ChatDatabaseHarness, unittest.TestCase):
    def setUp(self):
        super().setUp()
        current_user = patch("auth.get_user", return_value={
            "id": "admin", "role": "admin", "active": True,
        })
        current_user.start()
        self.addCleanup(current_user.stop)
        self.other = Agent(
            id=16, owner_id="admin", name="第二个Agent", runtime="custom",
            model_provider="openai", model_name="test", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
        )
        self.db.add(self.other)
        self.conversation = Conversation(
            agent_id=self.agent.id, owner_id="admin", workspace_id=1,
            channel_type="web", title="讨论",
        )
        self.db.add(self.conversation)
        self.db.flush()
        self.prior = Message(
            conversation_id=self.conversation.id, agent_id=self.agent.id,
            role="agent", content="此前结论：优先 MySQL", status="done",
        )
        self.input = Message(
            conversation_id=self.conversation.id, role="user",
            content="比较两种方案", status="done",
        )
        self.db.add_all([self.prior, self.input])
        self.db.commit()

    def test_admission_freezes_shared_context_and_is_idempotent(self):
        from services.conversation_swarm import admit_conversation_swarm

        swarm = admit_conversation_swarm(
            self.db, conversation=self.conversation, source_message=self.input,
            owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
            participant_ids=[self.agent.id, self.other.id], coordinator_agent_id=self.agent.id,
        )
        self.assertEqual(swarm.status, "queued")
        self.assertEqual(swarm.snapshot_json["context_cutoff_message_id"], self.input.id)
        self.assertEqual(swarm.snapshot_json["context_messages"][-1]["content"], "比较两种方案")
        self.assertEqual(self.db.query(ConversationSwarmMember).filter_by(swarm_id=swarm.id).count(), 2)
        repeated = admit_conversation_swarm(
            self.db, conversation=self.conversation, source_message=self.input,
            owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
            participant_ids=[self.agent.id, self.other.id], coordinator_agent_id=self.agent.id,
        )
        self.assertEqual(repeated.id, swarm.id)
        self.assertEqual(self.db.query(ConversationSwarm).count(), 1)

    def test_admission_rejects_inaccessible_member_and_duplicate_source_conflict(self):
        from services.conversation_swarm import SwarmAdmissionError, admit_conversation_swarm

        with self.assertRaises(SwarmAdmissionError):
            admit_conversation_swarm(
                self.db, conversation=self.conversation, source_message=self.input,
                owner_id="other-user", actor={"id": "other-user", "role": "member", "workspace_id": 1},
                participant_ids=[self.agent.id, self.other.id], coordinator_agent_id=self.agent.id,
            )
        admitted = admit_conversation_swarm(
            self.db, conversation=self.conversation, source_message=self.input,
            owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
            participant_ids=[self.agent.id, self.other.id], coordinator_agent_id=self.agent.id,
        )
        with self.assertRaises(SwarmAdmissionError):
            admit_conversation_swarm(
                self.db, conversation=self.conversation, source_message=self.input,
                owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
                participant_ids=[self.agent.id], coordinator_agent_id=self.agent.id,
            )
        self.assertEqual(admitted.status, "queued")

    def test_member_results_are_persisted_and_completed_members_are_not_recalled(self):
        from services.conversation_swarm import admit_conversation_swarm, execute_swarm_members

        swarm = admit_conversation_swarm(
            self.db, conversation=self.conversation, source_message=self.input,
            owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
            participant_ids=[self.agent.id, self.other.id], coordinator_agent_id=self.agent.id,
        )
        calls = []

        def invoke(agent, shared_context, member_db=None):
            calls.append((agent.id, shared_context[-1]["content"]))
            return f"分析来自 {agent.name}", {"prompt_tokens": 11, "completion_tokens": 7, "cli": agent.runtime}

        first = execute_swarm_members(
            self.db, swarm_id=swarm.id, owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
            invoke=invoke,
        )
        self.assertEqual(len(first), 2)
        self.assertEqual(len(calls), 2)
        self.db.refresh(swarm)
        first_deadline = swarm.deadline_at
        self.assertIsNotNone(first_deadline)
        second = execute_swarm_members(
            self.db, swarm_id=swarm.id, owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
            invoke=invoke,
        )
        self.assertEqual(len(second), 2)
        self.assertEqual(len(calls), 2)
        self.db.refresh(swarm)
        self.assertEqual(swarm.deadline_at, first_deadline)
        members = self.db.query(ConversationSwarmMember).filter_by(swarm_id=swarm.id).all()
        self.assertEqual({row.status for row in members}, {"done"})
        self.assertEqual({row.usage_input_tokens for row in members}, {11})

    def test_recovery_does_not_reuse_completed_output_after_member_is_archived(self):
        from services.conversation_swarm import admit_conversation_swarm, execute_swarm_members

        actor = {"id": "admin", "role": "admin", "workspace_id": 1}
        swarm = admit_conversation_swarm(
            self.db, conversation=self.conversation, source_message=self.input,
            owner_id="admin", actor=actor,
            participant_ids=[self.agent.id, self.other.id], coordinator_agent_id=self.agent.id,
        )
        first = execute_swarm_members(
            self.db, swarm_id=swarm.id, owner_id="admin", actor=actor,
            invoke=lambda agent, _context, _db: (f"private result {agent.id}", {}),
        )
        self.assertEqual({row["status"] for row in first}, {"done"})
        self.other.status = "archived"
        self.db.commit()

        resumed = execute_swarm_members(
            self.db, swarm_id=swarm.id, owner_id="admin", actor=actor,
            invoke=lambda *_: self.fail("recovery must not call a completed member again"),
        )
        revoked = next(row for row in resumed if row["agent_id"] == self.other.id)
        self.assertEqual(revoked["status"], "failed")
        self.assertIsNone(revoked["output"])
        self.db.expire_all()
        persisted = self.db.query(ConversationSwarmMember).filter_by(
            swarm_id=swarm.id, agent_id=self.other.id,
        ).one()
        self.assertEqual(persisted.status, "failed")
        self.assertIsNone(persisted.output_text)

    def test_publication_lock_serializes_member_revocation_with_reply_commit(self):
        from concurrent.futures import ThreadPoolExecutor
        from sqlalchemy.orm import sessionmaker
        from services.conversation_swarm import (
            SwarmContextRevoked, lock_swarm_members_for_publication,
        )

        member_ids = [self.agent.id, self.other.id]
        lock_swarm_members_for_publication(
            self.db, owner_id="admin", workspace_id=1, completed_agent_ids=member_ids,
        )
        started = threading.Event()
        finished = threading.Event()

        def archive_member():
            session = sessionmaker(bind=self.engine)()
            try:
                started.set()
                session.get(Agent, self.other.id).status = "archived"
                session.commit()
                finished.set()
            finally:
                session.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(archive_member)
            self.assertTrue(started.wait(2))
            self.assertFalse(finished.wait(.2), "revocation must wait for the reply transaction")
            self.db.commit()
            future.result(timeout=5)
        self.db.expire_all()
        self.assertEqual(self.db.get(Agent, self.other.id).status, "archived")
        with self.assertRaises(SwarmContextRevoked):
            lock_swarm_members_for_publication(
                self.db, owner_id="admin", workspace_id=1,
                completed_agent_ids=member_ids,
            )
        self.db.rollback()

    def test_publication_lock_reads_current_status_despite_cached_agent_object(self):
        from sqlalchemy.orm import sessionmaker
        from services.conversation_swarm import (
            SwarmContextRevoked, lock_swarm_members_for_publication,
        )

        cached = self.db.get(Agent, self.other.id)
        self.assertEqual(cached.status, "running")
        other_db = sessionmaker(bind=self.engine)()
        try:
            other_db.get(Agent, self.other.id).status = "archived"
            other_db.commit()
        finally:
            other_db.close()
        self.assertEqual(cached.status, "running")
        with self.assertRaises(SwarmContextRevoked):
            lock_swarm_members_for_publication(
                self.db, owner_id="admin", workspace_id=1,
                completed_agent_ids=[self.agent.id, self.other.id],
            )
        self.db.rollback()

    def test_distinct_swarm_members_are_invoked_concurrently(self):
        from services.conversation_swarm import admit_conversation_swarm, execute_swarm_members

        swarm = admit_conversation_swarm(
            self.db, conversation=self.conversation, source_message=self.input,
            owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
            participant_ids=[self.agent.id, self.other.id], coordinator_agent_id=self.agent.id,
        )
        rendezvous = threading.Barrier(2)

        def invoke(agent, shared_context, member_db=None):
            rendezvous.wait(timeout=2)
            return f"并行结果 {agent.id}", {"prompt_tokens": 1, "completion_tokens": 1}

        results = execute_swarm_members(
            self.db, swarm_id=swarm.id, owner_id="admin",
            actor={"id": "admin", "role": "admin", "workspace_id": 1}, invoke=invoke,
        )
        self.assertEqual({row["status"] for row in results}, {"done"})

    def test_reclaimed_parent_lease_fences_old_worker(self):
        from services.conversation_swarm import (
            SwarmAdmissionError, admit_conversation_swarm, claim_swarm_lease,
            execute_swarm_members,
        )

        swarm = admit_conversation_swarm(
            self.db, conversation=self.conversation, source_message=self.input,
            owner_id="admin", actor={"id": "admin", "role": "admin", "workspace_id": 1},
            participant_ids=[self.agent.id, self.other.id], coordinator_agent_id=self.agent.id,
        )
        first_fence = claim_swarm_lease(
            self.db, source_message_id=self.input.id, lease_owner="old-worker",
            lease_expires_at=utcnow() + datetime.timedelta(seconds=1),
        )
        second_fence = claim_swarm_lease(
            self.db, source_message_id=self.input.id, lease_owner="new-worker",
            lease_expires_at=utcnow() + datetime.timedelta(seconds=30),
        )
        self.db.commit()
        self.assertGreater(second_fence, first_fence)
        invoke = Mock(return_value=("should not run", {}))
        with self.assertRaises(SwarmAdmissionError):
            execute_swarm_members(
                self.db, swarm_id=swarm.id, owner_id="admin",
                actor={"id": "admin", "role": "admin", "workspace_id": 1},
                invoke=invoke, fencing_token=first_fence,
            )
        invoke.assert_not_called()


class ConversationSwarmChatFlowTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        self.agents = [Agent(
            owner_id="alice", name=f"讨论 Agent {index}", runtime="custom",
            model_provider="openai", model_name="test", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
        ) for index in (1, 2)]
        self.db.add_all(self.agents)
        self.db.commit()
        for agent in self.agents:
            self.db.refresh(agent)
        self.alice = self.client("alice")

    def test_member_revoked_after_analysis_is_not_sent_to_coordinator(self):
        from services import conversation_swarm, runtime_exec
        from services.chat_queue import consume_one_queued_chat

        calls = []
        actual_execute = conversation_swarm.execute_swarm_members

        def revoke_after_members(*args, **kwargs):
            result = actual_execute(*args, **kwargs)
            session = self.Session()
            try:
                session.get(Agent, self.agents[1].id).status = "archived"
                session.commit()
            finally:
                session.close()
            return result

        def generate(agent, messages, *_args, **_kwargs):
            calls.append(agent.id)
            if any("蜂群成员的独立分析" in str(item.get("content")) for item in messages):
                return "汇总已接收成员输出", {}
            return f"private member output {agent.id}", {}

        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch.object(conversation_swarm, "execute_swarm_members", side_effect=revoke_after_members), \
             patch("services.chat_service._generate", side_effect=generate):
            sent = self.alice.post(
                f"/api/agents/{self.agents[0].id}/chat",
                json={"content": "测试成员权限撤销", "async": True,
                      "swarm_agent_ids": [agent.id for agent in self.agents]},
            )
            self.assertEqual(sent.status_code, 200, sent.text)
            self.assertTrue(consume_one_queued_chat(self.Session))

        self.db.expire_all()
        assistant = self.db.query(Message).filter_by(id=sent.json()["agent_message"]["id"]).one()
        self.assertNotIn("汇总已接收成员输出", assistant.content)
        self.assertNotIn(f"private member output {self.agents[1].id}", assistant.content)
        self.assertIn("权限已收回", assistant.content)
        self.assertEqual(len(calls), 2)

    def test_chat_send_runs_members_then_coordinator_and_persists_parent_state(self):
        from models.conversation_swarm import ConversationSwarm, ConversationSwarmMember
        from services import runtime_exec
        from services.chat_queue import consume_one_queued_chat

        calls = []

        def generate(agent, messages, api_key, tools=None, execution_mode=None, timeout_seconds=None):
            calls.append(agent.id)
            if any("蜂群成员的独立分析" in str(item.get("content")) for item in messages):
                return "已综合两位成员的结论", {"prompt_tokens": 5, "completion_tokens": 4}
            return f"来自 {agent.name} 的独立分析", {"prompt_tokens": 11, "completion_tokens": 7}

        with patch.object(runtime_exec, "enabled", return_value=False), \
             patch("services.chat_service._generate", side_effect=generate):
            sent = self.alice.post(
                f"/api/agents/{self.agents[0].id}/chat",
                json={"content": "比较两个方案", "async": True,
                      "swarm_agent_ids": [agent.id for agent in self.agents]},
            )
            self.assertEqual(sent.status_code, 200, sent.text)
            self.assertIn("swarm_id", sent.json())
            self.assertTrue(consume_one_queued_chat(self.Session))

        self.db.expire_all()
        swarm = self.db.get(ConversationSwarm, sent.json()["swarm_id"])
        rows = self.db.query(ConversationSwarmMember).filter_by(swarm_id=swarm.id).all()
        chat_run = self.db.query(ChatRun).one()
        self.assertEqual(swarm.status, "done")
        self.assertEqual(swarm.summary_text, "已综合两位成员的结论")
        self.assertEqual(chat_run.status, "done")
        self.assertEqual({row.status for row in rows}, {"done"})
        self.assertEqual({row.output_text for row in rows}, {
            "来自 讨论 Agent 1 的独立分析", "来自 讨论 Agent 2 的独立分析",
        })
        self.assertEqual(len(calls), 3)
        status = self.alice.get(
            f"/api/chat/conversations/{sent.json()['conversation_id']}/swarms")
        self.assertEqual(status.status_code, 200, status.text)
        self.assertEqual(status.json()["swarms"][0]["status"], "done")
        self.assertEqual(len(status.json()["swarms"][0]["members"]), 2)

    def test_swarm_deadline_cancels_a_blocked_member_call(self):
        import time
        from models.conversation_swarm import ConversationSwarm
        from services import runtime_exec
        from services.chat_queue import consume_one_queued_chat

        started = threading.Event()
        release = threading.Event()

        def generate(*_args, **_kwargs):
            started.set()
            release.wait(5)
            return "迟到的成员回复", {}

        start = time.monotonic()
        try:
            with patch.object(runtime_exec, "enabled", return_value=False), \
                 patch("services.conversation_swarm.SWARM_DEADLINE_SECONDS", 1), \
                 patch("services.chat_service._generate", side_effect=generate):
                sent = self.alice.post(
                    f"/api/agents/{self.agents[0].id}/chat",
                    json={"content": "验证蜂群超时", "async": True,
                          "swarm_agent_ids": [agent.id for agent in self.agents]},
                )
                self.assertEqual(sent.status_code, 200, sent.text)
                self.assertTrue(consume_one_queued_chat(self.Session))
            self.assertTrue(started.is_set())
            self.assertLess(time.monotonic() - start, 2)
            self.db.expire_all()
            swarm = self.db.get(ConversationSwarm, sent.json()["swarm_id"])
            self.assertEqual(swarm.status, "failed")
            self.assertIn("时限", swarm.error)
            self.assertIsNotNone(swarm.deadline_at)
            status = self.alice.get(
                f"/api/chat/conversations/{sent.json()['conversation_id']}/swarms")
            self.assertIsNotNone(status.json()["swarms"][0]["deadline_at"])
        finally:
            release.set()


if __name__ == "__main__":
    unittest.main()
