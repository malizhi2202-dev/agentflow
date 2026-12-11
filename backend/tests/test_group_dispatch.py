"""Read-only group routing against actual MySQL; no private decision-model fallback."""
import json
import os
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from models.agent import Agent
from models.decision import DecisionModel
from tests._auth_harness import AuthHarness


class GroupDispatchTests(AuthHarness,unittest.TestCase):
    users=[('alice','member'),('bob','member')]

    def setUp(self):
        super().setUp()
        p=patch.dict(os.environ,{'ENCRYPTION_KEY':'routing-test-master-key-at-least-32-bytes'});p.start();self.addCleanup(p.stop)
        # This suite exercises explicit API model grants. The independently
        # authorized shared-CLI route must not make its ungranted fixtures live.
        p=patch('config.SERVER_SHARED_RUNTIMES_ENABLED',False)
        p.start();self.addCleanup(p.stop)
        self.alice=self.client('alice');self.bob=self.client('bob')
        self.db.add_all(Agent(id=i,owner_id='alice',name=f'Agent {i}',description='Reviews designs' if i==81 else 'Writes proposals',
            runtime='codex',model_provider='cli',model_name='gpt-6-luna',api_key_encrypted='PRIVATE-CREDENTIAL',
            system_prompt='PRIVATE-PROMPT',custom_env={'SECRET':'PRIVATE-ENV'},visibility='private') for i in (81,82,83))
        self.db.commit()
        group=self.alice.post('/api/chat/groups',json={'title':'Routing'}).json();self.gid=group['id'];self.wid=group['workspace_id']
        self.base=f'/api/chat/groups/{self.gid}'
        self.bob_member=self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'}).json()['id']
        self.targets={}
        for aid in (81,82,83):
            self.targets[aid]=self.alice.post(self.base+'/members',json={'member_kind':'agent','agent_id':aid}).json()['id']
            self.alice.put(self.base+f'/agent-grants/{aid}',json={})
        self.connection=self.alice.post('/api/group-model-connections',json={'provider':'openai','api_key':'ROUTING-KEY-NOT-FOR-PROMPT'}).json()['id']
        with patch('services.group_model_connections.model_available',return_value=True):
            for aid in (81,82):
                r=self.alice.put(self.base+f'/agent-model-grants/{aid}',json={'connection_id':self.connection,'model_slug':'test-model','budget_tokens':1000})
                self.assertEqual(r.status_code,200,r.text)
        self.mode('auto');self.serial=0

    def mode(self,mode):
        current=self.alice.get(self.base+'/policy').json()
        self.assertEqual(self.alice.put(self.base+'/policy',json={'mode':mode,'revision':current['revision']}).status_code,200)

    def source(self,content='Please draft a release proposal',client=None,**kwargs):
        self.serial+=1
        r=(client or self.bob).post(self.base+'/messages',json={'content':content,'client_message_id':f'route-{self.serial}',**kwargs})
        self.assertEqual(r.status_code,201,r.text);return r.json()['message']['id']

    def route(self,source,router=81,infer=None,user='bob'):
        from services.group_dispatch import route_group_message
        return route_group_message(self.Session,self.gid,source,{'id':user,'workspace_id':self.wid},routing_agent_id=router,inference=infer)

    def decision(self,**changes):
        return {'intent':'task','candidate_ids':[82],'rule_intent':None,'request_id':None,
            'reason':'Proposal writer matches the request','required_resources':[],**changes}

    def decision_binding(self):
        from models.decision import DecisionModel
        row=DecisionModel(owner_id='alice',name='gemma4:12b',kind='ollama',track='local',
            base_url='http://127.0.0.1:11434',health='healthy',enabled=True,bindings=[])
        self.db.add(row);self.db.commit();self.db.refresh(row)
        policy=self.alice.get(self.base+'/policy').json()
        response=self.alice.put(self.base+'/routing-config',json={
            'policy_revision':policy['revision'],'routing_agent_id':81,'max_route_tokens':512})
        self.assertEqual(response.status_code,200,response.text)
        self.binding_url=f'/api/decision-models/groups/{self.gid}/route-binding'
        response=self.alice.put(self.binding_url,json={'revision':0,'model_id':row.id,'pair_limit':10})
        self.assertEqual(response.status_code,200,response.text)
        return row,response.json()

    def test_explicit_group_decision_binding_does_not_borrow_private_bindings(self):
        row,binding=self.decision_binding()
        self.assertEqual(binding['model_id'],row.id)
        self.assertEqual(binding['pair_limit'],10)
        self.assertNotIn('base_url',binding)
        self.assertNotIn('api_key',json.dumps(binding))
        denied=self.bob.put(self.binding_url,json={'revision':binding['revision'],'model_id':None,'pair_limit':0})
        self.assertIn(denied.status_code,(403,404))
        seen=[]
        def inference(credential,model,payload):
            seen.append(model)
            self.assertEqual(model['decision_binding']['model_id'],row.id)
            self.assertNotIn('decision_binding',payload)
            return self.decision()
        self.assertEqual(self.route(self.source(),infer=inference)['status'],'selected')
        self.assertEqual(len(seen),1)
        self.assertEqual(self.db.get(DecisionModel,row.id).bindings,[])

    def test_group_decision_revocation_during_inference_rejects_result(self):
        row,binding=self.decision_binding()
        def inference(*args):
            response=self.alice.put(self.binding_url,json={
                'revision':binding['revision'],'model_id':None,'pair_limit':10})
            self.assertEqual(response.status_code,200,response.text)
            return self.decision()
        self.assertEqual(self.route(self.source(),infer=inference)['status'],'authorization_changed')

    def test_group_decision_can_be_revoked_when_router_is_unavailable(self):
        row,binding=self.decision_binding()
        self.db.get(Agent,81).status='disabled';self.db.commit()
        response=self.alice.put(self.binding_url,json={
            'revision':binding['revision'],'model_id':None,'pair_limit':0})
        self.assertEqual(response.status_code,200,response.text)
        self.assertIsNone(response.json()['model_id'])

    def test_group_decision_configuration_change_invalidates_snapshot(self):
        row,binding=self.decision_binding()
        def inference(*args):
            self.db.get(DecisionModel,row.id).base_url='http://127.0.0.1:9999'
            self.db.commit()
            return self.decision()
        self.assertEqual(self.route(self.source(),infer=inference)['status'],'authorization_changed')
        denied=self.alice.get(self.binding_url,headers={'X-Workspace-ID':'99999'})
        self.assertEqual(denied.status_code,404)

    def test_group_decision_pair_admission_is_atomic_bounded_and_not_reset(self):
        from concurrent.futures import ThreadPoolExecutor
        from services.decision_pairs import claim_pair
        from models.decision_runtime import GroupDecisionBinding,DecisionPair
        row,binding=self.decision_binding()
        actor={'id':'bob','workspace_id':self.wid}
        sources=[self.source(content=f'Pure route comparison {i}') for i in range(12)]
        args={'conversation_id':self.gid,'revision':binding['revision'],'model_id':row.id}
        def claim(source):return claim_pair(self.Session,args,actor,source,'a'*64,'b'*64)
        with ThreadPoolExecutor(max_workers=4) as workers:
            results=list(workers.map(claim,sources))
        self.assertTrue(all(authorized for authorized,_ in results))
        self.assertEqual(sum(pair_id is not None for _,pair_id in results),10)
        self.assertEqual(claim(sources[0]),(True,None))
        self.db.expire_all()
        self.assertEqual(self.db.get(GroupDecisionBinding,self.gid).pairs_used,10)
        self.assertEqual(self.db.query(DecisionPair).count(),10)
        changed=self.alice.put(self.binding_url,json={
            'revision':binding['revision'],'model_id':row.id,'pair_limit':10})
        self.assertEqual(changed.status_code,200,changed.text)
        self.assertEqual(changed.json()['pairs_used'],10)

    def test_bound_local_route_pairs_only_decisions_and_records_real_provider_usage(self):
        import httpx
        from models.metrics import SessionMetric
        from models.decision_runtime import DecisionInvocation,DecisionPair
        from models.group_request import GroupRequest
        self.decision_binding();source=self.source();calls=[]
        original=httpx.Client
        def handler(request):
            calls.append(request)
            if request.url.port==11434:
                return httpx.Response(200,json={'model':'gemma4:12b','message':{'content':json.dumps(self.decision())},
                    'prompt_eval_count':17,'eval_count':5,'load_duration':4000000})
            return httpx.Response(200,json={'status':'completed','model':'test-model',
                'usage':{'input_tokens':10,'output_tokens':6},'output':[{'type':'message','role':'assistant',
                'content':[{'type':'output_text','text':json.dumps(self.decision())}]}]})
        with patch('services.decision_runtime.httpx.Client',side_effect=lambda *a,**kw:
                original(*a,**{**kw,'transport':httpx.MockTransport(handler)})):
            result=self.route(source)
        self.assertEqual(result['status'],'selected')
        self.assertEqual([r.url.path for r in calls],['/api/chat','/v1/responses'])
        self.db.expire_all()
        metrics=self.db.query(SessionMetric).filter_by(event_kind='model').all()
        self.assertEqual(len(metrics),2)
        self.assertEqual(sorted(m.total_tokens for m in metrics),[16,22])
        self.assertEqual(self.db.query(DecisionInvocation).count(),2)
        self.assertEqual(sorted(d.status for d in self.db.query(DecisionInvocation)),
            ['comparison_valid','selected'])
        pair=self.db.query(DecisionPair).one()
        self.assertTrue(pair.agreement)
        self.assertEqual(pair.status,'complete')
        self.assertEqual(self.db.query(GroupRequest).count(),0)

    def test_group_decision_metadata_commit_failure_preserves_valid_route(self):
        import httpx
        from sqlalchemy.orm import Session
        from models.decision_runtime import DecisionPair
        self.decision_binding();source=self.source();original=httpx.Client
        commit=Session.commit;faults=[]
        def fail_metadata(db):
            if any(isinstance(obj,DecisionPair) and obj.status=='complete' for obj in db.dirty):
                faults.append(True);raise RuntimeError('private metadata failure')
            return commit(db)
        def handler(request):
            if request.url.port==11434:
                return httpx.Response(200,json={'model':'gemma4:12b','message':{'content':json.dumps(self.decision())}})
            return httpx.Response(200,json={'status':'completed','output':[{'type':'message','role':'assistant',
                'content':[{'type':'output_text','text':json.dumps(self.decision())}]}]})
        with patch('services.decision_runtime.httpx.Client',side_effect=lambda *a,**kw:
                original(*a,**{**kw,'transport':httpx.MockTransport(handler)})),patch.object(Session,'commit',fail_metadata):
            result=self.route(source)
        self.assertTrue(faults)
        self.assertEqual(result['status'],'selected')

    def test_specialist_router_and_baseline_receive_identical_closed_label_request(self):
        import httpx
        row,_=self.decision_binding();row.kind='ollama_arch_router';self.db.commit()
        source=self.source();original=httpx.Client;prompts=[]
        def handler(request):
            body=json.loads(request.content)
            if request.url.port==11434:
                prompts.append(body['messages'][0]['content'])
                return httpx.Response(200,json={'message':{'content':'{"route":"agent_82"}'},
                    'prompt_eval_count':30,'eval_count':8})
            prompts.append(body['input'][0]['content'][0]['text'])
            return httpx.Response(200,json={'status':'completed','output':[{'type':'message','role':'assistant',
                'content':[{'type':'output_text','text':'{"route":"agent_82"}'}]}]})
        with patch('services.decision_runtime.httpx.Client',side_effect=lambda *a,**kw:
                original(*a,**{**kw,'transport':httpx.MockTransport(handler)})):
            result=self.route(source)
        self.assertEqual(result['status'],'selected')
        self.assertEqual(result['candidate_ids'],[82])
        self.assertEqual(len(prompts),2);self.assertEqual(prompts[0],prompts[1])
        self.assertIn('<routes>',prompts[0])

    def test_group_decision_claim_refusal_is_authorization_change_and_zero_call(self):
        self.decision_binding();source=self.source()
        with patch('services.decision_pairs.claim_pair',return_value=(False,None)), patch(
                'services.decision_runtime.complete_decision') as provider:
            result=self.route(source)
        self.assertEqual(result['status'],'authorization_changed')
        provider.assert_not_called()

    def test_revocation_between_pair_calls_prevents_second_provider_call(self):
        import httpx
        row,binding=self.decision_binding();source=self.source();original=httpx.Client;calls=[]
        def handler(request):
            calls.append(request)
            if request.url.port==11434:
                response=self.alice.put(self.binding_url,json={
                    'revision':binding['revision'],'model_id':None,'pair_limit':10})
                self.assertEqual(response.status_code,200,response.text)
                return httpx.Response(200,json={'message':{'content':json.dumps(self.decision())}})
            return httpx.Response(200,json={'status':'completed','output':[{'type':'message','role':'assistant',
                'content':[{'type':'output_text','text':json.dumps(self.decision())}]}]})
        with patch('services.decision_runtime.httpx.Client',side_effect=lambda *a,**kw:
                original(*a,**{**kw,'transport':httpx.MockTransport(handler)})):
            result=self.route(source)
        self.assertEqual(result['status'],'authorization_changed')
        self.assertEqual(len(calls),1)
        from models.decision_runtime import DecisionPair,DecisionInvocation
        self.db.expire_all()
        self.assertEqual(self.db.query(DecisionPair).one().status,'authorization_changed')
        self.assertEqual(self.db.query(DecisionInvocation).one().status,'authorization_changed')

    def test_budget_admission_failure_is_not_reported_as_inference_failure(self):
        from services.token_budgets import BudgetDenied
        def denied(*args):
            raise BudgetDenied('private quota detail')
        result=self.route(self.source(),infer=denied)
        self.assertEqual(result['status'],'routing_unavailable')
        self.assertEqual(result['reason_code'],'budget_cumulative')
        self.assertNotIn('private quota detail',json.dumps(result))

    def test_current_candidates_structured_once_and_no_side_effects(self):
        from models.group_request import GroupRequest
        from models.chat_run import ChatRun
        source=self.source();seen=[]
        def inference(credential,model,payload):
            seen.append(payload)
            self.assertEqual(credential,'ROUTING-KEY-NOT-FOR-PROMPT')
            self.assertEqual([row['agent_id'] for row in payload['candidates']],[81,82])
            self.assertNotIn('PRIVATE',json.dumps(payload));self.assertNotIn('ROUTING-KEY',json.dumps(payload))
            return self.decision()
        with patch('services.decision_inference._eligible_model',side_effect=AssertionError('private routing forbidden')):
            result=self.route(source,infer=inference)
        self.assertEqual(result['status'],'selected');self.assertEqual(result['candidate_ids'],[82]);self.assertFalse(result['executable'])
        self.assertEqual(len(seen),1)
        self.assertEqual(self.db.query(GroupRequest).count(),0);self.assertEqual(self.db.query(ChatRun).count(),0)

    def test_human_mentions_mention_only_and_agent_messages_never_infer(self):
        no=lambda *args:self.fail('must not infer')
        source=self.source(client=self.alice,mentions=[self.bob_member])
        self.assertEqual(self.route(source,infer=no,user='alice')['status'],'no_action')
        self.mode('mention_only');source=self.source()
        self.assertEqual(self.route(source,infer=no)['reason_code'],'mention_only')
        from models.message import Message
        row=Message(conversation_id=self.gid,role='agent',agent_id=81,content='Agent text',status='done')
        self.db.add(row);self.db.commit()
        self.assertEqual(self.route(row.id,infer=no)['reason_code'],'non_human_source')

    def test_mention_all_uses_explicit_authorized_nodes_without_router_inference(self):
        from models.message_mention import MessageMention
        from models.group_request import GroupRequest
        with patch('services.group_model_connections.model_available',return_value=True):
            response=self.alice.put(self.base+'/agent-model-grants/83',json={
                'connection_id':self.connection,'model_slug':'test-model','budget_tokens':1000})
            self.assertEqual(response.status_code,200,response.text)
        for mode in ('auto', 'suggest', 'mention_only'):
            self.mode(mode)
            source=self.source(mention_all=True)
            self.db.rollback()
            self.assertGreater(self.db.query(MessageMention).filter_by(message_id=source).count(),0)
            result=self.route(source,infer=lambda *args:self.fail('@all must not infer'))
            self.assertEqual(result['status'],'no_action')
            self.assertEqual(result['reason_code'],'all_mention_pending')
            self.assertEqual(result['candidate_ids'],[])
            self.assertFalse(result['executable'])
            request=self.db.query(GroupRequest).filter_by(source_message_id=source).one()
            from models.chat_run import ChatRun
            self.assertEqual({r.agent_id for r in self.db.query(ChatRun).filter_by(group_request_id=request.id)},
                {81,82,83})

    def test_other_owner_private_metadata_never_reaches_routing_http(self):
        import httpx
        canaries=('ALICE-PRIVATE-NAME-CANARY','ALICE-PRIVATE-DESCRIPTION-CANARY')
        candidate=self.db.query(Agent).filter_by(id=82).one()
        candidate.name,candidate.description=canaries
        self.db.add(Agent(id=84,owner_id='bob',name='BOB-PRIVATE-NAME',description='BOB-PRIVATE-DESCRIPTION',
            runtime='codex',model_provider='cli',model_name='gpt-6-luna',api_key_encrypted='',visibility='private'))
        self.db.commit()
        response=self.alice.put(self.base+'/owner',json={'member_id':self.bob_member})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.bob.post(self.base+'/members',json={'member_kind':'agent','agent_id':84}).status_code,201)
        self.assertEqual(self.bob.put(self.base+'/agent-grants/84',json={}).status_code,200)
        connection=self.bob.post('/api/group-model-connections',json={'provider':'openai','api_key':'BOB-ROUTING-KEY'}).json()['id']
        with patch('services.group_model_connections.model_available',return_value=True):
            response=self.bob.put(self.base+'/agent-model-grants/84',json={
                'connection_id':connection,'model_slug':'test-model','budget_tokens':1000})
            self.assertEqual(response.status_code,200,response.text)
        source=self.source();seen=[];original=httpx.Client
        def handler(request):
            self.assertEqual(str(request.url),'https://api.openai.com/v1/responses')
            self.assertEqual(request.headers['Authorization'],'Bearer BOB-ROUTING-KEY')
            body=json.loads(request.content);seen.append(body)
            self.assertEqual(body['tools'],[]);self.assertEqual(body['tool_choice'],'none')
            self.assertFalse(body['store'])
            return httpx.Response(200,json={'status':'completed','output':[{'type':'message','role':'assistant',
                'content':[{'type':'output_text','text':json.dumps(self.decision())}]}]})
        with patch('services.group_openai_responses.httpx.Client',side_effect=lambda *a,**kw:
                original(*a,**{**kw,'transport':httpx.MockTransport(handler)})):
            result=self.route(source,router=84)
        self.assertEqual(result['status'],'selected');self.assertEqual(len(seen),1)
        wire=json.dumps(seen)
        for canary in (*canaries,'BOB-PRIVATE-NAME','BOB-PRIVATE-DESCRIPTION','PRIVATE-PROMPT','PRIVATE-ENV'):
            self.assertNotIn(canary,wire)
        payload=json.loads(seen[0]['input'][0]['content'][0]['text'])['data']
        self.assertEqual({row['agent_id'] for row in payload['candidates']},{81,82,84})
        for row in payload['candidates']:
            self.assertNotIn('name',row);self.assertNotIn('description',row)

    def test_no_candidates_missing_router_and_upstream_fault_are_explicit(self):
        source=self.source()
        self.assertEqual(self.route(source,router=None)['status'],'routing_not_configured')
        self.assertEqual(self.route(source,router=83)['status'],'router_unavailable')
        self.assertEqual(self.route(source,infer=lambda *args:(_ for _ in ()).throw(RuntimeError('SECRET')))['status'],'routing_unavailable')
        for aid in (81,82):self.alice.delete(self.base+f'/agent-model-grants/{aid}')
        self.assertEqual(self.route(source,infer=lambda *args:self.fail('no candidates'))['status'],'no_candidates')

    def test_chat_ambiguity_invalid_targets_and_resources_do_not_dispatch(self):
        source=self.source('Thanks, received')
        for change,status in (({'intent':'no_action','candidate_ids':[]},'no_action'),
                              ({'candidate_ids':[81,82]},'clarify'),
                              ({'candidate_ids':[999]},'invalid_decision'),
                              ({'intent':'execute_shell'},'invalid_decision'),
                              ({'required_resources':['project']},'needs_resources')):
            with self.subTest(change=change):
                result=self.route(source,infer=lambda *args:self.decision(**change))
                self.assertEqual(result['status'],status);self.assertFalse(result['executable'])
        invalid=self.decision();invalid['scope']={'paths':['/home/alice']}
        self.assertEqual(self.route(source,infer=lambda *args:invalid)['status'],'invalid_decision')

    def test_policy_frozen_and_suggest_requires_confirmation(self):
        source=self.source();self.mode('suggest')
        self.assertEqual(self.route(source,infer=lambda *args:self.fail('stale policy'))['status'],'policy_changed')
        result=self.route(self.source(),infer=lambda *args:self.decision())
        self.assertEqual(result['status'],'awaiting_confirmation');self.assertTrue(result['needs_confirmation'])

    def test_rule_target_rechecked_and_policy_rule_changes_fence_result(self):
        current=self.alice.get(self.base+'/policy').json()
        created=self.alice.post(self.base+'/routing-rules',json={'intent':'draft','target_agent_id':82,'policy_revision':current['revision']}).json()
        source=self.source()
        result=self.route(source,infer=lambda *args:self.decision(candidate_ids=[81],rule_intent='draft'))
        self.assertEqual(result['candidate_ids'],[82]);self.assertEqual(result['rule_id'],created['id'])
        def revoke(*args):
            self.alice.delete(self.base+'/agent-model-grants/82')
            return self.decision(rule_intent='draft')
        self.assertEqual(self.route(source,infer=revoke)['status'],'authorization_changed')
        seen=[]
        def capture(*args):seen.append(args[-1]);return self.decision(candidate_ids=[81],rule_intent='draft')
        result=self.route(source,infer=capture)
        self.assertEqual(seen[0]['rules'],[]);self.assertEqual(result['status'],'invalid_decision')

    def test_membership_rotation_or_source_change_during_inference_discards_result(self):
        source=self.source()
        def rotate(*args):
            self.alice.put(f'/api/group-model-connections/{self.connection}/credential',json={'api_key':'ROTATED-TEST-SECRET'})
            return self.decision()
        self.assertEqual(self.route(source,infer=rotate)['status'],'authorization_changed')
        self.assertEqual(self.alice.delete(self.base+f'/members/{self.bob_member}').status_code,204)
        with self.assertRaises(HTTPException) as caught:self.route(source)
        self.assertEqual(caught.exception.status_code,404)

    def test_other_authors_message_cannot_be_relabelled(self):
        source=self.source(client=self.alice)
        with self.assertRaises(HTTPException) as caught:self.route(source)
        self.assertEqual(caught.exception.status_code,404)

    def test_attachments_wait_and_explicit_suggest_never_calls_router(self):
        import datetime
        from models.conversation_media import ConversationAttachment
        source=self.source()
        self.db.add(ConversationAttachment(id='00000000-0000-0000-0000-000000000001',conversation_id=self.gid,
            message_id=source,uploader_id='bob',filename='notes.pdf',content_type='application/pdf',
            status='uploaded',expires_at=datetime.datetime(2099,1,1)))
        self.db.commit()
        self.assertEqual(self.route(source,infer=lambda *args:self.fail('material must wait'))['status'],'waiting_material')
        self.mode('suggest')
        source=self.source(mentions=[self.targets[81]])
        result=self.route(source,infer=lambda *args:self.fail('explicit never infers'))
        self.assertEqual(result['status'],'awaiting_confirmation');self.assertEqual(result['candidate_ids'],[81])
        self.assertFalse(result['executable'])

    def test_policy_edit_and_member_rejoin_during_call_never_publish_stale_choice(self):
        source=self.source()
        def policy_change(*args):
            self.mode('suggest');return self.decision()
        self.assertEqual(self.route(source,infer=policy_change)['status'],'authorization_changed')
        source=self.source()
        def rejoin(*args):
            self.alice.delete(self.base+f'/members/{self.bob_member}')
            self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'})
            return self.decision()
        self.assertEqual(self.route(source,infer=rejoin)['status'],'authorization_changed')


    def test_existing_request_reply_keeps_confirmation_gate_without_inference(self):
        from models.group_request import GroupRequest
        self.mode('suggest');source=self.source()
        request=GroupRequest(conversation_id=self.gid,source_message_id=source,requester_user_id='bob',
            context_cutoff_message_id=source,status='awaiting_runtime')
        self.db.add(request);self.db.commit();request_id=request.id
        followup=self.source('Add an acceptance checklist',reply_to_message_id=source)
        result=self.route(followup,infer=lambda *args:self.fail('followup belongs to context service'))
        self.assertEqual(result['status'],'followup_pending');self.assertEqual(result['request_id'],request_id)
        self.assertTrue(result['needs_confirmation']);self.assertFalse(result['executable'])


