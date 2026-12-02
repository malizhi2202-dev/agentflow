"""Application-owned group model credentials on real disposable MySQL."""
import json
import inspect
import os
import unittest
from unittest.mock import patch

import httpx

from models.agent import Agent
from tests._auth_harness import AuthHarness


class GroupModelConnectionTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        self.secret_patch = patch.dict(os.environ, {'ENCRYPTION_KEY': 'T05-2c-test-master-key-32-bytes-long!'}, clear=False)
        self.secret_patch.start()
        self.addCleanup(self.secret_patch.stop)
        super().setUp()
        self.alice, self.bob = self.client('alice'), self.client('bob')
        self.db.add(Agent(id=91, owner_id='alice', name='Owned', runtime='codex',
            model_provider='cli', model_name='gpt-6-luna', api_key_encrypted=''))
        self.db.commit()
        self.gid = self.alice.post('/api/chat/groups', json={'title': 'Model group'}).json()['id']
        self.alice.post(f'/api/chat/groups/{self.gid}/members', json={'member_kind': 'user', 'user_id': 'bob'})
        self.alice.post(f'/api/chat/groups/{self.gid}/members', json={'member_kind': 'agent', 'agent_id': 91})
        self.alice.put(f'/api/chat/groups/{self.gid}/agent-grants/91', json={})

    def test_create_is_owner_only_encrypted_and_never_claims_executable(self):
        key = 'fixture-api-key-NEVER-ECHO'
        response = self.alice.post('/api/group-model-connections', json={'provider': 'openai', 'api_key': key})
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertNotIn(key, response.text)
        self.assertNotIn('credential_ciphertext', body)
        self.assertEqual(body['status'], 'unverified')
        self.assertFalse(body['executable'])
        self.assertEqual(self.bob.get(f'/api/group-model-connections/{body["id"]}').status_code, 404)
        self.assertEqual(len(self.alice.get('/api/group-model-connections').json()['items']), 1)
        from models.group_model_connection import GroupModelConnection
        row = self.db.get(GroupModelConnection, body['id'])
        self.assertNotEqual(row.credential_ciphertext, key)
        self.assertNotIn(key, row.credential_ciphertext)

    def test_model_grant_requires_owner_current_chat_grant_and_revokes(self):
        made = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': 'fixture-secret'}).json()
        path = f'/api/chat/groups/{self.gid}/agent-model-grants/91'
        self.assertEqual(self.bob.put(path, json={'connection_id': made['id'],
            'model_slug': 'gpt-6-luna', 'budget_tokens': 2000}).status_code, 404)
        # The model catalog probe is mocked; no paid inference or local CLI auth is used.
        with patch('services.group_model_connections.model_available', return_value=True):
            granted = self.alice.put(path, json={'connection_id': made['id'],
                'model_slug': 'gpt-6-luna', 'budget_tokens': 2000})
        self.assertEqual(granted.status_code, 200, granted.text)
        self.assertEqual(granted.json()['model_slug'], 'gpt-6-luna')
        self.assertFalse(granted.json()['executable'])
        self.assertEqual(self.alice.delete(f'/api/group-model-connections/{made["id"]}').status_code, 204)
        listed = self.alice.get(f'/api/chat/groups/{self.gid}/agent-model-grants')
        self.assertFalse(listed.json()['items'][0]['target_available'])

    def test_missing_master_key_fails_before_persisting_credentials(self):
        with patch.dict(os.environ, {'ENCRYPTION_KEY': ''}):
            response = self.alice.post('/api/group-model-connections', json={
                'provider': 'openai', 'api_key': 'fixture-secret'})
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(self.alice.get('/api/group-model-connections').json()['items'], [])

    def test_secret_input_errors_never_echo_original_body(self):
        from routes import group_model_connections_api as api
        self.assertTrue(inspect.iscoroutinefunction(api._secret_payload))
        self.assertFalse(inspect.iscoroutinefunction(api.create))
        self.assertFalse(inspect.iscoroutinefunction(api.rotate))
        key = 'fixture-secret-DO-NOT-ECHO'
        created = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': key})
        self.assertEqual(created.status_code, 201)
        paths = ['/api/group-model-connections',
                 f'/api/group-model-connections/{created.json()["id"]}/credential']
        for path in paths:
            send = self.alice.post if path == paths[0] else self.alice.put
            for body in (json.dumps([{'api_key': key}]),
                         '{"api_key":"' + key + '",',
                         '{"api_key":"' + key + '","padding":"' + 'x'*17000 + '"}'):
                response = send(path, content=body, headers={'Content-Type': 'application/json'})
                self.assertIn(response.status_code, (400, 413))
                self.assertNotIn(key, response.text)
                self.assertNotIn('input', response.text)

    def test_rotation_invalidates_existing_grant_until_explicit_regrant(self):
        connection = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': 'fixture-secret'}).json()
        path = f'/api/chat/groups/{self.gid}/agent-model-grants/91'
        payload = {'connection_id': connection['id'], 'model_slug': 'gpt-6-luna', 'budget_tokens': 2000}
        with patch('services.group_model_connections.model_available', return_value=True):
            first = self.alice.put(path, json=payload)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertTrue(first.json()['target_available'])
        rotated = self.alice.put(f'/api/group-model-connections/{connection["id"]}/credential',
            json={'api_key': 'fixture-new-secret'})
        self.assertEqual(rotated.status_code, 200, rotated.text)
        self.assertEqual(rotated.json()['status'], 'unverified')
        self.assertFalse(self.alice.get(f'/api/chat/groups/{self.gid}/agent-model-grants').json()['items'][0]['target_available'])
        with patch('services.group_model_connections.model_available', return_value=True):
            second = self.alice.put(path, json=payload)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertGreater(second.json()['version'], first.json()['version'])
        self.assertTrue(second.json()['target_available'])
        self.assertFalse(second.json()['executable'])

    def test_live_model_catalog_is_owner_only_bounded_and_version_fenced(self):
        key = 'fixture-catalog-SECRET'
        created = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': key}).json()
        path = f'/api/group-model-connections/{created["id"]}/models'
        self.assertEqual(self.bob.get(path).status_code, 404)
        original = httpx.Client
        seen = []
        def handler(request):
            seen.append(request)
            return httpx.Response(200, json={'object': 'list', 'data': [
                {'id': 'gpt-6-luna', 'owned_by': 'fixture'}, {'id': 'gpt-6-luna'},
                {'id': 'bad/id'}, {'id': 'test-model'}]})
        def client(*args, **kwargs):
            self.assertFalse(kwargs['trust_env'])
            self.assertFalse(kwargs['follow_redirects'])
            kwargs['transport'] = httpx.MockTransport(handler)
            return original(*args, **kwargs)
        with patch('services.group_model_connections.httpx.Client', side_effect=client):
            response = self.alice.get(path)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {'connection_id': created['id'],
            'connection_version': 1, 'models': ['gpt-6-luna', 'test-model'], 'executable': False})
        self.assertEqual(str(seen[0].url), 'https://api.openai.com/v1/models')
        self.assertEqual(seen[0].headers['authorization'], 'Bearer ' + key)
        self.assertNotIn(key, response.text)

        def revoke_during_catalog(request):
            self.assertEqual(self.alice.delete(f'/api/group-model-connections/{created["id"]}').status_code, 204)
            return httpx.Response(200, json={'object': 'list', 'data': [{'id': 'test-model'}]})
        with patch('services.group_model_connections.httpx.Client', side_effect=lambda *a, **kw:
                original(*a, **{**kw, 'transport': httpx.MockTransport(revoke_during_catalog)})):
            stale = self.alice.get(path)
        self.assertEqual(stale.status_code, 409)
        self.assertNotIn(key, stale.text)

    def test_catalog_upstream_errors_are_redacted(self):
        created = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': 'fixture-catalog-SECRET'}).json()
        path = f'/api/group-model-connections/{created["id"]}/models'
        original = httpx.Client
        with patch('services.group_model_connections.httpx.Client', side_effect=lambda *a, **kw:
                original(*a, **{**kw, 'transport': httpx.MockTransport(
                    lambda request: httpx.Response(401, text='PRIVATE upstream token detail'))})):
            response = self.alice.get(path)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn('PRIVATE', response.text)
        self.assertNotIn('fixture-catalog', response.text)

    def test_migration_is_repeatable_and_refuses_credential_loss(self):
        from migrations import DOWN, RollbackNotSupported, m204_group_model_connections
        conn = self.engine.raw_connection()
        try:
            m204_group_model_connections(conn, 'mysql')
            m204_group_model_connections(conn, 'mysql')
            cursor = conn.cursor()
            try:
                cursor.execute('SHOW INDEX FROM group_agent_model_grants')
                self.assertIn('ux_group_agent_model_grants_target', {row[2] for row in cursor.fetchall()})
            finally:
                cursor.close()
            created = self.alice.post('/api/group-model-connections', json={
                'provider': 'openai', 'api_key': 'fixture-secret'})
            self.assertEqual(created.status_code, 201, created.text)
            with self.assertRaises(RollbackNotSupported):
                DOWN['204_group_model_connections'](conn, 'mysql')
        finally:
            conn.close()
