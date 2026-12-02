"""Durable group SSE replay with current membership on every output."""
import json
import unittest
from unittest.mock import patch

from models.chat_event import ChatEvent
from models.conversation_member import ConversationMember
from models.workspace import WorkspaceMember
from tests._auth_harness import AuthHarness


def events(text):
    result = []
    for chunk in text.split('\n\n'):
        item = {}
        for line in chunk.splitlines():
            if line.startswith('id: '):
                item['id'] = int(line[4:])
            elif line.startswith('event: '):
                item['event'] = line[7:]
            elif line.startswith('data: '):
                item['data'] = json.loads(line[6:])
        if item:
            result.append(item)
    return result


class GroupEventTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member'), ('admin', 'admin')]

    def setUp(self):
        super().setUp()
        self.alice, self.bob, self.admin = [self.client(uid) for uid in ('alice', 'bob', 'admin')]
        self.cid = self.alice.post('/api/chat/groups', json={'title': 'Events'}).json()['id']
        self.base = f'/api/chat/groups/{self.cid}'
        self.member = self.alice.post(self.base + '/members',
            json={'member_kind': 'user', 'user_id': 'bob'}).json()['id']

    def send(self, key):
        response = self.alice.post(self.base + '/messages', json={'content': key, 'client_message_id': key})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def stream(self, client=None, **kwargs):
        replay = '' if kwargs.get('headers', {}).get('Last-Event-ID') else '&since_id=0'
        return (client or self.bob).get(self.base + '/events?max_polls=0' + replay, **kwargs)

    def test_members_receive_owner_independent_events_and_private_sse_rejects_group(self):
        sent = self.send('First')
        response = self.stream()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(events(response.text)[0]['data']['message_id'], sent['message']['id'])
        self.assertEqual(self.stream(self.admin).status_code, 404)
        self.assertEqual(self.alice.get(f'/api/chat/conversations/{self.cid}/events?max_polls=0').status_code, 404)

    def test_last_event_id_replay_does_not_repeat_or_cross_groups(self):
        first = self.send('First')
        second = self.send('Second')
        other = self.alice.post('/api/chat/groups', json={'title': 'Other'}).json()['id']
        self.db.add(ChatEvent(conversation_id=other, owner_id='alice', event_type='message.created',
                              payload={'message_id': 999999, 'secret': 'other group'}))
        self.db.commit()
        response = self.stream(headers={'Last-Event-ID': str(first['event_watermark'])})
        rows = events(response.text)
        self.assertEqual([row['id'] for row in rows], [second['event_watermark']])
        self.assertNotIn('other group', response.text)
        replay = self.stream(headers={'Last-Event-ID': str(second['event_watermark'])})
        self.assertEqual(events(replay.text), [])
        self.assertEqual(self.stream(headers={'Last-Event-ID': 'bad'}).status_code, 400)

    def test_read_state_events_are_only_visible_to_the_reader(self):
        message = self.send('First')['message']['id']
        self.bob.put(self.base + '/read', json={'last_read_message_id': message})
        alice_events = events(self.stream(self.alice).text)
        bob_events = events(self.stream().text)
        self.assertFalse(any(row['event'] == 'read.updated' for row in alice_events))
        self.assertTrue(any(row['event'] == 'read.updated' for row in bob_events))

    def test_more_than_one_batch_is_fully_drained_without_duplicate_ids(self):
        self.db.add_all(ChatEvent(conversation_id=self.cid, owner_id='alice',
            event_type='message.created', payload={'message_id': n}) for n in range(405))
        self.db.commit()
        response = self.stream()
        self.assertEqual(response.status_code, 200, response.text)
        ids = [row['id'] for row in events(response.text)]
        self.assertEqual(len(ids), 405)
        self.assertEqual(ids, sorted(set(ids)))

    def test_poll_rechecks_group_and_workspace_revocation(self):
        from routes import group_chat_api
        for revoke_workspace in (False, True):
            with self.subTest(workspace=revoke_workspace):
                if revoke_workspace:
                    self.alice.post(self.base + '/members', json={'member_kind': 'user', 'user_id': 'bob'})
                self.send(f'before-{revoke_workspace}')
                marker = f'after-revoke-{revoke_workspace}'

                async def revoke_and_append():
                    with self.Session() as db:
                        if revoke_workspace:
                            db.query(WorkspaceMember).filter_by(workspace_id=1, user_id='bob').delete()
                        else:
                            from time_utils import utcnow
                            db.query(ConversationMember).filter_by(id=self.member).update({'left_at': utcnow()})
                        db.add(ChatEvent(conversation_id=self.cid, owner_id='alice',
                            event_type='message.created', payload={'secret': marker}))
                        db.commit()

                with patch.object(group_chat_api, '_group_event_poll_sleep', revoke_and_append):
                    response = self.bob.get(self.base + '/events?max_polls=1&since_id=0')
                self.assertEqual(response.status_code, 200, response.text)
                self.assertNotIn(marker, response.text)
                self.assertEqual(self.stream().status_code, 404)

    def test_each_output_rechecks_membership_even_with_buffered_batch(self):
        from services import chat_events
        self.send('First')
        self.send('Second')
        original = chat_events.read_next_group_event
        seen = 0

        def revoke_before_second(db, conversation_id, actor, cursor):
            nonlocal seen
            seen += 1
            if seen == 2:
                with self.Session() as remover:
                    from time_utils import utcnow
                    remover.query(ConversationMember).filter_by(id=self.member).update({'left_at': utcnow()})
                    remover.commit()
            return original(db, conversation_id, actor, cursor)

        with patch.object(chat_events, 'read_next_group_event', revoke_before_second):
            response = self.stream()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(events(response.text)), 1)

    def test_new_subscription_starts_at_tail_and_page_watermark_closes_the_gap(self):
        self.send('First')
        page = self.bob.get(self.base + '/messages').json()
        initial = self.bob.get(self.base + '/events?max_polls=0')
        self.assertEqual(initial.status_code, 200, initial.text)
        self.assertEqual(events(initial.text), [])
        second = self.send('Second')
        response = self.stream(headers={'Last-Event-ID': str(page['event_watermark'])})
        self.assertEqual([row['data']['message_id'] for row in events(response.text)], [second['message']['id']])

    def _assert_rejoin_ends_old_stream(self, workspace=False):
        from routes import group_chat_api
        before = self.send('Before rejoin')['event_watermark']
        membership_id = self.db.query(WorkspaceMember.id).filter_by(workspace_id=1, user_id='bob').scalar()
        self.db.rollback()

        async def remove_rejoin_and_append():
            if workspace:
                removed = self.admin.delete(f'/api/workspaces/1/members/{membership_id}')
            else:
                removed = self.alice.delete(self.base + f'/members/{self.member}')
            self.assertEqual(removed.status_code, 204, removed.text)
            with self.Session() as db:
                db.add(ChatEvent(conversation_id=self.cid, owner_id='alice',
                    event_type='message.created', payload={'marker': 'while-away'}))
                db.commit()
            if workspace:
                restored = self.admin.post('/api/workspaces/1/members', json={'user_id': 'bob'})
            else:
                restored = self.alice.post(self.base + '/members', json={'member_kind': 'user', 'user_id': 'bob'})
            self.assertEqual(restored.status_code, 201, restored.text)
            with self.Session() as db:
                db.add(ChatEvent(conversation_id=self.cid, owner_id='alice',
                    event_type='message.created', payload={'marker': 'after-rejoin'}))
                db.commit()

        with patch.object(group_chat_api, '_group_event_poll_sleep', remove_rejoin_and_append):
            old = self.bob.get(self.base + f'/events?max_polls=1&since_id={before}')
        self.assertEqual(old.status_code, 200, old.text)
        self.assertNotIn('while-away', old.text)
        self.assertNotIn('after-rejoin', old.text)
        fresh = self.stream(headers={'Last-Event-ID': str(before)})
        self.assertIn('while-away', fresh.text)
        self.assertIn('after-rejoin', fresh.text)

    def test_group_remove_and_rejoin_invalidates_original_subscription(self):
        self._assert_rejoin_ends_old_stream()

    def test_workspace_remove_and_rejoin_invalidates_original_subscription(self):
        self._assert_rejoin_ends_old_stream(workspace=True)

    def test_group_event_allocation_serializes_out_of_order_commit_attempts(self):
        from concurrent.futures import ThreadPoolExecutor, TimeoutError
        from services.chat_events import record_chat_event
        import threading
        first_allocated, release, second_started = threading.Event(), threading.Event(), threading.Event()

        def first_writer():
            with self.Session() as db:
                row = record_chat_event(db, self.cid, 'message.created', {'order': 'first'})
                db.flush()
                event_id = row.id
                first_allocated.set()
                if not release.wait(5):
                    raise AssertionError('first writer not released')
                db.commit()
                return event_id

        def second_writer():
            with self.Session() as db:
                second_started.set()
                row = record_chat_event(db, self.cid, 'message.created', {'order': 'second'})
                db.flush()
                event_id = row.id
                db.commit()
                return event_id

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(first_writer)
            self.assertTrue(first_allocated.wait(5))
            second = pool.submit(second_writer)
            try:
                self.assertTrue(second_started.wait(5))
                with self.assertRaises(TimeoutError):
                    second.result(timeout=.2)
            finally:
                release.set()
            first_id, second_id = first.result(timeout=5), second.result(timeout=5)
        self.assertLess(first_id, second_id)
        self.assertEqual([row['id'] for row in events(self.stream().text)], [first_id, second_id])
