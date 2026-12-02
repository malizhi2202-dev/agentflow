"""P4：决策模型登记/绑定/可见性 + 微调三指标门禁 + 环境参谋画像（真 app + 真登录）。"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from tests._auth_harness import AuthHarness


class TestDecisionModels(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def _register(self, uid, name="Jev-Style-Qwen3.5-2B", track="local"):
        body = {"name": name, "track": track, "kind": "Q4_K_M"}
        if track == "cloud":
            body["base_url"] = "https://models.example.com/v1"
        r = self.client(uid).post("/api/decision-models", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["model"]

    def _domain(self, uid="alice", name="routing"):
        response = self.client(uid).post("/api/domains", json={"name": name})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def test_registration_encrypts_secret_and_scopes_model_to_owned_domain(self):
        from models.decision import DecisionModel
        from services.encryption_service import decrypt

        domain_id = self._domain()
        response = self.client("alice").post("/api/decision-models", json={
            "name": "local-small", "domain_id": domain_id,
            "base_url": "http://127.0.0.1:11434/v1", "api_key": "local-secret",
        })
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()["model"]
        self.assertEqual(body["domain_id"], domain_id)
        self.assertTrue(body["api_key_configured"])
        self.assertNotIn("local-secret", response.text)
        row = self.db.query(DecisionModel).filter_by(id=body["id"]).one()
        self.assertNotEqual(row.api_key_encrypted, "local-secret")
        self.assertEqual(decrypt(row.api_key_encrypted), "local-secret")

    def test_finetune_preflight_is_authenticated_and_reports_local_readiness(self):
        from unittest.mock import patch

        result = {"platform": "Linux", "gpu_vram_gb": 8.0, "unified_memory_gb": None,
                  "hardware_ok": True, "engine_available": False,
                  "prerequisites_met": False, "reasons": ["未找到可执行的 LLaMA-Factory CLI"],
                  "probe_timeout_seconds": 1}
        with patch("services.finetune_runtime.preflight", return_value=result):
            response = self.client("alice").get("/api/decision-models/finetune/preflight")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["preflight"], result)
        self.assertNotIn("engine_path", response.json()["preflight"])

    def test_registration_rejects_another_users_domain(self):
        domain_id = self._domain("bob", "private-route")
        response = self.client("alice").post("/api/decision-models", json={
            "name": "stolen-scope", "domain_id": domain_id,
        })
        self.assertEqual(response.status_code, 404, response.text)

    def test_route_binding_requires_successful_probe(self):
        model = self._register("alice")
        response = self.client("alice").post(
            f"/api/decision-models/{model['id']}/bindings",
            json={"binding": "route", "enabled": True},
        )
        self.assertEqual(response.status_code, 400, response.text)
        self.assertIn("探测", response.text)

    def test_register_defaults_to_unbound_and_unprobed(self):
        m = self._register("alice")
        self.assertEqual(m["health"], "unprobed")          # 没探测过不假装健康
        self.assertEqual(m["bindings"], [])                # 未绑定 ⇒ 直通
        self.assertTrue(m["enabled"])

    def test_route_confidence_threshold_can_be_updated_within_probability_range(self):
        model = self._register("alice")

        response = self.client("alice").post(
            f"/api/decision-models/{model['id']}/threshold", json={"threshold": 0.8},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["model"]["threshold"], 0.8)

    def test_route_confidence_threshold_rejects_out_of_range_and_non_numeric_values(self):
        model = self._register("alice")
        client = self.client("alice")

        for value in (-0.01, 1.01, "high", True):
            with self.subTest(threshold=value):
                response = client.post(
                    f"/api/decision-models/{model['id']}/threshold", json={"threshold": value},
                )
                self.assertEqual(response.status_code, 400, response.text)

    def test_route_confidence_threshold_is_owner_scoped(self):
        model = self._register("bob", name="other-owner")

        response = self.client("alice").post(
            f"/api/decision-models/{model['id']}/threshold", json={"threshold": 0.8},
        )

        self.assertEqual(response.status_code, 404, response.text)

    def test_duplicate_name_rejected(self):
        self._register("alice")
        r = self.client("alice").post("/api/decision-models", json={"name": "Jev-Style-Qwen3.5-2B"})
        self.assertEqual(r.status_code, 400, r.text)

    def test_cloud_model_requires_base_url(self):
        r = self.client("alice").post("/api/decision-models", json={"name": "cloud-x", "track": "cloud"})
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("base_url", r.text)
        bad = self.client("alice").post("/api/decision-models",
                                        json={"name": "cloud-y", "track": "cloud", "base_url": "models.example.com"})
        self.assertEqual(bad.status_code, 400, bad.text)
        ok = self.client("alice").post("/api/decision-models",
                                       json={"name": "cloud-z", "track": "cloud", "base_url": "https://m.example.com/v1"})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["model"]["base_url"], "https://m.example.com/v1")

    def test_bad_track_rejected(self):
        r = self.client("alice").post("/api/decision-models", json={"name": "x", "track": "quantum"})
        self.assertEqual(r.status_code, 400)

    def test_binding_toggle_persists_and_validates(self):
        from models.decision import DecisionModel

        m = self._register("alice", name="route-ready")
        row = self.db.get(DecisionModel, m["id"])
        row.base_url = "http://127.0.0.1:11434/v1"
        row.health = "healthy"
        self.db.commit()
        c = self.client("alice")
        on = c.post(f"/api/decision-models/{m['id']}/bindings", json={"binding": "route", "enabled": True})
        self.assertEqual(on.json()["model"]["bindings"], ["route"])
        off = c.post(f"/api/decision-models/{m['id']}/bindings", json={"binding": "route", "enabled": False})
        self.assertEqual(off.json()["model"]["bindings"], [])
        bad = c.post(f"/api/decision-models/{m['id']}/bindings", json={"binding": "nope", "enabled": True})
        self.assertEqual(bad.status_code, 400)

    def test_owner_scoping_and_admin_visibility(self):
        mine = self._register("alice")
        other = self._register("bob", name="intent-cls-mini", track="cloud")
        self.assertEqual([m["name"] for m in self.client("alice").get("/api/decision-models").json()["models"]],
                         ["Jev-Style-Qwen3.5-2B"])
        self.assertEqual(len(self.client("root").get("/api/decision-models").json()["models"]), 2)
        # 他人模型：404 而不是 403（不探测存在性）
        r = self.client("alice").post(f"/api/decision-models/{other['id']}/bindings",
                                      json={"binding": "route", "enabled": True})
        self.assertEqual(r.status_code, 404, r.text)
        self.assertEqual(mine["id"], mine["id"])

    def test_reprobe_without_endpoint_marks_model_degraded(self):
        m = self._register("alice")
        out = self.client("alice").post(f"/api/decision-models/{m['id']}/reprobe").json()
        self.assertEqual(out["health"], "degraded")
        self.assertIn("配置模型调用地址", out["detail"])


class TestFinetuneGate(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def _create_domain(self, owner="alice"):
        response = self.client(owner).post("/api/domains", json={"name": f"finetune-{owner}"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def _prepare_training_source(self, domain_id):
        from models.agent import Agent
        from models.conversation import Conversation
        from models.finetune_source_consent import FinetuneSourceConsent
        from models.finetune_training_label import FinetuneTrainingLabel
        from models.chat_run import ChatRun
        from models.message import Message

        agent = Agent(owner_id="alice", name="training source", description="", runtime="custom",
                      model_provider="openai", model_name="test", api_key_encrypted="",
                      model_config_json={}, status="running", domain_id=domain_id)
        self.db.add(agent); self.db.flush()
        conversation = Conversation(owner_id="alice", agent_id=agent.id, workspace_id=1,
                                    channel_type="web", title="training source")
        self.db.add(conversation); self.db.flush()
        user_message = Message(conversation_id=conversation.id, role="user", content="question", status="done")
        agent_message = Message(conversation_id=conversation.id, role="agent", content="answer", status="done",
                                decision_json={"intent": "direct_answer"})
        self.db.add_all([user_message, agent_message])
        self.db.flush()
        self.db.add_all([
            ChatRun(conversation_id=conversation.id, user_message_id=user_message.id,
                    agent_message_id=agent_message.id, runtime_name="platform", execution_mode="sync",
                    status="done", attempts=1),
            FinetuneSourceConsent(owner_id="alice", domain_id=domain_id,
                                  source_type="conversation", source_id=conversation.id, allowed=True),
        ])
        label = FinetuneTrainingLabel(owner_id="alice", domain_id=domain_id,
                                      source_message_id=user_message.id, intent_label="direct_answer")
        self.db.add(label)
        self.db.commit()
        self.training_message_id = int(user_message.id)
        self.training_label_id = int(label.id)
        return int(conversation.id)

    def test_finetuning_is_disabled_by_default_and_owner_can_explicitly_enable(self):
        domain_id = self._create_domain()
        client = self.client("alice")
        policy = client.get(f"/api/domains/{domain_id}/finetune-policy")
        self.assertEqual(policy.status_code, 200, policy.text)
        self.assertFalse(policy.json()["enabled"])

        payload = {"task_name": "not-enabled", "domain_id": domain_id}
        denied = client.post("/api/decision-models/finetune/batches", json=payload)
        self.assertEqual(denied.status_code, 403, denied.text)
        self.assertIn("显式开启", denied.text)

        enabled = client.put(f"/api/domains/{domain_id}/finetune-policy", json={"enabled": True})
        self.assertEqual(enabled.status_code, 200, enabled.text)
        self.assertTrue(enabled.json()["enabled"])
        with open(self.audit_file, encoding="utf-8") as audit_stream:
            audit_entries = [json.loads(line) for line in audit_stream if line.strip()]
        self.assertTrue(any(entry["action"] == "domain.finetune_policy"
                            and entry["target"] == "finetune-alice"
                            and entry["detail"] == "enabled" for entry in audit_entries))

        batch = client.post("/api/decision-models/finetune/batches", json=payload)
        self.assertEqual(batch.status_code, 200, batch.text)
        self.assertEqual(batch.json()["batch"]["domain_id"], domain_id)

    def test_only_domain_owner_can_enable_finetuning_even_for_admin_or_other_user(self):
        domain_id = self._create_domain()
        self.assertEqual(self.client("bob").put(
            f"/api/domains/{domain_id}/finetune-policy", json={"enabled": True}).status_code, 404)
        self.assertEqual(self.client("root").put(
            f"/api/domains/{domain_id}/finetune-policy", json={"enabled": True}).status_code, 404)

    def test_disabling_domain_finetuning_cancels_queued_and_fences_running_batches(self):
        from models.decision import FinetuneBatch

        domain_id = self._create_domain()
        self.client("alice").put(f"/api/domains/{domain_id}/finetune-policy",
                                  json={"enabled": True})
        queued = FinetuneBatch(owner_id="alice", domain_id=domain_id, task_name="queued",
                               status="queued", dataset_jsonl="{}",
                               source_manifest_json={"sample_count": 1, "conversation_ids": [1]})
        running = FinetuneBatch(owner_id="alice", domain_id=domain_id, task_name="running",
                                status="running", dataset_jsonl="{}",
                                source_manifest_json={"sample_count": 1, "conversation_ids": [1]})
        self.db.add_all((queued, running))
        self.db.commit()
        response = self.client("alice").put(
            f"/api/domains/{domain_id}/finetune-policy", json={"enabled": False})
        self.assertEqual(response.status_code, 200, response.text)
        self.db.refresh(queued); self.db.refresh(running)
        self.assertEqual(queued.status, "failed")
        self.assertIsNotNone(queued.cancel_requested_at)
        self.assertEqual(running.status, "running")
        self.assertIsNotNone(running.cancel_requested_at)
        self.assertIn("授权已关闭", running.training_error)

    def test_api_rejects_client_supplied_metrics_hardware_and_dataset_provenance(self):
        from models.decision import FinetuneBatch

        domain_id = self._create_domain()
        self.client("alice").put(f"/api/domains/{domain_id}/finetune-policy",
                                  json={"enabled": True})
        response = self.client("alice").post("/api/decision-models/finetune/batches", json={
            "task_name": "forged", "domain_id": domain_id, "hw_ok": True,
            "acc": 100, "ece": 0, "agree": 100,
            "data_sessions": 999999, "data_memories": 999999,
            "fingerprint": "attacker-controlled",
        })
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(self.db.query(FinetuneBatch).count(), 0)

    def test_training_endpoint_rechecks_hardware_cli_and_does_not_queue_when_blocked(self):
        from unittest.mock import patch
        from models.decision import FinetuneBatch

        domain_id = self._create_domain()
        self.client("alice").put(f"/api/domains/{domain_id}/finetune-policy",
                                  json={"enabled": True})
        source_id = self._prepare_training_source(domain_id)
        batch = self.client("alice").post("/api/decision-models/finetune/batches", json={
            "task_name": "blocked-training", "base_model": "Qwen/Qwen3.5-2B",
            "domain_id": domain_id,
        }).json()["batch"]
        row = self.db.query(FinetuneBatch).filter_by(id=batch["id"]).one()
        row.dataset_jsonl = '{"messages":[]}\n'
        row.source_manifest_json = {"sample_count": 1, "conversation_ids": [source_id],
                                    "message_ids": [self.training_message_id], "memory_ids": [],
                                    "training_label_ids": [self.training_label_id]}
        self.db.commit()
        blocked = {"prerequisites_met": False,
                   "reasons": ["未找到可执行的 LLaMA-Factory CLI"]}
        with patch("services.finetune.preflight", return_value=blocked):
            response = self.client("alice").post(
                f"/api/decision-models/finetune/batches/{batch['id']}/train")

        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("LLaMA-Factory CLI", response.json()["detail"])
        self.db.refresh(row)
        self.assertEqual(row.status, "registered")

    def test_training_endpoint_queues_only_the_owned_opted_in_dataset(self):
        from unittest.mock import patch
        from models.decision import FinetuneBatch

        domain_id = self._create_domain()
        self.client("alice").put(f"/api/domains/{domain_id}/finetune-policy",
                                  json={"enabled": True})
        source_id = self._prepare_training_source(domain_id)
        batch = self.client("alice").post("/api/decision-models/finetune/batches", json={
            "task_name": "queued-training", "base_model": "Qwen/Qwen3.5-2B",
            "domain_id": domain_id,
        }).json()["batch"]
        row = self.db.query(FinetuneBatch).filter_by(id=batch["id"]).one()
        row.dataset_jsonl = ('{"messages":[{"role":"user","content":"q"},'
                             '{"role":"assistant","content":"a"}]}\n')
        row.source_manifest_json = {"sample_count": 1, "conversation_ids": [source_id],
                                    "message_ids": [self.training_message_id], "memory_ids": [],
                                    "training_label_ids": [self.training_label_id]}
        self.db.commit()
        ready = {"prerequisites_met": True, "reasons": []}
        with patch("services.finetune.preflight", return_value=ready):
            response = self.client("alice").post(
                f"/api/decision-models/finetune/batches/{batch['id']}/train")

        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.json()["batch"]["status"], "queued")
        self.assertEqual(self.client("bob").post(
            f"/api/decision-models/finetune/batches/{batch['id']}/train").status_code, 404)

    def _create(self, **over):
        if not hasattr(self, "domain_id"):
            self.domain_id = self._create_domain()
            enabled = self.client("alice").put(
                f"/api/domains/{self.domain_id}/finetune-policy", json={"enabled": True})
            self.assertEqual(enabled.status_code, 200, enabled.text)
        evaluation = {
            "hw_ok": over.pop("hw_ok", True), "acc": over.pop("acc", 83.1),
            "ece": over.pop("ece", 0.061), "agree": over.pop("agree", 91.0),
        }
        payload = {"task_name": "dept-router-v3-ft", "base_model": "Qwen3.5-2B · LoRA r16",
                   "domain_id": self.domain_id}
        payload.update(over)
        r = self.client("alice").post("/api/decision-models/finetune/batches", json=payload)
        self.assertEqual(r.status_code, 200, r.text)
        from services.finetune import record_evaluation
        # A previous direct record_evaluation call may leave this long-lived test
        # session in a MySQL REPEATABLE READ snapshot; request sessions are short-lived.
        self.db.rollback()
        record_evaluation(self.db, owner_id="alice", batch_id=r.json()["batch"]["id"], **evaluation)
        from models.decision import FinetuneBatch
        return self.db.query(FinetuneBatch).filter_by(id=r.json()["batch"]["id"]).one().to_dict()

    def test_ece_above_threshold_blocks_production(self):
        b = self._create()                                  # ECE 0.061 > 0.05
        self.assertEqual(b["gate_verdict"], "blocked")
        self.assertIn("ECE 0.061 > 门槛 0.050", b["gate_reason"])

    def test_passing_batch_is_promotable(self):
        b = self._create(acc=83.1, ece=0.023)
        self.assertEqual(b["gate_verdict"], "promote")
        self.assertIn("过门槛", b["gate_reason"])

    def test_accuracy_below_requirement_threshold_blocks_production(self):
        b = self._create(acc=79.9, ece=0.023)
        self.assertEqual(b["gate_verdict"], "blocked")
        self.assertIn("准确率 79.9% < 门槛 80%", b["gate_reason"])

    def test_hw_failure_blocks_before_metrics(self):
        b = self._create(hw_ok=False, acc=None, ece=None)
        self.assertEqual(b["gate_verdict"], "blocked")
        self.assertIn("硬件预检", b["gate_reason"])

    def test_missing_metrics_blocks(self):
        b = self._create(acc=None, ece=None)
        self.assertEqual(b["gate_verdict"], "blocked")
        self.assertIn("准确率 / ECE / 与基线一致率", b["gate_reason"])

    def test_missing_baseline_agreement_blocks_complete_production_report(self):
        b = self._create(acc=83.1, ece=0.023, agree=None)
        self.assertEqual(b["gate_verdict"], "blocked")
        self.assertIn("与基线一致率", b["gate_reason"])

    def test_batches_are_owner_scoped_and_listed_desc(self):
        self._create()
        self._create(acc=83.1, ece=0.023)
        rows = self.client("alice").get("/api/decision-models/finetune/batches").json()["batches"]
        self.assertEqual(len(rows), 2)
        self.assertGreater(rows[0]["id"], rows[1]["id"])


class TestEnvAdvisor(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def test_profile_and_plans_shape(self):
        data = self.client("alice").get("/api/decision-models/advisor").json()
        p = data["profile"]
        for k in ("platform", "arch", "cpu_count", "mem_total_gb", "disk_free_gb", "accelerator"):
            self.assertIn(k, p)
        self.assertIn("默认不上传", p["note"])
        self.assertGreaterEqual(len(data["plans"]), 2)
        for plan in data["plans"]:
            self.assertIn(plan["layer"], ("L1 · 本机最优", "L2 · 跨平台稳妥", "L3 · 云"))
            self.assertIn("why", plan)      # 推荐要说清为什么
            self.assertIn("steps", plan)    # 平台零执行：只给可复制指引
