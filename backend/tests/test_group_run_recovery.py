"""Group request control, cancellation fencing, and restart recovery on MySQL."""
import datetime
import os
import unittest
from unittest.mock import patch

from models.agent import Agent
from models.chat_run import ChatRun
from models.group_request import GroupRequest
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class GroupRunRecoveryTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        key_patch = patch.dict(os.environ, {'ENCRYPTION_KEY': 'T06-test-master-key-32-bytes-long!'}, clear=False)
        key_patch.start(); self.addCleanup(key_patch.stop)
        super().setUp()
        self.alice, self.bob = self.client('alice'), self.client('bob')
        self.db.add(Agent(id=97, owner_id='alice', name='Recovery Agent', runtime='codex',
            model_provider='cli', model_name='gpt-6-luna', api_key_encrypted=''))
        self.db.commit()
        self.gid = self.alice.post('/api/chat/groups', json={'title': 'Recovery'}).json()['id']
        self.base = f'/api/chat/groups/{self.gid}'
        self.alice.post(self.base+'/members', json={'member_kind': 'user', 'user_id': 'bob'})
        self.agent_member = self.alice.post(self.base+'/members', json={
            'member_kind': 'agent', 'agent_id': 97}).json()['id']
        self.alice.put(self.base+'/agent-grants/97', json={})
        connection = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': 'fixture-recovery-secret'}).json()
        with patch('services.group_model_connections.model_available', return_value=True):
            granted = self.alice.put(self.base+'/agent-model-grants/97', json={
                'connection_id': connection['id'], 'model_slug': 'test-model', 'budget_tokens': 256})
        self.assertEqual(granted.status_code, 200, granted.text)

    def _request(self, key, *, suggest=True):
        if suggest:
            policy = self.alice.get(self.base+'/policy').json()
            changed = self.alice.put(self.base+'/policy', json={
                'mode': 'suggest', 'revision': policy['revision']})
            self.assertEqual(changed.status_code, 200, changed.text)
        sent = self.bob.post(self.base+'/messages', json={
            'content': 'Please prepare a concise answer', 'client_message_id': key,
            'mentions': [self.agent_member]})
        self.assertEqual(sent.status_code, 201, sent.text)
        return sent.json()['request']

    def test_suggest_explicit_author_confirmation_cas_and_idempotency(self):
        request = self._request('confirm')
        self.assertEqual(request['status'], 'awaiting_confirmation')
        url = self.base+f"/requests/{request['id']}/confirm"
        body = {'revision': request['revision'], 'operation_id': 'confirm-1'}
        self.assertEqual(self.alice.post(url, json=body).status_code, 403)
        ok = self.bob.post(url, json=body)
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()['status'], 'queued')
        self.assertEqual(ok.json()['revision'], request['revision']+1)
        self.assertEqual(self.bob.post(url, json=body).json(), ok.json())
        self.assertEqual(self.bob.post(url, json={**body, 'operation_id': 'other'}).status_code, 409)

    def test_cancel_fences_running_result_and_is_idempotent(self):
        request = self._request('cancel', suggest=False)
        from services.group_run_worker import consume_one_queued_group
        observed = []
        def cancel_during_call(*_args, **_kwargs):
            body = {'revision': request['revision'], 'operation_id': 'cancel-1'}
            stopped = self.bob.post(self.base+f"/requests/{request['id']}/cancel", json=body)
            observed.append(stopped)
            observed.append(self.bob.post(self.base+f"/requests/{request['id']}/cancel", json=body))
            return 'MUST NOT BE PUBLISHED'
        with patch('services.group_run_worker.execute_group_response', side_effect=cancel_during_call):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.assertEqual([row.status_code for row in observed], [200, 200], [row.text for row in observed])
        self.assertEqual(observed[0].json()['status'], 'cancelled')
        self.db.expire_all()
        row = self.db.query(ChatRun).filter_by(group_request_id=request['id']).one()
        self.assertEqual(row.status, 'cancelled')
        self.assertEqual(row.generation, 1)
        from models.message import Message
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.gid,
            role='agent', content='MUST NOT BE PUBLISHED').count(), 0)

    def test_expired_lease_recovery_does_not_replay_model(self):
        request = self._request('lease', suggest=False)
        with self.Session() as db:
            row = db.query(ChatRun).filter_by(group_request_id=request['id']).one()
            row.status, row.lease_owner = 'running', 'dead-worker'
            row.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
            db.commit()
        from services.group_run_worker import consume_one_queued_group
        with patch('services.group_run_worker.execute_group_response') as execute:
            self.assertTrue(consume_one_queued_group(self.Session))
        execute.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).filter_by(group_request_id=request['id']).one().status, 'failed')

    def test_call_budget_is_checked_before_model_and_stale_cancel_rejected(self):
        request = self._request('budget', suggest=False)
        url = self.base+f"/requests/{request['id']}/cancel"
        stale = self.bob.post(url, json={'revision': request['revision']+1,
            'operation_id': 'stale-cancel'})
        self.assertEqual(stale.status_code, 409, stale.text)
        with self.Session() as db:
            db.query(GroupRequest).filter_by(id=request['id']).one().call_budget = 0
            db.commit()
        from services.group_run_worker import consume_one_queued_group
        with patch('services.group_run_worker.execute_group_response') as execute:
            self.assertTrue(consume_one_queued_group(self.Session))
        execute.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).filter_by(group_request_id=request['id']).one().status, 'failed')
