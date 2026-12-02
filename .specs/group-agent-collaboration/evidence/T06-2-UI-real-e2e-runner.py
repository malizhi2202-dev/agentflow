"""Real group browser acceptance; only creates/drops a random af_test_* schema.

Requires AGENTFLOW_TEST_DATABASE_URL, an installed Playwright Chromium and Redis.
Does not load production application configuration or intercept browser APIs.
"""
from __future__ import annotations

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
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / '.specs/group-agent-collaboration/evidence'


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def main():
    source = make_url(os.environ['AGENTFLOW_TEST_DATABASE_URL'])
    if source.get_backend_name() != 'mysql':
        raise RuntimeError('MySQL required')
    schema = f'af_test_{os.getpid()}_{secrets.token_hex(5)}'
    admin = create_engine(source.set(database=''), pool_pre_ping=True)
    processes = []
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    result = {'passed': False, 'schema': schema, 'production_database_selected': False, 'model_credentials': 'isolated_fake_seed', 'chat_dispatch_worker': 'disabled_in_launcher'}
    with admin.begin() as db:
        db.execute(text(f'CREATE DATABASE `{schema}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci'))
    try:
        with tempfile.TemporaryDirectory(prefix='agentflow-group-real-') as tmp:
            tmp = Path(tmp)
            env = {key: os.environ[key] for key in ('PATH', 'HOME', 'LANG') if key in os.environ}
            env.update(DATABASE_URL=source.set(database=schema).render_as_string(hide_password=False),
                       PYTHONPATH=str(ROOT / 'backend'), PROJECT_ROOT=str(tmp / 'workspace'),
                       PROJECT_CONFIG_FILE=str(tmp / 'project-state.json'),
                       GROUP_ATTACHMENT_UPLOAD_ROOT=str(tmp / 'uploads/group'),
                       MEMORY_UPLOAD_ROOT=str(tmp / 'uploads/memory'), TASK_ATTACHMENT_UPLOAD_ROOT=str(tmp / 'uploads/tasks'),
                       DEPLOY_MODE='localhost', AUTH_DEBUG_HEADER_ENABLED='false',
                       RUNTIME_EXEC_ENABLED='false', METRICS_DEMO='false', DO_NOT_TRACK='1',
                       L0_EXTRACT_INTERVAL_SECONDS='0')
            (tmp / 'workspace').mkdir()
            backend_port, redis_port, frontend_port = port(), port(), port()
            env['REDIS_URL'] = f'redis://127.0.0.1:{redis_port}/0'
            password = secrets.token_urlsafe(24)
            sys.path.insert(0, str(ROOT / 'backend'))
            from passwords import hash_password
            (tmp / 'users.json').write_text(json.dumps({'users': [
                dict(id=uid, name=uid, role='member', active=True,
                     password_hash=hash_password(password), must_change_password=False,
                     custom_permissions=['project:read', 'project:write'], project_ids=[])
                for uid in ('alice', 'bob')]}))
            redis_log = open(tmp / 'redis.log', 'w')
            redis_proc = subprocess.Popen(['redis-server', '--bind', '127.0.0.1', '--port', str(redis_port),
                                          '--save', '', '--appendonly', 'no', '--dir', str(tmp)],
                                         env=env, stdout=redis_log, stderr=subprocess.STDOUT)
            processes.append(redis_proc)
            backend_log = open(EVIDENCE / 'T06-2-UI-real-e2e-backend.log', 'w')
            launch = ('import faulthandler,signal,uvicorn,asyncio,main; main._chat_dispatch_loop=lambda:asyncio.sleep(86400); '
                      'faulthandler.register(signal.SIGUSR1,all_threads=True); '
                      f'uvicorn.run("main:app",host="127.0.0.1",port={backend_port})')
            backend = subprocess.Popen([sys.executable, '-c', launch], cwd=ROOT / 'backend', env=env,
                                       stdout=backend_log, stderr=subprocess.STDOUT)
            processes.append(backend)
            backend_url = f'http://127.0.0.1:{backend_port}'
            result.update(backend=backend_url, frontend=f'http://127.0.0.1:{frontend_port}', redis=env['REDIS_URL'])
            for _ in range(240):
                if backend.poll() is not None:
                    raise RuntimeError('isolated backend exited during startup')
                try:
                    if httpx.get(backend_url + '/api/auth/me', timeout=1).status_code == 401:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.5)
            else:
                raise RuntimeError('isolated backend startup timed out')
            seed = '''from database import SessionLocal
from models.workspace import Workspace, WorkspaceMember
with SessionLocal() as db:
    w = db.query(Workspace).filter_by(slug="default").one()
    for uid in ("alice", "bob"):
        if not db.query(WorkspaceMember).filter_by(workspace_id=w.id, user_id=uid).first():
            db.add(WorkspaceMember(workspace_id=w.id, user_id=uid, role="member"))
    db.commit()
    print(w.id)
'''
            seeded = subprocess.run([sys.executable, '-c', seed], env=env, capture_output=True, text=True)
            if seeded.returncode:
                raise RuntimeError('isolated membership seed failed: ' + seeded.stderr[-1500:])
            workspace_id = int(seeded.stdout.strip().splitlines()[-1])
            cfg = dict(frontend=str(ROOT / 'frontend'), frontendPort=frontend_port,
                       backendUrl=backend_url, workspaceId=workspace_id, password=password,
                       redisPort=redis_port, redisPid=redis_proc.pid, backendPid=backend.pid,
                       evidence=str(EVIDENCE), playwrightRoot='/home/malizhi/.npm/_npx/e41f203b7505f1fb/node_modules',
                       chrome='/home/malizhi/.cache/ms-playwright/chromium-1254/chrome-linux64/chrome')
            browser_env = dict(env, GROUP_REAL_E2E_CONFIG=json.dumps(cfg))
            run = subprocess.run(['node', str(EVIDENCE / 'T06-2-UI-real-e2e-browser.cjs')], env=browser_env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
            (EVIDENCE / 'T06-2-UI-real-e2e-browser.log').write_text(run.stdout)
            result['browser_exit_code'] = run.returncode
            result['passed'] = run.returncode == 0
            if run.returncode:
                with admin.connect() as db:
                    rows = db.execute(text('SHOW FULL PROCESSLIST')).mappings().all()
                result['isolated_mysql_processes'] = [
                    {key: row[key] for key in ('Id', 'db', 'Command', 'Time', 'State', 'Info')}
                    for row in rows if row['db'] == schema]
            print(json.dumps(result))
            if run.returncode:
                print(run.stdout[-4000:])
    except Exception as exc:
        result['error'] = str(exc)
        print(type(exc).__name__ + ': ' + str(exc))
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        with admin.begin() as db:
            db.execute(text(f'DROP DATABASE IF EXISTS `{schema}`'))
        admin.dispose()
        result['isolated_schema_dropped'] = True
        (EVIDENCE / 'T06-2-UI-real-e2e-environment.json').write_text(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
