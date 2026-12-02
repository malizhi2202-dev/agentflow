"""Local fine-tuning preflight reports real hardware and engine availability."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class FineTuneRuntimePreflightTests(unittest.TestCase):
    def test_nvidia_memory_and_configured_cli_enable_training(self):
        from services.finetune_runtime import preflight

        with patch("services.finetune_runtime.platform.system", return_value="Linux"), \
             patch("services.finetune_runtime.subprocess.run", return_value=type(
                 "Result", (), {"returncode": 0, "stdout": "8192\n"})()), \
             patch.dict(os.environ, {"AGENTFLOW_LLAMFACTORY_CLI": "/opt/llama/llamafactory-cli"}), \
             patch("services.finetune_runtime.os.path.isfile", return_value=True), \
             patch("services.finetune_runtime.os.access", return_value=True):
            result = preflight()

        self.assertTrue(result["hardware_ok"])
        self.assertTrue(result["engine_available"])
        self.assertTrue(result["prerequisites_met"])
        self.assertEqual(result["gpu_vram_gb"], 8.0)

    def test_missing_hardware_and_cli_explain_both_blockers(self):
        from services.finetune_runtime import preflight

        with patch("services.finetune_runtime.platform.system", return_value="Linux"), \
             patch("services.finetune_runtime.subprocess.run", side_effect=FileNotFoundError), \
             patch.dict(os.environ, {}, clear=True), \
             patch("services.finetune_runtime.shutil.which", return_value=None):
            result = preflight()

        self.assertFalse(result["hardware_ok"])
        self.assertFalse(result["engine_available"])
        self.assertFalse(result["prerequisites_met"])
        self.assertIn("8GB", " ".join(result["reasons"]))
        self.assertIn("LLaMA-Factory", " ".join(result["reasons"]))

    def test_apple_unified_memory_threshold_is_sixteen_gigabytes(self):
        from services.finetune_runtime import preflight

        with patch("services.finetune_runtime.platform.system", return_value="Darwin"), \
             patch("services.finetune_runtime.subprocess.run", return_value=type(
                 "Result", (), {"returncode": 0, "stdout": "17179869184\n"})()), \
             patch.dict(os.environ, {}, clear=True), \
             patch("services.finetune_runtime.shutil.which", return_value="/usr/local/bin/llamafactory-cli"):
            result = preflight()

        self.assertEqual(result["unified_memory_gb"], 16.0)
        self.assertTrue(result["hardware_ok"])
        self.assertTrue(result["engine_available"])
        self.assertTrue(result["prerequisites_met"])

    def test_base_model_accepts_model_ids_and_only_local_paths_inside_model_root(self):
        from services.finetune_runtime import validate_base_model

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "models"
            allowed = root / "Qwen" / "Qwen3.5-2B"
            allowed.mkdir(parents=True)
            with patch.dict(os.environ, {"AGENTFLOW_MODEL_ROOT": str(root)}):
                self.assertEqual(validate_base_model("Qwen/Qwen3.5-2B"), "Qwen/Qwen3.5-2B")
                self.assertEqual(validate_base_model(str(allowed)), str(allowed))
                self.assertIsNone(validate_base_model("/etc"))
                self.assertIsNone(validate_base_model("https://example.com/model"))


if __name__ == "__main__":
    unittest.main()
