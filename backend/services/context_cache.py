"""Cache versioned text only. The current SQL query decides membership and order."""
import hashlib
import json
import os
import threading
import time
from collections import Counter, OrderedDict
from functools import lru_cache
from types import SimpleNamespace

import redis
from redis.sentinel import Sentinel
from redis.retry import Retry
from redis.backoff import NoBackoff
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from sqlalchemy import func
import config

MAX_BYTES = 32 * 1024 * 1024
MAX_ITEM = 128 * 1024
BATCH = 128


def _settings():
    if os.getenv('CONTEXT_CACHE_DISABLED') == '1':
        return 'disabled', None
    url = os.getenv('CONTEXT_REDIS_URL', config.REDIS_URL)
    hosts = os.getenv('CONTEXT_REDIS_SENTINELS', '')
    secret = os.getenv('CONTEXT_CACHE_KEY') or os.getenv('ENCRYPTION_KEY')
    mode = 'sentinel' if hosts else 'redis' if url else 'local'
    return mode if secret or mode == 'local' else 'missing_key', secret


@lru_cache(maxsize=4)
def _client(url, hosts, master):
    opts = dict(socket_connect_timeout=.15, socket_timeout=.2,
                retry=Retry(NoBackoff(), 0), decode_responses=False)
    if hosts:
        nodes = []
        for item in hosts.split(','):
            host, port = item.strip().rsplit(':', 1)
            nodes.append((host, int(port)))
        sentinel = Sentinel(nodes, sentinel_kwargs={
            'socket_timeout': .15, 'socket_connect_timeout': .15,
            'password': os.getenv('CONTEXT_SENTINEL_PASSWORD')})
        return sentinel.master_for(master, password=os.getenv('CONTEXT_REDIS_PASSWORD'), **opts)
    return redis.Redis.from_url(url, **opts)


class TextCache:
    def __init__(self):
        self.local = OrderedDict()
        self.lock = threading.Lock()
        self.stripes = [threading.Lock() for _ in range(64)]
        self.size = 0
        self.stats = Counter()
        self.retry_at = 0

    def report(self):
        with self.lock:
            return dict(self.stats, mode=_settings()[0], entries=len(self.local),
                        bytes=self.size, degraded=self.retry_at > time.monotonic())

    def put(self, key, value):
        size = len(value.encode()) + len(key) + 128
        if size > MAX_ITEM:
            return
        with self.lock:
            if key in self.local:
                self.size -= self.local.pop(key)[2]
            self.local[key] = (time.monotonic() + 45, value, size)
            self.size += size
            while self.size > MAX_BYTES or len(self.local) > 8192:
                self.size -= self.local.popitem(last=False)[1][2]

    def remote(self, keys, values=None):
        mode, secret = _settings()
        if not keys or mode not in ('redis','sentinel') or self.retry_at > time.monotonic():
            return {}
        result = {}
        try:
            client = _client(os.getenv('CONTEXT_REDIS_URL', config.REDIS_URL),
                             os.getenv('CONTEXT_REDIS_SENTINELS', ''),
                             os.getenv('CONTEXT_REDIS_MASTER', 'agentflow'))
            cipher = AESGCM(hashlib.sha256(('agentflow:context:v1:' + secret).encode()).digest())
            for start in range(0, len(keys), BATCH):
                batch = keys[start:start+BATCH]
                if values is None:
                    for k, blob in zip(batch, client.mget(batch)):
                        if not blob or len(blob) > MAX_ITEM + 28:
                            continue
                        try:
                            result[k] = cipher.decrypt(blob[:12], blob[12:], k.encode()).decode()
                        except (InvalidTag, ValueError, TypeError):
                            continue
                else:
                    with client.pipeline(transaction=False) as pipe:
                        for k in batch:
                            raw = values[k].encode()
                            if len(raw) <= MAX_ITEM:
                                nonce = os.urandom(12)
                                pipe.set(k, nonce + cipher.encrypt(nonce, raw, k.encode()), ex=1800)
                        pipe.execute()
        except (redis.RedisError, ValueError, TypeError, OSError):
            with self.lock:
                self.stats['errors'] += 1
                self.retry_at = time.monotonic() + 10
        return result

    def fetch(self, keys, load):
        if not keys:
            return {}
        # Serialize identical cold reads on this worker, never hold the LRU lock over I/O.
        with self.stripes[hash(keys[0]) % len(self.stripes)]:
            found = {}
            now = time.monotonic()
            with self.lock:
                for key in keys:
                    hit = self.local.get(key)
                    if hit and hit[0] > now:
                        found[key] = hit[1]
                        self.local.move_to_end(key)
                self.stats['local_hits'] += len(found)
            shared = self.remote([k for k in keys if k not in found])
            found.update(shared)
            missing = [k for k in keys if k not in found]
            loaded = load(missing) if missing else {}
            with self.lock:
                self.stats['redis_hits'] += len(shared)
                self.stats['db_loads'] += len(loaded)
            for k, v in shared.items():
                self.put(k, v)
            for k, v in loaded.items():
                self.put(k, v)
            self.remote(list(loaded), loaded)
            found.update(loaded)
            return found


cache = TextCache()


def versioned_rows(query, column, fields, scope, *, parent=None):
    """Keep ACLs, expiry, filters, order and metadata live. Transfer unchanged bodies once."""
    db = query.session
    bind = db.get_bind()
    if bind.dialect.name != 'mysql' or os.getenv('CONTEXT_CACHE_DISABLED') == '1':
        return query.all()
    model = column.class_
    projection = [model.id, *fields, func.sha2(column, 256)]
    if parent is not None:
        projection.insert(0, parent)
    rows = query.with_entities(*projection).all()
    if not rows:
        return []
    url = bind.url
    namespace = json.dumps([url.host, url.port, url.database, model.__tablename__,
                            column.key, scope], default=str)
    versions = {}
    order = []
    for row in rows:
        identity = row[1 if parent is not None else 0]
        digest = row[-1]
        key = 'af:ctx:1:' + hashlib.sha256(f'{namespace}:{identity}:{digest}'.encode()).hexdigest()
        versions[key] = (identity, digest)
        order.append(key)

    def load(keys):
        requested = {versions[k][0]: k for k in keys}
        result = {}
        for identity, value in db.query(model.id, column).filter(model.id.in_(requested)):
            k = requested[identity]
            if value is not None and hashlib.sha256(value.encode()).hexdigest() == versions[k][1]:
                result[k] = value
        return result

    values = cache.fetch(list(versions), load)
    if len(values) != len(versions):
        # A concurrent update, a NULL field or an encoding mismatch: repeat the authorized query.
        return query.populate_existing().all()
    result = []
    for row, key in zip(rows, order):
        data = row[1:] if parent is not None else row
        obj = SimpleNamespace(id=data[0], **{f.key:v for f,v in zip(fields, data[1:-1])},
                              **{column.key:values[key]})
        result.append((row[0], obj) if parent is not None else obj)
    return result
