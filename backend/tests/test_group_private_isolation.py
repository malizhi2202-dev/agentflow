"""Group ownership never grants access through legacy private-chat paths."""
import datetime
import unittest
from unittest.mock import patch

from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.message import Message
from services.chat_service import chat_service, conversation_unread_counts
from services import chat_queue
from tests._auth_harness import AuthHarness


class GroupPrivateIsolationTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member'), ('admin', 'admin')]

    def setUp(self):
        super().setUp()
        self.db.add(Agent(id=15, owner_id='alice', name='Assistant', runtime='hermes',
                          model_provider='openai', model_name='test', api_key_encrypted='',
                          visibility='public'))
        self.db.flush()
        self.direct = Conversation(agent_id=15, owner_id='alice', workspace_id=1,
                                   channel_type='web', title='Private')
        self.group = Conversation(agent_id=15, owner_id='alice', workspace_id=1,
                                  channel_type='web', title='Group', kind='group',
                                  last_read_at=datetime.datetime(2020, 1, 1))
        self.db.add_all([self.direct, self.group])
        self.db.flush()
        self.prompt = Message(conversation_id=self.group.id, role='user', content='Secret')
        self.answer = Message(conversation_id=self.group.id, role='agent', content='Secret answer')
        self.db.add_all([self.prompt, self.answer])
        self.db.flush()
        self.run = ChatRun(conversation_id=self.group.id, agent_id=15,
                           user_message_id=self.prompt.id, agent_message_id=self.answer.id,
                           runtime_name='hermes', execution_mode='provider', status='queued')
        self.db.add(self.run)
        self.db.commit()
        self.original_read_at = self.group.last_read_at
        self.alice = self.client('alice')

    def test_private_lists_exclude_groups_owned_by_caller(self):
        response = self.alice.get('/api/chat/conversations')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row['id'] for row in response.json()], [self.direct.id])
        pending = self.alice.get('/api/chat/pending-runs').json()
        self.assertEqual(pending['items'], [])
        self.assertEqual(pending['total'], 0)
        self.assertFalse(self.alice.get('/api/chat/pending-runs/has-any').json()['has_any'])

    def test_all_private_id_endpoints_reject_owned_group_without_mutation(self):
        base = f'/api/chat/conversations/{self.group.id}'
        requests = [
            ('get', f'/api/chat/{self.group.id}/messages', None),
            ('get', base + '/events?max_polls=0&since_id=0', None),
            ('get', base + '/swarms', None),
            ('get', base + '/draft-restores', None),
            ('delete', base + '/draft-restores/999', None),
            ('get', base + '/pending-runs', None),
            ('delete', base + '/pending-runs', None),
            ('put', base + '/archive', {'archived': True}),
            ('put', base + '/pin', {'pinned': True}),
            ('post', base + '/read', None),
            ('put', base + '/title', {'title': 'Overwritten'}),
            ('put', base + '/default-agent', {'agent_id': 15}),
            ('put', base + '/decision-model-preference', {'enabled': True}),
            ('post', base + '/suggestions/regenerate', {'message_id': self.answer.id}),
            ('post', f'/api/chat/runs/{self.run.id}/prioritize', None),
            ('post', f'/api/chat/runs/{self.answer.id}/stop', None),
            ('delete', base, None),
        ]
        for method, url, payload in requests:
            with self.subTest(method=method, url=url):
                response = self.alice.request(method, url, **({'json': payload} if payload else {}))
                self.assertEqual(response.status_code, 404, response.text)
        self.db.expire_all()
        self.assertEqual(self.group.title, 'Group')
        self.assertIsNone(self.group.archived_at)
        self.assertIsNone(self.group.pinned_at)
        self.assertEqual(self.group.last_read_at, self.original_read_at)
        self.assertEqual(self.run.status, 'queued')
        self.assertEqual(self.db.query(Message).count(), 2)

    def test_private_send_to_group_never_calls_service(self):
        with patch.object(chat_service, 'send_message') as send:
            response = self.alice.post('/api/agents/15/chat', json={
                'content': 'Run this', 'conversation_id': self.group.id, 'async': True})
        self.assertEqual(response.status_code, 404, response.text)
        send.assert_not_called()

    def test_service_reads_and_mutations_reject_groups(self):
        gid = self.group.id
        self.assertEqual(chat_service.get_messages(gid, 'alice', self.db), [])
        self.assertEqual([row['id'] for row in chat_service.list_conversations('alice', self.db)],
                         [self.direct.id])
        self.assertEqual(conversation_unread_counts(self.db, [gid], owner_id='alice'), {})
        self.assertIsNone(chat_service.rename_conversation(gid, 'alice', 'Changed', self.db))
        self.assertIsNone(chat_service.set_conversation_archived(gid, 'alice', True, self.db))
        self.assertIsNone(chat_service.delete_conversation(gid, 'alice', self.db))

    def test_service_send_to_group_rejected_before_admission(self):
        with patch('services.chat_service._generate') as generate:
            with self.assertRaisesRegex(ValueError, '不存在'):
                chat_service.send_message(15, 'Run this', 'alice', self.db,
                    conversation_id=self.group.id, actor={'id': 'alice', 'workspace_id': 1},
                    _enqueue_web=True)
        generate.assert_not_called()
        self.assertEqual(self.db.query(Message).count(), 2)
        self.assertEqual(self.db.query(ChatRun).count(), 1)

    def test_legacy_queue_never_claims_or_stops_group_work(self):
        self.assertIsNone(chat_queue.clear_queued_chat_followups(self.db, self.group.id, 'alice'))
        self.assertIsNone(chat_queue.stop_chat_run(self.db, self.answer.id, 'alice'))
        with patch.object(chat_service, 'send_message') as send:
            self.assertFalse(chat_queue.consume_one_queued_chat(self.Session))
        send.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.run.status, 'queued')
        self.assertEqual(self.run.attempts, 0)
        self.assertIsNone(self.run.lease_owner)

    def test_private_direct_still_lists_reads_and_renames(self):
        self.assertEqual(self.alice.get(f'/api/chat/{self.direct.id}/messages').status_code, 200)
        response = self.alice.put(f'/api/chat/conversations/{self.direct.id}/title',
                                  json={'title': 'Still private'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['title'], 'Still private')

    def test_group_backlog_does_not_starve_private_worker(self):
        # The legacy candidate LIMIT is 20: group work must be filtered before it.
        self.db.add_all(ChatRun(conversation_id=self.group.id, agent_id=15,
            runtime_name='hermes', execution_mode='provider', status='queued', priority=100)
            for _ in range(21))
        prompt = Message(conversation_id=self.direct.id, role='user', content='Private work')
        answer = Message(conversation_id=self.direct.id, role='agent', content='', status='pending')
        self.db.add_all([prompt, answer])
        self.db.flush()
        run = ChatRun(conversation_id=self.direct.id, agent_id=15,
            user_message_id=prompt.id, agent_message_id=answer.id,
            runtime_name='hermes', execution_mode='provider', status='queued')
        self.db.add(run)
        self.db.commit()
        with patch.object(chat_service, 'send_message', return_value={'error': None}) as send:
            self.assertTrue(chat_queue.consume_one_queued_chat(self.Session))
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs['conversation_id'], self.direct.id)
        self.db.expire_all()
        self.assertEqual(run.status, 'done')
        self.assertEqual(self.db.query(ChatRun).filter_by(
            conversation_id=self.group.id, status='queued').count(), 22)

    def test_legacy_worker_rechecks_kind_after_claim(self):
        # Simulate a post-claim type change; execution must fail closed even
        # after the worker's initial candidate/lock checks passed.
        gid = self.group.id
        self.group.kind = 'direct'
        self.db.commit()
        original_commit = self.Session.class_.commit
        changed = False

        def commit_and_change_kind(session):
            nonlocal changed
            original_commit(session)
            if changed:
                return
            changed = True
            with self.Session() as other:
                other.query(Conversation).filter_by(id=gid).update({'kind': 'group'})
                original_commit(other)

        with patch.object(self.Session.class_, 'commit', commit_and_change_kind), \
             patch.object(chat_service, 'send_message') as send:
            self.assertTrue(chat_queue.consume_one_queued_chat(self.Session))
        send.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.run.status, 'failed')

    def test_online_admission_and_draft_restore_reject_group(self):
        import threading
        from services.execution_control import execution_scope
        with execution_scope(threading.Event()):
            with self.assertRaisesRegex(RuntimeError, '不存在'):
                chat_queue.begin_online_chat_run(self.db, self.group.id,
                    self.prompt.id, self.answer.id, 'hermes', agent_id=15)
        self.run.cancel_requested_at = datetime.datetime.utcnow()
        self.run.restore_prompt_on_cancel = True
        self.db.flush()
        self.assertFalse(chat_queue._restore_stopped_web_prompt(self.db, self.run))
        self.assertEqual(self.db.query(Message).count(), 2)

    def test_open_private_event_stream_rechecks_conversation_kind(self):
        from models.chat_event import ChatEvent
        from routes import chat_api
        cid = self.direct.id
        self.db.add(ChatEvent(conversation_id=cid, owner_id='alice',
                              event_type='chat:before-change', payload={}))
        self.db.commit()

        async def change_kind_and_append():
            with self.Session() as db:
                db.query(Conversation).filter_by(id=cid).update({'kind': 'group'})
                db.add(ChatEvent(conversation_id=cid, owner_id='alice',
                                  event_type='chat:group-secret', payload={}))
                db.commit()

        with patch.object(chat_api, 'SessionLocal', self.Session), \
             patch.object(chat_api, '_chat_event_poll_sleep', change_kind_and_append):
            response = self.alice.get(
                f'/api/chat/conversations/{cid}/events?max_polls=1&since_id=0')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('chat:before-change', response.text)
        self.assertNotIn('chat:group-secret', response.text)
