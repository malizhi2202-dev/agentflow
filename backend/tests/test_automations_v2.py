"""自动化中心 v2（P3-1）：原型九节的真实口径用例。

覆盖（逐节对照原型）：
① 清单：owner 隔离 / admin 全见 / 触发器摘要 / next_runs / 7d 失败率
② 三段构成：Runbook ⟂ 负责人 ⟂ 触发器 各自独立改，互不覆盖
③ schedule：5 段无秒位校验、IANA 时区、next_runs 真算、多条并存、单条启停
④ webhook：幂等键去重、载荷上限 64KB、secret 遮蔽与 Rotate、事件过滤、六步推断、响应语义
⑤ exec_mode：create_issue ⟂ run_only 校验
⑥ 两级账本：运行史（跑了什么）⟂ 投递记录（外面投了什么）
⑦ 治理三态：熔断 / 手动暂停 / 归档 + 审计落账
⑧ 两本账：能管（owner/admin）⟂ 能真跑（enabled + breaker）分开判定
⑨ 他人资源一律 404（不用状态码探测）
"""
from time_utils import utcnow
import datetime
import json
import os
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models.automation import (  # noqa: E402 — 必须在 Base.metadata.create_all 之前导入
    Automation,
    AutomationDelivery,
    AutomationRun,
    AutomationTrigger,
)
from services import automation_service as svc  # noqa: E402
from tests._auth_harness import AuthHarness  # noqa: E402


def _runbook(goal="日会前过一遍待审 PR"):
    return {"goal": goal, "background": "AF-109 靠人手工发起常漏",
            "constraints": "不改代码、不合并", "steps": "1) 拉清单 2) 汇总 REVIEW.md"}


