"""A swarm deadline must reach the transport that owns the blocking request."""
from types import ModuleType, SimpleNamespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import httpx

from services.llm_providers import (
    AnthropicProvider, CodexProvider, DeepSeekProvider, GeminiProvider,
    HermesProvider, OllamaProvider, OpenAIProvider,
)


class SwarmProviderDeadlineTests(unittest.TestCase):
    messages = [{"role": "user", "content": "timeout"}]

    def _http_provider(self, provider):
        client = MagicMock()
        client.__enter__.return_value = client
        client.post.return_value.json.return_value = {
            "choices": [{"message": {"content": "bounded"}}], "usage": {},
        }
        with patch("services.llm_providers.httpx.Client", return_value=client) as factory:
            provider.chat(self.messages, "", "model", timeout_seconds=1.25)
        timeout = factory.call_args.kwargs["timeout"]
        self.assertEqual(timeout, httpx.Timeout(1.25))

    def test_openai_compatible_http_providers_apply_remaining_deadline(self):
        for provider in (OpenAIProvider(), OllamaProvider(), HermesProvider(),
                         DeepSeekProvider(), CodexProvider()):
            with self.subTest(provider=type(provider).__name__):
                self._http_provider(provider)

    def test_anthropic_sdk_applies_remaining_deadline(self):
        response = SimpleNamespace(
            content=[SimpleNamespace(text="bounded")],
            usage=SimpleNamespace(input_tokens=2, output_tokens=1),
        )
        client = MagicMock()
        client.messages.create.return_value = response
        with patch("anthropic.Anthropic", return_value=client) as factory:
            AnthropicProvider().chat(self.messages, "key", "model", timeout_seconds=1.25)
        self.assertEqual(factory.call_args.kwargs["timeout"], 1.25)
        self.assertEqual(factory.call_args.kwargs["max_retries"], 0)

    def test_gemini_sdk_applies_remaining_deadline_to_request(self):
        session = MagicMock()
        session.send_message.return_value = SimpleNamespace(
            text="bounded",
            usage_metadata=SimpleNamespace(
                prompt_token_count=2, candidates_token_count=1, total_token_count=3),
        )
        model = MagicMock()
        model.start_chat.return_value = session
        fake_genai = ModuleType("google.generativeai")
        fake_genai.configure = MagicMock()
        fake_genai.GenerativeModel = MagicMock(return_value=model)
        fake_google = ModuleType("google")
        fake_google.__path__ = []
        with patch.dict(sys.modules, {"google": fake_google,
                                      "google.generativeai": fake_genai}):
            GeminiProvider().chat(self.messages, "key", "model", timeout_seconds=1.25)
        self.assertEqual(session.send_message.call_args.kwargs["request_options"],
                         {"timeout": 1.25, "retry": None})

    def test_timeout_is_capped_to_provider_default(self):
        client = MagicMock()
        client.__enter__.return_value = client
        client.post.return_value.json.return_value = {
            "choices": [{"message": {"content": "bounded"}}], "usage": {},
        }
        with patch("services.llm_providers.httpx.Client", return_value=client) as factory:
            OpenAIProvider().chat(self.messages, "", "model", timeout_seconds=600)
        self.assertEqual(factory.call_args.kwargs["timeout"], httpx.Timeout(60.0))

    def test_http_transport_aborts_waiting_for_a_slow_provider_response(self):
        class SlowHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                time.sleep(1.5)
                body = b'{"choices":[{"message":{"content":"late"}}],"usage":{}}'
                try:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        start = time.monotonic()
        try:
            with patch.object(OpenAIProvider, "BASE_URL",
                              f"http://127.0.0.1:{server.server_port}/v1"), \
                 self.assertRaises(httpx.ReadTimeout):
                OpenAIProvider().chat(self.messages, "", "model", timeout_seconds=.1)
            self.assertLess(time.monotonic() - start, 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=1)


if __name__ == "__main__":
    unittest.main()
