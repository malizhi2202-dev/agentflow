import tempfile
import unittest
from pathlib import Path
from runtime_workspace import LocalDirectoryLock


class WriteScopeLockTests(unittest.TestCase):
    def test_nested_paths_conflict_but_unrelated_projects_overlap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first_path, nested_path, other_path = root/'app', root/'app'/'src', root/'other'
            nested_path.mkdir(parents=True)
            other_path.mkdir()
            first = LocalDirectoryLock(first_path, root/'locks')
            nested = LocalDirectoryLock(nested_path, root/'locks')
            other = LocalDirectoryLock(other_path, root/'locks')
            try:
                self.assertTrue(first.try_acquire())
                self.assertFalse(nested.try_acquire())
                self.assertTrue(other.try_acquire())
                first.release()
                self.assertTrue(nested.try_acquire())
            finally:
                first.release()
                nested.release()
                other.release()
