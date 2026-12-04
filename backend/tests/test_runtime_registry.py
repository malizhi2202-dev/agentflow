"""v22 · §6.28 运行时发现：服务层 + 端点（AC-1…AC-8、AC-10）。

口径：
- AC-1 幂等 upsert（同 machine×cli×protocol 永远只有 1 行）
- AC-2 daemon token fail-closed（未配置 503 / 不符 401）
- AC-3 online/offline 读侧现算（>180s = offline，记录不删）
- AC-4 private 仅 owner 可见；可见性只有 owner 能改，非 owner 拿 404（不泄露存在性）
- AC-5 模型目录不可读要显式（models=[] 且 models_error 非空）
- AC-6 bound_agents = 精确 runtime_registry_id 绑定计数
- AC-7 凭据类键被忽略（不落库）
- AC-8 capabilities 缺失记空数组（按最老客户端处理）
- AC-10 不触碰调度：本模块不 import scheduler/engine
"""
from time_utils import utcnow
import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

import config
import database
from models.agent import Agent
from models.runtime_registry import RuntimeRegistry
from models.runtime_executor import RuntimeExecutor
from models.declarative import ChangeLog
from services import runtime_registry as rr
from services import declarative

from tests._auth_harness import AuthHarness, PW  # noqa: E402

TOKEN = "daemon-test-token"


def report_payload(machine="ws-1", clis=None, **over):
    clis = clis or [{
        "cli": "hermes", "protocol_family": "stdio",
        "binary_path": "/home/u/.hermes/venv/bin/hermes", "source_file": "known",
        "version": "v0.18.0", "models": ["deepseek-chat", "deepseek-reasoner"],
        "capabilities": ["session_resume", "model_list"],
    }]
    body = {"machine": {"id": machine, "name": "workstation"}, "runtimes": clis}
    body.update(over)
    return body


