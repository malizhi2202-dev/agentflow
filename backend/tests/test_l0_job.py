"""L0 定时作业：按会话上限抽取；默认 dry-run；可注入抽取器。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from sqlalchemy.orm import sessionmaker

from models import Base
from models.agent import Agent
from models.conversation import Conversation
from models.message import Message
from models.rsi import Memory
from services import l0_job


class TestL0Job(unittest.TestCase):
    def setUp(self):
        from tests._mysql_harness import reset_mysql_test_engine
        self.engine = reset_mysql_test_engine()
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self.db = self.Session()
        from models.workspace import WorkspaceMember
        self.db.add(WorkspaceMember(workspace_id=1, user_id="alice", role="member"))
        self.db.commit()
        agent = Agent(owner_id="alice", name="a", model_provider="deepseek",
                      model_name="m", api_key_encrypted="x")
        self.db.add(agent)
        self.db.commit()
        for i in range(3):
            conv = Conversation(agent_id=agent.id, owner_id="alice", title=f"c{i}")
            self.db.add(conv)
            self.db.commit()
            self.db.add(Message(conversation_id=conv.id, role="user", content=f"消息 {i}"))
            self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_default_dry_run_counts_only(self):
        out = l0_job.run_once(self.db)
        self.assertTrue(out["dry_run"])
        self.assertEqual(out["conversations"], 3)
        self.assertEqual(out["created"], 0)
        self.assertEqual(self.db.query(Memory).count(), 0)

    def test_cap_limits_conversations(self):
        out = l0_job.run_once(self.db, max_conversations=2)
        self.assertEqual(out["conversations"], 2)

    def test_injected_extractor_writes(self):
        def fake(messages):
            return [{"cue": "c", "lesson": "l", "evidence": [{"ref": "m1"}]}]
        out = l0_job.run_once(self.db, extractor=fake, max_conversations=2)
        self.assertFalse(out["dry_run"])
        self.assertEqual(out["created"], 2)          # 每个会话一条
        self.assertEqual(self.db.query(Memory).count(), 2)

    def test_incremental_batches_do_not_starve_or_repeat(self):
        seen = []
        def extractor(messages):
            seen.extend(messages)
            return []
        for _ in range(4):
            l0_job.run_once(self.db, extractor=extractor, max_conversations=1)
        self.assertEqual(len(seen), 3)
        self.assertEqual(len(set(seen)), 3)
        conv = self.db.query(Conversation).first()
        self.db.add(Message(conversation_id=conv.id, role="user", content="new only"))
        self.db.commit()
        l0_job.run_once(self.db, extractor=extractor, max_conversations=1)
        self.assertEqual(seen[-1], "new only")
        self.assertEqual(len(seen), 4)

    def test_failure_does_not_advance_or_partially_store(self):
        def invalid(messages):
            return [{"cue": "c", "lesson": "l", "evidence": ["quote"]}, 42]
        out = l0_job.run_once(self.db, extractor=invalid, max_conversations=1)
        self.assertEqual(out["failed"], 1)
        self.db.rollback()
        self.assertEqual(self.db.query(Memory).count(), 0)
        seen=[]
        l0_job.run_once(self.db, extractor=lambda m: seen.extend(m) or [], max_conversations=1)
        self.assertEqual(len(seen), 1)

    def test_dry_run_never_consumes_progress(self):
        from models.l0_checkpoint import L0Checkpoint
        l0_job.run_once(self.db)
        self.assertEqual(self.db.query(L0Checkpoint).count(), 0)

    def test_existing_lock_skips_extraction(self):
        from sqlalchemy import text
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text("SELECT GET_LOCK(CONCAT('af:l0:', LEFT(SHA2(DATABASE(),256),40)),0)")).scalar(), 1)
            try:
                out = l0_job.run_once(self.db, extractor=lambda m: self.fail("locked worker ran"))
                self.assertEqual(out["conversations"], 0)
            finally:
                connection.execute(text("SELECT RELEASE_LOCK(CONCAT('af:l0:', LEFT(SHA2(DATABASE(),256),40)))"))

    def test_checkpoint_migration_is_idempotent(self):
        from migrations import m216_l0_extraction_checkpoints
        connection = self.engine.raw_connection()
        try:
            m216_l0_extraction_checkpoints(connection, "mysql")
            m216_l0_extraction_checkpoints(connection, "mysql")
            connection.commit()
        finally:
            connection.close()

    def test_content_budget_does_not_consume_unsubmitted_messages(self):
        self.db.query(Message).delete()
        conv = self.db.query(Conversation).first()
        for content in ["a" * 5000, "b" * 4000, "tail"]:
            self.db.add(Message(conversation_id=conv.id, role="user", content=content))
        self.db.commit()
        seen = []
        def extractor(messages):
            self.assertLessEqual(len("\n".join(messages)), 8000)
            seen.extend(messages)
            return []
        for _ in range(3):
            l0_job.run_once(self.db, extractor=extractor)
        self.assertEqual([len(m) for m in seen], [5000, 4000, 4])

    def test_oversized_message_keeps_offset_until_complete(self):
        from models.l0_checkpoint import L0Checkpoint
        self.db.query(Message).delete()
        conv = self.db.query(Conversation).first()
        self.db.add(Message(conversation_id=conv.id, role="user", content="x" * 8001))
        self.db.commit()
        out = l0_job.run_once(self.db, extractor=lambda m: [])
        self.assertIsNone(out["details"][0]["error_code"])
        self.assertEqual(self.db.get(L0Checkpoint, conv.id).last_message_id, 0)
        self.assertEqual(self.db.get(L0Checkpoint, conv.id).next_message_offset, 8000)


if __name__ == "__main__":
    unittest.main()


class TestTick(unittest.TestCase):
    """定时循环的一轮：租约拿到才跑；拿不到待命；可用假 store 注入（不依赖真实 DB 集群表）。"""

    def setUp(self):
        from tests.test_l0_job import TestL0Job  # noqa: F401 — 复用夹具写法
        self._outer = TestL0Job("test_default_dry_run_counts_only")
        self._outer.setUp()

    def tearDown(self):
        self._outer.tearDown()

    class _Store:
        def __init__(self, ok):
            self.ok = ok
            self.calls = 0

        def acquire_lease(self, name, ttl):
            self.calls += 1
            return self.ok

    def test_tick_returns_none_when_standby(self):
        store = self._Store(False)
        out = l0_job.tick(self._outer.db, cluster_store=store)
        self.assertIsNone(out)
        self.assertEqual(store.calls, 1)

    def test_tick_runs_job_when_lease_acquired(self):
        store = self._Store(True)
        out = l0_job.tick(self._outer.db, cluster_store=store)
        self.assertIsNotNone(out)
        self.assertEqual(out["conversations"], 3)
        self.assertTrue(out["dry_run"])

    def test_tick_uses_lease_name_constant(self):
        names = []

        class S:
            def acquire_lease(self, name, ttl):
                names.append(name)
                return True

        l0_job.tick(self._outer.db, cluster_store=S())
        self.assertEqual(names, [l0_job.LEASE_NAME])
