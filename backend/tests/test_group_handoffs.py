"""Structured, bounded Agent handoffs on a disposable real MySQL schema."""
import json
import os
import unittest
from unittest.mock import patch
import httpx

from models.agent import Agent
from models.chat_run import ChatRun
from models.message import Message
from tests._auth_harness import AuthHarness


class GroupHandoffTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        key_patch = patch.dict(os.environ, {'ENCRYPTION_KEY': 'T06-1-test-master-key-32-bytes-long!'}, clear=False)
        key_patch.start(); self.addCleanup(key_patch.stop)
        super().setUp()
        self.alice, self.bob = self.client('alice'), self.client('bob')
        self.db.add_all(Agent(id=91+i, owner_id='alice', name=f'Handoff {i}', runtime='codex',
            model_provider='cli', model_name='gpt-6-luna', api_key_encrypted='') for i in (1, 2))
        self.db.commit()
        self.gid = self.alice.post('/api/chat/groups', json={'title': 'Handoffs'}).json()['id']
        self.base = f'/api/chat/groups/{self.gid}'
        self.alice_member = self.alice.get(self.base+'/members').json()[0]['id']
        self.bob_member = self.alice.post(self.base+'/members', json={
            'member_kind': 'user', 'user_id': 'bob'}).json()['id']
        self.agent_members = {}
        for aid in (92, 93):
            self.agent_members[aid] = self.alice.post(self.base+'/members', json={
                'member_kind': 'agent', 'agent_id': aid}).json()['id']
            self.assertEqual(self.alice.put(self.base+f'/agent-grants/{aid}', json={}).status_code, 200)
        connection = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': 'fixture-handoff-secret'}).json()
        with patch('services.group_model_connections.model_available', return_value=True):
            for aid in (92, 93):
                granted = self.alice.put(self.base+f'/agent-model-grants/{aid}', json={
                    'connection_id': connection['id'], 'model_slug': 'test-model', 'budget_tokens': 256})
                self.assertEqual(granted.status_code, 200, granted.text)
        source = self.bob.post(self.base+'/messages', json={
            'content': 'Prepare a plan', 'client_message_id': 'root-source',
            'mentions': [self.agent_members[92]]})
        self.assertEqual(source.status_code, 201, source.text)
        self.request_id = source.json()['request']['id']
        self.parent_id = self.db.query(ChatRun.id).filter_by(group_request_id=self.request_id,
            agent_id=92).scalar()
        self.db.rollback()

    def _consume(self, answer):
        from services.group_run_worker import consume_one_queued_group
        with patch('services.group_run_worker.execute_group_response', return_value=answer):
            self.assertTrue(consume_one_queued_group(self.Session))

    def test_agent_help_creates_child_then_answer_resumes_root_caller(self):
        from services.observability import chat_context, record_call
        context=chat_context(self.Session,run_id=self.parent_id)
        root=record_call(self.db,context=context,source_key=f'chat-run-v2:{self.parent_id}:attempt:0:agent',
            kind='agent',name='parent',status='success',duration_ms=1)
        self.db.commit()
        action = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'help-1',
            'target_agent_id': 93, 'question': 'Check the risks'}, separators=(',', ':'))
        self._consume(action)
        from models.group_run_handoff import GroupRunHandoff
        self.db.expire_all()
        handoff = self.db.query(GroupRunHandoff).one()
        self.assertEqual(handoff.kind, 'agent_help')
        self.assertEqual(handoff.status, 'waiting_help')
        child = self.db.get(ChatRun, handoff.child_run_id)
        self.assertEqual(child.caller_user_id, 'bob')
        self.assertEqual(child.agent_id, 93)
        self.assertEqual(child.status, 'queued')
        from models.orchestration import TraceSpan
        self.assertIsNotNone(child.trace_context_json)
        dispatch = self.db.get(TraceSpan, child.trace_context_json['parent_span_id'])
        self.assertEqual(dispatch.span_type, 'dispatch')
        self.assertEqual(dispatch.name, 'agent_help')
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'waiting_help')
        self.db.rollback()
        self._consume('Risks are low')
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'queued')
        returned=self.db.query(TraceSpan).filter_by(source_key=f'handoff:{handoff.id}:return').one()
        self.assertEqual(json.loads(returned.links_json),[{'trace_id':context.trace_id,'span_id':root['span_id']}])
        child_answer = self.db.get(Message, self.db.get(ChatRun, handoff.child_run_id).agent_message_id)
        self.assertEqual(child_answer.reply_to_message_id, handoff.question_message_id)
        from services.group_openai_responses import _snapshot
        with self.Session() as db:
            _, input_text = _snapshot(db, self.parent_id)
        self.assertIn('Risks are low', input_text)
        self._consume('Final plan')
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'done')
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.gid,
            role='agent', content='Final plan').count(), 1)
        self.assertEqual(self.db.get(Message, self.db.get(ChatRun, self.parent_id).agent_message_id
            ).reply_to_message_id, child_answer.id)

    def test_ask_member_only_target_reply_resumes_and_plain_text_does_not_delegate(self):
        action = json.dumps({'agentflow_action': 'ask_member', 'action_id': 'ask-1',
            'target_user_id': 'alice', 'question': 'Which deadline?'}, separators=(',', ':'))
        self._consume(action)
        from models.group_run_handoff import GroupRunHandoff
        self.db.expire_all()
        handoff = self.db.query(GroupRunHandoff).one()
        ask_id = handoff.question_message_id
        self.assertEqual(handoff.status, 'waiting_member')
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'waiting_member')
        wrong = self.bob.post(self.base+'/messages', json={'content': 'Tomorrow',
            'client_message_id': 'wrong-answer', 'reply_to_message_id': ask_id})
        self.assertEqual(wrong.status_code, 201, wrong.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'waiting_member')
        right = self.alice.post(self.base+'/messages', json={'content': 'Friday',
            'client_message_id': 'right-answer', 'reply_to_message_id': ask_id})
        self.assertEqual(right.status_code, 201, right.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'queued')
        from services.group_openai_responses import _snapshot
        with self.Session() as db:
            _, input_text = _snapshot(db, self.parent_id)
        self.assertIn('Friday', input_text)
        self.assertNotIn('Tomorrow', input_text)
        self._consume('@alice I will finish by Friday')
        self.assertEqual(self.db.query(GroupRunHandoff).count(), 1)
        self.db.expire_all()
        self.assertEqual(self.db.get(Message, self.db.get(ChatRun, self.parent_id).agent_message_id
            ).reply_to_message_id, right.json()['message']['id'])

    def test_invalid_structured_action_fails_without_publishing_or_handoff(self):
        self._consume('{"agentflow_action":"ask_member","target_user_id":"alice"}')
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'failed')
        from models.group_run_handoff import GroupRunHandoff
        self.assertEqual(self.db.query(GroupRunHandoff).count(), 0)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.gid,
            role='agent').count(), 0)

    def test_model_receives_only_current_ids_no_private_agent_metadata(self):
        from services.group_openai_responses import execute_group_response
        original = httpx.Client
        seen = []
        def handler(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200, json={'status': 'completed', 'output': [
                {'type': 'message', 'role': 'assistant', 'content': [
                    {'type': 'output_text', 'text': 'Plain answer'}]}]})
        def client(*args, **kwargs):
            kwargs['transport'] = httpx.MockTransport(handler)
            return original(*args, **kwargs)
        with patch('services.group_openai_responses.httpx.Client', side_effect=client):
            self.assertEqual(execute_group_response(self.Session, self.parent_id), 'Plain answer')
        instructions = seen[0]['instructions']
        self.assertIn('"agent_ids":[92,93]', instructions)
        self.assertIn('"user_ids":["alice","bob"]', instructions)
        self.assertNotIn('Handoff 1', instructions)
        self.assertNotIn('fixture-handoff-secret', json.dumps(seen[0]))

    def test_http_response_action_flows_to_durable_member_wait(self):
        from services.group_run_worker import consume_one_queued_group
        from models.group_run_handoff import GroupRunHandoff
        action = json.dumps({'agentflow_action': 'ask_member', 'action_id': 'http-ask',
            'target_user_id': 'alice', 'question': 'Which deadline?'})
        original = httpx.Client
        def handler(_request):
            return httpx.Response(200, json={'status': 'completed', 'output': [
                {'type': 'message', 'role': 'assistant', 'content': [
                    {'type': 'output_text', 'text': action}]}]})
        def client(*args, **kwargs):
            kwargs['transport'] = httpx.MockTransport(handler)
            return original(*args, **kwargs)
        with patch('services.group_openai_responses.httpx.Client', side_effect=client):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.query(GroupRunHandoff).one().status, 'waiting_member')
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'waiting_member')

    def test_budget_rejects_action_before_question_publish(self):
        from models.group_request import GroupRequest
        from models.group_run_handoff import GroupRunHandoff
        action = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'help-budget',
            'target_agent_id': 93, 'question': 'Check the risks'})
        with self.Session() as db:
            db.query(GroupRequest).filter_by(id=self.request_id).one().call_budget = 1
            db.commit()
        self._consume(action)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'failed')
        self.assertEqual(self.db.query(GroupRunHandoff).count(), 0)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.gid,
            role='agent').count(), 0)

    def test_target_revoke_during_model_call_rejects_agent_help(self):
        from services.group_run_worker import consume_one_queued_group
        from models.group_run_handoff import GroupRunHandoff
        action = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'help-revoked',
            'target_agent_id': 93, 'question': 'Check the risks'})
        def revoke_then_answer(*_args, **_kwargs):
            revoked = self.alice.delete(self.base+'/agent-grants/93')
            self.assertEqual(revoked.status_code, 204, revoked.text)
            return action
        with patch('services.group_run_worker.execute_group_response', side_effect=revoke_then_answer):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'failed')
        self.assertEqual(self.db.query(GroupRunHandoff).count(), 0)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.gid,
            role='agent').count(), 0)

    def test_cancel_waiting_member_blocks_late_reply_resume(self):
        action = json.dumps({'agentflow_action': 'ask_member', 'action_id': 'ask-cancel',
            'target_user_id': 'alice', 'question': 'Which deadline?'})
        self._consume(action)
        from models.group_run_handoff import GroupRunHandoff
        from models.group_request import GroupRequest
        self.db.expire_all()
        handoff = self.db.query(GroupRunHandoff).one()
        revision = self.db.get(GroupRequest, self.request_id).revision
        stopped = self.bob.post(self.base+f'/requests/{self.request_id}/cancel', json={
            'revision': revision, 'operation_id': 'stop-handoff'})
        self.assertEqual(stopped.status_code, 200, stopped.text)
        policy = self.alice.get(self.base+'/policy').json()
        changed = self.alice.put(self.base+'/policy', json={
            'mode': 'auto', 'revision': policy['revision']})
        self.assertEqual(changed.status_code, 200, changed.text)
        reply = self.alice.post(self.base+'/messages', json={
            'content': 'Friday', 'client_message_id': 'late-answer',
            'reply_to_message_id': handoff.question_message_id})
        self.assertEqual(reply.status_code, 201, reply.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'cancelled')
        self.assertEqual(self.db.get(GroupRunHandoff, handoff.id).status, 'cancelled')
        from models.group_route_job import GroupRouteJob
        self.assertEqual(self.db.query(GroupRouteJob).filter_by(conversation_id=self.gid).count(), 0)

    def test_child_scope_failure_releases_parent_wait(self):
        action = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'help-failure',
            'target_agent_id': 93, 'question': 'Check the risks'})
        self._consume(action)
        from models.group_run_handoff import GroupRunHandoff
        handoff = self.db.query(GroupRunHandoff).one()
        revoked = self.alice.delete(self.base+'/agent-model-grants/93')
        self.assertEqual(revoked.status_code, 204, revoked.text)
        from services.group_run_worker import consume_one_queued_group
        with patch('services.group_run_worker.execute_group_response') as execute:
            self.assertTrue(consume_one_queued_group(self.Session))
        execute.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, handoff.child_run_id).status, 'failed')
        self.assertEqual(self.db.get(ChatRun, self.parent_id).status, 'failed')
        self.assertEqual(self.db.get(GroupRunHandoff, handoff.id).status, 'failed')

    def test_grandchild_failure_releases_all_ancestors(self):
        first = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'depth-one',
            'target_agent_id': 93, 'question': 'Check the risks'})
        second = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'depth-two',
            'target_agent_id': 92, 'question': 'Check a detail'})
        self._consume(first)
        self._consume(second)
        self._consume('{"agentflow_action":"ask_member","question":"missing fields"}')
        from models.group_run_handoff import GroupRunHandoff
        self.db.expire_all()
        self.assertEqual({row.status for row in self.db.query(GroupRunHandoff).all()}, {'failed'})
        self.assertEqual({row.status for row in self.db.query(ChatRun).filter_by(
            group_request_id=self.request_id).all()}, {'failed'})

    def test_depth_limit_rejects_third_handoff_without_new_question(self):
        first = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'depth-a',
            'target_agent_id': 93, 'question': 'First check'})
        second = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'depth-b',
            'target_agent_id': 92, 'question': 'Second check'})
        third = json.dumps({'agentflow_action': 'request_agent_help', 'action_id': 'depth-c',
            'target_agent_id': 93, 'question': 'Third check'})
        self._consume(first)
        self._consume(second)
        self._consume(third)
        from models.group_run_handoff import GroupRunHandoff
        self.db.expire_all()
        self.assertEqual(self.db.query(GroupRunHandoff).count(), 2)
        self.assertEqual({row.status for row in self.db.query(ChatRun).filter_by(
            group_request_id=self.request_id).all()}, {'failed'})

    def test_migration_208_missing_table_up_down_and_populated_down_refusal(self):
        from migrations import m208_group_run_handoffs, DOWN, RollbackNotSupported
        conn = self.engine.raw_connection()
        try:
            cursor = conn.cursor()
            try:
                cursor.execute('DROP TABLE group_run_handoffs')
            finally:
                cursor.close()
            m208_group_run_handoffs(conn, 'mysql')
            m208_group_run_handoffs(conn, 'mysql')
            DOWN['208_group_run_handoffs'](conn, 'mysql')
            m208_group_run_handoffs(conn, 'mysql')
            self._consume(json.dumps({'agentflow_action': 'ask_member', 'action_id': 'ask-migration',
                'target_user_id': 'alice', 'question': 'Need details'}))
            with self.assertRaises(RollbackNotSupported):
                DOWN['208_group_run_handoffs'](conn, 'mysql')
        finally:
            conn.close()

    def test_workspace_teardown_removes_handoff_before_runs_and_messages(self):
        import hashlib
        from models.group_run_handoff import GroupRunHandoff
        from models.conversation_member import ConversationMember
        from models.workspace import WorkspaceMember
        created = self.alice.post('/api/workspaces', json={'name': 'Handoff teardown workspace'})
        self.assertEqual(created.status_code, 201, created.text)
        workspace_id = created.json()['workspace']['id']
        headers = {'X-Workspace-ID': str(workspace_id)}
        group = self.alice.post('/api/chat/groups', headers=headers, json={'title': 'Temporary handoff'})
        self.assertEqual(group.status_code, 201, group.text)
        gid = group.json()['id']
        member = self.alice.post(f'/api/chat/groups/{gid}/members', headers=headers,
            json={'member_kind': 'agent', 'agent_id': 92})
        self.assertEqual(member.status_code, 201, member.text)
        self.assertEqual(self.alice.put(f'/api/chat/groups/{gid}/agent-grants/92',
            headers=headers, json={}).status_code, 200)
        source = self.alice.post(f'/api/chat/groups/{gid}/messages', headers=headers,
            json={'content': 'Temporary source', 'client_message_id': 'temporary',
                'mentions': [member.json()['id']]})
        self.assertEqual(source.status_code, 201, source.text)
        request_id = source.json()['request']['id']
        with self.Session() as db:
            parent = db.query(ChatRun).filter_by(group_request_id=request_id).one()
            target = db.query(ConversationMember).filter_by(conversation_id=gid,
                member_kind='user', user_id='alice').one()
            workspace_member = db.query(WorkspaceMember).filter_by(
                workspace_id=workspace_id, user_id='alice').one()
            question = Message(conversation_id=gid, role='agent', agent_id=92,
                content='Which deadline?', status='done')
            db.add(question); db.flush()
            db.add(GroupRunHandoff(conversation_id=gid, group_request_id=request_id,
                parent_run_id=parent.id, action_id='teardown', kind='member_ask',
                status='waiting_member', depth=1, target_member_id=target.id,
                target_member_version=target.membership_version,
                target_workspace_member_id=workspace_member.id,
                question_message_id=question.id,
                question_hash=hashlib.sha256(question.content.encode()).hexdigest()))
            db.commit()
        deleted = self.alice.delete(f'/api/workspaces/{workspace_id}')
        self.assertEqual(deleted.status_code, 204, deleted.text)
