import unittest
from unittest.mock import patch
from models.collab import WorkItem
from models.task_group_binding import TaskGroupBinding
from tests.test_group_action_tools import GroupActionTests

class TaskGroupMemberTests(GroupActionTests):
    def test_explicit_members_share_only_task_and_parse_chinese_adjacent_identifier(self):
        self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'})
        bob=self.client('bob')
        self.assertEqual(bob.get('/api/tasks/'+str(self.task['id'])).status_code,404)
        run_id=self.send(self.task['identifier'].lower()+'这个任务交给研发交付小队执行 任务成员就是这个群里的成员')
        from services.group_action_tools import execute_for_run, catalog_for_run
        result=execute_for_run(self.Session,run_id,'get_task',{'task_id':self.task['id']})
        self.assertEqual(result['task']['id'],self.task['id'])
        self.assertEqual(bob.get('/api/tasks/'+str(self.task['id'])).status_code,200)
        with self.Session() as db:
            self.assertIn('start_task',{r['name'] for r in catalog_for_run(db,run_id)})
        self.db.expire_all()
        binding=self.db.get(TaskGroupBinding,self.task['id'])
        self.assertEqual({r['user_id'] for r in binding.members_json if r['member_kind']=='user'}, {'alice','bob'})
        member=self.alice.get(self.base+'/members').json()
        bid=next(r['id'] for r in member if r['user_id']=='bob')
        self.alice.delete(self.base+'/members/'+str(bid))
        self.assertEqual(bob.get('/api/tasks/'+str(self.task['id'])).status_code,404)

    def test_reference_alone_does_not_share(self):
        self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'})
        self.send(self.task['identifier'].lower()+'这个任务目标怎么样')
        self.send(self.task['identifier'].lower()+'任务成员就是这个群里的成员是否合理')
        self.db.expire_all()
        self.assertIsNone(self.db.get(TaskGroupBinding,self.task['id']))

    def test_exact_group_instruction_resolves_team_and_queues_execution(self):
        from models.teams import Team, TeamMember, TeamAgentMember
        from services.group_action_tools import execute_for_run
        self.db.add(Team(id=90,slug='delivery',name='研发交付团队',owner_user_id='alice',
            status='active',leader_agent_id=15))
        self.db.flush()
        self.db.add(TeamMember(team_id=90,user_id='alice',role='owner'))
        self.db.add(TeamAgentMember(team_id=90,agent_id=15,role='leader'))
        self.db.commit()
        from models.agent import Agent
        self.db.add(Agent(id=16, owner_id='alice', name='群专属成员', runtime='hermes',
            model_provider='cli',model_name='test',api_key_encrypted='',status='active'))
        self.db.commit()
        self.alice.post(self.base+'/members',json={'member_kind':'agent','agent_id':16})
        self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'})
        run_id=self.send(self.task['identifier'].lower()+'这个任务交给研发交付小队执行 任务成员就是这个群里的成员')
        teams=execute_for_run(self.Session,run_id,'list_teams',{})
        self.assertEqual([r['id'] for r in teams['teams']],[90])
        result=execute_for_run(self.Session,run_id,'start_task',{'task_id':self.task['id'],
            'assignee_kind':'team','assignee_id':'90'})
        self.assertNotIn('error',result,result)
        self.assertTrue(result.get('run'),result)
        self.db.expire_all()
        task=self.db.get(WorkItem,self.task['id'])
        self.assertEqual((task.assignee_kind,task.assignee_id),('team','90'))
        self.assertEqual(self.db.query(TeamAgentMember).filter_by(team_id=90).count(),1)
        from services.task_group_bindings import participant_agent_ids
        self.assertEqual(set(participant_agent_ids(self.db,task)),{15,16})
        from services.team_agent_actions import visible_context
        leader_task=self.db.get(WorkItem,result['run']['work_item_id'])
        context=visible_context(self.db,leader_task,self.db.get(Agent,15),caller_id='alice')
        self.assertIn('群专属成员',context)
