"""RT-05: runtime-local skill discovery/import stays owner-scoped and durable."""
import importlib.util
import datetime
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from models.runtime_registry import RuntimeRegistry
from models.tool import Tool
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class RuntimeLocalSkillsTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        from routes import runtimes_api
        self.route_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        self.route_patch.start()
        created = self.client("alice").post("/api/runtimes/executors", json={"name": "skill-host"})
        self.assertEqual(created.status_code, 201, created.text)
        self.executor = created.json()["executor"]
        self.executor_headers = {"X-Executor-ID": self.executor["id"],
                                 "X-Executor-Token": created.json()["token"]}
        result = self.client("alice").post("/api/executor/report", headers=self.executor_headers, json={
            "machine": {"id": "host"},
            "runtimes": [{"cli": "codex", "protocol_family": "exec", "models": []}],
        })
        self.assertEqual(result.status_code, 200, result.text)
        self.runtime = self.db.query(RuntimeRegistry).filter_by(cli="codex").one()

    def tearDown(self):
        self.route_patch.stop()
        super().tearDown()

    def test_automatic_discovery_snapshot_and_executor_authorization(self):
        from models.runtime_local_skill import RuntimeLocalSkillRequest
        base = f"/api/runtimes/{self.runtime.id}/local-skills"
        owner = self.client("alice")
        self.assertEqual(owner.get(base).json()["status"], "never_scanned")
        self.assertEqual(self.client("bob").get(base).status_code, 404)
        self.assertEqual(self.client("root").get(base).status_code, 404)
        before = self.db.query(Tool).count()
        claim = owner.post(base.replace('/api/runtimes/', '/api/executor/runtimes/') + '/claim',
                           headers=self.executor_headers)
        self.assertEqual(claim.status_code, 200, claim.text)
        request = claim.json()["request"]
        self.assertEqual(request["kind"], "discover")
        result_base = base.replace('/api/runtimes/', '/api/executor/runtimes/')
        self.assertIsNone(owner.post(result_base + '/claim', headers=self.executor_headers).json()["request"])
        self.assertEqual(self.db.query(RuntimeLocalSkillRequest).count(), 1)
        report = owner.post(result_base + f"/{request['id']}/result", headers=self.executor_headers,
                            json={"status": "completed", "supported": True, "skills": []})
        self.assertEqual(report.status_code, 200, report.text)
        self.assertEqual(owner.get(base).json()["status"], "completed")
        self.assertEqual(owner.get(base).json()["skills"], [])
        self.assertEqual(self.db.query(Tool).count(), before)
        self.assertIsNone(owner.post(result_base + '/claim', headers=self.executor_headers).json()["request"])
        created = self.client("bob").post('/api/runtimes/executors', json={"name": "other"}).json()
        wrong = {"X-Executor-ID": created["executor"]["id"], "X-Executor-Token": created["token"]}
        self.assertEqual(self.client("bob").post(result_base + '/claim', headers=wrong).status_code, 404)

    def test_concurrent_first_contact_coalesces_under_runtime_lock(self):
        from services import runtime_local_skills
        from models.runtime_local_skill import RuntimeLocalSkillRequest
        barrier = threading.Barrier(2)
        results, errors = [], []
        def worker():
            session = self.Session()
            try:
                barrier.wait(timeout=5)
                results.append(runtime_local_skills.claim(session, self.runtime.id, self.executor["id"]))
            except Exception as exc:
                session.rollback()
                errors.append(type(exc).__name__)
            finally:
                session.close()
        workers = [threading.Thread(target=worker) for _ in range(2)]
        for worker_thread in workers:
            worker_thread.start()
        for worker_thread in workers:
            worker_thread.join(timeout=10)
        self.assertFalse(any(worker_thread.is_alive() for worker_thread in workers))
        self.assertEqual(errors, [])
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.db.query(RuntimeLocalSkillRequest).count(), 1)

    def test_only_runtime_owner_can_discover_or_poll_even_when_runtime_is_public(self):
        owner, bob, admin = self.client("alice"), self.client("bob"), self.client("root")
        base = f"/api/runtimes/{self.runtime.id}/local-skills"
        self.assertEqual(bob.post(base).status_code, 404)
        self.assertEqual(admin.post(base).status_code, 404)
        self.assertEqual(owner.put(f"/api/runtimes/{self.runtime.id}/visibility",
                                   json={"public": True}).status_code, 200)
        created = owner.post(base)
        self.assertEqual(created.status_code, 200, created.text)
        request_id = created.json()["id"]
        self.assertEqual(bob.get(f"{base}/{request_id}").status_code, 404)
        self.assertEqual(admin.get(f"{base}/{request_id}").status_code, 404)
        self.assertEqual(owner.get(f"{base}/{request_id}").json()["status"], "pending")

    def test_executor_claim_report_and_import_creates_private_skill_for_requester(self):
        owner = self.client("alice")
        list_base = f"/api/runtimes/{self.runtime.id}/local-skills"
        listed = owner.post(list_base)
        self.assertEqual(listed.status_code, 200, listed.text)
        list_id = listed.json()["id"]
        claim_url = f"/api/executor/runtimes/{self.runtime.id}/local-skills/claim"
        claimed = owner.post(claim_url, headers=self.executor_headers)
        self.assertEqual(claimed.status_code, 200, claimed.text)
        self.assertEqual(claimed.json()["request"]["id"], list_id)
        list_result = owner.post(
            f"/api/executor/runtimes/{self.runtime.id}/local-skills/{list_id}/result",
            headers=self.executor_headers,
            json={"status": "completed", "supported": True, "skills": [{
                "key": "codex:review", "name": "Review", "description": "Review code",
                "source_path": "/home/alice/.codex/skills/review", "provider": "codex",
                "file_count": 1,
            }]},
        )
        self.assertEqual(list_result.status_code, 200, list_result.text)
        self.assertEqual(owner.get(f"{list_base}/{list_id}").json()["skills"][0]["key"], "codex:review")

        imported = owner.post(f"{list_base}/import", json={"skill_key": "codex:review"})
        self.assertEqual(imported.status_code, 200, imported.text)
        import_id = imported.json()["id"]
        next_claim = owner.post(claim_url, headers=self.executor_headers).json()["request"]
        self.assertEqual(next_claim["id"], import_id)
        self.assertEqual(next_claim["kind"], "import")
        report = owner.post(
            f"/api/executor/runtimes/{self.runtime.id}/local-skills/{import_id}/result",
            headers=self.executor_headers,
            json={"status": "completed", "skill": {
                "name": "Review", "description": "Review code", "content_md": "# Review",
                "files": [{"path": "SKILL.md", "content": "# Review"}],
            }},
        )
        self.assertEqual(report.status_code, 200, report.text)
        body = owner.get(f"{list_base}/import/{import_id}").json()
        self.assertEqual(body["status"], "completed")
        tool = self.db.get(Tool, body["tool_id"])
        self.assertEqual(tool.owner_id, "alice")
        self.assertEqual(tool.type, "skill")
        self.assertEqual(tool.visibility, "private")
        self.assertEqual(tool.content_md, "# Review")
        self.assertEqual(tool.files_json, [{"path": "SKILL.md", "content": "# Review"}])

    def test_wrong_executor_and_unsafe_import_bundle_are_rejected_without_tool_write(self):
        owner = self.client("alice")
        base = f"/api/runtimes/{self.runtime.id}/local-skills"
        req = owner.post(f"{base}/import", json={"skill_key": "codex:review"})
        self.assertEqual(req.status_code, 200, req.text)
        request_id = req.json()["id"]
        result_url = f"/api/executor/runtimes/{self.runtime.id}/local-skills/{request_id}/result"
        self.assertEqual(owner.post(result_url, headers=self.executor_headers, json={
            "status": "completed", "skill": {"name": "Review", "files": []},
        }).status_code, 400)
        claim_url = f"/api/executor/runtimes/{self.runtime.id}/local-skills/claim"
        self.assertEqual(owner.post(claim_url, headers=self.executor_headers).json()["request"]["id"], request_id)
        unsafe = owner.post(result_url, headers=self.executor_headers, json={
            "status": "completed", "skill": {"name": "Review", "content_md": "# Review",
                "files": [{"path": "../../outside", "content": "pwn"}]},
        })
        self.assertEqual(unsafe.status_code, 400, unsafe.text)
        self.assertEqual(self.db.query(Tool).count(), 0)

    def test_name_conflict_requires_explicit_owner_checked_overwrite(self):
        from models.runtime_local_skill import RuntimeLocalSkillRequest
        owner = self.client("alice")
        existing = Tool(owner_id="alice", owner_kind="personal", type="skill", name="Review",
                        description="old", content_md="# old", files_json=[], config_json={},
                        status="active", visibility="private")
        self.db.add(existing)
        self.db.commit()
        base = f"/api/runtimes/{self.runtime.id}/local-skills/import"
        first = owner.post(base, json={"skill_key": "codex:provider:review"}).json()
        claim_url = f"/api/executor/runtimes/{self.runtime.id}/local-skills/claim"
        result_url = f"/api/executor/runtimes/{self.runtime.id}/local-skills/{first['id']}/result"
        owner.post(claim_url, headers=self.executor_headers)
        self.assertEqual(owner.post(result_url, headers=self.executor_headers, json={
            "status": "completed", "skill": {"name": "Review", "content_md": "# refreshed",
                "files": [{"path": "SKILL.md", "content": "# refreshed"}]},
        }).status_code, 200)
        conflict = owner.get(f"{base}/{first['id']}").json()
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["existing_tool_id"], existing.id)
        self.assertEqual(existing.content_md, "# old")

        overwrite = owner.post(base, json={"skill_key": "codex:provider:review",
                                           "action": "overwrite", "target_tool_id": existing.id}).json()
        owner.post(claim_url, headers=self.executor_headers)
        overwrite_url = f"/api/executor/runtimes/{self.runtime.id}/local-skills/{overwrite['id']}/result"
        self.assertEqual(owner.post(overwrite_url, headers=self.executor_headers, json={
            "status": "completed", "skill": {"name": "Review", "content_md": "# refreshed",
                "files": [{"path": "SKILL.md", "content": "# refreshed"}]},
        }).status_code, 200)
        outcome = owner.get(f"{base}/{overwrite['id']}").json()
        self.assertEqual(outcome["status"], "completed")
        self.assertEqual(outcome["tool_id"], existing.id)
        self.assertEqual(self.db.query(Tool).filter_by(owner_id="alice", type="skill").count(), 1)
        self.assertEqual(self.db.query(Tool).populate_existing().filter_by(id=existing.id).one().content_md,
                         "# refreshed")

    def test_timeout_is_terminal_and_late_import_report_cannot_write_skill(self):
        from models.runtime_local_skill import RuntimeLocalSkillRequest
        owner = self.client("alice")
        base = f"/api/runtimes/{self.runtime.id}/local-skills/import"
        request = owner.post(base, json={"skill_key": "codex:provider:review"}).json()
        owner.post(f"/api/executor/runtimes/{self.runtime.id}/local-skills/claim",
                   headers=self.executor_headers)
        row = self.db.get(RuntimeLocalSkillRequest, request["id"])
        row.run_started_at = utcnow() - datetime.timedelta(seconds=61)
        self.db.commit()
        self.assertEqual(owner.get(f"{base}/{request['id']}").json()["status"], "timeout")
        late = owner.post(f"/api/executor/runtimes/{self.runtime.id}/local-skills/{request['id']}/result",
                          headers=self.executor_headers,
                          json={"status": "completed", "skill": {"name": "Late", "files": [
                              {"path": "SKILL.md", "content": "# late"}]}})
        self.assertEqual(late.status_code, 200, late.text)
        self.assertEqual(self.db.query(Tool).count(), 0)

    def test_real_daemon_http_mysql_scans_and_imports_a_local_codex_skill(self):
        import uvicorn

        script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..",
                                              "scripts", "runtime-daemon.py"))
        spec = importlib.util.spec_from_file_location("rt05_live_daemon", script)
        daemon = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(daemon)
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "skills", "review")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as handle:
                handle.write("---\nname: Review\ndescription: Live local skill\n---\n# Review\n")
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
                client = self.client("alice")
                self.assertEqual(client.get("/api/executor/runtimes", headers=self.executor_headers).status_code,
                                 200)
                base = f"/api/runtimes/{self.runtime.id}/local-skills"
                with patch.dict(os.environ, {"CODEX_HOME": tmp}):
                    self.assertTrue(daemon.execute_local_skill_requests(
                        f"http://127.0.0.1:{port}", self.executor["id"],
                        self.executor_headers["X-Executor-Token"]))
                discovered = client.get(base)
                self.assertEqual(discovered.status_code, 200, discovered.text)
                self.assertEqual(discovered.json()["skills"][0]["name"], "Review")
                imported = client.post(f"{base}/import", json={
                    "skill_key": discovered.json()["skills"][0]["key"]})
                self.assertEqual(imported.status_code, 200, imported.text)
                with patch.dict(os.environ, {"CODEX_HOME": tmp}):
                    self.assertTrue(daemon.execute_local_skill_requests(
                        f"http://127.0.0.1:{port}", self.executor["id"],
                        self.executor_headers["X-Executor-Token"]))
                outcome = client.get(f"{base}/import/{imported.json()['id']}")
                self.assertEqual(outcome.status_code, 200, outcome.text)
                self.assertEqual(outcome.json()["status"], "completed")
                tool = self.db.get(Tool, outcome.json()["tool_id"])
                self.assertEqual(tool.owner_id, "alice")
                self.assertEqual(tool.content_md.splitlines()[-1], "# Review")
            finally:
                server.should_exit = True
                thread.join(timeout=10)
                self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