class TestAutomationsV2(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    # ── 夹具 ──────────────────────────────────────────────
    def _create(self, uid="alice", **over):
        payload = {
            "name": f"{uid} 的自动化",
            "runbook": _runbook(),
            "owner_track": "agent",
            "owner_id_ref": "5",
            "exec_mode": "run_only",
        }
        payload.update(over)
        r = self.client(uid).post("/api/automations", json=payload)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["automation"]

    def _project(self, owner_id="alice", name="Automation project", workspace_id=1,
                 visibility="private"):
        from models.project import Project
        row = Project(owner_id=owner_id, workspace_id=workspace_id, name=name,
                      requirement_raw="", requirement_type="text", parsed_summary="",
                      status="pending", visibility=visibility)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def test_project_binding_create_change_and_clear_are_versioned(self):
        first = self._project(name="First project")
        second = self._project(name="Second project")
        client = self.client("alice")
        created = client.post("/api/automations", json={
            "name": "Project-bound automation", "runbook": _runbook(),
            "owner_track": "agent", "owner_id_ref": "5", "exec_mode": "create_issue",
            "project_id": first.id,
        })
        self.assertEqual(created.status_code, 200, created.text)
        auto_id = created.json()["automation"]["id"]
        self.assertEqual(created.json()["automation"]["project_id"], first.id)
        self.assertEqual(created.json()["automation"]["project_name"], first.name)

        changed = client.put(f"/api/automations/{auto_id}", json={"project_id": second.id})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["automation"]["project_id"], second.id)
        self.assertEqual(changed.json()["automation"]["spec_version"], 2)

        cleared = client.put(f"/api/automations/{auto_id}", json={"project_id": None})
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertIsNone(cleared.json()["automation"]["project_id"])
        self.assertEqual(cleared.json()["automation"]["spec_version"], 3)

        versions = client.get(f"/api/automations/{auto_id}/rule-versions").json()["rule_versions"]
        self.assertEqual([row["spec"]["project_id"] for row in versions],
                         [first.id, second.id, None])

    def test_project_binding_rejects_public_read_only_and_cross_workspace_projects(self):
        public = self._project(owner_id="bob", name="Public read only", visibility="public")
        response = self.client("alice").post("/api/automations", json={
            "name": "Cannot use public project", "runbook": _runbook(),
            "owner_track": "agent", "owner_id_ref": "5", "project_id": public.id,
        })
        self.assertEqual(response.status_code, 404, response.text)

        workspace = self.client("alice").post(
            "/api/workspaces", json={"name": "Automation foreign project workspace"})
        workspace_id = workspace.json()["workspace"]["id"]
        foreign = self._project(name="Foreign workspace", workspace_id=workspace_id)
        response = self.client("alice").post("/api/automations", json={
            "name": "Cannot bind foreign project", "runbook": _runbook(),
            "owner_track": "agent", "owner_id_ref": "5", "project_id": foreign.id,
        })
        self.assertEqual(response.status_code, 404, response.text)

    def _add_trigger(self, uid, auto_id, **over):
        payload = {"kind": "schedule", "cron": "30 8 * * 1-5", "timezone": "UTC"}
        payload.update(over)
        r = self.client(uid).post(f"/api/automations/{auto_id}/triggers", json=payload)
        return r

    def _webhook(self, token, body, headers=None):
        from fastapi.testclient import TestClient
        from main import app as app_
        c = TestClient(app_, client=("127.0.0.1", 50000))
        return c.post(f"/api/webhooks/automations/{token}", json=body, headers=headers or {})

    def _webhook_raw(self, token, raw, headers=None):
        from fastapi.testclient import TestClient
        from main import app as app_
        c = TestClient(app_, client=("127.0.0.1", 50000))
        return c.post(f"/api/webhooks/automations/{token}", content=raw,
                      headers=headers or {})

    def _audit_actions(self):
        if not os.path.exists(self.audit_file):
            return []
        with open(self.audit_file, encoding="utf-8") as f:
            return [json.loads(line)["action"] for line in f if line.strip()]

    def test_schedule_trigger_defaults_timezone_to_mutica_utc(self):
        auto = self._create("alice")
        response = self.client("alice").post(
            f"/api/automations/{auto['id']}/triggers",
            json={"kind": "schedule", "cron": "0 9 * * *"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["trigger"]["timezone"], "UTC")

    # ── ① 清单 ────────────────────────────────────────────
    def test_requires_auth(self):
        from fastapi.testclient import TestClient
        from main import app as app_

        r = TestClient(app_, client=("127.0.0.1", 50000)).get("/api/automations")
        self.assertEqual(r.status_code, 401, r.text)

    def test_list_is_owner_scoped_and_carries_meta(self):
        self._create("alice", name="alice 的")
        self._create("bob", name="bob 的")
        alice = self.client("alice").get("/api/automations").json()
        self.assertEqual([a["name"] for a in alice["automations"]], ["alice 的"])
        self.assertEqual(alice["meta"]["total"], 1)
        self.assertEqual(alice["meta"]["enabled"], 1)
        self.assertEqual(alice["webhook_payload_limit"], 64 * 1024)
        self.assertIn("breaker_rule", alice)
        root = self.client("root").get("/api/automations").json()
        self.assertEqual(root["meta"]["total"], 2)

    def test_automation_crud_and_collaborator_grants_are_workspace_bound(self):
        from models.workspace import Workspace, WorkspaceMember

        created = self.client("alice").post(
            "/api/workspaces", json={"name": "Automation owner workspace"})
        self.assertEqual(created.status_code, 201, created.text)
        workspace_id = created.json()["workspace"]["id"]
        # Bob is an active user, but has no membership in Alice's selected workspace.
        auto_response = self.client("alice").post(
            "/api/automations", json={"name": "Scoped automation", "runbook": _runbook(),
                                      "owner_track": "agent", "owner_id_ref": "5",
                                      "exec_mode": "run_only"},
            headers={"X-Workspace-ID": str(workspace_id)})
        self.assertEqual(auto_response.status_code, 200, auto_response.text)
        auto_id = auto_response.json()["automation"]["id"]
        auto = self.db.get(Automation, auto_id)
        self.assertEqual(auto.workspace_id, workspace_id)

        # Alice's default workspace cannot list or mutate a resource owned in another workspace.
        self.assertEqual(self.client("alice").get("/api/automations").json()["automations"], [])
        self.assertEqual(self.client("alice").get(f"/api/automations/{auto_id}").status_code, 404)
        self.assertEqual(self.client("alice").put(
            f"/api/automations/{auto_id}", json={"name": "cross-workspace"}).status_code, 404)

        # Workspace members may see it, but the active workspace actor cannot grant a
        # collaborator who is not a member of that workspace.
        self.db.add(WorkspaceMember(workspace_id=workspace_id, user_id="bob", role="member"))
        self.db.commit()
        bob = self.client("bob")
        headers = {"X-Workspace-ID": str(workspace_id)}
        self.assertEqual(bob.get(f"/api/automations/{auto_id}", headers=headers).status_code, 404)
        denied = self.client("alice").post(
            f"/api/automations/{auto_id}/collaborators", json={"user_id": "root"},
            headers=headers)
        self.assertEqual(denied.status_code, 400, denied.text)

    def test_nonmember_cannot_access_automation_workspace_or_be_granted(self):
        workspace = self.client("alice").post(
            "/api/workspaces", json={"name": "Private automation workspace"})
        workspace_id = workspace.json()["workspace"]["id"]
        auto = self.client("alice").post(
            "/api/automations", json={"name": "Private automation", "runbook": _runbook(),
                                      "owner_track": "agent", "owner_id_ref": "5",
                                      "exec_mode": "run_only"},
            headers={"X-Workspace-ID": str(workspace_id)})
        auto_id = auto.json()["automation"]["id"]
        # Bob is not a member; every resource operation, including trigger, is hidden.
        bob = self.client("bob")
        for method, path in (("get", f"/api/automations/{auto_id}"),
                             ("put", f"/api/automations/{auto_id}"),
                             ("post", f"/api/automations/{auto_id}/run"),
                             ("post", f"/api/automations/{auto_id}/triggers")):
            kwargs = {"headers": {"X-Workspace-ID": str(workspace_id)}}
            if method in {"put", "post"}:
                kwargs["json"] = {}
            response = getattr(bob, method)(path, **kwargs)
            self.assertEqual(response.status_code, 404, response.text)

        # Membership in the automation workspace is required for a grant target.
        grant = self.client("alice").post(
            f"/api/automations/{auto_id}/collaborators", json={"user_id": "bob"},
            headers={"X-Workspace-ID": str(workspace_id)})
        self.assertNotEqual(grant.status_code, 201, grant.text)

    def test_webhook_and_api_runs_and_deliveries_inherit_automation_workspace(self):
        workspace = self.client("alice").post(
            "/api/workspaces", json={"name": "Automation trigger workspace"})
        workspace_id = workspace.json()["workspace"]["id"]
        headers = {"X-Workspace-ID": str(workspace_id)}
        created = self.client("alice").post(
            "/api/automations", json={"name": "Trigger ownership", "runbook": _runbook(),
                                      "owner_track": "agent", "owner_id_ref": "5",
                                      "exec_mode": "run_only"}, headers=headers)
        self.assertEqual(created.status_code, 200, created.text)
        auto_id = created.json()["automation"]["id"]

        api = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers", json={"kind": "api"}, headers=headers)
        self.assertEqual(api.status_code, 200, api.text)
        api_trigger = api.json()
        invoked = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers/{api_trigger['trigger']['id']}/invoke",
            json={"event": "workspace scoped"}, headers={
                **headers, "X-Automation-Token": api_trigger["secret"]["token"]})
        self.assertEqual(invoked.status_code, 202, invoked.text)
        api_run = self.db.get(AutomationRun, invoked.json()["run_id"])
        api_delivery = self.db.get(AutomationDelivery, invoked.json()["delivery_id"])
        self.assertEqual(api_run.workspace_id, workspace_id)
        self.assertEqual(api_delivery.workspace_id, workspace_id)

        webhook = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers", json={"kind": "webhook"}, headers=headers)
        self.assertEqual(webhook.status_code, 200, webhook.text)
        accepted = self._webhook(webhook.json()["secret"]["token"], {"event": "push"})
        self.assertEqual(accepted.status_code, 202, accepted.text)
        hook_run = self.db.get(AutomationRun, accepted.json()["run_id"])
        hook_delivery = self.db.get(AutomationDelivery, accepted.json()["delivery_id"])
        self.assertEqual(hook_run.workspace_id, workspace_id)
        self.assertEqual(hook_delivery.workspace_id, workspace_id)

    def test_collaborator_can_write_and_run_but_cannot_manage_access(self):
        auto_id = self._create("alice")["id"]
        owner = self.client("alice")
        self.assertEqual(owner.get(
            f"/api/automations/{auto_id}/collaborator-candidates").status_code, 200)
        granted = owner.post(
            f"/api/automations/{auto_id}/collaborators", json={"user_id": "bob"})
        self.assertEqual(granted.status_code, 201, granted.text)
        self.assertEqual(granted.json()["collaborators"][0]["user_id"], "bob")

        bob = self.client("bob")
        self.assertEqual([item["id"] for item in bob.get("/api/automations").json()["automations"]],
                         [auto_id])
        detail = bob.get(f"/api/automations/{auto_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        permissions = detail.json()["automation"]["permissions"]
        self.assertTrue(permissions["manage"]["allowed"])
        self.assertFalse(permissions["manage_access"]["allowed"])
        self.assertEqual(bob.get(
            f"/api/automations/{auto_id}/collaborator-candidates").status_code, 403)
        edited = bob.put(f"/api/automations/{auto_id}",
                         json={"runbook": _runbook("协作者修改目标")})
        self.assertEqual(edited.status_code, 200, edited.text)
        from models.automation import RuleVersion
        version = self.db.query(RuleVersion).filter_by(automation_id=auto_id).order_by(
            RuleVersion.version.desc()).first()
        self.assertEqual(version.created_by, "bob")
        run = bob.post(f"/api/automations/{auto_id}/run")
        self.assertEqual(run.status_code, 202, run.text)
        self.assertEqual(run.json()["run"]["requested_by"], "bob")

        cannot_grant = bob.post(
            f"/api/automations/{auto_id}/collaborators", json={"user_id": "root"})
        self.assertEqual(cannot_grant.status_code, 403, cannot_grant.text)
        cannot_revoke = bob.delete(f"/api/automations/{auto_id}/collaborators/bob")
        self.assertEqual(cannot_revoke.status_code, 403, cannot_revoke.text)

        api_trigger = bob.post(f"/api/automations/{auto_id}/triggers", json={"kind": "api"})
        self.assertEqual(api_trigger.status_code, 200, api_trigger.text)
        trigger_id = api_trigger.json()["trigger"]["id"]
        self.assertEqual(self.db.query(AutomationTrigger).filter_by(id=trigger_id).one().created_by,
                         "bob")
        token = api_trigger.json()["secret"]["token"]
        invoked = bob.post(
            f"/api/automations/{auto_id}/triggers/{trigger_id}/invoke",
            headers={"x-automation-token": token}, json={"from": "bob"})
        self.assertEqual(invoked.status_code, 202, invoked.text)
        runs = bob.get(f"/api/automations/{auto_id}/runs").json()["runs"]
        invoked_run = next(row for row in runs if row["id"] == invoked.json()["run_id"])
        self.assertEqual(invoked_run["requested_by"], "bob")

        revoked = owner.delete(f"/api/automations/{auto_id}/collaborators/bob")
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.assertEqual(bob.get(f"/api/automations/{auto_id}").status_code, 404)

    def test_collaborator_run_cannot_borrow_owner_agent_access(self):
        from models.agent import Agent
        from models.teams import Squad
        from database import SessionLocal

        auto_id = self._create("alice", owner_id_ref="900001")["id"]
        grant = self.client("alice").post(
            f"/api/automations/{auto_id}/collaborators", json={"user_id": "bob"})
        self.assertEqual(grant.status_code, 201, grant.text)
        # A private Agent owned by Alice is invisible to Bob. Worker execution
        # must use the recorded requester, not silently fall back to auto.owner_id.
        db = SessionLocal()
        try:
            db.add(Agent(id=900001, name="alice private", owner_id="alice",
                         model_provider="openai", model_name="test-model",
                         api_key_encrypted="test-key", runtime="codex"))
            db.commit()
        finally:
            db.close()
        response = self.client("bob").post(f"/api/automations/{auto_id}/run")
        self.assertEqual(response.status_code, 202, response.text)
        from services.automation_executor import execute_automation_run
        run_id = response.json()["run"]["id"]
        self.assertTrue(execute_automation_run(run_id, session_factory=self.Session))
        from models.automation import AutomationRun
        from models.collab import WorkItem
        db = SessionLocal()
        try:
            run = db.query(AutomationRun).filter_by(id=run_id).one()
            self.assertEqual(run.requested_by_id, "bob")
            self.assertEqual(run.status, "failed")
            self.assertIn("负责人 Agent 不存在、不可调用", run.error)
            self.assertEqual(db.query(WorkItem).filter_by(automation_run_id=run_id).count(), 0)
            from services.automation_executor import _resolve_agent
            self.assertIsNone(_resolve_agent(db, run.requested_by_id, {
                "owner_track": "agent", "owner_id_ref": "900001"}))
        finally:
            db.close()

    def test_api_trigger_uses_authenticated_invoker_not_trigger_creator(self):
        """An API trigger must not lend its creator's Agent permissions to callers."""
        from models.agent import Agent
        from models.automation import AutomationRun
        from models.collab import WorkItem
        from services.automation_executor import execute_automation_run

        agent = Agent(id=900010, name="alice private api target", owner_id="alice",
                      model_provider="openai", model_name="test-model",
                      api_key_encrypted="test-key", runtime="codex")
        self.db.add(agent)
        self.db.commit()
        auto_id = self._create("alice", owner_id_ref="900010")["id"]
        trigger_response = self._add_trigger("alice", auto_id, kind="api")
        self.assertEqual(trigger_response.status_code, 200, trigger_response.text)
        trigger = trigger_response.json()
        trigger_id = trigger["trigger"]["id"]
        token = trigger["secret"]["token"]
        self.assertEqual(self.client("alice").post(
            f"/api/automations/{auto_id}/collaborators", json={"user_id": "bob"}
        ).status_code, 201)

        invoked = self.client("bob").post(
            f"/api/automations/{auto_id}/triggers/{trigger_id}/invoke",
            headers={"X-Automation-Token": token}, json={"from": "bob"},
        )
        self.assertEqual(invoked.status_code, 202, invoked.text)
        run_id = invoked.json()["run_id"]
        run = self.db.query(AutomationRun).filter_by(id=run_id).one()
        self.assertEqual(run.requested_by_id, "bob")

        # Bob can use the automation, but the private Agent remains inaccessible
        # to him. The queued execution must fail closed and create no task.
        self.assertTrue(execute_automation_run(run_id, session_factory=self.Session))
        self.db.expire_all()
        run = self.db.query(AutomationRun).filter_by(id=run_id).one()
        self.assertEqual(run.status, "failed")
        self.assertIn("负责人 Agent 不存在、不可调用", run.error)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run_id).count(), 0)

    def test_api_trigger_token_must_match_visible_route_trigger(self):
        """A visible route path must not authorize a token for another automation."""
        alice_auto = self._create("alice", name="alice visible")
        bob_auto = self._create("bob", name="bob private")
        alice_trigger = self._add_trigger("alice", alice_auto["id"], kind="api").json()
        bob_trigger = self._add_trigger("bob", bob_auto["id"], kind="api").json()

        response = self.client("alice").post(
            f"/api/automations/{alice_auto['id']}/triggers/"
            f"{alice_trigger['trigger']['id']}/invoke",
            headers={"X-Automation-Token": bob_trigger["secret"]["token"]},
            json={"from": "alice"},
        )

        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.db.query(AutomationRun).filter_by(
            automation_id=bob_auto["id"]).count(), 0)

    def test_revoked_collaborator_run_is_blocked_before_work_is_created(self):
        auto_id = self._create("alice", owner_id_ref="900002")["id"]
        self.assertEqual(self.client("alice").post(
            f"/api/automations/{auto_id}/collaborators", json={"user_id": "bob"}
        ).status_code, 201)
        queued = self.client("bob").post(f"/api/automations/{auto_id}/run")
        self.assertEqual(queued.status_code, 202, queued.text)
        self.assertEqual(self.client("alice").delete(
            f"/api/automations/{auto_id}/collaborators/bob").status_code, 200)

        from models.automation import AutomationRun
        from models.collab import WorkItem
        from services.automation_executor import execute_automation_run
        run_id = queued.json()["run"]["id"]
        self.assertTrue(execute_automation_run(run_id, session_factory=self.Session))
        run = self.db.query(AutomationRun).filter_by(id=run_id).one()
        self.assertEqual(run.status, "failed")
        self.assertIn("已失去自动化访问权限", run.error)
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run_id).count(), 0)

    def test_run_with_missing_requester_does_not_inherit_automation_owner(self):
        """An absent trigger principal is not authority to run as the owner."""
        from models.agent import Agent
        from models.automation import AutomationRun
        from models.collab import WorkItem
        from services.automation_executor import execute_automation_run

        auto = self._create("alice", owner_id_ref="900003")
        self.db.add(Agent(id=900003, name="alice private", owner_id="alice",
                          model_provider="openai", model_name="test-model",
                          api_key_encrypted="test-key", runtime="codex"))
        self.db.commit()
        runs = [AutomationRun(automation_id=auto["id"], trigger_id=None,
                              requested_by_id=requester, status="queued", spec_version=1)
                for requester in ("", "deleted-user-id")]
        self.db.add_all(runs)
        self.db.commit()
        run_ids = [run.id for run in runs]

        for run_id in run_ids:
            self.assertTrue(execute_automation_run(run_id, session_factory=self.Session))
        self.db.expire_all()
        for run_id in run_ids:
            stored = self.db.query(AutomationRun).filter_by(id=run_id).one()
            self.assertEqual(stored.status, "failed")
            self.assertIn("发起人已失效", stored.error)
            self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run_id).count(), 0)

    def test_manual_run_reuses_idempotency_key_under_concurrent_requests(self):
        from models.agent import Agent
        from models.collab import WorkItem

        agent = Agent(id=900004, name="run-now target", owner_id="alice",
                      model_provider="openai", model_name="test-model",
                      api_key_encrypted="test-key", runtime="codex")
        self.db.add(agent)
        self.db.commit()
        auto_id = self._create("alice", owner_id_ref="900004", exec_mode="create_issue")["id"]
        barrier = threading.Barrier(2)

        def invoke():
            client = self.client("alice")
            barrier.wait(timeout=5)
            return client.post(f"/api/automations/{auto_id}/run",
                               headers={"Idempotency-Key": "run-now-retry-001"})

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _index: invoke(), range(2)))
        self.assertTrue(all(r.status_code == 202 for r in responses),
                        [r.text for r in responses])
        run_ids = {r.json()["run"]["id"] for r in responses}
        self.assertEqual(len(run_ids), 1)
        run_id = run_ids.pop()
        self.assertEqual(self.db.query(AutomationRun).filter_by(
            automation_id=auto_id, idempotency_key="run-now-retry-001").count(), 1)
        from services.automation_executor import execute_automation_run
        self.assertTrue(execute_automation_run(run_id, session_factory=self.Session))
        self.assertEqual(self.db.query(WorkItem).filter_by(automation_run_id=run_id).count(), 1)

    def test_manual_run_idempotency_key_matches_mutica_utf8_byte_limit(self):
        from models.agent import Agent

        agent = Agent(id=900014, name="run-now boundary target", owner_id="alice",
                      model_provider="openai", model_name="test-model",
                      api_key_encrypted="test-key", runtime="codex")
        self.db.add(agent)
        self.db.commit()
        auto_id = self._create("alice", owner_id_ref="900014", exec_mode="create_issue")["id"]
        endpoint = f"/api/automations/{auto_id}/run"

        ascii_key = "a" * 255
        ascii_first = self.client("alice").post(endpoint, headers={"Idempotency-Key": ascii_key})
        ascii_retry = self.client("alice").post(endpoint, headers={"Idempotency-Key": ascii_key})
        utf8_key = "界" * 85  # 255 UTF-8 bytes
        utf8_first = self.client("alice").post(
            endpoint, headers={b"Idempotency-Key": utf8_key.encode("utf-8")})
        utf8_retry = self.client("alice").post(
            endpoint, headers={b"Idempotency-Key": utf8_key.encode("utf-8")})
        too_long_ascii = self.client("alice").post(
            endpoint, headers={"Idempotency-Key": "a" * 256})
        too_long_utf8 = self.client("alice").post(
            endpoint, headers={b"Idempotency-Key": ("界" * 86).encode("utf-8")})

        for response in (ascii_first, ascii_retry, utf8_first, utf8_retry):
            self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(ascii_first.json()["run"]["id"], ascii_retry.json()["run"]["id"])
        self.assertEqual(utf8_first.json()["run"]["id"], utf8_retry.json()["run"]["id"])
        self.assertEqual(too_long_ascii.status_code, 400, too_long_ascii.text)
        self.assertEqual(too_long_utf8.status_code, 400, too_long_utf8.text)
        self.assertEqual(self.db.query(AutomationRun).filter_by(
            automation_id=auto_id, idempotency_key=ascii_key).count(), 1)
        self.assertEqual(self.db.query(AutomationRun).filter_by(
            automation_id=auto_id, idempotency_key=utf8_key).count(), 1)

    def test_manual_run_idempotency_key_cannot_cross_workspace_contexts(self):
        auto_id = self._create()["id"]
        client = self.client("alice")
        first = client.post(f"/api/automations/{auto_id}/run",
                            headers={"Idempotency-Key": "workspace-scoped-run-key"})
        self.assertEqual(first.status_code, 202, first.text)
        workspace = client.post("/api/workspaces", json={"name": "另一自动化运行空间"})
        self.assertEqual(workspace.status_code, 201, workspace.text)
        workspace_id = workspace.json()["workspace"]["id"]

        second = client.post(
            f"/api/automations/{auto_id}/run",
            headers={"Idempotency-Key": "workspace-scoped-run-key",
                     "X-Workspace-ID": str(workspace_id)},
        )

        self.assertEqual(second.status_code, 404, second.text)

    # ── ② 三段构成 ────────────────────────────────────────
    def test_three_sections_edit_independently(self):
        auto = self._create()
        auto_id = auto["id"]
        c = self.client("alice")
        self.assertEqual(auto["spec_version"], 1)

        # 只改 Runbook：负责人不动
        r = c.put(f"/api/automations/{auto_id}", json={"runbook": _runbook("换成新目标")})
        self.assertEqual(r.status_code, 200, r.text)
        row = r.json()["automation"]
        self.assertEqual(row["runbook"]["goal"], "换成新目标")
        self.assertEqual(row["owner_track"], "agent")
        self.assertEqual(row["owner_id_ref"], "5")
        self.assertEqual(row["spec_version"], 2)

        # 只改负责人：Runbook 不动
        from models.agent import Agent
        from models.teams import Squad
        from services.team_service import create_team, update_execution_profile
        leader = Agent(id=900005, name="automation team leader", owner_id="alice",
                       model_provider="deepseek", model_name="deepseek-flash",
                       api_key_encrypted="x", status="active")
        self.db.add(leader)
        self.db.commit()
        team = create_team(self.db, {"id": "alice", "role": "member"},
                           "automation-team", "自动化团队", owner_user_id="alice")
        update_execution_profile(self.db, team, leader.id, "自动化任务执行")
        alias = Squad(slug="legacy-automation-team", name="旧自动化团队",
                      leader_agent_id=leader.id, created_by="alice")
        self.db.add(alias)
        self.db.flush()
        team.legacy_squad_id = alias.id
        self.db.commit()
        r = c.put(f"/api/automations/{auto_id}",
                  json={"owner_track": "squad", "owner_id_ref": str(alias.id)})
        self.assertEqual(r.status_code, 200, r.text)
        row = r.json()["automation"]
        self.assertEqual(row["owner_track"], "team")
        self.assertEqual(row["owner_id_ref"], str(team.id))
        self.assertEqual(row["runbook"]["goal"], "换成新目标")
        self.assertEqual(row["spec_version"], 3)

        # 改名字不追加版本（改名不转移责任）
        r = c.put(f"/api/automations/{auto_id}", json={"name": "改过的名字"})
        row = r.json()["automation"]
        self.assertEqual(row["name"], "改过的名字")
        self.assertEqual(row["spec_version"], 3)
        self.assertEqual(row["runbook"]["goal"], "换成新目标")
        self.assertEqual(row["owner_id_ref"], str(team.id))

        # Runbook 目标必填
        r = c.put(f"/api/automations/{auto_id}", json={"runbook": _runbook("")})
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("目标不能为空", r.json()["detail"])

        # 他人不可改（404 不是 403）
        bob = self.client("bob").put(f"/api/automations/{auto_id}", json={"name": "抢改"})
        self.assertEqual(bob.status_code, 404, bob.text)

    def test_trigger_is_its_own_segment(self):
        auto = self._create()
        auto_id = auto["id"]
        self.assertEqual(auto["trigger_count"], 0)
        self.assertIn("无触发器", auto["trigger_summary"])
        r = self._add_trigger("alice", auto_id)
        self.assertEqual(r.status_code, 200, r.text)
        row = r.json()["automation"]
        self.assertEqual(row["trigger_count"], 1)
        self.assertIn("schedule 30 8 * * 1-5", row["trigger_summary"])
        self.assertEqual(row["runbook"]["goal"], _runbook()["goal"])   # Runbook 没被触发器写入覆盖
        self.assertEqual(row["spec_version"], 2)

    # ── ③ schedule ────────────────────────────────────────
    def test_schedule_cron_validation_and_next_runs(self):
        auto_id = self._create()["id"]

        r = self._add_trigger("alice", auto_id)
        self.assertEqual(r.status_code, 200, r.text)
        trig = r.json()["trigger"]
        self.assertEqual(trig["kind"], "schedule")
        self.assertEqual(len(trig["next_runs"]), 3)
        now = datetime.datetime.now(datetime.timezone.utc)
        weekdays = {1, 2, 3, 4, 5}   # cron 1-5 = 周一…周五
        for iso in trig["next_runs"]:
            at = datetime.datetime.fromisoformat(iso)
            self.assertIsNotNone(at.tzinfo)
            self.assertGreater(at, now)                      # 真算：不是写死的过去时刻
            self.assertIn(at.hour, (8,))
            self.assertIn(at.minute, (30,))
            self.assertIn((at.weekday() + 1) % 7, weekdays)  # 跳过周末
        self.assertIsNone(trig["next_runs_note"])            # 默认时区不标注

        # 6 段（带秒位）必须被拒，且说清原因
        r = self._add_trigger("alice", auto_id, cron="0 30 8 * * 1-5")
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("5 段", r.json()["detail"])
        # 越界
        r = self._add_trigger("alice", auto_id, cron="61 8 * * *")
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("越界", r.json()["detail"])
        # 段数不足
        r = self._add_trigger("alice", auto_id, cron="0 8 *")
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("5 段", r.json()["detail"])
        # 非 IANA 时区
        r = self._add_trigger("alice", auto_id, timezone="Mars/Base")
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("IANA", r.json()["detail"])

    def test_non_default_timezone_is_annotated(self):
        auto_id = self._create()["id"]
        r = self._add_trigger("alice", auto_id, cron="0 2 * * *", timezone="America/New_York")
        self.assertEqual(r.status_code, 200, r.text)
        trig = r.json()["trigger"]
        self.assertIn("非默认时区已标注", trig["next_runs_note"])
        self.assertIn("America/New_York", trig["next_runs_note"])

    def test_multiple_schedules_coexist_and_can_be_disabled(self):
        auto_id = self._create()["id"]
        first = self._add_trigger("alice", auto_id, cron="30 8 * * 1-5").json()["trigger"]
        second = self._add_trigger("alice", auto_id, cron="0 16 * * 5").json()["trigger"]
        row = self.client("alice").get(f"/api/automations/{auto_id}").json()["automation"]
        self.assertEqual(row["trigger_count"], 2)
        self.assertIn("30 8 * * 1-5", row["trigger_summary"])
        self.assertIn("0 16 * * 5", row["trigger_summary"])

        # 单条停用：不显示未来时刻，另一条不受影响
        r = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers/{second['id']}/toggle",
            json={"enabled": False})
        self.assertEqual(r.status_code, 200, r.text)
        toggled = r.json()["trigger"]
        self.assertFalse(toggled["enabled"])
        self.assertEqual(toggled["next_runs"], [])
        self.assertIn("停用中", toggled["next_runs_note"])
        remaining = [t for t in r.json()["automation"]["triggers"] if t["id"] == first["id"]][0]
        self.assertTrue(remaining["enabled"])
        self.assertEqual(len(remaining["next_runs"]), 3)

    def test_cron_preview_endpoint_is_server_side(self):
        auto_id = self._create()["id"]
        c = self.client("alice")
        r = c.get(f"/api/automations/{auto_id}/triggers/preview",
                  params={"cron": "0 0 1 1 *", "timezone": "Asia/Shanghai"})
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(len(data["next_runs"]), 3)
        # 一年一次这种表达式：预览要把「一年一次」摊到脸上（跨年而非同一天）
        years = {datetime.datetime.fromisoformat(x).year for x in data["next_runs"]}
        self.assertEqual(len(years), 3)
        self.assertTrue(all(x.endswith("-01-01T00:00:00+08:00") for x in data["next_runs"]))

        bad = c.get(f"/api/automations/{auto_id}/triggers/preview",
                    params={"cron": "*/0 * * * *", "timezone": "Asia/Shanghai"})
        self.assertEqual(bad.status_code, 422, bad.text)
        self.assertIn("步长", bad.json()["detail"])

    # ── ④ webhook ─────────────────────────────────────────
    def test_webhook_trigger_masks_secret(self):
        auto_id = self._create()["id"]
        r = self._add_trigger("alice", auto_id, kind="webhook")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        token = data["secret"]["token"]
        self.assertTrue(token.startswith("af_wh_"))
        masks = data["trigger"]["secret_preview"]
        self.assertIn("…", masks)
        self.assertNotIn(token, json.dumps(data["trigger"], ensure_ascii=False))
        self.assertEqual(data["trigger"]["payload_limit"], 64 * 1024)
        self.assertIn("字节", data["trigger"]["payload_limit_human"])

    def test_webhook_dedup_by_idempotency_key(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]

        first = self._webhook(token, {"event": "push", "action": "opened"},
                              {"Idempotency-Key": "k-1"})
        self.assertEqual(first.status_code, 202, first.text)
        self.assertEqual(first.json()["semantics"], "accepted")
        self.assertEqual(first.json()["event"], "push")

        again = self._webhook(token, {"event": "push", "action": "opened"},
                              {"Idempotency-Key": "k-1"})
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(again.json()["semantics"], "duplicate")

        runs = self.client("alice").get(f"/api/automations/{auto_id}/runs").json()["runs"]
        self.assertEqual(len(runs), 1, "去重命中的投递不新建运行")
        delivs = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        self.assertEqual(len(delivs), 2, "跑没跑都要记投递")
        self.assertEqual([d["status"] for d in delivs], ["duplicate", "accepted"])

    def test_manual_webhook_replay_is_encrypted_separate_and_requires_settled_run(self):
        auto_id = self._create()["id"]
        trigger = self._add_trigger("alice", auto_id, kind="webhook").json()
        original = self._webhook(trigger["secret"]["token"],
                                 {"event": "push", "action": "opened", "private": "payload-secret"},
                                 {"Idempotency-Key": "external-idem", "X-GitHub-Delivery": "external-delivery"})
        self.assertEqual(original.status_code, 202, original.text)
        delivery_id = original.json()["delivery_id"]
        delivery = self.db.get(AutomationDelivery, delivery_id)
        self.assertTrue(delivery.replay_input_encrypted)
        self.assertNotIn("payload-secret", delivery.replay_input_encrypted)
        self.assertEqual(delivery.run_id, original.json()["run_id"])

        endpoint = f"/api/automations/{auto_id}/deliveries/{delivery_id}/replay"
        duplicate = self._webhook(
            trigger["secret"]["token"],
            {"event": "push", "action": "opened", "private": "payload-secret"},
            {"Idempotency-Key": "external-idem", "X-GitHub-Delivery": "external-delivery"})
        self.assertEqual(duplicate.json()["semantics"], "duplicate")
        duplicate_delivery_id = duplicate.json()["delivery_id"]
        duplicate_delivery = self.db.get(AutomationDelivery, duplicate_delivery_id)
        self.assertEqual(duplicate_delivery.run_id, original.json()["run_id"])
        duplicate_replay = self.client("alice").post(
            f"/api/automations/{auto_id}/deliveries/{duplicate_delivery_id}/replay")
        self.assertEqual(duplicate_replay.status_code, 409, duplicate_replay.text)
        self.assertIn("仍在运行", duplicate_replay.json()["detail"])

        pending = self.client("alice").post(endpoint)
        self.assertEqual(pending.status_code, 409, pending.text)
        self.assertIn("仍在运行", pending.json()["detail"])

        run = self.db.get(AutomationRun, original.json()["run_id"])
        run.status = "completed"
        run.finished_at = utcnow()
        self.db.commit()
        original_snapshot = (delivery.status, delivery.run_id, delivery.replayed_from,
                             delivery.idem_key, delivery.delivery_key)

        replay = self.client("alice").post(endpoint)
        self.assertEqual(replay.status_code, 202, replay.text)
        result = replay.json()
        self.assertEqual(result["semantics"], "accepted")
        self.assertEqual(result["replayed_from"], delivery_id)
        self.assertNotEqual(result["delivery_id"], delivery_id)

        replay_delivery = self.db.get(AutomationDelivery, result["delivery_id"])
        replay_run = self.db.get(AutomationRun, result["run_id"])
        self.assertEqual(replay_delivery.replayed_from, delivery_id)
        self.assertEqual(replay_delivery.run_id, replay_run.id)
        self.assertEqual((replay_delivery.idem_key, replay_delivery.delivery_key,
                          replay_delivery.dedup_key, replay_delivery.external_id), ("", "", "", ""))
        self.assertTrue(replay_delivery.replay_idempotency_key)
        self.assertEqual(replay_run.requested_by_id, "alice")
        from services import encryption_service
        envelope = json.loads(encryption_service.decrypt(replay_run.input_encrypted))
        self.assertEqual(envelope, {"event": "push", "action": "opened",
                                    "payload": {"event": "push", "action": "opened",
                                                "private": "payload-secret"}})
        self.db.refresh(delivery)
        self.assertEqual((delivery.status, delivery.run_id, delivery.replayed_from,
                          delivery.idem_key, delivery.delivery_key), original_snapshot)

    def test_manual_webhook_replay_idempotency_key_reuses_result_and_scopes_new_replays(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        original = self._webhook(token, {"event": "push", "replay": "keyed"})
        self.assertEqual(original.status_code, 202, original.text)
        original_delivery_id = original.json()["delivery_id"]
        original_run = self.db.get(AutomationRun, original.json()["run_id"])
        original_run.status = "completed"
        original_run.finished_at = utcnow()
        self.db.commit()
        endpoint = f"/api/automations/{auto_id}/deliveries/{original_delivery_id}/replay"
        boundary_key = "k" * 255

        first = self.client("alice").post(endpoint, headers={"Idempotency-Key": boundary_key})
        retry = self.client("alice").post(endpoint, headers={"Idempotency-Key": boundary_key})
        different = self.client("alice").post(endpoint, headers={"Idempotency-Key": "different-key"})
        case_first = self.client("alice").post(endpoint, headers={"Idempotency-Key": "Case-Key"})
        case_second = self.client("alice").post(endpoint, headers={"Idempotency-Key": "case-key"})
        trimmed = self.client("alice").post(
            endpoint, headers={"Idempotency-Key": "  trim-key  "})
        trimmed_retry = self.client("alice").post(
            endpoint, headers={"Idempotency-Key": "trim-key"})
        no_key_first = self.client("alice").post(endpoint)
        no_key_second = self.client("alice").post(endpoint, headers={"Idempotency-Key": "  "})
        utf8_boundary = self.client("alice").post(
            endpoint, headers={b"Idempotency-Key": ("界" * 85).encode("utf-8")})

        self.assertEqual(first.status_code, 202, first.text)
        self.assertEqual(retry.status_code, 202, retry.text)
        self.assertEqual(different.status_code, 202, different.text)
        self.assertEqual(case_first.status_code, 202, case_first.text)
        self.assertEqual(case_second.status_code, 202, case_second.text)
        self.assertEqual(trimmed.status_code, 202, trimmed.text)
        self.assertEqual(trimmed_retry.status_code, 202, trimmed_retry.text)
        self.assertEqual(no_key_first.status_code, 202, no_key_first.text)
        self.assertEqual(no_key_second.status_code, 202, no_key_second.text)
        self.assertEqual(utf8_boundary.status_code, 202, utf8_boundary.text)
        self.assertEqual(first.json()["delivery_id"], retry.json()["delivery_id"])
        self.assertEqual(first.json()["run_id"], retry.json()["run_id"])
        self.assertNotEqual(first.json()["delivery_id"], different.json()["delivery_id"])
        self.assertNotEqual(case_first.json()["delivery_id"], case_second.json()["delivery_id"])
        self.assertEqual(trimmed.json()["delivery_id"], trimmed_retry.json()["delivery_id"])
        self.assertNotEqual(different.json()["delivery_id"], no_key_first.json()["delivery_id"])
        self.assertNotEqual(no_key_first.json()["delivery_id"], no_key_second.json()["delivery_id"])
        keyed = self.db.get(AutomationDelivery, first.json()["delivery_id"])
        self.assertEqual(keyed.replay_idempotency_key, boundary_key)
        generated_a = self.db.get(
            AutomationDelivery, no_key_first.json()["delivery_id"]).replay_idempotency_key
        generated_b = self.db.get(
            AutomationDelivery, no_key_second.json()["delivery_id"]).replay_idempotency_key
        self.assertTrue(generated_a and generated_b and generated_a != generated_b)

        other_original = self._webhook(token, {"event": "push", "replay": "other-source"})
        other_run = self.db.get(AutomationRun, other_original.json()["run_id"])
        other_run.status = "completed"
        other_run.finished_at = utcnow()
        self.db.commit()
        scoped_key = self.client("alice").post(
            f"/api/automations/{auto_id}/deliveries/{other_original.json()['delivery_id']}/replay",
            headers={"Idempotency-Key": boundary_key})
        self.assertEqual(scoped_key.status_code, 202, scoped_key.text)
        self.assertNotEqual(scoped_key.json()["delivery_id"], first.json()["delivery_id"])

        too_long = self.client("alice").post(
            endpoint, headers={"Idempotency-Key": "x" * 256})
        self.assertEqual(too_long.status_code, 400, too_long.text)
        utf8_too_long = self.client("alice").post(
            endpoint, headers={b"Idempotency-Key": ("界" * 86).encode("utf-8")})
        self.assertEqual(utf8_too_long.status_code, 400, utf8_too_long.text)

        deliveries = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        runs = self.client("alice").get(
            f"/api/automations/{auto_id}/runs").json()["runs"]
        self.assertEqual(len(deliveries), 11)
        self.assertEqual(len(runs), 11)

    def test_concurrent_manual_webhook_replay_key_creates_one_delivery_and_run(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        original = self._webhook(token, {"event": "push", "replay": "concurrent"})
        original_delivery_id = original.json()["delivery_id"]
        original_run = self.db.get(AutomationRun, original.json()["run_id"])
        original_run.status = "completed"
        original_run.finished_at = utcnow()
        self.db.commit()
        endpoint = f"/api/automations/{auto_id}/deliveries/{original_delivery_id}/replay"

        def replay():
            return self.client("alice").post(endpoint, headers={"Idempotency-Key": "same-replay-key"})

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _index: replay(), range(2)))

        self.assertEqual([response.status_code for response in responses], [202, 202])
        self.assertEqual(responses[0].json()["delivery_id"], responses[1].json()["delivery_id"])
        self.assertEqual(responses[0].json()["run_id"], responses[1].json()["run_id"])
        deliveries = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        runs = self.client("alice").get(
            f"/api/automations/{auto_id}/runs").json()["runs"]
        self.assertEqual(len(deliveries), 2)
        self.assertEqual(len(runs), 2)

    def test_manual_webhook_replay_checks_writer_permission_and_rejected_rows(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        accepted = self._webhook(token, {"event": "push"}).json()
        bad = self._webhook_raw(token, b"not-json")
        self.assertEqual(bad.status_code, 400, bad.text)

        hidden = self.client("bob").post(
            f"/api/automations/{auto_id}/deliveries/{accepted['delivery_id']}/replay")
        self.assertEqual(hidden.status_code, 404, hidden.text)

        rejected_id = bad.json()["delivery_id"]
        rejected = self.client("alice").post(
            f"/api/automations/{auto_id}/deliveries/{rejected_id}/replay")
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertIn("不可重放", rejected.json()["detail"])

        api_trigger = self._add_trigger("alice", auto_id, kind="api").json()
        api_response = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers/{api_trigger['trigger']['id']}/invoke",
            json={"event": "api.invoke"},
            headers={"X-Automation-Token": api_trigger["secret"]["token"]})
        self.assertEqual(api_response.status_code, 202, api_response.text)
        api_delivery = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        api_delivery_id = next(d["id"] for d in api_delivery if d["event"] == "api.invoke")
        unsupported = self.client("alice").post(
            f"/api/automations/{auto_id}/deliveries/{api_delivery_id}/replay")
        self.assertEqual(unsupported.status_code, 409, unsupported.text)

    def test_manual_webhook_replay_is_blocked_while_crash_recovery_is_scheduled(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        accepted = self._webhook(token, {"event": "push"})
        self.assertEqual(accepted.status_code, 202, accepted.text)
        delivery_id = accepted.json()["delivery_id"]
        run = self.db.get(AutomationRun, accepted.json()["run_id"])
        run.status = "failed"
        run.error_kind = "stale_timeout"
        run.next_retry_at = utcnow() + datetime.timedelta(minutes=1)
        run.finished_at = utcnow()
        self.db.commit()

        endpoint = f"/api/automations/{auto_id}/deliveries/{delivery_id}/replay"
        response = self.client("alice").post(endpoint)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("恢复重试", response.json()["detail"])
        delivery_rows = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        original = next(row for row in delivery_rows if row["id"] == delivery_id)
        self.assertFalse(original["replayable"])

    def test_webhook_max_size_payload_fits_encrypted_run_and_delivery_storage(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        raw = b'{"event":"push","blob":"' + b"x" * (56 * 1024) + b'"}'
        self.assertLess(len(raw), 64 * 1024)
        response = self._webhook_raw(token, raw)
        self.assertEqual(response.status_code, 202, response.text)
        delivery = self.db.get(AutomationDelivery, response.json()["delivery_id"])
        run = self.db.get(AutomationRun, response.json()["run_id"])
        self.assertGreater(len(delivery.replay_input_encrypted), 65_535)
        self.assertGreater(len(run.input_encrypted), 65_535)

    def test_concurrent_webhook_idempotency_key_creates_only_one_run(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        original_lock = svc._lock_delivery_scope
        both_checked = threading.Barrier(2)

        def synchronize_before_lock(*args, **kwargs):
            both_checked.wait(timeout=10)
            return original_lock(*args, **kwargs)

        def deliver():
            return self._webhook(token, {"event": "push"}, {"Idempotency-Key": "same-race-key"})

        with patch.object(svc, "_lock_delivery_scope", side_effect=synchronize_before_lock):
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(lambda _index: deliver(), range(2)))

        self.assertEqual(sorted(response.status_code for response in responses), [200, 202])
        self.assertEqual(sorted(response.json()["semantics"] for response in responses),
                         ["accepted", "duplicate"])
        runs = self.client("alice").get(f"/api/automations/{auto_id}/runs").json()["runs"]
        self.assertEqual(len(runs), 1)
        deliveries = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        self.assertEqual(sorted(row["status"] for row in deliveries), ["accepted", "duplicate"])

    def test_concurrent_api_trigger_idempotency_key_creates_only_one_run(self):
        auto_id = self._create()["id"]
        trigger = self._add_trigger("alice", auto_id, kind="api").json()
        trigger_id = trigger["trigger"]["id"]
        token = trigger["secret"]["token"]
        original_lock = svc._lock_delivery_scope
        both_ready = threading.Barrier(2)

        def synchronize_before_lock(*args, **kwargs):
            both_ready.wait(timeout=10)
            return original_lock(*args, **kwargs)

        def invoke():
            return self.client("alice").post(
                f"/api/automations/{auto_id}/triggers/{trigger_id}/invoke",
                json={"event": "api.invoke"},
                headers={"X-Automation-Token": token, "Idempotency-Key": "same-api-key"},
            )

        with patch.object(svc, "_lock_delivery_scope", side_effect=synchronize_before_lock):
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(lambda _index: invoke(), range(2)))

        self.assertEqual(sorted(response.status_code for response in responses), [200, 202])
        self.assertEqual(sorted(response.json()["semantics"] for response in responses),
                         ["accepted", "duplicate"])
        runs = self.client("alice").get(f"/api/automations/{auto_id}/runs").json()["runs"]
        self.assertEqual(len(runs), 1)

    def test_authenticated_api_trigger_persists_selected_workspace(self):
        workspace = self.client("alice").post(
            "/api/workspaces", json={"name": "API 触发工作区"})
        self.assertEqual(workspace.status_code, 201, workspace.text)
        workspace_id = workspace.json()["workspace"]["id"]
        headers = {"X-Workspace-ID": str(workspace_id)}
        auto = self.client("alice").post(
            "/api/automations", json={"name": "API selected workspace", "runbook": _runbook(),
                                      "owner_track": "agent", "owner_id_ref": "5",
                                      "exec_mode": "run_only"}, headers=headers)
        self.assertEqual(auto.status_code, 200, auto.text)
        auto_id = auto.json()["automation"]["id"]
        trigger = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers", json={"kind": "api"}, headers=headers).json()

        response = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers/{trigger['trigger']['id']}/invoke",
            json={"event": "workspace scoped"},
            headers={**headers, "X-Automation-Token": trigger["secret"]["token"]},
        )

        self.assertEqual(response.status_code, 202, response.text)
        stored = self.db.get(AutomationRun, response.json()["run_id"])
        self.assertEqual(stored.workspace_id, workspace_id)

    def test_webhook_payload_limit_records_failure(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        big = b'{"event":"push","blob":"' + b"x" * (65 * 1024) + b'"}'
        r = self._webhook_raw(token, big)
        self.assertEqual(r.status_code, 413, r.text)
        self.assertIn("超上限", r.json()["detail"])
        delivs = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        self.assertEqual(len(delivs), 1)
        self.assertEqual(delivs[0]["status"], "rejected")
        self.assertGreater(delivs[0]["payload_bytes"], 64 * 1024)
        self.assertFalse(delivs[0]["replayable"])
        runs = self.client("alice").get(f"/api/automations/{auto_id}/runs").json()["runs"]
        self.assertEqual(runs, [])

    def test_webhook_rotate_invalidates_old_url(self):
        auto_id = self._create()["id"]
        webhook = self._add_trigger("alice", auto_id, kind="webhook").json()
        old_token = webhook["secret"]["token"]
        old_mask = webhook["trigger"]["secret_preview"]

        r = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers/{webhook['trigger']['id']}/rotate")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        new_token = data["secret"]["token"]
        self.assertNotEqual(new_token, old_token)
        self.assertNotEqual(data["trigger"]["secret_preview"], old_mask)

        stale = self._webhook(old_token, {"event": "push"})
        self.assertEqual(stale.status_code, 404, stale.text)
        fresh = self._webhook(new_token, {"event": "push"})
        self.assertEqual(fresh.status_code, 202, fresh.text)

        # schedule 触发器没有 URL，Rotate 必须明确拒绝
        sched = self._add_trigger("alice", auto_id).json()["trigger"]
        r = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers/{sched['id']}/rotate")
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("只有 webhook", r.json()["detail"])

    def test_webhook_event_filter_and_six_step_inference(self):
        auto_id = self._create()["id"]
        trigger = self._add_trigger("alice", auto_id, kind="webhook",
                                    event_filter=[{"event": "push",
                                                   "actions": ["opened"]}]).json()["trigger"]
        token = self._add_trigger("alice", auto_id, kind="webhook",
                                  event_filter=[{"event": "push",
                                                 "actions": ["opened"]}]).json()["secret"]["token"]
        self.assertEqual(trigger["event_filter"], [{"event": "push", "actions": ["opened"]}])

        ignored = self._webhook(token, {"event": "issues", "action": "opened"})
        self.assertEqual(ignored.status_code, 200, ignored.text)
        self.assertEqual(ignored.json()["semantics"], "ignored")

        ok = self._webhook(token, {"event": "push", "action": "opened"})
        self.assertEqual(ok.status_code, 202, ok.text)
        self.assertEqual(ok.json()["inferred_at_step"], 1)

        # 第 2 步：X-GitHub-Event
        step2 = self._webhook(token, {"action": "opened"}, {"X-GitHub-Event": "push"})
        self.assertEqual(step2.json()["inferred_at_step"], 2)
        # 第 5 步：正文 type —— 必须用**空规则**的触发器（带 push 过滤的会把 note 正确过滤成 ignored）
        plain5_id = self._create(name="第5步规则")["id"]
        token5 = self._add_trigger("alice", plain5_id, kind="webhook").json()["secret"]["token"]
        step5 = self._webhook(token5, {"type": "note"})
        self.assertEqual(step5.status_code, 202, step5.text)
        self.assertEqual(step5.json()["inferred_at_step"], 5)
        # 第 6 步：兜底 webhook.received 且仍收（空规则 = 全收）
        plain_id = self._create(name="全收规则")["id"]
        plain_token = self._add_trigger("alice", plain_id, kind="webhook").json()["secret"]["token"]
        step6 = self._webhook(plain_token, {})
        self.assertEqual(step6.status_code, 202, step6.text)
        self.assertEqual(step6.json()["inferred_at_step"], 6)
        self.assertEqual(step6.json()["event"], "webhook.received")

    def test_webhook_rejects_malformed_json(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        r = self._webhook_raw(token, b"not-json")
        self.assertEqual(r.status_code, 400, r.text)
        r = self._webhook_raw("af_wh_deadbeef", b"{}")
        self.assertEqual(r.status_code, 404, r.text)

    # ── ⑤ 执行模式 ────────────────────────────────────────
    def test_exec_mode_two_options(self):
        auto = self._create(exec_mode="create_issue")
        self.assertEqual(auto["exec_mode"], "create_issue")
        c = self.client("alice")
        r = c.put(f"/api/automations/{auto['id']}", json={"exec_mode": "run_only"})
        self.assertEqual(r.json()["automation"]["exec_mode"], "run_only")
        self.assertEqual(r.json()["automation"]["spec_version"], 2)
        bad = c.put(f"/api/automations/{auto['id']}", json={"exec_mode": "digest"})
        self.assertEqual(bad.status_code, 400, bad.text)
        self.assertIn("执行模式", bad.json()["detail"])
        bad = c.post("/api/automations", json={
            "name": "坏模式", "runbook": _runbook(), "owner_track": "agent",
            "owner_id_ref": "5", "exec_mode": "nope"})
        self.assertEqual(bad.status_code, 400, bad.text)

    def test_run_now_persists_a_real_queued_automation_run(self):
        client = self.client("alice")
        workspace = client.post("/api/workspaces", json={"name": "自动化运行工作区"})
        self.assertEqual(workspace.status_code, 201, workspace.text)
        workspace_id = workspace.json()["workspace"]["id"]
        auto = client.post(
            "/api/automations", json={"name": "Run now selected workspace", "runbook": _runbook(),
                                      "owner_track": "agent", "owner_id_ref": "5",
                                      "exec_mode": "run_only"},
            headers={"X-Workspace-ID": str(workspace_id)})
        self.assertEqual(auto.status_code, 200, auto.text)
        auto_id = auto.json()["automation"]["id"]
        response = client.post(f"/api/automations/{auto_id}/run",
                               headers={"X-Workspace-ID": str(workspace_id)})
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.json()["run"]["status"], "queued")
        rows = self.client("alice").get(
            f"/api/automations/{auto_id}/runs",
            headers={"X-Workspace-ID": str(workspace_id)},
        ).json()["runs"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["trigger_label"], "Run now")
        stored = self.db.get(AutomationRun, rows[0]["id"])
        self.assertEqual(stored.workspace_id, workspace_id)

    def test_run_history_exposes_pending_crash_recovery_schedule(self):
        auto_id = self._create()["id"]
        retry_at = datetime.datetime(2026, 11, 18, 8, 16)
        run = AutomationRun(
            automation_id=auto_id, requested_by_id="alice", status="failed",
            summary="运行进程中断；将复用同一运行和幂等任务关联重试",
            error="运行进程中断；将复用同一运行和幂等任务关联重试",
            error_kind="stale_timeout", attempt_count=1, next_retry_at=retry_at,
        )
        self.db.add(run)
        self.db.commit()

        rows = self.client("alice").get(f"/api/automations/{auto_id}/runs").json()["runs"]

        self.assertEqual(rows[0]["attempt_count"], 1)
        self.assertEqual(rows[0]["next_retry_at"], "2026-11-18T08:16:00")

    def test_run_history_is_limited_to_selected_workspace(self):
        from models.workspace import Workspace, WorkspaceMember

        auto_id = self._create()["id"]
        default = self.db.query(Workspace).filter_by(slug="default").one()
        other = Workspace(name="自动化隔离工作区", slug="automation-run-scope", created_by="alice")
        self.db.add(other)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=other.id, user_id="alice", role="owner"))
        first = AutomationRun(automation_id=auto_id, workspace_id=default.id,
                              requested_by_id="alice", status="failed", error="default-secret")
        self.db.add(first)
        self.db.commit()

        default_rows = self.client("alice").get(
            f"/api/automations/{auto_id}/runs",
        ).json()["runs"]
        other_response = self.client("alice").get(
            f"/api/automations/{auto_id}/runs",
            headers={"X-Workspace-ID": str(other.id)},
        )

        self.assertEqual([row["id"] for row in default_rows], [first.id])
        self.assertNotIn("other-secret", str(default_rows))
        self.assertEqual(other_response.status_code, 404, other_response.text)

    def test_delivery_history_is_limited_to_selected_workspace(self):
        from models.workspace import Workspace, WorkspaceMember

        auto_id = self._create()["id"]
        other = Workspace(name="投递隔离工作区", slug="automation-delivery-scope", created_by="alice")
        self.db.add(other)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=other.id, user_id="alice", role="owner"))
        self.db.commit()
        created = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers", json={"kind": "api"})
        self.assertEqual(created.status_code, 200, created.text)
        scoped_trigger = created.json()["trigger"]
        scoped_token = created.json()["secret"]["token"]
        default_invoke = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers/{scoped_trigger['id']}/invoke",
            headers={"x-automation-token": scoped_token}, json={"scope": "default-secret"})
        other_invoke = self.client("alice").post(
            f"/api/automations/{auto_id}/triggers/{scoped_trigger['id']}/invoke",
            headers={"x-automation-token": scoped_token, "X-Workspace-ID": str(other.id)},
            json={"scope": "other-secret"})
        self.assertEqual(default_invoke.status_code, 202, default_invoke.text)
        self.assertEqual(other_invoke.status_code, 404, other_invoke.text)

        default_rows = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        other_rows = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries",
            headers={"X-Workspace-ID": str(other.id)})

        self.assertEqual([row["id"] for row in default_rows], [default_invoke.json()["delivery_id"]])
        self.assertNotIn("other-secret", str(default_rows))
        self.assertEqual(other_rows.status_code, 404, other_rows.text)

    def test_run_and_delivery_history_support_server_offset_and_totals(self):
        from models.workspace import Workspace

        auto_id = self._create()["id"]
        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        self.db.add_all([
            AutomationRun(automation_id=auto_id, workspace_id=workspace.id,
                          requested_by_id="alice", status="completed", summary=f"run-{i}")
            for i in range(205)
        ])
        self.db.add_all([
            AutomationDelivery(automation_id=auto_id, workspace_id=workspace.id,
                               event=f"delivery-{i}", status="accepted", response_code=202)
            for i in range(205)
        ])
        self.db.commit()

        run_page = self.client("alice").get(
            f"/api/automations/{auto_id}/runs?limit=20&offset=200")
        delivery_page = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries?limit=20&offset=200")

        self.assertEqual(run_page.status_code, 200, run_page.text)
        self.assertEqual(delivery_page.status_code, 200, delivery_page.text)
        self.assertEqual(run_page.json()["total"], 205)
        self.assertFalse(run_page.json()["has_more"])
        self.assertEqual(len(run_page.json()["runs"]), 5)
        self.assertEqual(run_page.json()["runs"][0]["summary"], "run-4")
        self.assertEqual(delivery_page.json()["total"], 205)
        self.assertFalse(delivery_page.json()["has_more"])
        self.assertEqual(len(delivery_page.json()["deliveries"]), 5)
        self.assertEqual(delivery_page.json()["deliveries"][0]["event"], "delivery-4")

    def test_run_and_delivery_history_reject_invalid_pagination(self):
        auto_id = self._create()["id"]
        client = self.client("alice")
        for collection in ("runs", "deliveries"):
            self.assertEqual(client.get(
                f"/api/automations/{auto_id}/{collection}?limit=0").status_code, 422)
            self.assertEqual(client.get(
                f"/api/automations/{auto_id}/{collection}?limit=20&offset=-1").status_code, 422)
            self.assertEqual(client.get(
                f"/api/automations/{auto_id}/{collection}?limit=201").status_code, 422)

    def test_owner_track_is_exclusive(self):
        r = self.client("alice").post("/api/automations", json={
            "name": "混指", "runbook": _runbook(), "owner_track": "both",
            "owner_id_ref": "5", "exec_mode": "run_only"})
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("负责人轨", r.json()["detail"])
        r = self.client("alice").post("/api/automations", json={
            "name": "空负责人", "runbook": _runbook(), "owner_track": "squad",
            "owner_id_ref": "", "exec_mode": "run_only"})
        self.assertEqual(r.status_code, 400, r.text)

    # ── ⑥ 两级账本 ────────────────────────────────────────
    def test_two_ledgers_and_replay_view(self):
        auto_id = self._create()["id"]
        trigger = self._add_trigger("alice", auto_id).json()["trigger"]
        base = utcnow()
        for i, (status, err, kind) in enumerate((
                ("completed", "", ""),
                ("failed", "exit 1", "work"),
                ("completed", "", ""),
                ("skipped", "负责人在 run_only 下离线", "gate"),
        )):
            self.db.add(AutomationRun(automation_id=auto_id, trigger_id=trigger["id"],
                                      status=status, summary=f"run-{i}",
                                      error=err, error_kind=kind,
                                      spec_version=2,
                                      started_at=base - datetime.timedelta(hours=i)))
        self.db.commit()

        data = self.client("alice").get(f"/api/automations/{auto_id}/runs").json()
        rows = data["runs"]
        self.assertEqual(len(rows), 4)
        # 排序口径：最近**写入**在前（id desc）——与实现一致；按 summary 定位再断言字段
        self.assertEqual(rows[0]["summary"], "run-3", "运行史最近写入在前（id desc）")
        by_summary = {r["summary"]: r for r in rows}
        self.assertEqual(by_summary["run-1"]["error_kind"], "work")
        self.assertEqual(by_summary["run-3"]["error_kind"], "gate")
        self.assertEqual(rows[0]["trigger_label"], f"schedule#{trigger['id']}")
        self.assertIn("分母只算完结", data["note"])

        row = self.client("alice").get(f"/api/automations/{auto_id}").json()["automation"]
        stats = row["failure_7d"]
        self.assertEqual(stats["sample"], 3, "skipped 不计入分母")
        self.assertEqual(stats["failed"], 1)
        self.assertAlmostEqual(stats["rate"], 1 / 3, places=6)
        self.assertFalse(stats["breaker_gate"], "样本 <50 不进熔断判定")

        # 第二级账本：投递记录（含不可重放的一类）
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        accepted = self._webhook(token, {"event": "push"})
        accepted_run = self.db.get(AutomationRun, accepted.json()["run_id"])
        accepted_run.status = "completed"
        accepted_run.finished_at = utcnow()
        self.db.commit()
        self._webhook_raw(token, b"x" * (65 * 1024))
        delivs = self.client("alice").get(
            f"/api/automations/{auto_id}/deliveries").json()["deliveries"]
        by_status = {d["status"]: d for d in delivs}
        self.assertTrue(by_status["accepted"]["replayable"])
        self.assertFalse(by_status["rejected"]["replayable"])
        self.assertIn("不可重放", by_status["rejected"]["replay_block_reason"])

    def test_empty_ledgers_are_empty_not_fake(self):
        auto_id = self._create()["id"]
        c = self.client("alice")
        self.assertEqual(c.get(f"/api/automations/{auto_id}/runs").json()["runs"], [])
        self.assertEqual(c.get(f"/api/automations/{auto_id}/deliveries").json()["deliveries"], [])

    # ── ⑦ 治理三态 + 审计 ─────────────────────────────────
    def test_governance_three_states_and_audit(self):
        auto_id = self._create()["id"]
        c = self.client("alice")

        r = c.post(f"/api/automations/{auto_id}/pause", json={"reason": "负责人离线太久"})
        self.assertEqual(r.status_code, 200, r.text)
        row = r.json()["automation"]
        self.assertEqual(row["status"], "paused")
        self.assertFalse(row["enabled"])
        self.assertEqual(row["paused_reason"], "负责人离线太久")
        self.assertEqual(row["permissions"]["run"]["reason"], "paused")

        r = c.post(f"/api/automations/{auto_id}/resume")
        self.assertEqual(r.json()["automation"]["status"], "enabled")
        self.assertTrue(r.json()["automation"]["enabled"])

        # 熔断：打开即停三入口，且恢复必须人点
        r = c.post(f"/api/automations/{auto_id}/breaker",
                   json={"open": True, "reason": "近 7d 47 败 / 51 完结"})
        row = r.json()["automation"]
        self.assertTrue(row["breaker_open"])
        self.assertFalse(row["enabled"])
        self.assertEqual(row["permissions"]["run"]["reason"], "breaker_open")
        self.assertIn("人点恢复", row["permissions"]["run"]["detail"])

        r = c.post(f"/api/automations/{auto_id}/breaker", json={"open": False})
        self.assertFalse(r.json()["automation"]["breaker_open"])
        self.assertFalse(r.json()["automation"]["enabled"], "复位熔断不自动恢复触发")

        # 归档 = 删除的软形态：停未来触发，历史账保留，没有「恢复触发」
        c.post(f"/api/automations/{auto_id}/resume")
        r = c.post(f"/api/automations/{auto_id}/archive", json={"reason": "目标队已归档"})
        row = r.json()["automation"]
        self.assertEqual(row["status"], "archived")
        self.assertFalse(row["permissions"]["run"]["allowed"])
        self.assertEqual(row["permissions"]["run"]["reason"], "archived")
        r = c.post(f"/api/automations/{auto_id}/resume")
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("已归档", r.json()["detail"])

        actions = self._audit_actions()
        for action in ("automation.create", "automation.pause", "automation.resume",
                       "automation.breaker", "automation.archive"):
            self.assertIn(action, actions, f"审计缺少 {action}：{actions}")

    def test_archived_automation_skips_delivery(self):
        auto_id = self._create()["id"]
        token = self._add_trigger("alice", auto_id, kind="webhook").json()["secret"]["token"]
        self.client("alice").post(f"/api/automations/{auto_id}/archive", json={})
        r = self._webhook(token, {"event": "push"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["semantics"], "skipped")
        self.assertIn("archived", r.json()["detail"])

    # ── ⑧ 两本账 + ⑨ 404 ─────────────────────────────────
    def test_permission_books_are_separate(self):
        auto_id = self._create()["id"]
        row = self.client("alice").get(f"/api/automations/{auto_id}").json()["automation"]
        self.assertTrue(row["permissions"]["manage"]["allowed"])
        self.assertTrue(row["permissions"]["run"]["allowed"])

        # 暂停后：仍能管，但不能真跑 —— 两本账分开
        self.client("alice").post(f"/api/automations/{auto_id}/pause", json={})
        row = self.client("alice").get(f"/api/automations/{auto_id}").json()["automation"]
        self.assertTrue(row["permissions"]["manage"]["allowed"])
        self.assertFalse(row["permissions"]["run"]["allowed"])

        # admin 能管他人资源；普通成员一律 404（不用 403 探测）
        row = self.client("root").get(f"/api/automations/{auto_id}").json()["automation"]
        self.assertTrue(row["permissions"]["manage"]["allowed"])
        c = self.client("bob")
        self.assertEqual(c.get(f"/api/automations/{auto_id}").status_code, 404)
        self.assertEqual(c.put(f"/api/automations/{auto_id}", json={"name": "x"}).status_code, 404)
        self.assertEqual(c.post(f"/api/automations/{auto_id}/pause", json={}).status_code, 404)
        self.assertEqual(c.post(f"/api/automations/{auto_id}/archive", json={}).status_code, 404)
        self.assertEqual(c.get(f"/api/automations/{auto_id}/runs").status_code, 404)
        self.assertEqual(c.get(f"/api/automations/{auto_id}/deliveries").status_code, 404)
        self.assertEqual(c.delete(
            f"/api/automations/{auto_id}/triggers/1").status_code, 404)

    def test_unknown_trigger_and_automation_are_404(self):
        auto_id = self._create()["id"]
        c = self.client("alice")
        self.assertEqual(c.get("/api/automations/99999").status_code, 404)
        self.assertEqual(c.delete(f"/api/automations/{auto_id}/triggers/99999").status_code, 404)


class TestAutomationServiceUnits(unittest.TestCase):
    """纯函数级用例：cron 解析与 next_runs 必须真算（不依赖 DB）。"""

    def test_cron_rejects_seconds_field(self):
        with self.assertRaises(svc.AutomationError) as ctx:
            svc.parse_cron("0 30 8 * * 1-5")
        self.assertIn("5 段", str(ctx.exception))

    def test_next_runs_weekday_window(self):
        now = datetime.datetime(2026, 10, 23, 9, 0, tzinfo=datetime.timezone.utc)  # 周五
        rows = svc.next_runs("30 8 * * 1-5", "Asia/Shanghai", 3, now=now)
        days = [datetime.datetime.fromisoformat(r).strftime("%m-%d") for r in rows]
        # 上海 17:00 = 周五已过 08:30 → 下周一、二、三
        self.assertEqual(days, ["10-26", "10-27", "10-28"])

    def test_next_runs_yearly(self):
        now = datetime.datetime(2026, 10, 23, 9, 0, tzinfo=datetime.timezone.utc)
        rows = svc.next_runs("0 0 1 1 *", "Asia/Shanghai", 3, now=now)
        years = [r[:4] for r in rows]
        self.assertEqual(years, ["2027", "2028", "2029"])

    def test_timezone_rejects_unknown(self):
        with self.assertRaises(svc.AutomationError):
            svc.resolve_timezone("Not/AZone")


if __name__ == "__main__":
    unittest.main()
