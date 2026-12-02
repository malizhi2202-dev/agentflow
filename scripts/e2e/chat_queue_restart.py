"""隔离 HTTP 验收：CLI 离线发送 -> 服务进程重启 -> 上线自动回复。

使用临时工作目录和随机 MySQL schema，不访问部署数据；以本地假 CLI 检查执行通道。
"""
from __future__ import annotations

import datetime
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from mysql_acceptance_db import disposable_mysql_url

ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'backend'


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def wait_ready(port: int, process: subprocess.Popen) -> None:
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError(f'服务启动失败，退出码 {process.returncode}')
        try:
            httpx.get(f'http://127.0.0.1:{port}/api/auth/list', timeout=.5)
            return
        except httpx.RequestError:
            time.sleep(.1)
    raise RuntimeError('服务 10 秒内未就绪')


def start_server(port: int, env: dict[str, str], log) -> subprocess.Popen:
    process = subprocess.Popen([
        sys.executable, '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1',
        '--port', str(port), '--no-proxy-headers', '--log-level', 'error',
    ], cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        wait_ready(port, process)
    except Exception:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        raise
    return process


def stop_server(process: subprocess.Popen) -> None:
    process.send_signal(signal.SIGTERM)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
        raise RuntimeError('服务未在 10 秒内正常关闭')
    if process.returncode not in (0, -signal.SIGTERM):
        raise RuntimeError(f'服务退出码 {process.returncode}')


def main() -> None:
    database_url = disposable_mysql_url()
    with tempfile.TemporaryDirectory(prefix='agentflow-chat-process-') as temp:
        base = pathlib.Path(temp)
        workspace = base / 'workspace'
        workspace.mkdir()
        cli = base / 'fake_cli.py'
        cli.write_text("print('E2E_REPLY_FROM_CLI')\n", encoding='utf-8')
        env = dict(os.environ, PYTHONPATH=str(BACKEND),
                   DATABASE_URL=database_url,
                   PROJECT_ROOT=str(workspace), DEPLOY_MODE='localhost',
                   ENCRYPTION_KEY='isolated-chat-queue-test-key-32bytes',
                   RUNTIME_EXEC_ENABLED='true',
                   RUNTIME_CMD_HERMES=f'{sys.executable} {cli} {{prompt}}')
        os.environ.update({key: env[key] for key in (
            'DATABASE_URL', 'PROJECT_ROOT', 'DEPLOY_MODE', 'ENCRYPTION_KEY',
            'RUNTIME_EXEC_ENABLED', 'RUNTIME_CMD_HERMES')})
        sys.path.insert(0, str(BACKEND))
        from database import SessionLocal, init_db
        from models.agent import Agent
        from models.chat_run import ChatRun
        from models.message import Message
        from models.runtime_registry import RuntimeRegistry
        from models.collab import WorkItem
        from passwords import hash_password
        from services.user_store import upsert

        init_db()
        upsert({'id': 'alice', 'name': 'Alice', 'role': 'member',
                'password_hash': hash_password('correct-horse-battery-staple'),
                'must_change_password': False, 'project_ids': [],
                'custom_permissions': [], 'active': True})
        db = SessionLocal()
        try:
            db.add(Agent(owner_id='alice', name='离线执行 Agent', runtime='hermes',
                         model_provider='openai', model_name='test', api_key_encrypted=''))
            db.add(RuntimeRegistry(machine_id='e2e-machine', cli='hermes', protocol_family='exec',
                                   owner_id='alice', last_seen=datetime.datetime.utcnow()
                                   - datetime.timedelta(days=1)))
            db.commit()
            agent_id = db.query(Agent).one().id
        finally:
            db.close()

        port = free_port()
        log_path = base / 'server.log'
        with log_path.open('w') as log:
            first = start_server(port, env, log)
            try:
                client = httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=8)
                login = client.post('/api/auth/login', json={
                    'user_id': 'alice', 'password': 'correct-horse-battery-staple'})
                assert login.status_code == 200, login.text
                sent = client.post(f'/api/agents/{agent_id}/chat', json={'content': '重启后回复我'})
                assert sent.status_code == 200, sent.text
                payload = sent.json()
                assert payload['queued'] is True and payload['agent_message']['status'] == 'pending', payload
                conv_id = payload['conversation_id']
                print(f'OFFLINE_QUEUED conversation={conv_id} message={payload["agent_message"]["id"]}')
                to_cancel = client.post(f'/api/agents/{agent_id}/chat', json={'content': '取消这条'})
                assert to_cancel.status_code == 200, to_cancel.text
                cancelled = client.post(
                    f'/api/chat/runs/{to_cancel.json()["agent_message"]["id"]}/stop')
                assert cancelled.status_code == 200, cancelled.text
                assert cancelled.json()['restore_to_input'] is True
                assert cancelled.json()['content'] == '取消这条'
                print('QUEUED_STOP_RESTORED content=取消这条')
                client.close()
            finally:
                stop_server(first)

            db = SessionLocal()
            try:
                runs = db.query(ChatRun).order_by(ChatRun.id).all()
                assert [run.status for run in runs] == ['queued', 'cancelled']
                db.query(RuntimeRegistry).update({'last_seen': datetime.datetime.utcnow()})
                db.commit()
            finally:
                db.close()
            second = start_server(port, env, log)
            try:
                client = httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=8)
                login = client.post('/api/auth/login', json={
                    'user_id': 'alice', 'password': 'correct-horse-battery-staple'})
                assert login.status_code == 200, login.text
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    rows = client.get(f'/api/chat/{conv_id}/messages').json()
                    if len(rows) == 2 and rows[-1]['status'] == 'done':
                        assert rows[-1]['content'] == 'E2E_REPLY_FROM_CLI', rows
                        break
                    time.sleep(.25)
                else:
                    raise AssertionError(f'消息未完成: {rows}')
                client.close()
            finally:
                stop_server(second)
        db = SessionLocal()
        try:
            assert [run.status for run in db.query(ChatRun).order_by(ChatRun.id).all()] == ['done', 'cancelled']
            assert db.query(Message).count() == 4
            assert db.query(WorkItem).count() == 0
        finally:
            db.close()
        print('RESTART_RECOVERED reply=E2E_REPLY_FROM_CLI messages=4 tasks=0 cancelled=1')


if __name__ == '__main__':
    main()
