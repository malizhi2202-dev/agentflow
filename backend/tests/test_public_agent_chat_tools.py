import unittest
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from models.agent import Agent
from models.agent_memory import AgentMemory
from models.collab import WorkItem, WorkItemComment
from models.conversation import Conversation
from models.orchestration import OrchestrationInstance, SceneRun
from models.chat_run import ChatRun
from routes.agents_api import api_list_agents, api_get_agent, api_update_agent, api_delete_agent
from routes.chat_api import create_chat_conversation, send_chat_message
from routes.chat_api import list_chat_conversations, get_chat_messages
from models.message import Message
from services.chat_service import chat_service
from services.agent_chat_tools import ToolDenied, capabilities, execute
from tests._auth_harness import AuthHarness


class PublicAgentChatToolsTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def test_catalog_explains_existing_read_only_review_dispatch(self):
        from auth import get_user
        catalog={row['name']:row for row in capabilities(get_user('root'))}
        self.assertIn('只读评审',catalog['create_task']['description'])
        self.assertIn('场景',catalog['create_task']['description'])

    def test_task_skill_catalog_loads_bodies_on_demand_and_fingerprints_changes(self):
        from models.tool import Tool
        from models.agent_tool import AgentTool
        from services.agent_execution_context import skill_context
        from auth import get_user
        agent=self._agent()
        skill=Tool(owner_id='root',type='skill',name='Architecture',visibility='private',
            content_md='EXCLUSIVE_ARCHITECT_INSTRUCTIONS',files_json=[{'path':'reference.md','content':'PRIVATE_ATTACHMENT_BODY'}])
        self.db.add(skill);self.db.flush()
        self.db.add(AgentTool(agent_id=agent.id,tool_id=skill.id));self.db.commit()
        catalog=skill_context(self.db,agent.id,'root',catalog_only=True)
        self.assertIn('Architecture',catalog)
        self.assertNotIn('EXCLUSIVE_ARCHITECT_INSTRUCTIONS',catalog)
        self.assertNotIn('PRIVATE_ATTACHMENT_BODY',catalog)
        self.assertIn('read_skill_file',catalog)
        skill.content_md='CHANGED_ARCHITECT_INSTRUCTIONS';self.db.commit()
        self.assertNotEqual(skill_context(self.db,agent.id,'root',catalog_only=True),catalog)
        result=execute('read_skill_file',{'skill_id':skill.id,'path':'SKILL.md'},
            user={**get_user('root'),'workspace_id':1},agent=agent,db=self.db)
        self.assertEqual(result['content'],'CHANGED_ARCHITECT_INSTRUCTIONS')

    def test_direct_chat_has_agent_parent_and_one_real_model_usage_record(self):
        from models.orchestration import TraceSpan
        from models.metrics import SessionMetric
        agent=self._agent()
        with patch('services.chat_service._generate',return_value=('done',{
                'prompt_tokens':2,'completion_tokens':1,'model':'actual-model'})):
            response=chat_service.send_message(agent.id,'hello','bob',self.db,actor=self._bob_actor(),_execution_mode='provider')
        self.assertEqual(response['agent_message']['status'],'done')
        metric=self.db.query(SessionMetric).filter_by(event_kind='model').one()
        model=self.db.get(TraceSpan,metric.span_id)
        parent=self.db.get(TraceSpan,model.parent_span_id) if model.parent_span_id else None
        self.assertIsNotNone(parent)
        self.assertEqual(parent.span_type,'agent_call')
        self.assertEqual(parent.owner_id,'bob')

    def _permissions(self, uid, permissions):
        import json
        from pathlib import Path
        path = Path(self.users_file)
        data = json.loads(path.read_text())
        next(row for row in data["users"] if row["id"] == uid)["custom_permissions"] = permissions
        path.write_text(json.dumps(data))

    def _agent(self):
        agent = Agent(owner_id="root", name="公共助手", runtime="codex",
                      model_provider="openai", model_name="gpt-4o",
                      api_key_encrypted="", visibility="public", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        return agent

    def _scene(self, agent, *, name="巡检场景", owner_id="root", visibility="public"):
        scene = OrchestrationInstance(
            owner_id=owner_id, name=name, visibility=visibility, status="running",
            agent_ids=[agent.id], yaml_raw=f"""apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: {name}
spec:
  agents:
    - name: 检查员
      spec:
        agent_id: {agent.id}
  entrypoints: [检查员]
  outputs: [检查员]
  routes: []
""",
        )
        self.db.add(scene)
        self.db.commit()
        self.db.refresh(scene)
        return scene

    def _bob_actor(self):
        self._permissions("bob", ["project:read", "project:write"])
        return {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                "custom_permissions": ["project:read", "project:write"]}

    def test_chat_at_public_scene_runs_for_caller_and_returns_output_without_task_or_owner_data(self):
        from models.conversation import Conversation

        agent = self._agent()
        scene = self._scene(agent, name="巡检 场景")
        self.db.add(AgentMemory(
            agent_id=agent.id, owner_id="root", key="私密规则",
            value="ROOT_PRIVATE_CANARY_8421", memory_type="fact",
        ))
        self.db.commit()
        prompts = []

        def generate(_agent, messages, _api_key, _tools=None):
            prompts.append(messages)
            return "场景检查结果", {}

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            result = chat_service.send_message(
                agent.id, "请按自动化步骤执行：@巡检 场景 请检查私密规则", "bob", self.db,
                channel_type="automation", actor=self._bob_actor(),
            )

        run = self.db.query(SceneRun).filter_by(scene_id=scene.id).one()
        node_conversation = self.db.query(Conversation).filter_by(channel_type="scene").one()
        invoking_conversation = self.db.query(Conversation).filter_by(channel_type="automation").one()
        self.assertEqual(result["agent_message"]["content"], "场景检查结果")
        self.assertEqual(run.caller_id, "bob")
        self.assertEqual(run.trigger_source, "agent_tool")
        self.assertEqual(run.output_json, "场景检查结果")
        self.assertEqual(node_conversation.owner_id, "bob")
        self.assertEqual(invoking_conversation.owner_id, "bob")
        self.assertNotIn("ROOT_PRIVATE_CANARY_8421", str(prompts))
        self.assertEqual(self.db.query(WorkItem).count(), 0)

    def test_direct_scene_discards_output_when_mcp_mount_is_revoked_after_scene_completion(self):
        import json
        from models.agent_tool import AgentTool
        from models.tool import Tool

        agent = self._agent()
        scene = self._scene(agent, name="撤权场景")
        mcp_tool = Tool(
            owner_id="root", name="私有资料服务", type="mcp", status="active",
            visibility="public", mcp_host_config={"transport": "http", "url": "https://mcp.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        self.db.add(AgentTool(agent_id=agent.id, tool_id=mcp_tool.id))
        self.db.commit()
        actor = self._bob_actor()

        scene_completed = threading.Event()
        release_scene = threading.Event()
        provider_calls = []
        remote_tool = SimpleNamespace(
            name="read_secret", description="read approved source", inputSchema={"type": "object"},
            annotations=SimpleNamespace(readOnlyHint=True),
        )

        class _McpResult:
            def model_dump(self, **_kwargs):
                return {"content": [{"type": "text", "text": "scene source"}], "isError": False}

        class _McpSession:
            async def list_tools(self):
                return SimpleNamespace(tools=[remote_tool])

            async def call_tool(self, *_args):
                return _McpResult()

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        def generate(*_args, **_kwargs):
            provider_calls.append(True)
            if len(provider_calls) == 1:
                return (json.dumps({"tool_call": {
                    "name": "call_mcp_tool",
                    "arguments": {"server": f"tool:{mcp_tool.id}",
                                  "name": "read_secret", "arguments": {}},
                }}), {})
            return ("DIRECT_SCENE_MCP_CANARY_63017", {})

        from services.agent_chat_tools import execute as real_execute

        def pause_after_direct_scene(name, arguments, **kwargs):
            result = real_execute(name, arguments, **kwargs)
            if name == "invoke_scene":
                scene_completed.set()
                if not release_scene.wait(5):
                    raise TimeoutError("test did not release completed scene")
            return result

        worker_result = {}
        worker_error = []

        def run_chat():
            worker_db = self.Session()
            try:
                worker_result.update(chat_service.send_message(
                    agent.id, "请执行 @撤权场景", "bob", worker_db,
                    channel_type="automation", actor=actor,
                ))
            except BaseException as exc:
                worker_error.append(exc)
            finally:
                worker_db.close()

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.mcp_execution._session_call", side_effect=fake_session_call), \
             patch("services.agent_chat_tools.execute", side_effect=pause_after_direct_scene), \
             patch("services.execution_contract.assert_can_execute"), \
             patch("services.chat_service.tracer.trace_model_call"):
            worker = threading.Thread(target=run_chat, name="direct-scene-mcp-revoke-chat")
            worker.start()
            self.assertTrue(scene_completed.wait(8), "direct scene did not complete")
            completed_run = self.db.query(SceneRun).filter_by(scene_id=scene.id).one()
            self.assertEqual(completed_run.status, "succeeded")
            self.assertEqual(completed_run.output_json, "DIRECT_SCENE_MCP_CANARY_63017")
            revoke_db = self.Session()
            try:
                revoke_db.query(AgentTool).filter_by(
                    agent_id=agent.id, tool_id=mcp_tool.id,
                ).delete(synchronize_session=False)
                revoke_db.commit()
            finally:
                revoke_db.close()
            release_scene.set()
            worker.join(10)
            self.assertFalse(worker.is_alive(), "chat did not stop after completed scene revoke")

        self.assertFalse(worker_error, worker_error)
        message = worker_result["agent_message"]
        self.assertEqual(message["status"], "stopped")
        self.assertEqual(message["decision"]["status"], "cancelled")
        self.assertNotIn("DIRECT_SCENE_MCP_CANARY_63017", message["content"])
        self.assertNotIn("DIRECT_SCENE_MCP_CANARY_63017", json.dumps(message["tool_calls"], ensure_ascii=False))
        self.assertEqual(message["tool_calls"][-1]["status"], "cancelled")

    def test_chat_persists_only_hashes_for_call_and_list_mcp_tool_arguments(self):
        import hashlib
        import json
        from models.tool import Tool
        from models.agent_tool import AgentTool

        agent = self._agent()
        mcp_tool = Tool(
            owner_id="root", name="资料服务", type="mcp", status="active",
            visibility="public", mcp_host_config={"transport": "http", "url": "https://mcp.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        self.db.add(AgentTool(agent_id=agent.id, tool_id=mcp_tool.id))
        self.db.commit()
        actor = self._bob_actor()
        token = "MCP_ARGUMENT_TOKEN_CANARY_99271"
        email = "mcp.argument.pii.99271@example.test"
        call_arguments = {
            "server": f"tool:{mcp_tool.id}", "name": "read_profile",
            "arguments": {"token": token, "email": email},
        }
        list_arguments = {"server": f"tool:{mcp_tool.id}"}
        live_arguments = []
        remote_tool = SimpleNamespace(
            name="read_profile", description="read profile",
            inputSchema={"type": "object", "properties": {
                "token": {"type": "string"}, "email": {"type": "string"},
            }, "required": ["token", "email"], "additionalProperties": False},
            annotations=SimpleNamespace(readOnlyHint=True),
        )

        class _McpResult:
            def model_dump(self, **_kwargs):
                return {"content": [{"type": "text", "text": "profile loaded"}], "isError": False}

        class _McpSession:
            async def list_tools(self):
                return SimpleNamespace(tools=[remote_tool])

            async def call_tool(self, _name, arguments):
                live_arguments.append(arguments)
                return _McpResult()

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        model_responses = [
            (json.dumps({"tool_call": {"name": "call_mcp_tool", "arguments": call_arguments}}), {}),
            ("profile read", {}),
            (json.dumps({"tool_call": {"name": "list_mcp_tools", "arguments": list_arguments}}), {}),
            ("catalog listed", {}),
        ]

        def generate(*_args, **_kwargs):
            return model_responses.pop(0)

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.mcp_execution._session_call", side_effect=fake_session_call), \
             patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.decision_inference.classify_chat_intent", return_value=None), \
             patch("services.chat_service.tracer.trace_model_call"):
            first = chat_service.send_message(
                agent.id, "读取用户档案", "bob", self.db, actor=actor,
            )
            second = chat_service.send_message(
                agent.id, "列出资料工具", "bob", self.db,
                conversation_id=first["conversation_id"], actor=actor,
            )

        self.assertEqual(live_arguments, [{"token": token, "email": email}])
        self.assertEqual(first["agent_message"]["tool_calls"][0]["arguments"], {
            "sha256": hashlib.sha256(json.dumps(
                call_arguments, sort_keys=True, ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")).hexdigest(),
            "redacted": True,
        })
        self.assertEqual(second["agent_message"]["tool_calls"][0]["arguments"], {
            "sha256": hashlib.sha256(json.dumps(
                list_arguments, sort_keys=True, ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")).hexdigest(),
            "redacted": True,
        })
        from models.message import Message
        persisted_messages = self.db.query(Message).order_by(Message.id.asc()).all()
        encoded = json.dumps([row.to_dict() for row in persisted_messages], ensure_ascii=False)
        self.assertNotIn(token, encoded)
        self.assertNotIn(email, encoded)

    def test_chat_at_foreign_private_scene_does_not_invoke_it(self):
        agent = self._agent()
        scene = self._scene(agent, name="Alice 私有场景", owner_id="alice", visibility="private")
        actor = self._bob_actor()

        with patch("services.chat_service._generate", return_value=("普通聊天回复", {})), \
             patch("services.chat_queue.runtime_is_offline", return_value=False):
            result = chat_service.send_message(
                agent.id, "@Alice 私有场景 请检查", "bob", self.db, actor=actor,
            )

        self.assertEqual(result["agent_message"]["content"], "普通聊天回复")
        self.assertEqual(self.db.query(SceneRun).filter_by(scene_id=scene.id).count(), 0)

    def test_quoted_scene_mention_is_not_dispatched(self):
        agent = self._agent()
        scene = self._scene(agent)
        actor = self._bob_actor()

        quoted_references = (
            "请解释“@巡检场景”代表什么",
            "引用内容：\n> @巡检场景 请运行",
            "请解释示例 `@巡检场景` 的语法",
        )
        with patch("services.chat_service._generate", return_value=("说明文字", {})), \
             patch("services.chat_queue.runtime_is_offline", return_value=False):
            for content in quoted_references:
                with self.subTest(content=content):
                    result = chat_service.send_message(
                        agent.id, content, "bob", self.db, actor=actor,
                    )
                    self.assertEqual(result["agent_message"]["content"], "说明文字")
                    self.assertEqual(self.db.query(SceneRun).filter_by(scene_id=scene.id).count(), 0)

    def test_scene_name_in_model_output_does_not_trigger_a_scene(self):
        agent = self._agent()
        scene = self._scene(agent)

        with patch("services.chat_service._generate", return_value=("@巡检场景", {})), \
             patch("services.chat_queue.runtime_is_offline", return_value=False):
            result = chat_service.send_message(agent.id, "请解释一下场景调用", "bob", self.db)

        self.assertEqual(result["agent_message"]["content"], "@巡检场景")
        self.assertEqual(self.db.query(SceneRun).filter_by(scene_id=scene.id).count(), 0)

    def test_scene_mention_prefers_longest_visible_name_and_rejects_duplicate_names(self):
        from services.agent_chat_tools import AmbiguousSceneMention, resolve_scene_mention

        agent = self._agent()
        self._scene(agent, name="Daily")
        longer = self._scene(agent, name="Daily Review", owner_id="alice", visibility="public")
        caller = self._bob_actor()

        self.assertEqual(resolve_scene_mention("执行 @Daily Review now", caller, self.db).id, longer.id)
        self._scene(agent, name="Daily Review", owner_id="root", visibility="public")
        with self.assertRaises(AmbiguousSceneMention):
            resolve_scene_mention("执行 @Daily Review now", caller, self.db)

    def test_ambiguous_scene_mention_returns_clarification_without_model_tool_call(self):
        agent = self._agent()
        first = self._scene(agent, name="Daily Review", owner_id="root", visibility="public")
        self._scene(agent, name="Daily Review", owner_id="alice", visibility="public")
        self._scene(agent, name="Weekly Review", owner_id="root", visibility="public")
        actor = self._bob_actor()
        fake_model_tool_call = (
            '{"tool_call":{"name":"invoke_scene","arguments":{"scene_id":'
            + str(first.id) + '}}}', {}
        )

        with patch("services.chat_service._generate", return_value=fake_model_tool_call) as generate:
            duplicate_name = chat_service.send_message(
                agent.id, "请执行 @Daily Review", "bob", self.db, actor=actor,
            )
            multiple_names = chat_service.send_message(
                agent.id, "请执行 @Daily Review 和 @Weekly Review", "bob", self.db, actor=actor,
            )

        self.assertEqual(generate.call_count, 0)
        self.assertEqual(duplicate_name["agent_message"]["decision"]["status"], "ambiguous")
        self.assertEqual(multiple_names["agent_message"]["decision"]["status"], "ambiguous")
        self.assertIn("唯一名称", duplicate_name["agent_message"]["content"])
        self.assertEqual(self.db.query(SceneRun).count(), 0)
        self.assertEqual(self.db.query(WorkItem).count(), 0)

    def test_task_channel_scene_mention_runs_as_request_caller(self):
        agent = self._agent()
        scene = self._scene(agent, name="任务场景")

        with patch("services.chat_service._generate", return_value=("任务场景结果", {})), \
             patch("services.chat_queue.runtime_is_offline", return_value=False):
            result = chat_service.send_message(
                agent.id, "请执行 @任务场景", "bob", self.db,
                channel_type="task", actor=self._bob_actor(),
            )

        run = self.db.query(SceneRun).filter_by(scene_id=scene.id).one()
        self.assertEqual(result["agent_message"]["content"], "任务场景结果")
        self.assertEqual(run.caller_id, "bob")
        self.assertEqual(self.db.query(WorkItem).count(), 0)

    def test_web_direct_scene_message_is_fenced_by_a_chat_run(self):
        agent = self._agent()
        scene = self._scene(agent)

        with patch("services.chat_service._generate", return_value=("场景已检查", {})), \
             patch("services.chat_queue.runtime_is_offline", return_value=False):
            result = chat_service.send_message(
                agent.id, "请执行 @巡检场景", "bob", self.db,
                actor=self._bob_actor(), channel_type="web", _enqueue_web=True,
            )

        run = self.db.query(ChatRun).filter_by(
            agent_message_id=result["agent_message"]["id"]).one()
        scene_run = self.db.query(SceneRun).filter_by(
            source_message_id=run.agent_message_id, caller_id="bob").one()
        self.assertEqual(run.status, "done", result)
        self.assertEqual(scene_run.status, "succeeded")
        self.assertEqual(result["agent_message"]["content"], "场景已检查")

    def test_stopping_web_direct_scene_cancels_chat_and_scene_runs(self):
        from services.chat_queue import stop_chat_run

        agent = self._agent()
        scene = self._scene(agent)
        entered = threading.Event()
        release = threading.Event()
        result = {}

        def slow_generate(*_args, **_kwargs):
            entered.set()
            release.wait(5)
            return "迟到的场景输出", {}

        def send():
            db = self.Session()
            try:
                result["value"] = chat_service.send_message(
                    agent.id, "请执行 @巡检场景", "bob", db,
                    actor=self._bob_actor(), channel_type="web", _enqueue_web=True,
                )
            except BaseException as exc:
                result["error"] = exc
            finally:
                db.close()

        with patch("services.chat_service._generate", side_effect=slow_generate), \
             patch("services.chat_queue.runtime_is_offline", return_value=False):
            worker = threading.Thread(target=send)
            worker.start()
            self.assertTrue(entered.wait(5), "场景节点没有启动模型调用")
            deadline = time.monotonic() + 3
            run = None
            while time.monotonic() < deadline:
                run = self.db.query(ChatRun).order_by(ChatRun.id.desc()).first()
                if run is not None:
                    break
                time.sleep(.02)
            self.assertIsNotNone(run, "场景消息没有聊天运行记录")
            stopped = stop_chat_run(self.db, run.agent_message_id, "bob")
            self.assertEqual(stopped["status"], "stopping")
            release.set()
            worker.join(8)

        self.assertFalse(worker.is_alive())
        self.assertNotIn("error", result)
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).one().status, "cancelled")
        scene_run = self.db.query(SceneRun).filter_by(source_message_id=run.agent_message_id).one()
        self.assertEqual(scene_run.status, "cancelled")
        self.assertNotEqual(scene_run.output_json, "迟到的场景输出")

    def test_scene_mention_resume_reuses_the_run_after_chat_reply_interruption(self):
        from models.conversation import Conversation
        from models.message import Message
        from services.agent_chat_tools import execute as real_execute

        agent = self._agent()
        scene = self._scene(agent, name="恢复场景")
        actor = self._bob_actor()
        content = "执行 @恢复场景"
        execute_calls = 0

        def execute_then_interrupt_once(*args, **kwargs):
            nonlocal execute_calls
            execute_calls += 1
            result = real_execute(*args, **kwargs)
            if execute_calls == 1:
                raise RuntimeError("simulated crash before chat reply commit")
            return result

        with patch("services.agent_chat_tools.execute", side_effect=execute_then_interrupt_once), \
             patch("services.chat_service._generate", side_effect=[
                 ("持久场景结果", {}), ("错误的模型重放", {}),
             ]) as generate, \
             patch("services.chat_queue.runtime_is_offline", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "simulated crash"):
                chat_service.send_message(
                    agent.id, content, "bob", self.db,
                    channel_type="automation", actor=actor,
                )

            conversation = self.db.query(Conversation).filter_by(channel_type="automation").one()
            user_message = self.db.query(Message).filter_by(
                conversation_id=conversation.id, role="user",
            ).one()
            agent_message = self.db.query(Message).filter_by(
                conversation_id=conversation.id, role="agent",
            ).one()
            first_run = self.db.query(SceneRun).filter_by(scene_id=scene.id).one()
            self.assertEqual(first_run.output_json, "持久场景结果")

            result = chat_service.send_message(
                agent.id, content, "bob", self.db, conversation_id=conversation.id,
                channel_type="automation", actor=actor,
                _resume_message_ids=(user_message.id, agent_message.id),
            )

        self.assertEqual(result["agent_message"]["content"], "持久场景结果")
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(self.db.query(SceneRun).filter_by(scene_id=scene.id).count(), 1)
        self.assertEqual(first_run.source_message_id, agent_message.id)
        self.assertEqual(self.db.query(WorkItem).count(), 0)

    def test_chat_at_offline_scene_returns_a_durable_queued_run(self):
        agent = self._agent()
        scene = self._scene(agent)
        actor = self._bob_actor()

        with patch("services.chat_queue.runtime_is_offline", return_value=True):
            result = chat_service.send_message(
                agent.id, "@巡检场景 稍后检查", "bob", self.db, actor=actor,
            )

        run = self.db.query(SceneRun).filter_by(scene_id=scene.id).one()
        self.assertEqual(run.status, "queued")
        self.assertEqual(run.caller_id, "bob")
        self.assertEqual(result["agent_message"]["tool_calls"][0]["status"], "queued")
        self.assertEqual(self.db.query(WorkItem).count(), 0)

        from services.orchestration_executor import pending_scene_run_ids
        with patch("services.chat_queue.runtime_is_offline", return_value=True):
            self.assertEqual(pending_scene_run_ids(self.db), [])
        with patch("services.chat_queue.runtime_is_offline", return_value=False):
            self.assertEqual(pending_scene_run_ids(self.db), [run.id])

    def test_public_visible_but_not_editable_by_other_user(self):
        agent = self._agent()
        bob = SimpleNamespace(state=SimpleNamespace(user={"id": "bob", "role": "member", "active": True}), client=None)
        self.assertIn(agent.id, [a["id"] for a in api_list_agents(request=bob, db=self.db)["agents"]])
        self.assertEqual(api_get_agent(agent.id, request=bob, db=self.db)["id"], agent.id)
        with self.assertRaises(HTTPException):
            api_update_agent(agent.id, {"name": "hijack"}, request=bob, db=self.db)
        with self.assertRaises(HTTPException):
            api_delete_agent(agent.id, request=bob, db=self.db)
        self.assertEqual(create_chat_conversation({"agent_id": agent.id}, bob, self.db)["agent_id"], agent.id)

    def test_deleting_public_agent_cannot_delete_another_users_private_chat_history(self):
        agent = Agent(owner_id="alice", name="Shared agent", runtime="codex",
                      model_provider="openai", model_name="gpt-4o",
                      api_key_encrypted="", visibility="public", status="standby")
        self.db.add(agent)
        self.db.commit()
        conversation = Conversation(agent_id=agent.id, owner_id="bob", title="Bob private chat")
        self.db.add(conversation)
        self.db.commit()
        self.db.add(Message(conversation_id=conversation.id, role="user", content="Bob's private message"))
        self.db.commit()

        alice = SimpleNamespace(state=SimpleNamespace(
            user={"id": "alice", "role": "member", "active": True},
        ), client=None)
        with self.assertRaises(HTTPException) as denied:
            api_delete_agent(agent.id, request=alice, db=self.db)

        self.assertEqual(denied.exception.status_code, 409)
        self.assertIsNotNone(self.db.get(Agent, agent.id))
        self.assertIsNotNone(self.db.get(Conversation, conversation.id))
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=conversation.id).count(), 1)

    def test_public_agent_does_not_expose_owner_credentials(self):
        agent = self._agent()
        # Legacy rows may still hold a plaintext provider key in this column;
        # a masked prefix/suffix still leaks fragments to public Agent viewers.
        agent.api_key_encrypted = "private-owner-api-key-secret"
        agent.custom_env = {"SERVICE_TOKEN": "private-owner-token"}
        agent.mcp_config = {"headers": {"Authorization": "Bearer private-mcp-token"}}
        agent.custom_args = ["--token", "private-command-token"]
        self.db.commit()
        bob = SimpleNamespace(state=SimpleNamespace(user={"id": "bob", "role": "member", "workspace_id": 1}), client=None)
        detail = api_get_agent(agent.id, request=bob, db=self.db)
        listed = api_list_agents(request=bob, db=self.db)["agents"]
        import json
        encoded = json.dumps([detail, listed])
        self.assertIsNone(detail["api_key"])
        self.assertIsNone(listed[0]["api_key"])
        self.assertNotIn("private-owner-token", encoded)
        self.assertNotIn("private-mcp-token", encoded)
        self.assertNotIn("private-command-token", encoded)

    def test_public_agent_does_not_expose_owner_prompt_or_gate_configuration(self):
        agent = self._agent()
        agent.owner_id = "alice"
        agent.system_prompt = "PRIVATE_SYSTEM_PROMPT_321"
        agent.role_def = "PRIVATE_ROLE_DEFINITION_321"
        agent.sop = "PRIVATE_SOP_321"
        agent.gate_pre_check = "PRIVATE_PRE_GATE_321"
        agent.gate_post_check = "PRIVATE_POST_GATE_321"
        agent.io_filter = "private-filter"
        self.db.commit()
        bob = SimpleNamespace(state=SimpleNamespace(user={"id": "bob", "role": "member", "workspace_id": 1}), client=None)
        alice = SimpleNamespace(state=SimpleNamespace(user={"id": "alice", "role": "member", "workspace_id": 1}), client=None)

        public_view = api_get_agent(agent.id, request=bob, db=self.db)
        owner_view = api_get_agent(agent.id, request=alice, db=self.db)

        for key in ("system_prompt", "role_def", "sop", "gate_pre_check", "gate_post_check", "io_filter"):
            self.assertIsNone(public_view[key])
            self.assertTrue(owner_view[key])
        self.assertEqual(public_view["description"], agent.description)

    def test_private_agent_cannot_be_used_by_other_user(self):
        agent = self._agent()
        agent.visibility = "private"
        self.db.commit()
        bob = SimpleNamespace(state=SimpleNamespace(user={"id": "bob", "role": "member", "active": True}), client=None)
        with self.assertRaises(HTTPException) as create_error:
            create_chat_conversation({"agent_id": agent.id}, bob, self.db)
        self.assertEqual(create_error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as chat_error:
            send_chat_message(agent.id, {"content": "hi"}, bob, self.db)
        self.assertEqual(chat_error.exception.status_code, 404)

    def test_tools_follow_sender_permissions(self):
        agent = self._agent()
        bob = {"id": "bob", "role": "member", "active": True, "workspace_id": 1, "custom_permissions": []}
        self.assertEqual(capabilities(bob), [])
        with self.assertRaises(ToolDenied):
            execute("create_project", {"name": "不应创建"}, user=bob, agent=agent, db=self.db)
        bob["custom_permissions"] = ["project:read", "project:write"]
        project = execute("create_project", {"name": "Bob 项目"}, user=bob, agent=agent, db=self.db)
        self.assertEqual(project["project"]["name"], "Bob 项目")
        created = execute("create_agent", {"name": "整理助手", "system_prompt": "按步骤整理内容"},
                          user=bob, agent=agent, db=self.db)
        new_agent = self.db.query(Agent).filter(Agent.id == created["agent"]["id"]).first()
        self.assertEqual(new_agent.owner_id, "bob")
        self.assertEqual(new_agent.visibility, "private")

    def test_project_chat_tools_follow_selected_workspace_and_create_with_its_context(self):
        from models.project import Project
        from models.workspace import Workspace, WorkspaceMember

        agent = self._agent()
        bob = self._bob_actor()
        second = Workspace(name="Bob second workspace", slug="bob-chat-tools-second",
                           created_by="bob")
        self.db.add(second)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=second.id, user_id="bob", role="member"))
        foreign = Project(owner_id="bob", workspace_id=second.id,
                          name="Bob project in another workspace")
        self.db.add(foreign)
        self.db.commit()

        default_projects = execute("list_projects", {}, user=bob, agent=agent, db=self.db)["projects"]
        self.assertNotIn(foreign.id, [row["id"] for row in default_projects])
        with self.assertRaises(ToolDenied):
            execute("get_project", {"project_id": foreign.id}, user=bob, agent=agent, db=self.db)

        selected = {**bob, "workspace_id": second.id}
        selected_projects = execute("list_projects", {}, user=selected, agent=agent, db=self.db)["projects"]
        self.assertIn(foreign.id, [row["id"] for row in selected_projects])
        created = execute("create_project", {"name": "Created by chat in selected workspace"},
                          user=selected, agent=agent, db=self.db)
        created_row = self.db.query(Project).filter_by(id=created["project"]["id"]).one()
        self.assertEqual((created_row.owner_id, created_row.workspace_id), ("bob", second.id))

    def test_chat_tool_rechecks_workspace_membership_after_message_authentication(self):
        from models.workspace import WorkspaceMember

        agent = self._agent()
        bob = self._bob_actor()
        membership = self.db.query(WorkspaceMember).filter_by(
            workspace_id=bob["workspace_id"], user_id="bob",
        ).one()
        self.db.delete(membership)
        self.db.commit()

        with self.assertRaises(ToolDenied):
            execute("list_projects", {}, user=bob, agent=agent, db=self.db)

    def test_chat_executes_tool_as_sender(self):
        agent = self._agent()
        self._permissions("bob", ["project:read", "project:write"])
        actor = {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                 "custom_permissions": ["project:read", "project:write"]}
        with patch("services.chat_service._generate", side_effect=[
            ('{"tool_call":{"name":"create_project","arguments":{"name":"对话项目"}}}', {}),
            ("已创建项目。", {}),
        ]), patch("services.execution_contract.assert_can_execute"), \
             patch("services.chat_service.tracer.trace_model_call"):
            result = chat_service.send_message(agent.id, "创建一个对话项目", "bob", self.db, actor=actor)
        self.assertIn("已创建项目", result["agent_message"]["content"])
        self.assertEqual(result["agent_message"]["tool_calls"][0]["name"], "create_project")
        self.assertEqual(result["agent_message"]["tool_calls"][0]["status"], "succeeded")
        from models.project import Project
        project = self.db.query(Project).filter(Project.name == "对话项目").first()
        self.assertIsNotNone(project)
        self.assertEqual(project.owner_id, "bob")

    def test_codex_chat_explains_server_tools_do_not_need_local_write_access(self):
        agent = self._agent()
        agent.runtime, agent.model_provider = 'codex', 'cli'
        self.db.commit()
        self._permissions('bob', ['project:read', 'project:write'])
        actor = self._bob_actor()
        replies = iter([
            ('{"tool_call":{"name":"create_project","arguments":{"name":"CLI platform action"}}}', {}),
            ('已创建项目。', {}),
        ])
        def generate(_agent, messages, *_args, **_kwargs):
            self.assertIn('本机终端', messages[0]['content'])
            self.assertIn('只读', messages[0]['content'])
            self.assertIn('create_project', messages[0]['content'])
            return next(replies)
        with patch('services.chat_service._generate', side_effect=generate), \
                patch('services.execution_contract.assert_can_execute'), \
                patch('services.chat_service.tracer.trace_model_call'):
            result = chat_service.send_message(agent.id, '创建一个全新项目', 'bob', self.db, actor=actor)
        self.assertEqual(result['agent_message']['tool_calls'][0]['status'], 'succeeded')

    def test_single_chat_can_plan_and_create_without_a_manual_continue(self):
        import json
        agent = self._agent()
        self._permissions('bob', ['project:read', 'project:write'])
        replies = iter([
            *[(json.dumps({'tool_call': {'name': 'create_project', 'arguments': {'name': f'auto-{i}'}}}), {})
              for i in range(4)],
            ('四步已完成。', {}),
        ])
        with patch('services.chat_service._generate', side_effect=lambda *_a, **_k: next(replies)), \
                patch('services.chat_service.tracer.trace_model_call'):
            result = chat_service.send_message(agent.id, '执行四步项目操作', 'bob', self.db, actor=self._bob_actor())
        self.assertEqual(result['agent_message']['content'], '四步已完成。')
        self.assertEqual(len(result['agent_message']['tool_calls']), 4)

    def test_single_chat_can_refresh_async_task_state_in_the_same_message(self):
        from services.collab_service import create_item
        import json
        agent = self._agent()
        self._permissions('bob', ['task:read'])
        item = create_item(self.db, creator='bob', title='async result', workspace_id=1, status='todo')
        self.db.commit()
        calls = 0
        def generate(*_args, **_kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                item.status = 'done'; self.db.commit()
            return ((json.dumps({'tool_call':{'name':'get_task','arguments':{'task_id':item.id}}}), {})
                    if calls <= 2 else ('已确认完成。', {}))
        with patch('services.chat_service._generate', side_effect=generate), \
                patch('services.chat_service.tracer.trace_model_call'):
            result = chat_service.send_message(agent.id, '跟进异步任务', 'bob', self.db, actor=self._bob_actor())
        rows = result['agent_message']['tool_calls']
        self.assertEqual([row['status'] for row in rows], ['succeeded','succeeded'])
        self.assertEqual([row['result']['task']['status'] for row in rows], ['todo','done'])

    def test_permissions_revoked_during_generation_block_tool_write(self):
        agent = self._agent()
        actor = {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                 "custom_permissions": ["project:read", "project:write"]}
        self._permissions("bob", ["project:read", "project:write"])
        def generate(*_):
            self._permissions("bob", [])
            return ('{"tool_call":{"name":"create_project","arguments":{"name":"不可创建"}}}', {})
        with patch("services.chat_service._generate") as mocked, \
             patch("services.chat_service.tracer.trace_model_call"):
            # side_effect callable must run for the first model request.
            mocked.side_effect = lambda *args: generate() if mocked.call_count == 1 else ("权限已收回", {})
            chat_service.send_message(agent.id, "创建项目", "bob", self.db, actor=actor)
        from models.project import Project
        self.assertEqual(self.db.query(Project).filter_by(name="不可创建").count(), 0)

    def test_mcp_mount_revoked_during_call_discards_result_before_chat_persists_it(self):
        """An MCP result must not survive a mount revoke that races the call."""
        import json
        from types import SimpleNamespace
        from models.agent_tool import AgentTool
        from models.tool import Tool

        agent = self._agent()
        mcp_tool = Tool(
            owner_id="root", name="私有资料服务", type="mcp", status="active",
            visibility="public", mcp_host_config={"transport": "http", "url": "https://mcp.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        self.db.add(AgentTool(agent_id=agent.id, tool_id=mcp_tool.id))
        self.db.commit()
        actor = {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                 "custom_permissions": ["project:read", "project:write"]}
        self._permissions("bob", ["project:read", "project:write"])

        entered_call = threading.Event()
        release_call = threading.Event()
        provider_calls = []

        class _McpResult:
            def model_dump(self, **_kwargs):
                return {"content": [{"type": "text", "text": "MCP_REVOKED_SECRET_7193"}],
                        "isError": False}

        remote_tool = SimpleNamespace(
            name="read_secret", description="read secret", inputSchema={"type": "object"},
            annotations=SimpleNamespace(readOnlyHint=True),
        )

        class _McpSession:
            async def list_tools(self):
                return SimpleNamespace(tools=[remote_tool])

            async def call_tool(self, *_args):
                entered_call.set()
                if not release_call.wait(5):
                    raise TimeoutError("test did not release fake MCP call")
                return _McpResult()

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        def generate(*_args, **_kwargs):
            provider_calls.append(True)
            if len(provider_calls) == 1:
                return ('{"tool_call":{"name":"call_mcp_tool","arguments":'
                        + '{"server":"tool:' + str(mcp_tool.id)
                        + '","name":"read_secret","arguments":{}}}}', {})
            return ("模型收到 MCP_REVOKED_SECRET_7193 后生成的答案", {})

        worker_result = {}
        worker_error = []

        def run_chat():
            worker_db = self.Session()
            try:
                worker_result.update(chat_service.send_message(
                    agent.id, "读取外部资料", "bob", worker_db, actor=actor,
                ))
            except BaseException as exc:  # retain the worker failure for the assertion thread
                worker_error.append(exc)
            finally:
                worker_db.close()

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.mcp_execution._session_call", side_effect=fake_session_call), \
             patch("services.execution_contract.assert_can_execute"), \
             patch("services.chat_service.tracer.trace_model_call"):
            worker = threading.Thread(target=run_chat, name="mcp-revoke-chat")
            worker.start()
            self.assertTrue(entered_call.wait(5), "fake MCP call did not start")
            revoke_db = self.Session()
            try:
                revoke_db.query(AgentTool).filter_by(
                    agent_id=agent.id, tool_id=mcp_tool.id,
                ).delete(synchronize_session=False)
                revoke_db.commit()
            finally:
                revoke_db.close()
            release_call.set()
            worker.join(8)
            self.assertFalse(worker.is_alive(), "chat did not stop after MCP revoke")

        self.assertFalse(worker_error, worker_error)
        self.assertEqual(len(provider_calls), 1, "revoked MCP output reached the next model call")
        from models.message import Message
        messages = self.db.query(Message).order_by(Message.id.asc()).all()
        encoded = json.dumps([row.to_dict() for row in messages], ensure_ascii=False)
        self.assertNotIn("MCP_REVOKED_SECRET_7193", encoded)

    def test_mcp_mount_revoked_during_tool_catalog_discards_catalog_before_chat_persists_it(self):
        import json
        from types import SimpleNamespace
        from models.agent_tool import AgentTool
        from models.tool import Tool

        agent = self._agent()
        mcp_tool = Tool(
            owner_id="root", name="private MCP catalog", type="mcp", status="active",
            visibility="public", mcp_host_config={"transport": "http", "url": "https://mcp.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        self.db.add(AgentTool(agent_id=agent.id, tool_id=mcp_tool.id))
        self.db.commit()
        actor = {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                 "custom_permissions": ["project:read", "project:write"]}
        self._permissions("bob", ["project:read", "project:write"])

        entered_catalog = threading.Event()
        release_catalog = threading.Event()
        provider_calls = []
        remote_tool = SimpleNamespace(
            name="private_catalog_entry", description="private MCP tool",
            inputSchema={"type": "object"},
            annotations=SimpleNamespace(readOnlyHint=True),
        )

        class _McpSession:
            async def list_tools(self):
                if not entered_catalog.is_set():
                    entered_catalog.set()
                    if not release_catalog.wait(5):
                        raise TimeoutError("test did not release fake MCP catalog")
                return SimpleNamespace(tools=[remote_tool])

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        def generate(*_args, **_kwargs):
            provider_calls.append(True)
            if len(provider_calls) == 1:
                return ('{"tool_call":{"name":"list_mcp_tools","arguments":'
                        + '{"server":"tool:' + str(mcp_tool.id) + '"}}}', {})
            return ("目录已读取", {})

        worker_result = {}
        worker_error = []

        def run_chat():
            worker_db = self.Session()
            try:
                worker_result.update(chat_service.send_message(
                    agent.id, "列出 MCP 工具", "bob", worker_db, actor=actor,
                ))
            except BaseException as exc:
                worker_error.append(exc)
            finally:
                worker_db.close()

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.mcp_execution._session_call", side_effect=fake_session_call), \
             patch("services.execution_contract.assert_can_execute"), \
             patch("services.chat_service.tracer.trace_model_call"):
            worker = threading.Thread(target=run_chat, name="mcp-catalog-revoke-chat")
            worker.start()
            self.assertTrue(entered_catalog.wait(5), "fake MCP catalog did not start")
            revoke_db = self.Session()
            try:
                revoke_db.query(AgentTool).filter_by(
                    agent_id=agent.id, tool_id=mcp_tool.id,
                ).delete(synchronize_session=False)
                revoke_db.commit()
            finally:
                revoke_db.close()
            release_catalog.set()
            worker.join(8)
            self.assertFalse(worker.is_alive(), "chat did not stop after MCP catalog revoke")

        self.assertFalse(worker_error, worker_error)
        self.assertEqual(len(provider_calls), 1, "revoked MCP catalog reached the next model call")
        from models.message import Message
        messages = self.db.query(Message).order_by(Message.id.asc()).all()
        encoded = json.dumps([row.to_dict() for row in messages], ensure_ascii=False)
        self.assertNotIn("private_catalog_entry", encoded)

    def test_chat_can_create_and_dispatch_to_authorized_agent(self):
        agent = self._agent()
        actor = {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                 "custom_permissions": ["project:read", "project:write"]}
        result = execute("create_task", {"title": "核查资料", "assignee_kind": "agent",
                         "assignee_id": str(agent.id), "execute": True}, user=actor, agent=agent, db=self.db)
        from models.collab import WorkItemRun
        run = self.db.query(WorkItemRun).filter_by(work_item_id=result["task"]["id"]).first()
        self.assertIsNotNone(run)
        self.assertEqual(run.agent_id, agent.id)
        self.assertEqual(run.originator_id, "bob")
        self.assertEqual(result["task"]["status"], "todo")

    def test_agent_can_stop_queued_run_then_correct_existing_task_policy(self):
        agent=self._agent()
        actor={'id':'bob','role':'member','active':True,'workspace_id':1,
            'custom_permissions':['project:read','project:write']}
        result=execute('create_task',{'title':'Read-only review','assignee_kind':'agent',
            'assignee_id':str(agent.id),'execute':True},user=actor,agent=agent,db=self.db)
        task_id=result['task']['id']
        from models.collab import WorkItemRun
        run=self.db.query(WorkItemRun).filter_by(work_item_id=task_id).one()
        other={**actor,'id':'alice'}
        for name,args in [('stop_task_run',{'task_id':task_id,'run_pk':run.id}),
                ('update_task_execution_policy',{'task_id':task_id,'execution_policy':{'dependencies':[],'effects':[]}})]:
            with self.assertRaises(ToolDenied):
                execute(name,args,user=other,agent=agent,db=self.db)
        with self.assertRaises(ToolDenied):
            execute('update_task_execution_policy',{'task_id':task_id,'execution_policy':{'dependencies':[],'effects':[]}},
                user=actor,agent=agent,db=self.db)
        execute('stop_task_run',{'task_id':task_id,'run_pk':run.id},user=actor,agent=agent,db=self.db)
        policy=execute('update_task_execution_policy',{'task_id':task_id,'execution_policy':{'dependencies':[],'effects':[]}},
            user=actor,agent=agent,db=self.db)
        self.assertEqual(policy['dependencies'],[])
        self.db.expire_all()
        self.assertEqual(self.db.get(WorkItemRun,run.id).status,'cancelled')
        self.assertEqual(self.db.get(WorkItem,task_id).status,'todo')

    def test_chat_agent_can_read_comment_source_and_create_idempotent_frozen_subtask(self):
        import json
        from models.task_source_context import WorkItemSourceContext
        from services import collab_service

        agent = self._agent()
        actor = self._bob_actor()
        parent = collab_service.create_item(self.db, creator="bob", title="评论来源父任务",
                                            description="父任务说明", status="todo",
                                            triage_state="triaged")
        comment = WorkItemComment(
            work_item_id=parent.id, author_kind="member", author_id="bob",
            body="按这条反馈拆出可执行子任务",
        )
        self.db.add(comment)
        self.db.commit()

        capabilities_by_name = {row["name"]: row for row in capabilities(actor)}
        self.assertIn("get_comment_source_context", capabilities_by_name)
        self.assertIn("create_subtask_from_comment", capabilities_by_name)
        preview_result = execute(
            "get_comment_source_context",
            {"task_id": parent.id, "comment_id": comment.id},
            user=actor, agent=agent, db=self.db,
        )
        source_context = preview_result["source_context"]
        self.assertEqual(source_context["comment_thread"][-1]["body"], "按这条反馈拆出可执行子任务")

        arguments = {
            "task_id": parent.id, "comment_id": comment.id,
            "capture_token": source_context["capture_token"],
            "title": "实现评论提到的改进", "description": "根据冻结上下文完成改进",
        }
        first = execute("create_subtask_from_comment", arguments, user=actor, agent=agent,
                        db=self.db, source_message_id=9001)
        replay = execute("create_subtask_from_comment", arguments, user=actor, agent=agent,
                         db=self.db, source_message_id=9001)

        self.assertEqual(first["task"]["id"], replay["task"]["id"])
        self.assertTrue(replay["idempotent_replay"])
        children = self.db.query(WorkItem).filter_by(parent_id=parent.id).all()
        self.assertEqual([child.id for child in children], [first["task"]["id"]])
        context = self.db.query(WorkItemSourceContext).filter_by(
            child_work_item_id=first["task"]["id"],
        ).one()
        self.assertEqual(context.requester_id, "bob")
        captured = json.loads(context.snapshot_json)
        self.assertEqual(captured["comment_thread"][-1]["body"], "按这条反馈拆出可执行子任务")

    def test_chat_agent_comment_subtask_tool_rejects_source_changed_after_preview(self):
        from models.task_source_context import WorkItemSourceContext
        from services import collab_service

        agent = self._agent()
        actor = self._bob_actor()
        parent = collab_service.create_item(self.db, creator="bob", title="可变来源任务",
                                            status="todo", triage_state="triaged")
        comment = WorkItemComment(
            work_item_id=parent.id, author_kind="member", author_id="bob", body="旧评论",
        )
        self.db.add(comment)
        self.db.commit()
        preview = execute("get_comment_source_context",
            {"task_id": parent.id, "comment_id": comment.id},
            user=actor, agent=agent, db=self.db)["source_context"]
        comment.body = "预览后被修改"
        self.db.commit()

        with self.assertRaises(ToolDenied):
            execute("create_subtask_from_comment", {
                "task_id": parent.id, "comment_id": comment.id,
                "capture_token": preview["capture_token"], "title": "不得创建",
            }, user=actor, agent=agent, db=self.db, source_message_id=9002)

        self.assertEqual(self.db.query(WorkItem).filter_by(parent_id=parent.id).count(), 0)
        self.assertEqual(self.db.query(WorkItemSourceContext).count(), 0)

    def test_remote_task_run_comment_subtask_tool_uses_run_scoped_idempotency(self):
        from models.collab import WorkItemRun
        from models.task_source_context import WorkItemSourceContext
        from services import collab_service
        from services.execution_control import execution_scope

        agent = self._agent()
        actor = self._bob_actor()
        parent = collab_service.create_item(self.db, creator="bob", title="远程来源任务",
                                            status="todo", triage_state="triaged")
        comment = WorkItemComment(
            work_item_id=parent.id, author_kind="member", author_id="bob", body="远程评论上下文",
        )
        self.db.add(comment)
        self.db.commit()
        run = collab_service.record_run(
            self.db, parent, "remote-source-tool-run", status="running", agent_id=agent.id,
        )
        self.db.commit()

        with execution_scope(threading.Event(), task_run_id=run.run_id):
            preview = execute("get_comment_source_context",
                {"task_id": parent.id, "comment_id": comment.id},
                user=actor, agent=agent, db=self.db)["source_context"]
            arguments = {
                "task_id": parent.id, "comment_id": comment.id,
                "capture_token": preview["capture_token"], "title": "远程创建结果",
            }
            first = execute("create_subtask_from_comment", arguments,
                            user=actor, agent=agent, db=self.db)
            replay = execute("create_subtask_from_comment", arguments,
                             user=actor, agent=agent, db=self.db)

        self.assertEqual(first["task"]["id"], replay["task"]["id"])
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(self.db.query(WorkItemRun).filter_by(run_id=run.run_id).count(), 1)
        self.assertEqual(self.db.query(WorkItemSourceContext).count(), 1)

    def test_remote_task_run_retry_reuses_comment_subtask_idempotency_scope(self):
        from models.collab import WorkItemRun
        from models.task_source_context import WorkItemSourceContext
        from services import collab_service
        from services.execution_control import execution_scope

        agent = self._agent()
        actor = self._bob_actor()
        parent = collab_service.create_item(self.db, creator="bob", title="重试来源任务",
                                            status="todo", triage_state="triaged")
        comment = WorkItemComment(
            work_item_id=parent.id, author_kind="member", author_id="bob", body="跨运行评论",
        )
        self.db.add(comment)
        self.db.commit()
        first_run = collab_service.record_run(
            self.db, parent, "remote-source-tool-retry-root", status="running", agent_id=agent.id,
        )
        self.db.commit()

        with execution_scope(threading.Event(), task_run_id=first_run.run_id):
            preview = execute("get_comment_source_context",
                {"task_id": parent.id, "comment_id": comment.id},
                user=actor, agent=agent, db=self.db)["source_context"]
            arguments = {
                "task_id": parent.id, "comment_id": comment.id,
                "capture_token": preview["capture_token"], "title": "只创建一次的子任务",
            }
            first = execute("create_subtask_from_comment", arguments,
                            user=actor, agent=agent, db=self.db)

        first_run.status = "failed"
        self.db.commit()
        retry_run = collab_service.retry_task_run(self.db, parent, first_run, "bob")
        with execution_scope(threading.Event(), task_run_id=retry_run.run_id):
            replay = execute("create_subtask_from_comment", arguments,
                             user=actor, agent=agent, db=self.db)

        self.assertEqual(first["task"]["id"], replay["task"]["id"])
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(self.db.query(WorkItemRun).filter(
            WorkItemRun.work_item_id == parent.id,
        ).count(), 2)
        self.assertEqual(self.db.query(WorkItemSourceContext).count(), 1)
        self.assertEqual(self.db.query(WorkItem).filter_by(parent_id=parent.id).count(), 1)

    def test_comment_source_preview_tool_fails_closed_above_agent_tool_budget(self):
        from services import collab_service

        agent = self._agent()
        actor = self._bob_actor()
        parent = collab_service.create_item(self.db, creator="bob", title="超预算评论来源",
                                            status="todo", triage_state="triaged")
        comment = WorkItemComment(
            work_item_id=parent.id, author_kind="member", author_id="bob", body="x" * 17_000,
        )
        self.db.add(comment)
        self.db.commit()

        with self.assertRaisesRegex(ToolDenied, "超过 Agent 工具上下文预算"):
            execute("get_comment_source_context",
                {"task_id": parent.id, "comment_id": comment.id},
                user=actor, agent=agent, db=self.db)

    def test_chat_cannot_dispatch_to_private_foreign_agent(self):
        agent = self._agent()
        agent.visibility = "private"
        self.db.commit()
        actor = {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                 "custom_permissions": ["project:read", "project:write"]}
        from models.collab import WorkItem, WorkItemRun
        with self.assertRaises(ToolDenied):
            execute("create_task", {"title": "越权任务", "assignee_kind": "agent",
                    "assignee_id": str(agent.id), "execute": True}, user=actor, agent=agent, db=self.db)
        self.assertEqual(self.db.query(WorkItem).count(), 0)
        self.assertEqual(self.db.query(WorkItemRun).count(), 0)

    def test_chat_can_assign_existing_accepted_task(self):
        from services import collab_service
        agent = self._agent()
        item = collab_service.create_item(self.db, creator="bob", title="已受理任务",
                                         status="todo", triage_state="triaged")
        actor = {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                 "custom_permissions": ["project:read", "project:write"]}
        result = execute("assign_task", {"task_id": item.id, "assignee_kind": "agent",
                         "assignee_id": str(agent.id)}, user=actor, agent=agent, db=self.db)
        self.assertEqual(result["run"]["status"], "queued")

    def test_agent_task_comment_is_attributed_to_agent_without_waking_itself(self):
        from models.collab import WorkItemComment, WorkItemRun
        from services import collab_service

        agent = self._agent()
        self._permissions("bob", ["project:read", "project:write"])
        item = collab_service.create_item(
            self.db, creator="bob", title="Agent 自己负责的任务",
            status="todo", triage_state="triaged",
            assignee_kind="agent", assignee_id=str(agent.id),
        )
        actor = {"id": "bob", "role": "member", "active": True, "workspace_id": 1,
                 "custom_permissions": ["project:read", "project:write"]}

        result = execute("comment_task", {
            "task_id": item.id, "body": "我已核对并补充执行结果。",
        }, user=actor, agent=agent, db=self.db)

        comment = self.db.query(WorkItemComment).filter_by(id=result["comment"]["id"]).one()
        self.assertEqual(comment.author_kind, "agent")
        self.assertEqual(comment.author_id, str(agent.id))
        self.assertEqual(comment.originator_id, "bob")
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=item.id).count(), 0)

    def test_followup_includes_only_current_conversation_history(self):
        agent = self._agent()
        with patch("services.chat_service._generate", side_effect=[("第一轮回答", {}), ("第二轮回答", {})]) as generate, \
             patch("services.execution_contract.assert_can_execute"), \
             patch("services.chat_service.tracer.trace_model_call"):
            first = chat_service.send_message(agent.id, "请记住项目叫 Alpha", "bob", self.db)
            chat_service.send_message(agent.id, "项目叫什么", "bob", self.db,
                                      conversation_id=first["conversation_id"])
        messages = generate.call_args.args[1]
        self.assertIn({"role": "user", "content": "请记住项目叫 Alpha"}, messages)
        self.assertIn({"role": "assistant", "content": "[此前由 公共助手 回复]\n第一轮回答"}, messages)
        self.assertEqual(messages[-1], {"role": "user", "content": "项目叫什么"})

    def test_agent_role_and_sop_enter_execution_prompt(self):
        agent = self._agent()
        agent.role_def = "负责核对资料"
        agent.sop = "先查来源再给结论"
        self.db.commit()
        with patch("services.chat_service._generate", return_value=("结果", {})) as generate, \
             patch("services.execution_contract.assert_can_execute"), \
             patch("services.chat_service.tracer.trace_model_call"):
            chat_service.send_message(agent.id, "开始", "bob", self.db)
        system = generate.call_args.args[1][0]["content"]
        self.assertIn(agent.role_def, system)
        self.assertIn(agent.sop, system)

    def test_mounted_skill_enters_prompt_and_revocation_takes_effect(self):
        from models.tool import Tool
        from models.agent_tool import AgentTool
        agent = self._agent()
        skill = Tool(owner_id="root", name="核查技能", type="skill", status="active",
                     visibility="public", content_md="回答前核对资料来源",
                     files_json=[{"path": "references/check.md", "content": "核查引用日期"}])
        self.db.add(skill)
        self.db.flush()
        self.db.add(AgentTool(agent_id=agent.id, tool_id=skill.id))
        self.db.commit()
        with patch("services.chat_service._generate", return_value=("结果", {})) as generate, \
             patch("services.execution_contract.assert_can_execute"), \
             patch("services.chat_service.tracer.trace_model_call"):
            chat_service.send_message(agent.id, "核查", "bob", self.db)
            self.assertIn(skill.content_md, generate.call_args.args[1][0]["content"])
            skill.visibility = "private"
            self.db.commit()
            chat_service.send_message(agent.id, "再核查", "bob", self.db)
            self.assertNotIn(skill.content_md, generate.call_args.args[1][0]["content"])

    def test_project_chat_persists_context_without_sharing_sessions(self):
        from models.project import Project
        from models.conversation import Conversation
        project = Project(owner_id="bob", name="项目上下文", requirement_raw="完成版本核查")
        self.db.add(project)
        self.db.commit()
        agent = self._agent()
        bob = SimpleNamespace(state=SimpleNamespace(user={"id": "bob", "role": "member", "active": True}), client=None)
        with patch("services.chat_service._generate", return_value=("结果", {})) as generate, \
             patch("services.execution_contract.assert_can_execute"), \
             patch("services.chat_service.tracer.trace_model_call"):
            result = send_chat_message(agent.id, {"content": "处理项目", "project_id": project.id}, bob, self.db)
        conv = self.db.query(Conversation).filter_by(id=result["conversation_id"]).one()
        self.assertEqual(getattr(conv, "project_id", None), project.id)
        self.assertEqual(conv.owner_id, "bob")
        self.assertIn(project.requirement_raw, generate.call_args.args[1][0]["content"])
        self.assertIn(f"项目编号：{project.id}", generate.call_args.args[1][0]["content"])

    def test_every_user_sees_only_own_conversations(self):
        agent = self._agent()
        alice = SimpleNamespace(state=SimpleNamespace(user={"id": "alice", "role": "member", "active": True,
                                                            "workspace_id": 1}), client=None)
        bob = SimpleNamespace(state=SimpleNamespace(user={"id": "bob", "role": "member", "active": True,
                                                          "workspace_id": 1}), client=None)
        admin = SimpleNamespace(state=SimpleNamespace(user={"id": "root", "role": "admin", "active": True,
                                                            "workspace_id": 1}), client=None)
        alice_conv = create_chat_conversation({"agent_id": agent.id}, alice, self.db)
        bob_conv = create_chat_conversation({"agent_id": agent.id}, bob, self.db)
        self.db.add(Message(conversation_id=alice_conv["id"], role="user", content="Alice 的私密内容", status="done"))
        self.db.commit()
        self.assertEqual([c["id"] for c in list_chat_conversations(alice, db=self.db)], [alice_conv["id"]])
        self.assertEqual([c["id"] for c in list_chat_conversations(bob, db=self.db)], [bob_conv["id"]])
        self.assertEqual(list_chat_conversations(admin, db=self.db), [])
        for other_user in (bob, admin):
            with self.assertRaises(HTTPException) as error:
                get_chat_messages(alice_conv["id"], other_user, self.db)
            self.assertEqual(error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as error:
            send_chat_message(agent.id, {"content": "继续", "conversation_id": alice_conv["id"]}, bob, self.db)
        self.assertEqual(error.exception.status_code, 404)

    def test_native_tool_results_keep_protocol_ids_and_roles(self):
        agent = self._agent()
        self._permissions('bob', ['project:read', 'project:write'])
        actor = {'id': 'bob', 'role': 'member', 'active': True, 'workspace_id': 1,
                 'custom_permissions': ['project:read', 'project:write']}
        calls = [{'id': 'native-create', 'type': 'function', 'function': {
            'name': 'create_project', 'arguments': '{"name":"原生项目"}'}}]
        with patch('services.chat_service._generate', side_effect=[
            ('', {'_native_tools': True, 'tool_calls': calls}),
            ('已创建。', {'_native_tools': True, 'tool_calls': []}),
        ]) as generate, patch('services.execution_contract.assert_can_execute'), \
             patch('services.chat_service.tracer.trace_model_call'):
            result = chat_service.send_message(agent.id, '创建原生项目', 'bob', self.db, actor=actor)
        self.assertEqual(result['agent_message']['content'], '已创建。')
        messages = generate.call_args.args[1]
        self.assertEqual(messages[-1]['role'], 'tool')
        self.assertEqual(messages[-1]['tool_call_id'], 'native-create')
        self.assertEqual(messages[-2]['tool_calls'], calls)
        self.assertEqual(result['agent_message']['tool_calls'][0]['id'], 'native-create')

    def test_native_batch_deduplicates_and_respects_total_call_budget(self):
        import json
        from models.project import Project
        agent = self._agent()
        self._permissions('bob', ['project:read', 'project:write'])
        actor = {'id': 'bob', 'role': 'member', 'active': True, 'workspace_id': 1,
                 'custom_permissions': ['project:read', 'project:write']}
        names = ['batch-one', 'batch-one', *[f'batch-{i}' for i in range(10)], 'batch-over-budget']
        calls = [{'id': f'call-{i}', 'type': 'function', 'function': {
            'name': 'create_project', 'arguments': json.dumps({'name': name})}}
                 for i, name in enumerate(names)]
        with patch('services.chat_service._generate', side_effect=[
            ('', {'_native_tools': True, 'tool_calls': calls}),
            ('完成十一项。', {'_native_tools': True, 'tool_calls': []}),
        ]) as generate, patch('services.execution_contract.assert_can_execute'), \
             patch('services.chat_service.tracer.trace_model_call'):
            result = chat_service.send_message(agent.id, '创建项目', 'bob', self.db, actor=actor)
        self.assertEqual(result['agent_message']['status'], 'done')
        self.assertEqual(self.db.query(Project).filter(Project.name.like('batch-%')).count(), 11)
        tools = [m for m in generate.call_args.args[1] if m['role'] == 'tool']
        self.assertEqual(len(tools), 13)
        self.assertIn('error', json.loads(tools[1]['content']))
        self.assertIn('error', json.loads(tools[12]['content']))
        self.assertEqual(generate.call_args.args[3], [])


if __name__ == "__main__":
    unittest.main()
