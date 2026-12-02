"""创建 Agent 不再选「模型 Provider / API Key」（RULINGS 2026-10-15 裁撤项的代码落地）。

口径：
- 可作用的模型来自运行时（`GET /api/runtimes` 的 `models`），表单只选运行时 + 模型；
- 平台不再收 Agent 级凭据：创建/更新都不落 api_key；
- provider 由运行时推导（CLI 运行时 → `cli`），显式传入仍校验；
- `cli` 通道必须落到**这个** Agent 的运行时上，落不到就报错（不静默换 CLI 代跑）。
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models.agent import Agent
from services.cli_provider import CLI_KINDS, CliProvider
from services.llm_providers import get_provider
from tests._auth_harness import AuthHarness


class TestAgentModelFromRuntime(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def _create(self, **over):
        payload = {"name": "审查助手"}
        payload.update(over)
        return self.client("alice").post("/api/agents", json=payload)

    def _row(self, agent_id):
        db = self.Session()
        try:
            return db.query(Agent).filter(Agent.id == agent_id).first()
        finally:
            db.close()

    def test_public_scene_can_be_bound_when_creating_agent(self):
        """公开场景可挂载到自己的 Agent；私有场景仍不能跨 owner 绑定。"""
        from models.orchestration import OrchestrationInstance

        public_scene = OrchestrationInstance(owner_id="alice", name="公开场景",
                                             yaml_raw="spec: {}", visibility="public")
        private_scene = OrchestrationInstance(owner_id="alice", name="私有场景",
                                              yaml_raw="spec: {}", visibility="private")
        self.db.add_all([public_scene, private_scene])
        self.db.commit()

        client = self.client("bob")
        public_result = client.post("/api/agents", json={
            "name": "挂载公开场景", "runtime": "custom", "scene_id": public_scene.id,
        })
        self.assertEqual(public_result.status_code, 200, public_result.text)
        self.assertEqual(public_result.json()["scene_id"], public_scene.id)

        private_result = client.post("/api/agents", json={
            "name": "不能挂载私有场景", "runtime": "custom", "scene_id": private_scene.id,
        })
        self.assertEqual(private_result.status_code, 400, private_result.text)

    def test_public_scene_can_be_bound_when_updating_agent(self):
        from models.orchestration import OrchestrationInstance

        public_scene = OrchestrationInstance(owner_id="alice", name="公开场景",
                                             yaml_raw="spec: {}", visibility="public")
        self.db.add(public_scene)
        self.db.commit()
        client = self.client("bob")
        created = client.post("/api/agents", json={"name": "我的 Agent", "runtime": "custom"})
        self.assertEqual(created.status_code, 200, created.text)

        updated = client.put(f"/api/agents/{created.json()['id']}",
                             json={"scene_id": public_scene.id})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["scene_id"], public_scene.id)

    def test_bound_public_scene_can_be_invoked_until_visibility_is_revoked(self):
        from models.orchestration import OrchestrationInstance
        from models.workspace import Workspace

        public_scene = OrchestrationInstance(owner_id="alice", name="公开场景",
                                             yaml_raw="spec: {}", visibility="public")
        self.db.add(public_scene)
        self.db.commit()
        client = self.client("bob")
        created = client.post("/api/agents", json={
            "name": "可调用公开场景", "runtime": "custom", "scene_id": public_scene.id,
        })
        self.assertEqual(created.status_code, 200, created.text)

        with patch("services.orchestration_executor.execute_scene",
                   return_value={"output": "scene result"}) as execute:
            invoked = client.post(f"/api/agents/{created.json()['id']}/invoke-scene",
                                  json={"input": {"question": "hello"}})
        self.assertEqual(invoked.status_code, 200, invoked.text)
        self.assertEqual(invoked.json()["output"], "scene result")
        self.assertEqual(execute.call_args.args[1].id, public_scene.id)
        self.assertEqual(execute.call_args.args[2], "bob")
        default_workspace = self.db.query(Workspace).filter_by(slug="default").one()
        self.assertEqual(execute.call_args.kwargs["workspace_id"], default_workspace.id)

        public_scene.visibility = "private"
        self.db.commit()
        with patch("services.orchestration_executor.execute_scene",
                   return_value={"output": "must not run"}) as revoked_execute:
            revoked = client.post(f"/api/agents/{created.json()['id']}/invoke-scene",
                                  json={"input": {}})
        self.assertEqual(revoked.status_code, 404, revoked.text)
        revoked_execute.assert_not_called()

    def test_bound_scene_invocation_persists_selected_workspace(self):
        from models.orchestration import OrchestrationInstance, SceneRun
        from models.workspace import Workspace, WorkspaceMember
        workspace = Workspace(name="Alice 第二工作区", slug="agent-bound-scene-workspace",
                              created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        scene = OrchestrationInstance(owner_id="alice", name="Alice 场景",
                                      yaml_raw="spec: {}", visibility="private")
        self.db.add(scene)
        self.db.commit()
        client = self.client("alice")
        agent = client.post("/api/agents", json={
            "name": "绑定场景的 Agent", "runtime": "custom", "scene_id": scene.id,
        })
        self.assertEqual(agent.status_code, 200, agent.text)

        with patch("services.orchestration_executor.execute_queued_scene_run"), \
             patch("services.orchestration_executor._scene_response",
                   return_value={"output": "scene result", "status": "queued", "queued": True}):
            invoked = client.post(
                f"/api/agents/{agent.json()['id']}/invoke-scene",
                json={"input": {"request": "从第二工作区调用"}},
                headers={"X-Workspace-ID": str(workspace.id)},
            )

        self.assertEqual(invoked.status_code, 200, invoked.text)
        run = self.db.query(SceneRun).filter_by(caller_id="alice").one()
        self.assertEqual(run.workspace_id, workspace.id)

    def test_bound_scene_invocation_rejects_nonmember_workspace(self):
        from models.orchestration import OrchestrationInstance
        from models.workspace import Workspace

        workspace = Workspace(name="非成员工作区", slug="agent-scene-nonmember",
                              created_by="bob")
        self.db.add(workspace)
        scene = OrchestrationInstance(owner_id="alice", name="Alice 私有场景",
                                      yaml_raw="spec: {}", visibility="private")
        self.db.add(scene)
        self.db.commit()
        client = self.client("alice")
        agent = client.post("/api/agents", json={
            "name": "非成员场景 Agent", "runtime": "custom", "scene_id": scene.id,
        })
        self.assertEqual(agent.status_code, 200, agent.text)

        with patch("services.orchestration_executor.execute_scene") as execute:
            denied = client.post(
                f"/api/agents/{agent.json()['id']}/invoke-scene",
                json={"input": {"request": "不应执行"}},
                headers={"X-Workspace-ID": str(workspace.id)},
            )

        self.assertEqual(denied.status_code, 404, denied.text)
        execute.assert_not_called()

    # ── 创建：不需要 provider / api_key ───────────────────────────────
    def test_create_cli_runtime_derives_cli_provider(self):
        """MF-01：runtime=dsh + 只选模型 → 落库 provider=cli、无凭据。"""
        r = self._create(runtime="dsh", model_name="local-anthropic/deepseek-flash")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["model_provider"], "cli")
        self.assertEqual(body["model_name"], "local-anthropic/deepseek-flash")
        self.assertIsNone(body["api_key"])          # 没落任何凭据
        self.assertEqual(self._row(body["id"]).api_key_encrypted, "")

    def test_create_claude_code_runtime_derives_local_cli_provider(self):
        response = self._create(runtime="claude_code")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["model_provider"], "cli")
        self.assertIsNone(response.json()["api_key"])
        self.assertEqual(get_provider("cli", "claude_code").kind, "claude_code")

    def test_create_without_any_model_fields(self):
        """MF-02：整条模型字段都不传也能创建（模型留空 = 用运行时自身默认）。"""
        r = self._create(runtime="hermes")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["model_provider"], "cli")
        self.assertEqual(body["model_name"], "")

    def test_create_legacy_runtime_rejected(self):
        """MF-03（D8 订正）：langgraph 不再是运行时（§6.28），创建被拒。"""
        r = self._create(runtime="langgraph")
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("不支持的 runtime", r.json()["detail"])

    def test_create_without_runtime_rejected(self):
        """D8：runtime 必填（不再默认 langgraph）。"""
        r = self.client("alice").post("/api/agents", json={"name": "no-rt"})
        self.assertEqual(r.status_code, 400, r.text)

    def test_create_custom_runtime_keeps_openai_default(self):
        """MF-03 原意的替身：非 CLI 白名单运行时（custom）维持旧默认 provider。"""
        r = self._create(runtime="custom")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["model_provider"], "openai")

    def test_explicit_provider_still_validated(self):
        """MF-04：CLI 运行时通道由运行时决定，旧客户端的 Ollama 值不能改道。"""
        bad = self._create(runtime="dsh", model_provider="unknown_provider")
        self.assertEqual(bad.status_code, 400, bad.text)
        self.assertIn("model_provider", bad.json()["detail"])
        ok = self._create(runtime="dsh", model_provider="cli")
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["model_provider"], "cli")
        legacy = self._create(runtime="dsh", model_provider="ollama")
        self.assertEqual(legacy.status_code, 200, legacy.text)
        self.assertEqual(legacy.json()["model_provider"], "cli")

    def test_create_ignores_api_key_field(self):
        """MF-05：请求体里带 api_key 也不再落库（凭据留在运行时机器）。"""
        r = self._create(runtime="dsh", api_key="sk-should-not-be-stored")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(r.json()["api_key"])
        self.assertEqual(self._row(r.json()["id"]).api_key_encrypted, "")

    def test_remote_task_executor_binding_requires_owner_cli_and_ready_protocol(self):
        import routes.runtimes_api as runtimes_api
        from models.runtime_registry import RuntimeRegistry
        from time_utils import utcnow

        with patch.object(runtimes_api, "SessionLocal", self.Session):
            created = self.client("alice").post("/api/runtimes/executors", json={"name": "codex runner"}).json()
            runtime = RuntimeRegistry(machine_id=created["executor"]["machine_id"], machine_name="codex runner",
                                      cli="codex", executor_id=created["executor"]["id"], owner_id="alice",
                                      capabilities_json='["task_execute_v1"]', last_seen=utcnow())
            self.db.add(runtime)
            self.db.commit()
            bound = self._create(runtime="codex", runtime_registry_id=runtime.id)
            self.assertEqual(bound.status_code, 200, bound.text)
            self.assertEqual(bound.json()["runtime_registry_id"], runtime.id)
            wrong_cli = self._create(runtime="dsh", runtime_registry_id=runtime.id)
            self.assertEqual(wrong_cli.status_code, 400, wrong_cli.text)

            bob_executor = self.client("bob").post("/api/runtimes/executors", json={"name": "private"}).json()
            bob_runtime = RuntimeRegistry(machine_id=bob_executor["executor"]["machine_id"], machine_name="private",
                                          cli="codex", executor_id=bob_executor["executor"]["id"], owner_id="bob",
                                          capabilities_json='["task_execute_v1"]', last_seen=utcnow())
            self.db.add(bob_runtime)
            self.db.commit()
            other_owner = self._create(runtime="codex", runtime_registry_id=bob_runtime.id)
            self.assertEqual(other_owner.status_code, 400, other_owner.text)

    # ── 更新：provider 跟随运行时，但不无条件改写存量行 ──────────────
    def test_update_runtime_switches_provider(self):
        """MF-06：改运行时 → provider 跟着推导成 cli。"""
        created = self._create(runtime="custom").json()
        self.assertEqual(created["model_provider"], "openai")
        r = self.client("alice").put(f"/api/agents/{created['id']}", json={"runtime": "dsh"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["model_provider"], "cli")

    def test_unrelated_update_canonicalizes_legacy_cli_provider(self):
        """MF-07：CLI runtime 的旧 Agent 不能在无关更新后继续显示/使用 Ollama。"""
        created = self._create(runtime="codex", model_provider="deepseek").json()
        self.assertEqual(created["model_provider"], "cli")
        r = self.client("alice").put(f"/api/agents/{created['id']}", json={"name": "改个名字"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["model_provider"], "cli")

    def test_update_ignores_api_key_field(self):
        """MF-08：更新也不收凭据。"""
        created = self._create(runtime="dsh").json()
        r = self.client("alice").put(f"/api/agents/{created['id']}", json={"api_key": "sk-late"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(r.json()["api_key"])
        self.assertEqual(self._row(created["id"]).api_key_encrypted, "")

    # ── cli 通道必须落到该 Agent 的运行时上 ──────────────────────────
    def test_cli_provider_follows_runtime(self):
        """MF-09：get_provider('cli', runtime) 用该运行时自己的 CLI。"""
        for kind in CLI_KINDS:
            provider = get_provider("cli", kind)
            self.assertIsInstance(provider, CliProvider)
            self.assertEqual(provider.kind, kind)

    def test_cli_runtime_cannot_be_routed_to_ollama(self):
        """MF-12：runtime 是本机 CLI 时，即使存量 provider 写着 ollama 也走对应 CLI。"""
        for kind in CLI_KINDS:
            provider = get_provider("ollama", kind)
            self.assertIsInstance(provider, CliProvider)
            self.assertEqual(provider.kind, kind)

    def test_cli_provider_falls_back_to_global_without_runtime(self):
        """MF-10：未指定运行时保持旧行为（全局 RSI_CLI_PROVIDER）。"""
        provider = get_provider("cli")
        self.assertIsInstance(provider, CliProvider)

    def test_cli_provider_rejects_unrunnable_runtime(self):
        """MF-11：cli 通道落不到该运行时 → 报错，不静默换另一个 CLI。"""
        with self.assertRaises(ValueError) as ctx:
            get_provider("cli", "unknown-runtime")
        self.assertIn("unknown-runtime", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
