import unittest
from services import l0_llm_extractor as service

class BudgetPauseTests(unittest.TestCase):
    def test_typed_pause_survives_extractor_wrapper(self):
        error=service.BudgetExhausted()
        try:
            raise ValueError('wrapped') from error
        except ValueError as wrapped:
            self.assertTrue(service.is_budget_exhausted(wrapped))
        self.assertFalse(service.is_budget_exhausted(RuntimeError('unrelated')))

    def test_next_window_is_utc_midnight(self):
        import datetime
        now=datetime.datetime(2026,12,9,23,59,59)
        self.assertEqual(service.next_budget_window(now),datetime.datetime(2026,12,10))

from tests import test_l0_job, test_memory_pipeline

class ConversationBudgetTests(test_l0_job.TestL0Job):
    def test_budget_wait_does_not_fail_or_retry_same_day(self):
        from services import l0_job
        from models.l0_checkpoint import L0Checkpoint
        def blocked(messages): raise service.BudgetExhausted()
        result=l0_job.run_once(self.db,extractor=blocked,max_conversations=1)
        self.assertEqual(result['failed'],0)
        checkpoint=self.db.query(L0Checkpoint).first()
        self.assertEqual(checkpoint.last_error_code,'daily_budget_exhausted')
        self.assertEqual(checkpoint.next_attempt_at,service.next_budget_window())
        self.assertEqual(checkpoint.last_message_id,0)

class TaskBudgetTests(test_memory_pipeline.TestTaskMemoryPipeline):
    def test_budget_wait_preserves_offset_and_next_day(self):
        from services.memory_pipeline import extract_runs
        from models.memory_pipeline import MemoryRunCheckpoint
        def blocked(messages): raise service.BudgetExhausted()
        result=extract_runs(self.db,extractor=blocked)
        self.assertEqual(result['failed'],0)
        state=self.db.get(MemoryRunCheckpoint,self.run.id)
        self.assertEqual(state.status,'pending')
        self.assertEqual(state.last_error_code,'daily_budget_exhausted')
        self.assertEqual(state.next_offset,0)
        self.assertEqual(state.next_attempt_at,service.next_budget_window())
        self.assertEqual(extract_runs(self.db,extractor=blocked)['processed'],0)

    def test_budget_usage_counts_actual_receipts(self):
        from unittest.mock import patch
        from sqlalchemy.orm import sessionmaker
        from services.observability import TraceContext, record_call
        import config
        record_call(self.db,context=TraceContext(trace_id='b'*32,owner_id='alice',workspace_id=1),
            source_key='budget-receipt',kind='model',name='memory_extraction',status='success',
            duration_ms=1,usage={'input_tokens':1,'output_tokens':0})
        self.db.commit()
        with patch('database.SessionLocal',sessionmaker(bind=self.engine)), patch.object(config,'RSI_EXTRACTOR_MAX_CALLS_PER_DAY',1):
            status=service.daily_budget_status()
            self.assertEqual((status['used'],status['limit']),(1,1))
            self.assertEqual(status['paused_reason'],'daily_budget_exhausted')
            with self.assertRaises(service.BudgetExhausted): service.assert_daily_budget()

from tests._auth_harness import AuthHarness
class BudgetStatusPrivacyTests(AuthHarness,unittest.TestCase):
    users=[('root','admin'),('alice','member')]
    def test_global_usage_is_admin_only(self):
        from unittest.mock import patch
        with patch('services.l0_llm_extractor.daily_budget_status',return_value={'used':40,'limit':40,'paused_reason':'daily_budget_exhausted','resumes_at':None}):
            member=self.client('alice').get('/api/rsi/automatic-status')
            self.assertEqual(member.status_code,200,member.text)
            self.assertIsNone(member.json()['budget']['used'])
            self.assertEqual(member.json()['budget']['paused_reason'],'daily_budget_exhausted')
        with patch('services.l0_llm_extractor.daily_budget_status',return_value={'used':40,'limit':40,'paused_reason':'daily_budget_exhausted','resumes_at':None}):
            admin=self.client('root').get('/api/rsi/automatic-status')
            self.assertEqual(admin.status_code,200,admin.text)
            self.assertEqual(admin.json()['budget']['used'],40)
