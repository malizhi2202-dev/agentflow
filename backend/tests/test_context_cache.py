import os
import unittest
from unittest.mock import MagicMock, patch

import redis
from services.context_cache import TextCache


class ContextCacheTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {'CONTEXT_CACHE_KEY':'isolated-test',
            'CONTEXT_REDIS_URL':'redis://unit.invalid', 'CONTEXT_REDIS_SENTINELS':''}))
        self.store = {}
        self.wire = MagicMock()
        self.wire.mget.side_effect = lambda keys: [self.store.get(k) for k in keys]
        self.wire.pipeline.return_value.__enter__.return_value.set.side_effect = (
            lambda k,v,ex: self.store.update({k:v}))
        self.enterContext(patch('services.context_cache._client', return_value=self.wire))

    def test_shared_hits_ciphertext_and_version_change(self):
        a, b = TextCache(), TextCache()
        self.assertEqual(a.fetch(['v1'], lambda keys: {'v1':'private note'})['v1'], 'private note')
        self.assertNotIn(b'private note', self.store['v1'])
        self.assertEqual(b.fetch(['v1'], self.fail)['v1'], 'private note')
        self.assertEqual(b.fetch(['v1'], self.fail)['v1'], 'private note')
        self.assertEqual(b.report()['local_hits'], 1)
        self.assertEqual(b.report()['redis_hits'], 1)
        self.store['v2'] = self.store['v1']
        self.assertEqual(b.fetch(['v2'], lambda keys: {'v2':'changed'})['v2'], 'changed')

    def test_redis_outage_does_not_block_authoritative_read(self):
        cache = TextCache()
        self.wire.mget.side_effect = redis.ConnectionError('disconnected')
        self.assertEqual(cache.fetch(['x'], lambda keys: {'x':'ok'}), {'x':'ok'})
        self.assertTrue(cache.report()['degraded'])
        cache.fetch(['y'], lambda keys: {'y':'ok'})
        self.wire.mget.assert_called_once()

    def test_missing_secret_disables_remote_storage(self):
        with patch.dict(os.environ, {'CONTEXT_CACHE_KEY':'','ENCRYPTION_KEY':''}):
            cache = TextCache()
            self.assertEqual(cache.report()['mode'], 'missing_key')
            cache.fetch(['test'], lambda keys: {'test':'local only'})
            self.wire.mget.assert_not_called()
            self.assertFalse(self.store)
