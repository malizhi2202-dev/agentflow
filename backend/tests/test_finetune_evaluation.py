"""Server-side metric contract for decision-model fine-tune evaluation."""
import math
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class FineTuneEvaluationMetricTests(unittest.TestCase):
    def test_bundled_public_benchmark_is_pinned_balanced_and_attributed(self):
        from services.finetune_evaluation import (
            PUBLIC_BENCHMARK_CASES, PUBLIC_BENCHMARK_VERSION,
        )

        self.assertEqual(PUBLIC_BENCHMARK_VERSION, "boolq-validation-64-v1")
        self.assertEqual(len(PUBLIC_BENCHMARK_CASES), 64)
        self.assertEqual(sum(case["expected"] == "yes" for case in PUBLIC_BENCHMARK_CASES), 32)
        self.assertEqual(sum(case["expected"] == "no" for case in PUBLIC_BENCHMARK_CASES), 32)
        self.assertTrue(all(case["id"].startswith("boolq-dev-") for case in PUBLIC_BENCHMARK_CASES))

    def test_compute_metrics_reports_accuracy_ece_and_baseline_agreement(self):
        from services.finetune_evaluation import compute_metrics

        cases = [
            {"id": "a", "expected": "yes", "options": {"yes": "Yes", "no": "No"}, "prompt": "a"},
            {"id": "b", "expected": "no", "options": {"yes": "Yes", "no": "No"}, "prompt": "b"},
            {"id": "c", "expected": "yes", "options": {"yes": "Yes", "no": "No"}, "prompt": "c"},
            {"id": "d", "expected": "no", "options": {"yes": "Yes", "no": "No"}, "prompt": "d"},
        ]
        candidate = {
            "a": {"yes": 0.9, "no": 0.1},
            "b": {"yes": 0.2, "no": 0.8},
            "c": {"yes": 0.6, "no": 0.4},
            "d": {"yes": 0.6, "no": 0.4},
        }
        baseline = {"a": "yes", "b": "yes", "c": "yes", "d": "no"}

        result = compute_metrics(cases, candidate, baseline)

        self.assertEqual(result["sample_count"], 4)
        self.assertEqual(result["correct_count"], 3)
        self.assertEqual(result["accuracy"], 75.0)
        self.assertAlmostEqual(result["ece"], 0.125)
        self.assertEqual(result["baseline_agreement"], 50.0)
        self.assertEqual(len(result["bins"]), 10)

    def test_invalid_or_missing_probability_distributions_are_rejected(self):
        from services.finetune_evaluation import EvaluationInvalid, validate_probabilities

        for distribution in (
            {"yes": 0.8},
            {"yes": 0.5, "no": 0.5, "other": 0},
            {"yes": math.nan, "no": 0.2},
            {"yes": -0.1, "no": 1.1},
        ):
            with self.subTest(distribution=distribution), self.assertRaises(EvaluationInvalid):
                validate_probabilities(distribution, ["yes", "no"])

    def test_empty_benchmark_is_rejected(self):
        from services.finetune_evaluation import EvaluationInvalid, compute_metrics

        with self.assertRaises(EvaluationInvalid):
            compute_metrics([], {}, {})

    def test_model_child_environment_names_api_model_and_drops_database_secrets(self):
        from services.finetune_evaluation import _child_environment

        with patch.dict(os.environ, {"DATABASE_URL": "mysql://secret", "API_MODEL_NAME": "wrong",
                                     "HF_TOKEN": "model-access"}, clear=True):
            child = _child_environment("random-key")
        self.assertEqual(child["API_MODEL_NAME"], "default")
        self.assertEqual(child["API_KEY"], "random-key")
        self.assertNotIn("DATABASE_URL", child)
        self.assertNotIn("API_MODEL_NAME", os.environ)


if __name__ == "__main__":
    unittest.main()
