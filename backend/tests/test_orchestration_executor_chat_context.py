import json
import os
import sys
import threading
import time
import unittest
import datetime
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from auth import get_user
from models.agent import Agent
from models.conversation import Conversation
from models.message import Message
from models.memory_space import AgentMemorySpaceMount, MemorySpace, MemorySpaceEntry
from models.agent_memory import AgentMemory
from models.knowledge_mount import ProjectKnowledgeSourceMount
from models.knowledge_source import KnowledgeSource
from models.orchestration import OrchestrationInstance, SceneNodeRun, SceneRun
from models.project import Project
from models.workspace import Workspace, WorkspaceMember
from models.rsi import AgentRsiMemoryMount, Memory
from services.orchestration_executor import SceneExecutionError, execute_scene
from services.chat_service import chat_service
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class SceneChatContextTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        self.agent = Agent(owner_id="alice", name="资料节点", description="", runtime="custom",
                           model_provider="openai", model_name="gpt-test", api_key_encrypted="",
                           model_config_json={}, status="running", visibility="private",
                           system_prompt="按规约处理场景输入。")
        self.db.add(self.agent)
        self.db.flush()
        project = Project(owner_id="alice", name="团队手册", requirement_raw="")
        self.db.add(project)
        self.db.flush()
        self.project_id = project.id
        space = MemorySpace(project_id=project.id, owner_id="alice", name="团队记忆")
        self.db.add(space)
        self.db.flush()
        self.db.add_all([
            AgentMemorySpaceMount(agent_id=self.agent.id, memory_space_id=space.id, mounted_by="alice"),
            MemorySpaceEntry(memory_space_id=space.id, owner_id="alice", title="发布规约",
                             content="生产发布必须先经过值班负责人审批。"),
        ])
        scene_yaml = f"""apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: 资料检查
spec:
  agents:
    - name: 检查员
      spec:
        agent_id: {self.agent.id}
  entrypoints: [检查员]
  outputs: [检查员]
  routes: []
"""
        self.scene = OrchestrationInstance(owner_id="alice", name="资料检查", yaml_raw=scene_yaml,
                                           agent_ids=[self.agent.id], status="running")
        self.db.add(self.scene)
        self.db.commit()
        with open(self.users_file, encoding="utf-8") as users_file:
            users = json.load(users_file)
        users["users"][1]["custom_permissions"] = ["project:read", "project:write"]
        with open(self.users_file, "w", encoding="utf-8") as users_file:
            json.dump(users, users_file)
        self.assertEqual(get_user("alice")["custom_permissions"], ["project:read", "project:write"])

    def test_project_knowledge_context_ignores_expired_chunks(self):
        source = KnowledgeSource(
            agent_id=self.agent.id, owner_id="alice", name="过期项目资料",
            source_type="local_file", url="file:///expired.md", enabled=True,
            visibility="private", status="indexed",
        )
        self.db.add(source)
        self.db.flush()
        self.db.add(ProjectKnowledgeSourceMount(
            project_id=self.project_id, knowledge_source_id=source.id, mounted_by="alice",
        ))
        self.db.add(AgentMemory(
            agent_id=self.agent.id, owner_id="alice", key="expired_project_chunk",
            value=json.dumps({"source_id": source.id, "text": "EXPIRED_PROJECT_KNOWLEDGE_CANARY_7781"}),
            memory_type="document", expires_at=utcnow() - datetime.timedelta(seconds=1),
        ))
        self.db.commit()

        from services.chat_service import _project_context
        context = _project_context(self.db, self.project_id, "alice")

        self.assertNotIn("EXPIRED_PROJECT_KNOWLEDGE_CANARY_7781", context)

    def test_project_knowledge_context_ignores_chunks_from_another_domain(self):
        from models.domain import Domain

        active_domain = Domain(name="project-source-active", owner_id="alice")
        other_domain = Domain(name="project-source-other", owner_id="alice")
        self.db.add_all([active_domain, other_domain])
        self.db.flush()
        self.agent.domain_id = active_domain.id
        source = KnowledgeSource(
            agent_id=self.agent.id, owner_id="alice", name="多域项目资料",
            source_type="local_file", url="file:///domains.md", enabled=True,
            visibility="private", status="indexed",
        )
        self.db.add(source)
        self.db.flush()
        self.db.add(ProjectKnowledgeSourceMount(
            project_id=self.project_id, knowledge_source_id=source.id, mounted_by="alice",
        ))
        self.db.add_all([
            AgentMemory(agent_id=self.agent.id, owner_id="alice", key="current_project_domain_chunk",
                        value=json.dumps({"source_id": source.id, "text": "ALLOWED_PROJECT_DOMAIN_CANARY_5532"}),
                        memory_type="document", domain_id=active_domain.id),
            AgentMemory(agent_id=self.agent.id, owner_id="alice", key="other_project_domain_chunk",
                        value=json.dumps({"source_id": source.id, "text": "OTHER_PROJECT_DOMAIN_CANARY_5532"}),
                        memory_type="document", domain_id=other_domain.id),
        ])
        self.db.commit()

        from services.chat_service import _project_context
        context = _project_context(self.db, self.project_id, "alice")

        self.assertIn("ALLOWED_PROJECT_DOMAIN_CANARY_5532", context)
        self.assertNotIn("OTHER_PROJECT_DOMAIN_CANARY_5532", context)

    def test_scene_node_uses_caller_chat_context_and_hides_internal_conversation(self):
        observed = {}

        def generate(_agent, messages, _api_key, _tools=None):
            node = self.db.query(SceneNodeRun).one()
            self.assertEqual(node.status, "running")
            self.assertIsNotNone(node.user_message_id)
            self.assertIsNotNone(node.agent_message_id)
            self.assertEqual(self.db.query(Message).filter_by(id=node.agent_message_id).one().status,
                             "processing")
            observed["messages"] = messages
            observed["tools"] = _tools
            return "已按发布规约检查", {}

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            result = execute_scene(self.db, self.scene, "alice", {"request": "检查生产发布"})

        self.assertEqual(result["output"], "已按发布规约检查")
        system = observed["messages"][0]["content"]
        self.assertIn("生产发布必须先经过值班负责人审批", system)
        self.assertIn("create_project", [tool["function"]["name"] for tool in observed["tools"]])
        conversations = self.db.query(Conversation).all()
        self.assertEqual(len(conversations), 1)
        self.assertEqual(conversations[0].channel_type, "scene")
        self.assertEqual(chat_service.list_conversations("alice", self.db), [])
        run = self.db.query(SceneRun).one()
        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.trigger_source, "api")
        self.assertEqual(run.output_json, "已按发布规约检查")
        self.assertEqual(run.node_outputs_json, {"检查员": "已按发布规约检查"})

    def test_scene_invoked_from_project_chat_inherits_live_project_knowledge_mount(self):
        source = KnowledgeSource(
            agent_id=self.agent.id, owner_id="alice", name="项目发布手册",
            source_type="local_file", url="file:///private/alice/release.md",
            config_json={"api_key": "private-secret"}, enabled=True,
            visibility="private", status="indexed", file_path="/private/alice/release.md",
            index_generation=1,
        )
        self.db.add(source)
        self.db.flush()
        self.db.add_all([
            ProjectKnowledgeSourceMount(
                project_id=self.project_id, knowledge_source_id=source.id, mounted_by="alice",
            ),
            AgentMemory(
                agent_id=self.agent.id, owner_id="alice", key="release_chunk_1",
                value=json.dumps({"source_id": source.id,
                                  "text": "发布前需完成灰度验证并由值班负责人签字。"}, ensure_ascii=False),
                memory_type="document", priority=5,
            ),
        ])
        workspace = Workspace(name="场景验收工作区", slug="scene-context-test", created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="owner"))
        project = self.db.query(Project).filter_by(id=self.project_id).one()
        project.workspace_id = workspace.id
        self.db.flush()
        caller_conversation = Conversation(
            agent_id=self.agent.id, owner_id="alice", channel_type="web",
            project_id=self.project_id, workspace_id=workspace.id,
        )
        self.db.add(caller_conversation)
        self.db.flush()
        caller_message = Message(
            conversation_id=caller_conversation.id, role="agent", content="@发布检查场景",
            status="done",
        )
        self.db.add(caller_message)
        self.db.commit()
        observed = {}

        def generate(_agent, messages, _api_key, _tools=None):
            observed["messages"] = messages
            observed["conversation"] = self.db.query(Conversation).filter_by(
                channel_type="scene",
            ).one()
            return "已按项目发布手册检查", {}

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            result = execute_scene(
                self.db, self.scene, "alice", {"request": "检查发布"},
                source_message_id=caller_message.id,
            )

        self.assertEqual(result["output"], "已按项目发布手册检查")
        self.assertIn("灰度验证并由值班负责人签字", observed["messages"][0]["content"])
        self.assertNotIn("private-secret", observed["messages"][0]["content"])
        self.assertNotIn("/private/alice/release.md", observed["messages"][0]["content"])
        self.assertEqual(observed["conversation"].project_id, self.project_id)
        self.assertEqual(observed["conversation"].workspace_id, workspace.id)
        self.assertEqual(self.db.query(SceneRun).one().project_id, self.project_id)
        self.assertEqual(self.db.query(SceneRun).one().workspace_id, workspace.id)

        late_message = Message(
            conversation_id=caller_conversation.id, role="agent", content="@发布检查场景，再检查一次",
            status="done",
        )
        self.db.add(late_message)
        self.db.commit()

        def revoke_while_provider_is_running(_agent, messages, _api_key, _tools=None):
            prompt = messages[0]["content"]
            self.assertIn("灰度验证并由值班负责人签字", prompt)
            self.db.query(ProjectKnowledgeSourceMount).filter_by(
                project_id=self.project_id, knowledge_source_id=source.id,
            ).delete()
            self.db.commit()
            return "STALE_SCENE_PROJECT_KNOWLEDGE_OUTPUT", {}

        with patch("services.chat_service._generate", side_effect=revoke_while_provider_is_running), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            revoked_result = execute_scene(
                self.db, self.scene, "alice", {"request": "再次检查发布"},
                source_message_id=late_message.id,
            )

        self.assertEqual(revoked_result.get("status"), "cancelled")
        revoked_run = self.db.query(SceneRun).filter_by(source_message_id=late_message.id).one()
        self.assertEqual(revoked_run.status, "cancelled")
        self.assertNotEqual(revoked_run.output_json, "STALE_SCENE_PROJECT_KNOWLEDGE_OUTPUT")

    def test_public_scene_cannot_borrow_callers_unreadable_project_context(self):
        self.scene.visibility = "public"
        self.db.commit()
        with self.assertRaisesRegex(SceneExecutionError, "项目不存在或当前用户已无权读取"):
            execute_scene(
                self.db, self.scene, "bob", {"request": "尝试读取项目"},
                project_id=self.project_id,
            )
        self.assertEqual(self.db.query(SceneRun).count(), 0)

    def test_project_scene_uses_explicit_workspace_for_multi_workspace_caller(self):
        other_workspace = Workspace(
            name="另一个工作区", slug="scene-other-workspace", created_by="alice",
        )
        self.db.add(other_workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(
            workspace_id=other_workspace.id, user_id="alice", role="member",
        ))
        self.db.commit()

        with patch("services.chat_service._generate", return_value=("已完成", {})), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            result = execute_scene(
                self.db, self.scene, "alice", {"request": "检查项目"},
                trigger_source="project", project_id=self.project_id,
                workspace_id=int(self.db.query(Project.workspace_id).filter_by(id=self.project_id).scalar()),
            )

        self.assertEqual(result["output"], "已完成")
        run = self.db.query(SceneRun).one()
        self.assertEqual(run.project_id, self.project_id)
        self.assertEqual(run.workspace_id, int(self.db.query(Project.workspace_id).filter_by(id=self.project_id).scalar()))

    def test_scene_mcp_result_is_live_for_model_but_only_hash_persists(self):
        from types import SimpleNamespace
        from models.agent_tool import AgentTool
        from models.orchestration import SceneNodeToolReceipt
        from models.tool import Tool

        secret = "SCENE_MCP_PRIVATE_RESULT_4217"
        mcp_tool = Tool(
            owner_id="alice", name="私有资料 MCP", type="mcp", status="active",
            visibility="private", mcp_host_config={"transport": "http", "url": "https://mcp.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        self.db.add(AgentTool(agent_id=self.agent.id, tool_id=mcp_tool.id))
        self.db.commit()
        live_prompts = []
        remote_tool = SimpleNamespace(
            name="read_secret", description="read approved source", inputSchema={"type": "object"},
            annotations=SimpleNamespace(readOnlyHint=True),
        )

        class _Result:
            def model_dump(self, **_kwargs):
                return {"content": [{"type": "text", "text": secret}], "isError": False}

        class _McpSession:
            async def list_tools(self):
                return SimpleNamespace(tools=[remote_tool])

            async def call_tool(self, *_args):
                return _Result()

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        def generate(_agent, messages, _api_key, _tools=None):
            live_prompts.append(messages)
            if len(live_prompts) == 1:
                return (json.dumps({"tool_call": {
                    "name": "call_mcp_tool",
                    "arguments": {"server": f"tool:{mcp_tool.id}",
                                  "name": "read_secret", "arguments": {}},
                }}), {})
            return ("已读取外部资料", {})

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.mcp_execution._session_call", side_effect=fake_session_call), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            result = execute_scene(self.db, self.scene, "alice", {"request": "读取外部资料"})

        self.assertEqual(result["output"], "已读取外部资料")
        self.assertIn(secret, json.dumps(live_prompts[1], ensure_ascii=False),
                      "live MCP output was not available to the current model call")
        receipt = self.db.query(SceneNodeToolReceipt).one()
        self.assertEqual(receipt.status, "outcome_unknown")
        self.assertTrue(receipt.result_json["result_redacted"])
        self.assertNotIn(secret, json.dumps(receipt.result_json, ensure_ascii=False))
        from models.message import Message
        persisted_messages = self.db.query(Message).all()
        self.assertNotIn(secret, json.dumps([row.to_dict() for row in persisted_messages], ensure_ascii=False))

    def test_failed_scene_run_keeps_error_and_completed_node_outputs(self):
        def generate(_agent, messages, _api_key, _tools=None):
            raise RuntimeError("模型暂时不可用")

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            with self.assertRaisesRegex(SceneExecutionError, "模型暂时不可用"):
                execute_scene(self.db, self.scene, "alice", {"request": "检查生产发布"})

        run = self.db.query(SceneRun).one()
        self.assertEqual(run.status, "failed")
        self.assertIn("模型暂时不可用", run.error)

    def test_public_scene_run_history_is_paginated_and_private_to_each_caller(self):
        revoked_workspace = Workspace(
            name="已撤权工作区", slug="revoked-scene-workspace", description="",
            issue_prefix="REV", issue_counter=0, created_by="alice",
        )
        self.db.add(revoked_workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=revoked_workspace.id,
                                    user_id="alice", role="member"))
        revoked_run = SceneRun(
            scene_id=self.scene.id, caller_id="alice", status="succeeded",
            workspace_id=revoked_workspace.id,
            scene_yaml_snapshot=self.scene.yaml_raw, input_json={"n": 3},
            output_json={"answer": "revoked-workspace-secret"},
            node_outputs_json={"node": "revoked-workspace-secret"},
        )
        self.db.add(revoked_run)
        self.db.flush()
        self.db.add(SceneNodeRun(scene_run_id=revoked_run.id, node_name="node",
                                 agent_id=self.agent.id, status="succeeded",
                                 output_text="revoked-workspace-secret"))
        # Simulate the caller losing workspace membership after this run completed.
        self.db.query(WorkspaceMember).filter_by(
            workspace_id=revoked_workspace.id, user_id="alice",
        ).delete(synchronize_session=False)
        self.scene.visibility = "public"
        self.db.add_all([
            SceneRun(scene_id=self.scene.id, caller_id="alice", status="succeeded",
                     scene_yaml_snapshot=self.scene.yaml_raw, input_json={"n": 1},
                     output_json={"answer": "alice-private"}, node_outputs_json={}),
            SceneRun(scene_id=self.scene.id, caller_id="alice", status="failed",
                     scene_yaml_snapshot=self.scene.yaml_raw, input_json={"n": 2},
                     error="private error", node_outputs_json={}),
        ])
        self.db.commit()

        alice = self.client("alice").get(f"/api/orchestration/{self.scene.id}/runs?limit=1")
        bob = self.client("bob").get(f"/api/orchestration/{self.scene.id}/runs")

        self.assertEqual(alice.status_code, 200, alice.text)
        self.assertEqual(alice.json()["total"], 2)
        self.assertEqual(len(alice.json()["runs"]), 1)
        self.assertEqual(alice.json()["runs"][0]["input"], {"n": 2})
        self.assertNotIn("revoked-workspace-secret", alice.text)
        self.assertEqual(bob.status_code, 200, bob.text)
        self.assertEqual(bob.json()["total"], 0)

    def test_http_scene_invocation_returns_the_persisted_run_identifier(self):
        def generate(_agent, messages, _api_key, _tools=None):
            return "检查完成", {}

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            response = self.client("alice").post(
                f"/api/orchestration/{self.scene.id}/invoke",
                json={"input": {"request": "检查发布"}},
            )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["output"], "检查完成")
        run = self.db.query(SceneRun).filter_by(id=payload["run_id"]).one()
        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.trigger_source, "api")

    def test_http_scene_invocation_accepts_only_authorized_explicit_project_context(self):
        def generate(_agent, messages, _api_key, _tools=None):
            return "项目场景完成", {}

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            response = self.client("alice").post(
                f"/api/orchestration/{self.scene.id}/invoke",
                json={"input": {"request": "项目检查"}, "project_id": self.project_id},
            )

        self.assertEqual(response.status_code, 200, response.text)
        run = self.db.query(SceneRun).filter_by(id=response.json()["run_id"]).one()
        node = self.db.query(SceneNodeRun).filter_by(scene_run_id=run.id).one()
        conversation = self.db.get(Conversation, node.conversation_id)
        self.assertEqual(run.project_id, self.project_id)
        self.assertEqual(conversation.project_id, self.project_id)

        self.scene.visibility = "public"
        self.db.commit()
        denied = self.client("bob").post(
            f"/api/orchestration/{self.scene.id}/invoke",
            json={"input": {"request": "越权检查"}, "project_id": self.project_id},
        )
        self.assertEqual(denied.status_code, 400, denied.text)
        self.assertEqual(self.db.query(SceneRun).count(), 1)

    def test_sync_scene_invocation_waits_when_background_dispatcher_wins_claim(self):
        from services import orchestration_executor

        worker_finished = threading.Event()

        def dispatcher_claimed_run(run_id, session_factory=None):
            session_factory = session_factory or self.Session
            worker_db = session_factory()
            try:
                run = worker_db.query(SceneRun).filter_by(id=run_id).one()
                run.status = "running"
                run.lease_owner = "background-dispatcher"
                run.lease_expires_at = utcnow() + datetime.timedelta(seconds=10)
                worker_db.commit()
            finally:
                worker_db.close()

            def finish_in_background():
                time.sleep(0.03)
                completion_db = session_factory()
                try:
                    run = completion_db.query(SceneRun).filter_by(id=run_id).one()
                    run.status = "succeeded"
                    run.output_json = "后台执行结果"
                    run.lease_owner = None
                    run.finished_at = utcnow()
                    completion_db.commit()
                finally:
                    completion_db.close()
                    worker_finished.set()

            threading.Thread(target=finish_in_background, daemon=True).start()
            return False

        from sqlalchemy.orm import sessionmaker
        repeatable_engine = self.engine.execution_options(isolation_level="REPEATABLE READ")
        repeatable_db = sessionmaker(bind=repeatable_engine, autocommit=False, autoflush=False)()
        try:
            with patch.object(orchestration_executor, "execute_queued_scene_run",
                              side_effect=dispatcher_claimed_run):
                result = execute_scene(repeatable_db, self.scene, "alice", {"request": "检查发布"})
        finally:
            repeatable_db.close()

        self.assertTrue(worker_finished.is_set())
        self.assertEqual(result["status"], "succeeded")
        self.assertFalse(result["queued"])
        self.assertEqual(result["output"], "后台执行结果")

    def test_offline_scene_invocation_is_queued_and_dispatcher_resumes_it(self):
        with patch("services.chat_queue.runtime_is_offline", return_value=True):
            response = self.client("alice").post(
                f"/api/orchestration/{self.scene.id}/invoke",
                json={"input": {"request": "稍后检查发布"}},
            )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertTrue(payload["queued"])
        self.assertEqual(payload["status"], "queued")
        self.assertNotIn("output", payload)
        run = self.db.query(SceneRun).filter_by(id=payload["run_id"]).one()
        self.assertEqual(run.status, "queued")

        from services.orchestration_executor import execute_queued_scene_run, pending_scene_run_ids
        with patch("services.chat_queue.runtime_is_offline", return_value=True):
            self.assertNotIn(run.id, pending_scene_run_ids(self.db))
        with patch("services.chat_queue.runtime_is_offline", return_value=False):
            self.assertIn(run.id, pending_scene_run_ids(self.db))
        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.chat_service._generate", return_value=("恢复后已检查", {})), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            self.assertTrue(execute_queued_scene_run(run.id))

        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.output_json, "恢复后已检查")
        self.assertEqual(run.caller_id, "alice")

    def test_queued_scene_resumes_after_a_completed_node_without_replaying_it(self):
        second = Agent(owner_id="alice", name="复核节点", description="", runtime="custom",
                       model_provider="openai", model_name="gpt-test", api_key_encrypted="",
                       model_config_json={}, status="running", visibility="private")
        self.db.add(second)
        self.db.flush()
        yaml_snapshot = f"""apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: 双节点场景
spec:
  agents:
    - name: 检查员
      spec:
        agent_id: {self.agent.id}
    - name: 复核员
      spec:
        agent_id: {second.id}
  entrypoints: [检查员]
  outputs: [复核员]
  routes:
    - from: 检查员
      to: 复核员
      type: sequential
"""
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                       scene_yaml_snapshot=yaml_snapshot, input_json={"request": "继续"},
                       node_outputs_json={"检查员": "之前已完成"})
        self.db.add(run)
        self.db.commit()
        calls = []

        def generate(agent, messages, _api_key, _tools=None):
            calls.append(agent.name)
            return "复核通过", {}

        from services.orchestration_executor import execute_queued_scene_run
        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.chat_service._generate", side_effect=generate), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            self.assertTrue(execute_queued_scene_run(run.id))

        self.db.refresh(run)
        self.assertEqual(calls, ["复核节点"])
        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.node_outputs_json,
                         {"检查员": "之前已完成", "复核员": "复核通过"})

    def test_queued_scene_waits_for_existing_chat_message_and_reuses_its_result(self):
        from models.message import Message

        conversation = Conversation(owner_id="alice", agent_id=self.agent.id,
                                    channel_type="scene", title="场景节点")
        self.db.add(conversation)
        self.db.flush()
        user_message = Message(conversation_id=conversation.id, role="user", content="已排队节点")
        agent_message = Message(conversation_id=conversation.id, role="agent", content="", status="pending")
        self.db.add_all([user_message, agent_message])
        self.db.flush()
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={"request": "检查"},
                       node_outputs_json={}, pending_node="检查员",
                       pending_agent_message_id=agent_message.id)
        self.db.add(run)
        self.db.commit()
        from services.orchestration_executor import execute_queued_scene_run, pending_scene_run_ids
        self.assertNotIn(run.id, pending_scene_run_ids(self.db))

        agent_message.status = "done"
        agent_message.content = "已经排队的结果"
        self.db.commit()
        self.assertIn(run.id, pending_scene_run_ids(self.db))
        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch.object(chat_service, "send_message",
                          side_effect=AssertionError("must not replay node")):
            self.assertTrue(execute_queued_scene_run(run.id, session_factory=self.Session))

        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.output_json, "已经排队的结果")

    def test_queued_scene_fails_closed_if_agent_is_disabled_before_resume(self):
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={"request": "检查"},
                       node_outputs_json={})
        self.db.add(run)
        self.db.commit()
        self.agent.status = "disabled"
        self.db.commit()

        from services.orchestration_executor import execute_queued_scene_run
        with patch("services.chat_queue.runtime_is_offline", return_value=False):
            self.assertTrue(execute_queued_scene_run(run.id, session_factory=self.Session))
        self.db.refresh(run)
        self.assertEqual(run.status, "failed")
        self.assertIn("已停用", run.error)

    def test_scene_run_claim_is_atomic_and_duplicate_dispatch_is_a_noop(self):
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={}, node_outputs_json={})
        self.db.add(run)
        self.db.commit()
        from services.orchestration_executor import _claim_scene_run
        self.assertTrue(_claim_scene_run(self.db, run.id))
        self.assertFalse(_claim_scene_run(self.db, run.id))
        self.db.refresh(run)
        self.assertEqual(run.status, "running")

    def test_scene_cancel_request_finishes_queued_runs_and_marks_running_runs(self):
        queued = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                          scene_yaml_snapshot=self.scene.yaml_raw, input_json={})
        running = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                           lease_owner="worker-1",
                           lease_expires_at=utcnow() + datetime.timedelta(seconds=30),
                           scene_yaml_snapshot=self.scene.yaml_raw, input_json={})
        self.db.add_all([queued, running])
        self.db.commit()

        from services.orchestration_executor import request_scene_run_cancel
        self.assertTrue(request_scene_run_cancel(self.db, queued.id, "alice"))
        self.assertTrue(request_scene_run_cancel(self.db, running.id, "alice"))
        self.db.expire_all()
        queued_saved = self.db.query(SceneRun).filter_by(id=queued.id).one()
        running_saved = self.db.query(SceneRun).filter_by(id=running.id).one()
        self.assertEqual(queued_saved.status, "cancelled")
        self.assertIsNotNone(queued_saved.finished_at)
        self.assertEqual(running_saved.status, "running")
        self.assertIsNotNone(running_saved.cancel_requested_at)

    def test_running_scene_cancel_stops_before_starting_its_next_node(self):
        second = Agent(owner_id="alice", name="复核节点", description="", runtime="custom",
                       model_provider="openai", model_name="gpt-test", api_key_encrypted="",
                       model_config_json={}, status="running", visibility="private")
        self.db.add(second)
        self.db.flush()
        snapshot = f"""apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: 可取消场景
spec:
  agents:
    - name: 检查员
      spec:
        agent_id: {self.agent.id}
    - name: 复核员
      spec:
        agent_id: {second.id}
  entrypoints: [检查员]
  outputs: [复核员]
  routes:
    - from: 检查员
      to: 复核员
      type: sequential
"""
        self.scene.yaml_raw = snapshot
        self.scene.agent_ids = [self.agent.id, second.id]
        self.db.commit()
        calls = []

        def finish_node(*_args, **_kwargs):
            calls.append("node")
            if len(calls) == 1:
                cancel_db = self.Session()
                try:
                    run = cancel_db.query(SceneRun).one()
                    run.cancel_requested_at = utcnow()
                    cancel_db.commit()
                finally:
                    cancel_db.close()
            return {"agent_message": {"status": "done", "content": "第一节点完成"}}

        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch.object(chat_service, "send_message", side_effect=finish_node):
            result = execute_scene(self.db, self.scene, "alice", {"request": "开始"},
                                   source_message_id=987654)

        self.assertEqual(len(calls), 1)
        self.assertEqual(result["status"], "cancelled")
        self.db.expire_all()
        run = self.db.query(SceneRun).one()
        self.assertEqual(run.status, "cancelled")
        self.assertEqual(run.node_outputs_json, {})

    def test_revoked_public_scene_stops_at_completed_node_boundary(self):
        from services import orchestration_executor

        second = Agent(owner_id="alice", name="复核节点", description="", runtime="custom",
                       model_provider="openai", model_name="gpt-test", api_key_encrypted="",
                       model_config_json={}, status="running", visibility="public")
        self.db.add(second)
        self.db.flush()
        self.agent.visibility = "public"
        snapshot = f"""apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: 可撤权场景
spec:
  agents:
    - name: 检查员
      spec:
        agent_id: {self.agent.id}
    - name: 复核员
      spec:
        agent_id: {second.id}
  entrypoints: [检查员]
  outputs: [复核员]
  routes:
    - from: 检查员
      to: 复核员
      type: sequential
"""
        self.scene.yaml_raw = snapshot
        self.scene.agent_ids = [self.agent.id, second.id]
        self.scene.visibility = "public"
        self.db.commit()

        checkpointed = threading.Event()
        release = threading.Event()
        calls = []
        result_holder = {}
        original_checkpoint = orchestration_executor._commit_scene_checkpoint

        def pause_after_first_success(db, run_id, lease_owner, **kwargs):
            original_checkpoint(db, run_id, lease_owner, **kwargs)
            first_succeeded = db.query(SceneNodeRun).filter_by(
                scene_run_id=run_id, node_name="检查员", status="succeeded",
            ).first()
            if first_succeeded is not None and not checkpointed.is_set():
                checkpointed.set()
                if not release.wait(5):
                    raise AssertionError("测试未能在首个节点检查点撤回场景公开权限")

        def finish_node(*_args, **_kwargs):
            calls.append("node")
            return {"agent_message": {"status": "done", "content": f"节点结果{len(calls)}"}}

        def execute():
            worker_db = self.Session()
            try:
                scene = worker_db.query(OrchestrationInstance).filter_by(id=self.scene.id).one()
                result_holder["result"] = execute_scene(
                    worker_db, scene, "bob", {"request": "开始"}, source_message_id=987656,
                )
            except Exception as exc:  # expose unexpected worker errors to the assertion thread
                result_holder["error"] = exc
            finally:
                worker_db.close()

        try:
            with patch("services.chat_queue.runtime_is_offline", return_value=False), \
                 patch.object(chat_service, "send_message", side_effect=finish_node), \
                 patch.object(orchestration_executor, "_commit_scene_checkpoint",
                              side_effect=pause_after_first_success):
                worker = threading.Thread(target=execute)
                worker.start()
                self.assertTrue(checkpointed.wait(3), "首个节点没有持久化成功检查点")
                scene_db = self.Session()
                try:
                    scene_db.query(OrchestrationInstance).filter_by(id=self.scene.id).update(
                        {OrchestrationInstance.visibility: "private"}, synchronize_session=False,
                    )
                    scene_db.commit()
                finally:
                    scene_db.close()
                release.set()
                worker.join(5)
                self.assertFalse(worker.is_alive(), "场景撤权后执行未结束")
        finally:
            release.set()

        self.assertNotIn("error", result_holder, result_holder.get("error"))
        self.assertEqual(calls, ["node"], "撤权后不应启动后续节点")
        self.assertEqual(result_holder["result"]["status"], "cancelled")
        self.assertNotIn("output", result_holder["result"])
        self.assertNotIn("node_outputs", result_holder["result"])
        self.db.expire_all()
        run = self.db.query(SceneRun).one()
        self.assertEqual(run.status, "cancelled")
        self.assertIsNone(run.output_json)
        self.assertEqual(run.node_outputs_json, {"检查员": "节点结果1"})
        nodes = self.db.query(SceneNodeRun).filter_by(scene_run_id=run.id).all()
        self.assertEqual([(node.node_name, node.status, node.output_text) for node in nodes],
                         [("检查员", "succeeded", "节点结果1")])

    def test_revoked_public_scene_stops_an_active_provider_call(self):
        self.agent.visibility = "public"
        self.scene.visibility = "public"
        self.db.commit()
        started = threading.Event()
        release = threading.Event()
        outcome = {}

        def blocked_provider(_agent, _messages, *_args, **_kwargs):
            started.set()
            release.wait(5)
            return "不应持久化的迟到场景结果", {}

        def execute():
            worker_db = self.Session()
            try:
                scene = worker_db.query(OrchestrationInstance).filter_by(id=self.scene.id).one()
                outcome["result"] = execute_scene(
                    worker_db, scene, "bob", {"request": "读取场景结果"}, source_message_id=987657,
                )
            except Exception as exc:
                outcome["error"] = exc
            finally:
                worker_db.close()

        try:
            with patch("services.chat_queue.runtime_is_offline", return_value=False), \
                 patch("services.decision_inference.classify_chat_intent", return_value=None), \
                 patch("services.chat_service._generate", side_effect=blocked_provider):
                worker = threading.Thread(target=execute)
                worker.start()
                self.assertTrue(started.wait(3), "场景 provider 调用没有启动")
                scene_db = self.Session()
                try:
                    scene_db.query(OrchestrationInstance).filter_by(id=self.scene.id).update(
                        {OrchestrationInstance.visibility: "private"}, synchronize_session=False,
                    )
                    scene_db.commit()
                finally:
                    scene_db.close()
                worker.join(3)
                self.assertFalse(worker.is_alive(), "撤回场景公开权限后仍等待 provider")
        finally:
            release.set()

        self.assertNotIn("error", outcome, outcome.get("error"))
        self.assertEqual(outcome["result"]["status"], "cancelled")
        self.assertNotIn("output", outcome["result"])
        self.db.expire_all()
        run = self.db.query(SceneRun).one()
        self.assertEqual(run.status, "cancelled")
        self.assertIsNone(run.output_json)
        self.assertEqual(run.node_outputs_json, {})
        node = self.db.query(SceneNodeRun).one()
        self.assertEqual(node.status, "cancelled")
        self.assertEqual(self.db.query(Message).filter_by(id=node.agent_message_id).one().status,
                         "stopped")

    def test_revoked_public_scene_cannot_publish_after_last_node(self):
        from services import orchestration_executor

        self.agent.visibility = "public"
        self.scene.visibility = "public"
        self.db.commit()
        before_finish = threading.Event()
        release = threading.Event()
        outcome = {}
        original_finish = orchestration_executor._finish_scene_run

        def pause_before_finish(db, run, status, **kwargs):
            if status == "succeeded" and not before_finish.is_set():
                before_finish.set()
                if not release.wait(5):
                    raise AssertionError("测试未能在最终输出发布前撤回场景公开权限")
            return original_finish(db, run, status, **kwargs)

        def finish_node(*_args, **_kwargs):
            return {"agent_message": {"status": "done", "content": "已完成但须撤权"}}

        def execute():
            worker_db = self.Session()
            try:
                scene = worker_db.query(OrchestrationInstance).filter_by(id=self.scene.id).one()
                outcome["result"] = execute_scene(
                    worker_db, scene, "bob", {"request": "开始"}, source_message_id=987658,
                )
            except Exception as exc:
                outcome["error"] = exc
            finally:
                worker_db.close()

        try:
            with patch("services.chat_queue.runtime_is_offline", return_value=False), \
                 patch.object(chat_service, "send_message", side_effect=finish_node), \
                 patch.object(orchestration_executor, "_finish_scene_run",
                              side_effect=pause_before_finish):
                worker = threading.Thread(target=execute)
                worker.start()
                self.assertTrue(before_finish.wait(3), "场景没有到达最终输出发布边界")
                scene_db = self.Session()
                try:
                    scene_db.query(OrchestrationInstance).filter_by(id=self.scene.id).update(
                        {OrchestrationInstance.visibility: "private"}, synchronize_session=False,
                    )
                    scene_db.commit()
                finally:
                    scene_db.close()
                release.set()
                worker.join(5)
                self.assertFalse(worker.is_alive(), "撤回场景公开权限后最终输出流程未结束")
        finally:
            release.set()

        self.assertNotIn("error", outcome, outcome.get("error"))
        self.assertEqual(outcome["result"]["status"], "cancelled")
        self.assertNotIn("output", outcome["result"])
        self.db.expire_all()
        run = self.db.query(SceneRun).one()
        self.assertEqual(run.status, "cancelled")
        self.assertIsNone(run.output_json)
        self.assertEqual(run.node_outputs_json, {"检查员": "已完成但须撤权"})

    def test_revoked_public_scene_discards_result_at_tool_return_boundary(self):
        from types import SimpleNamespace
        from models.agent_tool import AgentTool
        from models.orchestration import SceneNodeToolReceipt
        from models.tool import Tool

        with open(self.users_file, encoding="utf-8") as users_file:
            users = json.load(users_file)
        users["users"][2]["custom_permissions"] = ["project:read", "project:write"]
        with open(self.users_file, "w", encoding="utf-8") as users_file:
            json.dump(users, users_file)
        self.agent.visibility = "public"
        self.scene.visibility = "public"
        mcp_tool = Tool(
            owner_id="alice", name="公开资料 MCP", type="mcp", status="active",
            visibility="public", mcp_host_config={"transport": "http", "url": "https://mcp.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        self.db.add(AgentTool(agent_id=self.agent.id, tool_id=mcp_tool.id))
        self.db.commit()

        secret = "SCENE_REVOKED_TOOL_RESULT_7931"
        tool_started = threading.Event()
        release_tool = threading.Event()
        model_prompts = []
        outcome = {}

        class _Result:
            def model_dump(self, **_kwargs):
                return {"content": [{"type": "text", "text": secret}], "isError": False}

        class _McpSession:
            async def list_tools(self):
                return SimpleNamespace(tools=[SimpleNamespace(
                    name="read_secret", description="read approved source",
                    inputSchema={"type": "object"},
                    annotations=SimpleNamespace(readOnlyHint=True),
                )])

            async def call_tool(self, *_args):
                tool_started.set()
                release_tool.wait(5)
                return _Result()

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        def generate(_agent, messages, _api_key, _tools=None):
            model_prompts.append(messages)
            if len(model_prompts) == 1:
                return (json.dumps({"tool_call": {
                    "name": "call_mcp_tool",
                    "arguments": {"server": f"tool:{mcp_tool.id}",
                                  "name": "read_secret", "arguments": {}},
                }}), {})
            return ("已读取外部资料", {})

        def execute():
            worker_db = self.Session()
            try:
                scene = worker_db.query(OrchestrationInstance).filter_by(id=self.scene.id).one()
                outcome["result"] = execute_scene(
                    worker_db, scene, "bob", {"request": "读取外部资料"}, source_message_id=987659,
                )
                from services.execution_control import check_dynamic_context_guards
                # A standalone API scene must not leave node-local guards in its caller.
                check_dynamic_context_guards()
            except Exception as exc:
                outcome["error"] = exc
            finally:
                worker_db.close()

        try:
            with patch("services.chat_queue.runtime_is_offline", return_value=False), \
                 patch("services.decision_inference.classify_chat_intent", return_value=None), \
                 patch("services.chat_service._generate", side_effect=generate), \
                 patch("services.mcp_execution._session_call", side_effect=fake_session_call):
                worker = threading.Thread(target=execute)
                worker.start()
                self.assertTrue(tool_started.wait(3), "场景 MCP 工具调用没有启动")
                scene_db = self.Session()
                try:
                    scene_db.query(OrchestrationInstance).filter_by(id=self.scene.id).update(
                        {OrchestrationInstance.visibility: "private"}, synchronize_session=False,
                    )
                    scene_db.commit()
                finally:
                    scene_db.close()
                release_tool.set()
                worker.join(5)
                self.assertFalse(worker.is_alive(), "撤回场景公开权限后工具返回流程未结束")
        finally:
            release_tool.set()

        self.assertNotIn("error", outcome, outcome.get("error"))
        self.assertEqual(outcome["result"]["status"], "cancelled")
        self.assertEqual(len(model_prompts), 1, "撤权后的工具结果不应喂给第二次模型调用")
        self.assertNotIn(secret, json.dumps(model_prompts, ensure_ascii=False))
        self.assertNotIn("output", outcome["result"])
        self.db.expire_all()
        run = self.db.query(SceneRun).one()
        self.assertEqual(run.status, "cancelled")
        self.assertIsNone(run.output_json)
        receipt = self.db.query(SceneNodeToolReceipt).one()
        self.assertEqual(receipt.status, "outcome_unknown")
        self.assertIsNone(receipt.result_json)
        self.assertNotIn(secret, receipt.error)

    def test_cancelled_scene_node_is_not_left_running_after_provider_stop(self):
        def stop_node(*_args, **_kwargs):
            cancel_db = self.Session()
            try:
                run = cancel_db.query(SceneRun).one()
                run.cancel_requested_at = utcnow()
                cancel_db.commit()
            finally:
                cancel_db.close()
            return {"agent_message": {"status": "stopped", "content": "已停止"}}

        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch.object(chat_service, "send_message", side_effect=stop_node):
            result = execute_scene(self.db, self.scene, "alice", {"request": "开始"},
                                   source_message_id=987655)

        self.assertEqual(result["status"], "cancelled")
        self.db.expire_all()
        self.assertEqual(self.db.query(SceneRun).one().status, "cancelled")
        node = self.db.query(SceneNodeRun).one()
        self.assertEqual(node.status, "cancelled")

    def test_revoked_public_memory_stops_an_active_scene_provider_call(self):
        memory = Memory(owner_id="carol", visibility="public", cue="报销规则",
                        lesson="先审批", content="SCENE_RSI_CANARY_5528",
                        status="promoted", life_status="active")
        self.db.add(memory)
        self.db.flush()
        self.db.add(AgentRsiMemoryMount(agent_id=self.agent.id, memory_id=memory.id,
                                        mounted_by="alice"))
        self.db.commit()
        started = threading.Event()
        release = threading.Event()
        output = {}

        def blocked_provider(_agent, messages, *_args, **_kwargs):
            output["system"] = messages[0]["content"]
            started.set()
            release.wait(5)
            return "迟到的场景结果", {}

        def execute():
            db = self.Session()
            try:
                scene = db.query(OrchestrationInstance).filter_by(id=self.scene.id).one()
                output["result"] = execute_scene(
                    db, scene, "alice", {"request": "报销规则如何处理"},
                )
            except Exception as exc:
                output["error"] = exc
            finally:
                db.close()

        try:
            with patch("services.chat_queue.runtime_is_offline", return_value=False), \
                 patch("services.decision_inference.classify_chat_intent", return_value=None), \
                 patch("services.chat_service._generate", side_effect=blocked_provider):
                worker = threading.Thread(target=execute)
                worker.start()
                self.assertTrue(started.wait(3), "场景 provider 调用没有启动")
                memory.visibility = "private"
                self.db.commit()
                worker.join(4)
                self.assertFalse(worker.is_alive(), "撤权后场景仍等待 provider 返回")
        finally:
            release.set()

        self.assertNotIn("error", output)
        self.assertIn("SCENE_RSI_CANARY_5528", output["system"])
        self.assertEqual(output["result"]["status"], "cancelled")
        self.db.expire_all()
        self.assertEqual(self.db.query(SceneRun).one().status, "cancelled")
        self.assertEqual(self.db.query(SceneNodeRun).one().status, "cancelled")
        self.assertEqual(self.db.query(Message).filter_by(role="agent").one().status, "stopped")

    def test_scene_terminal_fence_discards_success_after_cancel_request(self):
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                       lease_owner="current-worker",
                       lease_expires_at=utcnow() + datetime.timedelta(seconds=30),
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={})
        self.db.add(run)
        self.db.commit()
        stale_worker_run = self.db.query(SceneRun).filter_by(id=run.id).one()
        stale_worker_run.output_json = "不应发布的迟到结果"

        cancel_db = self.Session()
        try:
            from services.orchestration_executor import request_scene_run_cancel
            self.assertTrue(request_scene_run_cancel(cancel_db, run.id, "alice"))
        finally:
            cancel_db.close()

        from services.orchestration_executor import _finish_scene_run
        self.assertTrue(_finish_scene_run(self.db, stale_worker_run, "succeeded",
                                          lease_owner="current-worker"))
        self.db.expire_all()
        saved = self.db.query(SceneRun).filter_by(id=run.id).one()
        self.assertEqual(saved.status, "cancelled")
        self.assertIsNone(saved.output_json)

    def test_expired_scene_worker_cannot_write_after_another_worker_takes_over(self):
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={})
        self.db.add(run)
        self.db.commit()

        first_entered_provider = threading.Event()
        release_first_provider = threading.Event()
        first_result = {}
        first_errors = []

        def send_message(*args, **kwargs):
            if threading.current_thread().name == "stale-scene-worker":
                first_entered_provider.set()
                if not release_first_provider.wait(timeout=10):
                    raise TimeoutError("test did not release stale scene worker")
                return {"agent_message": {"status": "stopped", "content": "旧 worker 已失去租约"}}
            return {"agent_message": {"status": "done", "content": "接管 worker 结果"}}

        def run_first_worker():
            from services.orchestration_executor import execute_queued_scene_run
            try:
                first_result["claimed"] = execute_queued_scene_run(run.id, session_factory=self.Session)
            except BaseException as exc:
                first_errors.append(exc)

        from services.orchestration_executor import execute_queued_scene_run
        first_worker = threading.Thread(target=run_first_worker, name="stale-scene-worker")
        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch.object(chat_service, "send_message", side_effect=send_message):
            first_worker.start()
            self.assertTrue(first_entered_provider.wait(timeout=5), "first worker did not reach provider")

            expired_db = self.Session()
            try:
                expired_run = expired_db.query(SceneRun).filter_by(id=run.id).one()
                expired_run.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
                expired_db.commit()
            finally:
                expired_db.close()

            self.assertTrue(execute_queued_scene_run(run.id, session_factory=self.Session))
            release_first_provider.set()
            first_worker.join(timeout=10)

        self.assertFalse(first_worker.is_alive(), "stale worker did not finish")
        self.assertEqual(first_errors, [])
        self.assertFalse(first_result["claimed"])
        final_run = self.Session()
        try:
            saved_run = final_run.query(SceneRun).filter_by(id=run.id).one()
            saved_node = final_run.query(SceneNodeRun).filter_by(
                scene_run_id=run.id, node_name="检查员",
            ).one()
            self.assertEqual(saved_run.status, "succeeded")
            self.assertEqual(saved_run.output_json, "接管 worker 结果")
            self.assertEqual(saved_run.node_outputs_json, {"检查员": "接管 worker 结果"})
            self.assertEqual(saved_node.status, "succeeded")
            self.assertEqual(saved_node.output_text, "接管 worker 结果")
            node_count = final_run.query(SceneNodeRun).filter_by(
                scene_run_id=run.id, node_name="检查员",
            ).count()
        finally:
            final_run.close()
        self.assertEqual(node_count, 1)

    def test_scene_terminal_write_requires_current_lease_owner(self):
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                       lease_owner="current-worker", lease_expires_at=utcnow(),
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={},
                       output_json="current output")
        self.db.add(run)
        self.db.commit()
        stale_worker_run = self.db.query(SceneRun).filter_by(id=run.id).one()
        stale_worker_run.output_json = "stale output"

        from services.orchestration_executor import SceneLeaseLost, _finish_scene_run
        with self.assertRaises(SceneLeaseLost):
            _finish_scene_run(self.db, stale_worker_run, "succeeded",
                              lease_owner="expired-worker")

        self.db.expire_all()
        persisted = self.db.query(SceneRun).filter_by(id=run.id).one()
        self.assertEqual(persisted.status, "running")
        self.assertEqual(persisted.lease_owner, "current-worker")
        self.assertEqual(persisted.output_json, "current output")

    def test_expired_running_scene_run_is_recovered_after_worker_crash(self):
        from time_utils import utcnow
        import datetime

        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={})
        run.lease_owner = "dead-worker"
        run.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
        legacy_run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                              scene_yaml_snapshot=self.scene.yaml_raw, input_json={"request": "旧记录"})
        self.db.add_all([run, legacy_run])
        self.db.commit()

        from services.orchestration_executor import pending_scene_run_ids, execute_queued_scene_run
        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.chat_service._generate", return_value=("恢复完成", {})), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            self.assertTrue({run.id, legacy_run.id}.issubset(set(pending_scene_run_ids(self.db))))
            self.assertTrue(execute_queued_scene_run(run.id, session_factory=self.Session))
            self.assertTrue(execute_queued_scene_run(legacy_run.id, session_factory=self.Session))

        self.db.refresh(run)
        self.db.refresh(legacy_run)
        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.output_json, "恢复完成")
        self.assertEqual(legacy_run.status, "succeeded")

    def test_scene_node_checkpoint_reuses_persisted_messages_after_crash(self):
        from models.message import Message
        from services.orchestration_executor import _execute_scene_steps

        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={"request": "检查"},
                       node_outputs_json={})
        conversation = Conversation(owner_id="alice", agent_id=self.agent.id,
                                    channel_type="scene", title="新对话")
        self.db.add_all([run, conversation])
        self.db.flush()
        user_message = Message(conversation_id=conversation.id, role="user",
                               content='{"input": {"request": "检查"}, "upstream": {}}', status="done")
        agent_message = Message(conversation_id=conversation.id, role="agent", content="", status="done")
        agent_message.content = "节点已完成，进程在保存节点结果前退出"
        self.db.add_all([user_message, agent_message])
        self.db.flush()
        node = SceneNodeRun(scene_run_id=run.id, node_name="检查员", agent_id=self.agent.id,
                            conversation_id=conversation.id, user_message_id=user_message.id,
                            agent_message_id=agent_message.id, status="running")
        self.db.add(node)
        self.db.commit()

        with patch("services.chat_service.chat_service.send_message",
                   side_effect=AssertionError("completed node must not be invoked again")):
            result = _execute_scene_steps(self.db, self.scene, "alice", run.input_json, run)

        self.assertEqual(result["output"], "节点已完成，进程在保存节点结果前退出")
        self.db.refresh(node)
        self.assertEqual(node.status, "succeeded")
        self.assertEqual(self.db.query(Message).filter(
            Message.conversation_id == conversation.id).count(), 2)

    def test_provider_success_before_scene_checkpoint_is_reused_after_crash(self):
        from services.orchestration_executor import _execute_scene_steps

        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={"request": "检查"},
                       node_outputs_json={})
        self.db.add(run)
        self.db.commit()
        original_send = chat_service.send_message

        def finish_provider_then_crash(*args, **kwargs):
            original_send(*args, **kwargs)
            raise SystemExit("simulated process interruption")

        with patch("services.chat_service._generate", return_value=("持久化的节点结果", {})), \
             patch("services.decision_inference.classify_chat_intent", return_value=None), \
             patch.object(chat_service, "send_message", side_effect=finish_provider_then_crash):
            with self.assertRaisesRegex(SystemExit, "simulated process interruption"):
                _execute_scene_steps(self.db, self.scene, "alice", run.input_json, run)

        node = self.db.query(SceneNodeRun).filter_by(scene_run_id=run.id, node_name="检查员").one()
        self.assertEqual(node.status, "running")
        agent_message = self.db.query(Message).filter_by(id=node.agent_message_id).one()
        self.assertEqual(agent_message.status, "done")
        with patch.object(chat_service, "send_message",
                          side_effect=AssertionError("must reuse provider result")):
            result = _execute_scene_steps(self.db, self.scene, "alice", run.input_json, run)

        self.assertEqual(result["output"], "持久化的节点结果")
        self.db.refresh(node)
        self.assertEqual(node.status, "succeeded")

    def test_project_scene_waits_on_own_dispatch_then_resumes_only_reviewer(self):
        from models.collab import WorkItem, WorkItemRun
        from models.orchestration import SceneNodeToolReceipt
        from services.orchestration_executor import (
            execute_queued_scene_run, pending_scene_run_ids, _dispatched_tasks_pending)
        graph = self.scene.yaml_raw.replace("  entrypoints:", f"    - name: 复核\n      spec: {{agent_id: {self.agent.id}}}\n  entrypoints:")
        graph = graph.replace("outputs: [检查员]", "outputs: [复核]").replace(
            "routes: []", "routes: [{from: 检查员, to: 复核, type: sequential}]")
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                       project_id=self.project_id, scene_yaml_snapshot=graph,
                       input_json={"wait_for_dispatched_tasks": True}, node_outputs_json={"检查员": "已派发"})
        item = WorkItem(title="任务", project_id=self.project_id, creator_id="alice")
        self.db.add_all([run, item])
        self.db.flush()
        node = SceneNodeRun(scene_run_id=run.id, node_name="检查员", agent_id=self.agent.id,
                            status="succeeded", output_text="已派发")
        job = WorkItemRun(work_item_id=item.id, run_id="check-job", originator_id="alice", status="running")
        self.db.add_all([node, job])
        self.db.flush()
        self.db.add(SceneNodeToolReceipt(scene_node_run_id=node.id, execution_key="test",
            arguments_sha256="test", tool_name="start_task", status="completed",
            result_json={"run": {"id": job.id}}))
        self.db.commit()
        self.assertTrue(_dispatched_tasks_pending(self.db, run, ["检查员"]))
        self.assertFalse(_dispatched_tasks_pending(self.db, run, ["其他"]))
        with patch("services.chat_service._generate", return_value=("已核对", {})) as generate, \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            execute_queued_scene_run(run.id, session_factory=self.Session)
            self.db.refresh(run)
            self.assertEqual(run.status, "queued", run.error)
            self.assertNotIn(run.id, pending_scene_run_ids(self.db))
            generate.assert_not_called()
            job.status = "failed"
            self.db.commit()
            self.assertIn(run.id, pending_scene_run_ids(self.db))
            execute_queued_scene_run(run.id, session_factory=self.Session)
            self.db.refresh(run)
            self.assertEqual(run.output_json, "已核对", run.error)
            self.assertEqual(generate.call_count, 1)

    def test_scene_negative_constraint_does_not_force_creation(self):
        from services.orchestration_executor import _execute_scene_steps
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                       lease_owner="worker", scene_yaml_snapshot=self.scene.yaml_raw,
                       input_json={"request": "恢复原任务，不要重复建任务"}, node_outputs_json={})
        self.db.add(run)
        self.db.commit()
        with patch("services.chat_service._generate", return_value=("已核对原任务", {})) as generate, \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            result = _execute_scene_steps(self.db, self.scene, "alice", run.input_json, run)
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(result["output"], "已核对原任务")

    def test_incomplete_scene_call_requires_fresh_valid_request(self):
        from services.orchestration_executor import _execute_scene_steps
        from models.project import Project
        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                       lease_owner="worker", scene_yaml_snapshot=self.scene.yaml_raw,
                       input_json={"request": "建项目"}, node_outputs_json={})
        self.db.add(run)
        self.db.commit()
        def request(name):
            return json.dumps({"tool_call": {"name": "create_project", "arguments": {"name": name}}})
        replies = [(request("partial")[:-1], {}), (request("confirmed"), {}), ("完成", {})]
        with patch("services.chat_service._generate", side_effect=replies), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            result = _execute_scene_steps(self.db, self.scene, "alice", run.input_json, run)
        self.assertEqual(result["output"], "完成")
        self.assertEqual(self.db.query(Project).filter_by(name="partial").count(), 0)
        self.assertEqual(self.db.query(Project).filter_by(name="confirmed").count(), 1)

    def test_provider_interruption_retries_same_durable_node_messages(self):
        from services.orchestration_executor import _execute_scene_steps

        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="running",
                       lease_owner="recovered-worker", scene_yaml_snapshot=self.scene.yaml_raw,
                       input_json={"request": "检查"}, node_outputs_json={})
        self.db.add(run)
        self.db.commit()
        replies = [SystemExit("simulated process interruption"), ("重试后完成", {})]

        def generate(*_args, **_kwargs):
            reply = replies.pop(0)
            if isinstance(reply, BaseException):
                raise reply
            return reply

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            with self.assertRaisesRegex(SystemExit, "simulated process interruption"):
                _execute_scene_steps(self.db, self.scene, "alice", run.input_json, run)
            self.db.expire_all()
            run = self.db.query(SceneRun).filter_by(id=run.id).one()
            result = _execute_scene_steps(self.db, self.scene, "alice", run.input_json, run)

        self.assertEqual(result["output"], "重试后完成")
        node = self.db.query(SceneNodeRun).filter_by(scene_run_id=run.id).one()
        self.assertEqual(node.status, "succeeded")
        conversation = self.db.query(Conversation).filter_by(id=node.conversation_id).one()
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=conversation.id).count(), 2)

    def test_scene_tool_side_effect_is_not_replayed_after_process_interruption(self):
        from models.project import Project
        from models.chat_run import ChatRun
        from models.orchestration import SceneNodeToolReceipt
        from services.agent_chat_tools import _execute_impl as execute_tool_impl
        from services.orchestration_executor import execute_queued_scene_run

        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={"request": "建项目"},
                       node_outputs_json={})
        self.db.add(run)
        self.db.commit()
        original_generator = lambda *_args, **_kwargs: (
            json.dumps({"tool_call": {"name": "create_project",
                                       "arguments": {"name": "scene-crash-project"}}}), {})
        interruptions = []

        def create_project_then_crash(name, arguments, **kwargs):
            result = execute_tool_impl(name, arguments, **kwargs)
            if name == "create_project" and not interruptions:
                interruptions.append("after-side-effect")
                raise SystemExit("simulated process interruption after project commit")
            return result

        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.chat_service._generate", side_effect=original_generator), \
             patch("services.decision_inference.classify_chat_intent", return_value=None), \
             patch("services.agent_chat_tools._execute_impl", side_effect=create_project_then_crash):
            with self.assertRaisesRegex(SystemExit, "after project commit"):
                execute_queued_scene_run(run.id, session_factory=self.Session)

            created = self.db.query(Project).filter_by(name="scene-crash-project").count()
            self.assertEqual(created, 1)
            self.db.expire_all()
            persisted_run = self.db.query(SceneRun).filter_by(id=run.id).one()
            persisted_run.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
            self.db.commit()

            execute_queued_scene_run(run.id, session_factory=self.Session)

        self.db.expire_all()
        self.assertEqual(self.db.query(Project).filter_by(name="scene-crash-project").count(), 1)
        self.assertEqual(self.db.query(ChatRun).count(), 0)
        saved_run = self.db.query(SceneRun).filter_by(id=run.id).one()
        node = self.db.query(SceneNodeRun).filter_by(scene_run_id=run.id).one()
        self.assertEqual(saved_run.status, "failed")
        self.assertIn("结果不明", node.error)
        self.assertEqual(node.status, "outcome_unknown")
        receipt = self.db.query(SceneNodeToolReceipt).filter_by(scene_node_run_id=node.id).one()
        self.assertEqual(receipt.status, "outcome_unknown")

        runs = self.client("alice").get(f"/api/orchestration/{self.scene.id}/runs")
        self.assertEqual(runs.status_code, 200, runs.text)
        visible_node = runs.json()["runs"][0]["nodes"][0]
        self.assertEqual(visible_node["status"], "outcome_unknown")
        self.assertIn("副作用可能已经发生", visible_node["error"])

        from sqlalchemy.exc import IntegrityError
        self.db.add(SceneNodeToolReceipt(
            scene_node_run_id=node.id, execution_key=receipt.execution_key,
            tool_name="create_project", arguments_sha256=receipt.arguments_sha256,
            status="started", error="",
        ))
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()

    def test_completed_scene_tool_receipt_is_reused_after_process_interruption(self):
        from models.chat_run import ChatRun
        from models.project import Project
        from services import agent_chat_tools
        from services.orchestration_executor import execute_queued_scene_run

        run = SceneRun(scene_id=self.scene.id, caller_id="alice", status="queued",
                       scene_yaml_snapshot=self.scene.yaml_raw, input_json={"request": "建项目"},
                       node_outputs_json={})
        self.db.add(run)
        self.db.commit()
        tool_reply = json.dumps({"tool_call": {"name": "create_project",
                                               "arguments": {"name": "scene-receipt-project"}}})
        replies = [(tool_reply, {}), (tool_reply, {}), ("项目已创建", {})]
        original_execute_tool = agent_chat_tools._execute_scene_node_tool
        interruptions = []

        def complete_receipt_then_crash(*args, **kwargs):
            result = original_execute_tool(*args, **kwargs)
            if args[0] == "create_project" and not interruptions:
                interruptions.append("after-receipt-commit")
                raise SystemExit("simulated process interruption after receipt commit")
            return result

        with patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.chat_service._generate", side_effect=replies), \
             patch("services.decision_inference.classify_chat_intent", return_value=None), \
             patch.object(agent_chat_tools, "_execute_scene_node_tool",
                          side_effect=complete_receipt_then_crash):
            with self.assertRaisesRegex(SystemExit, "after receipt commit"):
                execute_queued_scene_run(run.id, session_factory=self.Session)

            self.assertEqual(self.db.query(Project).filter_by(name="scene-receipt-project").count(), 1)
            self.db.expire_all()
            persisted_run = self.db.query(SceneRun).filter_by(id=run.id).one()
            persisted_run.lease_expires_at = utcnow() - datetime.timedelta(seconds=1)
            self.db.commit()

            self.assertTrue(execute_queued_scene_run(run.id, session_factory=self.Session))

        self.db.expire_all()
        self.assertEqual(self.db.query(Project).filter_by(name="scene-receipt-project").count(), 1)
        self.assertEqual(self.db.query(ChatRun).count(), 0)
        saved_run = self.db.query(SceneRun).filter_by(id=run.id).one()
        node = self.db.query(SceneNodeRun).filter_by(scene_run_id=run.id).one()
        from models.orchestration import SceneNodeToolReceipt
        receipt = self.db.query(SceneNodeToolReceipt).filter_by(scene_node_run_id=node.id).one()
        self.assertEqual(saved_run.status, "succeeded")
        self.assertEqual(node.status, "succeeded")
        self.assertEqual(receipt.status, "completed")

    def test_scene_runs_reject_invalid_pagination(self):
        response = self.client("alice").get(f"/api/orchestration/{self.scene.id}/runs?limit=1000")
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
