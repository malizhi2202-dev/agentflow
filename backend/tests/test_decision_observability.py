import json
import unittest
from tests._auth_harness import AuthHarness
from services.observability import TraceContext, record_call
from models.decision_runtime import DecisionInvocation
from models.project import Project, ProjectMember


class DecisionObservabilityTests(AuthHarness, unittest.TestCase):
    users=[('alice','member'),('bob','member')]

    def setUp(self):
        super().setUp()
        with open(self.users_file,encoding='utf-8') as f:data=json.load(f)
        for user in data['users']:user['custom_permissions']=['project:read']
        with open(self.users_file,'w',encoding='utf-8') as f:json.dump(data,f)

    def seed(self,key,owner='alice',project_id=None,tokens=True):
        record_call(self.db,context=TraceContext(trace_id=key.zfill(32),owner_id=owner,workspace_id=1,
            project_id=project_id),source_key=key,kind='model',name='router',status='success',
            duration_ms=25,model_name='arch-router:1.5b',usage={'input_tokens':10,'output_tokens':2} if tokens else None)
        self.db.flush()
        self.db.add(DecisionInvocation(source_key=key,purpose='route',provider='ollama',input_sha256='a'*64,
            status='selected',stage='primary',load_ms=None));self.db.commit()

    def test_acl_before_totals_pagination_and_actual_usage(self):
        self.seed('1');self.seed('2');self.seed('3','bob')
        client=self.client('alice')
        first=client.get('/api/observability/decisions?limit=1').json()
        self.assertEqual(first['total'],2)
        self.assertEqual(first['summary']['total_tokens'],24)
        self.assertEqual(first['summary']['calls'],2)
        second=client.get('/api/observability/decisions?limit=1&offset=1').json()
        self.assertNotEqual(first['items'][0]['source_key'],second['items'][0]['source_key'])
        self.assertEqual(client.get('/api/observability/decisions?limit=101').status_code,422)
        self.assertEqual(client.get('/api/observability/decisions?model_name=missing').json()['total'],0)

    def test_project_revocation_and_unknown_usage(self):
        p=Project(owner_id='bob',workspace_id=1,name='private',visibility='private');self.db.add(p);self.db.flush()
        member=ProjectMember(project_id=p.id,user_id='alice',added_by='bob');self.db.add(member);self.db.commit()
        self.seed('4',project_id=p.id,tokens=False)
        response=self.client('alice').get('/api/observability/decisions').json()
        self.assertIsNone(response['items'][0]['total_tokens'])
        self.assertEqual(response['summary']['unknown_usage'],1)
        self.db.delete(member);self.db.commit()
        self.assertEqual(self.client('alice').get('/api/observability/decisions').json()['total'],0)

    def test_project_includes_visible_precreation_group_calls_without_rewriting_origin(self):
        from models.conversation import Conversation
        from models.conversation_member import ConversationMember
        from models.metrics import SessionMetric
        p=Project(owner_id='bob',workspace_id=1,name='linked',visibility='private')
        self.db.add(p);self.db.flush()
        member=ProjectMember(project_id=p.id,user_id='alice',added_by='bob')
        group=Conversation(kind='group',owner_id='alice',workspace_id=1,project_id=p.id)
        self.db.add_all([member,group]);self.db.flush()
        membership=ConversationMember(conversation_id=group.id,member_kind='user',user_id='alice',role='owner')
        self.db.add(membership);self.db.commit()
        self.seed('abc')
        metric=self.db.query(SessionMetric).filter_by(source_key='abc').one()
        metric.conversation_id=group.id;self.db.commit()
        result=self.client('alice').get(f'/api/observability/decisions?project_id={p.id}').json()
        self.assertEqual(result['total'],1)
        self.assertIsNone(result['items'][0]['project_id'])
        self.assertEqual(result['items'][0]['project_association'],'current_group_link')
        self.assertEqual(result['items'][0]['related_project_id'],p.id)
        self.db.delete(membership);self.db.commit()
        self.assertEqual(self.client('alice').get(f'/api/observability/decisions?project_id={p.id}').json()['total'],0)
        self.db.add(ConversationMember(conversation_id=group.id,member_kind='user',user_id='alice',role='owner'))
        self.db.delete(member);self.db.commit()
        self.assertEqual(self.client('alice').get(f'/api/observability/decisions?project_id={p.id}').json()['total'],0)

    def test_pair_statistics_keep_negative_cost_and_unknown_quality(self):
        from models.decision_runtime import DecisionPair
        from models.conversation import Conversation
        from models.conversation_member import ConversationMember
        from models.message import Message
        group=Conversation(kind='group',owner_id='alice',workspace_id=1,title='pair')
        self.db.add(group);self.db.flush()
        self.db.add(ConversationMember(conversation_id=group.id,member_kind='user',user_id='alice',role='owner'))
        message=Message(conversation_id=group.id,role='user',content='question')
        self.db.add(message);self.db.flush()
        self.seed('5');self.seed('6')
        for key in ('5','6'):self.db.get(DecisionInvocation,key).pair_id='p'
        pair=DecisionPair(id='p',conversation_id=group.id,source_message_id=message.id,owner_id='alice',
            workspace_id=1,binding_revision=1,input_sha256='a'*64,candidate_version='b'*64,status='complete',
            candidate_keys=['5','6','6'],baseline_key='6',agreement=True)
        self.db.add(pair);self.db.commit()
        result=self.client('alice').get('/api/observability/decisions').json()
        self.assertEqual(result['pairs']['items'][0]['token_delta'],-12)
        self.assertIsNone(result['pairs']['items'][0]['correct'])
        self.assertEqual(result['pairs']['summary']['known_token_pairs'],1)
        self.assertEqual(result['pairs']['summary']['token_delta'],-12)
        self.db.query(ConversationMember).filter_by(conversation_id=group.id).delete();self.db.commit()
        self.assertEqual(self.client('alice').get('/api/observability/decisions').json()['pairs']['total'],0)
