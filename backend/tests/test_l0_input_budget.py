"""Model adapter must never silently truncate evidence."""
import unittest
from unittest.mock import Mock
from services.l0_llm_extractor import build_extractor

class TestL0InputBudget(unittest.TestCase):
    def test_oversized_input_is_rejected_before_provider_call(self):
        provider = Mock()
        extractor = build_extractor(provider=provider)
        with self.assertRaisesRegex(ValueError, "8000"):
            extractor(["x" * 8001])
        provider.chat.assert_not_called()

    def test_exact_budget_is_sent_intact(self):
        provider = Mock()
        provider.chat.return_value = ("[]", {})
        extractor = build_extractor(provider=provider)
        self.assertEqual(extractor(["x" * 8000]), [])
        self.assertEqual(provider.chat.call_args.args[0][1]["content"], "x" * 8000)
