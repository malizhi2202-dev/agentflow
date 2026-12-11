import unittest
from services.execution_resources import effects_conflict


class ExecutionEffectTests(unittest.TestCase):
    def test_only_proven_single_subdirectory_can_narrow_cli_write_boundary(self):
        from services.execution_resources import bounded_write_directory
        self.assertEqual(bounded_write_directory([
            {'kind':'file','scope':['backend/main.py'],'access':'write'},
            {'kind':'file','scope':['backend/tests/test_api.py'],'access':'write'}]), 'backend')
        self.assertIsNone(bounded_write_directory([
            {'kind':'file','scope':['backend/main.py'],'access':'write'},
            {'kind':'file','scope':['README.md'],'access':'write'}]))
        self.assertIsNone(bounded_write_directory([]))
        self.assertIsNone(bounded_write_directory([{'kind':'file','scope':['../outside.py'],'access':'write'}]))

    def test_file_and_variable_writes_share_a_file_boundary(self):
        file = {'kind':'file','scope':['src/config.py'],'access':'write'}
        variable = {'kind':'symbol','scope':['src/config.py','MAX_WORKERS'],'access':'write'}
        self.assertTrue(effects_conflict(file, variable))
        self.assertFalse(effects_conflict(file, dict(file, scope=['src/other.py'])))

    def test_table_delete_conflicts_with_row_write_but_other_tables_do_not(self):
        delete = {'kind':'database','scope':['primary','app','users'],'access':'delete'}
        write = {'kind':'database','scope':['primary','app','users','row:42'],'access':'write'}
        self.assertTrue(effects_conflict(delete, write))
        self.assertFalse(effects_conflict(delete, dict(write, scope=['primary','app','roles','row:42'])))

    def test_cache_delete_add_and_namespace_flush_conflict(self):
        add = {'kind':'cache','scope':['redis-local','sessions','user:42'],'access':'write'}
        self.assertTrue(effects_conflict(add, dict(add, access='delete')))
        self.assertTrue(effects_conflict(add, dict(add, scope=['redis-local','sessions'], access='delete')))
        self.assertFalse(effects_conflict(add, dict(add, scope=['redis-local','sessions','user:43'])))

    def test_reads_share_but_delete_blocks_read_and_unknown_is_exclusive(self):
        read = {'kind':'cache','scope':['local','ns','key'],'access':'read'}
        self.assertFalse(effects_conflict(read, read))
        self.assertTrue(effects_conflict(read, dict(read, access='delete')))
        self.assertTrue(effects_conflict(read, {'kind':'unknown','scope':[],'access':'write'}))
