"""Current group admission and frozen, bounded caller scope on real MySQL."""
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from tests._auth_harness import AuthHarness


class GroupRequestAdmissionTests(AuthHarness, unittest.TestCase):
    users=[('alice','member'),('bob','member'),('admin','admin')]

    def setUp(self):
        super().setUp()
        # Admission fixture intentionally has no usable group model; do not let
        # a Codex installed on the test machine change initial node states.
        shared_runtime = patch('config.SERVER_SHARED_RUNTIMES_ENABLED', False)
        shared_runtime.start()
        self.addCleanup(shared_runtime.stop)
        from models.agent import Agent
        self.alice=self.client('alice');self.bob=self.client('bob');self.admin=self.client('admin')
        self.db.add_all(Agent(id=i,owner_id='alice',name=f'Agent {i}',runtime='codex',
            model_provider='openai',model_name='test',api_key_encrypted='owner-secret',visibility='public') for i in (15,16))
        self.db.commit()
        self.cid=self.alice.post('/api/chat/groups',json={'title':'Bounded request'}).json()['id']
        self.alice.post(f'/api/chat/groups/{self.cid}/members',json={'member_kind':'user','user_id':'bob'})
        self.targets=[]
        for aid in (15,16):
            member=self.alice.post(f'/api/chat/groups/{self.cid}/members',json={'member_kind':'agent','agent_id':aid}).json()
            self.targets.append(member['id'])
            self.assertEqual(self.alice.put(f'/api/chat/groups/{self.cid}/agent-grants/{aid}',json={}).status_code,200)
        self.base=f'/api/chat/groups/{self.cid}'
        response=self.bob.post(self.base+'/messages',json={'content':'Research and draft','client_message_id':'source',
                    'mentions':self.targets})
        self.assertEqual(response.status_code,201,response.text)
        self.source=response.json()['message']['id']
        self.assertEqual(response.json()['request']['source_message_id'],self.source)

    def admit(self,client=None,**payload):
        return (client or self.bob).post(self.base+'/requests',json={'source_message_id':self.source,**payload})

    @patch('config.SERVER_SHARED_RUNTIMES_ENABLED', False)
    def test_request_nodes_scopes_and_event_commit_once_without_execution(self):
        from models.group_request import GroupRequest
        from models.chat_run import ChatRun
        from models.chat_event import ChatEvent
        from services.chat_service import chat_service
        from services import chat_queue
        with patch.object(chat_service,'send_message') as execute:
            first=self.admit();again=self.admit()
            self.assertEqual(first.status_code,200,first.text)
            self.assertEqual(again.status_code,200,again.text)
            self.assertEqual(first.json()['id'],again.json()['id'])
            self.assertFalse(chat_queue.consume_one_queued_chat(self.Session))
        execute.assert_not_called()
        self.db.expire_all()
        request=self.db.query(GroupRequest).one()
        self.assertEqual(request.requester_user_id,'bob')
        self.assertEqual(request.status,'awaiting_runtime')
        nodes=self.db.query(ChatRun).filter_by(group_request_id=request.id).all()
        self.assertEqual(len(nodes),2)
        from services.group_execution_scope import validate_group_execution_scope
        for node in nodes:
            self.assertEqual(node.status,'blocked')
            self.assertEqual(node.caller_user_id,'bob')
            self.assertIsNone(node.user_message_id)
            scope=validate_group_execution_scope(self.db,node)
            self.assertEqual(scope['caller_user_id'],'bob')
            self.assertEqual(scope['resources'],{'message_ids':[self.source],'tool_ids':[],'project_ids':[],'paths':[]})
            self.assertNotIn('owner-secret',str(scope))
        self.assertEqual(self.db.query(ChatEvent).filter_by(conversation_id=self.cid,event_type='request.created').count(),1)
        self.db.rollback()
        listed=self.alice.get(self.base+'/requests')
        self.assertEqual(listed.status_code,200,listed.text)
        self.assertEqual(len(listed.json()['items']),1)
        self.assertNotIn('execution_scope',listed.text)

    def test_author_and_current_membership_not_group_owner_or_global_admin(self):
        from models.group_request import GroupRequest
        self.assertEqual(self.admit(self.alice).status_code,404)
        self.assertEqual(self.admit(self.admin).status_code,404)
        from models.conversation_member import ConversationMember
        member=self.db.query(ConversationMember).filter_by(
            conversation_id=self.cid,user_id='bob').one()
        self.assertEqual(self.alice.delete(self.base+f'/members/{member.id}').status_code,204)
        self.assertEqual(self.admit().status_code,404)
        self.assertEqual(self.bob.get(self.base+'/requests').status_code,404)
        self.assertEqual(self.db.query(GroupRequest).count(),1)

    def test_revoked_agent_target_fails_atomic_admission(self):
        from models.group_request import GroupRequest
        from models.chat_run import ChatRun
        self.alice.delete(self.base+'/agent-grants/16')
        self.assertEqual(self.admit().status_code,404)
        self.assertEqual(self.db.query(GroupRequest).count(),1)
        self.assertEqual(self.db.query(ChatRun).count(),2)

    def test_text_at_and_cross_group_source_do_not_admit(self):
        source=self.bob.post(self.base+'/messages',json={'content':'@Agent 15','client_message_id':'plain'}).json()['message']['id']
        self.assertEqual(self.admit(source_message_id=source).status_code,422)
        cid=self.bob.post('/api/chat/groups',json={'title':'Other'}).json()['id']
        response=self.bob.post(f'/api/chat/groups/{cid}/requests',json={'source_message_id':self.source})
        self.assertEqual(response.status_code,404)

    def test_client_cannot_supply_caller_resource_paths_or_work_item(self):
        from models.group_request import GroupRequest
        for payload in ({'caller_user_id':'alice'},{'agent_ids':[15]},{'resource_scope':{'paths':['/home/alice']}},
                        {'execution_scope':{}},{'work_item_id':1}):
            with self.subTest(payload=payload):
                self.assertEqual(self.admit(**payload).status_code,422)
        self.assertEqual(self.db.query(GroupRequest).count(),1)

    def test_frozen_scope_fails_after_grant_revocation_and_regrant(self):
        from models.chat_run import ChatRun
        from services.group_execution_scope import validate_group_execution_scope
        self.assertEqual(self.admit().status_code,200)
        self.alice.delete(self.base+'/agent-grants/15')
        self.alice.put(self.base+'/agent-grants/15',json={})
        node=self.db.query(ChatRun).filter_by(agent_id=15).one()
        with self.assertRaises(HTTPException):validate_group_execution_scope(self.db,node)

    def test_same_source_replay_after_regrant_requires_reconfirmation(self):
        self.assertEqual(self.admit().status_code,200)
        self.alice.delete(self.base+'/agent-grants/15')
        self.alice.put(self.base+'/agent-grants/15',json={})
        replay=self.admit()
        self.assertEqual(replay.status_code,409,replay.text)

    def test_scope_hash_tamper_and_source_edit_fail_closed(self):
        from models.chat_run import ChatRun
        from models.message import Message
        from services.group_execution_scope import validate_group_execution_scope
        self.assertEqual(self.admit().status_code,200)
        node=self.db.query(ChatRun).filter_by(agent_id=15).one()
        original=node.execution_scope_json
        node.execution_scope_json={**original,'caller_user_id':'alice'}
        self.db.flush()
        with self.assertRaises(HTTPException):validate_group_execution_scope(self.db,node)
        self.db.rollback()
        self.db.query(Message).filter_by(id=self.source).update({'content':'Different instruction'})
        self.db.commit()
        with self.assertRaises(HTTPException):validate_group_execution_scope(self.db,node)


    def test_concurrent_source_admission_creates_one_request_and_node_set(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from models.group_request import GroupRequest
        from models.chat_run import ChatRun
        start=threading.Barrier(2)
        def submit(_):
            start.wait(timeout=5)
            return self.admit().status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses=list(pool.map(submit,range(2)))
        self.assertEqual(sorted(statuses),[200,200])
        self.assertEqual(self.db.query(GroupRequest).count(),1)
        self.assertEqual(self.db.query(ChatRun).count(),2)

    def test_caller_remove_rejoin_invalidates_frozen_member_generation(self):
        from models.chat_run import ChatRun
        from models.conversation_member import ConversationMember
        from services.group_execution_scope import validate_group_execution_scope
        self.assertEqual(self.admit().status_code,200)
        member=self.db.query(ConversationMember).filter_by(conversation_id=self.cid,user_id='bob').one()
        member_id=member.id
        self.db.rollback()
        self.alice.delete(self.base+f'/members/{member_id}')
        self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'})
        node=self.db.query(ChatRun).filter_by(agent_id=15).one()
        with self.assertRaises(HTTPException):validate_group_execution_scope(self.db,node)

    def test_expired_scope_requires_new_confirmation(self):
        from models.chat_run import ChatRun
        from services.group_execution_scope import validate_group_execution_scope
        self.assertEqual(self.admit().status_code,200)
        node=self.db.query(ChatRun).filter_by(agent_id=15).one()
        with patch('services.group_execution_scope.time.time',return_value=node.execution_scope_json['expires_at']):
            with self.assertRaises(HTTPException):validate_group_execution_scope(self.db,node)


class GroupExecutionScopeSchemaTests(unittest.TestCase):
    def setUp(self):
        from tests._mysql_harness import disposable_mysql_database
        from tests.test_migrations import MySQLConnection
        from migrations import MIGRATIONS
        self.scope=disposable_mysql_database();self.engine=self.scope.__enter__()
        self.conn=MySQLConnection(self.engine.raw_connection())
        self.conn.execute('CREATE TABLE chat_runs (id INT PRIMARY KEY, group_request_id INT NULL) ENGINE=InnoDB')
        self.conn.execute('INSERT INTO chat_runs VALUES (1,NULL),(2,4)');self.conn.commit()
        self.batch=[row for row in MIGRATIONS if row[0]=='201_group_execution_scope']

    def tearDown(self):
        self.conn.close();self.engine.dispose();self.scope.__exit__(None,None,None)

    def up(self):
        from migrations import apply_migrations
        self.assertEqual(len(self.batch),1)
        return apply_migrations(self.conn,'mysql',self.batch)

    def test_repeat_up_old_null_defaults_and_empty_down_up(self):
        from migrations import DOWN
        from tests.test_migrations import _columns
        self.assertEqual(self.up(),['201_group_execution_scope'])
        self.assertEqual(self.up(),[])
        self.batch[0][2](self.conn,'mysql')
        self.assertEqual(self.conn.execute('SELECT execution_scope_json,scope_hash FROM chat_runs').fetchall(),((None,None),(None,None)))
        DOWN['201_group_execution_scope'](self.conn,'mysql')
        self.assertNotIn('scope_hash',_columns(self.conn,'chat_runs'))
        self.assertEqual(self.conn.execute('SELECT * FROM chat_runs').fetchall(),((1,None),(2,4)))
        self.batch[0][2](self.conn,'mysql')

    def test_scope_pair_only_on_group_and_populated_down_refuses(self):
        from pymysql.err import IntegrityError,OperationalError
        from migrations import DOWN,RollbackNotSupported
        from tests.test_migrations import _columns
        self.up()
        for sql in ["UPDATE chat_runs SET execution_scope_json='{}' WHERE id=2",
                    "UPDATE chat_runs SET scope_hash=REPEAT('a',64) WHERE id=2",
                    "UPDATE chat_runs SET execution_scope_json='{}',scope_hash='bad' WHERE id=2",
                    "UPDATE chat_runs SET execution_scope_json='{}',scope_hash=REPEAT('a',64) WHERE id=1"]:
            with self.subTest(sql=sql),self.assertRaises((IntegrityError,OperationalError)):
                self.conn.execute(sql)
        self.conn.execute("UPDATE chat_runs SET execution_scope_json='{}',scope_hash=REPEAT('a',64) WHERE id=2")
        self.conn.commit();before=_columns(self.conn,'chat_runs')
        with self.assertRaises(RollbackNotSupported):DOWN['201_group_execution_scope'](self.conn,'mysql')
        self.assertEqual(_columns(self.conn,'chat_runs'),before)
