"""离线聊天先持久入队；在线后按原消息运行，不创建任务。"""
from time_utils import utcnow
import datetime
import json
import os
import sys
import threading
import traceback
import unittest
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from models.agent import Agent
from models import Base
from models.channel_config import ChannelConfig
from models.channel_webhook_receipt import ChannelWebhookReceipt
from models.conversation import Conversation
from models.message import Message
from models.runtime_registry import RuntimeRegistry
from models.workspace import Workspace, WorkspaceMember
from services import runtime_exec
from services import runtime_tracer
from tests._auth_harness import AuthHarness
from migrations import MIGRATIONS, apply_migrations
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection, _columns


def _seed_chat_workspace(db):
    db.add(Workspace(id=1, name="默认工作区", slug="default", description="",
                     issue_prefix="TASK", issue_counter=0, created_by="system"))
    db.flush()
    db.add(WorkspaceMember(workspace_id=1, user_id="alice", role="member"))
    db.commit()


class ChatQueueTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member'), ('admin', 'admin')]

    def setUp(self):
        super().setUp()
        tracer_patch = patch.object(runtime_tracer, 'SessionLocal', self.Session)
        tracer_patch.start()
        self._patchers.append(tracer_patch)
        self.db.add(Agent(id=15, owner_id='alice', name='离线助手', runtime='hermes',
                          model_provider='openai', model_name='test', api_key_encrypted='',
                          visibility='public'))
        self.db.add(RuntimeRegistry(machine_id='machine-1', cli='hermes', protocol_family='exec',
                                    owner_id='alice', last_seen=utcnow()
                                    - datetime.timedelta(days=1)))
        self.db.commit()
        self.alice = self.client('alice')

    def test_offline_send_survives_new_session_then_runs_once_when_online(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate') as generate:
            sent = self.alice.post('/api/agents/15/chat', json={'content': '离线输入'})
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertEqual(sent.json()['agent_message']['status'], 'pending')
        generate.assert_not_called()
        conv_id = sent.json()['conversation_id']
        self.assertEqual(self.db.query(ChatRun).count(), 1)
        self.assertEqual(self.db.query(Message).filter(Message.conversation_id == conv_id).count(), 2)

        with patch.object(runtime_exec, 'enabled', return_value=True):
            self.assertFalse(consume_one_queued_chat(self.Session))
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate', return_value=('上线回复', {})) as generate:
            self.assertTrue(consume_one_queued_chat(self.Session))
        self.db.expire_all()
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(self.db.query(ChatRun).one().status, 'done')
        self.assertEqual(self.db.query(Message).filter(Message.conversation_id == conv_id).count(), 2)
        self.assertEqual(self.alice.get(f'/api/chat/{conv_id}/messages').json()[-1]['content'], '上线回复')
        self.assertFalse(consume_one_queued_chat(self.Session))

    def test_web_conversation_handoff_persists_and_queue_uses_selected_agent(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat
        self.db.add(Agent(id=16, owner_id='alice', name='接力助手', runtime='hermes',
                          model_provider='openai', model_name='test', api_key_encrypted='',
                          visibility='public'))
        self.db.commit()

        with patch('services.chat_queue.runtime_is_offline', return_value=False), \
             patch('services.chat_service._generate', return_value=('第一轮', {})):
            first = self.alice.post('/api/agents/15/chat', json={'content': '记住暗号是蓝鲸'})
        self.assertEqual(first.status_code, 200, first.text)
        conversation_id = first.json()['conversation_id']

        with patch('services.chat_queue.runtime_is_offline', return_value=True):
            second = self.alice.post('/api/agents/16/chat', json={
                'content': '继续刚才的话题', 'conversation_id': conversation_id,
            })
        self.assertEqual(second.status_code, 200, second.text)
        self.db.expire_all()
        queued_run = self.db.query(ChatRun).filter_by(conversation_id=conversation_id).order_by(ChatRun.id.desc()).first()
        self.assertEqual(queued_run.agent_id, 16)
        self.assertEqual(self.db.get(Conversation, conversation_id).agent_id, 15)
        self.assertEqual(second.json()['agent_message']['agent_id'], 16)

        saved_default = self.alice.put(
            f'/api/chat/conversations/{conversation_id}/default-agent', json={'agent_id': 16})
        self.assertEqual(saved_default.status_code, 200, saved_default.text)
        self.assertEqual(saved_default.json()['agent_id'], 16)

        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_queue.runtime_is_offline', return_value=False), \
             patch('services.chat_service.chat_service.send_message', return_value={'error': None}) as resume:
            self.assertTrue(consume_one_queued_chat(self.Session))
        self.assertEqual(resume.call_args.args[0], 16)

    def test_handoff_context_includes_prior_agent_speaker_and_reply(self):
        self.db.add(Agent(id=16, owner_id='alice', name='接力助手', runtime='hermes',
                          model_provider='openai', model_name='test', api_key_encrypted='',
                          visibility='public'))
        self.db.commit()
        with patch('services.chat_queue.runtime_is_offline', return_value=False), \
             patch('services.chat_service._generate', side_effect=[('暗号是蓝鲸', {}), ('确认蓝鲸', {})]) as generate:
            first = self.alice.post('/api/agents/15/chat', json={'content': '请记住暗号是蓝鲸'})
            self.assertEqual(first.status_code, 200, first.text)
            second = self.alice.post('/api/agents/16/chat', json={
                'content': '刚才的暗号是什么？', 'conversation_id': first.json()['conversation_id'],
            })
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()['agent_message']['agent_id'], 16)
        handoff_prompt = generate.call_args_list[1].args[1]
        self.assertTrue(any('[此前由 离线助手 回复]' in message['content']
                            and '暗号是蓝鲸' in message['content']
                            for message in handoff_prompt))

    def test_handoff_reply_reaches_serialized_codex_prompt(self):
        import uuid
        from models.chat_run import ChatRun
        from models.collab import WorkItem
        from services.chat_queue import consume_one_queued_chat
        from services.cli_provider import CliProvider

        first_agent = self.db.query(Agent).filter_by(id=15).one()
        first_agent.name = 'CLI Agent A'
        first_agent.runtime = 'codex'
        first_agent.model_provider = 'cli'
        first_agent.model_name = ''
        self.db.add(Agent(id=16, owner_id='alice', name='CLI Agent B', runtime='codex',
                          model_provider='cli', model_name='', api_key_encrypted='',
                          status='running', visibility='public'))
        self.db.commit()
        marker = 'AF_HANDOFF_' + uuid.uuid4().hex[:12].upper()
        observed_second_prompt = []
        call_count = 0

        def fake_cli_run(_provider, argv, _cwd=None, _timeout_seconds=None):
            nonlocal call_count
            call_count += 1
            prompt = argv[-1]
            if call_count == 2:
                observed_second_prompt.append({
                    'prior_marker': marker in prompt,
                    'prior_speaker': '[此前由 CLI Agent A 回复]' in prompt,
                })
            reply = f'Agent A recorded {marker}' if call_count == 1 else 'Agent B fixture reply'
            events = '\n'.join((
                json.dumps({'type': 'item.completed', 'item': {
                    'type': 'agent_message', 'text': reply,
                }}),
                json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 1,
                                                                  'output_tokens': 1}}),
            ))
            return 0, events, ''

        provider = CliProvider(kind='codex')
        with patch.object(runtime_exec, 'enabled', return_value=False), \
             patch('services.chat_service.get_provider', return_value=provider), \
             patch.object(CliProvider, '_run', new=fake_cli_run):
            first = self.alice.post('/api/agents/15/chat', json={
                'content': f'请记录并回复交接码 {marker}', 'async': True,
            })
            self.assertEqual(first.status_code, 200, first.text)
            conversation_id = first.json()['conversation_id']
            first_message_id = first.json()['agent_message']['id']
            self.assertTrue(consume_one_queued_chat(self.Session))
            self.db.expire_all()
            self.assertEqual(self.db.query(ChatRun).filter_by(
                agent_message_id=first_message_id).one().status, 'done')

            second = self.alice.post('/api/agents/16/chat', json={
                'content': '请从此前 Agent 的回复中取回交接码。',
                'conversation_id': conversation_id,
                'async': True,
            })
            self.assertEqual(second.status_code, 200, second.text)
            second_message_id = second.json()['agent_message']['id']
            self.assertTrue(consume_one_queued_chat(self.Session))

        self.db.expire_all()
        first_run = self.db.query(ChatRun).filter_by(agent_message_id=first_message_id).one()
        second_run = self.db.query(ChatRun).filter_by(agent_message_id=second_message_id).one()
        self.assertEqual(first_run.status, 'done')
        self.assertEqual(second_run.status, 'done')
        self.assertEqual(first_run.actual_runtime_name, 'codex')
        self.assertEqual(second_run.actual_runtime_name, 'codex')
        self.assertEqual(observed_second_prompt, [{'prior_marker': True, 'prior_speaker': True}])
        self.assertEqual(self.db.query(WorkItem).count(), 0)

    def test_message_history_api_returns_persisted_runtime_trace_owner_only(self):
        from models.chat_run import ChatRun

        conversation = Conversation(agent_id=15, owner_id='alice', channel_type='web')
        self.db.add(conversation)
        self.db.flush()
        prompt = Message(conversation_id=conversation.id, role='user', content='请完成验收', status='done')
        answer = Message(conversation_id=conversation.id, agent_id=15, role='agent',
                         content='Codex 接手完成', status='done')
        self.db.add_all((prompt, answer))
        self.db.flush()
        self.db.add(ChatRun(
            conversation_id=conversation.id, agent_id=15,
            user_message_id=prompt.id, agent_message_id=answer.id,
            runtime_name='hermes', actual_runtime_name='codex',
            runtime_fallback_from='hermes', runtime_fallback_reason='runtime_execution_error',
            execution_mode='runtime_exec', status='done', attempts=1,
        ))
        self.db.commit()

        response = self.alice.get(f'/api/chat/{conversation.id}/messages')
        self.assertEqual(response.status_code, 200, response.text)
        agent_row = next(row for row in response.json() if row['id'] == answer.id)
        self.assertEqual(agent_row['runtime_trace'], {
            'requested': 'hermes', 'actual': 'codex',
            'fallback_from': 'hermes', 'fallback_reason': 'runtime_execution_error',
        })
        self.assertEqual(self.client('bob').get(
            f'/api/chat/{conversation.id}/messages').status_code, 404)

    def test_expired_admitted_channel_run_is_failed_closed_without_agent_replay(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat

        cfg = ChannelConfig(agent_id=15, owner_id="alice", channel_type="slack",
                            webhook_uuid="queue-recovery", credentials_encrypted="fixture",
                            status="active", enabled=True)
        self.db.add(cfg)
        self.db.flush()
        receipt = ChannelWebhookReceipt(channel_config_id=cfg.id,
            event_fingerprint="f" * 64, status="admitted")
        self.db.add(receipt)
        conversation = Conversation(agent_id=15, owner_id="alice", channel_type="slack",
                                    channel_conversation_id="external:stale-run")
        self.db.add(conversation)
        self.db.flush()
        prompt = Message(conversation_id=conversation.id, role="user", content="do work", status="done")
        answer = Message(conversation_id=conversation.id, role="agent", content="", status="processing")
        self.db.add_all((prompt, answer))
        self.db.flush()
        run = ChatRun(conversation_id=conversation.id, user_message_id=prompt.id,
                      agent_message_id=answer.id, channel_callback_receipt_id=receipt.id,
                      runtime_name="hermes", execution_mode="runtime_exec", status="running",
                      lease_owner="dead-worker", lease_expires_at=utcnow() - datetime.timedelta(seconds=1),
                      attempts=1)
        self.db.add(run)
        self.db.commit()

        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_queue.runtime_is_offline', return_value=False), \
             patch('services.chat_service._generate') as generate:
            self.assertTrue(consume_one_queued_chat(self.Session))

        generate.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, run.id).status, "failed")
        self.assertIn("未自动重放", self.db.get(Message, answer.id).content)
        recovered_receipt = self.db.get(ChannelWebhookReceipt, receipt.id)
        self.assertEqual(recovered_receipt.status, "failed")
        from routes.channel_api import _duplicate_callback_response
        duplicate = _duplicate_callback_response(self.db, recovered_receipt)
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(json.loads(duplicate.body), {
            "ok": True, "duplicate": True, "status": "failed",
            "run_id": run.id, "run_status": "failed",
        })

    def test_queued_chat_is_private_and_does_not_create_task(self):
        from models.collab import WorkItem
        with patch.object(runtime_exec, 'enabled', return_value=True):
            sent = self.alice.post('/api/agents/15/chat', json={'content': '离线输入'})
        conv_id = sent.json()['conversation_id']
        denied = self.client('bob').get(f'/api/chat/{conv_id}/messages')
        self.assertEqual(denied.status_code, 404, denied.text)
        self.assertEqual(self.db.query(WorkItem).count(), 0)

    def test_session_pending_snapshot_returns_fifo_followups_only_to_owner(self):
        from models.chat_run import ChatRun

        with patch.object(runtime_exec, 'enabled', return_value=True):
            first = self.alice.post('/api/agents/15/chat', json={'content': '队首输入'})
            conversation_id = first.json()['conversation_id']
            second = self.alice.post('/api/agents/15/chat', json={
                'content': '后续输入一', 'conversation_id': conversation_id,
            })
            third = self.alice.post('/api/agents/15/chat', json={
                'content': '后续输入二', 'conversation_id': conversation_id,
            })
        self.assertEqual([first.status_code, second.status_code, third.status_code], [200, 200, 200])
        first_run = self.db.query(ChatRun).filter_by(
            agent_message_id=first.json()['agent_message']['id']).one()

        snapshot = self.alice.get(f'/api/chat/conversations/{conversation_id}/pending-runs')

        self.assertEqual(snapshot.status_code, 200, snapshot.text)
        data = snapshot.json()
        self.assertEqual(data['head']['run_id'], first_run.id)
        self.assertEqual(data['head']['status'], 'queued')
        self.assertEqual(data['head']['content'], '队首输入')
        self.assertEqual([row['content'] for row in data['queued']], ['后续输入一', '后续输入二'])
        self.assertTrue(all(row['user_message_id'] for row in data['queued']))
        self.assertEqual(data['total'], 3)
        self.assertEqual(
            self.client('bob').get(f'/api/chat/conversations/{conversation_id}/pending-runs').status_code,
            404,
        )

    def test_workspace_pending_summary_is_redacted_paginated_and_acl_scoped(self):
        queued = []
        with patch.object(runtime_exec, 'enabled', return_value=True):
            for index in range(3):
                response = self.alice.post('/api/agents/15/chat', json={
                    'content': f'不可泄漏的队列正文-{index}',
                })
                self.assertEqual(response.status_code, 200, response.text)
                queued.append(response.json())

        page = self.alice.get('/api/chat/pending-runs?offset=0&limit=2')

        self.assertEqual(page.status_code, 200, page.text)
        payload = page.json()
        self.assertEqual(payload['total'], 3)
        self.assertEqual(len(payload['items']), 2)
        self.assertEqual(
            set(payload['items'][0]), {'run_id', 'conversation_id', 'status', 'created_at'},
        )
        self.assertNotIn('不可泄漏的队列正文', page.text)
        next_page = self.alice.get('/api/chat/pending-runs?offset=2&limit=2')
        self.assertEqual(len(next_page.json()['items']), 1)
        self.assertTrue(self.alice.get('/api/chat/pending-runs/has-any').json()['has_any'])
        self.assertEqual(self.client('bob').get('/api/chat/pending-runs').json()['total'], 0)
        self.assertFalse(self.client('bob').get('/api/chat/pending-runs/has-any').json()['has_any'])

        for row in queued:
            response = self.alice.post(
                f"/api/chat/runs/{row['agent_message']['id']}/stop",
            )
            self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(self.alice.get('/api/chat/pending-runs/has-any').json()['has_any'])

    def test_queue_head_stays_running_and_revoked_agent_is_hidden_from_summary(self):
        from models.chat_run import ChatRun

        with patch.object(runtime_exec, 'enabled', return_value=True):
            first = self.alice.post('/api/agents/15/chat', json={'content': '正在运行的队首'})
        conversation_id = first.json()['conversation_id']
        with patch.object(runtime_exec, 'enabled', return_value=True):
            followup = self.alice.post('/api/agents/15/chat', json={
                'content': '等待中的后续', 'conversation_id': conversation_id,
            })
        head_run = self.db.query(ChatRun).filter_by(
            agent_message_id=first.json()['agent_message']['id']).one()
        head_run.status = 'running'
        head_run.lease_owner = 'fixture-worker'
        head_run.lease_expires_at = utcnow() + datetime.timedelta(minutes=1)
        self.db.commit()

        snapshot = self.alice.get(f'/api/chat/conversations/{conversation_id}/pending-runs')
        self.assertEqual(snapshot.status_code, 200, snapshot.text)
        self.assertEqual(snapshot.json()['head']['status'], 'running')
        self.assertEqual(snapshot.json()['head']['content'], '正在运行的队首')
        self.assertEqual([row['content'] for row in snapshot.json()['queued']], ['等待中的后续'])

        bob = self.client('bob')
        with patch.object(runtime_exec, 'enabled', return_value=True):
            public_chat = bob.post('/api/agents/15/chat', json={'content': '公开期间入队'})
        self.assertEqual(public_chat.status_code, 200, public_chat.text)
        self.db.query(Agent).filter(Agent.id == 15).update({'visibility': 'private'})
        self.db.commit()
        self.assertEqual(bob.get('/api/chat/pending-runs').json()['total'], 0)
        self.assertFalse(bob.get('/api/chat/pending-runs/has-any').json()['has_any'])
        self.assertEqual(
            bob.get(f"/api/chat/conversations/{public_chat.json()['conversation_id']}/pending-runs").status_code,
            200,
        )

    def test_agent_api_exposes_actual_execution_mode_for_queue_notice(self):
        with patch.object(runtime_exec, 'enabled', return_value=False):
            agents = self.alice.get('/api/agents').json()['agents']
            self.assertEqual(agents[0]['execution_mode'], 'provider')
        with patch.object(runtime_exec, 'enabled', return_value=True):
            agents = self.alice.get('/api/agents').json()['agents']
            self.assertEqual(agents[0]['execution_mode'], 'cli')

    def test_archive_cancels_queued_chat_without_erasing_input(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat
        with patch.object(runtime_exec, 'enabled', return_value=True):
            sent = self.alice.post('/api/agents/15/chat', json={'content': '待执行'})
        conv_id = sent.json()['conversation_id']
        response = self.alice.put(f'/api/chat/conversations/{conv_id}/archive', json={'archived': True})
        self.assertEqual(response.status_code, 200, response.text)
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, 'cancelled')
        self.assertEqual(self.db.query(Message).filter(Message.conversation_id == conv_id)
                         .order_by(Message.id).first().content, '待执行')
        self.assertEqual(self.db.query(Message).filter(Message.conversation_id == conv_id)
                         .order_by(Message.id.desc()).first().status, 'cancelled')
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate') as generate:
            self.assertFalse(consume_one_queued_chat(self.Session))
        generate.assert_not_called()

    def test_queued_cli_does_not_fall_back_to_provider_when_cli_is_disabled(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat
        with patch.object(runtime_exec, 'enabled', return_value=True):
            sent = self.alice.post('/api/agents/15/chat', json={'content': '保持原运行时'})
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        with patch.object(runtime_exec, 'enabled', return_value=False), \
             patch('services.chat_service._generate') as generate:
            self.assertFalse(consume_one_queued_chat(self.Session))
        generate.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, 'queued')
        self.assertEqual(sent.json()['agent_message']['status'], 'pending')

    def test_file_database_reopens_and_recovers_queued_turn(self):
        from services.chat_service import chat_service
        from services.chat_queue import consume_one_queued_chat
        with disposable_mysql_database() as first_engine:
            Base.metadata.create_all(first_engine)
            first_factory = sessionmaker(bind=first_engine, expire_on_commit=False)
            first = first_factory()
            _seed_chat_workspace(first)
            first.add(Agent(id=25, owner_id='alice', name='重启助手', runtime='hermes',
                            model_provider='openai', model_name='test', api_key_encrypted='', visibility='public'))
            first.add(RuntimeRegistry(machine_id='machine-restart', cli='hermes', protocol_family='exec',
                                      owner_id='alice', last_seen=utcnow()
                                      - datetime.timedelta(days=1)))
            first.commit()
            with patch.object(runtime_exec, 'enabled', return_value=True):
                submitted = chat_service.send_message(25, '重启后继续', 'alice', first)
            first.close()
            first_engine.dispose()

            second_engine = create_engine(first_engine.url, pool_pre_ping=True,
                                          isolation_level='READ COMMITTED')
            second_factory = sessionmaker(bind=second_engine, expire_on_commit=False)
            second = second_factory()
            try:
                second.query(RuntimeRegistry).update({'last_seen': utcnow()})
                second.commit()
                with patch.object(runtime_exec, 'enabled', return_value=True), \
                     patch('services.chat_service._generate', return_value=('恢复成功', {})):
                    self.assertTrue(consume_one_queued_chat(second_factory))
                second.expire_all()
                rows = second.query(Message).filter(Message.conversation_id == submitted['conversation_id'])\
                    .order_by(Message.id).all()
                self.assertEqual([(row.role, row.content, row.status) for row in rows],
                                 [('user', '重启后继续', 'done'), ('agent', '恢复成功', 'done')])
            finally:
                second.close()
                second_engine.dispose()

    def test_prioritize_queued_chat_run_stops_current_run_and_persists_priority(self):
        from models.chat_run import ChatRun
        with patch.object(runtime_exec, 'enabled', return_value=True):
            first = self.alice.post('/api/agents/15/chat', json={'content': '当前运行'}).json()
            second = self.alice.post('/api/agents/15/chat', json={
                'content': '优先处理', 'conversation_id': first['conversation_id']}).json()
        runs = self.db.query(ChatRun).order_by(ChatRun.id).all()
        self.assertEqual([run.status for run in runs], ['queued', 'queued'])
        runs[0].status = 'running'
        runs[0].lease_expires_at = utcnow() + datetime.timedelta(minutes=1)
        self.db.commit()

        response = self.alice.post(
            f"/api/chat/runs/{runs[1].id}/prioritize", json={})

        self.assertEqual(response.status_code, 200, response.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, runs[1].id).priority, 1)
        self.assertIsNotNone(self.db.get(ChatRun, runs[0].id).cancel_requested_at)
        self.assertEqual(response.json()['status'], 'stopping')
        self.assertEqual(response.json()['run_id'], runs[1].id)

        self.db.get(ChatRun, runs[0].id).status = 'cancelled'
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        from services.chat_queue import consume_one_queued_chat
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate', return_value=('优先回复', {})):
            self.assertTrue(consume_one_queued_chat(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, runs[1].id).status, 'done')

    def test_prioritize_queued_chat_run_is_owner_only(self):
        from models.chat_run import ChatRun
        with patch.object(runtime_exec, 'enabled', return_value=True):
            sent = self.alice.post('/api/agents/15/chat', json={'content': '私密输入'}).json()
        run = self.db.query(ChatRun).one()
        response = self.client('bob').post(
            f"/api/chat/runs/{run.id}/prioritize", json={})
        self.assertEqual(response.status_code, 404)

    def test_clear_queued_chat_followups_preserves_head_and_deletes_followup_messages(self):
        from models.chat_run import ChatRun
        with patch.object(runtime_exec, 'enabled', return_value=True):
            first = self.alice.post('/api/agents/15/chat', json={'content': '保留队首'}).json()
            second = self.alice.post('/api/agents/15/chat', json={
                'content': '清理后续', 'conversation_id': first['conversation_id']}).json()
        runs = self.db.query(ChatRun).order_by(ChatRun.id).all()
        self.assertEqual([run.status for run in runs], ['queued', 'queued'])

        response = self.alice.delete(
            f"/api/chat/conversations/{first['conversation_id']}/pending-runs")

        self.assertEqual(response.status_code, 204, response.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, runs[0].id).status, 'queued')
        cleared = self.db.get(ChatRun, runs[1].id)
        self.assertEqual(cleared.status, 'cancelled')
        self.assertIsNone(cleared.user_message_id)
        self.assertIsNone(cleared.agent_message_id)
        self.assertIsNone(self.db.get(Message, second['user_message']['id']))
        self.assertIsNone(self.db.get(Message, second['agent_message']['id']))
        self.assertIsNotNone(self.db.get(Message, first['user_message']['id']))

    def test_clear_queued_chat_followups_is_owner_only(self):
        with patch.object(runtime_exec, 'enabled', return_value=True):
            sent = self.alice.post('/api/agents/15/chat', json={'content': '私密会话'}).json()
        response = self.client('bob').delete(
            f"/api/chat/conversations/{sent['conversation_id']}/pending-runs")
        self.assertEqual(response.status_code, 404)

    def test_clear_queued_chat_followups_keeps_running_head(self):
        from models.chat_run import ChatRun
        with patch.object(runtime_exec, 'enabled', return_value=True):
            first = self.alice.post('/api/agents/15/chat', json={'content': '正在处理'}).json()
            self.alice.post('/api/agents/15/chat', json={
                'content': '清除这条', 'conversation_id': first['conversation_id']})
        runs = self.db.query(ChatRun).order_by(ChatRun.id).all()
        runs[0].status = 'running'
        runs[0].lease_expires_at = utcnow() + datetime.timedelta(minutes=1)
        self.db.commit()

        response = self.alice.delete(
            f"/api/chat/conversations/{first['conversation_id']}/pending-runs")

        self.assertEqual(response.status_code, 204, response.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, runs[0].id).status, 'running')
        self.assertEqual(self.db.get(ChatRun, runs[1].id).status, 'cancelled')

    def test_clear_racing_worker_claim_preserves_head_and_never_runs_cleared_followup(self):
        from models.chat_run import ChatRun
        from services.chat_queue import clear_queued_chat_followups, consume_one_queued_chat
        with patch.object(runtime_exec, 'enabled', return_value=True):
            first = self.alice.post('/api/agents/15/chat', json={'content': '竞态队首'}).json()
            second = self.alice.post('/api/agents/15/chat', json={
                'content': '竞态中清理', 'conversation_id': first['conversation_id']}).json()
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        runs = self.db.query(ChatRun).order_by(ChatRun.id).all()
        barrier = threading.Barrier(3)
        results = {}
        errors = []

        def claim_head():
            try:
                barrier.wait(timeout=5)
                with patch.object(runtime_exec, 'enabled', return_value=True), \
                     patch('services.chat_service._generate', return_value=('队首回复', {})):
                    results['claimed'] = consume_one_queued_chat(self.Session)
            except Exception as exc:
                errors.append(traceback.format_exc())

        def clear_followup():
            db = self.Session()
            try:
                barrier.wait(timeout=5)
                results['cleared'] = clear_queued_chat_followups(
                    db, first['conversation_id'], 'alice')
            except Exception as exc:
                errors.append(traceback.format_exc())
            finally:
                db.close()

        worker = threading.Thread(target=claim_head)
        clearer = threading.Thread(target=clear_followup)
        worker.start()
        clearer.start()
        barrier.wait(timeout=5)
        worker.join(timeout=15)
        clearer.join(timeout=15)
        self.assertFalse(worker.is_alive())
        self.assertFalse(clearer.is_alive())
        self.assertEqual(errors, [])
        self.db.expire_all()
        self.assertTrue(results['claimed'])
        self.assertEqual(results['cleared'], 1)
        self.assertEqual(self.db.get(ChatRun, runs[0].id).status, 'done')
        cleared = self.db.get(ChatRun, runs[1].id)
        self.assertEqual(cleared.status, 'cancelled')
        self.assertIsNone(cleared.user_message_id)
        self.assertIsNone(cleared.agent_message_id)
        self.assertIsNone(self.db.get(Message, second['user_message']['id']))
        self.assertIsNone(self.db.get(Message, second['agent_message']['id']))

    def test_two_queued_turns_in_one_conversation_execute_in_order(self):
        from services.chat_queue import consume_one_queued_chat
        with patch.object(runtime_exec, 'enabled', return_value=True):
            first = self.alice.post('/api/agents/15/chat', json={'content': '第一条'}).json()
            self.alice.post('/api/agents/15/chat', json={
                'content': '第二条', 'conversation_id': first['conversation_id']})
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        prompts = []
        def reply(_agent, messages, _api_key, *_args):
            prompts.append(messages)
            return ('第一条回复' if len(prompts) == 1 else '第二条回复', {})
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate', side_effect=reply):
            self.assertTrue(consume_one_queued_chat(self.Session))
            self.assertTrue(consume_one_queued_chat(self.Session))
        self.assertEqual(len(prompts), 2)
        self.assertTrue(any('第一条回复' in row['content'] for row in prompts[1]))

    def test_second_turn_waits_while_first_turn_is_running(self):
        from services.chat_service import chat_service
        from services.chat_queue import consume_one_queued_chat
        with disposable_mysql_database() as engine:
            Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, expire_on_commit=False)
            db = factory()
            try:
                _seed_chat_workspace(db)
                db.add(Agent(id=25, owner_id='alice', name='排序助手', runtime='hermes',
                             model_provider='openai', model_name='test', api_key_encrypted='', visibility='public'))
                db.add(RuntimeRegistry(machine_id='machine-order', cli='hermes', protocol_family='exec',
                                       owner_id='alice', last_seen=utcnow()
                                       - datetime.timedelta(days=1)))
                db.commit()
                with patch.object(runtime_exec, 'enabled', return_value=True):
                    first = chat_service.send_message(25, '第一条', 'alice', db)
                    chat_service.send_message(25, '第二条', 'alice', db,
                                              conversation_id=first['conversation_id'])
                db.query(RuntimeRegistry).update({'last_seen': utcnow()})
                db.commit()
                entered = threading.Event()
                release = threading.Event()
                def slow_reply(*_args):
                    entered.set()
                    self.assertTrue(release.wait(5))
                    return '第一条回复', {}
                with patch.object(runtime_exec, 'enabled', return_value=True), \
                     patch('services.chat_service._generate', side_effect=slow_reply):
                    worker = threading.Thread(target=consume_one_queued_chat, args=(factory,))
                    worker.start()
                    self.assertTrue(entered.wait(5))
                    try:
                        self.assertFalse(consume_one_queued_chat(factory))
                    finally:
                        release.set()
                        worker.join(timeout=6)
            finally:
                db.close()

    def test_expired_running_lease_is_reclaimed_after_crash(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat
        with patch.object(runtime_exec, 'enabled', return_value=True):
            sent = self.alice.post('/api/agents/15/chat', json={'content': '崩溃前入队'})
        run = self.db.query(ChatRun).one()
        run.status = 'running'
        run.lease_owner = 'dead-worker'
        run.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate', return_value=('恢复回复', {})) as generate:
            self.assertTrue(consume_one_queued_chat(self.Session))
        self.db.expire_all()
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(self.db.query(ChatRun).one().status, 'done')
        self.assertEqual(self.db.query(Message).filter(
            Message.conversation_id == sent.json()['conversation_id']).count(), 2)

    def test_runtime_disappears_after_claim_and_turn_waits_for_recovery(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat
        from services.runtime_exec import RuntimeExecError
        with patch.object(runtime_exec, 'enabled', return_value=True):
            self.alice.post('/api/agents/15/chat', json={'content': '掉线中'})
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        def disconnect(*_args):
            self.db.query(RuntimeRegistry).update({
                'last_seen': utcnow() - datetime.timedelta(days=1)})
            self.db.commit()
            raise RuntimeExecError('运行时掉线')
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate', side_effect=disconnect):
            self.assertTrue(consume_one_queued_chat(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, 'queued')
        self.assertEqual(self.db.query(Message).filter(Message.role == 'agent').one().status, 'pending')

    def test_public_agent_revoke_before_claim_blocks_queued_user(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat
        bob = self.client('bob')
        with patch.object(runtime_exec, 'enabled', return_value=True):
            sent = bob.post('/api/agents/15/chat', json={'content': '授权期间入队'})
        self.assertEqual(sent.status_code, 200, sent.text)
        self.db.query(Agent).filter(Agent.id == 15).update({'visibility': 'private'})
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate') as generate:
            self.assertTrue(consume_one_queued_chat(self.Session))
        generate.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, 'failed')
        self.assertEqual(self.db.query(Message).filter(Message.role == 'agent').one().status, 'error')
        self.assertEqual(bob.get(f'/api/chat/{sent.json()["conversation_id"]}/messages').status_code, 200)

    def test_reclaimed_run_with_recorded_tool_action_does_not_repeat_side_effect(self):
        from models.chat_run import ChatRun
        from services.chat_queue import consume_one_queued_chat
        with patch.object(runtime_exec, 'enabled', return_value=True):
            self.alice.post('/api/agents/15/chat', json={'content': '创建项目'})
        run = self.db.query(ChatRun).one()
        run.status = 'running'
        run.lease_owner = 'dead-worker'
        run.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
        answer = self.db.query(Message).filter(Message.id == run.agent_message_id).one()
        answer.tool_calls_json = [{'name': 'create_project', 'status': 'succeeded',
                                   'result': {'id': 99}}]
        self.db.query(RuntimeRegistry).update({'last_seen': utcnow()})
        self.db.commit()
        with patch.object(runtime_exec, 'enabled', return_value=True), \
             patch('services.chat_service._generate') as generate:
            self.assertTrue(consume_one_queued_chat(self.Session))
        generate.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, 'failed')
        self.assertIn('已执行', self.db.query(Message).filter(Message.id == answer.id).one().content)

    def test_queued_stop_returns_unprocessed_input_and_is_owner_only(self):
        from models.chat_run import ChatRun
        with patch.object(runtime_exec, 'enabled', return_value=True):
            sent = self.alice.post('/api/agents/15/chat', json={'content': '还没处理的输入'}).json()
        answer_id = sent['agent_message']['id']
        for uid in ('bob', 'admin'):
            denied = self.client(uid).post(f'/api/chat/runs/{answer_id}/stop')
            self.assertEqual(denied.status_code, 404, denied.text)
        stopped = self.alice.post(f'/api/chat/runs/{answer_id}/stop')
        self.assertEqual(stopped.status_code, 200, stopped.text)
        self.assertEqual(stopped.json()['restore_to_input'], True)
        self.assertEqual(stopped.json()['content'], '还没处理的输入')
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, 'cancelled')

    def test_running_stop_discards_late_reply_and_persists_input_for_restore(self):
        from services.chat_service import chat_service
        from services.chat_queue import consume_one_queued_chat, stop_chat_run
        from models.chat_run import ChatRun
        with disposable_mysql_database() as engine:
            Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, expire_on_commit=False)
            db = factory()
            try:
                _seed_chat_workspace(db)
                db.add(Agent(id=25, owner_id='alice', name='停止助手', runtime='hermes',
                             model_provider='openai', model_name='test', api_key_encrypted='', visibility='public'))
                db.add(RuntimeRegistry(machine_id='machine-stop', cli='hermes', protocol_family='exec',
                                       owner_id='alice', last_seen=utcnow()
                                       - datetime.timedelta(days=1)))
                db.commit()
                with patch.object(runtime_exec, 'enabled', return_value=True):
                    submitted = chat_service.send_message(25, '保留我的输入', 'alice', db)
                db.query(RuntimeRegistry).update({'last_seen': utcnow()})
                db.commit()
                entered = threading.Event()
                release = threading.Event()
                def slow_reply(*_args):
                    entered.set()
                    release.wait(5)
                    return '迟到的回复', {}
                with patch.object(runtime_exec, 'enabled', return_value=True), \
                     patch('services.chat_service._generate', side_effect=slow_reply):
                    worker = threading.Thread(target=consume_one_queued_chat, args=(factory,))
                    worker.start()
                    self.assertTrue(entered.wait(5))
                    run_id = db.query(ChatRun).one().id
                    stopping = stop_chat_run(db, submitted['agent_message']['id'], 'alice')
                    self.assertEqual(stopping['status'], 'stopping')
                    from services.chat_queue import _active_cancellations
                    self.assertTrue(_active_cancellations[run_id].is_set())
                    worker.join(timeout=5)
                    self.assertFalse(worker.is_alive())
                    release.set()
                db.expire_all()
                final_run = db.query(ChatRun).one()
                self.assertEqual(final_run.status, 'cancelled', {
                    'lease_owner': final_run.lease_owner,
                    'cancel_requested_at': final_run.cancel_requested_at,
                    'finished_at': final_run.finished_at,
                })
                self.assertIsNone(final_run.user_message_id)
                rows = db.query(Message).order_by(Message.id).all()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0].status, 'stopped')
                self.assertNotIn('迟到的回复', rows[0].content)
                from models.chat_draft_restore import ChatDraftRestore
                restore = db.query(ChatDraftRestore).one()
                self.assertEqual(restore.content, '保留我的输入')
            finally:
                db.close()


