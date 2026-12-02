import unittest
from unittest.mock import patch
from models.agent import Agent
from models.chat_run import ChatRun
from models.collab import WorkItem, WorkItemRun
from tests._auth_harness import AuthHarness
from services.group_action_tools import catalog_for_run, execute_for_run

class GroupActionTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'admin'), ('bob', 'member')]

    def setUp(self):
        super().setUp()
        self.alice = self.client('alice')
        self.db.add(Agent(id=15, owner_id='alice', name='调度', runtime='hermes',
            model_provider='cli', model_name='test', api_key_encrypted='', status='active'))
        self.db.commit()
        group = self.alice.post('/api/chat/groups', json={'title':'Actions'}).json()
        self.cid = group['id']; self.base = f'/api/chat/groups/{self.cid}'
        self.member = self.alice.post(self.base+'/members', json={'member_kind':'agent','agent_id':15}).json()['id']
        response = self.alice.post('/api/tasks', json={'title':'分析Orca'})
        self.assertIn(response.status_code, (200,201), response.text)
        self.task = response.json()['task']

    def send(self, content):
        with patch('services.runtime_exec.enabled', return_value=True):
            response = self.alice.post(self.base+'/messages', json={'content':content,
                'client_message_id':str(len(content)), 'mentions':[self.member]})
        self.assertEqual(response.status_code,201,response.text)
        return response.json()['request']['nodes'][0]['id']

    def test_start_dispatches_real_queue_and_scope_still_publishes(self):
        from services.group_execution_scope import validate_group_execution_scope
        run_id = self.send('查询 '+self.task['identifier']+' 并启动任务')
        result = execute_for_run(self.Session, run_id, 'get_task', {'task_id':self.task['id']})
        self.assertEqual(result['task']['id'], self.task['id'])
        result = execute_for_run(self.Session, run_id, 'start_task', {'task_id':self.task['id'],
            'assignee_kind':'agent','assignee_id':'15'})
        self.assertNotIn('error',result,result)
        self.db.expire_all()
        queue = self.db.query(WorkItemRun).filter_by(work_item_id=self.task['id']).all()
        self.assertEqual(len(queue),1)
        self.assertEqual(queue[0].status,'queued')
        scope = validate_group_execution_scope(self.db,self.db.get(ChatRun,run_id))
        self.assertIn(self.task['identifier'],scope['resources']['task_context'])

    def test_inquiry_and_config_deny_write_and_member_cannot_borrow_owner(self):
        run_id=self.send('查询 '+self.task['identifier']+' 目标如何')
        result=execute_for_run(self.Session,run_id,'assign_task',{'task_id':self.task['id'],
            'assignee_kind':'agent','assignee_id':'15','start':True})
        self.assertIn('error',result)
        self.db.rollback()
        self.assertEqual(self.db.query(WorkItemRun).count(),0)
        agent=self.db.get(Agent,15); agent.model_config_json={'group_tool_allowlist':[]}; self.db.commit()
        run_id=self.send('启动任务 '+self.task['identifier'])
        with self.Session() as db:
            self.assertEqual(catalog_for_run(db,run_id),[])

    def test_real_response_tool_loop_publishes_task_read_result(self):
        from services.group_run_worker import consume_one_queued_group
        from models.message import Message
        run_id=self.send('查询 '+self.task['identifier'])
        outputs=[{'reply':'{"tool_call":{"name":"get_task","arguments":{"task_id":'+str(self.task['id'])+'}}}'},
            {'reply':'已查询任务：分析Orca。'}]
        with patch('services.runtime_exec.enabled',return_value=True), patch('services.runtime_exec.execute',side_effect=outputs):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        run=self.db.get(ChatRun,run_id)
        self.assertEqual(run.status,'done')
        self.assertIn('分析Orca', self.db.get(Message,run.agent_message_id).content)

    def test_shared_group_cannot_read_private_task_or_borrow_agent_owner(self):
        self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'})
        run_id=self.send('查询 '+self.task['identifier'])
        result=execute_for_run(self.Session,run_id,'get_task',{'task_id':self.task['id']})
        self.assertIn('error',result)
        bob=self.client('bob')
        with patch('services.runtime_exec.enabled', return_value=True):
            response=bob.post(self.base+'/messages',json={'content':'启动任务 '+self.task['identifier'],
                'client_message_id':'bob-action','mentions':[self.member]})
        self.assertEqual(response.status_code,201,response.text)
        with self.Session() as db:
            self.assertEqual(catalog_for_run(db,response.json()['request']['nodes'][0]['id']),[])

    def test_worker_publishes_successful_start_and_a_real_run_receipt(self):
        from services.group_run_worker import consume_one_queued_group
        from models.message import Message
        run_id=self.send('启动任务 '+self.task['identifier'])
        outputs=[{'reply':'{"tool_call":{"name":"start_task","arguments":{"task_id":'+str(self.task['id'])+',"assignee_kind":"agent","assignee_id":"15"}}}'},
                 {'reply':'任务已入队。'}]
        with patch('services.runtime_exec.enabled',return_value=True), patch('services.runtime_exec.execute',side_effect=outputs):
            self.assertTrue(consume_one_queued_group(self.Session))
        self.db.expire_all()
        run=self.db.get(ChatRun,run_id)
        self.assertEqual(run.status,'done')
        output=self.db.get(Message,run.agent_message_id).content
        task_run=self.db.query(WorkItemRun).filter_by(work_item_id=self.task['id']).one()
        self.assertIn(task_run.run_id,output)
        self.assertIn('start_task 成功',output)
