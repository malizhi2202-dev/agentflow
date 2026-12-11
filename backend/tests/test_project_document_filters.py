import json
import unittest
from tests._auth_harness import AuthHarness
from models.project import Project
from models.memory_space import MemorySpace, MemorySpaceDocument, MemorySpaceEntry

class ProjectDocumentFilterTests(AuthHarness, unittest.TestCase):
    users = [('root', 'admin'), ('alice', 'member'), ('bob', 'member')]
    def test_keyword_status_source_filter_before_total_and_slice(self):
        project = Project(name='Filters', owner_id='alice')
        self.db.add(project)
        self.db.flush()
        space = MemorySpace(project_id=project.id, owner_id='alice', name='Space', visibility='public')
        self.db.add(space)
        self.db.flush()
        for name, filename, status in [('Match A', 'a.txt', 'indexed'), ('other', 'match.txt', 'indexed'), ('Match failed', 'bad.txt', 'failed'), ('unrelated', 'none.txt', 'indexed'), ('100% exact', 'literal.txt', 'indexed')]:
            self.db.add(MemorySpaceDocument(memory_space_id=space.id, owner_id='alice', name=name, filename=filename, extension='.txt', file_path='uploads/test', size_bytes=1, status=status, chunk_count=0))
        self.db.commit()
        client = self.client('bob')
        path = f'/api/projects/{project.id}/memory-space/documents'
        first = client.get(path + '?q=match&status=indexed&source=upload&limit=1').json()
        second = client.get(path + '?q=match&status=indexed&source=upload&limit=1&offset=1').json()
        self.assertEqual(first['total'], 2)
        self.assertEqual(second['total'], 2)
        self.assertNotEqual(first['documents'][0]['id'], second['documents'][0]['id'])
        self.assertEqual(client.get(path + '?q=100%25').json()['total'], 1)
        self.assertEqual(client.get(path + '?q=match&source=run').json()['total'], 0)
        self.assertEqual(client.get(path + '?source=invalid').status_code, 422)
        self.assertEqual(client.get(path + '?q=match&status=failed').json()['total'], 1)
        self.db.add(MemorySpaceEntry(memory_space_id=space.id, owner_id='alice', title='Match text', content='Full original text'))
        self.db.commit()
        merged = client.get(path + '?include_entries=true&q=match&limit=2').json()
        next_page = client.get(path + '?include_entries=true&q=match&limit=2&offset=2').json()
        self.assertEqual(merged['total'], 4)
        ids = [row['id'] for row in merged['documents'] + next_page['documents']]
        self.assertEqual(len(set(ids)), 4)
        text_rows = client.get(path + '?include_entries=true&material_type=text').json()
        self.assertEqual(text_rows['total'], 1)
        self.assertEqual(text_rows['documents'][0]['content'], 'Full original text')
        self.assertEqual(client.get(path + '?include_entries=true&material_type=file').json()['total'], 5)
        self.assertEqual(client.get(path + '?include_entries=true&source=upload&material_type=text').json()['total'], 0)
        space.visibility = 'private'
        self.db.commit()
        self.assertEqual(client.get(path + '?include_entries=true').status_code, 404)
