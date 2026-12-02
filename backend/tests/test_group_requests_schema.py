"""Group request/node admission schema against disposable MySQL, never SQLite."""
import unittest
from unittest.mock import patch

from pymysql.err import IntegrityError, OperationalError
from migrations import MIGRATIONS, DOWN, apply_migrations, RollbackNotSupported
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection, _columns

VERSION = '200_group_request_nodes'


class GroupRequestsSchemaTests(unittest.TestCase):
    def setUp(self):
        self.scope = disposable_mysql_database()
        self.engine = self.scope.__enter__()
        self.conn = MySQLConnection(self.engine.raw_connection())
        for sql in [
            'CREATE TABLE conversations (id INT PRIMARY KEY) ENGINE=InnoDB',
            'CREATE TABLE messages (id INT PRIMARY KEY, conversation_id INT NOT NULL, sender_user_id VARCHAR(64) NULL, '
            'role VARCHAR(16) NOT NULL, UNIQUE KEY ux_messages_conversation_id (conversation_id,id)) ENGINE=InnoDB',
            'CREATE TABLE conversation_members (id INT PRIMARY KEY, conversation_id INT NOT NULL, '
            'UNIQUE KEY ux_conversation_members_conversation_id (conversation_id,id)) ENGINE=InnoDB',
            'CREATE TABLE work_items (id INT PRIMARY KEY) ENGINE=InnoDB',
            'CREATE TABLE chat_runs (id INT AUTO_INCREMENT PRIMARY KEY, conversation_id INT NOT NULL, '
            'user_message_id INT NULL UNIQUE, runtime_name VARCHAR(32) NOT NULL) ENGINE=InnoDB',
            'INSERT INTO conversations VALUES (1),(2)',
            "INSERT INTO messages VALUES (1,1,'alice','user'),(2,1,'bob','user'),(3,2,'alice','user'),"
            "(4,1,NULL,'user'),(5,1,'alice','agent')",
            'INSERT INTO conversation_members VALUES (1,1),(2,2)',
            "INSERT INTO chat_runs (conversation_id,user_message_id,runtime_name) VALUES (1,1,'codex')",
        ]:
            self.conn.execute(sql)
        self.conn.commit()
        self.batch = [row for row in MIGRATIONS if row[0] == VERSION]

    def tearDown(self):
        self.conn.close()
        self.engine.dispose()
        self.scope.__exit__(None, None, None)

    def up(self):
        self.assertEqual(len(self.batch), 1, 'missing group request migration')
        return apply_migrations(self.conn, 'mysql', self.batch)

    def request(self, *, source=2, caller='bob', conversation=1):
        self.conn.execute('INSERT INTO group_requests (conversation_id,source_message_id,requester_user_id) '
                          'VALUES (%s,%s,%s)', (conversation, source, caller))
        return self.conn.execute('SELECT LAST_INSERT_ID()').fetchone()[0]

    def node(self, request, key='answer', caller='bob', conversation=1, trigger=2, user=None):
        self.conn.execute('INSERT INTO chat_runs (conversation_id,runtime_name,group_request_id,trigger_message_id,'
                          'caller_user_id,node_key,user_message_id) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                          (conversation, 'codex', request, trigger, caller, key, user))

    def rejects(self, call):
        with self.assertRaises((IntegrityError, OperationalError)):
            call()

    def test_up_reentrant_defaults_and_model_columns(self):
        self.assertEqual(self.up(), [VERSION])
        self.assertEqual(self.up(), [])
        self.batch[0][2](self.conn, 'mysql')
        from models.group_request import GroupRequest
        from models.chat_run import ChatRun
        self.assertEqual(_columns(self.conn, 'group_requests'), set(GroupRequest.__table__.columns.keys()))
        self.assertTrue({'group_request_id','trigger_message_id','caller_user_id','node_key','generation'}
                        <= set(ChatRun.__table__.columns.keys()))
        self.assertEqual(self.conn.execute('SELECT user_message_id,group_request_id,generation FROM chat_runs').fetchall(),
                         ((1,None,0),))
        rid = self.request()
        self.assertEqual(self.conn.execute('SELECT status,revision,source_role,call_budget FROM group_requests WHERE id=%s',
                                          (rid,)).fetchone(), ('pending',1,'user',8))

    def test_source_requires_same_conversation_real_author_and_user_role(self):
        self.up()
        for source, caller, conversation in [(2,'alice',1),(3,'alice',1),(4,'alice',1),(5,'alice',1)]:
            with self.subTest(source=source):
                self.rejects(lambda: self.request(source=source, caller=caller, conversation=conversation))
        self.request()
        self.rejects(self.request)
        self.rejects(lambda: self.conn.execute("INSERT INTO group_requests (conversation_id,source_message_id,requester_user_id,source_role) VALUES (1,5,'alice','agent')"))

    def test_nodes_unique_case_sensitive_caller_bound_and_legacy_uniqueness(self):
        self.up()
        rid=self.request()
        self.node(rid, 'answer')
        self.node(rid, 'Answer')
        other = self.request(source=1, caller='alice')
        self.node(other, 'answer', caller='alice', trigger=1)
        self.rejects(lambda: self.conn.execute('UPDATE chat_runs SET generation=-1 WHERE group_request_id=%s',(rid,)))
        self.rejects(lambda: self.node(rid, 'answer'))
        self.rejects(lambda: self.node(rid, 'other', caller='alice'))
        self.rejects(lambda: self.node(rid, 'other', conversation=2, trigger=3))
        self.rejects(lambda: self.node(rid, 'other', trigger=3))
        self.rejects(lambda: self.node(rid, 'other', user=2))
        self.rejects(lambda: self.node(rid, ''))
        self.rejects(lambda: self.conn.execute("INSERT INTO chat_runs (conversation_id,user_message_id,runtime_name) VALUES (1,1,'codex')"))
        for field, value in [('group_request_id',str(rid)),('trigger_message_id','2'),('caller_user_id',"'bob'"),('node_key',"'x'")]:
            with self.subTest(partial=field):
                self.rejects(lambda: self.conn.execute(f"INSERT INTO chat_runs (conversation_id,runtime_name,{field}) VALUES (1,'codex',{value})"))

    def test_parent_root_assignee_and_cutoff_cannot_cross_conversation(self):
        self.up()
        rid=self.request()
        other=self.request(source=3,caller='alice',conversation=2)
        for field,value in [('parent_request_id',other),('root_request_id',other),('assignee_member_id',2),('context_cutoff_message_id',3)]:
            with self.subTest(field=field):
                self.rejects(lambda: self.conn.execute(f'UPDATE group_requests SET {field}=%s WHERE id=%s',(value,rid)))
        self.rejects(lambda: self.conn.execute('UPDATE group_requests SET revision=0 WHERE id=%s',(rid,)))
        self.rejects(lambda: self.conn.execute('UPDATE group_requests SET call_budget=-1 WHERE id=%s',(rid,)))

    def test_empty_down_preserves_legacy_data_then_up(self):
        self.up()
        DOWN[VERSION](self.conn,'mysql')
        self.assertFalse(_columns(self.conn,'group_requests'))
        self.assertNotIn('group_request_id',_columns(self.conn,'chat_runs'))
        self.assertEqual(self.conn.execute('SELECT * FROM chat_runs').fetchall(),((1,1,1,'codex'),))
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0],5)
        self.batch[0][2](self.conn,'mysql')
        self.request()

    def test_down_refuses_new_data_before_any_ddl(self):
        self.up()
        rid=self.request()
        before=_columns(self.conn,'chat_runs')
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported): DOWN[VERSION](self.conn,'mysql')
        self.assertEqual(_columns(self.conn,'chat_runs'),before)
        self.assertTrue(_columns(self.conn,'group_requests'))
        self.conn.execute('DELETE FROM group_requests WHERE id=%s',(rid,))
        self.conn.execute('UPDATE chat_runs SET generation=1')
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported): DOWN[VERSION](self.conn,'mysql')
        self.assertEqual(_columns(self.conn,'chat_runs'),before)
        self.assertTrue(_columns(self.conn,'group_requests'))