class TestServiceLayer(unittest.TestCase):
    def setUp(self):
        from sqlalchemy.orm import sessionmaker
        from tests._mysql_harness import reset_mysql_test_engine

        self.engine = reset_mysql_test_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self.db = self.Session()

    def tearDown(self):
        self.db.close()

    def test_task_readiness_requires_active_executor_versioned_capability_and_online_heartbeat(self):
        executor = RuntimeExecutor(id="exec-ready", owner_id="alice", machine_id="machine-ready",
                                   name="ready", token_digest="a" * 64)
        runtime = RuntimeRegistry(machine_id="machine-ready", machine_name="ready", cli="codex",
                                  executor_id="exec-ready", owner_id="alice",
                                  capabilities_json='["task_execute_v1"]', last_seen=utcnow())
        self.db.add_all([executor, runtime])
        self.db.flush()
        self.assertTrue(rr._task_execution_ready(self.db, runtime))
        runtime.cli = "hermes"
        self.assertFalse(rr._task_execution_ready(self.db, runtime))
        runtime.cli = "codex"
        runtime.capabilities_json = '["model_list"]'
        self.assertFalse(rr._task_execution_ready(self.db, runtime))
        runtime.capabilities_json = '["task_execute_v1"]'
        executor.revoked_at = utcnow()
        self.db.flush()
        self.assertFalse(rr._task_execution_ready(self.db, runtime))
        executor.revoked_at = None
        runtime.last_seen = utcnow() - datetime.timedelta(seconds=config.RUNTIME_OFFLINE_AFTER_SECONDS + 1)
        self.db.flush()
        self.assertFalse(rr._task_execution_ready(self.db, runtime))

    # AC-1
    def test_report_is_idempotent(self):
        rr.report(self.db, "alice", report_payload())
        rr.report(self.db, "alice", report_payload(clis=[{
            "cli": "hermes", "protocol_family": "stdio", "version": "v0.19.0",
            "models": ["deepseek-chat"],
        }]))
        rows = self.db.query(RuntimeRegistry).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].version, "v0.19.0")      # 更新为最后一次
        self.assertEqual(json.loads(rows[0].models_json), ["deepseek-chat"])

    def test_runtime_change_stream_respects_visibility_and_refreshes_on_retraction(self):
        rr.report(self.db, "alice", report_payload())
        row = self.db.query(RuntimeRegistry).one()
        self.assertEqual(self.db.query(ChangeLog).filter_by(resource_type="runtime").count(), 1)
        rr.report(self.db, "alice", report_payload())
        self.assertEqual(self.db.query(ChangeLog).filter_by(resource_type="runtime").count(), 1)
        owner = {"id": "alice", "role": "member"}
        other = {"id": "bob", "role": "member"}
        self.assertEqual(len(declarative.list_visible_changes(self.db, owner)[0]), 1)
        self.assertEqual(declarative.list_visible_changes(self.db, other)[0], [])

        rr.set_visibility(self.db, row.id, "alice", True)
        public_events = declarative.list_visible_changes(self.db, other)[0]
        self.assertEqual(len(public_events), 2)
        self.assertTrue(all(declarative.can_view_change(self.db, event, other)
                            for event in public_events))

        rr.set_visibility(self.db, row.id, "alice", False)
        retraction = declarative.list_visible_changes(
            self.db, other, since=public_events[-1]["id"])[0]
        self.assertEqual(len(retraction), 1)
        self.assertTrue(declarative.can_view_change(self.db, retraction[0], other))
        self.assertEqual(rr.list_runtimes(self.db, "bob"), [])

    # AC-3
    def test_offline_after_threshold_keeps_row(self):
        rr.report(self.db, "alice", report_payload())
        row = self.db.query(RuntimeRegistry).first()
        self.assertEqual(rr.list_runtimes(self.db, "alice")[0]["status"], "online")

        row.last_seen = utcnow() - datetime.timedelta(
            seconds=config.RUNTIME_OFFLINE_AFTER_SECONDS + 20)
        self.db.commit()
        listed = rr.list_runtimes(self.db, "alice")
        self.assertEqual(listed[0]["status"], "offline")
        self.assertEqual(len(listed), 1, "离线不能删记录")

    # AC-4
    def test_private_hidden_from_others_public_visible(self):
        rr.report(self.db, "alice", report_payload())
        self.assertEqual(rr.list_runtimes(self.db, "bob"), [])          # 默认 private
        rid = self.db.query(RuntimeRegistry).first().id
        rr.set_visibility(self.db, rid, "alice", True)
        self.assertEqual(len(rr.list_runtimes(self.db, "bob")), 1)       # 公开可见
        self.assertFalse(rr.list_runtimes(self.db, "bob")[0]["mine"])
        self.assertTrue(rr.list_runtimes(self.db, "alice")[0]["mine"])

    def test_visibility_non_owner_is_not_found(self):
        rr.report(self.db, "alice", report_payload())
        rid = self.db.query(RuntimeRegistry).first().id
        with self.assertRaises(rr.NotFound):
            rr.set_visibility(self.db, rid, "bob", True)
        with self.assertRaises(rr.NotFound):
            rr.set_visibility(self.db, 999999, "alice", True)
        # 失败不改数据
        self.assertEqual(self.db.query(RuntimeRegistry).first().visibility, "private")

    def test_admin_does_not_bypass_ownership(self):
        rr.report(self.db, "alice", report_payload())
        rid = self.db.query(RuntimeRegistry).first().id
        with self.assertRaises(rr.NotFound):
            rr.set_visibility(self.db, rid, "root", True)

    # AC-5
    def test_models_error_is_explicit(self):
        rr.report(self.db, "alice", report_payload(clis=[{
            "cli": "codex", "protocol_family": "exec", "models": [],
            "models_error": "--list-models 不支持",
        }]))
        listed = rr.list_runtimes(self.db, "alice")
        self.assertEqual(listed[0]["models"], [])
        self.assertEqual(listed[0]["models_error"], "--list-models 不支持")

    # Exact runtime binding is the only safe count for delete planning.
    def test_bound_agents_counts_by_registry_id(self):
        rr.report(self.db, "alice", report_payload(clis=[
            {"cli": "codex", "protocol_family": "exec"},
            {"cli": "dsh", "protocol_family": "exec"},
        ]))
        codex = self.db.query(RuntimeRegistry).filter_by(cli="codex").one()
        dsh = self.db.query(RuntimeRegistry).filter_by(cli="dsh").one()
        self.db.add_all([
            Agent(owner_id="alice", name="A1", model_provider="deepseek",
                  model_name="deepseek-flash", api_key_encrypted="x", runtime="codex",
                  runtime_registry_id=codex.id),
            Agent(owner_id="alice", name="A2", model_provider="deepseek",
                  model_name="deepseek-flash", api_key_encrypted="x", runtime="codex",
                  runtime_registry_id=codex.id),
            Agent(owner_id="alice", name="A3", model_provider="deepseek",
                  model_name="deepseek-flash", api_key_encrypted="x", runtime="dsh",
                  runtime_registry_id=dsh.id),
            Agent(owner_id="alice", name="A4", model_provider="deepseek",
                  model_name="deepseek-flash", api_key_encrypted="x", runtime="codex"),
        ])
        self.db.commit()
        listed = rr.list_runtimes(self.db, "alice")
        self.assertEqual({row["cli"]: row["bound_agents"] for row in listed},
                         {"codex": 2, "dsh": 1})

    def test_runtime_custom_name_survives_daemon_report_and_machine_batch(self):
        rr.report(self.db, "alice", report_payload(clis=[
            {"cli": "codex", "protocol_family": "exec"},
            {"cli": "dsh", "protocol_family": "exec"},
        ]))
        rows = rr.list_runtimes(self.db, "alice")
        codex_id = next(row["id"] for row in rows if row["cli"] == "codex")
        rr.rename_runtime(self.db, codex_id, "alice", "  编码专用  ", apply_to_machine=False)
        rr.report(self.db, "alice", report_payload(clis=[
            {"cli": "codex", "protocol_family": "exec"},
            {"cli": "dsh", "protocol_family": "exec"},
        ]))
        names = {row["cli"]: row["custom_name"] for row in rr.list_runtimes(self.db, "alice")}
        self.assertEqual(names, {"codex": "编码专用", "dsh": ""})
        rr.rename_runtime(self.db, codex_id, "alice", "整台开发机", apply_to_machine=True)
        self.assertEqual({row["custom_name"] for row in rr.list_runtimes(self.db, "alice")},
                         {"整台开发机"})
        rr.rename_runtime(self.db, codex_id, "alice", "  ", apply_to_machine=False)
        self.assertEqual(next(row for row in rr.list_runtimes(self.db, "alice")
                              if row["cli"] == "codex")["custom_name"], "")

    # AC-8
    def test_capabilities_missing_is_empty(self):
        rr.report(self.db, "alice", report_payload(clis=[
            {"cli": "dsh", "protocol_family": "exec", "version": "0.1.3"}   # 没声明 capability
        ]))
        listed = rr.list_runtimes(self.db, "alice")
        self.assertEqual(listed[0]["capabilities"], [])

    # AC-10
    def test_does_not_touch_scheduling(self):
        with open(rr.__file__, encoding="utf-8") as fh:
            src = fh.read()
        for forbidden in ("scheduler_service", "reconcile", "engine."):
            self.assertNotIn(forbidden, src,
                             f"运行时发现不该依赖调度（{forbidden}）")

    # 入参校验
    def test_bad_payload_rejected(self):
        for bad in ({"runtimes": []}, {"machine": {}, "runtimes": [{"cli": "x"}]},
                    {"machine": {"id": "m"}, "runtimes": []}):
            with self.assertRaises(rr.RegistryError):
                rr.report(self.db, "alice", bad)


