"""Bound documents must be parsed before a group Agent sees their contents."""
import os
import tempfile
import unittest
from unittest.mock import patch

from models.agent import Agent
from models.chat_run import ChatRun
from models.group_request import GroupRequest
from tests._auth_harness import AuthHarness


class GroupMaterialRunTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        key = patch.dict(os.environ, {'ENCRYPTION_KEY': 'T09-material-master-key-32-bytes!'}, clear=False)
        key.start(); self.addCleanup(key.stop)
        super().setUp()
        self.files = tempfile.TemporaryDirectory(prefix='af_group_material_')
        self.addCleanup(self.files.cleanup)
        root = patch('config.GROUP_ATTACHMENT_UPLOAD_ROOT', self.files.name, create=True)
        root.start(); self.addCleanup(root.stop)
        self.alice, self.bob = self.client('alice'), self.client('bob')
        self.db.add(Agent(id=96, owner_id='alice', name='Document Agent', runtime='codex',
            model_provider='cli', model_name='gpt-6-luna', api_key_encrypted=''))
        self.db.commit()
        self.gid = self.alice.post('/api/chat/groups', json={'title': 'Documents'}).json()['id']
        self.base = f'/api/chat/groups/{self.gid}'
        self.bob_member = self.alice.post(self.base+'/members', json={
            'member_kind': 'user', 'user_id': 'bob'}).json()['id']
        self.agent_member = self.alice.post(self.base+'/members', json={
            'member_kind': 'agent', 'agent_id': 96}).json()['id']
        self.alice.put(self.base+'/agent-grants/96', json={})
        connection = self.alice.post('/api/group-model-connections', json={
            'provider': 'openai', 'api_key': 'fixture-material-secret'}).json()
        with patch('services.group_model_connections.model_available', return_value=True):
            grant = self.alice.put(self.base+'/agent-model-grants/96', json={
                'connection_id': connection['id'], 'model_slug': 'test-model', 'budget_tokens': 256})
        self.assertEqual(grant.status_code, 200, grant.text)

    def _message(self, *, filename='notes.md', body=b'# Project\nNext step: prepare a design.',
                 mime='text/markdown', content='Read the attachment', key='doc-1'):
        uploaded = self.bob.post(self.base+'/attachments', files={'file': (filename, body, mime)})
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        attachment = uploaded.json()
        sent = self.bob.post(self.base+'/messages', json={'content': content,
            'client_message_id': key, 'attachment_ids': [attachment['id']],
            'mentions': [self.agent_member]})
        self.assertEqual(sent.status_code, 201, sent.text)
        return attachment, sent.json()['request']

    def test_document_is_parsed_with_location_before_model_call(self):
        attachment, request = self._message(content='')
        self.assertEqual(request['status'], 'awaiting_material')
        from services.group_material_worker import consume_one_pending_group_material
        self.assertTrue(consume_one_pending_group_material(self.Session))
        self.db.expire_all()
        row = self.db.get(GroupRequest, request['id'])
        self.assertEqual(row.status, 'queued')
        self.assertEqual(row.route_json['materials'][0]['attachment_id'], attachment['id'])
        self.assertIn('line_start', row.route_json['materials'][0]['text'])
        captured = []
        from services.group_run_worker import consume_one_queued_group
        def answer(_credential, _model, source):
            captured.append(source)
            return 'I read the document.'
        with patch('services.group_openai_responses._invoke', side_effect=answer):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.assertEqual(len(captured), 1)
        self.assertIn('Next step: prepare a design', captured[0])
        self.assertIn('line_start', captured[0])
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).filter_by(group_request_id=request['id']).one().status, 'done')

    def test_deleted_attachment_cannot_queue_or_reach_model(self):
        attachment, request = self._message(key='deleted')
        from services.group_material_worker import consume_one_pending_group_material
        def remove_before_parse(*_args, **_kwargs):
            self.assertEqual(self.bob.delete(attachment['download_url']).status_code, 204)
            from fastapi import HTTPException
            raise HTTPException(404, '附件已删除')
        with patch('services.group_material_worker.parse_group_attachment', side_effect=remove_before_parse):
            self.assertTrue(consume_one_pending_group_material(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.get(GroupRequest, request['id']).status, 'needs_attention')
        self.assertEqual(self.db.query(ChatRun).filter_by(group_request_id=request['id']).one().status, 'blocked')

    def test_removed_and_rejoined_author_cannot_revive_old_material(self):
        _attachment, request = self._message(key='rejoin-during-parse')
        from services.group_material_worker import consume_one_pending_group_material
        from services.conversation_media import parse_group_attachment
        def remove_after_parse(*args, **kwargs):
            parsed = parse_group_attachment(*args, **kwargs)
            self.assertEqual(self.alice.delete(self.base+f'/members/{self.bob_member}').status_code, 204)
            rejoined = self.alice.post(self.base+'/members', json={
                'member_kind': 'user', 'user_id': 'bob'})
            self.assertEqual(rejoined.status_code, 201, rejoined.text)
            return parsed
        with patch('services.group_material_worker.parse_group_attachment', side_effect=remove_after_parse):
            self.assertTrue(consume_one_pending_group_material(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.get(GroupRequest, request['id']).status, 'needs_attention')
        self.assertEqual(self.db.query(ChatRun).filter_by(group_request_id=request['id']).one().status, 'blocked')

    def test_delete_after_parse_fences_model_before_call(self):
        attachment, request = self._message(key='delete-after-ready')
        from services.group_material_worker import consume_one_pending_group_material
        self.assertTrue(consume_one_pending_group_material(self.Session))
        self.assertEqual(self.bob.delete(attachment['download_url']).status_code, 204)
        from services.group_run_worker import consume_one_queued_group
        with patch('services.group_openai_responses._invoke') as invoke:
            self.assertTrue(consume_one_queued_group(self.Session))
        invoke.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).filter_by(group_request_id=request['id']).one().status, 'failed')

    def test_image_without_vision_model_stays_unexecuted(self):
        png = bytes.fromhex('89504e470d0a1a0a') + b'not-complete-image-but-upload-signature'
        _, request = self._message(filename='screen.png', body=png, mime='image/png', key='image')
        from services.group_material_worker import consume_one_pending_group_material
        self.assertTrue(consume_one_pending_group_material(self.Session))
        self.db.expire_all()
        row = self.db.get(GroupRequest, request['id'])
        self.assertEqual(row.status, 'needs_attention')
        self.assertEqual(row.route_json['_material_failure'], 'visual_understanding_required')
        self.assertEqual(self.db.query(ChatRun).filter_by(group_request_id=request['id']).one().status, 'blocked')

    def test_pending_material_does_not_starve_queued_text(self):
        sent = self.bob.post(self.base+'/messages', json={
            'content': 'Answer the text question', 'client_message_id': 'queued-text',
            'mentions': [self.agent_member]})
        self.assertEqual(sent.status_code, 201, sent.text)
        text_request_id = sent.json()['request']['id']
        self._message(key='pending-document-one')
        self._message(key='pending-document-two')
        from services.group_run_worker import consume_one_queued_group
        with patch('services.group_openai_responses._invoke', return_value='Text answer'):
            self.assertTrue(consume_one_queued_group(self.Session))
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).filter_by(group_request_id=text_request_id).one().status, 'done')
