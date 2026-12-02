"""The model must know which uploaded text is partial and where it came from."""
import unittest

from services.group_material_prompt import MaterialError, build_document_material


class GroupMaterialPromptTests(unittest.TestCase):
    def test_md_lines_keep_source_and_partial_gap(self):
        parsed = {'status': 'partial', 'format': 'md', 'coverage': 'text_only',
            'source': {'attachment_id': 'a' * 36, 'sha256': 'b' * 64, 'filename': 'notes.md'},
            'segments': [{'text': '第一段', 'location': {'attachment_id': 'a' * 36,
                'line_start': 3, 'line_end': 3}}],
            'gaps': [{'code': 'non_body_content_not_parsed',
                'location': {'attachment_id': 'a' * 36, 'part': 'header'}}]}
        result = build_document_material(parsed)
        self.assertEqual(result['coverage'], 'partial')
        self.assertIn('第一段', result['text'])
        self.assertIn('line_start', result['text'])
        self.assertIn('未完整解析', result['text'])
        self.assertIn('"part":"header"', result['text'])
        self.assertEqual(result['source_sha256'], 'b' * 64)

    def test_scanned_pdf_without_text_is_not_claimed_analyzed(self):
        parsed = {'status': 'empty', 'format': 'pdf', 'coverage': 'text_only',
            'source': {'attachment_id': 'a' * 36, 'sha256': 'b' * 64, 'filename': 'scan.pdf'},
            'segments': [], 'gaps': [{'code': 'page_requires_vision',
                'location': {'attachment_id': 'a' * 36, 'page': 1}}]}
        result = build_document_material(parsed)
        self.assertEqual(result['coverage'], 'requires_vision')
        self.assertFalse(result['executable_text'])
        self.assertIn('"page":1', result['text'])

    def test_long_text_is_bounded_and_marked_partial(self):
        parsed = {'status': 'complete', 'format': 'txt', 'coverage': 'text_only',
            'source': {'attachment_id': 'a' * 36, 'sha256': 'b' * 64, 'filename': 'long.txt'},
            'segments': [{'text': '汉' * 10000,
                'location': {'attachment_id': 'a' * 36, 'line_start': 1, 'line_end': 1}}], 'gaps': []}
        result = build_document_material(parsed, max_bytes=2048)
        self.assertLessEqual(len(result['text'].encode()), 2048)
        self.assertEqual(result['coverage'], 'partial')
        self.assertGreater(result['omitted_chars'], 0)
        self.assertIn('截断', result['text'])

    def test_rejects_mismatched_attachment_reference(self):
        parsed = {'status': 'complete', 'format': 'md', 'coverage': 'text_only',
            'source': {'attachment_id': 'a' * 36, 'sha256': 'b' * 64, 'filename': 'notes.md'},
            'segments': [{'text': 'secret', 'location': {'attachment_id': 'c' * 36,
                'line_start': 1}}], 'gaps': []}
        with self.assertRaises(MaterialError):
            build_document_material(parsed)


if __name__ == '__main__':
    unittest.main()
