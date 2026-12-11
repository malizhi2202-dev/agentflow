import os
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import sessionmaker
from models.metrics import SessionMetric
from models.orchestration import TraceSpan
from tests._mysql_harness import reset_mysql_test_engine


class ObservabilityContextTests(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        from models import Base
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.addCleanup(self.db.close)

    def test_idempotent_model_usage_preserves_context(self):
        from services.observability import TraceContext, record_call
        context = TraceContext(trace_id='a' * 32, workspace_id=1, project_id=7,
                               task_id=3, run_id='run-one', agent_id=8)
        kwargs = dict(context=context, source_key='run-one:call-1', kind='model',
                      name='response', status='success', duration_ms=15,
                      model_name='provider:model', usage={'input_tokens': 10, 'output_tokens': 2})
        first = record_call(self.db, **kwargs)
        self.db.commit()
        second = record_call(self.db, **kwargs)
        self.assertEqual(first['span_id'], second['span_id'])
        self.assertTrue(second['idempotent'])
        self.assertEqual(self.db.query(TraceSpan).count(), 1)
        metric = self.db.query(SessionMetric).one()
        self.assertEqual((metric.project_id, metric.agent_id, metric.total_tokens), (7, 8, 12))
        self.assertEqual(metric.source_key, 'run-one:call-1')

    def test_conflicting_identity_is_rejected(self):
        from services.observability import TraceContext, record_call
        common = dict(source_key='immutable', kind='model', name='call', status='success', duration_ms=0)
        record_call(self.db, context=TraceContext(trace_id='b'*32, owner_id='alice'), **common)
        with self.assertRaises(ValueError):
            record_call(self.db, context=TraceContext(trace_id='b'*32, owner_id='bob'), **common)

    def test_unknown_and_reported_zero_are_distinct_and_tools_have_no_usage(self):
        from services.observability import TraceContext, record_call
        c = TraceContext(trace_id='c'*32)
        for key, usage in [('unknown', None), ('zero', {'input_tokens': 0, 'output_tokens': 0})]:
            record_call(self.db, context=c, source_key=key, kind='model', name='call',
                        status='success', duration_ms=1, usage=usage)
        record_call(self.db, context=c, source_key='tool', kind='tool', name='read_file',
                    status='success', duration_ms=2)
        self.db.flush()
        metrics = {m.source_key: m for m in self.db.query(SessionMetric).all()}
        self.assertIsNone(metrics['unknown'].total_tokens)
        self.assertEqual(metrics['zero'].total_tokens, 0)
        self.assertNotIn('tool', metrics)
        self.assertEqual(self.db.query(TraceSpan).count(), 3)

    def test_context_binding_restores_and_serializes(self):
        from services.observability import TraceContext, bind_context, current_context
        c = TraceContext(trace_id='d'*32, conversation_id=4)
        self.assertIsNone(current_context())
        with bind_context(c):
            self.assertEqual(current_context(), TraceContext.from_dict(c.to_dict()))
        self.assertIsNone(current_context())

    def test_reported_total_without_split_is_preserved(self):
        from services.observability import TraceContext, record_call
        record_call(self.db,context=TraceContext(trace_id='7'*32),source_key='total-only',
            kind='model',name='call',status='success',duration_ms=0,usage={'total_tokens':12})
        row=self.db.query(SessionMetric).one()
        self.assertEqual(row.total_tokens,12)
        self.assertIsNone(row.prompt_tokens)

    def test_chat_attempt_upgrade_is_idempotent_and_preserves_task_attempts(self):
        from migrations import m221_observability_chat_attempt_base
        from services.observability import TraceContext, record_call
        for key,run_id,attempt in [('chat-run:9:attempt:2:model','chat:9',2),('task:attempt:2:model','task-9',2)]:
            record_call(self.db,context=TraceContext(trace_id='9'*32,run_id=run_id,attempt=attempt),
                source_key=key,kind='model',name='model',status='success',duration_ms=0)
        self.db.commit()
        connection=self.engine.raw_connection()
        try:
            m221_observability_chat_attempt_base(connection,'mysql')
            m221_observability_chat_attempt_base(connection,'mysql')
            connection.commit()
        finally:
            connection.close()
        self.db.expire_all()
        self.assertEqual(self.db.query(TraceSpan).filter_by(run_id='chat:9').one().attempt,1)
        self.assertEqual(self.db.query(TraceSpan).filter_by(run_id='task-9').one().attempt,2)
        record_call(self.db,context=TraceContext(trace_id='9'*32,run_id='chat:9',attempt=2),
            source_key='chat-run-v2:9:attempt:2:model:0',kind='model',name='retry',
            status='success',duration_ms=1,usage={'input_tokens':3,'output_tokens':2})
        self.db.commit()
        self.assertEqual(self.db.query(TraceSpan).filter_by(run_id='chat:9').count(),2)
        connection=self.engine.raw_connection()
        try:
            m221_observability_chat_attempt_base(connection,'mysql')
            connection.commit()
        finally:
            connection.close()
        self.db.expire_all()
        self.assertEqual(self.db.query(TraceSpan).filter_by(source_key='chat-run-v2:9:attempt:2:model:0').one().attempt,2)

    def test_migration_is_idempotent_and_negative_usage_rejected(self):
        from migrations import m217_observability_context
        from services.observability import TraceContext, record_call
        connection = self.engine.raw_connection()
        try:
            m217_observability_context(connection, 'mysql')
            m217_observability_context(connection, 'mysql')
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(ValueError):
            record_call(self.db, context=TraceContext(trace_id='e'*32), source_key='bad',
                kind='model', name='call', status='success', duration_ms=0,
                usage={'input_tokens': -1, 'output_tokens': 1})
        self.assertEqual(self.db.query(TraceSpan).count(), 0)
