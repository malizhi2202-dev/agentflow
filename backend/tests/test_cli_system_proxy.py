import unittest
from unittest.mock import patch
from services.cli_environment import build_cli_child_env


class TestSystemProxy(unittest.TestCase):
    def test_windows_system_proxy_is_used_when_process_has_no_explicit_proxy(self):
        with patch('services.cli_environment.os.name', 'nt'), \
             patch('urllib.request.getproxies_registry', return_value={'https':'http://127.0.0.1:10808','http':'http://127.0.0.1:10808'}, create=True):
            child = build_cli_child_env({'PATH':'bin', 'DATABASE_URL':'must-not-leak'})
        self.assertEqual(child.get('HTTPS_PROXY'), 'http://127.0.0.1:10808')
        self.assertEqual(child.get('HTTP_PROXY'), 'http://127.0.0.1:10808')
        self.assertNotIn('DATABASE_URL', child)

    def test_explicit_proxy_settings_win(self):
        with patch('services.cli_environment.os.name', 'nt'), \
             patch('urllib.request.getproxies_registry', return_value={'https':'http://system:8080'}, create=True):
            child = build_cli_child_env({'HTTPS_PROXY':'http://chosen:1234', 'NO_PROXY':'127.0.0.1'})
        self.assertEqual(child['HTTPS_PROXY'], 'http://chosen:1234')
        self.assertEqual(child['NO_PROXY'], '127.0.0.1')
