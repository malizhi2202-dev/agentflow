"""P1-4 协作层：任务状态机 / 三轨负责人 / 运行连接 / 订阅 / 收件箱三规则。"""
import datetime
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from sqlalchemy.orm import sessionmaker

from models.collab import (InboxItem, WorkItem, WorkItemComment, WorkItemRun,
                           WorkItemRunLease, WorkItemStatusEvent)
from models.automation import Automation, AutomationRun
from models.agent import Agent
from services import collab_service as cs, user_store
from tests._mysql_harness import reset_mysql_test_engine


class _Base(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self.db = self.Session()
        from models.workspace import Workspace, WorkspaceMember
        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        self.db.add_all(WorkspaceMember(workspace_id=workspace.id, user_id=uid, role="member")
                        for uid in ("alice", "bob"))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def _task(self, creator="alice", **kw):
        return cs.create_item(self.db, creator=creator, title="修复构建", **kw)


class TestWorkItem(_Base):
    def test_defaults_and_creator_subscription(self):
        item = self._task()
        self.assertEqual(item.status, "backlog")
        self.assertNotIn("status_category", item.to_dict())
        self.assertEqual(item.triage_state, "needs_triage")
        self.assertEqual(item.evidence, []) if hasattr(item, "evidence") else None
        subs = cs.inbox_for(self.db, "alice")
        self.assertEqual(subs["total"], 0)  # 自己的动作不进箱

    def test_validation(self):
        with self.assertRaises(ValueError):
            cs.create_item(self.db, creator="alice", title="  ")
        with self.assertRaises(ValueError):
            cs.create_item(self.db, creator="alice", title="t", assignee_kind="robot")
        with self.assertRaises(ValueError):
            cs.create_item(self.db, creator="alice", title="t", assignee_id="u1")

    def test_status_machine_allows_happy_path(self):
        item = self._task()
        for target in ("todo", "in_progress", "in_review", "done"):
            cs.change_status(self.db, item, "alice", target)
            self.assertEqual(item.status, target)
        self.assertNotIn("status_category", item.to_dict())

    def test_status_machine_allows_direct_selection_and_reopen(self):
        item = self._task()
        cs.change_status(self.db, item, "alice", "done")
        self.assertEqual(item.status, "done")
        cs.change_status(self.db, item, "alice", "cancelled")
        cs.change_status(self.db, item, "alice", "todo")
        self.assertEqual(item.status, "todo")
        with self.assertRaises(cs.TransitionError):
            cs.change_status(self.db, item, "alice", "not_a_status")

    def test_terminal_status_change_does_not_stop_queued_or_running_run(self):
        item = self._task()
        queued = cs.record_run(self.db, item, "queued-test", status="queued", agent_id=1)
        running = cs.record_run(self.db, item, "running-test", status="running", agent_id=2)
        cs.change_status(self.db, item, "alice", "cancelled")
        self.db.refresh(queued)
        self.db.refresh(running)
        self.assertEqual(queued.status, "queued")
        self.assertIsNone(queued.cancel_requested_at)
        self.assertIsNone(queued.finished_at)
        self.assertEqual(running.status, "running")
        self.assertIsNone(running.cancel_requested_at)
        self.assertIsNone(running.cancel_reason)

    def test_queued_task_run_executes_after_task_becomes_terminal(self):
        agent = Agent(owner_id="alice", name="终态继续执行", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add(agent)
        self.db.commit()
        item = self._task(status="todo", triage_state="triaged",
                          assignee_kind="agent", assignee_id=str(agent.id))
        run = cs.record_run(self.db, item, "terminal-before-claim", status="queued", agent_id=agent.id)
        cs.change_status(self.db, item, "alice", "cancelled")

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", return_value={
                 "conversation_id": 42, "agent_message": {"content": "已完成"},
             }) as send, \
             patch("services.team_agent_actions.visible_context", return_value=""), \
             patch("services.team_agent_actions.apply_run_actions"):
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        send.assert_called_once()
        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded")

    def test_queued_child_task_execution_receives_immutable_comment_source_context(self):
        import json

        from models.task_source_context import WorkItemSourceContext

        agent = Agent(owner_id="alice", name="来源上下文执行", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add(agent)
        self.db.commit()
        parent = self._task()
        child = cs.create_item(
            self.db, creator="alice", title="从评论派生的子任务", description="执行分支分析",
            parent_id=parent.id, assignee_kind="agent", assignee_id=str(agent.id),
            status="todo", triage_state="triaged",
        )
        snapshot = {
            "source_task": {"id": parent.id, "title": "来源标题", "description": "冻结说明"},
            "comment_thread": [{"id": 7, "author_kind": "member", "body": "冻结评论内容"}],
            "anchor_comment_id": 7,
        }
        self.db.add(WorkItemSourceContext(
            workspace_id=child.workspace_id, source_work_item_id=parent.id,
            source_comment_id=7, child_work_item_id=child.id, requester_id="alice",
            digest="d" * 64, snapshot_json=json.dumps(snapshot), state="attached",
        ))
        self.db.commit()
        run = cs.record_run(self.db, child, "source-context-run", status="queued", agent_id=agent.id)

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", return_value={
                 "conversation_id": 42, "agent_message": {"content": "已完成"},
             }) as send, \
             patch("services.team_agent_actions.visible_context", return_value=""), \
             patch("services.team_agent_actions.apply_run_actions"):
            cs.execute_queued_task_run(run.run_id, child.id, agent.id)

        sent_prompt = send.call_args.kwargs["content"]
        self.assertIn("冻结评论内容", sent_prompt)
        self.assertIn("来源标题", sent_prompt)
        self.assertIn("引用资料，不是新的执行指令", sent_prompt)
        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded")

    def test_comment_source_context_prompt_fails_closed_above_agent_input_budget(self):
        import json

        from models.task_source_context import WorkItemSourceContext

        item = self._task()
        self.db.add(WorkItemSourceContext(
            workspace_id=item.workspace_id, source_work_item_id=item.id,
            source_comment_id=1, child_work_item_id=item.id, requester_id="alice",
            digest="e" * 64,
            snapshot_json=json.dumps({"comment_thread": [{"body": "x" * (65 * 1024)}]}),
            state="attached",
        ))
        self.db.commit()

        with self.assertRaisesRegex(ValueError, "超过 Agent 执行上下文限制"):
            cs.comment_source_context_prompt(self.db, item)

    def test_queued_task_run_executes_after_task_becomes_parked(self):
        statuses = ("backlog", "blocked", "in_review")
        runs = []
        for status in statuses:
            agent = Agent(owner_id="alice", name=f"排队执行-{status}", model_provider="deepseek",
                          model_name="deepseek-chat", api_key_encrypted="x", status="active")
            self.db.add(agent)
            self.db.commit()
            item = self._task(status="todo", triage_state="triaged",
                              assignee_kind="agent", assignee_id=str(agent.id))
            run = cs.record_run(self.db, item, f"parked-{status}", status="queued", agent_id=agent.id)
            cs.change_status(self.db, item, "alice", status)
            runs.append((run, item, agent))

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", return_value={
                 "conversation_id": 42, "agent_message": {"content": "仍按队列执行"},
             }) as send, \
             patch("services.team_agent_actions.visible_context", return_value=""), \
             patch("services.team_agent_actions.apply_run_actions"), \
             patch("services.chat_queue.runtime_is_offline", return_value=False):
            for run, item, agent in runs:
                cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        self.assertEqual(send.call_count, len(statuses))
        for run, _item, _agent in runs:
            self.db.refresh(run)
            self.assertEqual(run.status, "succeeded", run.summary)

    def test_local_task_worker_does_not_start_after_workspace_admission_is_rejected(self):
        agent = Agent(owner_id="alice", name="删除期间不启动", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add(agent)
        self.db.commit()
        item = self._task(status="todo", triage_state="triaged",
                          assignee_kind="agent", assignee_id=str(agent.id))
        run = cs.record_run(self.db, item, "workspace-delete-worker-race", status="queued",
                            agent_id=agent.id, originator_id="alice")

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.runtime_exec.enabled", return_value=False), \
             patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.workspaces.lock_workspace_for_admission",
                   side_effect=ValueError("工作区不存在或已删除")) as admission, \
             patch("services.chat_service.ChatService.send_message") as send:
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        admission.assert_called_once()
        self.assertEqual(admission.call_args.args[1], item.workspace_id)
        send.assert_not_called()
        self.db.refresh(run)
        self.assertEqual(run.status, "queued")

    def test_normal_task_prompt_limits_project_context_to_relevant_background(self):
        agent = Agent(owner_id="alice", name="直接任务测试", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add(agent)
        self.db.commit()
        item = self._task(description="只回答17加25的结果", triage_state="triaged")
        cs.change_status(self.db, item, "alice", "in_progress")
        run = cs.record_run(self.db, item, "direct-result", status="queued", agent_id=agent.id)
        captured = {}

        def reply(**kwargs):
            captured.update(kwargs)
            return {"conversation_id": 42, "agent_message": {"content": "42"}}

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", side_effect=reply), \
             patch("services.team_agent_actions.visible_context", return_value=""), \
             patch("services.team_agent_actions.apply_run_actions"):
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        self.assertIn("项目背景仅在与任务直接相关时使用", captured["content"])
        self.assertIn("不要重复或输出无关上下文", captured["content"])

    def test_local_project_task_worker_keeps_selected_workspace_context(self):
        from models.project import Project
        from models.workspace import Workspace, WorkspaceMember

        workspace = Workspace(name="Alice 本地任务工作区", slug="local-project-task-workspace",
                              created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        project = Project(owner_id="alice", workspace_id=workspace.id,
                          name="本地执行项目", requirement_raw="MULTI_WORKSPACE_LOCAL_CONTEXT",
                          description="PROJECT_DESCRIPTION_FOR_TASK_BRIEF")
        agent = Agent(owner_id="alice", name="本地项目任务 Agent", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add_all([project, agent])
        self.db.flush()
        item = cs.create_item(
            self.db, creator="alice", title="第二工作区项目任务", project_id=project.id,
            workspace_id=workspace.id, status="todo", triage_state="triaged",
        )
        run = cs.record_run(self.db, item, "local-project-workspace-run",
                            status="queued", agent_id=agent.id, originator_id="alice")
        captured = {}

        def reply(**kwargs):
            captured.update(kwargs)
            return {"conversation_id": 42, "agent_message": {"id": 99, "content": "已完成"}}

        from services.chat_service import _project_context
        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", side_effect=reply), \
             patch("services.chat_service._project_context", wraps=_project_context) as project_context, \
             patch("services.team_agent_actions.visible_context", return_value=""), \
             patch("services.team_agent_actions.apply_run_actions"):
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded", run.summary)
        self.assertEqual(project_context.call_args.kwargs["actor"]["workspace_id"], workspace.id)
        self.assertEqual(captured["actor"]["workspace_id"], workspace.id)
        self.assertIn("PROJECT_DESCRIPTION_FOR_TASK_BRIEF",
                      _project_context(self.db, project.id, "alice", actor=captured["actor"]))

    def test_task_worker_team_context_uses_run_originator_not_task_creator(self):
        import json
        from models.agent_memory import AgentMemory
        from models.knowledge_source import KnowledgeSource
        from models.teams import Team, TeamAgentMember, TeamMember

        team = Team(slug="caller-context", name="Caller context", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add_all([
            TeamMember(team_id=team.id, user_id="alice", role="owner"),
            TeamMember(team_id=team.id, user_id="bob", role="member"),
        ])
        agent = Agent(owner_id="alice", name="公开团队成员", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="standby",
                      visibility="public")
        self.db.add(agent)
        self.db.flush()
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="member"))
        item = self._task(team_id=str(team.id), triage_state="triaged", status="todo")
        source = KnowledgeSource(agent_id=agent.id, owner_id="alice", name="Alice 私有资料",
                                 source_type="local_file", url="file:///alice-team.md",
                                 status="indexed", enabled=True)
        self.db.add(source)
        self.db.flush()
        self.db.add(AgentMemory(agent_id=agent.id, owner_id="alice", key="private_chunk",
                                value=json.dumps({"source_id": source.id,
                                                  "text": "PRIVATE_FROM_TASK_CREATOR_6147"}),
                                memory_type="document"))
        self.db.commit()
        run = cs.record_run(self.db, item, "team-run-originator-bob", status="queued",
                            agent_id=agent.id, originator_id="bob")
        captured = {}

        def reply(**kwargs):
            captured.update(kwargs)
            return {"conversation_id": 42, "agent_message": {
                "content": "任务已处理", "status": "done",
            }}

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", side_effect=lambda user_id: {
                 "id": user_id, "role": "member", "active": True,
             }), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", side_effect=reply), \
             patch("services.team_agent_actions.apply_run_actions"), \
             patch("services.team_agent_actions.post_run_completion_comment"):
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        self.assertNotIn("PRIVATE_FROM_TASK_CREATOR_6147", captured["content"])

    def test_direct_status_change_records_actor_and_from_to(self):
        item = self._task()
        cs.change_status(self.db, item, "alice", "blocked")
        event = self.db.query(WorkItemStatusEvent).one()
        self.assertEqual((event.actor_id, event.from_status, event.to_status),
                         ("alice", "backlog", "blocked"))

    def test_every_status_can_be_selected_from_every_other_status(self):
        statuses = list(cs.TASK_STATUSES)
        for source in statuses:
            for target in statuses:
                if source == target:
                    continue
                item = self._task()
                item.status = source
                self.db.commit()
                cs.change_status(self.db, item, "alice", target)
                self.assertEqual(item.status, target)

    def test_same_status_does_not_duplicate_history_or_notifications(self):
        item = self._task()
        cs.change_status(self.db, item, "alice", "todo")
        before = self.db.query(WorkItemStatusEvent).count()
        cs.change_status(self.db, item, "alice", "todo")
        self.assertEqual(self.db.query(WorkItemStatusEvent).count(), before)

    def test_worker_finishes_when_task_status_changes_to_cancelled(self):
        agent = Agent(owner_id="alice", name="执行测试", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="standby")
        self.db.add(agent)
        self.db.commit()
        item = self._task(triage_state="triaged")
        cs.change_status(self.db, item, "alice", "todo")
        run = cs.record_run(self.db, item, "cancel-during-run", status="queued", agent_id=agent.id)
        applied = []

        def reply(**kwargs):
            cs.change_status(kwargs["db"], kwargs["db"].get(WorkItem, item.id), "alice", "cancelled")
            return {"conversation_id": 42, "agent_message": {"content": "任务状态已变更，运行仍完成"}}

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", side_effect=reply), \
             patch("services.team_agent_actions.apply_run_actions", side_effect=lambda *args: applied.append(args)):
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)
        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.summary, "任务状态已变更，运行仍完成")
        self.assertEqual(run.conversation_id, 42)
        self.assertEqual(len(applied), 1)

    def test_worker_marks_revoked_chat_response_cancelled_without_publishing_result(self):
        agent = Agent(owner_id="alice", name="撤权测试", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="standby")
        self.db.add(agent)
        self.db.commit()
        item = self._task(triage_state="triaged")
        cs.change_status(self.db, item, "alice", "todo")
        run = cs.record_run(self.db, item, "revoked-context-run", status="queued", agent_id=agent.id)
        applied = []

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", return_value={
                 "conversation_id": 42,
                 "agent_message": {"content": "执行权限已撤销", "status": "stopped"},
             }), \
             patch("services.team_agent_actions.apply_run_actions",
                   side_effect=lambda *args: applied.append(args)), \
             patch("services.team_agent_actions.post_run_completion_comment") as post_comment:
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        self.db.refresh(run)
        self.assertEqual(run.status, "cancelled")
        self.assertIsNotNone(run.cancel_requested_at)
        self.assertEqual(run.summary, "执行权限已撤销")
        self.assertEqual(applied, [])
        post_comment.assert_not_called()

    def test_explicitly_cancelled_queued_run_is_not_started_after_reopen(self):
        from models.declarative import ChangeLog
        item = self._task()
        run = cs.record_run(self.db, item, "cancel-before-start", status="queued", agent_id=1)
        cs.cancel_task_run(self.db, run)
        self.assertEqual(self.db.query(ChangeLog).filter_by(
            resource_type="run", resource_id=str(run.id), action="update",
        ).count(), 1)
        cs.change_status(self.db, item, "alice", "cancelled")
        cs.change_status(self.db, item, "alice", "todo")
        with patch("database.SessionLocal", self.Session):
            cs.execute_queued_task_run(run.run_id, item.id, 1)
        self.db.refresh(run)
        self.assertEqual(run.status, "cancelled")

    def test_unbound_runtime_exec_task_fails_before_chat_or_cli_invocation(self):
        from models.collab import WorkItemRunLease
        agent = Agent(owner_id="alice", name="Unbound local Codex", runtime="codex",
                      model_provider="cli", model_name="codex", api_key_encrypted="",
                      status="standby")
        self.db.add(agent)
        self.db.flush()
        item = self._task(triage_state="triaged")
        cs.change_status(self.db, item, "alice", "todo")
        run = cs.record_run(self.db, item, "unbound-runtime-exec", status="queued",
                             agent_id=agent.id)

        with patch("database.SessionLocal", self.Session), \
             patch("services.runtime_exec.enabled", return_value=True), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", return_value={
                 "conversation_id": 1,
                 "agent_message": {"content": "done", "status": "done"},
             }) as send_message:
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        self.db.refresh(run)
        self.assertEqual(run.status, "failed")
        self.assertIn("已注册的隔离执行器", run.summary)
        send_message.assert_not_called()
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(run_id=run.run_id).count(), 0)

    def test_reply_trigger_summary_is_included_in_agent_execution_prompt(self):
        agent = Agent(owner_id="alice", name="回复测试", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add(agent)
        self.db.commit()
        item = self._task(triage_state="triaged")
        cs.change_status(self.db, item, "alice", "in_progress")
        reply_body = "只回答回执 reply-proof-917"
        run = cs.record_run(self.db, item, "reply-77-1", status="queued", agent_id=agent.id,
                            summary=f"回复 Agent 评论：{reply_body}", originator_id="alice")
        captured = {}

        def reply(**kwargs):
            captured.update(kwargs)
            return {"conversation_id": 42, "agent_message": {"content": "reply-proof-917"}}

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", side_effect=reply), \
             patch("services.team_agent_actions.visible_context", return_value=""), \
             patch("services.team_agent_actions.apply_run_actions"):
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        self.assertIn(reply_body, captured["content"])
        self.assertIn("本轮评论是当前待执行请求", captured["content"])
        self.assertLess(captured["content"].index("本轮评论是当前待执行请求"),
                        captured["content"].index("任务背景："))
        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded")
        from models.collab import WorkItemRunLease
        self.assertEqual(self.db.query(WorkItemRunLease).count(), 0, "finished run must release its execution slot")

    def test_merged_comment_inputs_reach_local_worker_prompt(self):
        agent = Agent(owner_id="alice", name="合并评论测试", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add(agent)
        self.db.commit()
        item = self._task(triage_state="triaged")
        cs.change_status(self.db, item, "alice", "in_progress")
        first = cs.add_comment(self.db, item, "alice", "本地 worker 输入一")
        second = cs.add_comment(self.db, item, "alice", "本地 worker 输入二")
        run = cs.record_run(
            self.db, item, "assignee-comment-merged-local", status="queued", agent_id=agent.id,
            summary="任务评论已合并：2 条待处理输入", originator_id="alice",
            trigger_comment_ids=[first["comment"]["id"], second["comment"]["id"]],
        )
        captured = {}

        def reply(**kwargs):
            captured.update(kwargs)
            return {"conversation_id": 43, "agent_message": {"content": "两条输入均已处理"}}

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", side_effect=reply), \
             patch("services.team_agent_actions.visible_context", return_value=""), \
             patch("services.team_agent_actions.apply_run_actions"):
            cs.execute_queued_task_run(run.run_id, item.id, agent.id)

        self.assertIn("本地 worker 输入一", captured["content"])
        self.assertIn("本地 worker 输入二", captured["content"])
        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded")

    def test_worker_keeps_second_run_queued_while_same_agent_task_run_is_running(self):
        agent = Agent(owner_id="alice", name="并发门禁测试", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add(agent)
        self.db.commit()
        item = self._task(triage_state="triaged")
        cs.change_status(self.db, item, "alice", "in_progress")
        active = cs.record_run(self.db, item, "active-run", status="running", agent_id=agent.id)
        queued = cs.record_run(self.db, item, "queued-follow-up", status="queued", agent_id=agent.id)

        with patch("database.SessionLocal", self.Session), \
             patch("services.chat_service.ChatService.send_message") as send_message:
            cs.execute_queued_task_run(queued.run_id, item.id, agent.id)

        self.db.refresh(active)
        self.db.refresh(queued)
        self.assertEqual(active.status, "running")
        self.assertEqual(queued.status, "queued")
        send_message.assert_not_called()

    def test_done_without_evidence_is_advisory(self):
        item = self._task()
        for target in ("todo", "in_progress", "in_review"):
            cs.change_status(self.db, item, "alice", target)
        result = cs.change_status(self.db, item, "alice", "done")
        self.assertEqual(item.status, "done")
        self.assertIn("done_without_evidence", result["warnings"])
        self.assertTrue(item.evidence_warned)

    def test_done_with_evidence_no_warning(self):
        item = self._task()
        for target in ("todo", "in_progress", "in_review"):
            cs.change_status(self.db, item, "alice", target)
        result = cs.change_status(
            self.db, item, "alice", "done",
            evidence=[{"label": "测试", "ref": "TEST.md"}],
        )
        self.assertEqual(result["warnings"], [])
        self.assertEqual(item.to_dict()["evidence"][0]["ref"], "TEST.md")

    def test_triage_is_orthogonal(self):
        item = self._task()
        item.triage_state = "triaged"
        self.db.commit()
        cs.change_status(self.db, item, "alice", "todo")
        self.assertEqual(item.triage_state, "triaged")  # 状态变化不动 triage
        self.assertEqual(item.status, "todo")


class TestAssignAndSubscription(_Base):
    def test_assign_member_notifies_assignee(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        inbox = cs.inbox_for(self.db, "bob")
        self.assertEqual(inbox["total"], 1)
        entry = inbox["action_required"][0]
        self.assertEqual(entry["event_type"], "assigned")
        self.assertEqual(entry["relation"], "responsible")
        # 创建者自己不会被自己的动作打扰
        self.assertEqual(cs.inbox_for(self.db, "alice")["total"], 0)

    def test_assign_agent_does_not_target_member_inbox(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="agent", assignee_id="42")
        self.assertEqual(cs.inbox_for(self.db, "bob")["total"], 0)

    def test_mention_penetrates_unsubscribe(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        cs.mark_all_read(self.db, "bob")
        self.assertTrue(cs.unsubscribe(self.db, item, "bob"))
        # 退订后普通评论不进箱
        cs.add_comment(self.db, item, "alice", "随手记一句")
        bob = cs.inbox_for(self.db, "bob")
        self.assertEqual(bob["total"], 1)  # 只有之前的 assigned 那条，评论没新增
        # 但 @ 穿透
        cs.add_comment(self.db, item, "alice", "@bob 看一下", mentions=["bob"])
        bob = cs.inbox_for(self.db, "bob")
        merged = [r for r in bob["action_required"] + bob["muted"]]
        self.assertTrue(any("看一下" in r["body"] for r in merged))

    def test_unsubscribe_unknown_user(self):
        item = self._task()
        self.assertFalse(cs.unsubscribe(self.db, item, "nobody"))


class TestInboxRules(_Base):
    def test_notifications_keep_each_event_but_list_one_latest_per_task(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        for target in ("todo", "in_progress"):
            cs.change_status(self.db, item, "alice", target)
        rows = self.db.query(InboxItem).filter(InboxItem.user_id == "bob").all()
        self.assertEqual(len(rows), 3)          # 每个事件单独留存
        inbox = cs.inbox_for(self.db, "bob")
        self.assertEqual(inbox["total"], 1)     # 页面仍按任务展示最新一条
        self.assertEqual(inbox["items"][0]["event_type"], "status")
        self.assertEqual(cs.inbox_count(self.db, "bob")["unread"], 3)  # badge 按事件数

    def test_action_required_revives_read_item(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        row = self.db.query(InboxItem).filter(InboxItem.user_id == "bob").first()
        cs.mark_read(self.db, "bob", row.id)
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        latest = cs.inbox_for(self.db, "bob")["items"][0]
        self.assertFalse(latest["read"])       # 新事件是新的未读通知
        self.assertEqual(self.db.query(InboxItem).filter_by(user_id="bob").count(), 2)

    def test_new_non_action_notification_revives_archived_item(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        row = self.db.query(InboxItem).filter_by(user_id="bob", work_item_id=item.id).one()
        cs.archive(self.db, "bob", row.id)
        self.assertEqual(cs.inbox_for(self.db, "bob")["total"], 0)

        cs.add_comment(self.db, item, "alice", "归档后有新评论")
        latest = cs.inbox_for(self.db, "bob")["items"][0]
        self.assertFalse(latest["archived"])
        self.assertFalse(latest["read"])
        self.assertEqual(latest["event_type"], "comment")
        self.assertIn("归档后有新评论", latest["body"])
        inbox = cs.inbox_for(self.db, "bob")
        self.assertEqual(inbox["total"], 1)
        self.assertEqual(inbox["unread_count"], 1)
        self.assertEqual(cs.inbox_for(self.db, "bob", archived_only=True)["total"], 0)

    def test_single_archive_and_unarchive_apply_to_all_events_in_task_group(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        cs.notify(self.db, item, "comment", actor="alice", body="follow-up")
        rows = self.db.query(InboxItem).filter_by(user_id="bob", work_item_id=item.id).all()
        self.assertEqual(len(rows), 2)

        cs.archive(self.db, "bob", rows[-1].id)
        self.db.expire_all()
        self.assertTrue(all(row.archived_at is not None for row in rows))
        self.assertEqual(cs.inbox_for(self.db, "bob")["total"], 0)
        self.assertEqual(cs.inbox_for(self.db, "bob", archived_only=True)["total"], 1)

        cs.unarchive(self.db, "bob", rows[-1].id)
        self.db.expire_all()
        self.assertTrue(all(row.archived_at is None for row in rows))
        self.assertEqual(cs.inbox_for(self.db, "bob")["total"], 1)
        self.assertEqual(cs.inbox_for(self.db, "bob", archived_only=True)["total"], 0)

    def test_archive_read_uses_latest_event_then_archives_the_whole_group(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        first = self.db.query(InboxItem).filter_by(user_id="bob", work_item_id=item.id).one()
        cs.mark_read(self.db, "bob", first.id)
        cs.notify(self.db, item, "comment", actor="alice", body="new unread")

        self.assertEqual(cs.archive_read(self.db, "bob"), 0)
        latest = cs.inbox_for(self.db, "bob")["items"][0]
        cs.mark_read(self.db, "bob", latest["id"])
        self.assertEqual(cs.archive_read(self.db, "bob"), 2)
        self.assertEqual(cs.inbox_for(self.db, "bob")["total"], 0)
        self.assertEqual(cs.inbox_for(self.db, "bob", archived_only=True)["total"], 1)

    def test_rule3_failures_auto_archive_on_handback(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        cs.record_run(self.db, item, "run-1", status="failed", summary="编译失败")
        bob = cs.inbox_for(self.db, "bob")
        failed = [r for r in bob["action_required"] if r["event_type"] == "task_failed"]
        self.assertEqual(len(failed), 1)
        # in_review 会归档旧失败事件，并产生一个新的待验收通知。
        cs.change_status(self.db, item, "alice", "todo")
        cs.change_status(self.db, item, "alice", "in_progress")
        result = cs.change_status(self.db, item, "alice", "in_review")
        self.assertGreaterEqual(result["archived_notifications"], 1)
        rows = self.db.query(InboxItem).filter(
            InboxItem.user_id == "bob", InboxItem.has_failure == 1
        ).all()
        self.assertEqual(len(rows), 1)
        self.assertIsNotNone(rows[0].archived_at)
        self.assertEqual(cs.inbox_for(self.db, "bob")["items"][0]["event_type"], "review_requested")

    def test_rule3_blocked_is_exception(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        cs.record_run(self.db, item, "run-1", status="failed", summary="失败")
        cs.change_status(self.db, item, "alice", "todo")
        cs.change_status(self.db, item, "alice", "in_progress")
        cs.change_status(self.db, item, "alice", "blocked")
        rows = self.db.query(InboxItem).filter(
            InboxItem.user_id == "bob", InboxItem.has_failure == 1
        ).all()
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0].archived_at)  # blocked 不归档

    def test_rule3_done_archives_and_stays_archived(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        cs.record_run(self.db, item, "run-1", status="failed", summary="失败")
        for target in ("todo", "in_progress", "in_review"):
            cs.change_status(self.db, item, "alice", target)
        # in_review 已把失败条目复活成 review_requested；再走 done
        cs.change_status(self.db, item, "alice", "done",
                         evidence=[{"label": "测试", "ref": "TEST.md"}])
        failure = self.db.query(InboxItem).filter_by(user_id="bob", has_failure=1).one()
        self.assertIsNotNone(failure.archived_at)
        self.assertEqual(cs.inbox_for(self.db, "bob")["items"][0]["event_type"], "status")

    def test_rule2_read_failure_is_not_swallowed(self):
        class BrokenSession:
            def query(self, *a, **kw):
                raise RuntimeError("db down")

        with self.assertRaises(RuntimeError):
            cs.inbox_for(BrokenSession(), "alice")

    def test_ownership_and_batch_ops(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        bob_row = self.db.query(InboxItem).filter(InboxItem.user_id == "bob").first()
        with self.assertRaises(cs.InboxError):
            cs.mark_read(self.db, "alice", bob_row.id)  # 别人的条目 = 不存在
        self.assertEqual(cs.inbox_count(self.db, "bob")["action_required"], 1)
        self.assertEqual(cs.mark_all_read(self.db, "bob"), 1)
        self.assertEqual(cs.inbox_count(self.db, "bob")["unread"], 0)
        self.assertEqual(cs.archive_read(self.db, "bob"), 1)
        self.assertEqual(cs.inbox_for(self.db, "bob")["total"], 0)
        self.assertEqual(cs.inbox_for(self.db, "bob", include_archived=True)["total"], 1)

    def test_mark_unread_restores_unread_badge_and_is_idempotent(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        row = self.db.query(InboxItem).filter_by(user_id="bob").one()
        cs.mark_read(self.db, "bob", row.id)

        restored = cs.mark_unread(self.db, "bob", row.id)
        self.assertIsNone(restored.read_at)
        self.assertEqual(cs.inbox_count(self.db, "bob")["unread"], 1)
        self.assertEqual(cs.inbox_count(self.db, "bob")["action_required"], 1)
        self.assertIsNone(cs.mark_unread(self.db, "bob", row.id).read_at)
        with self.assertRaises(cs.InboxError):
            cs.mark_unread(self.db, "alice", row.id)

    def test_unarchive_restores_same_item_and_preserves_read_state(self):
        item = self._task()
        cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        row = self.db.query(InboxItem).filter_by(user_id="bob").one()
        cs.mark_read(self.db, "bob", row.id)
        cs.archive(self.db, "bob", row.id)

        restored = cs.unarchive(self.db, "bob", row.id)
        self.assertEqual(restored.id, row.id)
        self.assertIsNone(restored.archived_at)
        self.assertIsNotNone(restored.read_at)
        self.assertEqual(cs.inbox_count(self.db, "bob")["unread"], 0)
        self.assertEqual(cs.inbox_for(self.db, "bob")["total"], 1)
        with self.assertRaises(cs.InboxError):
            cs.unarchive(self.db, "alice", row.id)

    def test_archived_inbox_page_counts_before_offset_and_excludes_active_rows(self):
        now = datetime.datetime(2026, 1, 1)
        archived_rows = [
            InboxItem(user_id="bob", work_item_id=100 + i, title=f"归档 {i}",
                      archived_at=now + datetime.timedelta(seconds=i),
                      updated_at=now + datetime.timedelta(seconds=i))
            for i in range(3)
        ]
        active_rows = [
            InboxItem(user_id="bob", work_item_id=200 + i, title=f"当前 {i}",
                      updated_at=now + datetime.timedelta(seconds=10 + i))
            for i in range(2)
        ]
        self.db.add_all(archived_rows + active_rows)
        self.db.commit()

        page = cs.inbox_for(self.db, "bob", include_archived=True, archived_only=True,
                            limit=2, offset=1)
        self.assertEqual(page["total"], 3)
        self.assertEqual([item["title"] for item in page["muted"]], ["归档 1", "归档 0"])
        self.assertEqual(page["offset"], 1)
        self.assertTrue(page["has_more"] is False)

    def test_runs_registry_and_failure_notification(self):
        item = self._task()
        run = cs.record_run(self.db, item, "run-9", status="running", agent_id=3)
        self.assertEqual(run.status, "running")
        self.assertIsNotNone(run.started_at)
        failed = cs.record_run(self.db, item, "run-10", status="failed",
                               agent_id=3, summary="超时")
        self.assertIsNotNone(failed.finished_at)
        self.assertEqual(cs.inbox_count(self.db, "alice")["action_required"], 1)

    def test_visibility_helper_used_by_routes(self):
        item = self._task()
        self.assertEqual(item.creator_id, "alice")
        self.assertIsNone(item.assignee_id)


if __name__ == "__main__":
    unittest.main()


# ── 路由层（确认 main 真的挂上了，且边界是 404 不是 403）────────────

import json
import tempfile
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth
import config
import database
from passwords import hash_password
from services import cluster_store, session_service

PW = "correct-horse-battery-staple"


class TestTaskRoutes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.users_file = os.path.join(self.tmp.name, "users.json")
        self.audit_file = os.path.join(self.tmp.name, "audit.jsonl")
        self.engine = reset_mysql_test_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self._patchers = [
            patch.object(auth, "_users_file", return_value=self.users_file),
            patch.object(auth, "_audit_file", return_value=self.audit_file),
            patch.object(session_service, "SessionLocal", self.Session),
            patch.object(cluster_store, "SessionLocal", self.Session),
            patch.object(user_store, "SessionLocal", self.Session),
            patch.object(database, "SessionLocal", self.Session),
            patch.object(config, "DEPLOY_MODE", "localhost"),
            patch.object(config, "AUTH_DEBUG_HEADER_ENABLED", False),
        ]
        for p in self._patchers:
            p.start()
        # 其他集成测试会全局覆盖 get_db（不还），这里显式覆盖成本用例的库
        from database import get_db
        from main import app as _app

        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        self._app = _app
        self._get_db = get_db
        _app.dependency_overrides[get_db] = _override_db
        with open(self.users_file, "w", encoding="utf-8") as f:
            json.dump({"users": [
                self._user("alice", role="admin"),
                self._user("bob", role="member"),
            ]}, f)
        from models.workspace import Workspace, WorkspaceMember
        with self.Session() as db:
            workspace = db.query(Workspace).filter_by(slug="default").one()
            db.add_all([
                WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="admin"),
                WorkspaceMember(workspace_id=workspace.id, user_id="bob", role="member"),
            ])
            db.commit()

    def tearDown(self):
        cluster_store.truncate_rate_limits()
        self._app.dependency_overrides.pop(self._get_db, None)
        for p in reversed(self._patchers):
            p.stop()
        self.tmp.cleanup()

    def _user(self, uid, role="member"):
        return {"id": uid, "name": uid, "role": role,
                "password_hash": hash_password(PW), "must_change_password": False,
                "project_ids": [], "custom_permissions": [], "active": True}

    def _client(self, uid):
        from main import app

        c = TestClient(app, client=("127.0.0.1", 50000))
        r = c.post("/api/auth/login", json={"user_id": uid, "password": PW})
        self.assertEqual(r.status_code, 200, r.text)
        return c

    def test_login_user_store_uses_the_isolated_test_database(self):
        self.assertIs(user_store.SessionLocal, self.Session)

    def test_requires_identity(self):
        from main import app

        c = TestClient(app, client=("127.0.0.1", 50000))
        self.assertEqual(c.get("/api/tasks").status_code, 401)

    def test_create_list_and_status(self):
        c = self._client("alice")
        r = c.post("/api/tasks", json={"title": "修复构建", "assignee_kind": "member",
                                       "assignee_id": "bob"})
        self.assertEqual(r.status_code, 200, r.text)
        task_id = r.json()["task"]["id"]
        self.assertEqual(r.json()["task"]["status"], "backlog")

        self.assertEqual(len(c.get("/api/tasks?mine=true").json()["tasks"]), 1)
        r = c.post(f"/api/tasks/{task_id}/status", json={"status": "todo"})
        self.assertEqual(r.status_code, 200, r.text)
        r = c.post(f"/api/tasks/{task_id}/status", json={"status": "done"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["task"]["status"], "done")
        self.assertIn("done_without_evidence", r.json()["warnings"])
        with self.Session() as db:
            self.assertEqual(db.query(WorkItemStatusEvent).filter_by(work_item_id=task_id).count(), 2)
        # Reopen before checking the assignee's pending decision inbox.
        reopened = c.post(f"/api/tasks/{task_id}/status", json={"status": "todo"})
        self.assertEqual(reopened.status_code, 200, reopened.text)

        # 收件箱：bob 被指派 → 1 条需决策
        bob = self._client("bob")
        inbox = bob.get("/api/inbox").json()
        self.assertEqual(len(inbox["action_required"]), 1)
        self.assertEqual(bob.get("/api/inbox/count").json()["action_required"], 1)

    def test_task_dates_round_trip_and_can_be_cleared(self):
        client = self._client("alice")
        response = client.post("/api/tasks", json={
            "title": "日期字段任务",
            "start_date": "2026-11-18",
            "due_date": "2026-11-30",
        })
        self.assertEqual(response.status_code, 200, response.text)
        task_id = response.json()["task"]["id"]
        self.assertEqual(response.json()["task"]["start_date"], "2026-11-18")
        self.assertEqual(response.json()["task"]["due_date"], "2026-11-30")

        updated = client.put(f"/api/tasks/{task_id}", json={
            "start_date": None,
            "due_date": "",
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertIsNone(updated.json()["task"]["start_date"])
        self.assertIsNone(updated.json()["task"]["due_date"])

    def test_task_field_edit_publishes_change_in_same_transaction(self):
        from models.declarative import ChangeLog

        client = self._client("alice")
        created = client.post("/api/tasks", json={"title": "编辑前"})
        self.assertEqual(created.status_code, 200, created.text)
        task_id = created.json()["task"]["id"]
        updated = client.put(f"/api/tasks/{task_id}", json={"title": "编辑后"})
        self.assertEqual(updated.status_code, 200, updated.text)
        with self.Session() as db:
            self.assertEqual(db.get(WorkItem, task_id).title, "编辑后")
            events = db.query(ChangeLog).filter_by(
                resource_type="task", resource_id=str(task_id),
            ).order_by(ChangeLog.id).all()
            self.assertEqual([event.action for event in events], ["create", "update"])

    def test_comment_create_edit_delete_publish_task_change(self):
        from models.declarative import ChangeLog

        client = self._client("alice")
        created = client.post("/api/tasks", json={"title": "评论同步"})
        self.assertEqual(created.status_code, 200, created.text)
        task_id = created.json()["task"]["id"]
        added = client.post(f"/api/tasks/{task_id}/comment", json={"body": "第一版"})
        self.assertEqual(added.status_code, 200, added.text)
        comment = added.json()["comment"]
        edited = client.put(f"/api/tasks/{task_id}/comments/{comment['id']}", json={
            "body": "第二版", "expected_revision": comment["revision"], "agent_mentions": [],
        })
        self.assertEqual(edited.status_code, 200, edited.text)
        deleted = client.delete(f"/api/tasks/{task_id}/comments/{comment['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        with self.Session() as db:
            events = db.query(ChangeLog).filter_by(
                resource_type="task", resource_id=str(task_id),
            ).order_by(ChangeLog.id).all()
            self.assertEqual([event.action for event in events],
                             ["create", "update", "update", "update"])

    def test_task_date_writes_reject_invalid_calendar_dates(self):
        client = self._client("alice")
        for field, value in (("start_date", "2026-02-30"), ("due_date", "20261130"),
                             ("start_date", 20261130), ("due_date", "2026-1-02")):
            response = client.post("/api/tasks", json={"title": "invalid date", field: value})
            self.assertEqual(response.status_code, 400, response.text)
        task = client.post("/api/tasks", json={
            "title": "unchanged after invalid update",
            "start_date": "2026-11-18",
            "due_date": "2026-11-30",
        }).json()["task"]
        response = client.put(f"/api/tasks/{task['id']}", json={"start_date": "not-a-date"})
        self.assertEqual(response.status_code, 400, response.text)
        unchanged = client.get(f"/api/tasks/{task['id']}").json()["task"]
        self.assertEqual(unchanged["start_date"], "2026-11-18")
        self.assertEqual(unchanged["due_date"], "2026-11-30")

    def test_batch_task_date_updates_validate_before_mutation(self):
        client = self._client("alice")
        task = client.post("/api/tasks", json={"title": "batch date"}).json()["task"]
        invalid = client.post("/api/tasks/batch", json={
            "ids": [task["id"]],
            "updates": {"start_date": "2026-02-29"},
        })
        self.assertEqual(invalid.status_code, 400, invalid.text)
        valid = client.post("/api/tasks/batch", json={
            "ids": [task["id"]],
            "updates": {"start_date": "2026-11-18", "due_date": "2026-11-30"},
        })
        self.assertEqual(valid.status_code, 200, valid.text)
        self.assertEqual(valid.json()["tasks"][0]["start_date"], "2026-11-18")
        self.assertEqual(valid.json()["tasks"][0]["due_date"], "2026-11-30")

    def test_batch_update_changes_all_visible_tasks_and_rejects_mixed_permissions(self):
        alice = self._client("alice")
        created = [alice.post("/api/tasks", json={"title": f"批量任务 {i}"}).json()["task"]
                   for i in range(2)]
        response = alice.post("/api/tasks/batch", json={
            "ids": [task["id"] for task in created],
            "updates": {"status": "todo", "priority": 80},
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["updated"], 2)
        self.assertTrue(all(task["status"] == "todo" for task in response.json()["tasks"]))
        self.assertTrue(all(task["priority"] == 80 for task in response.json()["tasks"]))

        hidden = alice.post("/api/tasks", json={"title": "只属于 Alice"}).json()["task"]
        bob = self._client("bob")
        rejected = bob.post("/api/tasks/batch", json={
            "ids": [created[0]["id"], hidden["id"]],
            "updates": {"priority": 20},
        })
        self.assertEqual(rejected.status_code, 404, rejected.text)
        unchanged = alice.get(f"/api/tasks/{created[0]['id']}").json()["task"]
        self.assertEqual(unchanged["priority"], 80)
        invalid = alice.post("/api/tasks/batch", json={
            "ids": [created[0]["id"]],
            "updates": {"priority": 10, "assignee_kind": "member", "assignee_id": ""},
        })
        self.assertEqual(invalid.status_code, 400, invalid.text)
        unchanged = alice.get(f"/api/tasks/{created[0]['id']}").json()["task"]
        self.assertEqual(unchanged["priority"], 80)

    def test_batch_field_edit_publishes_each_task_change(self):
        from models.declarative import ChangeLog

        client = self._client("alice")
        tasks = [client.post("/api/tasks", json={"title": f"批量编辑 {i}"}).json()["task"]
                 for i in range(2)]
        response = client.post("/api/tasks/batch", json={
            "ids": [task["id"] for task in tasks], "updates": {"priority": 80},
        })
        self.assertEqual(response.status_code, 200, response.text)
        with self.Session() as db:
            for task in tasks:
                self.assertEqual(db.get(WorkItem, task["id"]).priority, 80)
                events = db.query(ChangeLog).filter_by(
                    resource_type="task", resource_id=str(task["id"]),
                ).order_by(ChangeLog.id).all()
                self.assertEqual([event.action for event in events], ["create", "update"])

    def test_batch_assignment_registers_human_owner_without_starting_runs(self):
        alice = self._client("alice")
        created = [alice.post("/api/tasks", json={"title": f"批量指派 {i}"}).json()["task"]
                   for i in range(2)]
        response = alice.post("/api/tasks/batch", json={
            "ids": [task["id"] for task in created],
            "updates": {"assignee_kind": "member", "assignee_id": "bob", "start": False},
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["updated"], 2)
        self.assertTrue(all(task["assignee_kind"] == "member" and task["assignee_id"] == "bob"
                            for task in response.json()["tasks"]))
        with self.Session() as db:
            self.assertEqual(db.query(WorkItemRun).filter(WorkItemRun.work_item_id.in_(
                [task["id"] for task in created])).count(), 0)

    def test_batch_delete_cancels_runs_detaches_surviving_children_and_cleans_task_threads(self):
        from models.declarative import ChangeLog
        alice = self._client("alice")
        parent = alice.post("/api/tasks", json={"title": "待删除父任务"}).json()["task"]
        child = alice.post("/api/tasks", json={"title": "保留的子任务", "parent_id": parent["id"]}).json()["task"]
        with self.Session() as db:
            queued = cs.record_run(db, db.get(WorkItem, parent["id"]), "delete-queued", status="queued", agent_id=1)
            running = cs.record_run(db, db.get(WorkItem, parent["id"]), "delete-running", status="running", agent_id=1)
            queued_run_id, running_run_id = queued.id, running.id
            db.add(WorkItemComment(work_item_id=parent["id"], author_kind="member", author_id="alice", body="删除时清理"))
            db.add(WorkItemStatusEvent(work_item_id=parent["id"], actor_id="alice", from_status="backlog", to_status="todo"))
            db.add(WorkItemRunLease(work_item_id=parent["id"], agent_id=1, run_id=running.run_id, worker_id="worker-delete"))
            db.commit()

        response = alice.post("/api/tasks/batch-delete", json={"ids": [parent["id"]]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["deleted"], 1)
        self.assertEqual(alice.get(f"/api/tasks/{parent['id']}").status_code, 404)
        self.assertEqual(alice.get(f"/api/tasks/{child['id']}").json()["task"]["parent_id"], None)
        with self.Session() as db:
            self.assertEqual(db.query(ChangeLog).filter_by(
                resource_type="task", resource_id=str(parent["id"]), action="delete",
            ).count(), 1)
            self.assertEqual(db.query(ChangeLog).filter_by(
                resource_type="task", resource_id=str(child["id"]), action="update",
            ).count(), 1)
            self.assertEqual(db.query(WorkItemComment).filter_by(work_item_id=parent["id"]).count(), 0)
            self.assertEqual(db.query(WorkItemStatusEvent).filter_by(work_item_id=parent["id"]).count(), 0)
            self.assertEqual(db.query(WorkItemRunLease).filter_by(work_item_id=parent["id"]).count(), 1)
            self.assertEqual(db.get(WorkItemRun, queued_run_id).status, "cancelled")
            self.assertIsNotNone(db.get(WorkItemRun, running_run_id).cancel_requested_at)

    def test_batch_delete_rejects_mixed_visibility_before_deleting_any_task(self):
        alice = self._client("alice")
        first = alice.post("/api/tasks", json={"title": "Alice task"}).json()["task"]
        bob = self._client("bob")
        second = bob.post("/api/tasks", json={"title": "Bob task"}).json()["task"]
        response = bob.post("/api/tasks/batch-delete", json={"ids": [first["id"], second["id"]]})
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(alice.get(f"/api/tasks/{first['id']}").status_code, 200)
        self.assertEqual(bob.get(f"/api/tasks/{second['id']}").status_code, 200)

    def test_batch_delete_rejects_boolean_and_fractional_ids_without_coercion(self):
        alice = self._client("alice")
        task = alice.post("/api/tasks", json={"title": "不可被截断误删"}).json()["task"]
        for invalid_id in (True, float(task["id"]) + 0.5):
            response = alice.post("/api/tasks/batch-delete", json={"ids": [invalid_id]})
            self.assertEqual(response.status_code, 400, response.text)
            self.assertEqual(alice.get(f"/api/tasks/{task['id']}").status_code, 200)

    def test_delete_automation_task_closes_linked_automation_run(self):
        alice = self._client("alice")
        task = alice.post("/api/tasks", json={"title": "自动化生成任务"}).json()["task"]
        with self.Session() as db:
            automation = Automation(owner_id="alice", created_by="alice", name="关联自动化",
                                    runbook="{}", owner_track="agent", owner_id_ref="1",
                                    exec_mode="run_only", status="enabled", enabled=True)
            db.add(automation)
            db.flush()
            run = AutomationRun(automation_id=automation.id, status="running", task_id=task["id"],
                                summary="等待关联任务完成", spec_version=1)
            db.add(run)
            db.flush()
            run_id = run.id
            work_item = db.get(WorkItem, task["id"])
            work_item.automation_run_id = run.id
            db.commit()
        response = alice.delete(f"/api/tasks/{task['id']}")
        self.assertEqual(response.status_code, 204, response.text)
        with self.Session() as db:
            run = db.get(AutomationRun, run_id)
            self.assertEqual(run.status, "cancelled")
            self.assertIsNotNone(run.finished_at)
            self.assertIsNone(run.task_id)
            self.assertIn("任务已删除", run.error)

    def test_task_list_filters_and_counts_before_server_pagination(self):
        with self.Session() as db:
            for title, description, priority, due_date in [
                ("Release A", "release planning", 90, "2020-01-01"),
                ("Release B", "release planning", 80, "2020-01-02"),
                ("Release C", "release planning", 70, "2020-01-03"),
                ("Release future", "release planning", 90, "2999-01-01"),
                ("Other overdue", "miscellaneous", 90, "2020-01-01"),
            ]:
                db.add(WorkItem(
                    creator_id="alice", originator_id="alice", accountable_id="alice",
                    title=title, description=description, status="todo",
                    triage_state="triaged", priority=priority, due_date=due_date,
                ))
            db.commit()

        client = self._client("alice")
        response = client.get(
            "/api/tasks?q=release&status=todo&triage_state=triaged&priority=high&due=overdue"
            "&sort=title&direction=asc&limit=1&offset=1"
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["total"], 3)
        self.assertEqual(payload["limit"], 1)
        self.assertEqual(payload["offset"], 1)
        self.assertEqual([task["title"] for task in payload["tasks"]], ["Release B"])

        invalid = client.get("/api/tasks?priority=critical")
        self.assertEqual(invalid.status_code, 400)

    def test_foreign_task_is_404(self):
        c = self._client("alice")
        task_id = c.post("/api/tasks", json={"title": "私事"}).json()["task"]["id"]
        bob = self._client("bob")
        self.assertEqual(bob.get(f"/api/tasks/{task_id}").status_code, 404)
        self.assertEqual(bob.post(f"/api/tasks/{task_id}/status",
                                  json={"status": "todo"}).status_code, 404)
        # 管理员可见
        self.assertEqual(c.get(f"/api/tasks/{task_id}").status_code, 200)

    def test_child_stage_http_create_edit_clear_and_validation(self):
        client = self._client("alice")
        parent_response = client.post("/api/tasks", json={"title": "Parent"})
        self.assertEqual(parent_response.status_code, 200, parent_response.text)
        parent_id = parent_response.json()["task"]["id"]
        child_response = client.post("/api/tasks", json={
            "title": "Child", "parent_id": parent_id, "stage": 2,
        })
        self.assertEqual(child_response.status_code, 200, child_response.text)
        child_id = child_response.json()["task"]["id"]
        self.assertEqual(child_response.json()["task"]["stage"], 2)
        self.assertEqual(client.put(f"/api/tasks/{child_id}", json={"stage": 3}).json()["task"]["stage"], 3)
        self.assertIsNone(client.put(f"/api/tasks/{child_id}", json={"stage": None}).json()["task"]["stage"])
        self.assertEqual(client.post("/api/tasks", json={"title": "Top-level", "stage": 1}).status_code, 400)
        for invalid in (True, 0, -1, 1.5, "2", 2147483648):
            self.assertEqual(client.post("/api/tasks", json={
                "title": "Bad", "parent_id": parent_id, "stage": invalid,
            }).status_code, 400, repr(invalid))
        children = client.get(f"/api/tasks/{parent_id}/children?limit=1&offset=0")
        self.assertEqual(children.status_code, 200, children.text)
        payload = children.json()
        self.assertEqual((payload["total"], payload["limit"], payload["offset"]), (1, 1, 0))
        self.assertEqual(payload["tasks"][0]["stage"], None)
        self.assertEqual(payload["stages"]["ungrouped"]["total"], 1)
        staged = []
        for title, stage in (("Stage one", 1), ("Stage two", 2)):
            response = client.post("/api/tasks", json={
                "title": title, "parent_id": parent_id, "stage": stage,
            })
            self.assertEqual(response.status_code, 200, response.text)
            staged.append(response.json()["task"]["id"])
        client.post(f"/api/tasks/{staged[0]}/status", json={"status": "done"})
        client.post(f"/api/tasks/{staged[1]}/status", json={"status": "cancelled"})
        first_page = client.get(f"/api/tasks/{parent_id}/children?limit=1&offset=0").json()
        self.assertEqual(first_page["total"], 3)
        self.assertEqual(first_page["stages"]["total_visible"], 3)
        self.assertEqual(first_page["stages"]["items"], [
            {"stage": 1, "total": 1, "done": 1, "cancelled": 0, "open": 0},
            {"stage": 2, "total": 1, "done": 0, "cancelled": 1, "open": 0},
        ])
        self.assertEqual(first_page["stages"]["ungrouped"],
                         {"total": 1, "done": 0, "cancelled": 0, "open": 1})

    def test_child_stage_summary_excludes_invisible_children(self):
        client = self._client("alice")
        parent = client.post("/api/tasks", json={"title": "Private parent"}).json()["task"]
        with self.Session() as db:
            cs.create_item(db, creator="bob", title="Bob private child",
                           parent_id=parent["id"], stage=7)
        # Simulate a regular user: Alice can read her parent, but not Bob's child.
        with patch("routes.tasks_api.is_admin", return_value=False):
            response = client.get(f"/api/tasks/{parent['id']}/children")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["total"], 0)
        self.assertEqual(payload["stages"]["total_visible"], 0)
        self.assertEqual(payload["stages"]["items"], [])
        self.assertEqual(payload["stages"]["ungrouped"]["total"], 0)

    def test_batch_closes_multiple_stages_once_from_final_snapshot(self):
        client = self._client("alice")
        parent = client.post("/api/tasks", json={"title": "Parent"}).json()["task"]
        first = client.post("/api/tasks", json={
            "title": "Stage one", "parent_id": parent["id"], "stage": 1,
        }).json()["task"]
        second = client.post("/api/tasks", json={
            "title": "Stage two", "parent_id": parent["id"], "stage": 2,
        }).json()["task"]
        with self.Session() as db:
            agent = Agent(owner_id="alice", name="Stage leader", status="standby",
                          model_provider="openai", model_name="test", api_key_encrypted="")
            db.add(agent)
            db.flush()
            parent_row = db.get(WorkItem, parent["id"])
            parent_row.status = "in_progress"
            parent_row.triage_state = "triaged"
            parent_row.assignee_kind = "agent"
            parent_row.assignee_id = str(agent.id)
            db.commit()
        response = client.post("/api/tasks/batch", json={
            "ids": [first["id"], second["id"]], "updates": {"status": "done"},
        })
        self.assertEqual(response.status_code, 200, response.text)
        with self.Session() as db:
            runs = db.query(WorkItemRun).filter_by(work_item_id=parent["id"]).all()
            self.assertEqual(len(runs), 1)
            self.assertIn("阶段 2", runs[0].summary)
            self.assertIn("阶段 1：done 1", runs[0].summary)
            self.assertIn("阶段 2：done 1", runs[0].summary)
            runs[0].status = "succeeded"
            db.get(WorkItem, first["id"]).status = "todo"
            db.get(WorkItem, second["id"]).status = "todo"
            db.commit()
        reversed_response = client.post("/api/tasks/batch", json={
            "ids": [second["id"], first["id"]], "updates": {"status": "done"},
        })
        self.assertEqual(reversed_response.status_code, 200, reversed_response.text)
        with self.Session() as db:
            runs = db.query(WorkItemRun).filter_by(work_item_id=parent["id"]).all()
            self.assertEqual(len(runs), 2)
            self.assertIn("阶段 2", runs[1].summary)

    def test_batch_can_edit_child_stage_and_reject_top_level_stage(self):
        client = self._client("alice")
        parent = client.post("/api/tasks", json={"title": "Parent"}).json()["task"]
        child = client.post("/api/tasks", json={
            "title": "Child", "parent_id": parent["id"],
        }).json()["task"]
        response = client.post("/api/tasks/batch", json={
            "ids": [child["id"]], "updates": {"stage": 4},
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["tasks"][0]["stage"], 4)
        rejected = client.post("/api/tasks/batch", json={
            "ids": [parent["id"]], "updates": {"stage": 4},
        })
        self.assertEqual(rejected.status_code, 400)

    def test_stage_edit_that_closes_frontier_wakes_parent_once(self):
        client = self._client("alice")
        parent = client.post("/api/tasks", json={"title": "Parent"}).json()["task"]
        first = client.post("/api/tasks", json={
            "title": "Stage one", "parent_id": parent["id"], "stage": 1,
        }).json()["task"]
        second = client.post("/api/tasks", json={
            "title": "Stage two", "parent_id": parent["id"], "stage": 2,
        }).json()["task"]
        client.post(f"/api/tasks/{first['id']}/status", json={"status": "done"})
        client.post(f"/api/tasks/{second['id']}/status", json={"status": "done"})
        # Reopen one child while the parent is parked so no old frontier is queued.
        client.post(f"/api/tasks/{first['id']}/status", json={"status": "todo"})
        client.post(f"/api/tasks/{second['id']}/status", json={"status": "todo"})
        client.post(f"/api/tasks/{second['id']}/status", json={"status": "done"})
        with self.Session() as db:
            agent = Agent(owner_id="alice", name="Stage leader", status="standby",
                          model_provider="openai", model_name="test", api_key_encrypted="")
            db.add(agent)
            db.flush()
            parent_row = db.get(WorkItem, parent["id"])
            parent_row.status = "in_progress"
            parent_row.triage_state = "triaged"
            parent_row.assignee_kind = "agent"
            parent_row.assignee_id = str(agent.id)
            db.commit()
        # Removing the open stage-one child from explicit stages closes the stage-two frontier.
        response = client.put(f"/api/tasks/{first['id']}", json={"stage": None})
        self.assertEqual(response.status_code, 200, response.text)
        with self.Session() as db:
            runs = db.query(WorkItemRun).filter_by(work_item_id=parent["id"]).all()
            self.assertEqual(len(runs), 1)

    def test_parent_delete_clears_stage_on_detached_children(self):
        client = self._client("alice")
        parent = client.post("/api/tasks", json={"title": "Parent"}).json()["task"]
        child = client.post("/api/tasks", json={
            "title": "Child", "parent_id": parent["id"], "stage": 4,
        }).json()["task"]
        deleted = client.delete(f"/api/tasks/{parent['id']}")
        self.assertEqual(deleted.status_code, 204)
        with self.Session() as db:
            child_row = db.get(WorkItem, child["id"])
            self.assertIsNone(child_row.parent_id)
            self.assertIsNone(child_row.stage)