class ChatQueueMigrationTests(unittest.TestCase):
    def test_migration_creates_durable_run_table_once(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute('CREATE TABLE conversations (id INT PRIMARY KEY)')
            conn.execute('CREATE TABLE messages (id INT PRIMARY KEY)')
            migration = [entry for entry in MIGRATIONS if entry[0] == '059_chat_runs']
            self.assertEqual(apply_migrations(conn, 'mysql', migration), ['059_chat_runs'])
            self.assertEqual(apply_migrations(conn, 'mysql', migration), [])
            self.assertIn('user_message_id', _columns(conn, 'chat_runs'))
            cancellation = [entry for entry in MIGRATIONS if entry[0] == '060_chat_run_cancellation']
            self.assertEqual(apply_migrations(conn, 'mysql', cancellation), ['060_chat_run_cancellation'])
            self.assertEqual(apply_migrations(conn, 'mysql', cancellation), [])
            self.assertIn('cancel_requested_at', _columns(conn, 'chat_runs'))
            conn.close()
            engine.dispose()

    def test_migration_pins_legacy_runs_to_the_original_runtime_execution_path(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute('CREATE TABLE conversations (id INT PRIMARY KEY)')
            conn.execute('CREATE TABLE messages (id INT PRIMARY KEY)')
            apply_migrations(conn, 'mysql', [entry for entry in MIGRATIONS if entry[0] in (
                '059_chat_runs', '060_chat_run_cancellation')])
            conn.execute('INSERT INTO conversations (id) VALUES (1)')
            conn.execute('INSERT INTO messages (id) VALUES (2), (3)')
            conn.execute("INSERT INTO chat_runs (conversation_id, user_message_id, agent_message_id, runtime_name) "
                         "VALUES (1, 2, 3, 'dsh')")
            migration = [entry for entry in MIGRATIONS if entry[0] == '066_chat_run_execution_mode']
            self.assertEqual(apply_migrations(conn, 'mysql', migration), ['066_chat_run_execution_mode'])
            self.assertEqual(conn.execute('SELECT execution_mode FROM chat_runs').fetchone()[0], 'runtime_exec')
            self.assertEqual(apply_migrations(conn, 'mysql', migration), [])
            conn.close()
            engine.dispose()

    def test_migration_adds_persistent_chat_run_priority_once(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute("CREATE TABLE chat_runs (id INT PRIMARY KEY, status VARCHAR(16))")
            migration = [entry for entry in MIGRATIONS if entry[0] == '156_chat_run_priority']
            self.assertEqual(apply_migrations(conn, 'mysql', migration), ['156_chat_run_priority'])
            self.assertIn('priority', _columns(conn, 'chat_runs'))
            self.assertEqual(apply_migrations(conn, 'mysql', migration), [])
            conn.close()
            engine.dispose()

    def test_migration_adds_chat_runtime_attribution_once(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute("CREATE TABLE chat_runs (id INT PRIMARY KEY, runtime_name VARCHAR(32) NOT NULL)")
            migration = [entry for entry in MIGRATIONS if entry[0] == '192_chat_run_runtime_attribution']
            self.assertEqual(apply_migrations(conn, 'mysql', migration),
                             ['192_chat_run_runtime_attribution'])
            self.assertEqual(apply_migrations(conn, 'mysql', migration), [])
            self.assertTrue({"actual_runtime_name", "runtime_fallback_from", "runtime_fallback_reason"}
                            .issubset(set(_columns(conn, 'chat_runs'))))
            conn.close()
            engine.dispose()

    def test_clear_history_migration_makes_run_message_links_nullable(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute("CREATE TABLE chat_runs (id INT PRIMARY KEY, user_message_id INT NOT NULL, "
                         "agent_message_id INT NOT NULL)")
            migration = [entry for entry in MIGRATIONS if entry[0] == '157_chat_run_clear_history']
            self.assertEqual(apply_migrations(conn, 'mysql', migration), ['157_chat_run_clear_history'])
            rows = conn.execute(
                "SELECT column_name, is_nullable FROM information_schema.columns "
                "WHERE table_schema=DATABASE() AND table_name='chat_runs' "
                "AND column_name IN ('user_message_id', 'agent_message_id') ORDER BY column_name"
            ).fetchall()
            self.assertEqual(rows, (('agent_message_id', 'YES'), ('user_message_id', 'YES')))
            self.assertEqual(apply_migrations(conn, 'mysql', migration), [])
            conn.close()
            engine.dispose()

    def test_draft_restore_migration_is_idempotent_and_owner_scoped(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute("CREATE TABLE conversations (id INT PRIMARY KEY)")
            conn.execute("CREATE TABLE chat_runs (id INT PRIMARY KEY)")
            migration = [entry for entry in MIGRATIONS if entry[0] == '158_chat_draft_restores']
            self.assertEqual(apply_migrations(conn, 'mysql', migration), ['158_chat_draft_restores'])
            self.assertEqual(apply_migrations(conn, 'mysql', migration), [])
            self.assertEqual(set(_columns(conn, 'chat_draft_restores')),
                             {'id', 'owner_id', 'conversation_id', 'chat_run_id', 'content', 'created_at'})
            run_migration = [entry for entry in MIGRATIONS
                             if entry[0] == '159_chat_run_draft_restore_reason']
            self.assertEqual(apply_migrations(conn, 'mysql', run_migration),
                             ['159_chat_run_draft_restore_reason'])
            self.assertIn('restore_prompt_on_cancel', _columns(conn, 'chat_runs'))
            self.assertEqual(apply_migrations(conn, 'mysql', run_migration), [])
            conn.close()
            engine.dispose()


if __name__ == '__main__':
    unittest.main()
