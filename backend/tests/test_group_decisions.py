"""Confirmed group decisions and source invalidation on real MySQL."""
import unittest
import tempfile
from unittest.mock import patch

from tests._auth_harness import AuthHarness


class GroupDecisionTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member'), ('carol', 'member')]

    def setUp(self):
        super().setUp()
        self.alice, self.bob, self.carol = (self.client(name) for name in ('alice', 'bob', 'carol'))
        self.gid = self.alice.post('/api/chat/groups', json={'title': 'Decisions'}).json()['id']
        self.base = f'/api/chat/groups/{self.gid}'
        self.alice.post(self.base+'/members', json={'member_kind': 'user', 'user_id': 'bob'})
        self.carol_member = self.alice.post(self.base+'/members', json={
            'member_kind': 'user', 'user_id': 'carol'}).json()['id']
        sent = self.bob.post(self.base+'/messages', json={
            'content': 'Use the approved design', 'client_message_id': 'decision-source'})
        self.assertEqual(sent.status_code, 201, sent.text)
        self.source = sent.json()['message']['id']

    def _create(self, **changes):
        return self.alice.post(self.base+'/decisions', json={
            'source_message_id': self.source, 'source_attachment_id': None,
            'content': 'Use the approved design', 'operation_id': 'decision-1', **changes})

    def test_confirm_only_manager_and_same_group_source_with_idempotency(self):
        body = {'source_message_id': self.source, 'source_attachment_id': None,
            'content': 'Use the approved design', 'operation_id': 'decision-1'}
        self.assertEqual(self.bob.post(self.base+'/decisions', json=body).status_code, 403)
        first = self._create()
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(self._create().status_code, 200)
        self.assertEqual(self._create(content='Different').status_code, 409)
        self.assertEqual(self.carol.get(self.base+'/decisions').json()['items'][0]['id'], first.json()['id'])
        other = self.alice.post('/api/chat/groups', json={'title': 'Other'}).json()['id']
        cross = self.alice.post(f'/api/chat/groups/{other}/decisions', json={**body,
            'operation_id': 'cross'})
        self.assertEqual(cross.status_code, 404)

    def test_source_change_hides_active_decision(self):
        first = self._create().json()
        from models.message import Message
        with self.Session() as db:
            db.query(Message).filter_by(id=self.source).one().content = 'Source corrected'
            db.commit()
        self.assertEqual(self.alice.get(self.base+'/decisions').json()['items'], [])
        self.assertEqual(self.alice.get(self.base+f"/decisions/{first['id']}").json()['status'], 'invalidated')

    def test_confirmer_owner_transfer_invalidates_even_if_transferred_back(self):
        first = self._create().json()
        transferred = self.alice.put(self.base+'/owner', json={'member_id': self.carol_member})
        self.assertEqual(transferred.status_code, 200, transferred.text)
        self.assertEqual(self.carol.get(self.base+'/decisions').json()['items'], [])
        self.assertEqual(self.carol.get(self.base+f"/decisions/{first['id']}").json()['status'], 'invalidated')

    def test_source_author_leaving_invalidates_active_decision(self):
        first = self._create().json()
        self.assertEqual(self.bob.post(self.base+'/leave').status_code, 204)
        self.assertEqual(self.alice.get(self.base+'/decisions').json()['items'], [])
        self.assertEqual(self.alice.get(self.base+f"/decisions/{first['id']}").json()['status'], 'invalidated')

    def test_agent_source_grant_revoke_and_regrant_never_revives_old_decision(self):
        from models.agent import Agent
        from models.message import Message
        self.db.add(Agent(id=98, owner_id='alice', name='Decision source', runtime='codex',
            model_provider='cli', model_name='gpt-6-luna', api_key_encrypted=''))
        self.db.commit()
        member = self.alice.post(self.base+'/members', json={'member_kind': 'agent', 'agent_id': 98})
        self.assertEqual(member.status_code, 201, member.text)
        granted = self.alice.put(self.base+'/agent-grants/98', json={})
        self.assertEqual(granted.status_code, 200, granted.text)
        self.db.add(Message(conversation_id=self.gid, role='agent', agent_id=98,
            sender_user_id=None, content='Agent recommendation', status='done'))
        self.db.commit()
        source_id = self.db.query(Message.id).filter_by(conversation_id=self.gid,
            role='agent', agent_id=98).scalar()
        created = self._create(source_message_id=source_id, operation_id='agent-decision')
        self.assertEqual(created.status_code, 201, created.text)
        decision_id = created.json()['id']
        self.assertEqual(self.alice.delete(self.base+'/agent-grants/98').status_code, 204)
        self.assertEqual(self.alice.get(self.base+'/decisions').json()['items'], [])
        self.assertEqual(self.alice.put(self.base+'/agent-grants/98', json={}).status_code, 200)
        self.assertEqual(self.alice.get(self.base+f'/decisions/{decision_id}').json()['status'], 'invalidated')

    def test_deleted_source_attachment_invalidates_active_decision(self):
        with tempfile.TemporaryDirectory(prefix='af_decision_media_') as media_root:
            with patch('config.GROUP_ATTACHMENT_UPLOAD_ROOT', media_root, create=True):
                uploaded = self.bob.post(self.base+'/attachments', files={
                    'file': ('memo.md', b'# Evidence', 'text/markdown')})
                self.assertEqual(uploaded.status_code, 201, uploaded.text)
                attachment_id = uploaded.json()['id']
                sent = self.bob.post(self.base+'/messages', json={
                    'content': 'Evidence attached', 'client_message_id': 'attachment-source',
                    'attachment_ids': [attachment_id]})
                self.assertEqual(sent.status_code, 201, sent.text)
                source_id = sent.json()['message']['id']
                self.assertEqual(self._create(source_message_id=source_id,
                    operation_id='missing-attachment').status_code, 422)
                created = self._create(source_message_id=source_id,
                    source_attachment_id=attachment_id, operation_id='attachment-decision')
                self.assertEqual(created.status_code, 201, created.text)
                self.assertEqual(self.alice.delete(uploaded.json()['download_url']).status_code, 204)
                self.assertEqual(self.alice.get(self.base+'/decisions').json()['items'], [])

    def test_migration_repeat_up_and_populated_down_refuses(self):
        from migrations import m207_group_decisions, DOWN, RollbackNotSupported
        conn = self.engine.raw_connection()
        try:
            cursor = conn.cursor()
            try:
                cursor.execute('DROP TABLE group_decisions')
            finally:
                cursor.close()
            m207_group_decisions(conn, 'mysql')
            m207_group_decisions(conn, 'mysql')
            DOWN['207_group_decisions'](conn, 'mysql')
            m207_group_decisions(conn, 'mysql')
            self.assertEqual(self._create().status_code, 201)
            with self.assertRaises(RollbackNotSupported):
                DOWN['207_group_decisions'](conn, 'mysql')
        finally:
            conn.close()

    def test_workspace_teardown_removes_decision_before_source(self):
        created = self.alice.post('/api/workspaces', json={'name': 'Decision teardown workspace'})
        self.assertEqual(created.status_code, 201, created.text)
        workspace_id = created.json()['workspace']['id']
        headers = {'X-Workspace-ID': str(workspace_id)}
        group = self.alice.post('/api/chat/groups', headers=headers,
            json={'title': 'Temporary decision group'})
        self.assertEqual(group.status_code, 201, group.text)
        gid = group.json()['id']
        source = self.alice.post(f'/api/chat/groups/{gid}/messages', headers=headers,
            json={'content': 'Temporary source', 'client_message_id': 'temp-source'})
        self.assertEqual(source.status_code, 201, source.text)
        decision = self.alice.post(f'/api/chat/groups/{gid}/decisions', headers=headers,
            json={'source_message_id': source.json()['message']['id'],
                'content': 'Temporary decision', 'operation_id': 'temp-decision'})
        self.assertEqual(decision.status_code, 201, decision.text)
        deleted = self.alice.delete(f'/api/workspaces/{workspace_id}')
        self.assertEqual(deleted.status_code, 204, deleted.text)

    def test_revision_cas_modify_revoke_and_no_active_retrieval(self):
        first = self._create().json()
        url = self.base+f"/decisions/{first['id']}"
        changed = self.alice.patch(url, json={'revision': 1, 'content': 'Use design v2',
            'operation_id': 'modify-1'})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()['revision'], 2)
        self.assertEqual(self.alice.patch(url, json={'revision': 1, 'content': 'Use design v2',
            'operation_id': 'modify-1'}).status_code, 200)
        self.assertEqual(self.alice.patch(url, json={'revision': 1, 'content': 'Bad',
            'operation_id': 'modify-2'}).status_code, 409)
        revoked = self.alice.request('DELETE', url, json={'revision': 2, 'operation_id': 'revoke-1'})
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.assertEqual(revoked.json()['status'], 'revoked')
        self.assertEqual(self.alice.get(self.base+'/decisions').json()['items'], [])
