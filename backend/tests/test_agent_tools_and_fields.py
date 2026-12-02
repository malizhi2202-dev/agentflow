"""v23 全字段迁移：Agent ↔ 技能绑定、Agent 附加字段、小队成员角色、工具 config。

迁移脚本负责「数据搬过来」，这里负责「搬过来之后 API 能存能读」：
- 绑定：POST/DELETE/GET `/api/agents/{id}/tools`（唯一键幂等、越权 404）；
- Agent 附加字段：`avatar_url` / `custom_env` 等（multica 侧是 emoji 头像 + opaque 配置块）；
- 小队成员 `role`（member / leader / expert-reviewer）；
- 工具 `config_json`（multica `skill.config`）。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models.agent import Agent
from models.agent_tool import AgentTool
from models.teams import SquadMember, TeamMember
from models.tool import Tool
from services import team_service
from tests._auth_harness import AuthHarness


class TestAgentToolBinding(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def _agent(self, name="审查助手"):
        r = self.client("alice").post("/api/agents", json={"name": name, "runtime": "hermes"})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["id"]

    def _tool(self, name="code-review", type_="skill"):
        r = self.client("alice").post("/api/tools", json={"name": name, "type": type_,
                                                         "description": "审查", "content_md": "# 正文"})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["id"]

    def test_bind_list_unbind(self):
        """AT-01：绑定 → 列表能查到（带 name/type）→ 解绑后为空。"""
        client = self.client("alice")
        agent_id, tool_id = self._agent(), self._tool()
        r = client.post(f"/api/agents/{agent_id}/tools", json={"tool_id": tool_id})
        self.assertEqual(r.status_code, 200, r.text)
        listed = client.get(f"/api/agents/{agent_id}/tools").json()["tools"]
        self.assertEqual([(t["id"], t["name"], t["type"]) for t in listed], [(tool_id, "code-review", "skill")])
        r2 = client.delete(f"/api/agents/{agent_id}/tools/{tool_id}")
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertEqual(client.get(f"/api/agents/{agent_id}/tools").json()["tools"], [])

    def test_bind_is_idempotent(self):
        """AT-02：重复绑定不产生重复行（唯一键幂等，104 条 multica 绑定靠这个保证不翻倍）。"""
        client = self.client("alice")
        agent_id, tool_id = self._agent(), self._tool()
        for _ in range(3):
            self.assertEqual(client.post(f"/api/agents/{agent_id}/tools", json={"tool_id": tool_id}).status_code, 200)
        db = self.Session()
        try:
            self.assertEqual(db.query(AgentTool).filter(AgentTool.agent_id == agent_id).count(), 1)
        finally:
            db.close()

    def test_skill_binding_can_be_paused_without_removal(self):
        client = self.client("alice")
        agent_id, tool_id = self._agent(), self._tool("switchable-skill")
        self.assertEqual(client.post(f"/api/agents/{agent_id}/tools", json={
            "tool_id": tool_id,
        }).status_code, 200)

        paused = client.put(f"/api/agents/{agent_id}/tools/{tool_id}/enabled",
                            json={"enabled": False})
        self.assertEqual(paused.status_code, 200, paused.text)
        listed = client.get(f"/api/agents/{agent_id}/tools").json()["tools"]
        self.assertEqual(len(listed), 1)
        self.assertFalse(listed[0]["enabled"])

        from services.agent_execution_context import skill_context
        self.assertNotIn("# 正文", skill_context(self.db, agent_id, "alice"))

        resumed = client.put(f"/api/agents/{agent_id}/tools/{tool_id}/enabled",
                             json={"enabled": True})
        self.assertEqual(resumed.status_code, 200, resumed.text)
        self.assertIn("# 正文", skill_context(self.db, agent_id, "alice"))

        forbidden = self.client("bob").put(
            f"/api/agents/{agent_id}/tools/{tool_id}/enabled", json={"enabled": False},
        )
        self.assertEqual(forbidden.status_code, 404)

    def test_mcp_binding_can_be_paused_without_removal(self):
        client = self.client("alice")
        agent_id, tool_id = self._agent(), self._tool("switchable-mcp", "mcp")
        self.assertEqual(client.post(f"/api/agents/{agent_id}/tools", json={
            "tool_id": tool_id,
        }).status_code, 200)

        paused = client.put(f"/api/agents/{agent_id}/tools/{tool_id}/enabled",
                            json={"enabled": False})
        self.assertEqual(paused.status_code, 200, paused.text)
        listed = client.get(f"/api/agents/{agent_id}/tools").json()["tools"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["type"], "mcp")
        self.assertFalse(listed[0]["enabled"])

        from services.agent_execution_context import mounted_tools
        self.assertEqual(mounted_tools(self.db, agent_id, "alice", ("mcp",)), [])

        resumed = client.put(f"/api/agents/{agent_id}/tools/{tool_id}/enabled",
                             json={"enabled": True})
        self.assertEqual(resumed.status_code, 200, resumed.text)
        mounts = mounted_tools(self.db, agent_id, "alice", ("mcp",))
        self.assertEqual([tool.id for tool in mounts], [tool_id])

    def test_bind_validation(self):
        """AT-03：tool_id 缺失 → 400；工具不存在 → 404。"""
        client = self.client("alice")
        agent_id = self._agent()
        self.assertEqual(client.post(f"/api/agents/{agent_id}/tools", json={}).status_code, 400)
        self.assertEqual(client.post(f"/api/agents/{agent_id}/tools", json={"tool_id": 9999}).status_code, 404)

    def test_other_user_cannot_bind(self):
        """AT-04：别人的 Agent → 404（越权与不存在同码）。"""
        alice_agent = self._agent()
        bob = self.client("bob")
        self.assertEqual(bob.get(f"/api/agents/{alice_agent}/tools").status_code, 404)
        alice_tool = self._tool()
        self.assertEqual(bob.post(f"/api/agents/{alice_agent}/tools", json={"tool_id": alice_tool}).status_code, 404)

    def test_catalog_lists_only_currently_readable_active_tools_and_redacts_configuration(self):
        """AT-05：目录可发现本人/公开/团队工具，但不泄露配置或私有条目。"""
        public_id = self._tool("public-skill")
        public_tool = self.db.get(Tool, public_id)
        public_tool.visibility = "public"
        public_tool.permissions = ["private-permission"]
        public_tool.config_json = {"api_key": "catalog-secret"}
        public_tool.mcp_host_config = {"token": "catalog-secret"}
        public_tool.content_md = "catalog-secret"
        public_tool.files_json = [{"path": "SKILL.md", "content": "catalog-secret"}]

        private_id = self._tool("private-skill")
        team = team_service.create_team(
            self.db, {"id": "alice", "role": "member"},
            "alice-tool-team", "Alice tool team",
        )
        team_tool = Tool(owner_id="alice", type="skill", name="team-skill",
                         description="team description", owner_kind="team",
                         team_id=team.id, visibility="private")
        disabled_tool = Tool(owner_id="alice", type="skill", name="disabled-public-skill",
                             description="disabled", visibility="public", status="disabled")
        self.db.add_all([team_tool, disabled_tool,
                         TeamMember(team_id=team.id, user_id="bob", role="member")])
        self.db.commit()
        self.db.refresh(team_tool)

        bob = self.client("bob")
        catalog = bob.get("/api/tools/catalog?type=skill")
        self.assertEqual(catalog.status_code, 200, catalog.text)
        rows = catalog.json()["tools"]
        self.assertEqual({row["id"] for row in rows}, {public_id, team_tool.id})
        self.assertNotIn(private_id, {row["id"] for row in rows})
        self.assertTrue(all(set(row) == {"id", "name", "type", "description"} for row in rows))
        self.assertNotIn("catalog-secret", catalog.text)
        self.assertNotIn("private-permission", catalog.text)

        # The existing management list remains owner/admin scoped.
        legacy_list = bob.get("/api/tools?type=skill")
        self.assertEqual(legacy_list.status_code, 200, legacy_list.text)
        self.assertNotIn(public_id, {row["id"] for row in legacy_list.json()["tools"]})

    def test_owned_agent_can_bind_accessible_public_and_team_tools_but_not_private_foreign_tools(self):
        """AT-06：目标 Agent 始终 owner-scoped；来源工具按调用者当前 ACL 判定。"""
        bob = self.client("bob")
        created = bob.post("/api/agents", json={"name": "Bob's Agent", "runtime": "hermes"})
        self.assertEqual(created.status_code, 200, created.text)
        agent_id = created.json()["id"]

        public_id = self._tool("shared-public-skill")
        public_tool = self.db.get(Tool, public_id)
        public_tool.visibility = "public"
        disabled_id = self._tool("disabled-public-skill")
        disabled_tool = self.db.get(Tool, disabled_id)
        disabled_tool.visibility = "public"
        disabled_tool.status = "disabled"
        private_id = self._tool("shared-private-skill")

        team = team_service.create_team(
            self.db, {"id": "alice", "role": "member"},
            "alice-binding-team", "Alice binding team",
        )
        team_tool = Tool(owner_id="alice", type="skill", name="shared-team-skill",
                         description="", owner_kind="team", team_id=team.id,
                         visibility="private")
        self.db.add_all([team_tool, TeamMember(team_id=team.id, user_id="bob", role="member")])
        self.db.commit()
        self.db.refresh(team_tool)

        for tool_id in (public_id, team_tool.id):
            bound = bob.post(f"/api/agents/{agent_id}/tools", json={"tool_id": tool_id})
            self.assertEqual(bound.status_code, 200, bound.text)
        denied = bob.post(f"/api/agents/{agent_id}/tools", json={"tool_id": private_id})
        self.assertEqual(denied.status_code, 404, denied.text)
        denied_disabled = bob.post(
            f"/api/agents/{agent_id}/tools", json={"tool_id": disabled_id},
        )
        self.assertEqual(denied_disabled.status_code, 404, denied_disabled.text)

        public_tool.visibility = "private"
        self.db.commit()
        revoked = bob.post(f"/api/agents/{agent_id}/tools", json={"tool_id": public_id})
        self.assertEqual(revoked.status_code, 404, revoked.text)
        listed = bob.get(f"/api/agents/{agent_id}/tools")
        self.assertEqual(listed.status_code, 200, listed.text)
        by_id = {row["id"]: row for row in listed.json()["tools"]}
        self.assertFalse(by_id[public_id]["available"])
        self.assertEqual(by_id[team_tool.id]["name"], "shared-team-skill")

        alice_agent = self._agent("Alice's Agent")
        self.assertEqual(
            bob.post(f"/api/agents/{alice_agent}/tools", json={"tool_id": team_tool.id}).status_code,
            404,
        )

    def test_revoked_legacy_cross_owner_mount_is_redacted_and_can_be_unbound(self):
        """Legacy public Tool mounts remain detachable but reveal no source data after revoke."""
        bob = self.client("bob")
        agent_response = bob.post("/api/agents", json={"name": "Bob's Agent", "runtime": "hermes"})
        self.assertEqual(agent_response.status_code, 200, agent_response.text)
        agent_id = agent_response.json()["id"]

        tool = Tool(owner_id="alice", type="mcp", name="private-host-secret",
                    description="private-description-secret",
                    mcp_host_config={"url": "https://secret.example.invalid", "token": "host-token-secret"},
                    visibility="public")
        self.db.add(tool)
        self.db.commit()
        self.db.refresh(tool)
        # Simulate a legacy binding made while this cross-owner source was public.
        self.db.add(AgentTool(agent_id=agent_id, tool_id=tool.id))
        self.db.commit()

        public_mount = bob.get(f"/api/agents/{agent_id}/tools")
        self.assertEqual(public_mount.status_code, 200, public_mount.text)
        self.assertEqual(public_mount.json()["tools"][0]["name"], "private-host-secret")
        self.assertTrue(public_mount.json()["tools"][0]["available"])
        from services.agent_execution_context import mounted_tools
        self.assertEqual([row.id for row in mounted_tools(self.db, agent_id, "bob", ("mcp",))], [tool.id])

        tool.visibility = "private"
        self.db.commit()
        revoked_mount = bob.get(f"/api/agents/{agent_id}/tools")
        self.assertEqual(revoked_mount.status_code, 200, revoked_mount.text)
        rows = revoked_mount.json()["tools"]
        self.assertEqual(len(rows), 1, "revoked mount should remain visible so its owner can detach it")
        self.assertNotIn("private-host-secret", str(rows[0]), "revoked source name must be redacted")
        self.assertEqual(rows[0]["id"], tool.id)
        self.assertFalse(rows[0]["available"])
        self.assertEqual(rows[0]["name"], "不可用的工具")
        for field in ("description", "mcp_host_config", "content_md", "config_json", "permissions"):
            self.assertNotIn(field, rows[0])
        serialized = str(rows[0])
        for secret in ("private-host-secret", "private-description-secret",
                       "secret.example.invalid", "host-token-secret"):
            self.assertNotIn(secret, serialized)

        self.assertEqual(mounted_tools(self.db, agent_id, "bob", ("mcp",)), [])

        unbound = bob.delete(f"/api/agents/{agent_id}/tools/{tool.id}")
        self.assertEqual(unbound.status_code, 200, unbound.text)
        self.assertEqual(bob.get(f"/api/agents/{agent_id}/tools").json()["tools"], [])

    def test_unbind_unknown_returns_404(self):
        """AT-05：解绑未绑定的关系 → 404（不静默成功）。"""
        client = self.client("alice")
        agent_id, tool_id = self._agent(), self._tool()
        self.assertEqual(client.delete(f"/api/agents/{agent_id}/tools/{tool_id}").status_code, 404)


class TestAgentExtraFields(AuthHarness, unittest.TestCase):
    def test_agent_api_enforces_model_catalog_choices_on_create_and_update(self):
        import json
        from models.runtime_model_discovery import RuntimeModelCatalog
        from models.runtime_registry import RuntimeRegistry
        from time_utils import utcnow

        client = self.client("alice")
        created = client.post("/api/runtimes/executors", json={"name": "Codex options host"})
        self.assertEqual(created.status_code, 201, created.text)
        headers = {"X-Executor-ID": created.json()["executor"]["id"],
                   "X-Executor-Token": created.json()["token"]}
        reported = client.post("/api/executor/report", headers=headers, json={"runtimes": [{
            "cli": "codex", "protocol_family": "exec", "capabilities": ["task_execute_v1"],
            "models": ["gpt-live"],
        }]})
        self.assertEqual(reported.status_code, 200, reported.text)
        runtime = self.db.query(RuntimeRegistry).filter_by(cli="codex", owner_id="alice").one()
        self.db.add(RuntimeModelCatalog(runtime_id=runtime.id, models_json=json.dumps([{
            "id": "gpt-live", "label": "Live", "thinking": {
                "supported": ["low", "high"], "default": "low"},
            "service_tiers": ["priority"],
        }]), unavailable_models_json="[]", supported=True, stored_at=utcnow()))
        self.db.commit()
        valid = client.post("/api/agents", json={
            "name": "Catalog validated", "runtime": "codex", "runtime_registry_id": runtime.id,
            "model_name": "gpt-live", "thinking_level": "high", "service_tier": "priority",
        })
        self.assertEqual(valid.status_code, 200, valid.text)
        agent_id = valid.json()["id"]
        invalid_model = client.put(f"/api/agents/{agent_id}", json={"model_name": "gpt-other"})
        self.assertEqual(invalid_model.status_code, 400, invalid_model.text)
        invalid_effort = client.put(f"/api/agents/{agent_id}", json={"thinking_level": "ultra"})
        self.assertEqual(invalid_effort.status_code, 400, invalid_effort.text)
        invalid_tier = client.put(f"/api/agents/{agent_id}", json={"service_tier": "standard"})
        self.assertEqual(invalid_tier.status_code, 400, invalid_tier.text)
        unrelated = client.put(f"/api/agents/{agent_id}", json={"description": "unrelated"})
        self.assertEqual(unrelated.status_code, 200, unrelated.text)
        self.assertEqual(unrelated.json()["thinking_level"], "high")

    def test_model_option_validation_uses_fresh_model_specific_catalog(self):
        import datetime
        import json
        from types import SimpleNamespace
        from fastapi import HTTPException
        from routes.agents_api import _validate_model_options
        from models.runtime_registry import RuntimeRegistry
        from models.runtime_model_discovery import RuntimeModelCatalog
        from time_utils import utcnow

        runtime = RuntimeRegistry(owner_id="alice", cli="codex", protocol_family="exec",
                                  machine_id="test-model-runtime", last_seen=utcnow())
        self.db = self.Session()
        self.db.add(runtime)
        self.db.flush()
        catalog = RuntimeModelCatalog(runtime_id=runtime.id, models_json=json.dumps([
            {"id": "gpt-live", "label": "Live", "thinking": {
                "supported": ["low", "high"], "default": "low"},
             "service_tiers": ["priority"]},
        ]), unavailable_models_json="[]", supported=True, stored_at=utcnow())
        self.db.add(catalog)
        self.db.commit()
        try:
            _validate_model_options(self.db, "codex", runtime.id, "gpt-live", "high", "priority")
            with self.assertRaises(HTTPException) as wrong_model:
                _validate_model_options(self.db, "codex", runtime.id, "gpt-other", "high", "")
            self.assertEqual(wrong_model.exception.status_code, 400)
            with self.assertRaises(HTTPException) as wrong_effort:
                _validate_model_options(self.db, "codex", runtime.id, "gpt-live", "ultra", "")
            self.assertEqual(wrong_effort.exception.status_code, 400)
            with self.assertRaises(HTTPException) as wrong_tier:
                _validate_model_options(self.db, "codex", runtime.id, "gpt-live", "", "standard")
            self.assertEqual(wrong_tier.exception.status_code, 400)
            with self.assertRaises(HTTPException) as no_runtime:
                _validate_model_options(self.db, "codex", None, "gpt-live", "high", "")
            self.assertEqual(no_runtime.exception.status_code, 409)
            with self.assertRaises(HTTPException) as wrong_runtime:
                _validate_model_options(self.db, "hermes", runtime.id, "gpt-live", "", "priority")
            self.assertEqual(wrong_runtime.exception.status_code, 400)
            catalog.stored_at = utcnow() - datetime.timedelta(days=2)
            self.db.commit()
            with self.assertRaises(HTTPException) as expired:
                _validate_model_options(self.db, "codex", runtime.id, "gpt-live", "high", "")
            self.assertEqual(expired.exception.status_code, 409)
        finally:
            self.db.close()

    def test_extra_fields_roundtrip(self):
        """AT-06：展示与环境字段能落库、能读出、能更新。"""
        client = self.client("alice")
        created = client.post("/api/agents", json={
            "name": "带头像的 Agent", "runtime": "hermes",
            "avatar_url": "emoji:🧠", "custom_env": {"K": "V"},
        })
        self.assertEqual(created.status_code, 200, created.text)
        body = created.json()
        self.assertEqual(body["avatar_url"], "emoji:🧠")
        self.assertEqual(body["custom_env"], {"K": "V"})
        r = client.put(f"/api/agents/{body['id']}", json={"avatar_url": "emoji:🚀"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["avatar_url"], "emoji:🚀")
        self.assertEqual(r.json()["custom_env"], {"K": "V"})   # 未传的字段不被清空


class TestSquadMemberRole(unittest.TestCase):
    """AT-07：兼容小队入口共享团队 Agent roster 与角色。"""

    def setUp(self):
        from sqlalchemy.orm import sessionmaker
        from tests._mysql_harness import reset_mysql_test_engine

        self.engine = reset_mysql_test_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.leader = Agent(owner_id="alice", name="队长", runtime="hermes", model_provider="cli",
                            model_name="", model_config_json={}, api_key_encrypted="", status="standby")
        self.db.add(self.leader)
        self.db.commit()
        self.db.refresh(self.leader)
        self.reviewer = Agent(owner_id="alice", name="评审", runtime="hermes", model_provider="cli",
                              model_name="", model_config_json={}, api_key_encrypted="", status="standby")
        self.db.add(self.reviewer)
        self.db.commit()
        self.db.refresh(self.reviewer)

    def tearDown(self):
        self.db.close()

    def test_role_persisted_and_serialised(self):
        squad = team_service.create_squad(self.db, "s1", "数据小队", self.leader.id, created_by="alice")
        row = team_service.add_squad_member(self.db, squad, "agent", str(self.reviewer.id), role="expert-reviewer")
        self.assertEqual(row.role, "expert-reviewer")
        self.assertEqual(row.to_dict()["role"], "expert-reviewer")

    def test_role_defaults_to_member_and_leader_is_already_in_roster(self):
        squad = team_service.create_squad(self.db, "s2", "另一队", self.leader.id, created_by="alice")
        row = team_service.add_squad_member(self.db, squad, "agent", str(self.reviewer.id))
        self.assertEqual(row.role, "member")
        self.assertEqual(row.to_dict()["role"], "member")
        roster = team_service.list_agent_members(self.db, squad)
        self.assertEqual({entry["agent_id"]: entry["role"] for entry in roster},
                         {self.leader.id: "leader", self.reviewer.id: "member"})


class TestToolConfigJson(AuthHarness, unittest.TestCase):
    def test_config_json_roundtrip(self):
        """AT-08：工具 config_json 能落库、能改、默认空对象。"""
        client = self.client("alice")
        created = client.post("/api/tools", json={"name": "带配置的技能", "type": "skill"}).json()
        self.assertEqual(created["config_json"], {})
        r = client.put(f"/api/tools/{created['id']}", json={"config_json": {"entry": ["a.md"]}})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["config_json"], {"entry": ["a.md"]})


class TestMigrations022To024(unittest.TestCase):
    def test_idempotent_on_mysql(self):
        """AT-09：022/023/024 在 MySQL 上幂等（二次执行不抛、不重复加）。"""
        from tests._mysql_harness import disposable_mysql_database
        from tests.test_migrations import MySQLConnection
        from migrations import (m022_tool_config_and_squad_role, m023_agent_extra_fields,
                                m024_agent_tools, _columns, _table_exists)

        with disposable_mysql_database() as engine:
            raw = MySQLConnection(engine.raw_connection())
            raw.execute("CREATE TABLE tools (id INT PRIMARY KEY)")
            raw.execute("CREATE TABLE squad_members (id INT PRIMARY KEY)")
            raw.execute("CREATE TABLE agents (id INT PRIMARY KEY)")
            for fn in (m022_tool_config_and_squad_role, m023_agent_extra_fields, m024_agent_tools):
                fn(raw, "mysql")
                fn(raw, "mysql")   # 幂等
            self.assertIn("config_json", _columns(raw, "mysql", "tools"))
            self.assertIn("role", _columns(raw, "mysql", "squad_members"))
            agent_cols = _columns(raw, "mysql", "agents")
            for col in ("avatar_url", "custom_env", "custom_args", "mcp_config",
                        "thinking_level", "service_tier", "composio_toolkit_allowlist"):
                self.assertEqual(agent_cols.count(col), 1, col)
            self.assertTrue(_table_exists(raw, "mysql", "agent_tools"))
            raw.close()


if __name__ == "__main__":
    unittest.main()
