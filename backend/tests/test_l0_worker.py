import asyncio
import threading
import unittest
from unittest.mock import patch, MagicMock


class TestL0Worker(unittest.IsolatedAsyncioTestCase):
    async def test_tick_owns_session_in_worker_thread(self):
        import main
        thread = threading.get_ident()
        seen = []
        session = MagicMock()
        session.__enter__.return_value = session
        def factory():
            seen.append(threading.get_ident())
            return session
        with patch('database.SessionLocal', side_effect=factory), \
             patch('services.l0_job.tick', return_value={'created': 1}) as tick:
            result = await main._l0_extract_once()
        self.assertEqual(result, {'created': 1})
        self.assertNotEqual(seen, [thread])
        tick.assert_called_once_with(session)
        session.__exit__.assert_called_once()


class TestInferenceTools(unittest.TestCase):
    def test_cli_uses_its_reported_default_when_no_model_was_selected(self):
        from services.l0_llm_extractor import configured
        with patch('config.RSI_EXTRACTOR_PROVIDER', 'cli'), patch('config.RSI_EXTRACTOR_RUNTIME', 'codex'), \
             patch('config.RSI_EXTRACTOR_MODEL', ''):
            self.assertTrue(configured())

    def test_codex_extraction_has_no_shell_browser_or_connector_tools(self):
        from services.cli_provider import CliProvider
        seen = []
        def runner(argv, timeout):
            seen.extend(argv)
            return 0, '{"type":"item.completed","item":{"type":"agent_message","text":"[]"}}', ''
        provider = CliProvider(kind='codex', runner=runner, inference_only=True)
        provider.chat([{'role':'user', 'content':'extract'}], '', 'm')
        for feature in ('shell_tool', 'unified_exec', 'apps', 'browser_use', 'computer_use', 'view_image', 'multi_agent_v2'):
            self.assertIn(f'features.{feature}=false', seen)
        self.assertIn('web_search="disabled"', seen)
