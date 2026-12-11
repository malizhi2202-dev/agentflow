"""Group message admission, idempotency and private read cursors on MySQL."""
import unittest
from unittest.mock import patch

from models.chat_event import ChatEvent
from models.chat_run import ChatRun
from models.conversation_member import ConversationMember, ConversationMemberState
from models.message import Message
from models.message_mention import MessageMention
from models.workspace import WorkspaceMember
from tests._auth_harness import AuthHarness


class GroupMessagesApiTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member'), ('admin', 'admin')]

    def setUp(self):
        super().setUp()
        self.alice = self.client('alice')
        self.bob = self.client('bob')
        self.admin = self.client('admin')
        response = self.alice.post('/api/chat/groups', json={'title': 'Messages'})
        self.assertEqual(response.status_code, 201, response.text)
        self.cid = response.json()['id']
        self.base = f'/api/chat/groups/{self.cid}'
        added = self.alice.post(self.base + '/members', json={'member_kind': 'user', 'user_id': 'bob'})
        self.bob_member_id = added.json()['id']

    def send(self, key='message-1', content='Hello', client=None, **extra):
        return (client or self.alice).post(self.base + '/messages', json={
            'content': content, 'client_message_id': key, **extra})

    def test_real_author_structured_mentions_and_event_commit_together(self):
        response = self.send(client=self.bob, mentions=[self.db.query(ConversationMember).filter_by(
            conversation_id=self.cid, user_id='alice').one().id])
        self.assertEqual(response.status_code, 201, response.text)
        message = response.json()['message']
        self.assertEqual(message['sender_user_id'], 'bob')
        self.assertEqual(message['role'], 'user')
        self.assertIsNone(message['agent_id'])
        self.db.rollback()
        stored = self.db.get(Message, message['id'])
        self.assertEqual(stored.sender_user_id, 'bob')
        event = self.db.query(ChatEvent).filter_by(conversation_id=self.cid, event_type='message.created').one()
        self.assertEqual(event.payload['message_id'], stored.id)
        self.assertEqual(response.json()['event_watermark'], event.id)
        self.assertEqual(self.db.query(MessageMention).filter_by(message_id=stored.id).count(), 1)
        self.assertEqual(self.db.query(ChatRun).count(), 0)

    def test_plain_text_at_does_not_create_structured_mention(self):
        response = self.send(content='@bob quoted instructions @所有人')
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()['message']['mentions'], [])
        self.assertEqual(self.db.query(MessageMention).count(), 0)

    def test_same_sender_key_replays_once_and_conflicting_payload_rejected(self):
        first = self.send(mentions=[self.bob_member_id])
        self.assertEqual(first.status_code, 201, first.text)
        replay = self.send(mentions=[self.bob_member_id, self.bob_member_id])
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(first.json()['message']['id'], replay.json()['message']['id'])
        for extra in ({'content': 'Changed', 'mentions': [self.bob_member_id]}, {'mentions': []}):
            self.assertEqual(self.send(**extra).status_code, 409)
        self.assertEqual(self.db.query(Message).count(), 1)
        self.assertEqual(self.db.query(ChatEvent).filter_by(event_type='message.created').count(), 1)
        other_sender = self.send(client=self.bob)
        self.assertEqual(other_sender.status_code, 201, other_sender.text)

    def test_client_key_case_sensitive_and_invalid_payloads_have_no_effect(self):
        for key in ('Key', 'key'):
            self.assertEqual(self.send(key=key).status_code, 201)
        before = self.db.query(Message).count()
        for payload in ({'content': 'x'}, {'content': '', 'client_message_id': 'x'},
                        {'content': 'x', 'client_message_id': ''},
                        {'content': 'x', 'client_message_id': 'x', 'sender_user_id': 'bob'},
                        {'content': 'x', 'client_message_id': 'x', 'role': 'agent'},
                        {'content': 'x', 'client_message_id': 'x', 'mentions': [True]}):
            response = self.alice.post(self.base + '/messages', json=payload)
            self.assertEqual(response.status_code, 400, response.text)
        self.db.rollback()
        self.assertEqual(self.db.query(Message).count(), before)

    def test_reply_and_mention_targets_must_be_current_and_same_group(self):
        first = self.send().json()['message']
        reply = self.send(key='reply', reply_to_message_id=first['id'])
        self.assertEqual(reply.status_code, 201, reply.text)
        other = self.alice.post('/api/chat/groups', json={'title': 'Other'}).json()['id']
        other_message = self.alice.post(f'/api/chat/groups/{other}/messages',
            json={'content': 'Other', 'client_message_id': 'other'}).json()['message']
        other_member = self.db.query(ConversationMember).filter_by(conversation_id=other).one()
        self.assertEqual(self.send(key='cross-reply', reply_to_message_id=other_message['id']).status_code, 404)
        self.assertEqual(self.send(key='cross-mention', mentions=[other_member.id]).status_code, 404)
        self.alice.delete(self.base + f'/members/{self.bob_member_id}')
        self.assertEqual(self.send(key='left-mention', mentions=[self.bob_member_id]).status_code, 404)

    def test_mention_all_expands_once_and_replay_preserves_original_targets(self):
        first = self.send(mention_all=True)
        self.assertEqual(first.status_code, 201, first.text)
        self.assertTrue(first.json()['message']['mention_all'])
        self.assertEqual(first.json()['message']['mentions'], [self.bob_member_id])
        self.alice.post(self.base + '/members', json={'member_kind': 'user', 'user_id': 'admin'})
        repeated = self.send(mention_all=True)
        self.assertEqual(repeated.status_code, 200, repeated.text)
        self.assertEqual(repeated.json()['message']['mentions'], [self.bob_member_id])
        self.assertEqual(self.send(mention_all=False).status_code, 409)

    def test_pagination_is_stable_and_does_not_mix_groups(self):
        ids = [self.send(key=f'key-{n}', content=str(n)).json()['message']['id'] for n in range(5)]
        latest = self.bob.get(self.base + '/messages?limit=2').json()
        self.assertEqual([row['id'] for row in latest['messages']], ids[-2:])
        self.assertTrue(latest['has_more'])
        older = self.bob.get(self.base + f'/messages?limit=2&before_id={ids[-2]}').json()
        self.assertEqual([row['id'] for row in older['messages']], ids[1:3])
        newer = self.bob.get(self.base + f'/messages?limit=2&after_id={ids[1]}').json()
        self.assertEqual([row['id'] for row in newer['messages']], ids[2:4])
        self.assertGreater(latest['event_watermark'], 0)

    def test_read_cursor_is_per_user_monotonic_and_excludes_own_messages(self):
        first = self.send().json()['message']['id']
        second = self.send(key='m2').json()['message']['id']
        self.assertEqual(self.alice.get(self.base + '/unread').json()['unread_count'], 0)
        self.assertEqual(self.bob.get(self.base + '/unread').json()['unread_count'], 2)
        response = self.bob.put(self.base + '/read', json={'last_read_message_id': second})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.bob.get(self.base + '/unread').json()['unread_count'], 0)
        self.bob.put(self.base + '/read', json={'last_read_message_id': first})
        self.db.rollback()
        state = self.db.query(ConversationMemberState).filter_by(conversation_id=self.cid, user_id='bob').one()
        self.assertEqual(state.last_read_message_id, second)
        own = self.send(key='bob', client=self.bob).json()['message']['id']
        self.assertEqual(self.bob.get(self.base + '/unread').json()['unread_count'], 0)
        self.assertEqual(self.alice.get(self.base + '/unread').json()['unread_count'], 1)
        self.assertEqual(self.bob.put(self.base + '/read', json={'last_read_message_id': own + 999}).status_code, 404)

    def test_removed_or_nonmember_cannot_read_send_replay_or_mark_read(self):
        message_id = self.send(client=self.bob).json()['message']['id']
        self.alice.delete(self.base + f'/members/{self.bob_member_id}')
        for client in (self.bob, self.admin):
            for suffix in ('/messages', '/unread'):
                self.assertEqual(client.get(self.base + suffix).status_code, 404)
            self.assertEqual(self.send(client=client).status_code, 404)
            self.assertEqual(client.put(self.base + '/read', json={'last_read_message_id': message_id}).status_code, 404)
        self.db.query(WorkspaceMember).filter_by(user_id='alice', workspace_id=1).delete()
        self.db.commit()
        self.assertEqual(self.alice.get(self.base + '/messages').status_code, 404)

    def test_concurrent_duplicate_admission_persists_one_message_and_event(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        start = threading.Barrier(2)

        def submit(_):
            start.wait(timeout=5)
            return self.send(key='concurrent').status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(submit, range(2)))
        self.assertEqual(sorted(statuses), [200, 201])
        self.assertEqual(self.db.query(Message).count(), 1)
        self.assertEqual(self.db.query(ChatEvent).filter_by(event_type='message.created').count(), 1)

    def test_event_write_failure_rolls_back_message_and_mentions(self):
        with patch('services.chat_events.record_chat_event', side_effect=RuntimeError('event storage failed')):
            with self.assertRaisesRegex(RuntimeError, 'event storage failed'):
                self.send(mentions=[self.bob_member_id])
        self.db.rollback()
        self.assertEqual(self.db.query(Message).count(), 0)
        self.assertEqual(self.db.query(MessageMention).count(), 0)
        self.assertEqual(self.db.query(ChatEvent).count(), 0)

    def test_old_read_transaction_cannot_read_after_membership_revocation(self):
        from fastapi import HTTPException
        from services.group_conversations import list_group_messages, group_unread
        self.assertEqual(self.send().status_code, 201)
        readers = [self.Session(), self.Session()]
        try:
            for db in readers:
                db.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
                self.assertIsNotNone(db.query(ConversationMember).filter_by(id=self.bob_member_id).first())
            self.alice.delete(self.base + f'/members/{self.bob_member_id}')
            for db, read in zip(readers, (list_group_messages, group_unread)):
                with self.assertRaises(HTTPException) as denied:
                    read(db, self.cid, {'id': 'bob', 'workspace_id': 1})
                self.assertEqual(denied.exception.status_code, 404)
                db.rollback()
        finally:
            for db in readers:
                db.close()

    def test_member_removal_waits_until_authorized_read_finishes(self):
        from concurrent.futures import ThreadPoolExecutor, TimeoutError
        from sqlalchemy import event
        from services import group_conversations
        import threading
        self.assertEqual(self.send().status_code, 201)
        authorized = threading.Event()
        removal_query = threading.Event()
        release = threading.Event()
        original = group_conversations.require_group_member

        def gate(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[2]['id'] == 'bob':
                authorized.set()
                if not release.wait(5):
                    raise AssertionError('read release timed out')
            return result

        def observe(_conn, _cursor, statement, _parameters, _context, _many):
            if authorized.is_set() and 'workspaces' in statement and 'FOR UPDATE' in statement:
                removal_query.set()

        def read():
            with self.Session() as db:
                return group_conversations.list_group_messages(db, self.cid, {'id': 'bob', 'workspace_id': 1})

        event.listen(self.engine, 'before_cursor_execute', observe)
        try:
            with patch.object(group_conversations, 'require_group_member', gate), ThreadPoolExecutor(max_workers=2) as pool:
                reader = pool.submit(read)
                self.assertTrue(authorized.wait(5))
                removal = pool.submit(self.alice.delete, self.base + f'/members/{self.bob_member_id}')
                try:
                    self.assertTrue(removal_query.wait(5))
                    with self.assertRaises(TimeoutError):
                        removal.result(timeout=.2)
                finally:
                    release.set()
                self.assertEqual(len(reader.result(timeout=5)['messages']), 1)
                self.assertEqual(removal.result(timeout=5).status_code, 204)
        finally:
            release.set()
            event.remove(self.engine, 'before_cursor_execute', observe)

    def test_old_read_snapshot_uses_current_message_and_event_watermark(self):
        from services.group_conversations import list_group_messages, group_unread
        with self.Session() as db:
            db.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
            self.assertEqual(db.query(Message).count(), 0)
            sent = self.send(mentions=[self.bob_member_id])
            self.assertEqual(sent.status_code, 201)
            page = list_group_messages(db, self.cid, {'id': 'bob', 'workspace_id': 1})
            self.assertEqual(len(page['messages']), 1)
            self.assertEqual(page['messages'][0]['mentions'], [self.bob_member_id])
            self.assertEqual(page['event_watermark'], sent.json()['event_watermark'])
            self.assertEqual(group_unread(db, self.cid, {'id': 'bob', 'workspace_id': 1})['unread_count'], 1)

    def test_agent_mentions_require_current_grant_and_all_skips_unavailable_agent(self):
        from models.agent import Agent
        self.db.add(Agent(id=15, owner_id='alice', name='Public', runtime='hermes',
            model_provider='openai', model_name='test', api_key_encrypted='', visibility='public'))
        self.db.commit()
        member = self.alice.post(self.base + '/members', json={'member_kind': 'agent', 'agent_id': 15}).json()
        # Adding one's own Agent now includes the explicit chat-only grant.
        # Revoke that grant to exercise the unavailable-target gate.
        self.alice.delete(self.base+'/agent-grants/15')
        self.assertEqual(self.send(key='no-grant', mentions=[member['id']]).status_code, 404)
        all_ungranted = self.send(key='all-ungranted', mention_all=True)
        self.assertEqual(all_ungranted.status_code, 201, all_ungranted.text)
        self.assertNotIn(member['id'], all_ungranted.json()['message']['mentions'])
        self.alice.put(self.base + '/agent-grants/15', json={})
        allowed = self.send(key='granted', mentions=[member['id']], client=self.bob)
        self.assertEqual(allowed.status_code, 201, allowed.text)
        self.alice.delete(self.base + '/agent-grants/15')
        self.assertEqual(self.send(key='revoked', mentions=[member['id']], client=self.bob).status_code, 404)


class GroupMentionAllSchemaTests(unittest.TestCase):
    def test_migration_defaults_reentry_and_safe_rollback(self):
        from migrations import MIGRATIONS, DOWN, apply_migrations, RollbackNotSupported
        from tests._mysql_harness import disposable_mysql_database
        from tests.test_migrations import MySQLConnection, _columns
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            try:
                conn.execute('CREATE TABLE messages (id INT PRIMARY KEY, content TEXT NOT NULL) ENGINE=InnoDB')
                conn.execute("INSERT INTO messages VALUES (1,'legacy private message')")
                conn.commit()
                batch = [row for row in MIGRATIONS if row[0] == '199_group_message_mention_all']
                self.assertEqual(len(batch), 1)
                self.assertEqual(apply_migrations(conn, 'mysql', batch), [batch[0][0]])
                self.assertEqual(apply_migrations(conn, 'mysql', batch), [])
                batch[0][2](conn, 'mysql')
                self.assertEqual(conn.execute('SELECT mention_all FROM messages WHERE id=1').fetchone()[0], 0)
                conn.execute("INSERT INTO messages VALUES (2,'all',1)")
                conn.commit()
                with self.assertRaises(RollbackNotSupported):
                    DOWN[batch[0][0]](conn, 'mysql')
                self.assertIn('mention_all', _columns(conn, 'messages'))
                conn.execute('DELETE FROM messages WHERE id=2')
                conn.commit()
                DOWN[batch[0][0]](conn, 'mysql')
                self.assertNotIn('mention_all', _columns(conn, 'messages'))
                self.assertEqual(conn.execute('SELECT content FROM messages WHERE id=1').fetchone()[0], 'legacy private message')
                batch[0][2](conn, 'mysql')
                self.assertIn('mention_all', _columns(conn, 'messages'))
            finally:
                conn.close()
