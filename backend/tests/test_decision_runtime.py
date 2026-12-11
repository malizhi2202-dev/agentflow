import json
import unittest
from types import SimpleNamespace
import httpx
from sqlalchemy.orm import sessionmaker
from tests._mysql_harness import reset_mysql_test_engine
from services.observability import TraceContext, bind_context
from models.metrics import SessionMetric


class DecisionRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.factory=sessionmaker(bind=reset_mysql_test_engine())
        self.context=TraceContext(trace_id='b'*32,owner_id='alice',workspace_id=1)
        self.model=SimpleNamespace(id=None,name='gemma4:12b',kind='ollama',
            base_url='http://127.0.0.1:11434',api_key_encrypted='')

    def complete(self,handler,**kw):
        from services.decision_runtime import complete_decision
        with bind_context(self.context):
            return complete_decision(self.model,[{'role':'user','content':'private input'}],
                purpose='route',max_tokens=128,session_factory=self.factory,
                client_factory=lambda **args:httpx.Client(transport=httpx.MockTransport(handler),**args),**kw)

    def test_ollama_actual_usage_and_load_time_are_recorded_once(self):
        from models.decision_runtime import DecisionInvocation
        seen=[]
        def handler(request):
            seen.append(request)
            return httpx.Response(200,json={'model':'gemma4:12b',
                'message':{'content':'{"ok":true}'},'prompt_eval_count':31,'eval_count':7,
                'prompt_eval_cached_count':3,'load_duration':123000000})
        self.assertEqual(self.complete(handler),{'ok':True})
        self.assertEqual(seen[0].url.path,'/api/chat')
        payload=json.loads(seen[0].content)
        self.assertFalse(payload['stream'])
        self.assertFalse(payload['think'])
        self.assertEqual(payload['options']['num_predict'],128)
        self.assertEqual(payload['format'],'json')
        with self.factory() as db:
            metric=db.query(SessionMetric).one(); invocation=db.query(DecisionInvocation).one()
            self.assertEqual((metric.prompt_tokens,metric.completion_tokens,metric.total_tokens),(31,7,38))
            self.assertEqual(metric.cache_read_tokens,3)
            self.assertIsNone(metric.cache_write_tokens)
            self.assertIsNone(metric.cost_usd_ticks)
            self.assertEqual(metric.model_name,'gemma4:12b')
            self.assertEqual(invocation.load_ms,123)
            self.assertEqual(invocation.source_key,metric.source_key)
            self.assertNotIn('private input',str(invocation.__dict__))
            db.delete(metric); db.commit()
            self.assertEqual(db.query(DecisionInvocation).count(),0)

    def test_invalid_json_keeps_actual_usage_and_marks_decision_invalid(self):
        from models.decision_runtime import DecisionInvocation
        with self.assertRaises(ValueError):
            self.complete(lambda _:httpx.Response(200,json={'model':'actual',
                'message':{'content':'not json'},'prompt_eval_count':12,'eval_count':4}))
        with self.factory() as db:
            self.assertEqual(db.query(SessionMetric).one().total_tokens,16)
            self.assertEqual(db.query(DecisionInvocation).one().status,'invalid_response')

    def test_timeout_does_not_invent_usage_or_loading_time(self):
        from models.decision_runtime import DecisionInvocation
        def timeout(request):raise httpx.ReadTimeout('private exception',request=request)
        with self.assertRaises(httpx.ReadTimeout):self.complete(timeout)
        with self.factory() as db:
            m=db.query(SessionMetric).one(); d=db.query(DecisionInvocation).one()
            self.assertIsNone(m.total_tokens);self.assertIsNone(d.load_ms)
            self.assertEqual(d.status,'timeout')
            self.assertNotIn('private exception',str(d.__dict__))

    def test_openai_usage_missing_stays_unknown(self):
        self.model.kind='Q4';self.model.base_url='https://model.test/v1'
        self.assertEqual(self.complete(lambda _:httpx.Response(200,json={
            'choices':[{'message':{'content':'{"ok":true}'}}]})),{'ok':True})
        with self.factory() as db:
            self.assertIsNone(db.query(SessionMetric).one().total_tokens)

    def test_probe_has_separate_timeout_and_input_is_bounded_before_provider(self):
        from services.decision_runtime import complete_decision, PROBE_TIMEOUT_SECONDS, INFERENCE_TIMEOUT_SECONDS
        seen=[]
        def factory(**args):
            seen.append(args['timeout'])
            return httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={
                'message':{'content':'{"ok":true}'}})),**args)
        for purpose in ('probe','route'):
            complete_decision(self.model,[],purpose=purpose,max_tokens=16,client_factory=factory)
        self.assertEqual(seen,[PROBE_TIMEOUT_SECONDS,INFERENCE_TIMEOUT_SECONDS])
        self.assertGreater(PROBE_TIMEOUT_SECONDS,INFERENCE_TIMEOUT_SECONDS)
        with self.assertRaises(ValueError):
            complete_decision(self.model,[{'role':'user','content':'x'*33000}],
                purpose='route',max_tokens=16,client_factory=factory)
        self.assertEqual(len(seen),2)
