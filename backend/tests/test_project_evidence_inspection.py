import json
import unittest
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy.orm import Session
from tests._mysql_harness import reset_mysql_test_engine
from models.project import Project
from models.agent import Agent
from models.workspace import WorkspaceMember
from models.conversation import Conversation
from models.message import Message
from services.project_evidence_inspection import inspect
from services.observability import TraceContext, record_call


class ProjectEvidenceInspectionTests(unittest.TestCase):
    def test_document_original_pages_are_current_scoped_and_read_only(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from models.memory_space import MemorySpace, MemorySpaceDocument
        from services.project_file_knowledge import run_once
        with tempfile.TemporaryDirectory() as directory, Session(reset_mysql_test_engine()) as db:
            root=Path(directory); (root/'tests').mkdir()
            text='#'*3100+'\nassert response.status_code == 200\n'
            path=root/'tests'/'test_api.py'; path.write_bytes(text.encode('utf-8'))
            db.add(WorkspaceMember(workspace_id=1,user_id='alice',role='member'))
            project=Project(name='Original source',owner_id='alice',workspace_id=1)
            other=Project(name='Other',owner_id='alice',workspace_id=1)
            db.add_all([project,other]); db.flush()
            db.add(MemorySpace(project_id=project.id,owner_id='alice',name='Files')); db.flush()
            actor={'id':'alice','workspace_id':1,'role':'member'}
            agent=SimpleNamespace(owner_id='alice')
            with patch('services.project_file_knowledge.workspace_info',return_value={'directory':directory}):
                run_once(db,project.id,max_files=10); db.commit()
                doc=db.query(MemorySpaceDocument).filter_by(filename='tests/test_api.py').one()
                first=inspect(db,actor,agent,project.id,view='document',source_id=doc.id)
                last=inspect(db,actor,agent,project.id,view='document',source_id=doc.id,content_offset=3000)
                self.assertEqual(first['content'],text[:3000])
                self.assertEqual(first['next_content_offset'],3000)
                self.assertEqual(last['content'],text[3000:])
                self.assertIsNone(last['next_content_offset'])
                self.assertEqual(len(first['file_sha256']),64)
                self.assertFalse(db.new or db.dirty or db.deleted)
                with self.assertRaises(HTTPException):
                    inspect(db,actor,agent,other.id,view='document',source_id=doc.id)
                path.write_text('changed after indexing',encoding='utf-8')
                with self.assertRaises(HTTPException):
                    inspect(db,actor,agent,project.id,view='document',source_id=doc.id)
                with self.assertRaises(ValueError):
                    inspect(db,actor,agent,project.id,view='document')

    def test_real_records_pagination_scope_and_no_write(self):
        with Session(reset_mysql_test_engine()) as db:
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            agent = Agent(owner_id='alice', workspace_id=1, name='Inspector', model_provider='custom', model_name='test', api_key_encrypted='')
            project = Project(owner_id='alice', workspace_id=1, name='Own')
            other = Project(owner_id='alice', workspace_id=1, name='Other')
            db.add_all([agent, project, other]); db.flush()
            conversation = Conversation(owner_id='alice', workspace_id=1, project_id=project.id, agent_id=agent.id)
            foreign = Conversation(owner_id='alice', workspace_id=1, project_id=other.id, agent_id=agent.id, channel_conversation_id='other')
            db.add_all([conversation, foreign]); db.flush()
            db.add(Message(conversation_id=conversation.id, role='user', content='原'*3500))
            record_call(db, context=TraceContext(trace_id='e'*32, owner_id='alice', workspace_id=1, project_id=project.id),
                source_key='fixture:evidence', kind='model', name='actual', status='success', duration_ms=7,
                usage={'input_tokens':2, 'output_tokens':3}, model_name='reported')
            db.commit()
            actor = {'id':'alice', 'workspace_id':1, 'role':'member'}
            from models.decision_runtime import DecisionInvocation
            db.add(DecisionInvocation(source_key='fixture:evidence',purpose='route',provider='test',
                input_sha256='a'*64,status='selected',stage='primary'))
            db.commit()
            decision_view=inspect(db,actor,agent,project.id,view='decisions')
            self.assertEqual(decision_view['total'],1)
            self.assertEqual(decision_view['summary']['total_tokens'],5)
            self.assertEqual(decision_view['items'][0]['project_association'],'recorded')
            self.assertIn('不是专家评审',decision_view['policy'])
            overview = inspect(db, actor, agent, project.id)
            self.assertEqual(overview['l0']['message_total'], 1)
            self.assertEqual(overview['telemetry']['total_tokens'], 5)
            self.assertLess(len(json.dumps(overview, default=str, ensure_ascii=False).encode()), 20000)
            first = inspect(db, actor, agent, project.id, view='conversation', source_id=conversation.id)
            self.assertEqual(len(first['items'][0]['content']), 3000)
            self.assertEqual(first['items'][0]['next_content_offset'], 3000)
            last = inspect(db, actor, agent, project.id, view='conversation', source_id=conversation.id, content_offset=3000)
            self.assertEqual(len(last['items'][0]['content']), 500)
            trace = inspect(db, actor, agent, project.id, view='trace', trace_id='e'*32)
            self.assertEqual(trace['nodes'][0]['tokens'], 5)
            with self.assertRaises(HTTPException):
                inspect(db, actor, agent, project.id, view='conversation', source_id=foreign.id)
            with self.assertRaises(HTTPException):
                inspect(db, actor, SimpleNamespace(owner_id='bob'), project.id)
            with self.assertRaises(ValueError):
                inspect(db, actor, agent, project.id, offset=-1)
            for view in ('conversation', 'memory', 'trace'):
                with self.assertRaises(ValueError):
                    inspect(db, actor, agent, project.id, view=view)
            self.assertFalse(db.new or db.dirty or db.deleted)

    def test_group_source_does_not_lock_again_in_second_session(self):
        from models.conversation_member import ConversationMember
        from services.conversation_access import require_group_member
        with Session(reset_mysql_test_engine()) as db:
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            project = Project(owner_id='alice', workspace_id=1, name='Group project')
            db.add(project); db.flush()
            group = Conversation(owner_id='alice', workspace_id=1, project_id=project.id, kind='group')
            db.add(group); db.flush()
            db.add(ConversationMember(conversation_id=group.id, member_kind='user', user_id='alice', role='owner'))
            db.add(Message(conversation_id=group.id, role='user', content='actual group message'))
            db.commit()
            actor = {'id':'alice', 'workspace_id':1, 'role':'member'}
            from unittest.mock import patch
            with patch('auth.get_user', return_value=actor):
                require_group_member(db, group.id, actor, lock=True)
                result = inspect(db, actor, SimpleNamespace(owner_id='alice'), project.id, view='conversation', source_id=group.id)
            self.assertEqual(result['items'][0]['content'], 'actual group message')

    def test_task_ancestry_follows_real_edges_and_rejects_other_project(self):
        from models.collab import WorkItem, WorkItemRun
        with Session(reset_mysql_test_engine()) as db:
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            project = Project(owner_id='alice', workspace_id=1, name='Trace owner')
            other = Project(owner_id='alice', workspace_id=1, name='Unrelated')
            db.add_all([project,other]); db.flush()
            task = WorkItem(title='Real task', creator_id='alice', project_id=project.id)
            db.add(task); db.flush()
            run = WorkItemRun(work_item_id=task.id, run_id='fixture-task-chain', status='succeeded')
            db.add(run); db.flush()
            context = TraceContext(trace_id='f'*32, owner_id='alice', workspace_id=1, project_id=project.id, task_id=task.id, run_id=run.run_id)
            parent = record_call(db, context=context, source_key='fixture:admit', kind='dispatch', name='task_admitted', status='success', duration_ms=0)
            child = record_call(db, context=context.child(parent['span_id']), source_key='fixture:exec', kind='agent', name='task_execution', status='success', duration_ms=5)
            usage = record_call(db, context=context.child(child['span_id']), source_key='executor-run:'+run.run_id,
                kind='run', name='executor_usage', status='success', duration_ms=5,
                usage={'input_tokens':7,'output_tokens':3}, usage_source='executor_run')
            record_call(db, context=TraceContext(trace_id='a'*32, owner_id='alice', workspace_id=1,
                project_id=other.id, task_id=task.id, run_id=run.run_id), source_key='fixture:unrelated-usage',
                kind='run',name='executor_usage',status='success',duration_ms=2,
                usage={'input_tokens':900,'output_tokens':100})
            db.commit()
            actor = {'id':'alice','workspace_id':1,'role':'admin'}
            result = inspect(db, actor, SimpleNamespace(owner_id='alice'), project.id, view='task_chain', task_id=task.id)
            self.assertEqual([row['id'] for row in result['ancestry']], [child['span_id'],parent['span_id']])
            self.assertFalse(result['ancestry_truncated'])
            self.assertEqual(result['ancestry'][0]['duration_ms'],5)
            self.assertEqual([row['id'] for row in result['execution_usage']], [usage['metric_id']])
            self.assertEqual(result['execution_usage'][0]['total_tokens'],10)
            with self.assertRaises(HTTPException):
                inspect(db, actor, SimpleNamespace(owner_id='alice'), other.id, view='task_chain', task_id=task.id)
