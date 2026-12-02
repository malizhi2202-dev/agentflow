"""Reject malformed arguments before looking up resources or writing data."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from services.agent_chat_tools import _id, execute, ToolDenied


class ChatToolArgumentsTests(unittest.TestCase):
    def test_resource_ids_never_coerce_booleans_or_fractional_numbers(self):
        for value in (True, False, 1.9, 1.0):
            with self.subTest(value=value), self.assertRaises(ToolDenied):
                _id({'task_id': value}, 'task_id')
        self.assertEqual(_id({'task_id': '12'}, 'task_id'), 12)

    def test_invalid_write_arguments_never_reach_write_endpoint(self):
        user = {'id': 'alice', 'role': 'member'}
        for arguments in ({'name': 17}, {'name': 'Valid', 'visibility': 'public'},
                          {'name': 'Valid', 'requirement_raw': {'unexpected': 'object'}}):
            with self.subTest(arguments=arguments), \
                 patch('services.agent_chat_tools.has_permission', return_value=True), \
                 patch('routes.projects_api.api_create_project', return_value={'id': 1, 'name': 'Valid'}) as create:
                with self.assertRaises(ToolDenied):
                    execute('create_project', arguments, user=user, agent=SimpleNamespace(id=1), db=MagicMock())
                create.assert_not_called()
