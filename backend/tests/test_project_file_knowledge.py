import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from sqlalchemy.orm import Session
from tests._mysql_harness import reset_mysql_test_engine
from models.project import Project
from models.workspace import WorkspaceMember
from models.memory_space import MemorySpace, MemorySpaceDocument

class ProjectFileKnowledgeTests(unittest.TestCase):
    def test_review_indexes_only_named_owner_documents(self):
        from services.project_file_knowledge import index_task_documents
        project = Project(id=10, name='test', owner_id='alice')
        with patch('services.project_file_knowledge.run_once') as index:
            index_task_documents(None, project, 'bob', 'UI-DESIGN.md')
            index_task_documents(None, project, 'alice', '../README.md private.md package.json')
            index.assert_not_called()
            index_task_documents(None, project, 'alice', '评审 UI-DESIGN.md（只读）')
            index.assert_called_once_with(None, 10, max_files=3, only_paths={'UI-DESIGN.md'})

    def test_agent_requirements_and_test_reports_are_automatically_discovered(self):
        from services.project_file_knowledge import run_once, read_source
        with tempfile.TemporaryDirectory() as directory, Session(reset_mysql_test_engine()) as db:
            root=Path(directory)
            (root/'REQUIREMENTS.md').write_text('Agent requirements',encoding='utf-8')
            for name in ('REQUIREMENT.md','API_CONTRACT.md','ACCEPTANCE.md'):
                (root/name).write_text('Agent authored '+name,encoding='utf-8')
            (root/'tests').mkdir()
            (root/'tests'/'TEST.md').write_text('Actual acceptance report',encoding='utf-8')
            (root/'tests'/'maintenance-regression.md').write_text('Recall evidence',encoding='utf-8')
            (root/'tests'/'test_api.py').write_text('def test_health():\n    assert True\n',encoding='utf-8')
            (root/'tests'/'secret.env').write_text('not a document',encoding='utf-8')
            project=Project(name='Reports',owner_id='alice')
            db.add_all([project,WorkspaceMember(workspace_id=1,user_id='alice',role='member')]);db.flush()
            db.add(MemorySpace(project_id=project.id,owner_id='alice',name='Reports'));db.flush()
            with patch('services.project_file_knowledge.workspace_info',return_value={'directory':directory}):
                self.assertEqual(run_once(db,project.id,max_files=10)['indexed'],7)
                for name in ('REQUIREMENT.md','API_CONTRACT.md','ACCEPTANCE.md'):
                    self.assertIsNotNone(db.query(MemorySpaceDocument).filter_by(filename=name).first())
                self.assertIsNotNone(db.query(MemorySpaceDocument).filter_by(filename='tests/TEST.md').first())
                self.assertIsNone(read_source(db,project,'tests/secret.env'))
                self.assertIsNone(read_source(db,project,'tests/../private.md'))

    def test_real_file_index_idempotence_update_and_boundary(self):
        from services.project_file_knowledge import run_once, read_source
        from services.project_knowledge_pipeline import source_is_current
        with tempfile.TemporaryDirectory() as directory, Session(reset_mysql_test_engine()) as db:
            root = Path(directory)
            (root / 'README.md').write_text('real delivery document', encoding='utf-8')
            (root / 'DESIGN.md').write_text('real architecture', encoding='utf-8')
            (root / '.specs').mkdir()
            (root / '.specs' / 'backend-28-SUMMARY.md').write_text('Agent backend handoff', encoding='utf-8')
            project = Project(name='Files', owner_id='alice')
            db.add(project)
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            db.flush()
            db.add(MemorySpace(project_id=project.id, owner_id='alice', name='Files'))
            db.flush()
            with patch('services.project_file_knowledge.workspace_info', return_value={'directory':directory}):
                self.assertEqual(run_once(db, project.id, max_files=1)['indexed'], 1)
                self.assertEqual(run_once(db, project.id, max_files=1)['indexed'], 1)
                self.assertEqual(run_once(db, project.id, max_files=1)['indexed'], 1)
                self.assertEqual(run_once(db, project.id, max_files=1)['indexed'], 0)
                self.assertIsNotNone(db.query(MemorySpaceDocument).filter_by(filename='.specs/backend-28-SUMMARY.md').first())
                self.assertIsNone(read_source(db, project, '.specs/../private.md'))
                doc = db.query(MemorySpaceDocument).filter_by(filename='README.md').one()
                self.assertTrue(source_is_current(db, doc, project, 'alice'))
                (root / 'README.md').write_text('updated delivery', encoding='utf-8')
                self.assertFalse(source_is_current(db, doc, project, 'alice'))
                self.assertEqual(run_once(db, project.id, max_files=1)['indexed'], 1)
                self.assertIsNone(read_source(db, project, '../README.md'))
                (root / 'README.md').write_bytes(b'x' * (256*1024+1))
                self.assertIsNone(read_source(db, project, 'README.md'))

    def test_static_code_index_and_symlink_escape(self):
        from types import SimpleNamespace
        from services.project_file_knowledge import indexed_text, read_source
        text = '@app.get("/health")\ndef health():\n    return "ok"\n'
        rendered = indexed_text('backend/main.py', text)
        self.assertIn('health', rendered)
        self.assertIn('/health', rendered)
        self.assertIn('Original source:', rendered)
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / 'secret.txt'
            target.write_text('private outside', encoding='utf-8')
            link = Path(directory) / 'README.md'
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest('OS does not permit creating symlinks')
            project = SimpleNamespace(id=1, owner_id='alice', workspace_id=1)
            with patch('services.project_file_knowledge.workspace_info', return_value={'directory':directory}), patch(
                    'services.project_file_knowledge.owner_authorized', return_value=True):
                self.assertIsNone(read_source(None, project, 'README.md'))

    def test_resolved_outside_target_is_rejected_without_reading(self):
        from types import SimpleNamespace
        from services.project_file_knowledge import read_source
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory)
            original_resolve = Path.resolve
            def resolve(path, *args, **kwargs):
                if path == root / 'README.md':
                    return Path(outside) / 'private.txt'
                return original_resolve(path, *args, **kwargs)
            project = SimpleNamespace(id=1, owner_id='alice', workspace_id=1)
            with patch('services.project_file_knowledge.owner_authorized', return_value=True), patch(
                    'services.project_file_knowledge.workspace_info', return_value={'directory':directory}), patch.object(
                    Path, 'resolve', resolve):
                self.assertIsNone(read_source(None, project, 'README.md'))

    def test_bound_directory_scope_and_current_owner(self):
        from services.project_file_knowledge import workspace_info
        from models.project_resource import ProjectResource
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside, Session(reset_mysql_test_engine()) as db:
            root = Path(directory)
            bound = root / 'bound'
            bound.mkdir()
            project = Project(name='Bound', owner_id='alice')
            db.add(project)
            db.add(WorkspaceMember(workspace_id=1, user_id='alice', role='member'))
            db.flush()
            resource = ProjectResource(project_id=project.id, type='local_directory', url=str(bound),
                executor_id='test-executor', created_by='alice')
            db.add(resource)
            db.flush()
            user = dict(id='alice', workspace_id=1)
            with patch.dict('os.environ', {'AF_LOCAL_PROJECT_EXECUTOR_ID':'test-executor'}), patch(
                    'services.local_project_runtime._root', return_value=root):
                self.assertEqual(workspace_info(db, user, project.id)['directory'], str(bound.resolve()))
                resource.url = outside
                db.flush()
                with self.assertRaises(ValueError):
                    workspace_info(db, user, project.id)
                resource.url = str(bound)
                db.query(WorkspaceMember).filter_by(workspace_id=1, user_id='alice').delete()
                db.flush()
                with self.assertRaises(ValueError):
                    workspace_info(db, user, project.id)
