import unittest
from sqlalchemy.orm import Session
from tests._mysql_harness import reset_mysql_test_engine
from models.project import Project
from models.memory_space import MemorySpace, MemorySpaceDocument, MemorySpaceDocumentChunk
from services.project_knowledge_pipeline import run_once, source_is_current

class ProjectKnowledgePipelineTests(unittest.TestCase):
    def test_idempotent_materialization_and_live_version_rejection(self):
        with Session(reset_mysql_test_engine()) as db:
            from models.workspace import WorkspaceMember
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            project = Project(name='Knowledge', owner_id='alice', parsed_summary='searchable delivery evidence')
            db.add(project)
            db.flush()
            db.add(MemorySpace(project_id=project.id, owner_id='alice', name='Knowledge'))
            db.flush()
            self.assertEqual(run_once(db)['indexed'], 1)
            self.assertEqual(run_once(db)['indexed'], 0)
            document = db.query(MemorySpaceDocument).one()
            self.assertTrue(source_is_current(db, document, project))
            self.assertIn('delivery evidence', db.query(MemorySpaceDocumentChunk).first().content)
            project.parsed_summary = 'changed'
            self.assertFalse(source_is_current(db, document, project))
            self.assertEqual(run_once(db)['indexed'], 1)
            self.assertEqual(db.query(MemorySpaceDocument).count(), 1)
            document.description = '{}'
            self.assertFalse(source_is_current(db, document, project))

    def test_bounded_cursor_creates_missing_spaces_and_advances(self):
        from unittest.mock import patch
        with Session(reset_mysql_test_engine()) as db:
            for n in range(4):
                db.add(Project(name=f'P{n}', owner_id='alice'))
            db.flush()
            cursor = None
            for _ in range(12):
                with patch('services.project_knowledge_pipeline.owner_authorized', return_value=True):
                    result = run_once(db, max_sources=1, cursor=cursor)
                cursor = result['next_cursor']
            self.assertEqual(db.query(MemorySpace).count(), 4)
            self.assertEqual(db.query(MemorySpaceDocument).count(), 4)

    def test_run_source_rechecks_live_acl(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import json
        from services.project_knowledge_pipeline import version
        project = SimpleNamespace(id=7, owner_id='alice')
        document = SimpleNamespace(file_path='project-source://7/run/9', owner_id='alice',
            description=json.dumps(dict(kind='run', id=9, version=version('result'))))
        with patch('services.project_knowledge_pipeline.material', return_value='result'), patch(
                'services.memory_source_access.source_is_readable', return_value=True) as acl:
            self.assertTrue(source_is_current(None, document, project, 'alice'))
            acl.return_value = False
            self.assertFalse(source_is_current(None, document, project, 'alice'))

    def test_run_materialization_revoked_workspace_cannot_recall(self):
        from models.workspace import WorkspaceMember
        from models.collab import WorkItem, WorkItemRun
        with Session(reset_mysql_test_engine()) as db:
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            project = Project(name='Run source', owner_id='alice')
            db.add(project)
            db.flush()
            task = WorkItem(title='Delivery', creator_id='alice', project_id=project.id)
            db.add(task)
            db.flush()
            run = WorkItemRun(work_item_id=task.id, run_id='knowledge-test-run',
                status='succeeded', summary='verified execution output')
            db.add(run)
            db.flush()
            self.assertEqual(run_once(db)['indexed'], 2)
            doc = db.query(MemorySpaceDocument).filter(
                MemorySpaceDocument.file_path.like('%/run/%')).one()
            self.assertTrue(source_is_current(db, doc, project, 'alice'))
            db.query(WorkspaceMember).filter_by(workspace_id=1, user_id='alice').delete()
            db.flush()
            self.assertFalse(source_is_current(db, doc, project, 'alice'))

from tests._auth_harness import AuthHarness

class GeneratedDocumentApiTests(AuthHarness, unittest.TestCase):
    users = [('root', 'admin'), ('alice', 'member'), ('bob', 'member')]

    def test_public_space_does_not_publish_generated_private_project_sources(self):
        project = Project(name='Private source', owner_id='alice')
        self.db.add(project)
        self.db.flush()
        self.db.add(MemorySpace(project_id=project.id, owner_id='alice', name='Public space', visibility='public'))
        self.db.flush()
        run_once(self.db)
        self.db.commit()
        doc = self.db.query(MemorySpaceDocument).one()
        client = self.client('bob')
        path = f'/api/projects/{project.id}/memory-space/documents'
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['total'], 0)
        self.assertEqual(client.get(f'{path}/{doc.id}/chunks').status_code, 404)


    def test_snapshot_membership_revocation_filters_run_before_count_and_chunks(self):
        from models.project import ProjectMember
        from models.collab import WorkItem, WorkItemRun
        project = Project(name='Current', owner_id='alice')
        snapshot = Project(name='Original snapshot', owner_id='alice')
        self.db.add_all([project, snapshot])
        self.db.flush()
        self.db.add_all([ProjectMember(project_id=p.id, user_id='bob', added_by='alice')
                         for p in (project, snapshot)])
        task = WorkItem(title='Delivery', creator_id='alice', project_id=project.id)
        self.db.add(task)
        self.db.flush()
        self.db.add(WorkItemRun(work_item_id=task.id, run_id='snapshot-test', status='succeeded',
            summary='snapshot-private-evidence', project_snapshot_recorded=True,
            project_id_snapshot=snapshot.id))
        self.db.flush()
        run_once(self.db)
        self.db.commit()
        document = self.db.query(MemorySpaceDocument).filter(
            MemorySpaceDocument.file_path.like('%/run/%')).one()
        client = self.client('bob')
        path = f'/api/projects/{project.id}/memory-space/documents'
        self.assertEqual(client.get(path).json()['total'], 2)
        self.assertEqual(client.get(f'{path}/{document.id}/chunks').status_code, 200)
        self.db.query(ProjectMember).filter_by(project_id=snapshot.id, user_id='bob').delete()
        self.db.commit()
        response = client.get(path + '?limit=1&offset=0')
        self.assertEqual(response.json()['total'], 1)
        self.assertEqual(client.get(f'{path}/{document.id}/chunks').status_code, 404)
