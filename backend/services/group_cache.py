"""Optional bounded Redis read cache and wakeups; MySQL stays authoritative."""
from collections import Counter
from functools import lru_cache
import hashlib
import json
import threading
import time

import redis
import redis.asyncio as async_redis
from redis.backoff import NoBackoff
from redis.retry import Retry
import config

MAX_VALUE_BYTES = 256 * 1024
_counts = Counter(hits=0, misses=0, errors=0, writes=0, published=0, wakeups=0)
_counts_lock = threading.Lock()


def _count(name):
    with _counts_lock:
        _counts[name] += 1


def statistics():
    with _counts_lock:
        return dict(_counts)


def reset_statistics():
    with _counts_lock:
        for key in _counts:
            _counts[key] = 0


def enabled():
    return bool(config.REDIS_URL)


@lru_cache(maxsize=4)
def _client(url):
    return redis.Redis.from_url(url, decode_responses=True,
        socket_connect_timeout=.15, socket_timeout=.15,
        retry=Retry(NoBackoff(), 0), retry_on_error=[])


def _namespace(workspace_id, conversation_id):
    from database import engine
    # Different AgentFlow databases may share one Redis service. Never include
    # database credentials in keys, channels, values, errors or diagnostics.
    credential_markers = ('password', 'passwd', 'pwd', 'token', 'secret', 'credential',
                          'username', 'user', 'ssl_key', 'ssl_cert', 'private_key', 'keyfile', 'auth')
    target_query = {key: value for key, value in engine.url.query.items()
                    if not any(marker in key.lower() for marker in credential_markers)}
    identity = json.dumps([engine.url.drivername, engine.url.host, engine.url.port,
                           engine.url.database, target_query], sort_keys=True)
    database_id = hashlib.sha256(identity.encode()).hexdigest()[:16]
    return f'agentflow:group:v1:{database_id}:w{workspace_id}:g{conversation_id}'


def cache_key(kind, scope, parameters=None):
    encoded = json.dumps({'kind': kind, 'scope': scope, 'parameters': parameters or {}, 'format': 1},
                         sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return _namespace(scope['workspace_id'], scope['conversation_id']) + ':cache:' + hashlib.sha256(encoded.encode()).hexdigest()


def get_json(key):
    if not enabled():
        return None
    try:
        value = _client(config.REDIS_URL).get(key)
        if value is None:
            _count('misses')
            return None
        if len(value.encode()) > MAX_VALUE_BYTES:
            _count('misses')
            return None
        payload = json.loads(value)
        if not isinstance(payload, dict) or payload.get('format') != 1 or not isinstance(payload.get('body'), dict):
            _count('misses')
            return None
        _count('hits')
        return payload['body']
    except (redis.RedisError, OSError, ValueError, TypeError):
        _count('errors')
        return None


def put_json(key, value):
    if not enabled():
        return False
    try:
        encoded = json.dumps({'format': 1, 'body': value}, ensure_ascii=False, separators=(',', ':'))
        if len(encoded.encode()) > MAX_VALUE_BYTES:
            return False
        ttl = max(1, min(60, config.GROUP_CACHE_TTL_SECONDS))
        _client(config.REDIS_URL).set(key, encoded, ex=ttl)
        _count('writes')
        return True
    except (redis.RedisError, OSError, ValueError, TypeError):
        _count('errors')
        return False


def channel_name(workspace_id, conversation_id):
    return _namespace(workspace_id, conversation_id) + ':wake'


def notify_committed(workspace_id, conversation_id, event_id):
    """Only call after MySQL commit; payload is a hint, never an event record."""
    if not enabled():
        return False
    try:
        _client(config.REDIS_URL).publish(channel_name(workspace_id, conversation_id), str(event_id))
        _count('published')
        return True
    except (redis.RedisError, OSError, ValueError, TypeError):
        _count('errors')
        return False


def wait_for_group_event(workspace_id, conversation_id, timeout=.5):
    """True/False means notified/timed out; None selects the polling fallback."""
    if not enabled():
        return None
    try:
        with _client(config.REDIS_URL).pubsub(ignore_subscribe_messages=True) as subscription:
            subscription.subscribe(channel_name(workspace_id, conversation_id))
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                message = subscription.get_message(timeout=max(0, deadline - time.monotonic()))
                if message and message.get('type') == 'message':
                    _count('wakeups')
                    return True
            return False
    except (redis.RedisError, OSError, ValueError, TypeError):
        _count('errors')
        return None


async def open_async_subscription(workspace_id, conversation_id):
    """One persistent, nonblocking Pub/Sub socket per SSE stream."""
    if not enabled():
        return None
    client = None
    subscription = None
    try:
        client = async_redis.Redis.from_url(config.REDIS_URL, decode_responses=True,
            socket_connect_timeout=2, socket_timeout=2,
            retry=Retry(NoBackoff(), 0), retry_on_error=[])
        subscription = client.pubsub(ignore_subscribe_messages=True)
        await subscription.subscribe(channel_name(workspace_id, conversation_id))
        return client, subscription
    except (redis.RedisError, OSError, ValueError, TypeError):
        _count('errors')
        if subscription is not None:
            await subscription.aclose()
        if client is not None:
            await client.aclose()
        return None


async def wait_async_subscription(subscription, timeout=.5):
    try:
        message = await subscription.get_message(timeout=timeout)
        if message and message.get('type') == 'message':
            _count('wakeups')
            return True
        return False
    except (redis.RedisError, OSError, ValueError, TypeError):
        _count('errors')
        return None
