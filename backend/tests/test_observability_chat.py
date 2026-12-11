import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import sessionmaker
from models.metrics import SessionMetric
from models.orchestration import TraceSpan
from services.observability import TraceContext
from tests._mysql_harness import reset_mysql_test_engine


class ChatTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.factory = sessionmaker(bind=self.engine)

    def test_model_callback_records_actual_response_model_and_usage(self):
        from services.observability import observe_call
        c = TraceContext(trace_id='1'*32, owner_id='alice', conversation_id=3, agent_id=8)
        result = observe_call(self.factory, context=c, source_key='chat:1:model:0',
            kind='model', name='chat', call=lambda: ('answer', {'model':'actual-v2', 'prompt_tokens':4,'completion_tokens':2}))
        self.assertEqual(result[0], 'answer')
        with self.factory() as db:
            row = db.query(SessionMetric).one()
            self.assertEqual((row.model_name,row.total_tokens,row.conversation_id), ('actual-v2',6,3))

    def test_tool_error_has_span_without_model_metric_or_raw_secret(self):
        from services.observability import observe_call
        c=TraceContext(trace_id='2'*32,owner_id='alice')
        def failure():
            raise RuntimeError('secret-example-token')
        with self.assertRaisesRegex(RuntimeError,'secret-example-token'):
            observe_call(self.factory,context=c,source_key='chat:2:tool:0',kind='tool',name='read',call=failure)
        with self.factory() as db:
            self.assertEqual(db.query(SessionMetric).count(),0)
            span=db.query(TraceSpan).one()
            self.assertEqual(span.status,'error')
            self.assertEqual(span.error_code,'RuntimeError')
            self.assertNotIn('secret',span.name)

    def test_chat_context_survives_reload_with_real_conversation_identity(self):
        from services.observability import chat_context
        from models.agent import Agent
        from models.conversation import Conversation
        from models.chat_run import ChatRun
        with self.factory() as db:
            agent=Agent(name='test',owner_id='alice',model_provider='cli',model_name='',api_key_encrypted='')
            db.add(agent); db.flush()
            conversation=Conversation(owner_id='alice',agent_id=agent.id,workspace_id=1,title='chat')
            db.add(conversation); db.flush()
            run=ChatRun(conversation_id=conversation.id,agent_id=agent.id,runtime_name='codex',attempts=1)
            db.add(run); db.commit()
            run_id=run.id
        first=chat_context(self.factory,run_id=run_id)
        second=chat_context(self.factory,run_id=run_id)
        self.assertEqual(first,second)
        with self.factory() as db:
            self.assertEqual(db.get(ChatRun,run_id).trace_context_json['trace_id'],first.trace_id)
        self.assertEqual(first.owner_id,'alice')
        self.assertEqual(first.workspace_id,1)
        self.assertEqual(first.attempt,0)
        with self.factory() as db:
            db.get(ChatRun,run_id).attempts=2
            db.commit()
        self.assertEqual(chat_context(self.factory,run_id=run_id).attempt,1)
