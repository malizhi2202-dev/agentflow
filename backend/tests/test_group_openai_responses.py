"""Real MySQL scope plus HTTP transport fixture; never calls a paid model."""
import json
import os
import datetime
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from models.agent import Agent
from models.chat_run import ChatRun
from models.message import Message
from services.group_openai_responses import execute_group_response, validate_before_publication
from tests._auth_harness import AuthHarness


class GroupOpenAIResponsesTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        self.key_patch = patch.dict(os.environ, {'ENCRYPTION_KEY': 'T05-2b-test-master-key-32-bytes-long!'}, clear=False)
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)
        super().setUp()
        files = tempfile.TemporaryDirectory(prefix='af_group_run_files_')
        self.addCleanup(files.cleanup)
        root_patch = patch('config.GROUP_ATTACHMENT_UPLOAD_ROOT', files.name)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.alice, self.bob = self.client('alice'), self.client('bob')
        self.db.add(Agent(id=92, owner_id='alice', name='Scoped', runtime='codex',
            model_provider='cli', model_name='gpt-6-luna', api_key_encrypted=''))
        self.db.commit()
        self.gid = self.alice.post('/api/chat/groups', json={'title': 'Scoped group'}).json()['id']
        self.alice.post(f'/api/chat/groups/{self.gid}/members', json={'member_kind': 'user', 'user_id': 'bob'})
        target = self.alice.post(f'/api/chat/groups/{self.gid}/members',
            json={'member_kind': 'agent', 'agent_id': 92}).json()['id']
        self.alice.put(f'/api/chat/groups/{self.gid}/agent-grants/92', json={})
        self.target = target
        self.model_grant_path = f'/api/chat/groups/{self.gid}/agent-model-grants/92'

    def _connection_and_grant(self):
        connection = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': 'fixture-secret-NEVER-ECHO'}).json()
        with patch('services.group_model_connections.model_available', return_value=True):
            granted = self.alice.put(self.model_grant_path, json={
                'connection_id': connection['id'], 'model_slug': 'test-model', 'budget_tokens': 9000})
        self.assertEqual(granted.status_code, 200, granted.text)
        return connection

    def _run(self):
        source = self.bob.post(f'/api/chat/groups/{self.gid}/messages', json={
            'content': 'Write one brief plan', 'client_message_id': 'source',
            'mentions': [self.target]})
        self.assertEqual(source.status_code, 201, source.text)
        self.assertIn('request', source.json())
        run = self.db.query(ChatRun).filter_by(agent_id=92).one()
        run_id = run.id
        self.db.rollback()
        return run_id

    def _http_fixture(self, handler):
        original = httpx.Client
        def client(*args, **kwargs):
            kwargs['transport'] = httpx.MockTransport(handler)
            return original(*args, **kwargs)
        return patch('services.group_openai_responses.httpx.Client', side_effect=client)

    def test_fixed_tool_free_request_and_bounded_answer(self):
        self._connection_and_grant()
        run_id = self._run()
        seen = []
        def handler(request):
            seen.append(request)
            return httpx.Response(200, json={'status': 'completed', 'model': 'actual-model-v2',
                'usage': {'input_tokens': 4, 'output_tokens': 2}, 'output': [
                {'type': 'message', 'role': 'assistant', 'content': [
                    {'type': 'output_text', 'text': 'One brief plan.'}]}]})
        with self._http_fixture(handler):
            answer = execute_group_response(self.Session, run_id)
        self.assertEqual(answer, 'One brief plan.')
        from models.metrics import SessionMetric
        metric = self.db.query(SessionMetric).filter_by(event_kind='model').one()
        self.assertEqual((metric.model_name, metric.total_tokens, metric.conversation_id),
                         ('actual-model-v2', 6, self.gid))
        self.assertEqual(len(seen), 1)
        req = seen[0]
        self.assertEqual(str(req.url), 'https://api.openai.com/v1/responses')
        self.assertEqual(req.method, 'POST')
        self.assertEqual(req.headers['authorization'], 'Bearer fixture-secret-NEVER-ECHO')
        body = json.loads(req.content)
        self.assertEqual(body['model'], 'test-model')
        self.assertEqual(body['tools'], [])
        self.assertEqual(body['tool_choice'], 'none')
        self.assertFalse(body['store'])
        self.assertEqual(body['max_output_tokens'], 8192)
        self.assertEqual(body['input'][0]['content'][0]['text'], 'Write one brief plan')
        self.assertNotIn('fixture-secret', req.content.decode())
        run = self.db.get(ChatRun, run_id)
        self.assertEqual(validate_before_publication(self.db, run_id, run.scope_hash)['run_id'], run_id)

    def test_authorized_shared_codex_uses_cli_without_private_connection(self):
        run_id = self._run()
        with self._http_fixture(lambda request: self.fail('HTTP must not be called')), \
                patch('services.cli_provider.CliProvider.chat', autospec=True, return_value=('shared reply', {})) as chat:
            self.assertEqual(execute_group_response(self.Session, run_id), 'shared reply')
        chat.assert_called_once()
        self.assertTrue(chat.call_args.args[0].inference_only)

    def test_codex_group_can_complete_more_than_seven_bounded_actions(self):
        run_id = self._run()
        replies = [(' {"tool_call":{"name":"get_task","arguments":{"task_id":1}}}', {})] * 8 + [('验收收尾完成。', {})]
        with patch('services.cli_provider.CliProvider.chat', side_effect=replies), \
                patch('services.group_action_tools.catalog_for_run', return_value=[{'name':'get_task'}]), \
                patch('services.group_action_tools.execute_for_run', return_value={'task':{'id':1}}) as execute:
            answer = execute_group_response(self.Session, run_id)
        self.assertIn('验收收尾完成。', answer)
        self.assertEqual(execute.call_count, 8)

    def test_mention_autocreates_once_without_model_and_human_mention_does_not_dispatch(self):
        from models.chat_event import ChatEvent
        from models.group_request import GroupRequest
        from models.conversation_member import ConversationMember
        run_id = self._run()
        run = self.db.get(ChatRun, run_id)
        self.assertEqual(run.status, 'queued')
        self.assertEqual(run.execution_scope_json['model'], None)
        self.db.rollback()
        replay = self.bob.post(f'/api/chat/groups/{self.gid}/messages', json={
            'content': 'Write one brief plan', 'client_message_id': 'source',
            'mentions': [self.target]})
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json()['request']['nodes'][0]['status'], 'queued')
        human = self.db.query(ConversationMember).filter_by(conversation_id=self.gid,
            member_kind='user', user_id='bob').one()
        self.db.rollback()
        sent = self.alice.post(f'/api/chat/groups/{self.gid}/messages', json={
            'content': 'Hello Bob', 'client_message_id': 'human-only', 'mentions': [human.id]})
        self.assertEqual(sent.status_code, 201, sent.text)
        self.assertNotIn('request', sent.json())
        self.db.rollback()
        self.assertEqual(self.db.query(GroupRequest).count(), 1)
        self.assertEqual(self.db.query(ChatRun).count(), 1)
        self.assertEqual(self.db.query(ChatEvent).filter_by(event_type='request.created').count(), 1)

    def test_codex_budget_reserves_final_evidence_handoff_without_extra_action(self):
        run_id = self._run()
        calls = []
        def chat(messages, *args, **kwargs):
            calls.append(len(calls))
            if len(calls) == 25:
                self.assertIn('本轮工具预算已用完', messages[-1]['content'])
                self.assertTrue(any('仅剩6次' in row['content'] for row in messages))
                return ('已核验真实来源；尚未执行状态收尾，保留为后续动作。', {'input_tokens':1,'output_tokens':1})
            return ('{"tool_call":{"name":"get_task","arguments":{"task_id":1}}}', {'input_tokens':1,'output_tokens':1})
        with patch('services.cli_provider.CliProvider.chat', side_effect=chat), \
                patch('services.group_action_tools.catalog_for_run', return_value=[{'name':'get_task'}]), \
                patch('services.group_action_tools.execute_for_run', return_value={'task':{'id':1}}) as execute:
            answer = execute_group_response(self.Session, run_id)
        self.assertIn('尚未执行状态收尾', answer)
        self.assertEqual(execute.call_count, 24)

    def test_attachment_mention_records_blocked_material_without_text_only_execution(self):
        from models.group_request import GroupRequest
        from services.chat_queue import consume_one_queued_group
        uploaded = self.bob.post(f'/api/chat/groups/{self.gid}/attachments', files={
            'file': ('notes.md', b'# context\nEvidence', 'text/markdown')})
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        sent = self.bob.post(f'/api/chat/groups/{self.gid}/messages', json={
            'content': 'Review this attachment', 'client_message_id': 'material',
            'mentions': [self.target], 'attachment_ids': [uploaded.json()['id']]})
        self.assertEqual(sent.status_code, 201, sent.text)
        request = sent.json()['request']
        self.assertEqual(request['status'], 'awaiting_material')
        self.assertEqual(request['nodes'][0]['reason_code'], 'attachment_parse_required')
        self.assertEqual(self.db.get(GroupRequest, request['id']).status, 'awaiting_material')
        self.db.rollback()
        with self._http_fixture(lambda request: self.fail('material must not call the model')), \
                patch('services.cli_provider.CliProvider.chat') as chat:
            self.assertTrue(consume_one_queued_group(self.Session))
        chat.assert_not_called()
        self.db.expire_all()
        prepared = self.db.get(GroupRequest, request['id'])
        self.assertIn('materials', prepared.route_json, prepared.route_json)
        self.assertEqual(prepared.status, 'queued')
        self.assertEqual(prepared.route_json['materials'][0]['coverage'], 'text_only')

    def test_suggest_explicit_agent_waits_for_confirmation_without_model_call(self):
        from services.chat_queue import consume_one_queued_group
        self._connection_and_grant()
        current = self.alice.get(f'/api/chat/groups/{self.gid}/policy').json()
        changed = self.alice.put(f'/api/chat/groups/{self.gid}/policy', json={
            'mode': 'suggest', 'revision': current['revision']})
        self.assertEqual(changed.status_code, 200, changed.text)
        sent = self.bob.post(f'/api/chat/groups/{self.gid}/messages', json={
            'content': 'Draft a plan', 'client_message_id': 'suggest-source',
            'mentions': [self.target]})
        self.assertEqual(sent.status_code, 201, sent.text)
        request = sent.json()['request']
        self.assertEqual(request['status'], 'awaiting_confirmation')
        self.assertEqual(request['nodes'][0]['status'], 'blocked')
        self.assertEqual(request['nodes'][0]['reason_code'], 'confirmation_required')
        with self._http_fixture(lambda request: self.fail('suggest must not call model')):
            self.assertFalse(consume_one_queued_group(self.Session))

    def test_stale_queued_head_is_persistently_failed_and_next_node_advances(self):
        from models.chat_event import ChatEvent
        from services.chat_queue import consume_one_queued_group
        self._connection_and_grant()
        first_id = self._run()
        second = self.bob.post(f'/api/chat/groups/{self.gid}/messages', json={
            'content': 'Second independent plan', 'client_message_id': 'second-source',
            'mentions': [self.target]})
        self.assertEqual(second.status_code, 201, second.text)
        second_id = second.json()['request']['nodes'][0]['id']
        first = self.db.get(ChatRun, first_id)
        self.db.get(Message, first.trigger_message_id).content = 'Edited after admission'
        self.db.commit()
        with self._http_fixture(lambda request: self.fail('stale first node must not call model')):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, first_id).status, 'failed')
        self.assertEqual(self.db.get(ChatRun, second_id).status, 'queued')
        self.assertEqual(self.db.query(ChatEvent).filter_by(event_type='request.node.failed').count(), 1)
        self.db.rollback()
        with self._http_fixture(lambda request: httpx.Response(200, json={
                'status': 'completed', 'output': [{'type': 'message', 'role': 'assistant',
                    'content': [{'type': 'output_text', 'text': 'Second answer'}]}]})):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, second_id).status, 'done')
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.gid, role='agent').count(), 1)

    def test_error_is_redacted_and_revocation_during_http_blocks_result(self):
        connection = self._connection_and_grant()
        run_id = self._run()
        self.db.get(ChatRun,run_id).attempts=1  # Match first worker admission before exercising its retry.
        self.db.commit()
        with self._http_fixture(lambda request: httpx.Response(401, text='PRIVATE upstream detail fixture-secret')):
            with self.assertRaises(HTTPException) as caught:
                execute_group_response(self.Session, run_id)
        self.assertEqual(caught.exception.status_code, 502)
        self.assertNotIn('PRIVATE', caught.exception.detail)
        self.db.get(ChatRun,run_id).attempts+=1  # An explicit retry has a new billable attempt identity.
        self.db.commit()
        def handler(request):
            self.assertEqual(self.alice.delete(f'/api/group-model-connections/{connection["id"]}').status_code, 204)
            return httpx.Response(200, json={'status': 'completed', 'output': [
                {'type': 'message', 'role': 'assistant', 'content': [
                    {'type': 'output_text', 'text': 'Must discard'}]}]})
        with self._http_fixture(handler):
            with self.assertRaises(HTTPException) as caught:
                execute_group_response(self.Session, run_id)
        self.assertEqual(caught.exception.status_code, 409)
        self.db.expire_all()
        with self.assertRaises(HTTPException):
            validate_before_publication(self.db, run_id, self.db.get(ChatRun, run_id).scope_hash)

    def test_tool_output_from_upstream_is_rejected(self):
        self._connection_and_grant()
        run_id = self._run()
        with self._http_fixture(lambda request: httpx.Response(200, json={
                'status': 'completed', 'output': [{'type': 'function_call', 'name': 'read_file'}]})):
            with self.assertRaises(HTTPException) as caught:
                execute_group_response(self.Session, run_id)
        self.assertEqual(caught.exception.status_code, 502)

    def test_reasoning_metadata_is_ignored_and_never_returned(self):
        self._connection_and_grant()
        run_id = self._run()
        with self._http_fixture(lambda request: httpx.Response(200, json={
                'status': 'completed', 'output': [
                    {'type': 'reasoning', 'summary': [{'type': 'summary_text', 'text': 'HIDDEN THINKING'}]},
                    {'type': 'message', 'role': 'assistant', 'content': [
                        {'type': 'output_text', 'text': 'Safe answer'}]}]})):
            answer = execute_group_response(self.Session, run_id)
        self.assertEqual(answer, 'Safe answer')
        self.assertNotIn('HIDDEN', answer)

    def test_model_grant_reauthorization_invalidates_frozen_scope(self):
        from services.group_execution_scope import validate_group_execution_scope
        connection = self._connection_and_grant()
        run_id = self._run()
        run = self.db.get(ChatRun, run_id)
        frozen = run.execution_scope_json['model']
        self.assertEqual(frozen['connection_id'], connection['id'])
        self.assertEqual(frozen['model_slug'], 'test-model')
        self.db.rollback()
        self.assertEqual(self.alice.delete(self.model_grant_path).status_code, 204)
        with patch('services.group_model_connections.model_available', return_value=True):
            regranted = self.alice.put(self.model_grant_path, json={
                'connection_id': connection['id'], 'model_slug': 'test-model', 'budget_tokens': 9000})
        self.assertEqual(regranted.status_code, 200, regranted.text)
        self.assertGreater(regranted.json()['version'], frozen['grant_version'])
        self.db.expire_all()
        with self.assertRaises(HTTPException):
            validate_group_execution_scope(self.db, self.db.get(ChatRun, run_id))

    def test_group_queue_publishes_agent_reply_and_event_in_one_transaction(self):
        from models.chat_event import ChatEvent
        from models.group_request import GroupRequest
        from services.chat_queue import consume_one_queued_group, consume_one_queued_chat
        self._connection_and_grant()
        run_id = self._run()
        self.assertEqual(self.db.get(ChatRun, run_id).status, 'queued')
        self.db.rollback()
        self.assertFalse(consume_one_queued_chat(self.Session))
        with self._http_fixture(lambda request: httpx.Response(200, json={
                'status': 'completed', 'output': [{'type': 'message', 'role': 'assistant',
                    'content': [{'type': 'output_text', 'text': 'A concrete plan.'}]}]})):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        run = self.db.get(ChatRun, run_id)
        self.assertEqual(run.status, 'done')
        self.assertEqual(self.db.get(GroupRequest, run.group_request_id).status, 'done')
        message = self.db.get(Message, run.agent_message_id)
        self.assertEqual((message.role, message.agent_id, message.content), ('agent', 92, 'A concrete plan.'))
        self.assertEqual(message.reply_to_message_id, run.trigger_message_id)
        self.assertEqual(self.db.query(ChatEvent).filter_by(conversation_id=self.gid,
            event_type='message.created').count(), 2)
        self.assertEqual(self.db.query(ChatEvent).filter_by(conversation_id=self.gid,
            event_type='request.node.done').count(), 1)
        self.db.rollback()
        self.assertFalse(consume_one_queued_group(self.Session))

    def test_group_queue_discards_response_after_connection_revocation(self):
        from models.chat_event import ChatEvent
        from services.chat_queue import consume_one_queued_group
        connection = self._connection_and_grant()
        run_id = self._run()
        def handler(request):
            self.assertEqual(self.alice.delete(f'/api/group-model-connections/{connection["id"]}').status_code, 204)
            return httpx.Response(200, json={'status': 'completed', 'output': [
                {'type': 'message', 'role': 'assistant', 'content': [
                    {'type': 'output_text', 'text': 'Private stale answer'}]}]})
        with self._http_fixture(handler):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        run = self.db.get(ChatRun, run_id)
        self.assertEqual(run.status, 'failed')
        self.assertIsNone(run.agent_message_id)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.gid,
            role='agent').count(), 0)
        event = self.db.query(ChatEvent).filter_by(conversation_id=self.gid,
            event_type='request.node.failed').one()
        self.assertEqual(event.payload['reason_code'], 'scope_changed')

    def test_expired_running_lease_is_failed_without_model_replay(self):
        from services.chat_queue import consume_one_queued_group
        from time_utils import utcnow
        self._connection_and_grant()
        run_id = self._run()
        run = self.db.get(ChatRun, run_id)
        run.status = 'running'
        run.lease_owner = 'dead-process'
        run.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
        self.db.commit()
        with self._http_fixture(lambda request: self.fail('expired run must not call model')):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        run = self.db.get(ChatRun, run_id)
        self.assertEqual(run.status, 'failed')
        self.assertIsNone(run.agent_message_id)
        self.assertFalse(consume_one_queued_group(self.Session))