class TestRoutes(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        AuthHarness.setUp(self)
        import routes.daemon_api as daemon_api
        import routes.runtimes_api as runtimes_api

        self._extra = [
            patch.object(daemon_api, "SessionLocal", self.Session),
            patch.object(runtimes_api, "SessionLocal", self.Session),
            patch.object(config, "AF_DAEMON_TOKEN", TOKEN),
            patch.object(config, "AF_DAEMON_OWNER", "alice"),
        ]
        for p in self._extra:
            p.start()

    def tearDown(self):  # noqa: N802
        for p in reversed(self._extra):
            p.stop()
        AuthHarness.tearDown(self)

    def _report(self, token=TOKEN, **kw):
        from fastapi.testclient import TestClient
        from main import app

        c = TestClient(app, client=("127.0.0.1", 50000))
        headers = {"X-Daemon-Token": token} if token is not None else {}
        return c.post("/api/daemon/report", json=report_payload(**kw), headers=headers)

    def test_activity_counts_only_exact_runtime_starts_in_viewer_timezone(self):
        from models.collab import WorkItemRun

        first = RuntimeRegistry(machine_id="activity-machine", cli="codex",
                                protocol_family="exec", owner_id="alice", visibility="private")
        second = RuntimeRegistry(machine_id="activity-machine", cli="dsh",
                                 protocol_family="exec", owner_id="alice", visibility="private")
        self.db.add_all([first, second])
        self.db.flush()
        self.db.add_all([
            WorkItemRun(work_item_id=1, run_id="activity-running", status="running",
                        runtime_registry_id=first.id,
                        started_at=datetime.datetime(2026, 11, 28, 0, 30)),
            WorkItemRun(work_item_id=2, run_id="activity-done", status="succeeded",
                        runtime_registry_id=first.id,
                        started_at=datetime.datetime(2026, 11, 28, 0, 45)),
            WorkItemRun(work_item_id=3, run_id="activity-not-started", status="queued",
                        runtime_registry_id=first.id),
            WorkItemRun(work_item_id=4, run_id="activity-other-runtime", status="succeeded",
                        runtime_registry_id=second.id,
                        started_at=datetime.datetime(2026, 11, 28, 0, 15)),
            WorkItemRun(work_item_id=5, run_id="activity-legacy", status="succeeded",
                        started_at=datetime.datetime(2026, 11, 28, 0, 10)),
        ])
        self.db.commit()
        self.assertEqual(rr.task_hourly_activity(self.db, first.id, {
            "id": "alice", "timezone": "Asia/Shanghai",
        }), [{"hour": 8, "count": 2}])
        self.assertEqual(rr.task_hourly_activity(self.db, second.id, {
            "id": "alice", "timezone": "UTC",
        }), [{"hour": 0, "count": 1}])
        self.assertEqual(self.client("alice").get(
            f"/api/runtimes/{first.id}/activity").json(), [{"hour": 0, "count": 2}])
        self.assertEqual(self.client("bob").get(
            f"/api/runtimes/{first.id}/activity").status_code, 404)
        self.assertEqual(self.client("alice").get(
            "/api/runtimes/999999/activity").status_code, 404)

        alice = self.client("alice")
        changed_timezone = alice.patch("/api/auth/me", json={"timezone": "Asia/Shanghai"})
        self.assertEqual(changed_timezone.status_code, 200, changed_timezone.text)
        self.assertEqual(alice.get(f"/api/runtimes/{first.id}/activity").json(),
                         [{"hour": 8, "count": 2}])
        first.visibility = "public"
        empty = RuntimeRegistry(machine_id="empty-activity-machine", cli="codex",
                                protocol_family="exec", owner_id="alice", visibility="public")
        self.db.add(empty)
        self.db.commit()
        bob = self.client("bob")
        public = bob.get(f"/api/runtimes/{first.id}/activity")
        self.assertEqual(public.status_code, 200, public.text)
        self.assertEqual(public.json(), [])
        self.assertEqual(bob.get(f"/api/runtimes/{empty.id}/activity").json(), [])

    def test_activity_cli_with_real_pat_over_http(self):
        import pathlib
        import socket
        import subprocess
        import threading
        import time
        import uvicorn
        from models.collab import WorkItemRun

        runtime = RuntimeRegistry(machine_id="cli-activity-machine", cli="codex",
                                  protocol_family="exec", owner_id="alice", visibility="private")
        hidden_runtime = RuntimeRegistry(machine_id="cli-hidden-machine", cli="dsh",
                                         protocol_family="exec", owner_id="bob",
                                         visibility="private")
        self.db.add_all([runtime, hidden_runtime])
        self.db.flush()
        self.db.add(WorkItemRun(work_item_id=1, run_id="cli-activity-run", status="succeeded",
                                runtime_registry_id=runtime.id,
                                started_at=datetime.datetime(2026, 11, 28, 0, 30),
                                finished_at=utcnow().replace(hour=0, minute=35, second=0, microsecond=0),
                                agent_id=17, usage_provider="cli", usage_model="headless",
                                usage_input_tokens=7, usage_output_tokens=2,
                                usage_cache_read_tokens=0, usage_cache_write_tokens=0))
        self.db.commit()

        owner = self.client("alice")
        changed = owner.patch("/api/auth/me", json={"timezone": "Asia/Shanghai"})
        self.assertEqual(changed.status_code, 200, changed.text)
        created = owner.post("/api/auth/tokens", json={
            "name": "runtime-activity-cli", "scopes": [],
        })
        self.assertEqual(created.status_code, 200, created.text)
        token_data = created.json()["token"]
        token = token_data["token"]

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "HTTP test server did not start")
            cli = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            env = os.environ.copy()
            env.update({"AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                        "AGENTFLOW_API_TOKEN": token})

            def run_cli(*args, runtime_id=runtime.id):
                return subprocess.run(
                    [sys.executable, str(cli), "runtime", "activity", str(runtime_id), *args],
                    env=env, text=True, capture_output=True, timeout=20, check=False,
                )

            table = run_cli()
            self.assertEqual(table.returncode, 0, table.stderr)
            self.assertEqual(table.stdout.strip().splitlines(), ["HOUR  COUNT", "8     1"])
            json_result = run_cli("--output", "json")
            self.assertEqual(json_result.returncode, 0, json_result.stderr)
            self.assertEqual(json.loads(json_result.stdout), [{"hour": 8, "count": 1}])

            usage = subprocess.run(
                [sys.executable, str(cli), "runtime", "usage", str(runtime.id),
                 "--dimension", "agent", "--tz", "Asia/Shanghai", "--output", "json"],
                env=env, text=True, capture_output=True, timeout=20, check=False,
            )
            self.assertEqual(usage.returncode, 0, usage.stderr)
            self.assertEqual(json.loads(usage.stdout)[0]["input_tokens"], 7)
            self.assertEqual(json.loads(usage.stdout)[0]["agent_id"], "17")

            hidden = run_cli(runtime_id=hidden_runtime.id)
            self.assertEqual(hidden.returncode, 1)
            self.assertIn("HTTP 404", hidden.stderr)

            revoked = owner.delete(f"/api/auth/tokens/{token_data['id']}")
            self.assertEqual(revoked.status_code, 200, revoked.text)
            rejected = run_cli()
            self.assertEqual(rejected.returncode, 1)
            self.assertIn("HTTP 401", rejected.stderr)
            self.assertIn("auth login", rejected.stderr)
            self.assertNotIn(token, rejected.stderr)
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive(), "HTTP test server did not stop")

    # AC-2
    def test_report_without_configured_token_is_503(self):
        with patch.object(config, "AF_DAEMON_TOKEN", ""):
            self.assertEqual(self._report().status_code, 503)

    def test_report_with_wrong_token_is_401(self):
        self.assertEqual(self._report(token="nope").status_code, 401)
        self.assertEqual(self._report(token=None).status_code, 401)

    def test_report_succeeds_with_token(self):
        r = self._report()
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["registered"], 1)

    # AC-7
    def test_credentials_are_ignored(self):
        r = self._report(clis=[{
            "cli": "hermes", "protocol_family": "stdio", "version": "v1",
            "token": "sk-should-not-be-stored", "api_key": "AKIA-secret",
            "password": "hunter2", "account": "me@example.com",
        }])
        self.assertEqual(r.status_code, 200, r.text)
        row = self.db.query(RuntimeRegistry).first()
        self.db.refresh(row)
        values = []
        for col in RuntimeRegistry.__table__.columns:
            attr = {"models": "models_json", "capabilities": "capabilities_json"}.get(col.name, col.name)
            if hasattr(row, attr):
                values.append(getattr(row, attr))
        dumped = json.dumps(values, default=str, ensure_ascii=False)
        for secret in ("sk-should-not-be-stored", "AKIA-secret", "hunter2", "me@example.com"):
            self.assertNotIn(secret, dumped)
        self.assertNotIn("api_key", RuntimeRegistry.__table__.columns)

    # AC-4 端点级
    def test_runtime_rename_http_owner_only_and_validation(self):
        self._report(clis=[{"cli": "codex", "protocol_family": "exec"}])
        rid = self.client("alice").get("/api/runtimes").json()["runtimes"][0]["id"]
        alice, bob, root = self.client("alice"), self.client("bob"), self.client("root")
        self.assertEqual(bob.patch(f"/api/runtimes/{rid}",
                                   json={"custom_name": "探测"}).status_code, 404)
        self.assertEqual(root.patch(f"/api/runtimes/{rid}",
                                    json={"custom_name": "管理员"}).status_code, 404)
        for body in ({}, {"custom_name": 1}, {"custom_name": "x" * 101},
                     {"custom_name": "合法", "apply_to_machine": "yes"}):
            self.assertEqual(alice.patch(f"/api/runtimes/{rid}", json=body).status_code, 400)
        renamed = alice.patch(f"/api/runtimes/{rid}", json={"custom_name": " 我的 Codex "})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        listed = alice.get("/api/runtimes").json()["runtimes"][0]
        self.assertEqual(listed["custom_name"], "我的 Codex")
        self.assertEqual(listed["display_name"], "我的 Codex")

    def test_registry_visibility_over_http(self):
        self._report()
        alice = self.client("alice")
        bob = self.client("bob")
        self.assertEqual(len(alice.get("/api/runtimes").json()["runtimes"]), 1)
        self.assertEqual(bob.get("/api/runtimes").json()["runtimes"], [])

        rid = alice.get("/api/runtimes").json()["runtimes"][0]["id"]
        self.assertEqual(bob.put(f"/api/runtimes/{rid}/visibility",
                                 json={"public": True}).status_code, 404)
        self.assertEqual(alice.put(f"/api/runtimes/{rid}/visibility",
                                   json={"public": True}).status_code, 200)
        self.assertEqual(len(bob.get("/api/runtimes").json()["runtimes"]), 1)

    def test_registry_requires_identity(self):
        from fastapi.testclient import TestClient
        from main import app

        c = TestClient(app, client=("127.0.0.1", 50000))
        self.assertEqual(c.get("/api/runtimes").status_code, 401)

    def test_agent_runtime_options_include_detected_local_cli_without_daemon_registration(self):
        from pathlib import Path
        import routes.runtimes_api as runtimes_api
        with tempfile.TemporaryDirectory() as temp:
            dsh_script = Path(temp) / "dsh.js"
            dsh_script.write_text("// local CLI entry")
            def which(binary):
                return {"node": "/usr/bin/node", "codex": "/usr/bin/codex",
                        "claude": "/usr/bin/claude"}.get(binary)
            with patch.object(config, "RSI_CLI_DSH_BIN", str(dsh_script)), \
                 patch.object(config, "RSI_CLI_NODE", "node"), \
                 patch.object(config, "RSI_CLI_CODEX_BIN", "codex"), \
                 patch.object(config, "RSI_CLI_CLAUDE_BIN", "claude", create=True), \
                 patch.object(config, "RSI_CLI_HERMES_BIN", "/missing/hermes"), \
                 patch("shutil.which", side_effect=which):
                options = self.client("root").get("/api/agent-runtime-options")
        self.assertEqual(options.status_code, 200, options.text)
        rows = options.json()["runtimes"]
        local = {row["cli"]: row for row in rows if row.get("source") == "local_provider"}
        self.assertEqual(set(local), {"dsh", "codex", "claude_code"})
        self.assertTrue(all(row["status"] == "online" for row in local.values()))
        self.assertEqual(local["codex"]["models"], [])
        self.assertEqual(local["codex"]["binary_path"], "", "do not expose host binary paths")
        self.assertEqual(self.client("bob").get("/api/runtimes").json()["runtimes"], [])

    def test_agent_runtime_options_require_authenticated_user(self):
        from fastapi.testclient import TestClient
        from main import app
        self.assertEqual(TestClient(app, client=("127.0.0.1", 50000)).get("/api/agent-runtime-options").status_code, 401)

    def test_visibility_requires_public_field(self):
        self._report()
        alice = self.client("alice")
        rid = alice.get("/api/runtimes").json()["runtimes"][0]["id"]
        self.assertEqual(alice.put(f"/api/runtimes/{rid}/visibility", json={}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
