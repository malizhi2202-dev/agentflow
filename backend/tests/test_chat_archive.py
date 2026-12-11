"""归档保留历史、禁止发送、只有会话本人能恢复。"""
import os
import sys
import threading
import time
import unittest
import datetime
from unittest.mock import patch
from sqlalchemy import event

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from models.agent import Agent
from models.conversation import Conversation
from models.chat_run import ChatRun
from models.channel_config import ChannelConfig
from models.message import Message
from models.rsi import Memory
from models.orchestration import OrchestrationInstance, SceneRun
from models.collab import WorkItemRun
from time_utils import utcnow
from services import runtime_tracer
from migrations import MIGRATIONS, apply_migrations
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection
from tests._auth_harness import AuthHarness
from services.channel_adapter import UniversalMessage


class ChatArchiveTests(AuthHarness, unittest.TestCase):
    users = [('admin', 'admin'), ('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        super().setUp()
        tracer_patch = patch.object(runtime_tracer, 'SessionLocal', self.Session)
        tracer_patch.start()
        self._patchers.append(tracer_patch)
        self.db.add(Agent(id=15, owner_id='alice', name='公开助手', runtime='hermes',
                          model_provider='openai', model_name='test', api_key_encrypted='',
                          visibility='public'))
        self.db.add(Conversation(id=31, agent_id=15, owner_id='alice', title='我的私密对话'))
        self.db.flush()
        self.db.add(Message(conversation_id=31, role='agent', content='保留的历史', status='done'))
        self.db.commit()
        self.alice = self.client('alice')

    def test_archive_is_read_only_and_preserves_history_without_model_call(self):
        archived = self.alice.put('/api/chat/conversations/31/archive', json={'archived': True})
        self.assertEqual(archived.status_code, 200, archived.text)
        self.assertIsNotNone(archived.json()['archived_at'])
        self.assertIsNotNone(self.alice.get('/api/chat/conversations').json()[0]['archived_at'])
        with patch('services.chat_service._generate') as model:
            rejected = self.alice.post('/api/agents/15/chat', json={'content': '新消息', 'conversation_id': 31})
        self.assertEqual(rejected.status_code, 409, rejected.text)
        model.assert_not_called()
        self.assertEqual(self.db.query(Message).filter(Message.conversation_id == 31).count(), 1)
        history = self.alice.get('/api/chat/31/messages')
        self.assertEqual([row['content'] for row in history.json()], ['保留的历史'])

    def test_sender_waiting_on_archive_row_lock_observes_read_only_state(self):
        from services.chat_service import ArchivedConversationError, chat_service

        archive_db = self.Session()
        locked = archive_db.query(Conversation).filter_by(
            id=31, owner_id='alice').with_for_update().one()
        locked.archived_at = utcnow()
        archive_db.flush()

        sender_id = []
        query_started = threading.Event()
        sender_result = {}

        def before_cursor_execute(_connection, _cursor, statement, _parameters, _context, _many):
            if (sender_id and threading.get_ident() == sender_id[0]
                    and 'from conversations' in ' '.join(statement.lower().split())
                    and 'for update' in statement.lower()):
                query_started.set()

        def send():
            sender_id.append(threading.get_ident())
            db = self.Session()
            try:
                sender_result['value'] = chat_service.send_message(
                    15, '归档后不能写入', 'alice', db, conversation_id=31,
                    actor={'id': 'alice', 'role': 'member', 'active': True,
                           'custom_permissions': []},
                )
            except BaseException as exc:
                sender_result['error'] = exc
            finally:
                db.close()

        event.listen(self.engine, 'before_cursor_execute', before_cursor_execute)
        worker = threading.Thread(target=send)
        try:
            with patch('services.chat_service._generate', return_value=('不应运行', {})) as generate:
                worker.start()
                self.assertTrue(query_started.wait(3), 'sender did not reach the conversation row lock')
                archive_db.commit()
                worker.join(5)
                generate.assert_not_called()
        finally:
            event.remove(self.engine, 'before_cursor_execute', before_cursor_execute)
            archive_db.close()

        self.assertFalse(worker.is_alive())
        self.assertIsInstance(sender_result.get('error'), ArchivedConversationError)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=31).count(), 1)
        self.assertEqual(self.db.query(ChatRun).filter_by(conversation_id=31).count(), 0)

    def test_archiving_stops_running_chat_and_preserves_its_history(self):
        entered = threading.Event()
        release = threading.Event()
        submitted = {}

        def slow_generate(*_args, **_kwargs):
            entered.set()
            release.wait(5)
            return '不应保留的迟到回复', {}

        def submit():
            client = self.client('alice')
            try:
                submitted['response'] = client.post(
                    '/api/agents/15/chat', json={'content': '归档时正在运行',
                                                 'conversation_id': 31})
            finally:
                client.close()

        with patch('services.chat_service._generate', side_effect=slow_generate):
            worker = threading.Thread(target=submit)
            worker.start()
            self.assertTrue(entered.wait(3), '在线模型调用没有启动')
            deadline = time.monotonic() + 3
            run = None
            while time.monotonic() < deadline:
                run = self.db.query(ChatRun).order_by(ChatRun.id.desc()).first()
                if run is not None:
                    break
                time.sleep(.02)
            self.assertIsNotNone(run, '在线消息没有持久运行记录')

            archived = self.alice.put('/api/chat/conversations/31/archive',
                                       json={'archived': True})
            self.assertEqual(archived.status_code, 200, archived.text)
            release.set()
            worker.join(5)

        self.assertFalse(worker.is_alive())
        self.assertEqual(submitted['response'].status_code, 200,
                         submitted['response'].text)
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, 'cancelled')
        history = self.alice.get('/api/chat/31/messages')
        self.assertEqual([message['content'] for message in history.json()],
                         ['保留的历史', '归档时正在运行', '已停止'])

    def test_archiving_external_channel_cancels_inflight_run_and_unbinds_room(self):
        from services.chat_service import chat_service

        external = Conversation(id=32, agent_id=15, owner_id='alice', channel_type='slack',
                                channel_conversation_id='external:room-32', title='外部会话')
        self.db.add(external)
        self.db.commit()
        entered = threading.Event()
        release = threading.Event()
        submitted = {}

        def slow_generate(*_args, **_kwargs):
            entered.set()
            release.wait(5)
            return '不应发送的外部迟到回复', {}

        def submit():
            db = self.Session()
            try:
                submitted['result'] = chat_service.send_message(
                    15, '渠道输入', 'alice', db, conversation_id=32, channel_type='slack',
                    actor={'id': 'alice', 'role': 'member', 'active': True,
                           'custom_permissions': []},
                )
            except BaseException as exc:
                submitted['error'] = exc
            finally:
                db.close()

        try:
            with patch('services.chat_service._generate', side_effect=slow_generate):
                worker = threading.Thread(target=submit)
                worker.start()
                self.assertTrue(entered.wait(3), '外部渠道模型调用没有启动')
                deadline = time.monotonic() + 3
                run = None
                while time.monotonic() < deadline:
                    run = self.db.query(ChatRun).filter_by(conversation_id=32).first()
                    if run is not None:
                        break
                    time.sleep(.02)
                self.assertIsNotNone(run, '外部渠道消息没有持久运行记录')

                archived = self.alice.put('/api/chat/conversations/32/archive',
                                           json={'archived': True})
                self.assertEqual(archived.status_code, 200, archived.text)
                release.set()
                worker.join(5)
        finally:
            release.set()

        self.assertFalse(worker.is_alive())
        self.assertNotIn('error', submitted)
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).filter_by(conversation_id=32).one().status,
                         'cancelled')
        archived_row = self.db.query(Conversation).filter_by(id=32).one()
        self.assertIsNotNone(archived_row.archived_at)
        self.assertIsNone(archived_row.channel_conversation_id)
        history = self.alice.get('/api/chat/32/messages')
        self.assertEqual([message['content'] for message in history.json()],
                         ['渠道输入', '已停止'])

    def test_inbound_after_archive_creates_new_session_and_restore_does_not_rebind_old(self):
        from routes.channel_api import _channel_conversation

        cfg = ChannelConfig(
            agent_id=15, owner_id='alice', channel_type='slack',
            webhook_uuid='archive-lifecycle-channel', credentials_encrypted='fixture',
            status='active', enabled=True,
        )
        self.db.add(cfg)
        self.db.commit()
        msg = UniversalMessage(
            content='第一条外部消息', sender_id='external-sender',
            conversation_id='external-room',
        )
        raw = {'team_id': 'workspace-1'}

        original = _channel_conversation(self.db, cfg, 'slack', 'alice', msg, raw)
        original_id = original.id
        original_key = original.channel_conversation_id
        archived = self.alice.put(
            f'/api/chat/conversations/{original_id}/archive', json={'archived': True},
        )
        self.assertEqual(archived.status_code, 200, archived.text)
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(Conversation, original_id).archived_at)
        self.assertIsNone(self.db.get(Conversation, original_id).channel_conversation_id)

        # The same external room now maps to a fresh history row.
        inbound = _channel_conversation(self.db, cfg, 'slack', 'alice', msg, raw)
        self.assertNotEqual(inbound.id, original_id)
        self.assertEqual(inbound.channel_conversation_id, original_key)

        restored = self.alice.put(
            f'/api/chat/conversations/{original_id}/archive', json={'archived': False},
        )
        self.assertEqual(restored.status_code, 200, restored.text)
        self.db.expire_all()
        restored_row = self.db.get(Conversation, original_id)
        self.assertIsNone(restored_row.archived_at)
        self.assertIsNone(restored_row.channel_conversation_id)

        # Restoring the old history never steals the live room binding.
        again = _channel_conversation(self.db, cfg, 'slack', 'alice', msg, raw)
        self.assertEqual(again.id, inbound.id)
        self.assertEqual(
            self.db.query(Conversation).filter_by(
                agent_id=15, owner_id='alice', channel_type='slack',
                channel_conversation_id=original_key,
            ).count(),
            1,
        )

    def test_unarchive_restores_writability_without_losing_history(self):
        self.alice.put('/api/chat/conversations/31/archive', json={'archived': True})
        restored = self.alice.put('/api/chat/conversations/31/archive', json={'archived': False})
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertIsNone(restored.json()['archived_at'])
        with patch('services.chat_service._generate', return_value=('已恢复', {})):
            sent = self.alice.post('/api/agents/15/chat', json={'content': '继续', 'conversation_id': 31})
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertEqual(sent.json()['agent_message']['content'], '已恢复')
        self.assertEqual(self.db.query(Message).filter(Message.conversation_id == 31).count(), 3)

    def test_bob_and_admin_cannot_archive_or_restore_alice_conversation(self):
        for uid in ('bob', 'admin'):
            client = self.client(uid)
            for archived in (True, False):
                result = client.put('/api/chat/conversations/31/archive', json={'archived': archived})
                self.assertEqual(result.status_code, 404, result.text)
        self.assertEqual(self.alice.get('/api/chat/conversations').json()[0]['archived_at'], None)

    def test_missing_or_malformed_archive_request_does_not_change_session(self):
        for body in ({}, {'archived': 'false'}, {'archived': 1}):
            result = self.alice.put('/api/chat/conversations/31/archive', json=body)
            self.assertEqual(result.status_code, 400, result.text)
        self.assertIsNone(self.alice.get('/api/chat/conversations').json()[0]['archived_at'])

    def test_delete_removes_only_owners_conversation_and_run_but_keeps_derived_memory(self):
        user_message = Message(conversation_id=31, role='user', content='私密输入', status='done')
        agent_message = Message(conversation_id=31, role='agent', content='待运行', status='pending')
        self.db.add_all([user_message, agent_message])
        self.db.flush()
        self.db.add(ChatRun(conversation_id=31, user_message_id=user_message.id,
                            agent_message_id=agent_message.id, runtime_name='hermes',
                            status='queued'))
        memory = Memory(owner_id='alice', scope='user', content='保留已提炼记忆',
                        status='promoted', life_status='active', visibility='public',
                        source_conversation_id=31)
        self.db.add(memory)
        self.db.commit()

        deleted = self.alice.delete('/api/chat/conversations/31')

        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.db.expire_all()
        self.assertIsNone(self.db.query(Conversation).filter_by(id=31).first())
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=31).count(), 0)
        self.assertEqual(self.db.query(ChatRun).count(), 0)
        saved_memory = self.db.query(Memory).filter_by(id=memory.id).one()
        self.assertIsNone(saved_memory.source_conversation_id)
        self.assertEqual(saved_memory.content, '保留已提炼记忆')
        self.assertEqual(saved_memory.source_ref, 'deleted:conversation:31')
        from services.rsi_service import memory_is_usable_by
        self.assertFalse(memory_is_usable_by(saved_memory, 'alice', db=self.db))
        self.assertFalse(memory_is_usable_by(saved_memory, 'bob', db=self.db))

    def test_delete_is_owner_only_and_hides_conversation_existence(self):
        for uid in ('bob', 'admin'):
            response = self.client(uid).delete('/api/chat/conversations/31')
            self.assertEqual(response.status_code, 404, response.text)
        self.assertIsNotNone(self.db.query(Conversation).filter_by(id=31).first())

    def test_external_channel_conversation_must_be_archived_before_hard_delete(self):
        external = Conversation(agent_id=15, owner_id='alice', channel_type='slack',
                                channel_conversation_id='external:test-room', title='外部会话')
        self.db.add(external)
        self.db.flush()
        self.db.add(Message(conversation_id=external.id, role='agent', content='历史', status='done'))
        self.db.commit()

        denied = self.alice.delete(f'/api/chat/conversations/{external.id}')
        self.assertEqual(denied.status_code, 409, denied.text)
        self.assertIsNotNone(self.db.query(Conversation).filter_by(id=external.id).one())

        archived = self.alice.put(f'/api/chat/conversations/{external.id}/archive',
                                   json={'archived': True})
        self.assertEqual(archived.status_code, 200, archived.text)
        self.assertIsNone(archived.json()['channel_conversation_id'])
        deleted = self.alice.delete(f'/api/chat/conversations/{external.id}')
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertIsNone(self.db.query(Conversation).filter_by(id=external.id).first())

    def test_delete_rejects_task_channel_without_touching_task_run_history(self):
        task_conversation = Conversation(agent_id=15, owner_id='alice', channel_type='task',
                                         title='任务执行历史')
        self.db.add(task_conversation)
        self.db.flush()
        run = WorkItemRun(work_item_id=700, run_id='task-conversation-history',
                          conversation_id=task_conversation.id, agent_id=15,
                          status='running')
        self.db.add(run)
        self.db.commit()

        response = self.alice.delete(f'/api/chat/conversations/{task_conversation.id}')

        self.assertEqual(response.status_code, 404, response.text)
        for archived in (True, False):
            denied = self.alice.put(
                f'/api/chat/conversations/{task_conversation.id}/archive',
                json={'archived': archived})
            self.assertEqual(denied.status_code, 404, denied.text)
        renamed = self.alice.put(f'/api/chat/conversations/{task_conversation.id}/title',
                                 json={'title': '任务运行历史'})
        self.assertEqual(renamed.status_code, 404, renamed.text)
        self.assertIsNotNone(self.db.query(Conversation).filter_by(
            id=task_conversation.id).first())
        self.assertIsNone(self.db.query(Conversation).filter_by(
            id=task_conversation.id).one().archived_at)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(
            run_id='task-conversation-history').one().conversation_id, task_conversation.id)

    def test_delete_keeps_archived_history_until_scene_cancel_recovery_is_terminal(self):
        source_message = self.db.query(Message).filter_by(conversation_id=31).one()
        scene = OrchestrationInstance(owner_id='alice', name='删除测试场景',
                                      yaml_raw='apiVersion: ai-platform/v1\nspec: {}',
                                      status='running')
        self.db.add(scene)
        self.db.flush()
        run = SceneRun(scene_id=scene.id, caller_id='alice', source_message_id=source_message.id,
                       status='running', scene_yaml_snapshot='apiVersion: ai-platform/v1\nspec: {}',
                       input_json={}, lease_owner='unavailable-worker',
                       lease_expires_at=utcnow() + datetime.timedelta(seconds=60))
        self.db.add(run)
        self.db.commit()

        with patch('services.chat_service.CHAT_STOP_WAIT_SECONDS', .05):
            pending = self.alice.delete('/api/chat/conversations/31')
        self.assertEqual(pending.status_code, 409, pending.text)
        self.assertTrue(pending.json()['detail']['conversation_archived'])
        self.db.expire_all()
        self.assertIsNotNone(self.db.query(Conversation).filter_by(id=31).one().archived_at)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=31).count(), 1)
        self.assertEqual(self.db.query(SceneRun).one().status, 'running')
        self.assertIsNotNone(self.db.query(SceneRun).one().cancel_requested_at)

        stale_db = self.Session()
        try:
            stale_db.query(SceneRun).filter_by(id=run.id).update({
                SceneRun.lease_expires_at: utcnow() - datetime.timedelta(seconds=1),
            }, synchronize_session=False)
            stale_db.commit()
        finally:
            stale_db.close()
        from services.orchestration_executor import execute_queued_scene_run
        self.assertTrue(execute_queued_scene_run(run.id, session_factory=self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.query(SceneRun).one().status, 'cancelled')

        deleted = self.alice.delete('/api/chat/conversations/31')
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(deleted.json(), {'ok': True, 'retained_project_file_operations': 0})
        self.db.expire_all()
        self.assertIsNone(self.db.query(Conversation).filter_by(id=31).first())
        self.assertEqual(self.db.query(SceneRun).count(), 0)


class ChatArchiveMigrationTests(unittest.TestCase):
    def test_existing_conversation_survives_idempotent_archive_migration(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute('CREATE TABLE conversations (id INT PRIMARY KEY, title TEXT)')
            conn.execute("INSERT INTO conversations (id, title) VALUES (31, '旧会话')")
            migration = [entry for entry in MIGRATIONS if entry[0] == '058_conversation_archive']
            self.assertEqual(apply_migrations(conn, 'mysql', migration), ['058_conversation_archive'])
            self.assertEqual(apply_migrations(conn, 'mysql', migration), [])
            self.assertEqual(conn.execute('SELECT id, title, archived_at FROM conversations').fetchone(),
                             (31, '旧会话', None))
            conn.close()
            engine.dispose()


if __name__ == '__main__':
    unittest.main()
