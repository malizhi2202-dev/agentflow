"""Failed L0 sources must back off without starving other conversations."""
import unittest
from tests.test_l0_job import TestL0Job
from models.conversation import Conversation
from models.l0_checkpoint import L0Checkpoint
from models.rsi import Memory
from services import l0_job

class TestL0RetryProgress(unittest.TestCase):
    setUp = TestL0Job.setUp
    tearDown = TestL0Job.tearDown

    def test_authorized_budget_increase_rearms_daily_wait_without_manual_extraction(self):
        import datetime
        from unittest.mock import patch
        from time_utils import utcnow
        first=self.db.query(Conversation).order_by(Conversation.id).first()
        self.db.add(L0Checkpoint(conversation_id=first.id,last_message_id=0,next_message_offset=0,
            last_error_code='daily_budget_exhausted',next_attempt_at=utcnow()+datetime.timedelta(days=1)))
        self.db.commit()
        with patch('services.l0_llm_extractor.daily_budget_status',return_value={'paused_reason':None}):
            l0_job.run_once(self.db,extractor=lambda messages:[],max_conversations=3)
        checkpoint=self.db.get(L0Checkpoint,first.id)
        self.assertGreater(checkpoint.last_message_id,0)
        self.assertIsNone(checkpoint.last_error_code)

    def test_failure_backs_off_and_other_conversations_continue(self):
        first = self.db.query(Conversation).order_by(Conversation.id).first()
        first.owner_id = "revoked-owner"
        self.db.commit()
        seen = []
        for _ in range(4):
            l0_job.run_once(self.db, extractor=lambda m: seen.extend(m) or [], max_conversations=1)
        self.assertEqual(len(seen), 2)
        checkpoint = self.db.get(L0Checkpoint, first.id)
        self.assertEqual(checkpoint.last_message_id, 0)
        self.assertEqual(checkpoint.last_error_code, "source_unavailable")
        self.assertGreater(checkpoint.next_attempt_at, checkpoint.last_attempt_at)

    def test_partial_extraction_failure_rolls_back_then_continues(self):
        def extractor(messages):
            if "0" in messages[0]:
                return [{"cue":"c", "lesson":"l", "evidence":["e"]}, 42]
            return []
        out = l0_job.run_once(self.db, extractor=extractor, max_conversations=3)
        self.assertEqual(out["failed"], 1)
        self.assertEqual(out["conversations"], 3)
        self.assertEqual(self.db.query(Memory).count(), 0)
        self.assertEqual(self.db.query(L0Checkpoint).filter(L0Checkpoint.last_message_id > 0).count(), 2)

    def test_retry_progress_survives_session_and_success_clears_error(self):
        from time_utils import utcnow
        import datetime
        first = self.db.query(Conversation).order_by(Conversation.id).first()
        conv_id = first.id
        first.owner_id = "revoked-owner"
        self.db.commit()
        l0_job.run_once(self.db, extractor=lambda m: [], max_conversations=1)
        self.db.close()
        self.db = self.Session()
        checkpoint = self.db.get(L0Checkpoint, conv_id)
        self.assertEqual(checkpoint.last_error_code, "source_unavailable")
        self.db.get(Conversation, conv_id).owner_id = "alice"
        checkpoint.next_attempt_at = utcnow() - datetime.timedelta(seconds=1)
        self.db.commit()
        l0_job.run_once(self.db, extractor=lambda m: [], max_conversations=3)
        self.db.refresh(checkpoint)
        self.assertGreater(checkpoint.last_message_id, 0)
        self.assertIsNone(checkpoint.next_attempt_at)
        self.assertIsNone(checkpoint.last_error_code)

    def test_retry_migration_upgrades_old_table_idempotently(self):
        from migrations import m219_l0_retry_progress
        connection = self.engine.raw_connection()
        try:
            cursor = connection.cursor()
            for column in ["last_attempt_at", "next_attempt_at", "last_error_code"]:
                cursor.execute(f"ALTER TABLE l0_extraction_checkpoints DROP COLUMN {column}")
            m219_l0_retry_progress(connection, "mysql")
            m219_l0_retry_progress(connection, "mysql")
            connection.commit()
            cursor.execute("SHOW COLUMNS FROM l0_extraction_checkpoints")
            columns = {row[0] for row in cursor.fetchall()}
            self.assertTrue({"last_message_id", "last_attempt_at", "next_attempt_at", "last_error_code"}.issubset(columns))
        finally:
            connection.close()

del TestL0Job
