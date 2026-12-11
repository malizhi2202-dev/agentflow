import unittest


class GroupContinuationIntentTests(unittest.TestCase):
    def test_continuing_delivery_is_an_action_but_questions_are_not(self):
        from services.group_action_tools import action_requested
        self.assertTrue(action_requested('请总控继续项目5原目标，自主复核并收尾遗留任务。'))
        self.assertFalse(action_requested('只是询问项目5如何验收，不要执行。'))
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

    def test_bound_project_prevents_cross_project_task_creation(self):
        from models.project import Project
        from models.conversation import Conversation
        projects=[Project(owner_id='alice',workspace_id=1,name=name) for name in ['current','old']]
        self.db.add_all(projects);self.db.flush()
        self.db.get(Conversation,self.cid).project_id=projects[0].id
        self.db.commit()
        run_id=self.send('继续当前项目，创建新的验收任务')
        wrong=execute_for_run(self.Session,run_id,'create_task',{'title':'wrong','project_id':projects[1].id})
        self.assertIn('error',wrong)
        result=execute_for_run(self.Session,run_id,'create_task',{'title':'correct'})
        self.assertNotIn('error',result,result)
        self.db.expire_all()
        task=self.db.query(WorkItem).filter_by(title='correct').one()
        self.assertEqual(task.project_id,projects[0].id)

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

    def test_project_creation_is_available_only_for_explicit_owner_action(self):
        run_id = self.send('创建项目：独立问答系统')
        with self.Session() as db:
            self.assertIn('create_project', {row['name'] for row in catalog_for_run(db, run_id)})
        result = execute_for_run(self.Session, run_id, 'create_project', {'name': '独立问答系统'})
        self.assertNotIn('error', result, result)
        self.assertTrue(result['project']['id'])
        self.alice.post(self.base+'/members', json={'member_kind':'user','user_id':'bob'})
        shared_run = self.send('创建项目：群共享问答系统')
        with self.Session() as db:
            self.assertNotIn('create_project', {row['name'] for row in catalog_for_run(db, shared_run)})

    def test_owner_group_can_discover_tasks_but_shared_group_cannot_list_private_tasks(self):
        run_id = self.send('继续项目验收任务')
        with self.Session() as db:
            names = {row['name'] for row in catalog_for_run(db, run_id)}
            self.assertIn('list_tasks', names)
            self.assertIn('inspect_project_evidence', names)
        result = execute_for_run(self.Session, run_id, 'list_tasks', {})
        self.assertTrue(any(row['id'] == self.task['id'] for row in result['tasks']))
        self.alice.post(self.base+'/members', json={'member_kind':'user','user_id':'bob'})
        shared_run = self.send('请继续项目验收任务并核对状态')
        with self.Session() as db:
            names = {row['name'] for row in catalog_for_run(db, shared_run)}
            self.assertNotIn('list_tasks', names)
            self.assertNotIn('inspect_project_evidence', names)

    def test_task_lookup_includes_bounded_actual_execution_receipt(self):
        from services.collab_service import record_run
        run = record_run(self.db, self.db.get(WorkItem, self.task['id']), 'verified-receipt', agent_id=15)
        run.status = 'succeeded'
        run.summary = '真实接口验收 200，两个角色与最终回答通过。' + 'x' * 5000
        self.db.commit()
        group_run = self.send('查询任务执行验收结果')
        result = execute_for_run(self.Session, group_run, 'get_task', {'task_id':self.task['id']})
        self.assertEqual(result['latest_run']['status'], 'succeeded')
        self.assertIn('真实接口验收 200', result['latest_run']['summary'])
        self.assertLessEqual(len(result['latest_run']['summary']), 3000)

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
