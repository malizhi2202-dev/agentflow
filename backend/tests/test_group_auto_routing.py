"""Configured no-mention routing is durable and never borrows CLI credentials."""
import os
import datetime
import unittest
from unittest.mock import patch

import httpx

from models.agent import Agent
from models.group_route_job import GroupRouteJob
from models.group_request import GroupRequest
from models.chat_run import ChatRun
from models.message import Message
from tests._auth_harness import AuthHarness


class GroupAutoRoutingTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def test_receipts_do_not_echo_retrieved_corpora_or_task_bodies(self):
        import json
        from services.group_openai_responses import _receipt_summary
        receipts = [{'tool':'list_knowledge','result':{'retrieved_context':'资料'*50000,
            'source_manifest':[{'source_id':9}]}},
            {'tool':'create_task','result':{'task':{'id':99,'status':'todo','description':'正文'*50000},
                'run':{'run_id':'actual-run','status':'queued'}}}]
        result = _receipt_summary(receipts)
        self.assertLess(len(result.encode('utf-8')), 2000)
        self.assertEqual(json.loads(result)[1]['result']['run']['run_id'], 'actual-run')
        self.assertNotIn('资料', result)

    def setUp(self):
        key_patch = patch.dict(os.environ, {'ENCRYPTION_KEY': 'T07-3-test-master-key-32-bytes-long!'}, clear=False)
        key_patch.start(); self.addCleanup(key_patch.stop)
        super().setUp()
        self.alice, self.bob = self.client('alice'), self.client('bob')
        self.db.add_all(Agent(id=i, owner_id='alice', name=f'Agent {i}', runtime='codex',
            model_provider='cli', model_name='gpt-6-luna', api_key_encrypted='') for i in (93, 94))
        self.db.commit()
        self.gid = self.alice.post('/api/chat/groups', json={'title': 'Auto routing'}).json()['id']
        self.base = f'/api/chat/groups/{self.gid}'
        self.human = self.alice.post(self.base+'/members', json={
            'member_kind': 'user', 'user_id': 'bob'}).json()['id']
        self.agents = {}
        for agent_id in (93, 94):
            self.agents[agent_id] = self.alice.post(self.base+'/members', json={
                'member_kind': 'agent', 'agent_id': agent_id}).json()['id']
            self.alice.put(self.base+f'/agent-grants/{agent_id}', json={})
        current = self.alice.get(self.base+'/policy').json()
        self.alice.put(self.base+'/policy', json={'mode': 'auto', 'revision': current['revision']})

    def _model_grants(self):
        connection = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': 'fixture-auto-route-secret'}).json()
        with patch('services.group_model_connections.model_available', return_value=True):
            for agent_id in (93, 94):
                response = self.alice.put(self.base+f'/agent-model-grants/{agent_id}', json={
                    'connection_id': connection['id'], 'model_slug': 'test-model', 'budget_tokens': 512})
                self.assertEqual(response.status_code, 200, response.text)
        return connection

    def _send(self, key, **extra):
        return self.bob.post(self.base+'/messages', json={
            'content': 'Please draft a plan', 'client_message_id': key, **extra})

    def _configure(self, *, mode='auto', budget=256):
        self._model_grants()
        current = self.alice.get(self.base+'/routing-config').json()
        if current['mode'] != mode:
            changed = self.alice.put(self.base+'/policy', json={
                'mode': mode, 'revision': current['revision']})
            self.assertEqual(changed.status_code, 200, changed.text)
            current = self.alice.get(self.base+'/routing-config').json()
        configured = self.alice.put(self.base+'/routing-config', json={
            'policy_revision': current['revision'], 'routing_agent_id': 93,
            'max_route_tokens': budget})
        self.assertEqual(configured.status_code, 200, configured.text)

    def _decision(self, **changes):
        return {'intent': 'task', 'candidate_ids': [94], 'rule_intent': None,
            'request_id': None, 'reason': 'Agent 94 writes plans', 'required_resources': [], **changes}

    def test_shared_codex_router_requires_chat_grant_and_obeys_revocation(self):
        from services.group_auto_routing import _router_eligible
        from models.conversation import Conversation
        actor = {'id': 'alice', 'workspace_id': 1}
        with patch('services.group_execution_scope.group_runtime_available', return_value=True):
            conversation = self.db.get(Conversation, self.gid)
            self.assertTrue(_router_eligible(self.db, conversation, actor, 93, 256))
            self.assertFalse(_router_eligible(self.db, conversation, actor, 93, 1025))
            self.db.rollback()
            response = self.alice.delete(self.base + '/agent-grants/93')
            self.assertEqual(response.status_code, 204, response.text)
            self.assertFalse(_router_eligible(self.db, self.db.get(Conversation, self.gid), actor, 93, 256))

    def test_unconfigured_is_persisted_then_configured_new_message_queues_once(self):
        current = self.alice.get(self.base+'/routing-config')
        self.assertEqual(current.status_code, 200, current.text)
        self.assertIsNone(current.json()['routing_agent_id'])
        first = self._send('unconfigured')
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(first.json()['route_job']['status'], 'awaiting_config')
        self.assertEqual(self.db.query(GroupRouteJob).count(), 1)
        self.assertEqual(self.db.query(GroupRequest).count(), 0)
        self._model_grants()
        config = self.alice.put(self.base+'/routing-config', json={
            'policy_revision': current.json()['revision'],
            'routing_agent_id': 93, 'max_route_tokens': 256})
        self.assertEqual(config.status_code, 200, config.text)
        self.assertTrue(config.json()['target_available'])
        self.assertEqual(self.bob.put(self.base+'/routing-config', json={
            'policy_revision': config.json()['revision'], 'routing_agent_id': 93,
            'max_route_tokens': 256}).status_code, 403)
        self.assertEqual(self.alice.put(self.base+'/routing-config', json={
            'policy_revision': config.json()['revision'], 'routing_agent_id': 93,
            'max_route_tokens': 513}).status_code, 409)
        second = self._send('configured')
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(second.json()['route_job']['status'], 'queued')
        replay = self._send('configured')
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json()['route_job']['id'], second.json()['route_job']['id'])
        self.assertEqual(self.db.query(GroupRouteJob).count(), 2)
        self.assertEqual(self.db.query(GroupRequest).count(), 0)
        human = self.alice.post(self.base+'/messages', json={
            'content': 'Please draft a plan', 'client_message_id': 'human',
            'mentions': [self.human]})
        self.assertEqual(human.status_code, 201, human.text)
        self.assertNotIn('route_job', human.json())
        explicit = self._send('explicit', mentions=[self.agents[94]])
        self.assertEqual(explicit.status_code, 201, explicit.text)
        self.assertIn('request', explicit.json())
        self.assertNotIn('route_job', explicit.json())
        self.assertEqual(self.db.query(GroupRouteJob).count(), 2)
        self.assertEqual(self.db.query(GroupRequest).count(), 1)

    def test_configured_no_at_routes_once_then_agent_replies(self):
        from services.chat_queue import consume_one_auto_route, consume_one_queued_group
        self._configure()
        sent = self._send('auto-positive')
        self.assertEqual(sent.status_code, 201, sent.text)
        job_id = sent.json()['route_job']['id']
        seen = []
        def infer(credential, model, payload):
            seen.append((credential, model, payload))
            return self._decision()
        self.assertTrue(consume_one_auto_route(self.Session, inference=infer))
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][1]['budget_tokens'], 256)
        self.assertEqual([row['agent_id'] for row in seen[0][2]['candidates']], [93, 94])
        self.db.expire_all()
        job = self.db.get(GroupRouteJob, job_id)
        self.assertEqual(job.status, 'dispatched')
        request = self.db.query(GroupRequest).filter_by(source_message_id=sent.json()['message']['id']).one()
        run = self.db.query(ChatRun).filter_by(group_request_id=request.id).one()
        self.assertEqual((run.agent_id, run.status, run.caller_user_id), (94, 'queued', 'bob'))
        import json
        from models.orchestration import TraceSpan
        context = run.trace_context_json
        self.assertIsInstance(context, dict)
        route_span = self.db.get(TraceSpan, context['parent_span_id'])
        self.assertEqual(route_span.name, 'group_route')
        self.assertEqual(route_span.trace_id, context['trace_id'])
        self.assertEqual(context['agent_id'], 94)
        self.assertEqual(route_span.agent_id, 93)
        self.db.rollback()
        original = httpx.Client
        with patch('services.group_openai_responses.httpx.Client', side_effect=lambda *a, **kw:
                original(*a, **{**kw, 'transport': httpx.MockTransport(lambda request: httpx.Response(200,
                    json={'status': 'completed', 'output': [{'type': 'message', 'role': 'assistant',
                        'content': [{'type': 'output_text', 'text': 'Here is the plan'}]}]}))})):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        run = self.db.get(ChatRun, run.id)
        self.assertEqual(run.status, 'done')
        self.assertEqual(self.db.get(Message, run.agent_message_id).content, 'Here is the plan')
        agent_span = self.db.query(TraceSpan).filter_by(trace_id=context['trace_id'], name='group_agent').one()
        self.assertEqual(agent_span.parent_span_id, route_span.id)
        self.db.rollback()
        self.assertFalse(consume_one_auto_route(self.Session, inference=lambda *a: self.fail('duplicate routing')))

    def test_linked_project_is_retained_by_route_and_reply_context(self):
        from services.chat_queue import consume_one_auto_route
        from models.project import Project
        from models.conversation import Conversation
        from models.orchestration import TraceSpan
        self._configure()
        project = Project(owner_id='bob', workspace_id=1, name='Linked QA', visibility='public')
        self.db.add(project); self.db.flush()
        self.db.get(Conversation, self.gid).project_id = project.id
        self.db.commit()
        sent = self._send('linked-project-context')
        self.assertEqual(sent.status_code, 201, sent.text)
        self.assertTrue(consume_one_auto_route(self.Session, inference=lambda *args:self._decision()))
        self.db.expire_all()
        request = self.db.query(GroupRequest).filter_by(source_message_id=sent.json()['message']['id']).one()
        run = self.db.query(ChatRun).filter_by(group_request_id=request.id).one()
        self.assertEqual(run.trace_context_json['project_id'], project.id)
        parent = self.db.get(TraceSpan, run.trace_context_json['parent_span_id'])
        self.assertEqual(parent.project_id, project.id)

    def test_router_unpacks_response_text_and_usage(self):
        import json
        from services.decision_inference import infer_group_route
        decision = self._decision()
        with patch('services.group_openai_responses._invoke', return_value=(json.dumps(decision), {'input_tokens': 4})):
            result = infer_group_route('fixture', {'model_slug': 'test', 'budget_tokens': 256}, {})
        self.assertEqual(result, decision)

    def test_followup_routes_with_bounded_same_group_goal_context(self):
        from services.group_dispatch import route_group_message
        self._configure()
        goal = self._send('context-goal', content='Create a new multi-agent question answering project').json()['message']
        followup = self._send('context-continue', content='Continue the previous goal').json()['message']
        seen = []
        result = route_group_message(self.Session, self.gid, followup['id'],
            {'id': 'bob', 'workspace_id': 1}, routing_agent_id=93, routing_budget_tokens=256,
            inference=lambda credential, model, payload: (seen.append(payload) or self._decision()))
        self.assertEqual(result['status'], 'selected')
        self.assertEqual(seen[0]['recent_group_messages'], [{'message_id': goal['id'], 'role': 'user', 'content': goal['content']}])

    def test_suggest_waits_for_original_author_confirmation(self):
        from services.chat_queue import consume_one_auto_route
        self._configure(mode='suggest')
        sent = self._send('suggest-positive')
        job_id = sent.json()['route_job']['id']
        self.assertTrue(consume_one_auto_route(self.Session, inference=lambda *a: self._decision()))
        job = self.bob.get(self.base+f'/routing-jobs/{job_id}')
        self.assertEqual(job.status_code, 200, job.text)
        self.assertEqual(job.json()['status'], 'awaiting_confirmation')
        recovered = self.bob.get(self.base+'/routing-jobs', params={'status': 'awaiting_confirmation'})
        self.assertEqual(recovered.status_code, 200, recovered.text)
        self.assertEqual([item['id'] for item in recovered.json()['items']], [job_id])
        self.assertEqual(recovered.json()['items'][0]['requester_user_id'], 'bob')
        self.assertNotIn('"reason":', recovered.text)
        self.assertEqual(self.db.query(GroupRequest).count(), 0)
        revision = job.json()['policy_revision']
        body = {'policy_revision': revision}
        self.assertEqual(self.alice.post(self.base+f'/routing-jobs/{job_id}/confirm', json=body).status_code, 403)
        self.assertEqual(self.bob.post(self.base+f'/routing-jobs/{job_id}/confirm',
            json={'policy_revision': revision+1}).status_code, 409)
        confirmed = self.bob.post(self.base+f'/routing-jobs/{job_id}/confirm', json=body)
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        self.assertEqual(confirmed.json()['request']['nodes'][0]['agent_id'], 94)
        self.assertEqual(confirmed.json()['request']['nodes'][0]['status'], 'queued')
        replay = self.bob.post(self.base+f'/routing-jobs/{job_id}/confirm', json=body)
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(self.db.query(GroupRequest).count(), 1)

    def test_no_action_and_config_change_never_dispatch(self):
        from services.chat_queue import consume_one_auto_route
        self._configure()
        ordinary = self._send('ordinary')
        self.assertTrue(consume_one_auto_route(self.Session, inference=lambda *a:
            self._decision(intent='no_action', candidate_ids=[])))
        self.assertEqual(self.bob.get(self.base+f'/routing-jobs/{ordinary.json()["route_job"]["id"]}').json()['status'], 'no_action')
        self.assertEqual(self.db.query(GroupRequest).count(), 0)
        stale = self._send('stale')
        current = self.alice.get(self.base+'/policy').json()
        self.alice.put(self.base+'/policy', json={'mode': 'mention_only', 'revision': current['revision']})
        self.assertTrue(consume_one_auto_route(self.Session, inference=lambda *a: self.fail('stale job must not call model')))
        self.assertEqual(self.bob.get(self.base+f'/routing-jobs/{stale.json()["route_job"]["id"]}').json()['status'], 'authorization_changed')
        self.assertEqual(self.db.query(GroupRequest).count(), 0)

    def test_migration_206_reentry_and_data_preserving_down(self):
        from migrations import m206_group_auto_routing, DOWN, RollbackNotSupported
        conn = self.engine.raw_connection()
        try:
            m206_group_auto_routing(conn, 'mysql')
            m206_group_auto_routing(conn, 'mysql')
            cursor = conn.cursor()
            try:
                cursor.execute('SHOW INDEX FROM group_route_jobs')
                self.assertIn('ux_group_route_jobs_source', {row[2] for row in cursor.fetchall()})
            finally:
                cursor.close()
            sent = self._send('migration-job')
            self.assertEqual(sent.status_code, 201, sent.text)
            with self.assertRaises(RollbackNotSupported):
                DOWN['206_group_auto_routing'](conn, 'mysql')
        finally:
            conn.close()

    def test_expired_route_lease_never_replays_model_call(self):
        from services.chat_queue import consume_one_auto_route
        from time_utils import utcnow
        self._configure()
        sent = self._send('route-crash')
        job = self.db.get(GroupRouteJob, sent.json()['route_job']['id'])
        job.status, job.lease_owner = 'running', 'dead-worker'
        job.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
        self.db.commit()
        self.assertTrue(consume_one_auto_route(self.Session,
            inference=lambda *a: self.fail('expired route must not call paid model')))
        self.db.expire_all()
        self.assertEqual(self.db.get(GroupRouteJob, job.id).status, 'interrupted_no_replay')
        self.assertEqual(self.db.query(GroupRequest).count(), 0)
