import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tests._auth_harness import AuthHarness
from models.project import Project, ProjectMember
from models.memory_space import MemorySpace, MemorySpaceDocument
from models.collab import WorkItem, WorkItemRun
from services.project_knowledge_pipeline import run_once

class ProjectDocumentCategoryApiTests(AuthHarness, unittest.TestCase):
    users = [('root', 'admin'), ('alice', 'member'), ('bob', 'member')]

    def test_category_count_paging_and_live_source_revocation(self):
        project = Project(name='Knowledge category', owner_id='alice')
        snapshot = Project(name='Private snapshot', owner_id='alice')
        self.db.add_all([project, snapshot])
        self.db.flush()
        self.db.add_all([ProjectMember(project_id=p.id, user_id='bob', added_by='alice') for p in (project, snapshot)])
        self.db.add(MemorySpace(project_id=project.id, owner_id='alice', name='Space', visibility='public'))
        task = WorkItem(title='Delivery', creator_id='alice', project_id=project.id)
        self.db.add(task)
        self.db.flush()
        self.db.add(WorkItemRun(work_item_id=task.id, run_id='category-run', status='succeeded', summary='verified summary', project_snapshot_recorded=True, project_id_snapshot=snapshot.id))
        self.db.flush()
        run_once(self.db)
        space = self.db.query(MemorySpace).filter_by(project_id=project.id).one()
        upload = MemorySpaceDocument(memory_space_id=space.id, owner_id='alice', name='Upload', filename='external.txt', extension='.txt', file_path='uploads/test.txt', size_bytes=12, status='indexed', chunk_count=0)
        self.db.add(upload)
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'README.md').write_text('real indexed project document', encoding='utf-8')
            from services.project_file_knowledge import run_once as index_files
            with patch('services.project_file_knowledge.workspace_info', return_value={'directory': directory}):
                index_files(self.db, project.id)
                self.db.commit()
                client = self.client('bob')
                path = f'/api/projects/{project.id}/memory-space/documents'
                summary = client.get(path + '?category=summary&limit=1&offset=0')
                self.assertEqual(summary.status_code, 200)
                self.assertEqual(summary.json()['total'], 2)
                first = summary.json()['documents'][0]
                second = client.get(path + '?category=summary&limit=1&offset=1').json()
                self.assertEqual(second['total'], 2)
                self.assertNotEqual(first['id'], second['documents'][0]['id'])
                code = client.get(path + '?category=code&limit=1').json()
                self.assertEqual(code['total'], 1)
                self.assertEqual(code['documents'][0]['filename'], 'README.md')
                external = client.get(path + '?category=external&limit=1').json()
                self.assertEqual(external['total'], 1)
                self.assertEqual(external['documents'][0]['id'], upload.id)
                self.db.query(ProjectMember).filter_by(project_id=snapshot.id, user_id='bob').delete()
                self.db.commit()
                revoked = client.get(path + '?category=summary&limit=1&offset=0').json()
                self.assertEqual(revoked['total'], 1)
                self.assertEqual(len(revoked['documents']), 1)
                self.assertEqual(revoked['documents'][0]['source_kind'], 'project')
                self.assertEqual(client.get(path + '?category=summary&limit=1&offset=1').json()['documents'], [])
                self.db.query(ProjectMember).filter_by(project_id=project.id, user_id='bob').delete()
                self.db.commit()
                self.assertEqual(client.get(path + '?category=summary').json()['total'], 0)
                self.assertEqual(client.get(path + '?category=code').json()['total'], 0)
                self.assertEqual(client.get(path + '?category=external').json()['total'], 1)
