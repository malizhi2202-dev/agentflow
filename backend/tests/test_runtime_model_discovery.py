"""RT-04: authorized on-demand model discovery survives MySQL round trips."""
import datetime
import importlib.util
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from time_utils import utcnow
from models.runtime_registry import RuntimeRegistry
from tests._auth_harness import AuthHarness


class RuntimeModelDiscoveryTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        from routes import runtimes_api
        self.route_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        self.route_patch.start()
        created = self.client("alice").post("/api/runtimes/executors", json={"name": "model-host"})
        self.assertEqual(created.status_code, 201, created.text)
        self.executor = created.json()["executor"]
        self.token = created.json()["token"]
        report = self.client("alice").post("/api/executor/report", headers=self.headers, json={
            "machine": {"id": "spoofed"},
            "runtimes": [
                {"cli": "codex", "protocol_family": "exec", "models": ["passive"]},
                {"cli": "dsh", "protocol_family": "exec", "models": []},
            ],
        })
        self.assertEqual(report.status_code, 200, report.text)
        rows = self.db.query(RuntimeRegistry).all()
        self.codex = next(row for row in rows if row.cli == "codex")
        self.dsh = next(row for row in rows if row.cli == "dsh")

    def tearDown(self):
        self.route_patch.stop()
        super().tearDown()

    @property
    def headers(self):
        return {"X-Executor-ID": self.executor["id"], "X-Executor-Token": self.token}

    def test_owner_public_acl_and_cross_runtime_poll(self):
        owner = self.client("alice")
        bob = self.client("bob")
        admin = self.client("root")
        url = f"/api/runtimes/{self.codex.id}/models"
        self.assertEqual(bob.post(url).status_code, 404)
        self.assertEqual(admin.post(url).status_code, 404)
        started = owner.post(url)
        self.assertEqual(started.status_code, 200, started.text)
        self.assertEqual(started.json()["status"], "pending")
        req_id = started.json()["id"]
        self.assertEqual(owner.get(f"{url}/{req_id}").status_code, 200)
        self.assertEqual(owner.get(f"/api/runtimes/{self.dsh.id}/models/{req_id}").status_code, 404)
        self.assertEqual(bob.get(f"{url}/{req_id}").status_code, 404)
        self.assertEqual(owner.put(f"/api/runtimes/{self.codex.id}/visibility",
                                   json={"public": True}).status_code, 200)
        self.assertEqual(bob.get(f"{url}/{req_id}").status_code, 200)
        self.assertEqual(bob.post(url).status_code, 200)
        self.assertEqual(owner.put(f"/api/runtimes/{self.codex.id}/visibility",
                                   json={"public": False}).status_code, 200)
        self.assertEqual(bob.get(f"{url}/{req_id}").status_code, 404)

    def test_offline_and_pending_running_timeouts(self):
        from models.runtime_model_discovery import RuntimeModelRequest
        from services import runtime_model_discovery
        owner = self.client("alice")
        url = f"/api/runtimes/{self.codex.id}/models"
        self.codex.last_seen = utcnow() - datetime.timedelta(hours=1)
        self.db.commit()
        self.assertEqual(owner.post(url).status_code, 503)
        self.codex.last_seen = utcnow()
        self.db.commit()
        started = owner.post(url)
        self.assertEqual(started.status_code, 200, started.text)
        req_id = started.json()["id"]
        row = self.db.get(RuntimeModelRequest, req_id)
        row.created_at = utcnow() - datetime.timedelta(seconds=31)
        self.db.commit()
        self.assertEqual(owner.get(f"{url}/{req_id}").json()["status"], "timeout")
        self.assertEqual(self.client("alice").post(
            f"/api/executor/runtimes/{self.codex.id}/models/claim", headers=self.headers,
        ).json()["request"], None)
        # Retention is bounded even after a terminal timeout.
        row = self.db.get(RuntimeModelRequest, req_id)
        row.created_at = utcnow() - datetime.timedelta(minutes=3)
        self.db.commit()
        self.assertEqual(owner.get(f"{url}/{req_id}").status_code, 404)
        self.assertEqual(runtime_model_discovery.PENDING_TIMEOUT_SECONDS, 30)

    def test_exact_executor_claim_report_cache_and_force(self):
        owner = self.client("alice")
        url = f"/api/runtimes/{self.codex.id}/models"
        first = owner.post(url).json()
        wrong = self.client("alice").post(
            f"/api/executor/runtimes/{self.dsh.id}/models/{first['id']}/result",
            headers=self.headers, json={"status": "completed", "models": [{"id": "wrong", "label": "Wrong"}]},
        )
        self.assertEqual(wrong.status_code, 404)
        claim = self.client("alice").post(
            f"/api/executor/runtimes/{self.codex.id}/models/claim", headers=self.headers)
        self.assertEqual(claim.status_code, 200, claim.text)
        self.assertEqual(claim.json()["request"]["id"], first["id"])
        self.assertEqual(owner.get(f"{url}/{first['id']}").json()["status"], "running")
        completed = self.client("alice").post(
            f"/api/executor/runtimes/{self.codex.id}/models/{first['id']}/result",
            headers=self.headers, json={
                "status": "completed", "supported": True,
                "models": [{"id": "o3", "label": "o3", "default": True,
                            "thinking": {"supported": ["low", "medium", "high"],
                                         "default": "medium"},
                            "service_tiers": ["priority"]}],
                "unavailable_models": [{"id": "future", "label": "Future", "reason": "upgrade"}],
            },
        )
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(owner.get(f"{url}/{first['id']}").json()["models"][0]["id"], "o3")
        cached = owner.post(url)
        self.assertEqual(cached.status_code, 200, cached.text)
        self.assertTrue(cached.json()["cached"])
        self.assertEqual(cached.json()["status"], "completed")
        self.assertEqual(cached.json()["unavailable_models"][0]["id"], "future")
        self.assertEqual(cached.json()["models"][0]["thinking"]["default"], "medium")
        self.assertEqual(cached.json()["models"][0]["service_tiers"], ["priority"])
        fresh = owner.post(f"{url}?force=true")
        self.assertEqual(fresh.status_code, 200, fresh.text)
        self.assertEqual(fresh.json()["status"], "pending")
        self.assertNotEqual(fresh.json()["id"], first["id"])
        # A repeated report cannot replace a terminal result or poison the cache.
        repeated = self.client("alice").post(
            f"/api/executor/runtimes/{self.codex.id}/models/{first['id']}/result",
            headers=self.headers, json={"status": "completed", "models": [{"id": "poison", "label": "P"}]},
        )
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(owner.post(url).json()["models"][0]["id"], "o3")

    def test_report_requires_claim_and_exact_executor_and_unavailable_is_not_selectable(self):
        from models.runtime_model_discovery import RuntimeModelRequest
        owner = self.client("alice")
        url = f"/api/runtimes/{self.codex.id}/models"
        request_id = owner.post(url).json()["id"]
        result_url = f"/api/executor/runtimes/{self.codex.id}/models/{request_id}/result"
        payload = {"status": "completed", "models": [{"id": "o3", "label": "o3"}]}
        self.assertEqual(owner.post(result_url, headers=self.headers, json=payload).status_code, 400)
        self.assertEqual(owner.post(result_url, json=payload).status_code, 401)
        listed = owner.get("/api/executor/runtimes", headers=self.headers)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual({item["id"] for item in listed.json()["runtimes"]},
                         {self.codex.id, self.dsh.id})
        self.assertEqual(owner.get("/api/executor/runtimes").status_code, 401)
        other = owner.post("/api/runtimes/executors", json={"name": "other-host"}).json()
        other_headers = {"X-Executor-ID": other["executor"]["id"],
                         "X-Executor-Token": other["token"]}
        self.assertEqual(owner.post(result_url, headers=other_headers, json=payload).status_code, 404)
        self.assertEqual(owner.post(
            f"/api/executor/runtimes/{self.codex.id}/models/claim", headers=other_headers,
        ).status_code, 404)
        self.assertEqual(owner.post(
            f"/api/executor/runtimes/{self.codex.id}/models/claim", headers=self.headers,
        ).status_code, 200)
        invalid = owner.post(result_url, headers=self.headers, json={
            "status": "completed", "models": [{"id": "same", "label": "same"}],
            "unavailable_models": [{"id": "same", "label": "same", "reason": "upgrade"}],
        })
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(owner.post(result_url, headers=self.headers, json={
            "status": "completed", "models": [], "unavailable_models": [
                {"id": "future", "label": "Future", "reason": "upgrade"}],
        }).status_code, 200)
        body = owner.get(f"{url}/{request_id}").json()
        self.assertEqual(body["models"], [])
        self.assertEqual(body["unavailable_models"][0]["id"], "future")
        self.assertEqual(self.db.get(RuntimeModelRequest, request_id).status, "completed")

    def test_running_timeout_and_failed_or_fallback_report_preserve_last_good_cache(self):
        from models.runtime_model_discovery import RuntimeModelRequest
        owner = self.client("alice")
        url = f"/api/runtimes/{self.codex.id}/models"
        first_id = owner.post(url).json()["id"]
        claim_url = f"/api/executor/runtimes/{self.codex.id}/models/claim"
        report_url = lambda rid: f"/api/executor/runtimes/{self.codex.id}/models/{rid}/result"
        self.assertEqual(owner.post(claim_url, headers=self.headers).status_code, 200)
        self.assertEqual(owner.post(report_url(first_id), headers=self.headers, json={
            "status": "completed", "models": [{"id": "good", "label": "Good"}],
        }).status_code, 200)
        failed_id = owner.post(f"{url}?force=true").json()["id"]
        self.assertEqual(owner.post(claim_url, headers=self.headers).json()["request"]["id"], failed_id)
        self.assertEqual(owner.post(report_url(failed_id), headers=self.headers,
                                    json={"status": "failed", "error": "CLI unavailable"}).status_code, 200)
        self.assertEqual(owner.post(url).json()["models"][0]["id"], "good")
        fallback_id = owner.post(f"{url}?force=true").json()["id"]
        self.assertEqual(owner.post(claim_url, headers=self.headers).json()["request"]["id"], fallback_id)
        self.assertEqual(owner.post(report_url(fallback_id), headers=self.headers, json={
            "status": "completed", "fallback": True,
            "models": [{"id": "static", "label": "Static"}],
        }).status_code, 200)
        self.assertEqual(owner.post(url).json()["models"][0]["id"], "good")
        timeout_id = owner.post(f"{url}?force=true").json()["id"]
        self.assertEqual(owner.post(claim_url, headers=self.headers).json()["request"]["id"], timeout_id)
        row = self.db.get(RuntimeModelRequest, timeout_id)
        row.run_started_at = utcnow() - datetime.timedelta(seconds=61)
        self.db.commit()
        self.assertEqual(owner.get(f"{url}/{timeout_id}").json()["status"], "timeout")
        self.assertEqual(owner.post(report_url(timeout_id), headers=self.headers,
                                    json={"status": "completed", "models": [{"id": "late"}]}).status_code, 200)
        self.assertEqual(owner.post(url).json()["models"][0]["id"], "good")

    def test_real_http_mysql_daemon_claims_local_cli_and_polls_result(self):
        """The actual FastAPI route and daemon urllib client exchange a request."""
        import uvicorn
        from pathlib import Path

        script = Path(__file__).resolve().parents[2] / "scripts" / "runtime-daemon.py"
        spec = importlib.util.spec_from_file_location("rt04_daemon", script)
        daemon = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(daemon)
        with tempfile.TemporaryDirectory() as tmp:
            cli = Path(tmp) / "model-cli"
            cli.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "if 'app-server' in sys.argv:\n"
                "    for line in sys.stdin:\n"
                "        request = json.loads(line)\n"
                "        if 'id' not in request:\n"
                "            continue\n"
                "        result = {'data': [\n"
                "            {'model': 'provider/live-a', 'displayName': 'Live A'},\n"
                "            {'model': 'provider/live-b', 'displayName': 'Live B'},\n"
                "        ], 'nextCursor': None} if request['method'] == 'model/list' else {}\n"
                "        print(json.dumps({'id': request['id'], 'result': result}), flush=True)\n"
                "else:\n"
                "    print('v1')\n"
            )
            cli.chmod(0o755)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(
                self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none"))
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 10
                while not server.started and thread.is_alive() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(server.started)
                url = f"/api/runtimes/{self.codex.id}/models"
                started = self.client("alice").post(url)
                self.assertEqual(started.status_code, 200, started.text)
                with patch.object(daemon, "resolve", return_value=([os.fspath(cli)], "test-cli")):
                    self.assertTrue(daemon.execute_model_discovery_requests(
                        f"http://127.0.0.1:{port}", self.executor["id"], self.token))
                result = self.client("alice").get(f"{url}/{started.json()['id']}")
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.json()["status"], "completed")
                self.assertEqual([m["id"] for m in result.json()["models"]],
                                 ["provider/live-a", "provider/live-b"])
            finally:
                server.should_exit = True
                thread.join(timeout=10)
                self.assertFalse(thread.is_alive())

    @unittest.skipUnless(os.environ.get("AGENTFLOW_RT04_REAL_CODEX") == "1",
                         "requires an authenticated local Codex CLI")
    def test_real_codex_cli_executor_http_discovery(self):
        """Exercise the full HTTP claim/report path against this host's Codex catalog."""
        import uvicorn
        from pathlib import Path

        script = Path(__file__).resolve().parents[2] / "scripts" / "runtime-daemon.py"
        spec = importlib.util.spec_from_file_location("rt04_live_codex_daemon", script)
        daemon = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(daemon)
        argv, source = daemon.resolve("codex", daemon.PROBES["codex"][1])
        self.assertIsNotNone(argv, "no local Codex CLI was discovered")
        self.assertIn(source, {"path", "known"})

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error",
            lifespan="off", ws="none"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started)
            url = f"/api/runtimes/{self.codex.id}/models"
            started = self.client("alice").post(url)
            self.assertEqual(started.status_code, 200, started.text)
            self.assertTrue(daemon.execute_model_discovery_requests(
                f"http://127.0.0.1:{port}", self.executor["id"], self.token))

            result = self.client("alice").get(f"{url}/{started.json()['id']}")
            self.assertEqual(result.status_code, 200, result.text)
            body = result.json()
            self.assertEqual(body["status"], "completed", body)
            models = body["models"]
            unavailable = body["unavailable_models"]
            self.assertGreater(len(models), 0, body)
            model_ids = [model["id"] for model in models]
            unavailable_ids = [model["id"] for model in unavailable]
            self.assertEqual(len(model_ids), len(set(model_ids)))
            self.assertFalse(set(model_ids) & set(unavailable_ids))
            self.assertLessEqual(sum(bool(model.get("default")) for model in models), 1)
            for model in models:
                self.assertTrue(isinstance(model.get("label"), str) and model["label"])
                self.assertTrue(isinstance(model.get("thinking", {}).get("supported", []), list))
                self.assertTrue(isinstance(model.get("service_tiers", []), list))
                supported = model.get("thinking", {}).get("supported", [])
                default = model.get("thinking", {}).get("default")
                self.assertTrue(default is None or default in supported, model)
            self.assertTrue(all(isinstance(model.get("reason"), str) and model["reason"]
                                for model in unavailable))
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive())

    @unittest.skipUnless(os.environ.get("AGENTFLOW_RT04_REAL_HERMES") == "1",
                         "requires a configured local Hermes ACP runtime")
    def test_real_hermes_cli_executor_http_discovery(self):
        """Exercise Hermes ACP discovery through authenticated executor HTTP."""
        import uvicorn
        from pathlib import Path

        report = self.client("alice").post("/api/executor/report", headers=self.headers, json={
            "machine": {"id": "rt04-hermes-live"},
            "runtimes": [{"cli": "hermes", "protocol_family": "stdio", "models": []}],
        })
        self.assertEqual(report.status_code, 200, report.text)
        runtime = self.db.query(RuntimeRegistry).filter_by(cli="hermes").one()

        script = Path(__file__).resolve().parents[2] / "scripts" / "runtime-daemon.py"
        spec = importlib.util.spec_from_file_location("rt04_live_hermes_daemon", script)
        daemon = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(daemon)
        argv, source = daemon.resolve("hermes", daemon.PROBES["hermes"][1])
        self.assertIsNotNone(argv, "no local Hermes CLI was discovered")
        self.assertIn(source, {"path", "known"})

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error",
            lifespan="off", ws="none"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started)
            url = f"/api/runtimes/{runtime.id}/models"
            started = self.client("alice").post(url)
            self.assertEqual(started.status_code, 200, started.text)
            self.assertTrue(daemon.execute_model_discovery_requests(
                f"http://127.0.0.1:{port}", self.executor["id"], self.token))
            result = self.client("alice").get(f"{url}/{started.json()['id']}")
            self.assertEqual(result.status_code, 200, result.text)
            body = result.json()
            self.assertEqual(body["status"], "completed", body)
            self.assertGreater(len(body["models"]), 0)
            self.assertEqual(sum(bool(model.get("default")) for model in body["models"]), 1)
            self.assertTrue(all(model.get("provider") for model in body["models"]))
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive())

    def test_profile_disable_fences_claim_and_report(self):
        from models.workspace import Workspace
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        root = self.client("root")
        created = root.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
            "display_name": "RT04 profile", "runtime_type": "codex",
            "command_name": "company-codex", "fixed_args": ["--profile", "team"],
        })
        self.assertEqual(created.status_code, 201, created.text)
        profile_id = created.json()["id"]
        report = self.client("alice").post("/api/executor/report", headers=self.headers, json={
            "runtimes": [{"cli": "codex", "protocol_family": "codex", "profile_id": profile_id}],
        })
        self.assertEqual(report.status_code, 200, report.text)
        runtime = self.db.query(RuntimeRegistry).filter_by(profile_id=profile_id).one()
        owner = self.client("alice")
        url = f"/api/runtimes/{runtime.id}/models"
        started = owner.post(url)
        self.assertEqual(started.status_code, 200, started.text)
        request_id = started.json()["id"]
        self.assertEqual(owner.post(f"/api/executor/runtimes/{runtime.id}/models/claim",
                                    headers=self.headers).status_code, 200)
        disabled = root.patch(
            f"/api/workspaces/{workspace_id}/runtime-profiles/{profile_id}",
            json={"enabled": False})
        self.assertEqual(disabled.status_code, 200, disabled.text)
        self.assertEqual(owner.post(f"{url}?force=true").status_code, 503)
        result = owner.post(f"/api/executor/runtimes/{runtime.id}/models/{request_id}/result",
                            headers=self.headers, json={
                                "status": "completed", "models": [{"id": "stale", "label": "Stale"}],
                            })
        self.assertEqual(result.status_code, 404)

    def test_cache_age_queues_one_refresh_and_expired_pending_does_not_block_next_refresh(self):
        from models.runtime_model_discovery import RuntimeModelCatalog, RuntimeModelRequest
        owner = self.client("alice")
        url = f"/api/runtimes/{self.codex.id}/models"
        request_id = owner.post(url).json()["id"]
        claim_url = f"/api/executor/runtimes/{self.codex.id}/models/claim"
        self.assertEqual(owner.post(claim_url, headers=self.headers).status_code, 200)
        self.assertEqual(owner.post(
            f"/api/executor/runtimes/{self.codex.id}/models/{request_id}/result",
            headers=self.headers, json={"status": "completed", "models": [{"id": "good"}]},
        ).status_code, 200)
        catalog = self.db.get(RuntimeModelCatalog, self.codex.id)
        catalog.stored_at = utcnow() - datetime.timedelta(seconds=61)
        self.db.commit()
        first = owner.post(url).json()
        self.assertTrue(first["cached"])
        pending = self.db.query(RuntimeModelRequest).filter_by(
            runtime_id=self.codex.id, status="pending").all()
        self.assertEqual(len(pending), 1)
        self.assertTrue(owner.post(url).json()["cached"])
        self.assertEqual(self.db.query(RuntimeModelRequest).filter_by(
            runtime_id=self.codex.id, status="pending").count(), 1)
        pending[0].created_at = utcnow() - datetime.timedelta(seconds=31)
        stale_id = pending[0].id
        self.db.commit()
        self.assertTrue(owner.post(url).json()["cached"])
        refreshed = self.db.query(RuntimeModelRequest).filter_by(
            runtime_id=self.codex.id, status="pending").all()
        self.assertEqual(len(refreshed), 1)
        self.assertNotEqual(refreshed[0].id, stale_id)
        self.assertEqual(self.db.get(RuntimeModelRequest, stale_id).status, "timeout")

    def test_catalog_rows_are_removed_with_runtime(self):
        from models.runtime_model_discovery import RuntimeModelCatalog, RuntimeModelRequest
        owner = self.client("alice")
        url = f"/api/runtimes/{self.codex.id}/models"
        request_id = owner.post(url).json()["id"]
        self.assertEqual(owner.post(
            f"/api/executor/runtimes/{self.codex.id}/models/claim", headers=self.headers,
        ).status_code, 200)
        self.assertEqual(owner.post(
            f"/api/executor/runtimes/{self.codex.id}/models/{request_id}/result",
            headers=self.headers, json={"status": "completed", "models": [{"id": "good"}]},
        ).status_code, 200)
        runtime_id = self.codex.id
        self.db.delete(self.codex)
        self.db.commit()
        self.assertIsNone(self.db.get(RuntimeModelCatalog, runtime_id))
        self.assertIsNone(self.db.get(RuntimeModelRequest, request_id))


if __name__ == "__main__":
    unittest.main()
