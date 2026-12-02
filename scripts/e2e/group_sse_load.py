"""Bounded real Uvicorn/MySQL/Redis group SSE load probe (100 subscribers).

Creates and drops only a random af_test_* schema. Never uses the running app.
Requires AGENTFLOW_TEST_DATABASE_URL with CREATE/DROP DATABASE privileges.
"""
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / '.specs/group-agent-collaboration/evidence/T03-4-sse-load.json'
COUNT = 100


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


async def measure(base, password, workspace, redis_port):
    limits = httpx.Limits(max_connections=COUNT + 10, max_keepalive_connections=COUNT + 10)
    async with httpx.AsyncClient(base_url=base, limits=limits,
                                 timeout=httpx.Timeout(15, read=None)) as client:
        response = await client.post('/api/auth/login', json={'user_id': 'alice', 'password': password})
        response.raise_for_status()
        response = await client.post('/api/chat/groups', json={'title': 'SSE load'},
                                     headers={'X-Workspace-ID': str(workspace)})
        response.raise_for_status()
        group_id = response.json()['id']
        started = asyncio.Event()
        ready = 0
        latencies = []

        async def subscriber():
            nonlocal ready
            url = f'/api/chat/groups/{group_id}/events?workspace_id={workspace}&since_id=0&max_polls=600'
            async with client.stream('GET', url) as stream:
                stream.raise_for_status()
                ready += 1
                if ready == COUNT:
                    started.set()
                async for line in stream.aiter_lines():
                    if line == 'event: message.created':
                        latencies.append(time.monotonic() - sent_at)
                        return
            raise RuntimeError('stream ended without message.created')

        tasks = [asyncio.create_task(subscriber()) for _ in range(COUNT)]
        try:
            await asyncio.wait_for(started.wait(), timeout=20)
            cache = redis.Redis(host='127.0.0.1', port=redis_port)
            subscription_count = 0
            for _ in range(300):
                channels = cache.pubsub_channels(f'agentflow:group:*:w{workspace}:g{group_id}:wake')
                if channels:
                    subscription_count = cache.pubsub_numsub(channels[0])[0][1]
                if subscription_count >= COUNT:
                    break
                await asyncio.sleep(.1)
            if subscription_count != COUNT:
                raise RuntimeError(f'only {subscription_count} of {COUNT} Redis subscriptions ready')
            sent_at = time.monotonic()
            response = await client.post(f'/api/chat/groups/{group_id}/messages',
                headers={'X-Workspace-ID': str(workspace)},
                json={'content': 'load probe', 'client_message_id': secrets.token_hex(12)})
            response.raise_for_status()
            await asyncio.wait_for(asyncio.gather(*tasks), timeout=20)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        latencies.sort()
        return {'subscribers': COUNT, 'redis_subscriptions_ready': subscription_count,
                'received': len(latencies),
                'p50_ms': round(latencies[COUNT // 2 - 1] * 1000),
                'p95_ms': round(latencies[int(COUNT * .95) - 1] * 1000),
                'max_ms': round(latencies[-1] * 1000)}


def main():
    source = make_url(os.environ['AGENTFLOW_TEST_DATABASE_URL'])
    if source.get_backend_name() != 'mysql':
        raise RuntimeError('MySQL required')
    schema = f'af_test_{os.getpid()}_{secrets.token_hex(5)}'
    admin = create_engine(source.set(database=''), pool_pre_ping=True)
    processes = []
    result = {'passed': False, 'subscribers': COUNT, 'isolated_schema_dropped': False}
    with admin.begin() as db:
        db.execute(text(f'CREATE DATABASE `{schema}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci'))
    try:
        with tempfile.TemporaryDirectory(prefix='agentflow-group-sse-') as tmp_name:
            tmp = Path(tmp_name)
            (tmp / 'workspace').mkdir()
            password = secrets.token_urlsafe(24)
            sys.path.insert(0, str(ROOT / 'backend'))
            from passwords import hash_password
            (tmp / 'users.json').write_text(json.dumps({'users': [dict(
                id='alice', name='alice', role='member', active=True,
                password_hash=hash_password(password), must_change_password=False,
                custom_permissions=[], project_ids=[])]}))
            backend_port, redis_port = free_port(), free_port()
            env = {key: os.environ[key] for key in ('PATH', 'HOME', 'LANG') if key in os.environ}
            env.update(DATABASE_URL=source.set(database=schema).render_as_string(hide_password=False),
                PYTHONPATH=str(ROOT / 'backend'), PROJECT_ROOT=str(tmp / 'workspace'),
                PROJECT_CONFIG_FILE=str(tmp / 'project-state.json'),
                GROUP_ATTACHMENT_UPLOAD_ROOT=str(tmp / 'uploads/group'),
                DEPLOY_MODE='localhost', AUTH_DEBUG_HEADER_ENABLED='false',
                RUNTIME_EXEC_ENABLED='false', METRICS_DEMO='false', DO_NOT_TRACK='1',
                L0_EXTRACT_INTERVAL_SECONDS='0',
                REDIS_URL=f'redis://127.0.0.1:{redis_port}/0')
            with open(tmp / 'redis.log', 'w') as redis_log, open(tmp / 'backend.log', 'w') as backend_log:
                redis_proc = subprocess.Popen(['redis-server', '--bind', '127.0.0.1',
                    '--port', str(redis_port), '--save', '', '--appendonly', 'no', '--dir', str(tmp)],
                    env=env, stdout=redis_log, stderr=subprocess.STDOUT)
                processes.append(redis_proc)
                backend = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'main:app',
                    '--host', '127.0.0.1', '--port', str(backend_port)], cwd=ROOT / 'backend',
                    env=env, stdout=backend_log, stderr=subprocess.STDOUT)
                processes.append(backend)
                base = f'http://127.0.0.1:{backend_port}'
                for _ in range(180):
                    if backend.poll() is not None:
                        raise RuntimeError('isolated backend exited')
                    try:
                        if httpx.get(base + '/api/auth/me', timeout=1).status_code == 401:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.5)
                else:
                    raise RuntimeError('isolated backend startup timed out')
                seed = '''from database import SessionLocal
from models.workspace import Workspace,WorkspaceMember
with SessionLocal() as db:
 w=db.query(Workspace).filter_by(slug="default").one()
 db.add(WorkspaceMember(workspace_id=w.id,user_id="alice",role="member"))
 db.commit()
 print(w.id)
'''
                seeded = subprocess.run([sys.executable, '-c', seed], env=env,
                    capture_output=True, text=True, timeout=20)
                if seeded.returncode:
                    raise RuntimeError('isolated membership seed failed')
                workspace = int(seeded.stdout.strip().splitlines()[-1])
                result.update(asyncio.run(measure(base, password, workspace, redis_port)))
                result['passed'] = result['received'] == COUNT
    except Exception as exc:
        result['error_type'] = type(exc).__name__
        result['error'] = str(exc)[:300]
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        with admin.begin() as db:
            db.execute(text(f'DROP DATABASE IF EXISTS `{schema}`'))
        admin.dispose()
        result['isolated_schema_dropped'] = True
        EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE.write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
