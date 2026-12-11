import threading
import unittest
from unittest.mock import patch

from tests._auth_harness import AuthHarness


class ImmediateDispatchTests(AuthHarness, unittest.TestCase):
    def test_group_different_agents_can_reply_while_one_is_working(self):
        from models.agent import Agent
        from services.group_run_worker import consume_one_queued_group
        from models.chat_run import ChatRun
        client = self.client('root')
        self.db.add_all([Agent(id=i, owner_id='root', name=f'Agent{i}', runtime='hermes',
            model_provider='cli', model_name='test', api_key_encrypted='', status='active') for i in (15,16)])
        self.db.commit()
        base = '/api/chat/groups/' + str(client.post('/api/chat/groups', json={'title':'Parallel'}).json()['id'])
        members = [client.post(base+'/members', json={'member_kind':'agent','agent_id':i}).json()['id'] for i in (15,16)]
        with patch('services.runtime_exec.enabled', return_value=True):
            response = client.post(base+'/messages', json={'content':'请分别分析',
                'client_message_id':'parallel','mentions':members})
        self.assertEqual(response.status_code, 201, response.text)
        entered, release = threading.Event(), threading.Event()
        results = []

        def infer(factory, run_id):
            with factory() as db:
                agent_id = db.get(ChatRun, run_id).agent_id
            if agent_id == 15:
                entered.set()
                release.wait(5)
            return f'Agent{agent_id} completed'

        def first():
            results.append(consume_one_queued_group(self.Session))

        with patch('services.runtime_exec.enabled', return_value=True), patch('services.group_run_worker.execute_group_response', side_effect=infer):
            thread = threading.Thread(target=first)
            thread.start()
            try:
                self.assertTrue(entered.wait(3))
                self.assertTrue(consume_one_queued_group(self.Session), 'other Agent is blocked behind group-wide lock')
            finally:
                release.set()
                thread.join(5)
        self.assertEqual(results, [True])

    def test_only_committed_runs_wake_dispatch(self):
        from services.dispatch_wakeup import signal
        from services.collab_service import create_item
        from models.collab import WorkItemRun
        from models.agent import Agent
        agent = Agent(owner_id='root', name='wake', runtime='codex', model_provider='cli',
                      model_name='test', api_key_encrypted='')
        self.db.add(agent)
        self.db.commit()
        item = create_item(self.db, creator='root', title='Wake', assignee_kind='agent', assignee_id=str(agent.id))
        self.db.commit()
        version = signal.version()
        self.db.add(WorkItemRun(work_item_id=item.id, run_id='rollback-wake', agent_id=agent.id, status='queued'))
        self.db.flush()
        self.assertEqual(signal.version(), version)
        self.db.rollback()
        self.assertEqual(signal.version(), version)
        self.db.add(WorkItemRun(work_item_id=item.id, run_id='commit-wake', agent_id=agent.id, status='queued'))
        self.db.commit()
        self.assertGreater(signal.version(), version)