from tests._auth_harness import AuthHarness


class GroupRequestNodeCompatibilityTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member')]

    def test_orm_nodes_keep_trigger_and_caller_legacy_worker_never_claims(self):
        from models.agent import Agent
        from models.conversation import Conversation
        from models.message import Message
        from models.group_request import GroupRequest
        from models.chat_run import ChatRun
        from models.workspace import Workspace
        from services import chat_queue
        from services.chat_service import chat_service
        workspace=self.db.query(Workspace).filter_by(slug='default').one()
        agent=Agent(owner_id='alice', name='Worker',runtime='codex',model_provider='openai',
                    model_name='test',api_key_encrypted='')
        self.db.add(agent); self.db.flush()
        group=Conversation(kind='group',owner_id='alice',workspace_id=workspace.id,title='Group',agent_id=None)
        self.db.add(group); self.db.flush()
        source=Message(conversation_id=group.id,role='user',sender_user_id='alice',content='Two agents please')
        self.db.add(source); self.db.flush()
        request=GroupRequest(conversation_id=group.id,source_message_id=source.id,requester_user_id='alice')
        self.db.add(request); self.db.flush()
        nodes=[ChatRun(conversation_id=group.id,group_request_id=request.id,trigger_message_id=source.id,
                       caller_user_id='alice',node_key=key,agent_id=agent.id,runtime_name='codex',
                       execution_mode='provider') for key in ('research','draft')]
        self.db.add_all(nodes); self.db.commit()
        self.assertEqual(request.revision,1)
        with patch.object(chat_service,'send_message') as send:
            self.assertFalse(chat_queue.consume_one_queued_chat(self.Session))
        send.assert_not_called()
        self.db.expire_all()
        for node in nodes:
            self.assertEqual(node.status,'queued')
            self.assertEqual(node.attempts,0)
            self.assertEqual(node.generation,0)
            self.assertEqual(node.trigger_message_id,source.id)
            self.assertEqual(node.caller_user_id,'alice')
            self.assertIsNone(node.user_message_id)
            self.assertIsNone(node.lease_owner)

    def test_workspace_delete_cleans_request_nodes_and_task_after_running_guard(self):
        from models.collab import WorkItem
        from models.conversation import Conversation
        from models.conversation_member import ConversationMember
        from models.group_request import GroupRequest
        from models.chat_run import ChatRun
        from models.message import Message
        alice=self.client('alice')
        wid=alice.post('/api/workspaces',json={'name':'Request lifecycle'}).json()['workspace']['id']
        headers={'X-Workspace-ID':str(wid)}
        cid=alice.post('/api/chat/groups',headers=headers,json={'title':'Delete with requests'}).json()['id']
        keep=alice.post('/api/chat/groups',json={'title':'Keep group'}).json()['id']
        owner=self.db.query(ConversationMember).filter_by(conversation_id=cid,user_id='alice').one()
        task=WorkItem(workspace_id=wid,creator_id='alice',title='Linked task')
        first=Message(conversation_id=cid,role='user',sender_user_id='alice',content='Root')
        second=Message(conversation_id=cid,role='user',sender_user_id='alice',content='Child')
        kept_message=Message(conversation_id=keep,role='user',sender_user_id='alice',content='Keep request')
        self.db.add_all([task,first,second,kept_message]);self.db.flush()
        root=GroupRequest(conversation_id=cid,source_message_id=first.id,requester_user_id='alice',
                          assignee_member_id=owner.id,work_item_id=task.id,context_cutoff_message_id=second.id)
        kept=GroupRequest(conversation_id=keep,source_message_id=kept_message.id,requester_user_id='alice')
        self.db.add_all([root,kept]);self.db.flush()
        root.root_request_id=root.id
        kept.root_request_id=kept.id
        child=GroupRequest(conversation_id=cid,source_message_id=second.id,requester_user_id='alice',
                           parent_request_id=root.id,root_request_id=root.id)
        self.db.add(child);self.db.flush()
        run=ChatRun(conversation_id=cid,group_request_id=child.id,trigger_message_id=second.id,
                    caller_user_id='alice',node_key='draft',runtime_name='codex',status='running')
        self.db.add(run);self.db.commit()
        ids=(root.id,child.id,run.id,task.id)
        self.assertEqual(alice.delete(f'/api/workspaces/{wid}').status_code,409)
        self.db.expire_all()
        self.assertIsNotNone(run.cancel_requested_at)
        self.assertIsNotNone(self.db.get(WorkItem,task.id))
        self.assertIsNotNone(self.db.get(GroupRequest,root.id))
        run.status='done';self.db.commit()
        response=alice.delete(f'/api/workspaces/{wid}')
        self.assertEqual(response.status_code,204,response.text)
        self.db.rollback()
        self.assertIsNone(self.db.get(GroupRequest,ids[0]))
        self.assertIsNone(self.db.get(GroupRequest,ids[1]))
        self.assertIsNone(self.db.get(ChatRun,ids[2]))
        self.assertIsNone(self.db.get(WorkItem,ids[3]))
        self.assertIsNone(self.db.get(Conversation,cid))
        self.assertIsNotNone(self.db.get(Conversation,keep))
        self.db.refresh(kept)
        self.assertEqual(kept.root_request_id,kept.id)
