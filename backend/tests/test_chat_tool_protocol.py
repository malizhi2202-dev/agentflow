"""Malformed tool requests must never be presented as successful answers."""
import unittest
from services.chat_service import _tool_call, _with_selected_workspace


class ChatToolProtocolTests(unittest.TestCase):
    def test_plain_answers_are_not_tool_requests(self):
        self.assertIsNone(_tool_call('42'))
        self.assertIsNone(_tool_call('{"result":"42"}'))

    def test_complete_request_is_parsed(self):
        self.assertEqual(_tool_call('{"tool_call":{"name":"list_tasks","arguments":{}}}'), ('list_tasks', {}))

    def test_malformed_tool_envelopes_are_errors(self):
        for reply in ('{"tool_call":{},"result":"42"}', '{"tool_call":{}}',
                      '{"tool_call":{"name":"","arguments":{}}}',
                      '{"tool_call":{"name":"list_tasks","arguments":[]}}'):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                _tool_call(reply)

    def test_tool_execution_uses_selected_workspace_without_trusting_other_actor(self):
        account = {"id": "alice", "role": "member"}
        selected = _with_selected_workspace(account, {"id": "alice", "workspace_id": 42}, "alice")
        self.assertEqual(selected["workspace_id"], 42)
        self.assertNotIn("workspace_id", account)
        self.assertEqual(_with_selected_workspace(account, {"id": "bob", "workspace_id": 42}, "alice"), account)
