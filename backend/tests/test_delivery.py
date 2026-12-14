import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from models.agent import Agent
from models.collab import WorkItem, WorkItemRun
from models.project import Project
from models.delivery import DeliveryDecision, DeliveryPolicy
from services.delivery import parse_report, decide, guidance
from services.collab_service import finalize_run_and_task_review, record_run
from tests._auth_harness import AuthHarness
from time_utils import utcnow


def result(**fields):
    return 'AF_RESULT ' + json.dumps(dict(dict(state='partial', reason='timeout', next='verify',
                                               evidence='log', skill_id=5, lesson='check trace'), **fields))


class DeliveryTests(AuthHarness, unittest.TestCase):
    users = [('root','admin'), ('alice','member')]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        with open(self.users_file, encoding='utf-8') as f:
            users = json.load(f)
        users['users'][1]['custom_permissions'] = ['project:read','project:write']
        with open(self.users_file,'w',encoding='utf-8') as f:
            json.dump(users,f)
        db = self.db
        a = Agent(owner_id='alice', name='test', description='', runtime='custom',
                  model_provider='openai', model_name='gpt-test', api_key_encrypted='',
                  model_config_json={}, status='running', visibility='private', system_prompt='')
        project = Project(owner_id='alice', name='demo', requirement_raw='')
        db.add_all([a, project])
        db.flush()
        self.item = WorkItem(title='demo', project_id=project.id, creator_id='alice',
                             status='in_progress', triage_state='triaged', assignee_kind='agent',
                             assignee_id=str(a.id))
        db.add(self.item)
        db.flush()
        self.policy = DeliveryPolicy(project_id=project.id, workspace_id=self.item.workspace_id,
                                     owner='alice', enabled=True)
        db.add(self.policy)
        self.run = record_run(db, self.item, 'test-delivery', status='running', agent_id=a.id,
                              originator_id='alice')

    def finish(self, run, summary):
        run.summary = summary
        run.status = 'succeeded'
        run.finished_at = utcnow()
        with patch('services.executor_queue._caller_and_task', return_value=({'id':'alice'},'')):
            finalize_run_and_task_review(self.db, run, self.item, run.agent_id)
        return self.db.get(DeliveryDecision, run.id)

    def test_chain_stops_and_lesson_scoped(self):
        skill = SimpleNamespace(id=5,name='build', description='', content_md='v1',files_json=[])
        with patch('services.delivery.mounted_skills', return_value=[skill]):
            row = self.finish(self.run, result())
            self.assertEqual(row.action, 'continue')
            self.assertEqual(row.lesson, 'pending')
            child = self.db.query(WorkItemRun).filter_by(work_item_id=self.item.id, status='queued').one()
            self.assertIn('timeout', guidance(self.db,self.item,child))
            row.lesson = 'published'
            self.db.commit()
            self.assertIn('项目 Skill 补充', guidance(self.db,self.item,child))
            skill.content_md = 'v2'
            self.assertNotIn('项目 Skill 补充', guidance(self.db,self.item,child))
            self.assertEqual(self.finish(child, result()).action, 'stalled')
            self.assertEqual(self.item.status,'blocked')

    def test_no_attribution_to_agent_for_platform_text(self):
        from services.delivery_incidents import CHECKS
        skill = SimpleNamespace(id=5,name='阶段总控',description='',content_md='v1',files_json=[])
        with patch('services.delivery.mounted_skills',return_value=[skill]):
            row = self.finish(self.run,result(state='blocked',lesson=CHECKS['blocked'][2]))
            self.assertEqual(row.lesson,'none')
            self.assertEqual(row.report['lesson'],'')

    def test_ready_never_approves(self):
        row = self.finish(self.run, result(state='ready'))
        self.assertEqual(row.action, 'review')
        self.assertEqual(row.lesson, 'none')
        self.assertEqual(self.item.status, 'in_review')

    def test_orphaned_failure_notifies_once_without_dispatch(self):
        from services.delivery_health import reconcile_failures
        from models.collab import InboxItem
        self.run.status='failed'
        self.run.finished_at=utcnow()
        self.run.summary='远程执行器租约过期'
        self.db.commit()
        reconcile_failures(self.db)
        reconcile_failures(self.db)
        self.assertEqual(self.item.status,'blocked')
        self.assertEqual(self.db.query(InboxItem).filter_by(work_item_id=self.item.id,event_type='human_wait').count(),1)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=self.item.id).count(),1)

    def test_failure_scan_respects_successor(self):
        from services.delivery_health import reconcile_failures
        self.run.status='failed'
        self.run.finished_at=utcnow()
        record_run(self.db,self.item,'newer-run',agent_id=self.run.agent_id,originator_id='alice')
        reconcile_failures(self.db)
        self.assertEqual(self.item.status,'in_progress')
        self.assertIsNone(self.db.get(DeliveryDecision,self.run.id))

    def test_lead_gate_recovery_does_not_refer_lead_to_itself(self):
        project=self.db.get(Project,self.item.project_id)
        project.lead_kind,project.lead_id='agent',str(self.run.agent_id)
        row=self.finish(self.run,result(reason='缺少设计材料',gap='缺少界面设计稿'))
        self.assertEqual(row.action,'continue')
        plan=row.report['recovery']
        self.assertNotIn('lead',plan)
        self.assertIn('实际发起协作',plan['strategy'])
        child=self.db.query(WorkItemRun).filter_by(work_item_id=self.item.id,status='queued').one()
        text=guidance(self.db,self.item,child)
        self.assertIn('独立评审回执',text)
        self.assertNotIn('交由项目负责人组织',text)

    def test_lead_discovery_checkpoint_is_bounded_and_does_not_dispatch(self):
        from services.delivery_coordination import lead_checkpoint
        from models.execution_event import ExecutionEvent
        project = self.db.get(Project,self.item.project_id)
        project.lead_kind,project.lead_id='agent',str(self.run.agent_id)
        def check(calls=2,remaining=3,create=True):
            return lead_checkpoint(self.db,self.item,self.run,'get_task',calls,remaining,create)
        self.assertIsNone(check())
        for i,name in enumerate(('list_tasks','get_project'),1):
            self.db.add(ExecutionEvent(run_id=self.run.run_id,sequence=i,event_type='tool_result',
                payload_json=json.dumps({'name':name,'is_error':False})))
        self.db.flush()
        self.assertIn('create_task',check()['guidance'])
        self.assertNotIn('create_task',check(create=False)['guidance'])
        self.assertIsNone(check(calls=3))
        self.assertIsNone(check(remaining=0))
        project.lead_id = 'other'
        self.assertIsNone(check())
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=self.item.id).count(),1)

    def test_budget_pause_keeps_missing_material_but_not_private_text(self):
        from services.delivery_health import signal_pause
        from services.delivery_recovery import category,missing_materials
        self.assertFalse(missing_materials('无需设计材料。若缺少任务块则另行报告。'))
        self.assertEqual(category({'reason':'权限不足，未找到设计工件'}),'access_gap')
        self.assertEqual(category({'reason':'预算收尾','gap':'缺少设计工件'}),'gate_gap')
        self.run.cancel_reason='budget_checkpoint'
        self.run.summary='本项目没有找到设计工件；private-text。收到本轮平台收尾指令。'
        signal_pause(self.db,self.item,self.run,'预算续跑未报告新进展')
        self.db.flush()
        row=self.db.get(DeliveryDecision,self.run.id)
        self.assertEqual(row.action,'stalled')
        self.assertIn('设计材料',row.report['gap'])
        self.assertNotIn('private-text',str(row.report))

    def test_runtime_independent_progress_and_stalled_checkpoint(self):
        from services.delivery_health import milestone,workspace_change,checkpoint_reason,signal_pause
        from services.executor_queue import _safe_event_data
        from models.collab import InboxItem
        digest='b'*64
        self.assertIsNone(milestone({'progress_fingerprint':digest}))
        for kind in ('verification','receipt','artifact'):
            data = _safe_event_data('usage',dict(progress_fingerprint=digest,progress_kind=kind))
            self.assertEqual(milestone(data),digest)
        self.assertIsNone(workspace_change('workspace_diff',{'text':' '}))
        self.assertIsNone(workspace_change('workspace_checkpoint',{'commit':'same','base_commit':'same'}))
        self.run.status='cancelled'
        self.run.cancel_reason='budget_checkpoint'
        self.db.commit()
        child=record_run(self.db,self.item,f'budget-{self.run.id}-'+'a'*32,agent_id=self.run.agent_id,
                         originator_id='alice')
        client=self.client('alice')
        live=client.get(f'/api/projects/{self.item.project_id}/delivery').json()['live']
        self.assertEqual(live[0]['run'],child.id)
        self.assertFalse(checkpoint_reason(self.db,self.item,child,42,SimpleNamespace(progress_fingerprints=[digest])))
        from models.execution_event import ExecutionEvent
        from time_utils import utcnow
        for run in (self.run,child):
            self.db.add(ExecutionEvent(run_id=run.run_id,sequence=1,event_type='tool_call',
                payload_json=json.dumps({'name':'list_tasks','arguments':'private-input'}),created_at=utcnow()))
        self.db.flush()
        reason=checkpoint_reason(self.db,self.item,child,42,None)
        self.assertIn('未报告',reason)
        self.assertIn('list_tasks × 2', reason)
        self.assertNotIn('private-input', reason)
        signal_pause(self.db,self.item,child,reason)
        self.db.commit()
        self.assertTrue(self.db.query(InboxItem).filter_by(work_item_id=self.item.id,event_type='human_wait').first())

    def test_permission_approval_resumes_only_once(self):
        from services.delivery import resume_review
        row = self.finish(self.run,result(state='blocked',reason='权限不足',access={'operation':'核对访问','resource':'测试服务'}))
        path = f"/api/approvals/{row.report['approval_id']}/respond"
        client = self.client('alice')
        self.assertEqual(self.client('root').post(path,json={'status':'approved'}).status_code,404)
        self.assertEqual(client.post(path,json={'status':'approved'}).status_code,422)
        data = {'status':'approved','confirm_run':row.run_id}
        with patch('services.executor_queue._caller_and_task',return_value=({'id':'alice'},'')):
            response = client.post(path,json=data)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(client.post(path,json=data).status_code,400)
        self.db.expire_all()
        child = self.db.query(WorkItemRun).filter_by(status='queued',work_item_id=self.item.id).one()
        self.assertTrue(resume_review(self.db,self.item,child))
        self.assertIn('只读核实',guidance(self.db,self.item,child))

    def test_permission_rejected_or_stale(self):
        row = self.finish(self.run,result(state='blocked',reason='权限不足'))
        path = f"/api/approvals/{row.report['approval_id']}/respond"
        self.item.title = 'changed'
        self.db.commit()
        client = self.client('alice')
        self.assertEqual(client.post(path,json={'status':'approved','confirm_run':row.run_id}).status_code,409)
        self.assertEqual(client.post(path,json={'status':'rejected'}).status_code,200)
        self.assertFalse(self.db.query(WorkItemRun).filter_by(status='queued',work_item_id=self.item.id).first())

    def test_dependency_approval_preserves_gates(self):
        from models.task_execution_policy import TaskExecutionPolicy
        from services.task_execution_policy import admission_reason
        db = self.db
        deps = [WorkItem(title=name,creator_id='alice',project_id=self.item.project_id,
                         workspace_id=self.item.workspace_id,status='todo') for name in ('first','new')]
        db.add_all(deps)
        db.flush()
        effects = [dict(kind='file',scope=['notes'],access='read')]
        db.add(TaskExecutionPolicy(work_item_id=self.item.id,dependencies_json=[deps[0].id],effects_json=effects))
        cycle = TaskExecutionPolicy(work_item_id=deps[1].id,dependencies_json=[self.item.id])
        db.add(cycle)
        row = self.finish(self.run,result(state='blocked',reason='等待前置任务',dependencies=[deps[1].id]))
        path = f"/api/approvals/{row.report['approval_id']}/respond"
        body = dict(status='approved',confirm_run=row.run_id)
        client = self.client('alice')
        with patch('services.executor_queue._caller_and_task',return_value=({'id':'alice'},'')):
            response = client.post(path,json=body)
            self.assertEqual(response.status_code,409,response.text)
            db.delete(cycle)
            db.commit()
            response = client.post(path,json=body)
            self.assertEqual(response.status_code,200,response.text)
        db.expire_all()
        policy = db.get(TaskExecutionPolicy,self.item.id)
        self.assertEqual(policy.dependencies_json,[d.id for d in deps])
        self.assertEqual(policy.effects_json,effects)
        self.assertEqual(admission_reason(db,self.item)[0],'dependency_wait')

    def test_single_project_memory_approval(self):
        from models.rsi import Memory
        mem = Memory(owner_id='alice',workspace_id=self.item.workspace_id,project_id=self.item.project_id,
                     status='promoted',life_status='active',content='仅供本次读取')
        self.db.add(mem)
        self.db.flush()
        row = self.finish(self.run,result(state='blocked',reason='权限不足',access={'memory_id':mem.id}))
        path = f"/api/approvals/{row.report['approval_id']}/respond"
        with patch('services.executor_queue._caller_and_task',return_value=({'id':'alice'},'')):
            response = self.client('alice').post(path,json={'status':'approved','confirm_run':row.run_id})
            self.assertEqual(response.status_code,200,response.text)
        self.db.expire_all()
        child = self.db.query(WorkItemRun).filter_by(status='queued',work_item_id=self.item.id).one()
        self.assertIn('仅供本次读取',guidance(self.db,self.item,child))
        mem.life_status='withdrawn'
        self.assertNotIn('仅供本次读取',guidance(self.db,self.item,child))

    def test_project_graph_and_expert_round(self):
        from services.delivery_coordination import rank_queue
        from services.delivery_recovery import consult_once
        from models.task_execution_policy import TaskExecutionPolicy
        db = self.db
        agents = [Agent(owner_id='alice',name=name,description='',runtime='custom',
                  model_provider='openai',model_name='gpt-test',api_key_encrypted='',
                  model_config_json={},status='running',visibility='private',system_prompt='')
                  for name in ('lead','ui','qa')]
        db.add_all(agents)
        db.flush()
        project = db.get(Project,self.item.project_id)
        project.lead_kind,project.lead_id = 'agent',str(agents[0].id)
        self.policy.auto_learn = True
        other = WorkItem(title='next',creator_id='alice',project_id=project.id,
                         workspace_id=self.item.workspace_id,status='todo')
        db.add(other)
        db.flush()
        db.add(TaskExecutionPolicy(work_item_id=other.id,dependencies_json=[self.item.id]))
        db.commit()
        path = f'/api/projects/{project.id}/delivery'
        client = self.client('alice')
        self.assertEqual(client.put(path,json={'experts':[999999],'prioritize':True}).status_code,403)
        ids = [a.id for a in agents[1:]]
        self.assertEqual(client.put(path,json={'experts':ids,'prioritize':True}).status_code,200)
        self.assertEqual(client.get(path).json()['coordination']['experts'],ids)
        second = SimpleNamespace(project_id_snapshot=project.id,originator_id='alice',work_item_id=other.id)
        self.assertEqual(rank_queue(db,[second,self.run]),[self.run,second])
        row = self.finish(self.run,result(reason='缺少设计材料'))
        db.commit()
        with patch('services.delivery_recovery._consult',return_value='先核对设计原件再组织评审') as call, \
             patch('services.executor_queue._caller_and_task',return_value=({'id':'alice'},'')):
            consult_once(self.Session)
            self.assertEqual(call.call_count,3)
            self.assertEqual(len(call.call_args.args[3]['expert_advice']),2)
        db.refresh(row)
        self.assertEqual([o['agent'] for o in row.report['recovery']['opinions']],ids)

    def test_consult_once_then_escalate_rephrased_gate(self):
        from services.delivery_recovery import waiting, consult_once
        from models.collab import InboxItem
        from sqlalchemy.orm import sessionmaker
        db = self.db
        lead = Agent(owner_id='alice', name='lead', description='', runtime='custom',
                     model_provider='openai',model_name='gpt-test',api_key_encrypted='',
                     model_config_json={},status='running',visibility='private',system_prompt='')
        db.add(lead)
        db.flush()
        project = db.get(Project,self.item.project_id)
        project.lead_kind,project.lead_id = 'agent',str(lead.id)
        self.policy.auto_learn = True
        row = self.finish(self.run,result(reason='缺少 TASK.md 的正式任务块', evidence='截图一'))
        child = db.query(WorkItemRun).filter_by(run_id=f'recovery-{row.run_id}').one()
        self.assertTrue(waiting(db,self.item,child.run_id))
        factory = sessionmaker(bind=db.get_bind())
        db.commit()
        with patch('services.delivery_recovery._consult',return_value='先由负责人查验已有设计材料，再组织评审') as call, \
             patch('services.executor_queue._caller_and_task',return_value=({'id':'alice'},'')):
            consult_once(factory)
            consult_once(factory)
            self.assertEqual(call.call_count,1)
        db.expire_all()
        self.assertFalse(waiting(db,self.item,child.run_id))
        self.assertIn('先由负责人查验',guidance(db,self.item,child))
        stop = self.finish(child,result(reason='正式任务块、auto字段与评审记录仍缺失',next='找总控',evidence='重新构建'))
        self.assertEqual(stop.action,'stalled')
        self.assertEqual(self.item.status,'blocked')
        self.assertTrue(db.query(InboxItem).filter_by(work_item_id=self.item.id,
            user_id='alice',event_type='human_wait',action_required=1).first())
        self.assertEqual(db.query(WorkItemRun).filter_by(work_item_id=self.item.id).count(),2)

    def test_hard_stop_and_distinct_verification_gaps(self):
        for reason in ('写入结果未知','权限不足','等待依赖任务','未绑定项目'):
            self.assertEqual(decide(parse_report(result(reason=reason)),[]),'blocked')
        old = SimpleNamespace(report=parse_report(result(reason='未实测通知',gap='通知送达')))
        self.assertEqual(decide(parse_report(result(reason='缺少实测证据',gap='通知送达')), [old]),'stalled')
        self.assertEqual(decide(parse_report(result(reason='未验证改期',gap='改期')), [old]),'continue')

    def test_queued_consult_expires_and_advice_is_not_a_lesson(self):
        import datetime
        from services.task_execution_policy import admission_reason
        from services.delivery_recovery import consult_once
        row = self.finish(self.run,result(reason='缺少 TASK.md 评审材料',skill_id=0))
        child = self.db.query(WorkItemRun).filter_by(run_id=f'recovery-{row.run_id}').one()
        self.assertNotIn('lead',row.report['recovery'])
        row.report = {**row.report,'recovery':{**row.report['recovery'],'lead':9999,'status':'started'}}
        self.db.commit()
        self.assertEqual(admission_reason(self.db,self.item,child.run_id)[0],'consult_wait')
        row.created_at = utcnow()-datetime.timedelta(minutes=3)
        self.db.commit()
        self.assertIsNone(admission_reason(self.db,self.item,child.run_id))
        with patch('services.delivery_recovery._consult') as call:
            consult_once(self.Session)
            call.assert_not_called()
        self.assertNotEqual(row.lesson,'published')
        view = self.client('alice').get(f'/api/projects/{self.item.project_id}/delivery').json()
        self.assertEqual(view['records'][0]['report']['recovery']['status'],'fallback')

    def test_model_error_falls_back_without_retry_or_publishing(self):
        from services.delivery_recovery import consult_once, waiting
        db = self.db
        lead = Agent(owner_id='alice',name='test lead',description='',runtime='custom',
                     model_provider='openai',model_name='gpt-test',api_key_encrypted='',
                     model_config_json={},status='running',visibility='private',system_prompt='')
        db.add(lead)
        db.flush()
        project = db.get(Project,self.item.project_id)
        project.lead_kind,project.lead_id = 'agent',str(lead.id)
        self.policy.auto_learn = True
        row = self.finish(self.run,result(reason='通知未实测',evidence='do-not-transmit'))
        child = db.query(WorkItemRun).filter_by(run_id=f'recovery-{row.run_id}').one()
        db.commit()
        provider = SimpleNamespace(chat=lambda *a,**kw: (_ for _ in ()).throw(TimeoutError()))
        with patch('services.executor_queue._caller_and_task',return_value=({'id':'alice'},'')), \
             patch('services.llm_providers.get_provider',return_value=provider), \
             patch('services.observability.observe_call',side_effect=lambda factory,**kw:kw['call']()) as call:
            consult_once(self.Session)
            consult_once(self.Session)
            self.assertEqual(call.call_count,1)
            self.assertEqual(call.call_args.kwargs['context'].agent_id,lead.id)
        db.expire_all()
        self.assertFalse(waiting(db,self.item,child.run_id))
        self.assertEqual(row.report['recovery']['status'],'fallback')
        self.assertIn('保持环境',guidance(db,self.item,child))
        self.assertNotEqual(row.lesson,'published')

    def test_verified_lessons_rank_same_blocker_first(self):
        skill = SimpleNamespace(id=5,name='研发', description='', content_md='v1',files_json=[])
        with patch('services.delivery.mounted_skills',return_value=[skill]):
            row = self.finish(self.run,result(reason='缺少正式任务块',lesson='先查验现有设计和评审记录'))
            row.lesson = 'published'
            child = self.db.query(WorkItemRun).filter_by(run_id=f'recovery-{row.run_id}').one()
            self.db.add(DeliveryDecision(run_id=child.id+100,task_id=self.item.id,owner='alice',
                workspace_id=self.item.workspace_id,project_id=self.item.project_id,agent_id=self.run.agent_id,
                report={'reason':'权限不足','lesson':'核实环境授权'},action='blocked',attempt=1,
                lesson='published',skill_id=5,skill_version=row.skill_version))
            self.db.commit()
            prompt = guidance(self.db,self.item,child)
            self.assertLess(prompt.index('先查验现有设计'),prompt.index('核实环境授权'))

    def test_observed_error_dedup_and_reuse(self):
        from models.delivery import DeliveryIncident
        from services.delivery_incidents import collect, match_skill
        import datetime
        self.policy.auto_learn = True
        self.run.status = 'failed'
        self.run.summary = 'token=private, C:/private'
        self.db.commit()
        skills = [SimpleNamespace(id=i,name=name,description='',content_md='v1',files_json=[])
                  for i,name in enumerate(['阶段总控','波次排期','三轮审查'],1)]
        self.assertEqual(match_skill(skills,'dependency_wait').id,2)
        self.assertEqual(match_skill(skills,'missing_evidence').id,3)
        with patch('services.delivery_incidents.mounted_skills',return_value=skills), \
             patch('services.delivery.mounted_skills',return_value=skills):
            collect(self.db)
            collect(self.db)
            incident = self.db.query(DeliveryIncident).one()
            self.assertEqual((incident.lesson,incident.skill_id),('none',1))
            from services.delivery_incidents import reflect_once
            provider = SimpleNamespace(chat=lambda *a,**kw:(json.dumps(['执行中断后核查实际落盘结果，未验证前不要重复提交。']),{}))
            with patch('services.executor_queue._caller_and_task',return_value=({'id':'alice'},'')), \
                 patch('services.llm_providers.get_provider',return_value=provider), \
                 patch('services.observability.observe_call',side_effect=lambda factory,**kw:kw['call']()) as observe:
                reflect_once(self.Session)
                reflect_once(self.Session)
                self.assertEqual(observe.call_count,1)
            self.db.refresh(incident)
            self.assertEqual(incident.lesson,'pending',incident.reflection)
            incident.lesson = 'published'
            self.db.commit()
            self.run.created_at = utcnow()+datetime.timedelta(seconds=1)
            tip = guidance(self.db,self.item,self.run)
            self.assertIn('执行中断',tip)
            self.assertNotIn('private',tip)
            incident.lesson='withdrawn'
            self.db.commit()
            collect(self.db)
            self.assertNotIn('执行中断',guidance(self.db,self.item,self.run))

    def test_project_control_and_withdrawal(self):
        path = f'/api/projects/{self.item.project_id}/delivery'
        client = self.client('alice')
        self.assertEqual(self.client('root').get(path).status_code,404)
        response = client.put(path,json={'enabled':True,'auto_learn':True})
        self.assertEqual(response.status_code,200,response.text)
        skill = SimpleNamespace(id=5,name='build',description='',content_md='v1',files_json=[])
        with patch('services.delivery.mounted_skills',return_value=[skill]):
            row = self.finish(self.run,result(state='blocked'))
        view = client.get(path).json()
        self.assertTrue(view['auto_learn'])
        self.assertEqual(view['records'][0]['lesson'],'pending')
        self.assertEqual(client.put(path,json={'run_id':row.run_id,'lesson':'withdrawn'}).status_code,200)
        self.assertEqual(client.get(path).json()['records'][0]['lesson'],'withdrawn')

    def test_removed_authority(self):
        self.run.status = 'succeeded'
        self.run.summary = result()
        with patch('services.executor_queue._caller_and_task',return_value=(None,None)):
            finalize_run_and_task_review(self.db,self.run,self.item,self.run.agent_id)
        self.assertEqual(self.item.status,'blocked')
        self.assertEqual(self.db.query(WorkItemRun).filter_by(status='queued').count(),0)

    def test_replacement_requires_matching_dispatch(self):
        from services.orchestration_executor import _require_replacement_receipt, SceneExecutionError
        data = {'single_replacement': {'task_id': 42}}
        for targets in ({}, {41: object()}):
            with self.assertRaises(SceneExecutionError):
                _require_replacement_receipt(data, targets)
        _require_replacement_receipt(data, {42: object()})
        resume = {'resume_existing':{'task_id':42,'run_id':99}}
        with self.assertRaises(SceneExecutionError):
            _require_replacement_receipt(resume,{41:object()})
        _require_replacement_receipt(resume,{42:object()})
        _require_replacement_receipt({}, {})

    def test_invalid(self):
        self.assertEqual(self.finish(self.run, 'ok').action, 'missing_report')
        self.assertEqual(self.item.status, 'blocked')

    def test_explicit_restart_from_supervisor_block_only(self):
        from services.delivery import resume_review
        from models.collab import WorkItemStatusEvent
        self.finish(self.run, 'incomplete')
        child = record_run(self.db,self.item,'task-next',agent_id=self.run.agent_id,originator_id='alice')
        self.assertTrue(resume_review(self.db,self.item,child))
        child.status = 'succeeded'
        self.db.commit()
        child = record_run(self.db,self.item,'task-resumed',agent_id=self.run.agent_id,originator_id='alice')
        self.assertTrue(resume_review(self.db,self.item,child))
        self.db.add(WorkItemStatusEvent(work_item_id=self.item.id,actor_id='alice',
                                       from_status='in_progress',to_status='blocked'))
        self.db.commit()
        self.assertFalse(resume_review(self.db,self.item,child))

    def test_handoff_after_limit(self):
        from services.delivery import resume_review
        row = self.finish(self.run,result(state='blocked'))
        self.item.assignee_id = '999'
        self.db.commit()
        child = record_run(self.db,self.item,'task-changed',agent_id=999,originator_id='alice')
        self.assertFalse(resume_review(self.db,self.item,child))
        row.action = 'limit'
        self.db.commit()
        self.assertTrue(resume_review(self.db,self.item,child))
        self.assertIn('原执行者达到续跑上限',guidance(self.db,self.item,child))

    def test_disabled(self):
        self.policy.enabled = False
        self.assertIsNone(self.finish(self.run, result()))
        self.assertEqual(self.item.status,'in_review')

    def test_scene_brief_follows_only_the_dispatched_run_and_its_continuation(self):
        from models.orchestration import OrchestrationInstance, SceneRun, SceneNodeRun, SceneNodeToolReceipt
        from services.delivery import guidance, scene_brief
        db = self.db
        scene = OrchestrationInstance(owner_id='alice',name='brief',yaml_raw='spec: {}',
                                      agent_ids=[self.run.agent_id],status='running')
        db.add(scene)
        db.flush()
        inputs = {'wait_for_dispatched_tasks':True, 'request':'新版交互', '体验':'四个入口',
                  '验收':'真机截图', 'token':'private-test'}
        sr = SceneRun(scene_id=scene.id, caller_id='alice', status='queued',
                      workspace_id=self.item.workspace_id,project_id=self.item.project_id,
                      scene_yaml_snapshot=scene.yaml_raw,input_json=inputs)
        db.add(sr)
        db.flush()
        node = SceneNodeRun(scene_run_id=sr.id,node_name='lead',agent_id=self.run.agent_id,status='succeeded')
        db.add(node)
        db.flush()
        db.add(SceneNodeToolReceipt(scene_node_run_id=node.id,execution_key='case',
            arguments_sha256='test',tool_name='start_task',status='completed',result_json={'run':{'id':self.run.id}}))
        db.flush()
        self.assertIn('新版交互',guidance(db,self.item,self.run))
        child = SimpleNamespace(id=self.run.id+1,work_item_id=self.item.id,project_id_snapshot=self.item.project_id,
            originator_id='alice',run_id='child',action_scope_id=self.run.run_id)
        brief = scene_brief(db,self.item,child)
        self.assertIn('四个入口',brief)
        self.assertNotIn('private-test',brief)
        child.action_scope_id = None
        self.assertEqual(scene_brief(db,self.item,child),'')
        sr.input_json = dict(inputs,resume_existing={'task_id':self.item.id})
        db.flush()
        self.assertNotIn('新版交互',scene_brief(db,self.item,self.run))
        self.assertIn('真机截图',scene_brief(db,self.item,self.run))
        sr.caller_id = 'root'
        db.flush()
        self.assertEqual(scene_brief(db,self.item,self.run),'')

    def test_old_lead_referral_requires_a_machine_pause_and_a_changed_plan(self):
        from models.collab import WorkItemStatusEvent
        from services.delivery_reassessment import _supervisor_gate_pause
        from services.delivery_recovery import PLANS, LEAD_GATE_STRATEGY, missing_materials
        self.run.status='succeeded'
        self.item.status='blocked'
        self.db.flush()
        now=max(utcnow(),self.item.updated_at)
        reason='设计材料及产品、体验评审回执缺失'
        self.assertIn('评审记录',missing_materials(reason))
        report={'state':'partial','reason':reason,'recovery':{'category':'gate_gap','strategy':PLANS['gate_gap'][1]}}
        decision=SimpleNamespace(created_at=now,report=report)
        event=WorkItemStatusEvent(work_item_id=self.item.id,actor_id='alice',
            from_status='in_progress',to_status='blocked',created_at=now)
        self.db.add(event)
        self.db.flush()
        def eligible():
            return _supervisor_gate_pause(self.db,self.item,self.run,decision)
        self.assertFalse(eligible())
        event=WorkItemStatusEvent(work_item_id=self.item.id,actor_id=f'agent:{self.run.agent_id}',
            from_status='in_progress',to_status='blocked',created_at=now)
        self.db.add(event)
        self.db.flush()
        from services.delivery_recovery import category
        self.assertTrue(eligible(),(self.run.status,self.run.cancel_reason,category(report),
                        self.item.updated_at,decision.created_at,event.to_dict()))
        report['recovery']['strategy']=LEAD_GATE_STRATEGY
        self.assertFalse(eligible())

    def test_changed_strategy_reopens_only_review_and_one_continuation(self):
        self._check_reassessment(False)

    def test_pending_reviews_wait_then_reopen_once_without_upgrade_flag(self):
        self._check_reassessment(True)

    def test_read_only_feedback_does_not_review_the_same_draft_twice(self):
        self.item.description='只读评审 DESIGN.md'
        row=self.finish(self.run,result(reason='需修改',gap='缺少返回规则',evidence='已查阅原稿'))
        self.assertEqual(row.action,'feedback')
        self.assertEqual(self.item.status,'in_review')
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=self.item.id).count(),1)

    def test_material_retry_needs_new_readable_content_and_cannot_repeat(self):
        from services.delivery_receipts import review_status
        from services.delivery import resume_review
        actor = dict(id='alice', workspace_id=self.item.workspace_id,active=True,custom_permissions=['project:write'])
        self.item.title='产品评审'
        self.item.description='只读评审 UI-DESIGN.md'
        self.run.status='cancelled'
        self.run=record_run(self.db,self.item,'task-material',status='running',
                            agent_id=self.run.agent_id,originator_id='alice')
        row=self.finish(self.run,result(state='blocked',reason='尚未读取原文',
            access={'resource':'文档','operation':'只读访问 UI-DESIGN.md'}))
        db=self.db
        def check():
            return review_status(db,self.item,self.run,actor,False)[0]
        with patch('services.delivery_receipts._review_ids',return_value=[self.item.id]), patch(
                'services.executor_queue._caller_and_task',return_value=(actor,'')), patch(
                'services.delivery_receipts._new_material',return_value=False) as readable:
            self.assertEqual(check(),'manual')
            readable.return_value=True
            self.assertEqual(check(),'waiting')
            db.commit()
            db.expire_all()
            self.assertEqual(check(),'waiting')
            retry=db.get(WorkItemRun,row.report['resumed_run'])
            self.assertTrue(resume_review(db,self.item,retry),
                            (retry.created_at,self.item.updated_at,row.created_at,row.action,retry.run_id))
            self.assertEqual(retry.action_scope_id,self.run.run_id)
            self.assertEqual(db.query(WorkItemRun).filter_by(work_item_id=self.item.id,status='queued').count(),1)

    def _check_reassessment(self, receipts):
        import datetime
        from models.orchestration import OrchestrationInstance, SceneRun, SceneNodeRun, SceneNodeToolReceipt
        from services.delivery_reassessment import reassess, scan_upgrades
        from services.delivery import review_targets
        from services.orchestration_executor import _dispatched_tasks_pending
        db=self.db
        project=db.get(Project,self.item.project_id)
        project.lead_kind,project.lead_id='agent',str(self.run.agent_id)
        self.item.status='blocked'
        self.run.status='cancelled'
        self.run.cancel_reason='budget_checkpoint'
        self.run.summary='未找到设计工件'
        now=utcnow()
        self.run.finished_at=now+datetime.timedelta(seconds=1)
        graph='spec: {agents: [lead, qa], routes: [{from: lead, to: qa}], outputs: [qa]}'
        definition=OrchestrationInstance(name='recover',owner_id='alice',visibility='private',
            yaml_raw=graph,agent_ids=[self.run.agent_id],status='running')
        db.add(definition)
        db.flush()
        scene=SceneRun(scene_id=definition.id,caller_id='alice',workspace_id=self.item.workspace_id,
            project_id=project.id,status='failed',scene_yaml_snapshot=graph,
            error='交付复核未通过', started_at=now-datetime.timedelta(minutes=1),
            finished_at=now+datetime.timedelta(seconds=5),input_json={'wait_for_dispatched_tasks':True},
            node_outputs_json={'lead':'sent','qa':'AF_BLOCKED'})
        db.add(scene)
        db.flush()
        lead=SceneNodeRun(scene_run_id=scene.id,agent_id=self.run.agent_id,node_name='lead',status='succeeded')
        qa=SceneNodeRun(scene_run_id=scene.id,agent_id=self.run.agent_id+1,node_name='qa',
            status='succeeded',output_text='AF_BLOCKED')
        db.add_all([lead,qa])
        db.flush()
        db.add(SceneNodeToolReceipt(scene_node_run_id=lead.id,execution_key='r',arguments_sha256='r',
            tool_name='create_task',status='completed',result_json={'run':{'id':self.run.id}}))
        row=DeliveryDecision(run_id=self.run.id,task_id=self.item.id,project_id=project.id,
            workspace_id=self.item.workspace_id,owner='alice',agent_id=self.run.agent_id,action='stalled',
            report={'pause_code':'no_progress','gate_revision':0},attempt=1)
        db.add(row)
        db.commit()
        args=(db,scene.id,self.item.id,self.run.id)
        self.assertEqual(reassess(*args),'scene_not_eligible')
        if receipts:
            from models.collab import WorkItemStatusEvent
            from services.delivery_receipts import scan_receipts
            scene.started_at=now+datetime.timedelta(seconds=2)
            self.run.status, self.run.cancel_reason = 'succeeded', None
            row.report={'state':'partial','gap':'新版 UI 设计评审回执缺失','reason':'等待评审结果'}
            db.flush()
            db.add(WorkItemStatusEvent(work_item_id=self.item.id,actor_id=f'agent:{self.run.agent_id}',
                   from_status='in_progress',to_status='blocked',created_at=row.created_at))
            db.commit()
            caller={'id':'alice','active':True,'custom_permissions':['project:write']}
            with patch('services.executor_queue._caller_and_task',return_value=(caller,'')), patch(
                    'services.delivery_receipts.review_status',return_value=('waiting','等待评审')) as state:
                self.policy.enabled=False
                db.commit()
                scan_receipts(db)
                state.assert_not_called()
                self.policy.enabled=True
                db.commit()
                scan_receipts(db)
                self.assertEqual(row.report['coordination'],'等待评审')
                self.assertEqual(scene.status,'failed')
                state.return_value=('feedback','#9 需修改')
                scan_receipts(db)
                scan_receipts(db)
            self.assertEqual(row.action,'rework')
            self.assertEqual(scene.status,'queued')
            self.assertEqual(scene.pending_node,'qa')
            self.assertEqual(db.query(WorkItemRun).filter_by(work_item_id=self.item.id).count(),2)
            self.assertIn('#9 需修改',db.get(WorkItemRun,row.report['resumed_run']).summary)
            return
        scene.input_json={**scene.input_json,'reassess_on_upgrade':True}
        db.commit()
        self.assertEqual(reassess(*args[:-1],self.run.id+1),'dispatch_changed')
        with patch('services.executor_queue._caller_and_task',return_value=({'id':'alice','active':False},'')):
            self.assertEqual(reassess(*args,preview=True),'access_changed')
        with patch('services.executor_queue._caller_and_task',return_value=({'id':'alice','active':True,'custom_permissions':['project:write']},'')):
            self.assertEqual(reassess(*args,preview=True),'eligible')
            scan_upgrades(db)
            scan_upgrades(db)
        db.expire_all()
        self.assertEqual(scene.status,'queued')
        self.assertEqual(scene.node_outputs_json,{'lead':'sent'})
        self.assertEqual(scene.pending_node,'qa')
        self.assertTrue(_dispatched_tasks_pending(db,scene,['lead']))
        child=review_targets(db,scene,['lead'])[self.item.id]
        self.assertEqual(child.id,row.report['resumed_run'])
        self.assertEqual(child.action_scope_id,self.run.run_id)
        self.assertEqual(db.query(WorkItemRun).filter_by(work_item_id=self.item.id).count(),2)

    def test_reviewer_rejects_then_rechecks_new_run(self):
        from models.message import Message
        from services.local_project_runtime import ANDROID_UI_REVIEW
        self.db.get(Project, self.item.project_id).requirement_raw = '中文Android应用'
        from models.orchestration import OrchestrationInstance, SceneRun, SceneNodeRun, SceneNodeToolReceipt
        from services.orchestration_executor import execute_queued_scene_run, pending_scene_run_ids
        db = self.db
        self.policy.auto_learn = True
        mounted = patch('services.delivery.mounted_skills',return_value=[
            SimpleNamespace(id=5,name='build',description='',content_md='v1',files_json=[])])
        mounted.start()
        self.addCleanup(mounted.stop)
        row = self.finish(self.run, result(state='ready'))
        qa = Agent(owner_id='alice', name='qa', description='', runtime='custom',
                   model_provider='openai', model_name='gpt-test', api_key_encrypted='',
                   model_config_json={}, status='running', visibility='private', system_prompt='')
        db.add(qa)
        db.flush()
        graph = f"""spec:
  agents:
    - name: lead
      spec: {{agent_id: {self.run.agent_id}}}
    - name: qa
      spec: {{agent_id: {qa.id}}}
  entrypoints: [lead]
  outputs: [qa]
  routes: [{{from: lead, to: qa, type: sequential}}]
"""
        scene = OrchestrationInstance(owner_id='alice',name='demo',yaml_raw=graph,
                                      agent_ids=[self.run.agent_id,qa.id],status='running')
        db.add(scene)
        db.flush()
        sr = SceneRun(scene_id=scene.id, caller_id='alice', status='queued',
                      project_id=self.item.project_id, scene_yaml_snapshot=graph,
                      input_json={'wait_for_dispatched_tasks':True},node_outputs_json={'lead':'sent'})
        db.add(sr)
        db.flush()
        node = SceneNodeRun(scene_run_id=sr.id,node_name='lead',agent_id=self.run.agent_id,
                            status='succeeded',output_text='sent')
        db.add(node)
        db.flush()
        db.add(SceneNodeToolReceipt(scene_node_run_id=node.id,execution_key='test',
            arguments_sha256='test',tool_name='start_task',status='completed',result_json={'run':{'id':self.run.id}}))
        db.commit()
        from services.agent_chat_tools import _check_delivery_delegation, ToolDenied
        from services.execution_control import execution_scope
        import threading
        original = sr.input_json
        with execution_scope(threading.Event(), task_run_id=self.run.run_id):
            with self.assertRaisesRegex(ToolDenied, 'project_id'):
                _check_delivery_delegation(db, 'create_task', {})
            args = {'project_id': self.item.project_id}
            _check_delivery_delegation(db, 'create_task', args)
            sr.input_json = {**original, 'single_replacement': {'task_id': self.item.id}}
            db.flush()
            for action in ('assign_task', 'start_task', 'create_task', 'create_subtask_from_comment'):
                with self.assertRaisesRegex(ToolDenied, '替补'):
                    _check_delivery_delegation(db, action, args)
            _check_delivery_delegation(db, 'get_task', {})
            sr.input_json = original
            db.commit()
        call = json.dumps({'tool_call':{'name':'get_task','arguments':{'task_id':self.item.id}}})
        from services.orchestration_executor import recover_dispatch_handoffs, _DISPATCH_LIMIT
        import datetime
        scene.visibility = 'private'
        sr.status = 'failed'
        sr.error = node.error = _DISPATCH_LIMIT
        sr.started_at = self.run.created_at - datetime.timedelta(seconds=5)
        sr.finished_at = utcnow()
        sr.node_outputs_json = {}
        sr.pending_node = 'lead'
        node.status = 'failed'
        sr.pending_agent_message_id = node.agent_message_id = 901
        sr.cancel_requested_at = utcnow()
        db.commit()
        recover_dispatch_handoffs(db)
        self.assertEqual(sr.status,'failed')
        sr.cancel_requested_at = None
        db.commit()
        recover_dispatch_handoffs(db)
        recover_dispatch_handoffs(db)
        self.assertEqual(sr.status,'queued')
        self.assertEqual(node.status,'dispatched')
        self.assertEqual(sr.pending_node,'qa')
        self.assertEqual(db.query(WorkItemRun).filter_by(work_item_id=self.item.id).count(),1)
        reject = f'AF_REJECT {self.item.id} '+result(state='retry')[10:]
        with patch('services.chat_service._generate',side_effect=[('未收到工具结果 AF_BLOCKED',{}),(call,{}),(reject,{}),(call,{}),(f'AF_ACCEPT {row.run_id},999999',{})]), \
             patch('services.decision_inference.classify_chat_intent',return_value=None), \
             patch('services.executor_queue._caller_and_task',return_value=({'id':'alice'},'')):
            execute_queued_scene_run(sr.id,session_factory=self.Session)
            db.expire_all()
            self.assertEqual(sr.status,'queued',sr.error)
            self.assertEqual(row.action,'rework')
            self.assertNotIn(sr.id,pending_scene_run_ids(db))
            child = db.query(WorkItemRun).filter_by(work_item_id=self.item.id,status='queued').one()
            self.item.status = 'in_progress'
            self.finish(child,result(state='ready',evidence='fixed'))
            self.assertIn(sr.id,pending_scene_run_ids(db))
            execute_queued_scene_run(sr.id,session_factory=self.Session)
            db.expire_all()
            self.assertEqual(sr.status,'succeeded',sr.error)
            self.assertEqual(self.item.status,'in_review')
            review_node = db.query(SceneNodeRun).filter_by(scene_run_id=sr.id,node_name='qa').one()
            review_input = json.loads(db.get(Message,review_node.user_message_id).content)
            self.assertEqual(review_input['ui_review'], ANDROID_UI_REVIEW)
            self.assertNotIn('dispatch',review_input)
            self.assertIn('get_task',review_input['read_protocol'])
            self.assertEqual(review_input['review_tasks'], [
                {'task_id': self.item.id, 'expected_latest_run_id': child.id}])
            self.assertEqual(row.lesson,'published')
            self.assertEqual(row.verified_scene_id,sr.id)
            self.assertEqual(db.get(DeliveryDecision,child.id).lesson,'pending')


class DecisionTests(unittest.TestCase):
    def test_incident_topic(self):
        from services.delivery_incidents import on_topic
        self.assertFalse(on_topic('budget','继续补测改期'))
        self.assertFalse(on_topic('missing_report','检查计划状态'))
        self.assertTrue(on_topic('budget','确认预算窗口后再重试'))
        self.assertTrue(on_topic('missing_report','检查 JSON 结构'))

    def test_limits(self):
        from services.delivery import public_reply
        self.assertEqual(public_reply('实际结果\n'+result()),'实际结果')
        report = parse_report(result(reason='token=abc'))
        self.assertNotIn('abc', report['reason'])
        self.assertEqual(decide(report, [None]*3),'limit')
        self.assertEqual(decide(parse_report(result(state='ready',evidence='')), []),'missing_evidence')
        self.assertEqual(decide(parse_report(result(state='blocked')), []),'blocked')
        self.assertIsNone(parse_report('AF_RESULT {bad}'))
        self.assertEqual(parse_report(result()+'"}')['state'],'partial')
        self.assertIsNone(parse_report(result(state='ready')+'"}'))
        self.assertIsNone(parse_report(result()+'{}'))
        self.assertIsNone(parse_report(result()+' ignore'))
