"""MySQL-backed fine-tuning queue uses the installed CLI without shell expansion."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models.decision import FinetuneBatch  # noqa: E402
from models.domain import Domain  # noqa: E402
from models.agent import Agent  # noqa: E402
from models.conversation import Conversation  # noqa: E402
from models.message import Message  # noqa: E402
from models.finetune_source_consent import FinetuneSourceConsent  # noqa: E402
from models.finetune_training_label import FinetuneTrainingLabel  # noqa: E402
from tests._auth_harness import AuthHarness  # noqa: E402


class FineTuneExecutorTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        self.domain = Domain(name="train", owner_id="alice", finetune_enabled=True)
        self.db.add(self.domain)
        self.db.flush()
        self.batch = FinetuneBatch(
            owner_id="alice", domain_id=self.domain.id, task_name="test train",
            base_model="Qwen/Qwen3.5-2B", dataset_jsonl=(
                '{"messages":[{"role":"user","content":"hello"},'
                '{"role":"assistant","content":"hi"}]}\n'
            ), fingerprint="a" * 64, status="queued",
        )
        self.db.add(self.batch)
        self.db.commit()
        self.db.refresh(self.batch)

    def test_installed_cli_runs_private_lora_job_and_persists_artifact(self):
        from services.finetune_executor import execute_training_batch

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "jobs"
            fake_cli = Path(temporary) / "llamafactory-cli"
            fake_cli.write_text(
                "#!/usr/bin/env python3\n"
                "import json, pathlib, sys\n"
                "import os\n"
                "assert 'DATABASE_URL' not in os.environ\n"
                "text = pathlib.Path(sys.argv[2]).read_text()\n"
                "line = next(v for v in text.splitlines() if v.startswith('output_dir: '))\n"
                "out = pathlib.Path(json.loads(line.split(': ', 1)[1]))\n"
                "out.mkdir(parents=True, exist_ok=True)\n"
                "(out / 'adapter_config.json').write_text('{}')\n"
                "(out / 'adapter_model.safetensors').write_bytes(b'test')\n"
            )
            fake_cli.chmod(0o700)
            ready = {"hardware_ok": True, "engine_available": True,
                     "prerequisites_met": True, "reasons": []}
            with patch.dict(os.environ, {
                "AGENTFLOW_FINETUNE_ROOT": str(root),
                "AGENTFLOW_LLAMFACTORY_CLI": str(fake_cli),
            }), patch("services.finetune_executor.preflight", return_value=ready):
                self.assertTrue(execute_training_batch(self.batch.id, session_factory=self.Session))
            self.db.refresh(self.batch)
            self.assertEqual(self.batch.status, "trained")
            self.assertEqual(self.batch.training_attempts, 1)
            self.assertEqual(self.batch.engine, "llamafactory-cli")
            self.assertTrue(Path(self.batch.training_artifact_dir, "adapter_config.json").is_file())
            self.assertNotIn("training_artifact_dir", self.batch.to_dict())
            owner_root = Path(self.batch.training_artifact_dir).parent.parent
            self.assertEqual(owner_root.stat().st_mode & 0o777, 0o700)

    def test_stale_or_disabled_domain_is_rejected_before_cli(self):
        from services.finetune_executor import execute_training_batch

        self.domain.finetune_enabled = False
        self.db.commit()
        with patch("services.finetune_executor.preflight", return_value={
            "prerequisites_met": True, "reasons": [],
        }), patch("services.finetune_executor.subprocess.run") as run:
            execute_training_batch(self.batch.id, session_factory=self.Session)

        self.db.refresh(self.batch)
        self.assertEqual(self.batch.status, "failed")
        self.assertIn("微调授权已关闭", self.batch.training_error)
        run.assert_not_called()

    def test_service_restart_marks_running_job_failed_for_explicit_retry(self):
        from services.finetune_executor import recover_interrupted_training_jobs

        self.batch.status = "running"
        self.batch.training_attempts = 1
        self.db.commit()

        self.assertEqual(recover_interrupted_training_jobs(self.db), 1)

        self.db.refresh(self.batch)
        self.assertEqual(self.batch.status, "failed")
        self.assertIn("重启", self.batch.training_error)
        self.assertIsNotNone(self.batch.training_finished_at)

    def test_revoking_source_while_training_terminates_the_local_process(self):
        from services.finetune_dataset import set_source_consent
        from services.finetune_executor import execute_training_batch

        agent = Agent(owner_id="alice", name="training source", description="", runtime="custom",
                      model_provider="openai", model_name="test", api_key_encrypted="",
                      model_config_json={}, status="running", domain_id=self.domain.id)
        self.db.add(agent)
        self.db.flush()
        conversation = Conversation(owner_id="alice", agent_id=agent.id, channel_type="web",
                                    workspace_id=1, title="consented source")
        self.db.add(conversation)
        self.db.flush()
        user_message = Message(conversation_id=conversation.id, role="user", content="train me", status="done")
        self.db.add_all([
            user_message,
            Message(conversation_id=conversation.id, role="agent", content="answer", status="done"),
            FinetuneSourceConsent(owner_id="alice", domain_id=self.domain.id,
                                  source_type="conversation", source_id=conversation.id, allowed=True),
        ])
        self.db.flush()
        label = FinetuneTrainingLabel(owner_id="alice", domain_id=self.domain.id,
                                      source_message_id=user_message.id, intent_label="direct_answer")
        self.db.add(label)
        self.db.flush()
        self.batch.dataset_jsonl = '{"messages":[{"role":"user","content":"train me"},' \
            '{"role":"assistant","content":"answer"}]}\n'
        self.batch.source_manifest_json = {"sample_count": 1, "conversation_ids": [conversation.id],
                                           "message_ids": [user_message.id], "memory_ids": [],
                                           "training_label_ids": [label.id]}
        self.db.commit()

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "jobs"
            fake_cli = Path(temporary) / "llamafactory-cli"
            fake_cli.write_text("#!/usr/bin/env python3\nimport time\ntime.sleep(30)\n")
            fake_cli.chmod(0o700)
            ready = {"hardware_ok": True, "engine_available": True,
                     "prerequisites_met": True, "reasons": []}
            result: list[bool] = []
            batch_id = int(self.batch.id)
            with patch.dict(os.environ, {
                "AGENTFLOW_FINETUNE_ROOT": str(root),
                "AGENTFLOW_LLAMFACTORY_CLI": str(fake_cli),
            }), patch("services.finetune_executor.preflight", return_value=ready):
                worker = threading.Thread(target=lambda: result.append(
                    execute_training_batch(batch_id, session_factory=self.Session)))
                worker.start()
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    self.db.expire_all()
                    self.db.refresh(self.batch)
                    if self.batch.status == "running":
                        break
                    time.sleep(0.05)
                self.assertEqual(self.batch.status, "running")
                set_source_consent(self.db, "alice", "conversation", conversation.id, False)
                worker.join(timeout=8)
                self.assertFalse(worker.is_alive(), "worker did not stop after source consent revocation")
                self.assertEqual(list(root.rglob("train.jsonl")), [])

        self.db.refresh(self.batch)
        self.assertEqual(result, [True])
        self.assertEqual(self.batch.status, "failed")
        self.assertIn("授权已撤回", self.batch.training_error)


if __name__ == "__main__":
    unittest.main()
