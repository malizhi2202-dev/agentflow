"""Native function messages must retain IDs, arguments and tool result roles."""
import unittest
from unittest.mock import MagicMock, patch
from services.llm_providers import OllamaProvider


class NativeToolProviderTests(unittest.TestCase):
    def call(self, message, **extra):
        client = MagicMock()
        client.__enter__.return_value = client
        client.post.return_value.json.return_value = {'choices': [{'message': message, **extra}], 'usage': {'total_tokens': 12}}
        tools = [{'type': 'function', 'function': {'name': 'get_task', 'parameters': {'type': 'object'}}}]
        with patch('services.llm_providers.httpx.Client', return_value=client):
            reply, usage = OllamaProvider().chat_with_tools(
                [{'role': 'user', 'content': '查看任务1'}], '', 'qwen2.5:3b', {}, tools)
        return reply, usage, client.post.call_args.kwargs['json']

    def test_native_calls_are_not_lost_when_content_is_null(self):
        reply, usage, payload = self.call({'content': None, 'tool_calls': [
            {'id': 'call_1', 'type': 'function', 'function': {'name': 'get_task', 'arguments': '{"task_id":1}'}}]})
        self.assertEqual(reply, '')
        self.assertEqual(usage['tool_calls'][0]['id'], 'call_1')
        self.assertEqual(payload['tools'][0]['function']['name'], 'get_task')
        self.assertEqual(payload['tool_choice'], 'auto')

    def test_budget_forwarded_before_generation_and_stricter_cap_kept(self):
        from services.llm_providers import OpenAIProvider, _bounded_payload
        from services.token_budgets import _execution_budget, BudgetDenied
        policy = dict(output_tokens=6000, remaining_tokens=3500, loop_tokens=4000)
        token = _execution_budget.set(policy)
        try:
            _, _, payload = self.call({'content': 'ok'})
            self.assertEqual(payload['max_tokens'], 3500)
            provider = OpenAIProvider()
            self.assertEqual(_bounded_payload(provider, {'max_tokens': 500}),
                             {'max_completion_tokens': 500})
            policy['remaining_tokens'] = 0
            with self.assertRaises(BudgetDenied):
                self.call({'content':'must not call'})
        finally:
            _execution_budget.reset(token)

    def test_malformed_native_arguments_are_rejected(self):
        with self.assertRaises(ValueError):
            self.call({'content': None, 'tool_calls': [
                {'id': 'call_1', 'type': 'function', 'function': {'name': 'get_task', 'arguments': '[]'}}]})

    def test_truncated_generation_is_not_successful(self):
        with self.assertRaises(ValueError):
            self.call({'content': 'unfinished'}, finish_reason='length')

    def test_workspace_function_schemas_declare_required_arguments(self):
        from services.agent_chat_tools import capabilities
        with patch('services.agent_chat_tools.has_permission', return_value=True):
            catalog = {row['name']: row['parameters'] for row in capabilities({'id': 'alice'})}
        self.assertEqual(catalog['create_project']['required'], ['name'])
        self.assertEqual(catalog['get_task']['required'], ['task_id'])
        self.assertIn('in_review', catalog['set_task_status']['properties']['status']['enum'])
