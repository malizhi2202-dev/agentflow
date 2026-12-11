from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class WorkspaceInheritanceTests(unittest.TestCase):
    def test_recovery_tool_has_bounded_long_timeout_while_ordinary_tools_keep_short_timeout(self):
        from tests.test_runtime_executor_client import executor
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{}'
        with patch.object(executor.urllib.request, 'urlopen', return_value=response) as request:
            executor.post_json('http://localhost', '/api/executor/runs/test/tools',
                {'name':'project_runtime','arguments':{'action':'repair_permissions'}}, {})
            self.assertEqual(request.call_args.kwargs['timeout'], 180)
            executor.post_json('http://localhost', '/api/executor/runs/test/tools',
                {'name':'get_task','arguments':{'task_id':1}}, {})
            self.assertEqual(request.call_args.kwargs['timeout'], 10)

    def test_failed_swap_rolls_original_entries_back(self):
        import os
        from services.workspace_inheritance import rehome_workspace
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); workspace = root / 'project'; workspace.mkdir()
            (workspace / 'source.py').write_bytes(b'original-agent-source')
            replace = os.replace
            def fail_install(source, target):
                if '.acl-stage-' in str(source):
                    raise PermissionError('simulated locked target')
                return replace(source, target)
            with patch('services.workspace_inheritance._copy_root_acl'), patch('os.replace', side_effect=fail_install):
                with self.assertRaises(PermissionError):
                    rehome_workspace(workspace, root)
            self.assertEqual((workspace / 'source.py').read_bytes(), b'original-agent-source')

    def test_rehomes_identical_bytes_and_keeps_original_backup(self):
        from services.workspace_inheritance import rehome_workspace
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); workspace = root / 'project'; workspace.mkdir()
            (workspace / 'frontend').mkdir()
            (workspace / 'frontend/main.jsx').write_bytes(b'agent-authored-code\x00')
            with patch('services.workspace_inheritance._copy_root_acl'):
                result = rehome_workspace(workspace, root)
            self.assertEqual((workspace / 'frontend/main.jsx').read_bytes(), b'agent-authored-code\x00')
            self.assertEqual((Path(result['backup']) / 'frontend/main.jsx').read_bytes(), b'agent-authored-code\x00')
            self.assertEqual(result['files_verified'], 1)

    def test_reapplies_existing_acl_without_adding_principals_or_permissions(self):
        from services import workspace_inheritance as service
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / 'project'; workspace.mkdir()
            with patch.object(service, '_read_acl', return_value=(b'existing-acl', 123, 456)), \
                    patch.object(service, '_apply_acl') as apply, patch.object(service, '_free_acl') as free:
                service.refresh_inheritance(workspace, root)
                service.refresh_inheritance(workspace, root)
                apply.assert_called_once_with(str(workspace.resolve()), 123)
                self.assertEqual(free.call_count, 2)

    def test_refuses_paths_outside_project_root_before_reading_permissions(self):
        from services import workspace_inheritance as service
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            with patch.object(service, '_read_acl') as read:
                with self.assertRaises(ValueError):
                    service.refresh_inheritance(Path(outside), Path(directory))
                read.assert_not_called()
