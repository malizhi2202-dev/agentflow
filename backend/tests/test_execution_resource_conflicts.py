import unittest
from services.execution_resources import paths_overlap, shared_write_conflict


class ResourceConflictTests(unittest.TestCase):
    def test_windows_case_slashes_and_nested_paths(self):
        self.assertTrue(paths_overlap('D:/Work/App', 'd:\\work\\app\\src'))
        self.assertFalse(paths_overlap('D:/Work/App', 'D:/Work/App2'))
        self.assertTrue(paths_overlap('/work/app', '/work/app/src'))

    def test_isolated_worktrees_do_not_block_shared_source(self):
        shared = {'type':'local_directory','url':'D:/app','execution_mode':'in_place'}
        isolated = dict(shared, execution_mode='worktree')
        self.assertTrue(shared_write_conflict([shared], [dict(shared, id=99)]))
        self.assertFalse(shared_write_conflict([shared], [isolated]))
        self.assertFalse(shared_write_conflict([isolated], [isolated]))
