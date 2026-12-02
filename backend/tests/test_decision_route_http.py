"""Authenticated end-to-end route decision against an isolated OpenAI-compatible HTTP endpoint."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models.agent import Agent
from models.domain import Domain
from services import user_store
from tests._auth_harness import AuthHarness


class _CompatibleHandler(BaseHTTPRequestHandler):
    probabilities = None
    probabilities_by_model = {}
    requests = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        type(self).requests.append((self.path, self.headers.get("Authorization"), payload))
        user_content = payload["messages"][-1]["content"]
        if "Return exactly" in user_content:
            content = {"ok": True}
        else:
            content = {"probabilities": type(self).probabilities_by_model.get(
                payload["model"], type(self).probabilities)}
        body = json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


class DecisionRouteHttpAcceptance(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def client(self, uid):
        client = super().client(uid)
        self.addCleanup(client.close)
        return client

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        self.specs = tempfile.TemporaryDirectory()
        self.addCleanup(self.specs.cleanup)
        self.specs_patch = patch("services.decision_inference.config.get_specs_dir",
                                 return_value=self.specs.name)
        self.specs_patch.start()
        self.addCleanup(self.specs_patch.stop)

        domain = Domain(name="Alice routing", owner_id="alice")
        self.db.add(domain)
        self.db.flush()
        self.domain_id = domain.id
        self.agents = [
            Agent(owner_id="alice", name="least-loaded", description="reviewer A", runtime="dsh",
                  model_provider="cli", model_name="", model_config_json={
                      "capabilities": ["review"], "current_load": 0, "max_concurrency": 5,
                  }, api_key_encrypted="", domain_id=domain.id, status="running", visibility="private"),
            Agent(owner_id="alice", name="model-selected", description="reviewer B", runtime="dsh",
                  model_provider="cli", model_name="", model_config_json={
                      "capabilities": ["review"], "current_load": 2, "max_concurrency": 5,
                  }, api_key_encrypted="", domain_id=domain.id, status="running", visibility="private"),
        ]
        self.db.add_all(self.agents)
        self.db.commit()
        self.db.refresh(self.agents[0])
        self.db.refresh(self.agents[1])
        _CompatibleHandler.probabilities = {
            str(self.agents[0].id): 0.2, str(self.agents[1].id): 0.8,
        }
        _CompatibleHandler.probabilities_by_model = {}
        _CompatibleHandler.requests = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _CompatibleHandler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.addCleanup(self._stop_server)
        self.alice = self.client("alice")

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=2)

    def test_login_user_store_uses_the_isolated_test_database(self):
        self.assertIs(user_store.SessionLocal, self.Session)

    def test_real_http_lifecycle_selects_candidate_and_invalid_output_falls_back(self):
        endpoint = f"http://127.0.0.1:{self.server.server_port}/v1"
        registered = self.alice.post("/api/decision-models", json={
            "name": "local-route-q4", "track": "local", "kind": "Q4",
            "domain_id": self.domain_id, "base_url": endpoint, "api_key": "local-secret",
            "threshold": 0.6,
        })
        self.assertEqual(registered.status_code, 200, registered.text)
        model = registered.json()["model"]
        model_id = model["id"]
        self.assertTrue(model["api_key_configured"])
        self.assertNotIn("local-secret", registered.text)

        probed = self.alice.post(f"/api/decision-models/{model_id}/reprobe")
        self.assertEqual(probed.status_code, 200, probed.text)
        self.assertEqual(probed.json()["health"], "healthy")
        bound = self.alice.post(f"/api/decision-models/{model_id}/bindings",
                                 json={"binding": "route", "enabled": True})
        self.assertEqual(bound.status_code, 200, bound.text)

        selected = self.alice.post(f"/api/domains/{self.domain_id}/route", json={
            "capability": "review", "task": {"title": "private-acceptance-title"},
        })
        self.assertEqual(selected.status_code, 200, selected.text)
        self.assertEqual(selected.json()["agent_id"], self.agents[1].id)
        self.assertEqual(selected.json()["status"], "routed")

        cloud_registration = self.alice.post("/api/decision-models", json={
            "name": "cloud-large-router", "track": "cloud", "kind": "large",
            "domain_id": self.domain_id, "base_url": endpoint, "api_key": "cloud-secret",
            "threshold": 0.6,
        })
        self.assertEqual(cloud_registration.status_code, 200, cloud_registration.text)
        cloud_model_id = cloud_registration.json()["model"]["id"]
        self.assertEqual(self.alice.post(
            f"/api/decision-models/{cloud_model_id}/reprobe").json()["health"], "healthy")
        self.assertEqual(self.alice.post(f"/api/decision-models/{cloud_model_id}/bindings",
                                         json={"binding": "route", "enabled": True}).status_code, 200)

        _CompatibleHandler.probabilities_by_model = {
            "local-route-q4": {str(self.agents[0].id): 0.55, str(self.agents[1].id): 0.45},
            "cloud-large-router": {str(self.agents[0].id): 0.1, str(self.agents[1].id): 0.9},
        }
        escalated = self.alice.post(f"/api/domains/{self.domain_id}/route", json={
            "capability": "review", "task": {"title": "private-acceptance-title"},
        })
        self.assertEqual(escalated.status_code, 200, escalated.text)
        self.assertEqual(escalated.json()["agent_id"], self.agents[1].id)
        self.assertTrue(escalated.json()["decision"]["escalated"])
        self.assertEqual(escalated.json()["decision"]["model_id"], cloud_model_id)

        _CompatibleHandler.probabilities_by_model["local-route-q4"] = {"999999": 1.0}
        fallback = self.alice.post(f"/api/domains/{self.domain_id}/route", json={
            "capability": "review", "task": {"title": "private-acceptance-title"},
        })
        self.assertEqual(fallback.status_code, 200, fallback.text)
        self.assertEqual(fallback.json()["agent_id"], self.agents[0].id)

        self.assertEqual(len(_CompatibleHandler.requests), 6)
        self.assertTrue(all(path == "/v1/chat/completions" for path, _, _ in _CompatibleHandler.requests))
        self.assertEqual([auth for _, auth, _ in _CompatibleHandler.requests].count("Bearer local-secret"), 4)
        self.assertEqual([auth for _, auth, _ in _CompatibleHandler.requests].count("Bearer cloud-secret"), 2)
        with open(os.path.join(self.specs.name, ".decision-models", "runtime.jsonl"), encoding="utf-8") as stream:
            events = [json.loads(line) for line in stream]
        self.assertEqual([event["outcome"] for event in events],
                         ["selected", "escalated", "selected", "fallback"])
        audit_text = json.dumps(events)
        self.assertNotIn("local-secret", audit_text)
        self.assertNotIn("private-acceptance-title", audit_text)
        self.assertEqual(events[-1]["fallback_reason"], "inference_error")
        models = {model["name"]: model for model in self.alice.get("/api/decision-models").json()["models"]}
        self.assertEqual(models["local-route-q4"]["escalated"], 1)
        self.assertEqual(models["local-route-q4"]["fallback"], 1)

    def test_user_cannot_probe_or_bind_another_users_decision_model(self):
        endpoint = f"http://127.0.0.1:{self.server.server_port}/v1"
        registered = self.alice.post("/api/decision-models", json={
            "name": "alice-only", "track": "local", "base_url": endpoint,
        }).json()["model"]
        bob = self.client("bob")
        self.assertEqual(bob.post(f"/api/decision-models/{registered['id']}/reprobe").status_code, 404)
        self.assertEqual(bob.post(f"/api/decision-models/{registered['id']}/bindings",
                                  json={"binding": "route", "enabled": True}).status_code, 404)
        self.assertEqual(_CompatibleHandler.requests, [])

    def test_gateway_uses_owner_model_only_for_callable_candidates_and_falls_back(self):
        from models.agent import Agent
        from models.domain import Domain

        bob_domain = Domain(name="Bob private domain", owner_id="bob")
        self.db.add(bob_domain)
        self.db.flush()
        bob_private = Agent(owner_id="bob", name="bob-private", description="private reviewer",
                            runtime="dsh", model_provider="cli", model_name="",
                            model_config_json={"capabilities": ["review"], "current_load": 0,
                                               "max_concurrency": 5}, api_key_encrypted="",
                            domain_id=bob_domain.id, status="running", visibility="private")
        bob_public = Agent(owner_id="bob", name="bob-public", description="shared reviewer",
                           runtime="dsh", model_provider="cli", model_name="",
                           model_config_json={"capabilities": ["review"], "current_load": 3,
                                              "max_concurrency": 5}, api_key_encrypted="",
                           domain_id=bob_domain.id, status="running", visibility="public")
        self.db.add_all([bob_private, bob_public])
        self.db.commit()
        self.db.refresh(bob_private)
        self.db.refresh(bob_public)
        endpoint = f"http://127.0.0.1:{self.server.server_port}/v1"
        registered = self.alice.post("/api/decision-models", json={
            "name": "alice-gateway-router", "track": "local", "base_url": endpoint,
            "api_key": "gateway-secret", "threshold": 0.6,
        })
        self.assertEqual(registered.status_code, 200, registered.text)
        model_id = registered.json()["model"]["id"]
        self.assertEqual(self.alice.post(f"/api/decision-models/{model_id}/reprobe").status_code, 200)
        self.assertEqual(self.alice.post(f"/api/decision-models/{model_id}/bindings", json={
            "binding": "route", "enabled": True,
        }).status_code, 200)

        _CompatibleHandler.probabilities = {
            str(self.agents[0].id): 0.05,
            str(self.agents[1].id): 0.8,
            str(bob_public.id): 0.15,
        }
        selected = self.alice.post("/api/gateway/route", json={
            "capability": "review", "task": {"title": "gateway-private-request"},
        })
        self.assertEqual(selected.status_code, 200, selected.text)
        self.assertEqual(selected.json()["status"], "routed")
        self.assertEqual(selected.json()["agent_id"], self.agents[1].id)
        self.assertEqual(selected.json()["decision"]["model_id"], model_id)
        self.assertEqual(selected.json()["domain_name"], "Alice routing")
        candidates = json.loads(_CompatibleHandler.requests[-1][2]["messages"][-1]["content"])["candidates"]
        candidate_names = {candidate["name"] for candidate in candidates}
        self.assertEqual(candidate_names, {"least-loaded", "model-selected", "bob-public"})
        self.assertNotIn("bob-private", candidate_names)

        _CompatibleHandler.probabilities = {"999999": 1.0}
        fallback = self.alice.post("/api/gateway/route", json={
            "capability": "review", "task": "fallback test",
        })
        self.assertEqual(fallback.status_code, 200, fallback.text)
        self.assertEqual(fallback.json()["agent_id"], self.agents[0].id)
        self.assertNotIn("decision", fallback.json())

        requests_before_bob = len(_CompatibleHandler.requests)
        bob = self.client("bob")
        bob_route = bob.post("/api/gateway/route", json={"capability": "review", "task": "bob only"})
        self.assertEqual(bob_route.status_code, 200, bob_route.text)
        self.assertEqual(bob_route.json()["agent_id"], bob_private.id)
        self.assertNotIn("decision", bob_route.json())
        self.assertEqual(len(_CompatibleHandler.requests), requests_before_bob)


if __name__ == "__main__":
    unittest.main()
