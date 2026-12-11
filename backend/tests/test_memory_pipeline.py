import unittest
from sqlalchemy.orm import sessionmaker
from models import Base
from models.agent import Agent
from models.workspace import WorkspaceMember
from models.collab import WorkItem, WorkItemRun
from models.rsi import Memory
from time_utils import utcnow


class TestTaskMemoryPipeline(unittest.TestCase):
    def setUp(self):
        from tests._mysql_harness import reset_mysql_test_engine
        self.engine = reset_mysql_test_engine()
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
        self.agent = Agent(owner_id='alice', name='worker', model_provider='cli', model_name='m', api_key_encrypted='x')
        self.db.add(self.agent)
        self.db.flush()
        self.item = WorkItem(title='Build outcome', creator_id='alice', workspace_id=1)
        self.db.add(self.item)
        self.db.flush()
        self.run = WorkItemRun(work_item_id=self.item.id, run_id='memory-run', agent_id=self.agent.id,
            status='succeeded', summary='先检查首个编译错误，再处理级联错误。', finished_at=utcnow())
        self.db.add(self.run)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def extract(self, messages):
        return [{'cue':'编译失败', 'lesson':'先修第一个错误', 'evidence':[messages[0]]}]

    def test_finished_task_is_automatically_deposited_once(self):
        from services.memory_pipeline import extract_runs
        first = extract_runs(self.db, extractor=self.extract)
        second = extract_runs(self.db, extractor=self.extract)
        self.assertEqual(first['created'], 1)
        self.assertEqual(second['created'], 0)
        memory = self.db.query(Memory).one()
        self.assertEqual(memory.source_run_id, self.run.id)
        self.assertEqual(memory.agent_id, self.agent.id)
        self.assertEqual(memory.workspace_id, 1)
        self.assertEqual(memory.status, 'confounded')

    def test_running_task_is_not_consumed(self):
        from services.memory_pipeline import extract_runs
        self.run.status = 'running'
        self.db.commit()
        result = extract_runs(self.db, extractor=lambda _: self.fail('unfinished run extracted'))
        self.assertEqual(result['processed'], 0)

    def test_failed_extraction_does_not_consume_or_leave_partial_memory(self):
        from services.memory_pipeline import extract_runs
        result = extract_runs(self.db, extractor=lambda _: [self.extract(['evidence'])[0], 42])
        self.assertEqual(result['failed'], 1)
        self.assertEqual(self.db.query(Memory).count(), 0)
        from models.memory_pipeline import MemoryRunCheckpoint
        state = self.db.get(MemoryRunCheckpoint, self.run.id)
        self.assertEqual(state.next_offset, 0)
        self.assertIsNotNone(state.next_attempt_at)

    def test_source_owner_without_membership_cannot_extract(self):
        from services.memory_pipeline import extract_runs
        self.db.query(WorkspaceMember).filter_by(user_id='alice').delete()
        self.db.commit()
        result = extract_runs(self.db, extractor=lambda _: self.fail('revoked source extracted'))
        self.assertEqual(result['created'], 0)
        self.assertEqual(self.db.query(Memory).count(), 0)

    def test_real_extractor_adapter_records_usage_and_enforces_budget(self):
        from services.l0_llm_extractor import build_extractor, assert_daily_budget
        from services.observability import TraceContext, bind_context
        from unittest.mock import patch
        factory = sessionmaker(bind=self.engine)
        class Provider:
            def chat(self, *args):
                return '[{"cue":"c","lesson":"l","evidence":["source"]}]', {
                    'prompt_tokens':3,'completion_tokens':2,'total_tokens':5,'model':'reported-model'}
        with patch('database.SessionLocal', factory), \
             patch('config.RSI_EXTRACTOR_MAX_CALLS_PER_DAY', 1), \
             bind_context(TraceContext(trace_id='9'*32, owner_id='alice', workspace_id=1)):
            self.assertEqual(len(build_extractor(provider=Provider())(['source'])), 1)
            with self.assertRaisesRegex(RuntimeError, 'budget_exhausted'):
                assert_daily_budget()

    def test_concurrent_revocation_is_seen_by_background_transaction(self):
        from services.memory_pipeline import extract_runs
        from unittest.mock import patch
        # Production workers use this bind for every transaction, including after commit.
        self.db.bind = self.engine.execution_options(isolation_level='READ COMMITTED')
        def revoke(messages):
            with sessionmaker(bind=self.engine)() as second:
                second.query(WorkspaceMember).filter_by(user_id='alice').delete()
                second.commit()
            return self.extract(messages)
        self.assertEqual(extract_runs(self.db, extractor=revoke)['created'], 0)
        self.assertEqual(self.db.query(Memory).count(), 0)
