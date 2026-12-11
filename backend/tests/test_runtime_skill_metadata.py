import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC=importlib.util.spec_from_file_location('skill_metadata',Path(__file__).resolve().parents[2]/'scripts'/'runtime_local_skills.py')
skills=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(skills)

class MetadataTests(unittest.TestCase):
    def metadata(self,frontmatter):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'SKILL.md'
            path.write_text('---\n'+frontmatter+'\n---\nSECRET BODY MUST NOT APPEAR',encoding='utf-8')
            return skills._metadata(path)

    def test_common_block_scalars_and_chomping(self):
        for marker,expected in [('>','First line second line\n'),('>-','First line second line'),('|','First line\nsecond line\n'),('|-','First line\nsecond line')]:
            with self.subTest(marker=marker):
                name,description=self.metadata('name: Test\ndescription: '+marker+'\n  First line\n  second line\nother: ignored')
                self.assertEqual(name,'Test')
                self.assertEqual(description,expected)

    def test_quotes_and_nested_fields(self):
        name,description=self.metadata("name: 'Reviewer''s tool'\ndescription: \"A \\\"quoted\\\" description\\nnext\"\nmetadata:\n  description: nested")
        self.assertEqual(name,"Reviewer's tool")
        self.assertEqual(description,'A "quoted" description\nnext')

    def test_folded_paragraph_and_metadata_limits(self):
        _,description=self.metadata('description: >-\n  First paragraph\n\n  Second paragraph')
        self.assertEqual(description,'First paragraph\nSecond paragraph')
        name,description=self.metadata('name: '+ 'n'*200+'\ndescription: |-\n  '+'d'*1500)
        self.assertEqual(len(name),128)
        self.assertEqual(len(description),1000)
