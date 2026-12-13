import unittest
from sqlalchemy.orm import Session
from tests._mysql_harness import reset_mysql_test_engine
from services.observability import TraceContext


class TokenBudgetTests(unittest.TestCase):
    def test_native_admission_waits_instead_of_repeated_tiny_read_only_checkpoints(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from services.token_budgets import reserve_native,BudgetDenied
        agent=SimpleNamespace(token_hard_limit=1000000,total_tokens_used=0)
        with patch('services.observability.run_context',return_value=self.context), \
             patch('services.token_budgets._window_room',return_value=200000):
            with self.assertRaises(BudgetDenied) as denied:
                reserve_native(self.db,SimpleNamespace(run_id='native-prefill'),SimpleNamespace(),agent)
            self.assertEqual(denied.exception.reason,'window')

    def test_model_admission_waits_for_its_actual_context_floor(self):
        from unittest.mock import patch
        from services.token_budgets import reserve,BudgetDenied
        with patch('services.token_budgets._window_room',return_value=30000):
            with self.assertRaises(BudgetDenied) as denied:
                reserve(self.db,self.context,'prefill:too-small',initial=64000,minimum=40000)
            self.assertEqual(denied.exception.reason,'window')
        self.db.rollback()
        with patch('services.token_budgets._window_room',return_value=50000):
            self.assertEqual(reserve(self.db,self.context,'prefill:fits',initial=64000,minimum=40000).allocated_tokens,50000)

    def test_model_observer_retries_window_before_starting_provider(self):
        from unittest.mock import patch
        from services.observability import observe_call
        called=[]
        factory=lambda:Session(self.db.get_bind())
        with patch('services.token_budgets._window_room',side_effect=[30000,64000]), patch('time.sleep'):
            result=observe_call(factory,context=self.context,source_key='prefill:observe',kind='model',
                name='group_chat',minimum_budget_tokens=40000,
                call=lambda:(called.append(True) or 'ok',{'input_tokens':2,'output_tokens':3}))
        self.assertEqual(result[0],'ok')
        self.assertEqual(called,[True])

    def test_task_override_does_not_expand_other_task_accounts(self):
        import os
        from dataclasses import replace
        from unittest.mock import patch
        from services.token_budgets import reserve,settle,BudgetDenied
        with patch.dict(os.environ,{'TOKEN_BUDGET_TASK_1':'150'}):
            context=replace(self.context,task_id=1)
            reserve(self.db,context,'task:configured',initial=100)
            settle(self.db,'task:configured',80)
            with self.assertRaises(BudgetDenied):
                reserve(self.db,context,'task:over',initial=80)
            self.assertEqual(reserve(self.db,replace(self.context,task_id=2),
                'task:other',initial=100).status,'active')

    def test_memory_daily_limit_is_independent_and_configurable(self):
        from unittest.mock import patch
        from services.token_budgets import reserve,settle,BudgetDenied
        with patch('services.token_budgets.MEMORY_DAILY_LIMIT',150):
            reserve(self.db,self.context,'memory:configured',initial=100,kind='memory')
            settle(self.db,'memory:configured',80)
            with self.assertRaises(BudgetDenied) as denied:
                reserve(self.db,self.context,'memory:over',initial=80,kind='memory')
            self.assertEqual(denied.exception.reason,'cumulative')

    def test_background_memory_and_native_leave_one_foreground_slot(self):
        from services.token_budgets import reserve,BudgetDenied
        reserve(self.db,self.context,'fair:memory',initial=100,kind='memory')
        reserve(self.db,self.context,'fair:native1',initial=100,kind='native')
        reserve(self.db,self.context,'fair:native2',initial=100,kind='native')
        with self.assertRaises(BudgetDenied) as denied:
            reserve(self.db,self.context,'fair:memory2',initial=100,kind='memory')
        self.assertEqual(denied.exception.reason,'concurrency')
        self.assertEqual(reserve(self.db,self.context,'fair:foreground',initial=100).status,'active')

    def setUp(self):
        self.db = Session(reset_mysql_test_engine())
        self.addCleanup(self.db.close)
        self.context = TraceContext(trace_id='b'*32, owner_id='alice', workspace_id=1)

    def test_daily_agent_and_unknown_age_out_without_erasing_history(self):
        import datetime
        from dataclasses import replace
        from unittest.mock import patch
        from models.agent import Agent
        from services import token_budgets as b
        agent=Agent(id=3,owner_id='alice',workspace_id=1,name='daily',runtime='codex',model_provider='cli',
                    model_name='test',api_key_encrypted='',total_tokens_used=5000000,token_hard_limit=1000)
        self.db.add(agent)
        self.db.flush()
        ctx=replace(self.context,agent_id=3)
        now=datetime.datetime(2026,12,10,15,58)
        with patch.object(b,'utcnow',return_value=now):
            b.reserve(self.db,ctx,'unknown:1',initial=950)
            b.settle(self.db,'unknown:1',None)
            with self.assertRaises(b.BudgetDenied):
                b.reserve(self.db,ctx,'unknown:2',initial=100)
        with patch.object(b,'utcnow',return_value=now+datetime.timedelta(hours=2)):
            self.assertEqual(b._window_room(self.db,1),b.MINUTE_LIMIT)
            b.reserve(self.db,ctx,'daily:new',initial=900)
            b.settle(self.db,'daily:new',70)
            self.assertEqual(b.agent_today(self.db,agent),(70,0))
            self.assertEqual(agent.total_tokens_used,5000000)
            self.assertEqual(self.db.get(b.Reservation,'unknown:1').status,'unknown')

    def test_legacy_receipts_only_import_today_once(self):
        from services import token_budgets as b
        old = b.Account(key='w:1:workspace:20261101',workspace_id=1,owner_id='*',
                        scope_type='workspace',scope_id='20261101',limit_tokens=5000000,
                        used_tokens=90000,reserved_tokens=100)
        self.db.add(old)
        self.db.add(b.Reservation(key='old',workspace_id=1,owner_id='alice',account_keys=[old.key],
            kind='model',status='unknown',allocated_tokens=130,observed_tokens=30,
            maximum_tokens=130,progress_count=0,granted_progress=0))
        self.db.flush()
        self.db.add(b.Charge(key='old:30',workspace_id=1,reservation_key='old',tokens=30,created_at=b.utcnow()))
        self.db.flush()
        for _ in range(2):
            b._prepare_day(self.db,1)
            current=b._accounts(self.db,self.context)[0]
            self.assertEqual((current.used_tokens,current.reserved_tokens),(30,100))
        self.assertEqual(old.used_tokens,90000)

    def test_bucket_refill_and_capacity(self):
        import datetime
        from services.token_budgets import _bucket_room
        now=datetime.datetime(2026,12,10,12)
        self.assertEqual(_bucket_room([(now-datetime.timedelta(seconds=30),90)],now,100,60),40)
        self.assertEqual(_bucket_room([(now-datetime.timedelta(seconds=150),90)],now,100,60),100)

    def test_reserve_settle_idempotent_and_return_unused(self):
        from services.token_budgets import reserve, settle
        from models.token_budget import TokenBudgetAccount
        first = reserve(self.db, self.context, 'test:one', initial=100, maximum=200)
        self.assertEqual(first.allocated_tokens, 100)
        settle(self.db, 'test:one', 30)
        settle(self.db, 'test:one', 30)
        daily = self.db.query(TokenBudgetAccount).filter_by(scope_type='workspace').one()
        self.assertEqual((daily.used_tokens, daily.reserved_tokens), (30,0))

    def test_reconcile_does_not_hold_agent_account_across_workspace_mutexes(self):
        import threading
        from unittest.mock import patch
        from dataclasses import replace
        from models.agent import Agent
        from models.collab import WorkItemRun
        from services import token_budgets as budgets
        self.db.add(Agent(id=7,owner_id='alice',name='shared',runtime='codex',
            model_provider='cli',model_name='test',api_key_encrypted=''))
        self.db.commit()
        for workspace in (1,2):
            context=replace(self.context,workspace_id=workspace,agent_id=7)
            budgets.reserve(self.db,context,f'native:rec-{workspace}',initial=100,kind='native')
            self.db.add(WorkItemRun(work_item_id=100+workspace,run_id=f'rec-{workspace}',
                status='failed',usage_input_tokens=10,usage_output_tokens=0))
            self.db.commit()
        first_settled,second_locked=threading.Event(),threading.Event()
        errors=[]
        original=budgets.settle
        def settle_and_coordinate(db,key,total):
            original(db,key,total)
            if key=='native:rec-1':
                first_settled.set()
                if not second_locked.wait(10): raise RuntimeError('second workspace not acquired')
        engine=self.db.get_bind()
        def competing_reserve():
            with Session(engine) as db:
                try:
                    if not first_settled.wait(10): raise RuntimeError('first not settled')
                    budgets.lock(db,2)
                    second_locked.set()
                    budgets.reserve(db,replace(self.context,workspace_id=2,agent_id=7),
                        'competing',initial=100)
                    db.commit()
                except Exception as exc: errors.append(exc)
        worker=threading.Thread(target=competing_reserve)
        worker.start()
        try:
            with patch.object(budgets,'settle',side_effect=settle_and_coordinate):
                budgets.reconcile_finished_native(self.db)
        except Exception as exc:
            errors.append(exc)
            self.db.rollback()
        worker.join(20)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors,[])

    def test_unknown_is_not_free_and_retry_does_not_reexecute(self):
        from services.token_budgets import reserve, settle, BudgetDenied
        from models.token_budget import TokenBudgetAccount
        reserve(self.db, self.context, 'test:unknown', initial=100)
        settle(self.db, 'test:unknown', None)
        account = self.db.query(TokenBudgetAccount).filter_by(scope_type='workspace').one()
        self.assertEqual((account.used_tokens,account.reserved_tokens),(0,100))
        with self.assertRaises(BudgetDenied):
            reserve(self.db, self.context, 'test:unknown')

    def test_no_progress_no_extension_and_reported_usage_never_erased(self):
        from services.token_budgets import reserve, progress, settle
        from models.token_budget import TokenBudgetAccount
        reserve(self.db,self.context,'test:progress',initial=100,maximum=300)
        held = progress(self.db,'test:progress',85)
        self.assertEqual(held['allocated_tokens'],100)
        held = progress(self.db,'test:progress',90,useful_progress=True)
        self.assertGreater(held['allocated_tokens'],100)
        progress(self.db,'test:progress',60)
        settle(self.db,'test:progress',120)
        account=self.db.query(TokenBudgetAccount).filter_by(scope_type='workspace').one()
        self.assertEqual((account.used_tokens,account.reserved_tokens),(120,0))

    def test_concurrency_and_daily_cannot_be_oversold(self):
        from unittest.mock import patch
        from services.token_budgets import reserve, BudgetDenied
        with patch('services.token_budgets.MAX_CONCURRENCY',1):
            reserve(self.db,self.context,'test:a',initial=100)
            with self.assertRaises(BudgetDenied):
                reserve(self.db,self.context,'test:b',initial=100)
        with patch('services.token_budgets.DAILY_LIMIT',150):
            with self.assertRaises(BudgetDenied):
                reserve(self.db,self.context,'test:c',initial=100)

    def test_sliding_window_has_no_boundary_reset(self):
        from unittest.mock import patch
        from services.token_budgets import reserve, settle, BudgetDenied
        reserve(self.db,self.context,'test:window',initial=100)
        settle(self.db,'test:window',90)
        with patch('services.token_budgets.MINUTE_LIMIT',100):
            with self.assertRaises(BudgetDenied):
                reserve(self.db,self.context,'test:next',initial=20)

    def test_midnight_rolls_remaining_reservation_without_resetting_task_spend(self):
        import datetime
        from unittest.mock import patch
        from services.token_budgets import reserve, progress
        from models.token_budget import TokenBudgetAccount
        with patch('services.token_budgets.utcnow',return_value=datetime.datetime(2026,12,10,15,59)):
            reserve(self.db,self.context,'test:midnight',initial=100)
            progress(self.db,'test:midnight',30)
        with patch('services.token_budgets.utcnow',return_value=datetime.datetime(2026,12,10,16,1)):
            progress(self.db,'test:midnight',50)
        old=self.db.query(TokenBudgetAccount).filter_by(scope_id='20261210',scope_type='workspace').one()
        new=self.db.query(TokenBudgetAccount).filter_by(scope_id='20261211',scope_type='workspace').one()
        self.assertEqual((old.used_tokens,old.reserved_tokens),(30,0))
        self.assertEqual((new.used_tokens,new.reserved_tokens),(20,50))

    def test_model_observation_accounts_actual_once_and_denies_before_execution(self):
        from unittest.mock import patch,Mock
        from sqlalchemy.orm import sessionmaker
        from services.observability import observe_call
        from services.token_budgets import reserve,BudgetDenied
        from models.token_budget import TokenBudgetAccount
        factory=sessionmaker(bind=self.db.get_bind())
        observe_call(factory,context=self.context,source_key='test:actual',kind='model',name='model',
            call=lambda:('answer',{'input_tokens':10,'output_tokens':2}))
        self.db.expire_all()
        account=self.db.query(TokenBudgetAccount).filter_by(scope_type='workspace').one()
        self.assertEqual((account.used_tokens,account.reserved_tokens),(12,0))
        self.db.rollback()
        reserve(self.db,self.context,'test:occupy',initial=100);self.db.commit()
        call=Mock()
        with patch('services.token_budgets.MAX_CONCURRENCY',1),patch('services.token_budgets.ADMISSION_WAIT_SECONDS',0),self.assertRaises(BudgetDenied):
            observe_call(factory,context=self.context,source_key='test:denied',kind='model',name='model',call=call)
        call.assert_not_called()

    def test_skill_invocations_reset_their_own_budget_and_do_not_duplicate_charge(self):
        import os
        from unittest.mock import patch
        from models.agent import Agent
        from models.tool import Tool
        from models.agent_tool import AgentTool
        from services.observability import TraceContext
        from services.execution_control import execution_scope
        import threading
        from services.token_budgets import reserve,progress
        from services.skill_execution_budget import begin,finish
        from models.token_budget import TokenBudgetAccount
        agent=Agent(owner_id='alice',workspace_id=1,name='Skill runner',model_provider='custom',model_name='test',api_key_encrypted='')
        skill=Tool(owner_id='alice',type='skill',name='Summary',visibility='private',content_md='Summarize')
        self.db.add_all([agent,skill]);self.db.flush()
        self.db.add(AgentTool(agent_id=agent.id,tool_id=skill.id));self.db.commit()
        reserve(self.db,self.context,'native:skill-run',initial=400000,maximum=1600000,kind='native');self.db.commit()
        actor={'id':'alice','workspace_id':1,'role':'admin'}
        with patch.dict(os.environ,{f'TOKEN_BUDGET_SKILL_{skill.id}_INITIAL':'100000',
                f'TOKEN_BUDGET_SKILL_{skill.id}_MAXIMUM':'300000'}), \
                execution_scope(threading.Event(),task_run_id='skill-run'):
            first=begin(self.db,actor,agent,skill.id)
            from models.token_budget import TokenSkillInvocation
            invocation=self.db.get(TokenSkillInvocation,first['invocation_id'])
            original=(invocation.baseline_tokens,invocation.limit_tokens)
            conflict=begin(self.db,actor,agent,skill.id)
            self.assertEqual(conflict['code'],'active_skill_execution')
            self.assertEqual(conflict['active_invocation_id'],first['invocation_id'])
            self.assertEqual(conflict['active_skill_id'],skill.id)
            self.assertEqual((invocation.baseline_tokens,invocation.limit_tokens),original)
            self.assertEqual((invocation.limit_tokens,invocation.maximum_tokens),(100000,300000))
            progress(self.db,'native:skill-run',1000);self.db.commit()
            end=finish(self.db,actor,first['invocation_id'])
            second=begin(self.db,actor,agent,skill.id)
        self.assertNotEqual(first['invocation_id'],second['invocation_id'])
        self.assertEqual(end['used_tokens'],1000)
        account=self.db.query(TokenBudgetAccount).filter_by(scope_type='workspace').one()
        self.assertEqual(account.used_tokens,1000)

    def test_task_planning_skill_has_complex_invocation_budget(self):
        self._assert_complex_skill_budget('原子任务拆分与波次排期')

    def test_stage_coordinator_skill_has_complex_invocation_budget(self):
        self._assert_complex_skill_budget('意图路由与阶段总控')

    def test_chinese_design_skill_has_complex_invocation_budget(self):
        self._assert_complex_skill_budget('方案与界面设计')

    def _assert_complex_skill_budget(self,skill_name):
        import threading
        from models.agent import Agent
        from models.tool import Tool
        from models.agent_tool import AgentTool
        from models.token_budget import TokenSkillInvocation
        from services.execution_control import execution_scope
        from services.token_budgets import reserve
        from services.skill_execution_budget import begin
        agent=Agent(owner_id='alice',workspace_id=1,name='planner',model_provider='custom',model_name='test',api_key_encrypted='')
        skill=Tool(owner_id='alice',type='skill',name=skill_name,description='任务边界及自动化策略',visibility='private',content_md='Planning gate')
        self.db.add_all([agent,skill]);self.db.flush()
        self.db.add(AgentTool(agent_id=agent.id,tool_id=skill.id));self.db.commit()
        reserve(self.db,self.context,'native:planning-run',initial=400000,maximum=1600000,kind='native');self.db.commit()
        with execution_scope(threading.Event(),task_run_id='planning-run'):
            result=begin(self.db,{'id':'alice','workspace_id':1,'role':'admin'},agent,skill.id)
        invocation=self.db.get(TokenSkillInvocation,result['invocation_id'])
        self.assertEqual((invocation.limit_tokens,invocation.maximum_tokens,invocation.output_tokens),(256000,512000,6000))

    def test_parallel_reservations_share_one_atomic_slot(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        from sqlalchemy.orm import sessionmaker
        from services.token_budgets import reserve,BudgetDenied
        factory=sessionmaker(bind=self.db.get_bind())
        barrier=threading.Barrier(2)
        def acquire(index):
            with factory() as db:
                barrier.wait(timeout=5)
                try:
                    reserve(db,self.context,'parallel:'+str(index),initial=100)
                    db.commit();return True
                except BudgetDenied:
                    db.rollback();return False
        with patch('services.token_budgets.MAX_CONCURRENCY',1),ThreadPoolExecutor(2) as pool:
            results=list(pool.map(acquire,[1,2]))
        self.assertEqual(sorted(results),[False,True])

    def test_compaction_checkpoint_is_redacted_and_owner_scoped(self):
        from services.context_compaction import compact_messages,save_checkpoint,read_checkpoint
        from services.observability import bind_context
        from unittest.mock import patch
        from sqlalchemy.orm import sessionmaker
        from fastapi import HTTPException
        from models.token_budget import TokenContextCheckpoint
        messages=[{'role':'system','content':'keep constraints'},{'role':'user','content':'original goal'}]
        messages += [{'role':'user','content':'api_key=secret-fixture-value '+('x'*4000)} for _ in range(8)]
        _,checkpoint=compact_messages(messages,trigger_tokens=10)
        with patch('database.SessionLocal',sessionmaker(bind=self.db.get_bind())),bind_context(self.context):
            identity=save_checkpoint(checkpoint)
        row=self.db.get(TokenContextCheckpoint,identity)
        self.assertNotIn('secret-fixture-value',str(row.messages_json))
        actor={'id':'alice','workspace_id':1,'role':'admin'}
        read=read_checkpoint(self.db,actor,checkpoint['source_sha256'])
        self.assertEqual(read['items'][0]['content'],'keep constraints')
        with self.assertRaises(HTTPException):
            read_checkpoint(self.db,{'id':'bob','workspace_id':1},checkpoint['source_sha256'])
