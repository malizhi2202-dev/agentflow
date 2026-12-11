import unittest
from tests.test_observability_access import ObservabilityAccessTests
from services.observability import TraceContext, record_call

class OperationsFilterTests(ObservabilityAccessTests):
    def test_summary_series_uses_receipts_and_same_acl(self):
        self.seed('1'*32,'alice')
        self.seed('2'*32,'bob')
        data=self.client('alice').get('/api/observability/summary').json()
        self.assertEqual(sum(row['records'] for row in data['series']),data['total_sessions'])
        self.assertEqual(data['failure_count'],0)
        self.assertEqual(data['success_count'],data['total_sessions'])
        self.assertEqual(sum(row['records'] for row in data['series']),1)

    def test_agent_id_filter_reaches_all_views(self):
        self.seed('a'*32,'alice')
        for endpoint in ('traces','summary','rankings','sessions'):
            response=self.client('alice').get('/api/observability/'+endpoint+'?agent_id=999999')
            self.assertEqual(response.status_code,200,response.text)
            data=response.json()
            count=data.get('total',data.get('total_sessions'))
            self.assertEqual(count,0,endpoint)

    def test_usage_fields_preserve_unknown_zero_and_cache(self):
        from models.metrics import SessionMetric
        self.seed('e'*32,'alice')
        row=self.db.query(SessionMetric).filter_by(trace_id='e'*32).one()
        row.prompt_tokens=10; row.completion_tokens=0; row.total_tokens=10
        row.cache_read_tokens=7; row.cache_write_tokens=None
        self.seed('f'*32,'alice')
        unknown=self.db.query(SessionMetric).filter_by(trace_id='f'*32).one()
        unknown.prompt_tokens=None; unknown.completion_tokens=None; unknown.total_tokens=None
        unknown.cache_read_tokens=None; unknown.cache_write_tokens=None
        self.db.commit()
        data=self.client('alice').get('/api/observability/summary').json()
        for result in (data,data['models'][0]):
            self.assertEqual(result['input_tokens'],10)
            self.assertEqual(result['output_tokens'],0)
            self.assertEqual(result['total_tokens'],10)
            self.assertEqual(result['cache_read_tokens'],7)
            self.assertIsNone(result['cache_write_tokens'])
            self.assertEqual(result['unknown_usage'],1)
            self.assertEqual(result['unknown_fields']['input_tokens'],1)
            self.assertEqual(result['unknown_fields']['cache_write_tokens'],2)

    def test_shared_registration_does_not_claim_health_or_process(self):
        from models.runtime_registry import RuntimeRegistry
        from services.runtime_registry import list_runtimes
        from time_utils import utcnow
        self.db.add(RuntimeRegistry(machine_id='server-test',cli='codex',owner_id='alice',
            host_kind='server_shared',visibility='public',last_seen=utcnow()))
        self.db.commit()
        row=next(r for r in list_runtimes(self.db,'alice') if r['machine_id']=='server-test')
        self.assertEqual(row['availability'],'unknown')
        self.assertEqual(row['process_state'],'unknown')
        self.assertEqual(row['availability_source'],'registration_only')
        self.assertIsNone(row['availability_checked_at'])

    def test_tool_rankings_use_calls_without_token_total(self):
        data=self.client('alice').get('/api/observability/rankings?dimension=tools').json()
        self.assertIsNone(data['total_tokens'])
        self.assertEqual(data['total_calls'],0)

    def test_running_tool_is_not_a_failure(self):
        from models.orchestration import TraceSpan
        self.seed('3'*32,'alice')
        self.db.add(TraceSpan(trace_id='4'*32,owner_id='alice',workspace_id=1,
            source_key='running-tool',span_type='tool_call',name='pending-tool',status='running',duration_ms=0))
        self.db.commit()
        data=self.client('alice').get('/api/observability/summary').json()
        self.assertEqual(data['tools'][0]['calls'],1)
        self.assertEqual(data['tools'][0]['successes'],0)
        self.assertEqual(data['tools'][0]['errors'],0)
