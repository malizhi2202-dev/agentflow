import json
import unittest
from unittest.mock import MagicMock, patch

from services.adapters.telegram import TelegramAdapter


class TelegramConnectionProbeTests(unittest.TestCase):
    def test_probe_uses_get_me_with_bounded_timeout(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "ok": True, "result": {"id": 123, "is_bot": True, "username": "test_bot"}
        }).encode()
        with patch("services.adapters.telegram.urllib.request.urlopen", return_value=response) as send:
            TelegramAdapter().check_connection({"bot_token": "123:secret-token"})
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.telegram.org/bot123:secret-token/getMe")
        self.assertEqual(send.call_args.kwargs["timeout"], 5)

    def test_invalid_or_malformed_remote_responses_are_not_success(self):
        for payload in ({"ok": False}, {"ok": True}, {"ok": True, "result": {"is_bot": False}}, []):
            with self.subTest(payload=payload):
                response = MagicMock()
                response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
                with patch("services.adapters.telegram.urllib.request.urlopen", return_value=response), self.assertRaises(ValueError):
                    TelegramAdapter().check_connection({"bot_token": "123:secret-token"})

    def test_transport_failure_does_not_expose_token(self):
        with patch("services.adapters.telegram.urllib.request.urlopen", side_effect=OSError("123:secret-token")):
            with self.assertRaises(ValueError) as caught:
                TelegramAdapter().check_connection({"bot_token": "123:secret-token"})
        self.assertNotIn("secret-token", str(caught.exception))
