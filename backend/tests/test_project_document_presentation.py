import unittest
from types import SimpleNamespace
from services.project_document_presentation import document_metadata

class ProjectDocumentPresentationTests(unittest.TestCase):
    def test_generated_and_uploaded_category_metadata(self):
        project = SimpleNamespace(file_path='project-source://8/project/8', description='{"kind":"project","id":8,"version":"abc"}')
        assert document_metadata(project) == dict(category='summary', source_kind='project', source_id=8, version='abc')
        project.description = '{"kind":"run","id":21}'
        assert document_metadata(project)['category'] == 'summary'
        project.description = '{"kind":"file","id":4}'
        assert document_metadata(project)['category'] == 'code'
        project.description = '{"kind":"file","path":"src/main.jsx","sha256":"actual-hash"}'
        assert document_metadata(project)['version'] == 'actual-hash'
        project.file_path = 'C:/private/uploads/doc.md'
        assert document_metadata(project)['category'] == 'external'
        assert document_metadata(project)['source_id'] is None
