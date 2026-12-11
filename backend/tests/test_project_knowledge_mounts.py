import unittest
from sqlalchemy.orm import Session
from tests._mysql_harness import reset_mysql_test_engine
from models.project import Project
from models.agent import Agent
from models.collab import WorkItem, WorkItemRun
from models.workspace import WorkspaceMember
from models.memory_space import AgentMemorySpaceMount
from services.project_knowledge_pipeline import run_once
from services.agent_execution_context import memory_knowledge_context

class ProjectKnowledgeMountTests(unittest.TestCase):
    def test_project_memory_search_is_read_only_scoped_and_source_checked(self):
        from models.rsi import Memory
        from services.project_memory_search import search
        with Session(reset_mysql_test_engine()) as db:
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            agent = Agent(owner_id='alice', workspace_id=1, name='Memory reader', model_provider='custom', model_name='test', api_key_encrypted='')
            db.add(agent); db.flush()
            project = Project(owner_id='alice', workspace_id=1, name='Source project')
            db.add(project); db.flush()
            task = WorkItem(title='Actual source', creator_id='alice', project_id=project.id)
            db.add(task); db.flush()
            run = WorkItemRun(work_item_id=task.id, run_id='memory-evidence-source', status='succeeded')
            db.add(run); db.flush()
            candidate = Memory(owner_id='alice', workspace_id=1, project_id=project.id, source_run_id=run.id,
                               status='confounded', cue='Deployment fact', lesson='Verify the deployed service', life_status='active')
            polluted = Memory(owner_id='alice', workspace_id=1, project_id=project.id, source_run_id=run.id,
                               status='confounded', cue='Deployment polluted', pollution_flagged=True, life_status='active')
            db.add_all([candidate, polluted]); db.flush()
            actor = dict(id='alice', workspace_id=1, role='member')
            result = search(db, actor, agent, project.id, 'Deployment')
            self.assertEqual([row['id'] for row in result['memories']], [candidate.id])
            self.assertEqual(result['memories'][0]['use_policy'], 'reference_only_verify_source')
            self.assertEqual(result['memories'][0]['source_run_id'], run.id)
            multi = search(db, actor, agent, project.id, 'Deployment verify missing')
            self.assertEqual([row['id'] for row in multi['memories']], [candidate.id])
            self.assertEqual(multi['source_manifest'][0]['source_id'], candidate.id)
            self.assertEqual(candidate.status, 'confounded')
            self.assertIsNone(candidate.last_used_at)
            for _ in range(5):
                db.add(Memory(owner_id='alice', workspace_id=1, project_id=project.id,
                    source_run_id=run.id, status='confounded', cue='部署验证'*60,
                    lesson='真实来源'*200, content='原文证据'*400, life_status='active'))
            db.flush()
            bounded = search(db, actor, agent, project.id, '部署验证', 10)
            import json
            self.assertLess(len(json.dumps(bounded, ensure_ascii=False).encode('utf-8')), 20000)
            self.assertTrue(bounded['result_truncated'])
            self.assertEqual(len(bounded['memories']), len(bounded['source_manifest']))
            db.query(WorkspaceMember).filter_by(workspace_id=1, user_id='alice').delete(); db.flush()
            with self.assertRaises(ValueError):
                search(db, actor, agent, project.id)
            with self.assertRaises(ValueError):
                search(db, dict(id='bob', workspace_id=1, role='member'), agent, project.id)

    def test_knowledge_tool_retrieves_current_task_project_and_honors_unmount(self):
        from unittest.mock import patch
        from services.agent_chat_tools import _execute_impl
        with Session(reset_mysql_test_engine()) as db:
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            agent = Agent(owner_id='alice', workspace_id=1, name='Reader', model_provider='custom', model_name='test', api_key_encrypted='')
            db.add(agent); db.flush()
            project = Project(name='Current', owner_id='alice', workspace_id=1, parsed_summary='real-project-handoff')
            db.add(project); db.flush()
            task = WorkItem(title='Read materials', creator_id='alice', project_id=project.id,
                            assignee_kind='agent', assignee_id=str(agent.id))
            db.add(task); db.flush()
            run = WorkItemRun(work_item_id=task.id, run_id='knowledge-tool-run', agent_id=agent.id, status='running')
            db.add(run); db.flush()
            run_once(db, cursor={'project_id': project.id})
            actor = dict(id='alice', role='member', workspace_id=1, custom_permissions=['project:read'])
            with patch('services.execution_control.current_task_run', return_value=run.run_id), patch(
                    'services.agent_chat_tools.has_permission', return_value=True):
                result = _execute_impl('list_knowledge', {}, user=actor, agent=agent, db=db)
                self.assertIn('real-project-handoff', result['retrieved_context'])
                self.assertIn('"documents": [{', result['retrieved_context'])
                self.assertTrue(any(s.get('source_type') == 'memory_space_document_chunk' for s in result['source_manifest']))
                self.assertTrue(any(s.get('project_id') == project.id for s in result['source_manifest']))
                selected = _execute_impl('list_knowledge', {'project_id':project.id, 'query':'handoff'}, user=actor, agent=agent, db=db)
                self.assertIn('real-project-handoff', selected['retrieved_context'])
                def large_context(*args, **kwargs):
                    kwargs['memory_source_manifest'].append({'source_type':'memory_space_document_chunk',
                        'source_id':99, 'version_sha256':'a'*64})
                    return '真实资料正文' * 10000
                with patch('services.agent_execution_context.memory_knowledge_context', side_effect=large_context):
                    bounded = _execute_impl('list_knowledge', {'project_id':project.id}, user=actor, agent=agent, db=db)
                import json
                self.assertLess(len(json.dumps(bounded, ensure_ascii=False).encode('utf-8')), 20000)
                self.assertTrue(bounded['context_truncated'])
                self.assertTrue(bounded['retrieved_context'])
                self.assertEqual(bounded['source_manifest'][0]['source_id'], 99)
                db.query(AgentMemorySpaceMount).filter_by(agent_id=agent.id).delete()
                db.flush()
                result = _execute_impl('list_knowledge', {}, user=actor, agent=agent, db=db)
                self.assertNotIn('real-project-handoff', result['retrieved_context'])

    def test_same_owner_participants_mount_idempotently_and_active_project_scopes_retrieval(self):
        with Session(reset_mysql_test_engine()) as db:
            db.add(WorkspaceMember(workspace_id=1,user_id='alice',role='member'))
            agent = Agent(owner_id='alice',workspace_id=1,name='Participant',model_provider='custom',model_name='test',api_key_encrypted='')
            foreign = Agent(owner_id='bob',workspace_id=1,name='Foreign',model_provider='custom',model_name='test',api_key_encrypted='')
            db.add_all([agent,foreign]); db.flush()
            assigned=Agent(owner_id='alice',workspace_id=1,name='Assigned',model_provider='custom',model_name='test',api_key_encrypted='')
            ran=Agent(owner_id='alice',workspace_id=None,name='Ran',model_provider='custom',model_name='test',api_key_encrypted='')
            db.add_all([assigned,ran]); db.flush()
            first = Project(name='First',owner_id='alice',agent_id=agent.id,parsed_summary='alpha-file-evidence')
            second = Project(name='Second',owner_id='alice',agent_id=agent.id,parsed_summary='beta-file-evidence')
            db.add_all([first,second]); db.flush()
            db.add(WorkItem(title='Foreign assigned',creator_id='alice',project_id=first.id,
                assignee_kind='agent',assignee_id=str(foreign.id)))
            db.flush()
            task=WorkItem(title='Participant task',creator_id='alice',project_id=first.id,assignee_kind='agent',assignee_id=str(assigned.id))
            db.add(task); db.flush()
            db.add(WorkItemRun(work_item_id=task.id,run_id='participant-'+str(task.id),agent_id=ran.id,status='succeeded',summary='participant evidence'))
            db.flush()
            run_once(db,cursor={'project_id':first.id})
            run_once(db,cursor={'project_id':second.id})
            task=WorkItem(title='Participant task',creator_id='alice',project_id=first.id,assignee_kind='agent',assignee_id=str(assigned.id))
            db.add(task); db.flush()
            db.add(WorkItemRun(work_item_id=task.id,run_id='participant-'+str(task.id),agent_id=ran.id,status='succeeded',summary='participant evidence'))
            db.flush()
            run_once(db,cursor={'project_id':first.id})
            self.assertEqual(db.query(AgentMemorySpaceMount).filter_by(agent_id=agent.id).count(),2)
            self.assertEqual(db.query(AgentMemorySpaceMount).filter_by(agent_id=foreign.id).count(),0)
            self.assertEqual(db.query(AgentMemorySpaceMount).filter_by(agent_id=assigned.id).count(),1)
            self.assertEqual(db.query(AgentMemorySpaceMount).filter_by(agent_id=ran.id).count(),1)
            self.assertTrue(all(m.mounted_by=='system:project-task' for m in db.query(AgentMemorySpaceMount)))
            manifest=[]
            context=memory_knowledge_context(db,agent,'alice','file evidence',
                active_project_id=first.id,memory_source_manifest=manifest)
            self.assertIn('alpha-file-evidence',context)
            self.assertNotIn('beta-file-evidence',context)
            self.assertTrue(any(row.get('project_id')==first.id for row in manifest))
            self.assertFalse(any(row.get('project_id')==second.id for row in manifest))
            unscoped=memory_knowledge_context(db,agent,'alice','file evidence')
            self.assertNotIn('alpha-file-evidence',unscoped)
            self.assertNotIn('beta-file-evidence',unscoped)
            manual=db.query(AgentMemorySpaceMount).filter_by(agent_id=agent.id).order_by(AgentMemorySpaceMount.id).first()
            manual.mounted_by='alice'
            db.flush()
            self.assertIn('alpha-file-evidence',memory_knowledge_context(db,agent,'alice','file evidence'))

    def test_real_frontend_entry_allowlist_and_js_index(self):
        from services.project_file_knowledge import FILES,indexed_text
        for path in ('src/main.jsx','frontend/src/main.jsx','frontend/package.json',
                     'frontend/index.html','frontend/vite.config.js'):
            self.assertIn(path,FILES)
        self.assertIn('Original source:',indexed_text('frontend/vite.config.js','function build() {}'))




    def test_deleted_auto_and_observed_manual_mounts_are_not_resurrected(self):
        from models.memory_space import MemorySpace
        from models.memory_pipeline import MaterializationCursor
        with Session(reset_mysql_test_engine()) as db:
            db.add(WorkspaceMember(workspace_id=1,user_id='alice',role='member'))
            auto=Agent(owner_id='alice',workspace_id=1,name='Auto',model_provider='custom',model_name='test',api_key_encrypted='')
            manual=Agent(owner_id='alice',workspace_id=1,name='Manual',model_provider='custom',model_name='test',api_key_encrypted='')
            db.add_all([auto,manual]); db.flush()
            project=Project(name='Revocation',owner_id='alice',agent_id=auto.id,parsed_summary='revocable-source-evidence')
            db.add(project); db.flush()
            space=MemorySpace(project_id=project.id,owner_id='alice',name='Revocation')
            db.add(space); db.flush()
            db.add(WorkItem(title='Assigned',creator_id='alice',project_id=project.id,
                assignee_kind='agent',assignee_id=str(manual.id)))
            db.add(AgentMemorySpaceMount(agent_id=manual.id,memory_space_id=space.id,mounted_by='alice'))
            db.flush()
            run_once(db)
            self.assertEqual(db.query(AgentMemorySpaceMount).count(),2)
            db.query(AgentMemorySpaceMount).delete(); db.commit()
            for _ in range(3):
                run_once(db,cursor={'project_id':project.id})
                db.commit()
            self.assertEqual(db.query(AgentMemorySpaceMount).count(),0)
            self.assertEqual(db.query(MaterializationCursor).filter(
                MaterializationCursor.name.like('project-agent-mount:%')).count(),2)
            db.add(AgentMemorySpaceMount(agent_id=manual.id,memory_space_id=space.id,mounted_by='alice'))
            db.flush()
            self.assertIn('revocable-source-evidence',memory_knowledge_context(db,manual,'alice','revocable'))
            db.query(WorkspaceMember).filter_by(user_id='alice',workspace_id=1).delete(); db.flush()
            self.assertNotIn('revocable-source-evidence',memory_knowledge_context(db,manual,'alice','revocable'))