class GroupRoutingInferenceTests(unittest.TestCase):
    def test_group_cli_baseline_disables_native_tools(self):
        from services.decision_inference import infer_group_route
        value={'intent':'no_action','candidate_ids':[],'rule_intent':None,'request_id':None,
            'reason':'Ordinary chat','required_resources':[]}
        with patch('services.cli_provider.CliProvider') as provider:
            provider.return_value.chat.return_value=(json.dumps(value),{})
            self.assertEqual(infer_group_route(None,{'runtime':'codex','model_slug':'fixed',
                'budget_tokens':256},{'source':{'content':'hello'}}),value)
            self.assertTrue(provider.call_args.kwargs.get('inference_only'))

    def test_group_inference_uses_fixed_tool_free_transport_and_strict_schema(self):
        from services.decision_inference import infer_group_route
        result={'intent':'no_action','candidate_ids':[],'rule_intent':None,'request_id':None,
            'reason':'Ordinary chat','required_resources':[]}
        with patch('services.group_openai_responses._invoke',return_value=(json.dumps(result),{})) as invoke:
            self.assertEqual(infer_group_route('credential',{'model_slug':'fixed','budget_tokens':9000},{'source':{'content':'Hi'}}),result)
            key,model,prompt=invoke.call_args.args
            self.assertEqual(model['budget_tokens'],1024);self.assertEqual(model['model_slug'],'fixed')
            self.assertNotIn('credential',prompt)
            self.assertIn('Project IDs and task IDs are not request IDs', prompt)
            self.assertEqual(json.loads(prompt)['schema']['additionalProperties'],False)
        from jsonschema import ValidationError
        with patch('services.group_openai_responses._invoke',return_value=(json.dumps({**result,'command':'shell'}),{})):
            with self.assertRaises(ValidationError):infer_group_route('credential',{'model_slug':'fixed','budget_tokens':10},{})

    def test_group_prompt_size_refuses_before_any_model_call(self):
        from services.decision_inference import infer_group_route
        with patch('services.group_openai_responses._invoke') as invoke:
            with self.assertRaises(ValueError):infer_group_route('credential',{'model_slug':'fixed','budget_tokens':100},{'source':'x'*33000})
            invoke.assert_not_called()
