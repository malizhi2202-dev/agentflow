import unittest
from unittest.mock import MagicMock, patch
from services.llm_providers import OpenAIProvider, OllamaProvider


class ProviderUsageModelTests(unittest.TestCase):
    def test_cli_missing_usage_is_not_reported_as_zero(self):
        from services.cli_provider import codex_usage,claude_usage
        self.assertEqual(codex_usage(''),{})
        self.assertEqual(claude_usage('{"type":"result","result":"ok"}'),{})
    def test_codex_runtime_header_reports_model_without_capturing_other_headers(self):
        import json
        from services.cli_provider import CliProvider
        output='\n'.join([json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'ok'}}),
            json.dumps({'type':'turn.completed','usage':{'input_tokens':2,'output_tokens':1}})])
        runner=lambda *args: (0,output,'model: runtime-model-v2\nsecret: example-private-value\n')
        _,usage=CliProvider('codex',runner=runner).chat([], '', '')
        self.assertEqual(usage['model'],'runtime-model-v2')
        self.assertEqual(usage['model_source'],'runtime')
        self.assertNotIn('example-private-value',str(usage))

    def test_response_model_is_retained_in_plain_and_tool_calls(self):
        for native in (False, True):
            with self.subTest(native=native):
                client=MagicMock()
                client.__enter__.return_value=client
                client.post.return_value.json.return_value={
                    'model':'actual-v2','choices':[{'message':{'content':'answer'}}],
                    'usage':{'prompt_tokens':2,'completion_tokens':1,'total_tokens':3}}
                with patch('services.llm_providers.httpx.Client',return_value=client):
                    if native:
                        _,usage=OllamaProvider().chat_with_tools([], '', 'requested', {}, [])
                    else:
                        _,usage=OpenAIProvider().chat([], '', 'requested')
                self.assertEqual(usage['model'],'actual-v2')
                self.assertEqual(usage['total_tokens'],3)
