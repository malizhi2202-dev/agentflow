"""Standalone CLI transport must not reuse a parent desktop chat's runtime."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from runtime_executor import build_child_env
from services.cli_environment import build_cli_child_env


class StandaloneCliEnvironmentTests(unittest.TestCase):
    def test_app_transport_and_database_secrets_are_removed(self):
        source = {'PATH': 'local-path', 'CODEX_HOME': 'local-auth-directory',
            'CODEX_APP_RUNTIME_CLI_PATH': 'parent-chat-service',
            'CODEX_WINDOWS_REGISTERED_CORE': 'parent-registered-core',
            'CODEX_PERMISSION_PROFILE': 'parent-chat-profile',
            'DATABASE_URL': 'private-database',
            'AF_RUNTIME_CODEX_SANDBOX': 'workspace-write'}
        for child in (build_cli_child_env(source), build_child_env('codex', source)):
            self.assertNotIn('DATABASE_URL', child)
            self.assertNotIn('CODEX_APP_RUNTIME_CLI_PATH', child)
            self.assertNotIn('CODEX_WINDOWS_REGISTERED_CORE', child)
            self.assertNotIn('CODEX_PERMISSION_PROFILE', child)
            self.assertEqual(child['CODEX_HOME'], source['CODEX_HOME'])
            self.assertEqual(child['AF_RUNTIME_CODEX_SANDBOX'], 'workspace-write')
        self.assertIn('CODEX_PERMISSION_PROFILE', source)
