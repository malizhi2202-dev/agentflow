import tempfile
import unittest
from pathlib import Path
from runtime_workspace import scoped_execution_directory, WorkspaceError


class ScopedExecutionDirectoryTests(unittest.TestCase):
    def test_scope_is_real_child_directory_and_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            self.assertEqual(scoped_execution_directory(root,'backend'),root/'backend')
            self.assertTrue((root/'backend').is_dir())
            for scope in ('..','../other','C:\\outside','backend/sub',''):
                with self.assertRaises(WorkspaceError):
                    scoped_execution_directory(root,scope)
            (root/'file').write_text('fixture')
            with self.assertRaises(WorkspaceError):
                scoped_execution_directory(root,'file')
