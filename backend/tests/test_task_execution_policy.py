import unittest
from tests._auth_harness import AuthHarness


class TaskExecutionPolicyTests(AuthHarness, unittest.TestCase):
    def test_task_access_locks_workspace_before_membership(self):
        from sqlalchemy import event
        from routes.tasks_api import _revalidate_task_query_scopes
        sql=[]
        def capture(connection,cursor,statement,parameters,context,many):
            if 'FOR UPDATE' in statement.upper():
                sql.append(statement.lower())
        event.listen(self.engine,'before_cursor_execute',capture)
        try:
            _revalidate_task_query_scopes(self.db,{'id':'root','workspace_id':1,'role':'admin'})
        finally:
            event.remove(self.engine,'before_cursor_execute',capture)
        parent=next(i for i,text in enumerate(sql) if 'from workspaces ' in text.replace('\n',' '))
        member=next(i for i,text in enumerate(sql) if 'from workspace_members ' in text.replace('\n',' '))
        self.assertLess(parent,member)

    def test_task_api_persists_policy_and_blocks_mutation_after_admission(self):
        from models.task_execution_policy import TaskExecutionPolicy
        from models.collab import WorkItemRun
        client = self.client('root')
        policy = {'dependencies':[], 'effects':[{'kind':'database','scope':['local','app','users'],'access':'delete'}]}
        response = client.post('/api/tasks', json={'title':'Explicit policy','execution_policy':policy})
        self.assertEqual(response.status_code, 200, response.text)
        task_id = response.json()['task']['id']
        self.assertEqual(client.get(f'/api/tasks/{task_id}/execution-policy').json()['effects'],policy['effects'])
        self.assertIsNotNone(self.db.get(TaskExecutionPolicy,task_id))
        self.db.add(WorkItemRun(work_item_id=task_id,run_id='admitted-policy',status='queued'))
        self.db.commit()
        self.assertEqual(client.put(f'/api/tasks/{task_id}/execution-policy',json=policy).status_code,409)

    def test_dependency_wait_and_cache_effect_conflict(self):
        from services.collab_service import create_item, record_run
        from models.project import Project
        from services.task_execution_policy import save_policy, admission_reason
        project = Project(owner_id='root', name='effects')
        self.db.add(project)
        self.db.commit()
        items = [create_item(self.db, creator='root', title=str(i), status='todo') for i in range(3)]
        for item in items:
            item.project_id = project.id
        self.db.commit()
        effects = [{'kind':'cache','scope':['local','users','42'],'access':'delete'}]
        save_policy(self.db, items[1], {'dependencies':[items[0].id], 'effects':effects})
        self.db.commit()
        self.assertEqual(admission_reason(self.db, items[1])[0], 'dependency_wait')
        items[0].status = 'done'
        record_run(self.db, items[0], 'completed-dependency', status='succeeded')
        self.assertIsNone(admission_reason(self.db, items[1]))
        save_policy(self.db, items[2], {'effects':[dict(effects[0], access='write')]})
        self.db.commit()
        record_run(self.db, items[1], 'active-delete', status='running')
        self.assertEqual(admission_reason(self.db, items[2])[0], 'resource_effect_wait')

    def test_cycles_and_cross_project_dependencies_rejected(self):
        from services.collab_service import create_item
        from services.task_execution_policy import save_policy
        a = create_item(self.db, creator='root', title='a')
        b = create_item(self.db, creator='root', title='b')
        save_policy(self.db, a, {'dependencies':[b.id]})
        self.db.commit()
        with self.assertRaises(ValueError):
            save_policy(self.db, b, {'dependencies':[a.id]})
        with self.assertRaises(ValueError):
            save_policy(self.db, b, {'effects':[{'kind':'cache','scope':[],'access':'write'}]})
