"""Actual isolated redis-server + random MySQL integration; no fakeredis."""
import json
import asyncio
import math
import os
import shutil
import statistics
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import redis
from sqlalchemy import event
from models.conversation import Conversation
from models.message import Message
from tests._auth_harness import AuthHarness


class GroupCacheNamespaceTests(unittest.TestCase):
    def test_mysql_socket_target_separates_cache_without_credential_material(self):
        from types import SimpleNamespace
        from sqlalchemy.engine import make_url
        from services import group_cache
        scope = {'workspace_id': 1, 'conversation_id': 1, 'user_id': 'alice'}

        def key(socket, password='example', token='example-token'):
            url = make_url(f'mysql+pymysql://cache_user:{password}@/same_database').update_query_dict(
                {'unix_socket': socket, 'password': password, 'token': token})
            with patch('database.engine', SimpleNamespace(url=url)):
                return group_cache.cache_key('messages', scope)

        first = key('/tmp/mysql-first.sock')
        second = key('/tmp/mysql-second.sock')
        self.assertNotEqual(first, second)
        self.assertEqual(first, key('/tmp/mysql-first.sock', password='rotated', token='rotated-token'))
        self.assertNotIn('mysql-first.sock', first)
        self.assertNotIn('example', first)


class GroupRedisCacheTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member'), ('admin', 'admin')]

    @classmethod
    def setUpClass(cls):
        if not shutil.which('redis-server'):
            raise RuntimeError('These integration tests require a real redis-server binary')
        cls.redis_tmp = tempfile.TemporaryDirectory(prefix='af_redis_test_')
        cls.socket = os.path.join(cls.redis_tmp.name, 'redis.sock')
        cls.redis_url = 'unix://' + cls.socket
        cls.start_redis()

    @classmethod
    def start_redis(cls):
        cls.redis_process = subprocess.Popen(['redis-server', '--port', '0', '--unixsocket', cls.socket,
            '--unixsocketperm', '700', '--save', '', '--appendonly', 'no',
            '--maxmemory', '16mb', '--maxmemory-policy', 'allkeys-lru'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        probe = redis.Redis.from_url(cls.redis_url, socket_timeout=.2, socket_connect_timeout=.2)
        deadline = time.monotonic() + 5
        try:
            while time.monotonic() < deadline:
                try:
                    if probe.ping():
                        return
                except redis.RedisError:
                    time.sleep(.02)
            raise RuntimeError('Isolated Redis did not start')
        finally:
            probe.close()

    @classmethod
    def stop_redis(cls):
        if cls.redis_process.poll() is None:
            cls.redis_process.terminate()
            cls.redis_process.wait(timeout=5)

    @classmethod
    def tearDownClass(cls):
        cls.stop_redis()
        cls.redis_tmp.cleanup()

    def setUp(self):
        super().setUp()
        import config
        self.config_patch = patch.object(config, 'REDIS_URL', self.redis_url, create=True)
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)
        self.redis = redis.Redis.from_url(self.redis_url, decode_responses=True)
        self.redis.flushdb()  # Only this suite's private Unix-socket instance.
        self.addCleanup(self.redis.close)
        self.alice, self.bob = self.client('alice'), self.client('bob')
        created = self.alice.post('/api/chat/groups', json={'title': 'Cached'}).json()
        self.cid, self.workspace_id = created['id'], created['workspace_id']
        self.base = f'/api/chat/groups/{self.cid}'
        self.member = self.alice.post(self.base + '/members',
            json={'member_kind': 'user', 'user_id': 'bob'}).json()['id']
        self.ids = [self.send(str(n))['message']['id'] for n in range(3)]

    def send(self, key):
        response = self.alice.post(self.base + '/messages', json={'content': 'Message ' + key, 'client_message_id': key})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def cache_keys(self):
        return list(self.redis.scan_iter('agentflow:group:*'))

    def test_hot_cache_avoids_message_sql_and_matches_cold_page(self):
        selects = []

        def observe(_c, _cur, sql, _p, _ctx, _many):
            if sql.lstrip().upper().startswith('SELECT') and ('FROM messages' in sql or 'FROM message_mentions' in sql):
                selects.append(sql)

        event.listen(self.engine, 'before_cursor_execute', observe)
        try:
            cold = self.bob.get(self.base + '/messages?limit=2')
            self.assertEqual(cold.status_code, 200, cold.text)
            self.assertGreater(len(selects), 0)
            selects.clear()
            warm = self.bob.get(self.base + '/messages?limit=2')
            self.assertEqual(warm.json(), cold.json())
            self.assertEqual(selects, [])
        finally:
            event.remove(self.engine, 'before_cursor_execute', observe)
        self.assertTrue(self.cache_keys())
        self.assertTrue(all(0 < self.redis.ttl(key) <= 60 for key in self.cache_keys()))

    def test_async_subscription_wakes_on_committed_message(self):
        from services import group_cache

        async def scenario():
            opened = await group_cache.open_async_subscription(self.workspace_id, self.cid)
            self.assertIsNotNone(opened)
            client, subscription = opened
            try:
                await asyncio.to_thread(self.send, 'async-sse-wake')
                for _ in range(3):
                    if await group_cache.wait_async_subscription(subscription, 1):
                        return
                self.fail('committed message did not wake async subscription')
            finally:
                await subscription.aclose()
                await client.aclose()

        asyncio.run(scenario())

    def test_limit_direction_and_read_cursor_cannot_share_wrong_cached_value(self):
        last = self.bob.get(self.base + '/messages?limit=1').json()
        two = self.bob.get(self.base + '/messages?limit=2').json()
        older = self.bob.get(self.base + f'/messages?limit=1&before_id={self.ids[-1]}').json()
        newer = self.bob.get(self.base + f'/messages?limit=1&after_id={self.ids[0]}').json()
        self.assertEqual([r['id'] for r in last['messages']], self.ids[-1:])
        self.assertEqual([r['id'] for r in two['messages']], self.ids[-2:])
        self.assertEqual(older['messages'][0]['id'], self.ids[1])
        self.assertEqual(newer['messages'][0]['id'], self.ids[1])
        self.assertGreaterEqual(len(self.cache_keys()), 4)
        self.assertEqual(self.bob.get(self.base + '/unread').json()['unread_count'], 3)
        self.assertEqual(self.alice.get(self.base + '/unread').json()['unread_count'], 0)
        self.bob.put(self.base + '/read', json={'last_read_message_id': self.ids[-1]})
        self.assertEqual(self.bob.get(self.base + '/unread').json()['unread_count'], 0)

    def test_revoked_member_cannot_read_existing_cache(self):
        self.assertEqual(self.bob.get(self.base + '/messages').status_code, 200)
        self.bob.get(self.base + '/unread')
        old_keys = self.cache_keys()
        self.assertTrue(old_keys)
        self.alice.delete(self.base + f'/members/{self.member}')
        self.assertEqual(self.bob.get(self.base + '/messages').status_code, 404)
        self.assertEqual(self.bob.get(self.base + '/unread').status_code, 404)
        self.assertTrue(any(self.redis.exists(key) for key in old_keys))

    def test_mysql_watermark_ignores_stale_cache_after_publish_failure_edit_and_delete(self):
        old = self.bob.get(self.base + '/messages').json()
        with patch.object(redis.Redis, 'publish', side_effect=redis.ConnectionError('offline')):
            created = self.send('new')
        page = self.bob.get(self.base + '/messages').json()
        self.assertGreater(page['event_watermark'], old['event_watermark'])
        self.assertIn(created['message']['id'], [row['id'] for row in page['messages']])
        from services.chat_events import record_chat_event
        with self.Session() as db:
            db.query(Conversation).filter_by(id=self.cid).with_for_update().one()
            db.get(Message, self.ids[0]).content = 'Edited'
            record_chat_event(db, self.cid, 'message.updated', {'message_id': self.ids[0]})
            db.commit()
        self.assertEqual(self.bob.get(self.base + '/messages').json()['messages'][0]['content'], 'Edited')
        with self.Session() as db:
            db.query(Conversation).filter_by(id=self.cid).with_for_update().one()
            db.query(Message).filter_by(id=self.ids[0]).delete()
            record_chat_event(db, self.cid, 'message.deleted', {'message_id': self.ids[0]})
            db.commit()
        self.assertNotIn(self.ids[0], [row['id'] for row in self.bob.get(self.base + '/messages').json()['messages']])

    def test_redis_clear_corruption_and_real_process_failure_fall_back_to_mysql(self):
        expected = self.bob.get(self.base + '/messages').json()
        self.assertTrue(self.cache_keys())
        for key in self.cache_keys():
            self.redis.set(key, 'invalid JSON', ex=30)
        self.assertEqual(self.bob.get(self.base + '/messages').json(), expected)
        self.redis.flushdb()
        self.assertEqual(self.bob.get(self.base + '/messages').json(), expected)
        self.stop_redis()
        try:
            self.assertEqual(self.bob.get(self.base + '/messages').json(), expected)
            self.assertEqual(self.bob.get(self.base + '/unread').json()['unread_count'], 3)
            self.send('while-redis-down')
        finally:
            self.start_redis()
        self.assertEqual(len(self.bob.get(self.base + '/messages').json()['messages']), 4)

    def test_real_pubsub_wakes_without_becoming_message_store(self):
        from concurrent.futures import ThreadPoolExecutor
        from services import group_cache
        channel = group_cache.channel_name(self.workspace_id, self.cid)
        with ThreadPoolExecutor(max_workers=1) as pool:
            waiting = pool.submit(group_cache.wait_for_group_event, self.workspace_id, self.cid, 2)
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if self.redis.pubsub_numsub(channel)[0][1] == 1:
                    break
                time.sleep(.01)
            else:
                self.fail('No real Redis subscriber')
            sent = self.send('wake')
            self.assertTrue(waiting.result(timeout=2))
        response = self.bob.get(self.base + f'/events?max_polls=0&since_id={sent["event_watermark"] - 1}')
        self.assertIn(f'"message_id": {sent["message"]["id"]}', response.text)

    def test_cache_payload_bound_and_disabled_configuration(self):
        from services import group_cache
        import config
        self.assertFalse(group_cache.put_json('agentflow:group:oversize', {'data': 'x' * (512 * 1024)}))
        self.assertFalse(self.redis.exists('agentflow:group:oversize'))
        with patch.object(config, 'REDIS_URL', ''):
            response = self.bob.get(self.base + '/messages')
        self.assertEqual(response.status_code, 200, response.text)

    def test_measure_cold_hot_and_failure_p95_hit_rate_and_sql_count(self):
        from services import group_cache
        body = '项目协作上下文与验收说明。' * 70
        for index in range(50):
            response = self.alice.post(self.base + '/messages', json={
                'content': body, 'client_message_id': f'benchmark-medium-{index}'})
            self.assertEqual(response.status_code, 201, response.text)
        samples = 20
        measurements = {}
        sql_count = [0]
        total_sql = [0]

        def observe(_c, _cur, sql, _p, _ctx, _many):
            if sql.lstrip().upper().startswith('SELECT'):
                total_sql[0] += 1
            if sql.lstrip().upper().startswith('SELECT') and ('FROM messages' in sql or 'FROM message_mentions' in sql):
                sql_count[0] += 1

        event.listen(self.engine, 'before_cursor_execute', observe)
        try:
            for mode in ('cold', 'hot', 'failure'):
                if mode == 'hot':
                    self.bob.get(self.base + '/messages')
                if mode == 'failure':
                    self.stop_redis()
                group_cache.reset_statistics()
                sql_count[0] = 0
                total_sql[0] = 0
                timings = []
                try:
                    for _ in range(samples):
                        if mode == 'cold':
                            self.redis.flushdb()
                        started = time.perf_counter()
                        response = self.bob.get(self.base + '/messages')
                        timings.append((time.perf_counter() - started) * 1000)
                        self.assertEqual(response.status_code, 200, response.text)
                        self.assertEqual(len(response.json()['messages']), 50)
                    stats = group_cache.statistics()
                    measurements[mode] = {'p95_ms': round(sorted(timings)[math.ceil(.95 * len(timings)) - 1], 3),
                        'median_ms': round(statistics.median(timings), 3), 'message_sql': sql_count[0],
                        'total_selects': total_sql[0],
                        'hits': stats['hits'], 'misses': stats['misses'], 'errors': stats['errors'],
                        'hit_rate': stats['hits'] / max(1, stats['hits'] + stats['misses'] + stats['errors'])}
                finally:
                    if mode == 'failure':
                        self.start_redis()
        finally:
            event.remove(self.engine, 'before_cursor_execute', observe)
        self.assertEqual(measurements['hot']['hits'], samples)
        self.assertEqual(measurements['hot']['message_sql'], 0)
        self.assertGreater(measurements['cold']['message_sql'], 0)
        self.assertGreater(measurements['failure']['message_sql'], 0)
        print('GROUP_CACHE_BENCHMARK ' + json.dumps({'page_messages': 50, 'body_characters': len(body),
            'samples_per_mode': samples, 'results': measurements}, sort_keys=True))

    def test_late_old_page_fill_cannot_replace_new_watermark_cache(self):
        from concurrent.futures import ThreadPoolExecutor
        from services import group_cache
        import threading
        captured, release = [], threading.Event()
        original_put = group_cache.put_json

        def capture_old_fill(key, value):
            captured.append((key, value))
            return False  # Simulate an asynchronously delayed cache write.

        with patch.object(group_cache, 'put_json', capture_old_fill):
            old = self.bob.get(self.base + '/messages').json()
        self.assertEqual(len(captured), 1)

        def delayed_fill():
            if not release.wait(5):
                raise AssertionError('late fill was not released')
            return original_put(*captured[0])

        with ThreadPoolExecutor(max_workers=1) as pool:
            late = pool.submit(delayed_fill)
            try:
                added = self.send('racing-write')
                newer = self.bob.get(self.base + '/messages').json()
                self.assertGreater(newer['event_watermark'], old['event_watermark'])
            finally:
                release.set()
            self.assertTrue(late.result(timeout=5))
        final = self.bob.get(self.base + '/messages').json()
        self.assertEqual(final, newer)
        self.assertIn(added['message']['id'], [row['id'] for row in final['messages']])

    def test_notification_lost_between_sql_poll_and_subscription_is_replayed(self):
        from services import group_cache
        original_wait = group_cache.wait_for_group_event
        watermark = self.bob.get(self.base + '/messages').json()['event_watermark']
        emitted = []

        def publish_before_subscribe(workspace_id, conversation_id, timeout):
            self.assertEqual(self.redis.pubsub_numsub(group_cache.channel_name(workspace_id, conversation_id))[0][1], 0)
            emitted.append(self.send('subscription-gap')['message']['id'])
            return original_wait(workspace_id, conversation_id, .05)

        with patch.object(group_cache, 'wait_for_group_event', publish_before_subscribe):
            response = self.bob.get(self.base + f'/events?since_id={watermark}&max_polls=1')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(emitted), 1)
        self.assertIn(f'"message_id": {emitted[0]}', response.text)

    def test_measure_prewarmed_100_read_cold_hot(self):
        from services import group_cache
        body = '项目协作上下文与验收说明。' * 70
        for index in range(50):
            response = self.alice.post(self.base + '/messages', json={
                'content': body, 'client_message_id': f'prewarmed-medium-{index}'})
            self.assertEqual(response.status_code, 201, response.text)
        results, counters = {}, {'total_selects': 0, 'message_sql': 0}

        def observe(_c, _cur, sql, _p, _ctx, _many):
            if sql.lstrip().upper().startswith('SELECT'):
                counters['total_selects'] += 1
                if 'FROM messages' in sql or 'FROM message_mentions' in sql:
                    counters['message_sql'] += 1

        event.listen(self.engine, 'before_cursor_execute', observe)
        try:
            for mode in ('cold', 'hot'):
                for _ in range(5):
                    if mode == 'cold':
                        self.redis.flushdb()
                    self.assertEqual(self.bob.get(self.base + '/messages').status_code, 200)
                counters.update(total_selects=0, message_sql=0)
                group_cache.reset_statistics()
                timings = []
                for _ in range(100):
                    if mode == 'cold':
                        self.redis.flushdb()
                    started = time.perf_counter()
                    response = self.bob.get(self.base + '/messages')
                    timings.append((time.perf_counter() - started) * 1000)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(len(response.json()['messages']), 50)
                stats = group_cache.statistics()
                results[mode] = {'p95_ms': round(sorted(timings)[94], 3),
                    'median_ms': round(statistics.median(timings), 3), **counters,
                    'hits': stats['hits'], 'misses': stats['misses'], 'errors': stats['errors']}
        finally:
            event.remove(self.engine, 'before_cursor_execute', observe)
        self.assertEqual(results['hot']['hits'], 100)
        self.assertEqual(results['hot']['message_sql'], 0)
        print('GROUP_CACHE_PREWARMED_100 ' + json.dumps({'page_messages': 50,
            'body_characters': len(body), 'warmups_per_mode': 5, 'samples_per_mode': 100,
            'results': results}, sort_keys=True))
