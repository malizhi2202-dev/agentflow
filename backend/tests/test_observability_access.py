import unittest
import json
from models.project import Project, ProjectMember
from services.observability import TraceContext, record_call
from tests._auth_harness import AuthHarness


class ObservabilityAccessTests(AuthHarness, unittest.TestCase):
    users=[('root','admin'),('alice','member'),('bob','member')]

    def setUp(self):
        super().setUp()
        with open(self.users_file,encoding='utf-8') as stream:
            data=json.load(stream)
        for user in data['users']:
            user['custom_permissions']=['project:read']
        with open(self.users_file,'w',encoding='utf-8') as stream:
            json.dump(data,stream)

    def seed(self, trace, owner, project_id=None):
        record_call(self.db,context=TraceContext(trace_id=trace,owner_id=owner,workspace_id=1,
            project_id=project_id),source_key='fixture:'+trace,kind='model',name='model',
            status='success',duration_ms=5,model_name='actual-model',
            usage={'input_tokens':2,'output_tokens':1})
        self.db.commit()

    def test_unconfirmed_legacy_run_scope_is_explicit(self):
        for index, source in enumerate(('executor_run', 'executor_run_total')):
            record_call(self.db, context=TraceContext(trace_id='e'*32, owner_id='alice', workspace_id=1),
                source_key=f'fixture:run-scope:{index}', kind='run', name='executor_usage',
                status='success', duration_ms=10, usage={'input_tokens':10, 'output_tokens':1}, usage_source=source)
        self.db.commit()
        summary = self.client('alice').get('/api/observability/summary').json()
        self.assertEqual(summary['unconfirmed_run_usage'], 1)
        self.assertEqual(summary['total_tokens'], 22)

    def test_links_check_target_acl_and_attempt_is_visible(self):
        self.seed('a'*32,'alice'); self.seed('b'*32,'bob')
        from models.orchestration import TraceSpan
        own=self.db.query(TraceSpan).filter_by(trace_id='a'*32).one()
        foreign=self.db.query(TraceSpan).filter_by(trace_id='b'*32).one()
        record_call(self.db,context=TraceContext(trace_id='c'*32,owner_id='alice',workspace_id=1,attempt=2),
            source_key='fixture:linked',kind='agent',name='retry',status='success',duration_ms=1,
            links=[{'trace_id':own.trace_id,'span_id':own.id},{'trace_id':foreign.trace_id,'span_id':foreign.id}])
        self.db.commit()
        node=self.client('alice').get('/api/observability/traces/'+'c'*32).json()['nodes'][0]
        self.assertEqual(node['attempt'],2)
        self.assertEqual(node['links'],[{'trace_id':own.trace_id,'span_id':own.id}])

    def test_latency_uses_nearest_rank_for_small_samples(self):
        for index,duration in enumerate((5,9,100)):
            record_call(self.db,context=TraceContext(trace_id='d'*32,owner_id='alice',workspace_id=1),
                source_key=f'fixture:latency:{index}',kind='model',name='model',status='success',duration_ms=duration)
        self.db.commit()
        latency=self.client('alice').get('/api/observability/summary').json()['latency']
        self.assertEqual((latency['p50_ms'],latency['p95_ms'],latency['p99_ms']),(9,100,100))

    def test_owner_isolation_stable_pagination_and_no_foreign_trace_detail(self):
        self.seed('1'*32,'alice'); self.seed('2'*32,'alice'); self.seed('3'*32,'bob')
        client=self.client('alice')
        first=client.get('/api/observability/traces?limit=1&offset=0')
        self.assertEqual(first.status_code,200,first.text)
        second=client.get('/api/observability/traces?limit=1&offset=1').json()
        self.assertEqual(first.json()['total'],2)
        self.assertNotEqual(first.json()['items'][0]['trace_id'],second['items'][0]['trace_id'])
        self.assertEqual(client.get('/api/observability/traces/'+'3'*32).status_code,404)
        self.assertEqual(client.get('/api/observability/traces?offset=-1').status_code,422)

    def test_project_revocation_applies_before_total_and_summary(self):
        project=Project(owner_id='bob',workspace_id=1,name='private',visibility='private')
        self.db.add(project);self.db.flush()
        member=ProjectMember(project_id=project.id,user_id='alice',added_by='bob')
        self.db.add(member);self.db.commit()
        self.seed('4'*32,'alice',project.id)
        client=self.client('alice')
        self.assertEqual(client.get('/api/observability/traces').json()['total'],1)
        self.db.delete(member);self.db.commit()
        self.assertEqual(client.get('/api/observability/traces').json()['total'],0)
        self.assertEqual(client.get('/api/observability/summary').json()['total_tokens'],0)
        self.assertEqual(client.get('/api/observability/traces/'+'4'*32).status_code,404)

    def test_removed_group_member_cannot_read_even_own_trace(self):
        from models.conversation import Conversation
        from models.conversation_member import ConversationMember
        from time_utils import utcnow
        group=Conversation(kind='group',owner_id='alice',agent_id=None,workspace_id=1,title='private group')
        self.db.add(group);self.db.flush()
        member=ConversationMember(conversation_id=group.id,member_kind='user',user_id='alice',role='owner')
        self.db.add(member);self.db.flush()
        record_call(self.db,context=TraceContext(trace_id='5'*32,owner_id='alice',workspace_id=1,
            conversation_id=group.id,group_id=group.id),source_key='fixture:group',kind='tool',
            name='read',status='success',duration_ms=2)
        self.db.commit()
        client=self.client('alice')
        self.assertEqual(client.get('/api/observability/traces').json()['total'],1)
        member.left_at=utcnow();self.db.commit()
        self.assertEqual(client.get('/api/observability/traces').json()['total'],0)

    def test_summary_counts_usage_once_across_dimensions_and_tools_have_no_fake_tokens(self):
        from models.agent import Agent
        project=Project(owner_id='alice',workspace_id=1,name='owned',visibility='private')
        agent=Agent(name='role',owner_id='alice',model_provider='cli',model_name='',api_key_encrypted='')
        self.db.add_all([project,agent]);self.db.flush()
        context=TraceContext(trace_id='6'*32,owner_id='alice',workspace_id=1,project_id=project.id,agent_id=agent.id)
        record_call(self.db,context=context,source_key='fixture:model',kind='model',name='model',
            status='success',duration_ms=5,model_name='provider:actual',usage={'input_tokens':2,'output_tokens':1})
        record_call(self.db,context=context,source_key='fixture:tool',kind='tool',name='read',status='error',duration_ms=9)
        self.db.commit()
        result=self.client('alice').get('/api/observability/summary').json()
        self.assertEqual(result['total_tokens'],3)
        self.assertEqual([result[k][0]['tokens'] for k in ('agents','projects','models')],[3,3,3])
        self.assertEqual(result['tools'][0]['errors'],1)
        self.assertIsNone(result['tools'][0]['tokens'])
        ranked=self.client('alice').get('/api/observability/rankings?dimension=models&limit=1').json()
        self.assertEqual(ranked['total'],1)
        self.assertEqual(ranked['items'][0]['name'],'provider:actual')
