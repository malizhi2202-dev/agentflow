import datetime
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import sessionmaker
from models.orchestration import TraceSpan
from models.metrics import SessionMetric
from services.observability import TraceContext,record_call
from tests._mysql_harness import reset_mysql_test_engine
from time_utils import utcnow


class ObservabilityRetentionTests(unittest.TestCase):
    def setUp(self):
        self.engine=reset_mysql_test_engine();self.db=sessionmaker(bind=self.engine)()
        self.addCleanup(self.db.close)

    def seed(self,key,age,trace=None):
        now=utcnow()-datetime.timedelta(days=age)
        context=TraceContext(trace_id=trace or key*32,owner_id='alice',workspace_id=1)
        receipt=record_call(self.db,context=context,source_key='retention:'+key+str(age),kind='model',
            name='call',status='success',duration_ms=1,usage={'input_tokens':1,'output_tokens':0})
        self.db.get(TraceSpan,receipt['span_id']).timestamp=now
        self.db.get(SessionMetric,receipt['metric_id']).timestamp=now
        self.db.commit()

    def test_old_trace_removed_atomically_but_recent_child_keeps_entire_trace(self):
        from services.observability import cleanup_traces
        self.seed('a',31); self.seed('b',31); self.seed('b',0)
        result=cleanup_traces(self.db,days=30,batch_size=10)
        self.assertEqual(result['traces'],1)
        self.assertEqual(self.db.query(TraceSpan).count(),2)
        self.assertEqual(self.db.query(SessionMetric).count(),2)
        self.assertTrue(all(row.trace_id=='b'*32 for row in self.db.query(TraceSpan)))

    def test_cleanup_is_bounded_and_can_be_disabled(self):
        from services.observability import cleanup_traces
        self.seed('c',40);self.seed('d',40)
        self.assertEqual(cleanup_traces(self.db,days=0,batch_size=1)['traces'],0)
        self.assertEqual(cleanup_traces(self.db,days=30,batch_size=1)['traces'],1)
        self.assertEqual(self.db.query(TraceSpan).count(),1)

    def test_decision_pair_metadata_expires_without_deleting_source_messages(self):
        from models.conversation import Conversation
        from models.message import Message
        from models.decision_runtime import DecisionPair
        from services.observability import cleanup_traces
        group=Conversation(owner_id='alice',workspace_id=1,kind='group')
        self.db.add(group);self.db.flush()
        for index,age in enumerate((31,0)):
            message=Message(conversation_id=group.id,role='user',content='business source')
            self.db.add(message);self.db.flush()
            self.db.add(DecisionPair(id=str(index),conversation_id=group.id,source_message_id=message.id,
                owner_id='alice',workspace_id=1,binding_revision=1,input_sha256='a'*64,
                candidate_version='b'*64,status='incomplete',candidate_keys=[],
                created_at=utcnow()-datetime.timedelta(days=age)))
        self.db.commit()
        cleanup_traces(self.db,days=0,batch_size=1)
        self.assertEqual(self.db.query(DecisionPair).count(),2)
        cleanup_traces(self.db,days=30,batch_size=1)
        self.assertEqual(self.db.query(DecisionPair).count(),1)
        self.assertEqual(self.db.query(Message).count(),2)
