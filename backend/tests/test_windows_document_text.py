import os
import tempfile
import unittest

from services.document_ingestion import DocumentParseError, extract_document


@unittest.skipUnless(os.name == 'nt', 'Windows bounded text path')
class WindowsDocumentTextTests(unittest.TestCase):
    def parse(self, data, **kwargs):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'input.md')
            with open(path, 'wb') as stream:
                stream.write(data)
            return extract_document(path, '.md', **kwargs)

    def test_utf8_text_has_content_and_locations(self):
        result = self.parse('你好\nEvidence'.encode('utf-8'))
        self.assertEqual(result['coverage'], 'text_only')
        self.assertTrue(result['segments'])
        self.assertIn('你好', str(result['segments']))
        self.assertIn('location', result['segments'][0])

    def test_invalid_utf8_is_rejected(self):
        with self.assertRaises(DocumentParseError) as caught:
            self.parse(b'\xff\xfe')
        self.assertEqual(caught.exception.code, 'invalid_encoding')

    def test_text_limit_is_not_bypassed(self):
        with self.assertRaises(DocumentParseError) as caught:
            self.parse(b'long text', limits={'text_chars': 2})
        self.assertEqual(caught.exception.code, 'limit_exceeded')
