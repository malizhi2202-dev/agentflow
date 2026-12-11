import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models import Base
from models.decision import DecisionModel
from services.encryption_service import encrypt
from services import decision_inference as inference
from services import k8s_routing_service
from tests._mysql_harness import reset_mysql_test_engine


class DecisionInferenceTests(unittest.TestCase):
    def test_specialist_probe_uses_actual_route_protocol(self):
        self.model.kind='ollama_arch_router';self.model.bindings=[];self.db.commit()
        def handler(request):
            self.assertIn('<routes>',json.loads(request.content)['messages'][0]['content'])
            return httpx.Response(200,json={'message':{'content':'{"route":"agent_1"}'}})
        result=inference.probe_model(self.db,self.model,client_factory=self._client_factory(handler))
        self.assertEqual(result['health'],'healthy')

    def test_specialist_cannot_use_legacy_probability_or_text_bindings(self):
        from services.decision_models import set_binding,DecisionError
        self.model.kind='ollama_arch_router';self.model.bindings=[];self.db.commit()
        for purpose in ('route','chat_triage','simple_task'):
            with self.assertRaises(DecisionError):set_binding(self.db,self.model,purpose,True)

    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.tmp = tempfile.TemporaryDirectory()
        self.specs_patch = patch("services.decision_inference.config.get_specs_dir", return_value=self.tmp.name)
        self.specs_patch.start()
        self.model = DecisionModel(
            owner_id="alice", domain_id=3, name="tiny-q4", track="local", kind="Q4",
            base_url="http://model.test/v1", api_key_encrypted=encrypt("model-secret"),
            health="healthy", bindings=["route"], threshold=0.6, enabled=True,
        )
        self.db.add(self.model)
        self.db.commit()
        self.db.refresh(self.model)
        self.candidates = [
            {"agent_id": 11, "agent_name": "least-loaded", "description": "A", "role_def": "worker",
             "current_load": 0, "max_concurrency": 5},
            {"agent_id": 12, "agent_name": "chosen", "description": "B", "role_def": "reviewer",
             "current_load": 2, "max_concurrency": 5},
        ]

    def tearDown(self):
        self.specs_patch.stop()
        self.db.close()
        self.tmp.cleanup()

    def _transport(self, handler):
        return httpx.MockTransport(handler)

    def _client_factory(self, handler):
        return lambda **kwargs: httpx.Client(transport=self._transport(handler), **kwargs)

    def _complete(self, probabilities):
        body = {"probabilities": probabilities}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}]})

    def test_unbound_model_does_not_make_request(self):
        self.model.bindings = []
        self.db.commit()
        with patch.object(inference.httpx, "Client") as client:
            result = inference.choose_candidate(
                self.db, owner_id="alice", domain_id=3, question="choose", candidates=self.candidates,
            )
        self.assertIsNone(result)
        client.assert_not_called()

    def test_chat_triage_unbound_is_zero_call(self):
        self.model.bindings = ["route"]
        self.db.commit()
        with patch.object(inference.httpx, "Client") as client:
            result = inference.classify_chat_intent(
                self.db, owner_id="alice", domain_id=3, message="hello",
            )
        self.assertIsNone(result)
        client.assert_not_called()

    def test_chat_triage_returns_typed_intent_and_probability(self):
        self.model.bindings = ["chat_triage"]
        self.db.commit()
        response = {"probabilities": {
            "direct_answer": 0.05, "workspace_action": 0.9, "scene_invocation": 0.05,
        }}
        result = inference.classify_chat_intent(
            self.db, owner_id="alice", domain_id=3, message="创建一个项目",
            client_factory=self._client_factory(lambda _request: self._complete(response["probabilities"])),
        )
        self.assertEqual(result.intent, "workspace_action")
        self.assertAlmostEqual(result.confidence, 0.9)
        self.assertEqual(result.model_id, self.model.id)
        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            event = json.loads(stream.readline())
        self.assertEqual(event["binding"], "chat_triage")
        self.assertEqual(event["selected_id"], "workspace_action")
        self.assertNotIn("创建一个项目", json.dumps(event))

    def test_chat_triage_uses_bound_cloud_backup_when_local_endpoint_is_unavailable(self):
        self.model.bindings = ["chat_triage"]
        cloud = DecisionModel(
            owner_id="alice", domain_id=3, name="cloud-triage", track="cloud",
            base_url="https://cloud.test/v1", api_key_encrypted=encrypt("cloud-secret"),
            health="healthy", bindings=["chat_triage"], threshold=0.6, enabled=True,
        )
        self.db.add(cloud)
        self.db.commit()
        self.db.refresh(cloud)
        requests = []

        def handler(request):
            model_name = json.loads(request.content)["model"]
            requests.append(model_name)
            if model_name == self.model.name:
                raise httpx.ConnectError("private transport detail", request=request)
            self.assertEqual(request.headers["authorization"], "Bearer cloud-secret")
            return self._complete({
                "direct_answer": 0.1, "workspace_action": 0.8, "scene_invocation": 0.1,
            })

        result = inference.classify_chat_intent(
            self.db, owner_id="alice", domain_id=3, message="create a project",
            client_factory=self._client_factory(handler),
        )
        self.assertEqual(requests, [self.model.name, cloud.name])
        self.assertEqual(result.intent, "workspace_action")
        self.assertEqual(result.model_id, cloud.id)
        self.assertEqual(result.source, "cloud_api_fallback")
        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            events = [json.loads(line) for line in stream]
        self.assertEqual([event["outcome"] for event in events], ["fallback", "selected"])
        self.assertEqual(events[1]["source"], "cloud_api_fallback")
        audit_text = json.dumps(events)
        self.assertNotIn("private transport detail", audit_text)
        self.assertNotIn("cloud-secret", audit_text)

    def test_chat_triage_low_confidence_does_not_try_cloud_backup(self):
        self.model.bindings = ["chat_triage"]
        self.model.threshold = 0.8
        cloud = DecisionModel(
            owner_id="alice", domain_id=3, name="cloud-triage", track="cloud",
            base_url="https://cloud.test/v1", health="healthy",
            bindings=["chat_triage"], threshold=0.6, enabled=True,
        )
        self.db.add(cloud)
        self.db.commit()
        requests = []

        def handler(request):
            requests.append(json.loads(request.content)["model"])
            return self._complete({
                "direct_answer": 0.55, "workspace_action": 0.4, "scene_invocation": 0.05,
            })

        result = inference.classify_chat_intent(
            self.db, owner_id="alice", domain_id=3, message="ambiguous",
            client_factory=self._client_factory(handler),
        )
        self.assertEqual(result.status, "fallback")
        self.assertEqual(result.fallback_reason, "low_confidence")
        self.assertEqual(requests, [self.model.name])
        self.assertEqual(self.model.escalated, 0)

    def test_chat_triage_low_confidence_returns_auditable_fallback_metadata(self):
        self.model.bindings = ["chat_triage"]
        self.model.threshold = 0.8
        self.db.commit()
        result = inference.classify_chat_intent(
            self.db, owner_id="alice", domain_id=3, message="ambiguous",
            client_factory=self._client_factory(lambda _request: self._complete({
                "direct_answer": 0.55, "workspace_action": 0.4, "scene_invocation": 0.05,
            })),
        )
        self.assertEqual(result.status, "fallback")
        self.assertEqual(result.fallback_reason, "low_confidence")
        self.assertEqual(result.model_id, self.model.id)
        self.assertAlmostEqual(result.confidence, 0.55)

    def test_chat_triage_timeout_and_invalid_output_have_distinct_fallback_reasons(self):
        self.model.bindings = ["chat_triage"]
        self.db.commit()
        timed_out = inference.classify_chat_intent(
            self.db, owner_id="alice", domain_id=3, message="timeout",
            client_factory=self._client_factory(lambda request: (_ for _ in ()).throw(
                httpx.ReadTimeout("private timeout detail", request=request))),
        )
        invalid = inference.classify_chat_intent(
            self.db, owner_id="alice", domain_id=3, message="invalid",
            client_factory=self._client_factory(lambda _request: self._complete({"wrong": 1.0})),
        )
        self.assertEqual(timed_out.status, "fallback")
        self.assertEqual(timed_out.fallback_reason, "timeout")
        self.assertEqual(invalid.status, "fallback")
        self.assertEqual(invalid.fallback_reason, "invalid_output")
        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            events = [json.loads(line) for line in stream]
        self.assertEqual([event["fallback_reason"] for event in events], ["timeout", "invalid_output"])
        self.assertNotIn("private timeout detail", json.dumps(events))

    def test_chat_triage_invalid_or_low_confidence_falls_back_without_directing_tools(self):
        self.model.bindings = ["chat_triage"]
        self.model.threshold = 0.8
        self.db.commit()
        result = inference.classify_chat_intent(
            self.db, owner_id="alice", domain_id=3, message="ambiguous request",
            client_factory=self._client_factory(lambda _request: self._complete({
                "direct_answer": 0.55, "workspace_action": 0.4, "scene_invocation": 0.05,
            })),
        )
        self.assertEqual(result.status, "fallback")
        self.assertEqual(result.fallback_reason, "low_confidence")
        self.assertEqual(self.model.fallback, 1)

    def test_valid_distribution_can_choose_non_least_loaded_candidate(self):
        def handler(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer model-secret")
            payload = json.loads(request.content)
            self.assertEqual([item["id"] for item in json.loads(payload["messages"][1]["content"])["candidates"]], ["11", "12"])
            return self._complete({"11": 0.2, "12": 0.8})

        result = inference.choose_candidate(
            self.db, owner_id="alice", domain_id=3, question="Which agent?", candidates=self.candidates,
            client_factory=self._client_factory(handler),
        )
        self.assertEqual(result.agent_id, 12)
        self.assertAlmostEqual(result.confidence, 0.8)
        self.assertEqual(result.probabilities, {"11": 0.2, "12": 0.8})
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl")))

    def test_out_of_set_agent_id_falls_back_and_audit_does_not_store_private_text_or_key(self):
        result = inference.choose_candidate(
            self.db, owner_id="alice", domain_id=3, question="private task title", candidates=self.candidates,
            client_factory=self._client_factory(lambda _request: self._complete({"11": 0.1, "12": 0.1, "99": 0.8})),
        )
        self.assertIsNone(result)
        self.assertEqual(self.model.fallback, 1)
        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            event = json.loads(stream.readline())
        encoded = json.dumps(event)
        self.assertEqual(event["outcome"], "fallback")
        self.assertNotIn("private task title", encoded)
        self.assertNotIn("model-secret", encoded)
        self.assertIn("input_sha256", event)

    def test_low_confidence_falls_back_and_counts_escalation(self):
        self.model.threshold = 0.8
        self.db.commit()
        result = inference.choose_candidate(
            self.db, owner_id="alice", domain_id=3, question="route", candidates=self.candidates,
            client_factory=self._client_factory(lambda _request: self._complete({"11": 0.55, "12": 0.45})),
        )
        self.assertIsNone(result)
        self.assertEqual(self.model.fallback, 1)
        self.assertEqual(self.model.escalated, 0)

    def test_low_confidence_escalates_to_explicitly_bound_cloud_model(self):
        cloud = DecisionModel(
            owner_id="alice", domain_id=3, name="large-cloud-router", track="cloud",
            base_url="http://cloud.test/v1", api_key_encrypted=encrypt("cloud-secret"),
            health="healthy", bindings=["route"], threshold=0.6, enabled=True,
        )
        self.db.add(cloud)
        self.db.commit()
        self.db.refresh(cloud)

        def handler(request):
            model = json.loads(request.content)["model"]
            if model == self.model.name:
                return self._complete({"11": 0.55, "12": 0.45})
            self.assertEqual(model, cloud.name)
            self.assertEqual(request.headers["authorization"], "Bearer cloud-secret")
            return self._complete({"11": 0.1, "12": 0.9})

        result = inference.choose_candidate(
            self.db, owner_id="alice", domain_id=3, question="route", candidates=self.candidates,
            client_factory=self._client_factory(handler),
        )
        self.assertEqual(result.agent_id, 12)
        self.assertTrue(result.escalated)
        self.assertEqual(result.model_id, cloud.id)
        self.assertEqual(result.primary_model_id, self.model.id)
        self.assertEqual(self.model.escalated, 1)
        self.assertEqual(self.model.fallback, 0)

        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            events = [json.loads(line) for line in stream]
        self.assertEqual([event["outcome"] for event in events], ["escalated", "selected"])
        self.assertEqual(events[1]["escalated_from_model_id"], self.model.id)

    def test_route_endpoint_unavailable_uses_bound_cloud_backup(self):
        cloud = DecisionModel(
            owner_id="alice", domain_id=3, name="cloud-route-backup", track="cloud",
            base_url="https://cloud.test/v1", api_key_encrypted=encrypt("cloud-secret"),
            health="healthy", bindings=["route"], threshold=0.6, enabled=True,
        )
        self.db.add(cloud)
        self.db.commit()
        self.db.refresh(cloud)
        requests = []

        def handler(request):
            model_name = json.loads(request.content)["model"]
            requests.append(model_name)
            if model_name == self.model.name:
                raise httpx.ConnectError("private transport detail", request=request)
            self.assertEqual(request.headers["authorization"], "Bearer cloud-secret")
            return self._complete({"11": 0.1, "12": 0.9})

        result = inference.choose_candidate(
            self.db, owner_id="alice", domain_id=3, question="choose",
            candidates=self.candidates, client_factory=self._client_factory(handler),
        )
        self.assertEqual(requests, [self.model.name, cloud.name])
        self.assertEqual(result.agent_id, 12)
        self.assertFalse(result.escalated)
        self.assertEqual(result.model_id, cloud.id)
        self.assertEqual(result.primary_model_id, self.model.id)
        self.assertEqual(result.source, "cloud_api_fallback")
        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            events = [json.loads(line) for line in stream]
        self.assertEqual([event["outcome"] for event in events], ["fallback", "selected"])
        self.assertEqual(events[1]["source"], "cloud_api_fallback")

    def test_failed_cloud_escalation_is_audited_then_uses_deterministic_fallback(self):
        cloud = DecisionModel(
            owner_id="alice", domain_id=3, name="large-cloud-router", track="cloud",
            base_url="http://cloud.test/v1", api_key_encrypted=encrypt("cloud-secret"),
            health="healthy", bindings=["route"], threshold=0.6, enabled=True,
        )
        self.db.add(cloud)
        self.db.commit()

        def handler(request):
            if json.loads(request.content)["model"] == self.model.name:
                return self._complete({"11": 0.55, "12": 0.45})
            return self._complete({"99": 1.0})

        result = inference.choose_candidate(
            self.db, owner_id="alice", domain_id=3, question="route", candidates=self.candidates,
            client_factory=self._client_factory(handler),
        )
        self.assertIsNone(result)
        self.assertEqual(self.model.escalated, 1)
        self.assertEqual(self.model.fallback, 1)
        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            events = [json.loads(line) for line in stream]
        self.assertEqual([event["outcome"] for event in events], ["escalated", "fallback"])
        self.assertEqual(events[-1]["fallback_reason"], "escalation_error")
        self.assertTrue(events[-1]["escalated"])

    def test_timeout_falls_back_without_exposing_transport_error(self):
        def handler(_request):
            raise httpx.ReadTimeout("secret endpoint details")
        result = inference.choose_candidate(
            self.db, owner_id="alice", domain_id=3, question="route", candidates=self.candidates,
            client_factory=self._client_factory(handler),
        )
        self.assertIsNone(result)
        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            event = json.loads(stream.readline())
        self.assertEqual(event["fallback_reason"], "timeout")
        self.assertNotIn("secret endpoint details", json.dumps(event))

    def test_probe_marks_healthy_only_after_valid_completion(self):
        success = httpx.Response(200, json={"choices": [{"message": {"content": "{\"ok\":true}"}}]})
        row = inference.probe_model(
            self.db, self.model, client_factory=self._client_factory(
                lambda request: success if request.url.path.endswith("/chat/completions")
                else httpx.Response(404)
            ),
        )
        self.assertEqual(row["health"], "healthy")
        self.assertNotIn("latency_p95_ms", row)
        self.assertIsNotNone(row["probe_latency_ms"])
        self.db.refresh(self.model)
        self.assertIsNone(self.model.latency_p95_ms)
        self.assertIsNotNone(self.model.probe_latency_ms)

    def test_probe_missing_endpoint_marks_degraded(self):
        self.model.base_url = None
        self.db.commit()
        result = inference.probe_model(self.db, self.model)
        self.assertEqual(result["health"], "degraded")
        self.assertIn("地址", result["detail"])

    def test_common_router_passes_only_available_capability_candidates_to_decision_model(self):
        agents = [
            {"id": 11, "owner_id": "alice", "name": "least", "status": "running",
             "model_config_json": {"capabilities": ["review"], "current_load": 0, "max_concurrency": 5}},
            {"id": 12, "owner_id": "alice", "name": "model-choice", "status": "running",
             "model_config_json": {"capabilities": ["review"], "current_load": 2, "max_concurrency": 5}},
            {"id": 13, "owner_id": "alice", "name": "full", "status": "running",
             "model_config_json": {"capabilities": ["review"], "current_load": 5, "max_concurrency": 5}},
        ]
        decision = inference.DecisionResult(12, {"11": 0.2, "12": 0.8}, 0.8, 20,
                                            self.model.id, escalated=False,
                                            primary_model_id=self.model.id)
        with patch("services.decision_inference.choose_candidate", return_value=decision) as chooser:
            result = k8s_routing_service.route_to_agent(
                agents, "review", db=self.db, owner_id="alice", domain_id=3, question="review this",
            )
        self.assertEqual(result["agent_id"], 12)
        self.assertEqual(result["decision"]["model_id"], self.model.id)
        self.assertFalse(result["decision"]["escalated"])
        routed_candidates = chooser.call_args.kwargs["candidates"]
        self.assertEqual([candidate["agent_id"] for candidate in routed_candidates], [11, 12])


if __name__ == "__main__":
    unittest.main()
