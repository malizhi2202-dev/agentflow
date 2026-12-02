"""v25 批 A-4 后端接线（R25-8）：指派确认层「开始」= 显式运行请求。

服务层 `run_from_assignment` 判定（转换层）+ 路由 `assign?start=true` 双入口校验。
当前口径：开始仅允许已受理、离开待开始且未完成/取消的 Agent 任务；状态变更不停止已入队运行。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from sqlalchemy.orm import sessionmaker  # noqa: E402

from models import Base  # noqa: E402
from models.agent import Agent  # noqa: E402
from models.teams import Team, TeamAgentMember, TeamMember  # noqa: E402
from models.metrics import SessionMetric  # noqa: E402
from models.conversation import Conversation  # noqa: E402
from models.project import Project  # noqa: E402
from models.workspace import Workspace, WorkspaceMember  # noqa: E402
from models.user import AppUser  # noqa: E402
from models.message import Message  # noqa: E402
from services import collab_service as cs  # noqa: E402
from services.team_service import team_token_usage  # noqa: E402
from routes.tasks_api import (assign_task, change_task_status, comment_task, list_task_children,
                              delete_task_comment, preview_task_comment, preview_task_dispatch,
                              update_task_comment,
                              register_run, task_run_messages)  # noqa: E402
from fastapi import BackgroundTasks, HTTPException  # noqa: E402
from tests._auth_harness import AuthHarness  # noqa: E402
from tests._mysql_harness import reset_mysql_test_engine  # noqa: E402


class _SvcBase(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.db = sessionmaker(bind=self.engine)()
        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        self.db.add_all(WorkspaceMember(workspace_id=workspace.id, user_id=uid, role="member")
                        for uid in ("alice", "bob"))
        self.db.add_all(AppUser(id=uid, name=uid, role="member", active=True)
                        for uid in ("alice", "bob"))
        self.db.commit()
        self.agent = Agent(owner_id="alice", name="审查助手", model_provider="deepseek",
                           model_name="deepseek-chat", api_key_encrypted="x", status="standby")
        self.db.add(self.agent)
        self.db.commit()
        self.db.refresh(self.agent)

    def tearDown(self):
        self.db.close()

    def _request(self, uid="alice"):
        from types import SimpleNamespace
        from services.workspaces import user_in_workspace
        actor = {"id": uid, "role": "member"}
        scoped = user_in_workspace(self.db, actor, 1)
        return SimpleNamespace(state=SimpleNamespace(user=actor, workspace_user=scoped))

    def _assigned(self, status="in_progress", kind="agent"):
        item = cs.create_item(self.db, creator="alice", title="指派开跑用例")
        # 直接置状态造场景（测的是 run_from_assignment 的门，不是状态机白名单）
        item.status = status
        self.db.commit()
        if kind == "agent":
            cs.assign(self.db, item, "alice", kind="agent", assignee_id=str(self.agent.id))
        else:
            cs.assign(self.db, item, "alice", kind="member", assignee_id="bob")
        self.db.refresh(item)
        return item


class TestRunFromAssignment(_SvcBase):
    def test_dispatch_event_gate_matches_task_write_entry_points(self):
        should = cs.should_attempt_auto_dispatch
        self.assertTrue(should("create"))
        self.assertFalse(should("assign", assignee_kind="member"))
        self.assertTrue(should("assign", assignee_kind="agent"))
        self.assertFalse(should("assign", assignee_kind="agent", start=False))
        self.assertFalse(should("assign", assignee_kind="agent", assignee_changed=False))
        self.assertTrue(should("assign", assignee_kind="agent", assignee_changed=False, start=True))
        self.assertTrue(should("status", previous_status="backlog"))
        self.assertFalse(should("status", previous_status="todo"))
        self.assertTrue(should("triage", triage_state="triaged"))
        self.assertFalse(should("triage", triage_state="needs_triage"))
        with self.assertRaises(ValueError):
            should("unknown")

    def test_auto_dispatch_accepts_nonterminal_statuses_after_backlog(self):
        for status in ("todo", "in_progress", "in_review", "blocked"):
            item = cs.create_item(
                self.db, creator="alice", title=f"{status} 自动派发",
                status=status, triage_state="triaged",
                assignee_kind="agent", assignee_id=str(self.agent.id),
            )
            decision = cs.resolve_auto_dispatch(self.db, item)
            self.assertTrue(decision["ready"], f"{status}: {decision}")
        for status in ("done", "cancelled"):
            item = cs.create_item(
                self.db, creator="alice", title=f"{status} 不自动派发",
                status=status, triage_state="triaged",
                assignee_kind="agent", assignee_id=str(self.agent.id),
            )
            decision = cs.resolve_auto_dispatch(self.db, item)
            self.assertFalse(decision["ready"], f"{status}: {decision}")

    def test_dispatch_preview_matches_assignment_without_writing(self):
        item = cs.create_item(self.db, creator="alice", title="派发预览",
                              status="todo", triage_state="triaged")
        request = self._request("alice")
        preview = preview_task_dispatch({
            "event": "assign", "task_id": item.id,
            "assignee_kind": "agent", "assignee_id": str(self.agent.id),
        }, request, self.db)
        self.assertTrue(preview["would_enqueue"])
        self.assertEqual(preview["agent_id"], self.agent.id)
        self.assertIsNone(item.assignee_id)
        self.assertEqual(self.db.query(cs.WorkItemRun).count(), 0)

        assigned = assign_task(item.id, {
            "assignee_kind": "agent", "assignee_id": str(self.agent.id),
        }, request, BackgroundTasks(), self.db)
        self.assertEqual(assigned["run"]["agent_id"], self.agent.id)

    def test_dispatch_preview_accepts_plain_task_snapshot_without_optional_leader_fields(self):
        from types import SimpleNamespace
        item = cs.create_item(self.db, creator="alice", title="预览普通派发")
        item.status = "todo"
        item.triage_state = "triaged"
        item.assignee_kind = "agent"
        item.assignee_id = str(self.agent.id)
        self.db.commit()
        candidate = SimpleNamespace(
            id=item.id, status=item.status, triage_state=item.triage_state,
            assignee_kind=item.assignee_kind, assignee_id=item.assignee_id,
        )

        decision = cs.resolve_auto_dispatch(self.db, candidate)

        self.assertTrue(decision["ready"], decision)
        self.assertEqual(decision["agent_id"], self.agent.id)

    def test_batch_status_and_reassignment_dispatch_only_final_assignee(self):
        from routes.tasks_api import batch_update_tasks
        item = cs.create_item(self.db, creator="alice", title="批量同时受理和改派",
                              status="backlog", triage_state="triaged")
        cs.assign(self.db, item, "alice", kind="agent", assignee_id=str(self.agent.id))
        replacement = Agent(owner_id="alice", name="替换负责人", model_provider="deepseek",
                            model_name="deepseek-chat", api_key_encrypted="x", status="standby")
        self.db.add(replacement)
        self.db.commit()
        self.db.refresh(replacement)
        request = self._request("alice")

        result = batch_update_tasks({"ids": [item.id], "updates": {
            "status": "todo", "assignee_kind": "agent",
            "assignee_id": str(replacement.id),
        }}, request, BackgroundTasks(), self.db)

        self.assertEqual(result["updated"], 1)
        runs = self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).all()
        self.assertEqual([(run.agent_id, run.status) for run in runs],
                         [(replacement.id, "queued")])

    def test_reassigning_same_agent_does_not_dispatch_again_without_explicit_start(self):
        item = cs.create_item(self.db, creator="alice", title="负责人未变化",
                              status="todo", triage_state="triaged")
        cs.assign(self.db, item, "alice", kind="agent", assignee_id=str(self.agent.id))
        request = self._request("alice")

        result = assign_task(item.id, {
            "assignee_kind": "agent", "assignee_id": str(self.agent.id),
        }, request, BackgroundTasks(), self.db)

        self.assertIsNone(result.get("run"))
        self.assertEqual(self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).count(), 0)

        preview = preview_task_dispatch({
            "event": "assign", "task_id": item.id,
            "assignee_kind": "agent", "assignee_id": str(self.agent.id),
        }, request, self.db)
        self.assertFalse(preview["triggered"])
        self.assertFalse(preview["would_enqueue"])

    def test_triage_noop_does_not_dispatch_again(self):
        item = cs.create_item(self.db, creator="alice", title="重复受理",
                              status="todo", triage_state="triaged",
                              assignee_kind="agent", assignee_id=str(self.agent.id))
        request = self._request("alice")

        from routes.tasks_api import triage_task
        result = triage_task(item.id, {"triage_state": "triaged"}, request,
                             BackgroundTasks(), self.db)

        self.assertIsNone(result.get("run"))
        self.assertEqual(self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).count(), 0)

    def test_explicit_start_rejects_disabled_agent_before_persisting_assignment(self):
        item = cs.create_item(self.db, creator="alice", title="不可运行任务",
                              status="todo", triage_state="triaged")
        self.agent.status = "disabled"
        self.db.commit()
        request = self._request("alice")
        with self.assertRaises(HTTPException) as caught:
            assign_task(item.id, {
                "assignee_kind": "agent", "assignee_id": str(self.agent.id), "start": True,
            }, request, BackgroundTasks(), self.db)
        self.assertEqual(caught.exception.status_code, 400)
        self.db.refresh(item)
        self.assertIsNone(item.assignee_id)

    def test_comment_preview_matches_explicit_mention_without_side_effects(self):
        team = Team(slug="comment-preview", name="评论预览", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        from models.teams import TeamAgentMember
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=self.agent.id))
        self.db.commit()
        item = cs.create_item(self.db, creator="alice", title="评论触发预览", team_id=str(team.id),
                              status="todo", triage_state="triaged")
        request = self._request("alice")
        payload = {"body": "请检查这个结果", "agent_mentions": [self.agent.id]}
        preview = preview_task_comment(item.id, payload, request, self.db)
        self.assertEqual(preview["agents"], [{
            "agent_id": self.agent.id, "name": self.agent.name,
            "trigger": "mention", "would_queue": True, "queue_action": "queue",
        }])
        self.assertEqual(self.db.query(cs.WorkItemComment).filter_by(work_item_id=item.id).count(), 0)
        self.assertEqual(self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).count(), 0)

        result = comment_task(item.id, payload, request, BackgroundTasks(), self.db)
        self.assertEqual([run["agent_id"] for run in result["runs"]], [self.agent.id])

    def test_top_level_plain_comment_preview_preserves_no_trigger_rule(self):
        item = cs.create_item(self.db, creator="alice", title="普通评论不唤醒")
        request = self._request("alice")
        preview = preview_task_comment(item.id, {"body": "补充一点背景"}, request, self.db)
        self.assertEqual(preview["agents"], [])
        self.assertEqual(preview["reason"], "plain_top_level_comment_does_not_trigger")

    def test_top_level_comment_falls_back_to_invocable_agent_assignee(self):
        item = cs.create_item(self.db, creator="alice", title="负责人评论回落",
                              status="todo", triage_state="triaged",
                              assignee_kind="agent", assignee_id=str(self.agent.id))
        request = self._request("alice")
        payload = {"body": "补充一下进展"}

        preview = preview_task_comment(item.id, payload, request, self.db)
        self.assertEqual(preview["agents"], [{
            "agent_id": self.agent.id, "name": self.agent.name,
            "trigger": "assignee_fallback", "would_queue": True, "queue_action": "queue",
        }])
        self.assertEqual(self.db.query(cs.WorkItemComment).filter_by(work_item_id=item.id).count(), 0)
        self.assertEqual(self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).count(), 0)

        posted = comment_task(item.id, payload, request, BackgroundTasks(), self.db)
        self.assertEqual([run["agent_id"] for run in posted["runs"]], [self.agent.id])
        self.assertTrue(posted["runs"][0]["run_id"].startswith("assignee-comment-"))

    def test_completed_task_comment_can_continue_assignee_run(self):
        item = cs.create_item(self.db, creator="alice", title="已完成任务的后续问题",
                              status="done", triage_state="triaged",
                              assignee_kind="agent", assignee_id=str(self.agent.id))
        request = self._request("alice")
        payload = {"body": "补充一个完成后的问题"}

        preview = preview_task_comment(item.id, payload, request, self.db)
        self.assertEqual([target["agent_id"] for target in preview["agents"]],
                         [self.agent.id])
        posted = comment_task(item.id, payload, request, BackgroundTasks(), self.db)

        self.assertEqual([run["agent_id"] for run in posted["runs"]], [self.agent.id])
        self.assertEqual(item.status, "done")

    def test_queued_comment_triggers_coalesce_without_losing_comment_inputs(self):
        item = cs.create_item(self.db, creator="alice", title="待处理评论合并",
                              status="todo", triage_state="triaged",
                              assignee_kind="agent", assignee_id=str(self.agent.id))
        request = self._request("alice")

        first = comment_task(item.id, {"body": "第一条待处理评论"}, request, BackgroundTasks(), self.db)
        preview = preview_task_comment(item.id, {"body": "第二条待处理评论"}, request, self.db)
        self.assertEqual(preview["agents"][0]["queue_action"], "coalesce")
        second = comment_task(item.id, {"body": "第二条待处理评论"}, request, BackgroundTasks(), self.db)

        self.assertEqual(self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).count(), 1)
        self.assertEqual(first["runs"][0]["run_id"], second["runs"][0]["run_id"])
        merged = self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).one()
        self.assertEqual(merged.to_dict()["trigger_comment_ids"],
                         [first["comment"]["id"], second["comment"]["id"]])
        prompt_context = cs.comment_trigger_context(self.db, merged)
        self.assertIn("以评论中的最新明确要求作为本轮目标", prompt_context)
        self.assertIn("第一条待处理评论", prompt_context)
        self.assertIn("第二条待处理评论", prompt_context)

    def test_deleting_one_queued_merged_comment_preserves_the_other_input(self):
        item = cs.create_item(self.db, creator="alice", title="合并评论删除", status="todo",
                              triage_state="triaged", assignee_kind="agent",
                              assignee_id=str(self.agent.id))
        request = self._request("alice")
        first = comment_task(item.id, {"body": "删除这条"}, request, BackgroundTasks(), self.db)
        second = comment_task(item.id, {"body": "保留这条"}, request, BackgroundTasks(), self.db)

        deleted = delete_task_comment(item.id, first["comment"]["id"], request, BackgroundTasks(), self.db)

        self.assertTrue(deleted["comment"]["deleted_at"])
        run = self.db.query(cs.WorkItemRun).filter_by(run_id=first["runs"][0]["run_id"]).one()
        self.assertEqual(run.status, "queued")
        self.assertEqual(run.to_dict()["trigger_comment_ids"], [second["comment"]["id"]])
        self.assertNotIn("删除这条", cs.comment_trigger_context(self.db, run))
        self.assertIn("保留这条", cs.comment_trigger_context(self.db, run))

    def test_new_comment_during_running_input_stays_as_followup_run(self):
        item = cs.create_item(self.db, creator="alice", title="运行中的评论续办", status="todo",
                              triage_state="triaged", assignee_kind="agent",
                              assignee_id=str(self.agent.id))
        request = self._request("alice")
        first = comment_task(item.id, {"body": "运行中输入"}, request, BackgroundTasks(), self.db)
        active = self.db.query(cs.WorkItemRun).filter_by(run_id=first["runs"][0]["run_id"]).one()
        active.status = "running"
        active.started_at = cs._now()
        self.db.commit()

        second = comment_task(item.id, {"body": "后续输入"}, request, BackgroundTasks(), self.db)

        self.assertNotEqual(first["runs"][0]["run_id"], second["runs"][0]["run_id"])
        self.assertEqual(second["runs"][0]["trigger_comment_ids"], [second["comment"]["id"]])
        self.assertEqual(self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).count(), 2)

    def test_editing_merged_input_cancels_running_batch_and_replays_survivors(self):
        item = cs.create_item(self.db, creator="alice", title="运行中的合并评论编辑", status="todo",
                              triage_state="triaged", assignee_kind="agent",
                              assignee_id=str(self.agent.id))
        request = self._request("alice")
        first = comment_task(item.id, {"body": "需要撤回"}, request, BackgroundTasks(), self.db)
        second = comment_task(item.id, {"body": "仍需处理"}, request, BackgroundTasks(), self.db)
        running = self.db.query(cs.WorkItemRun).filter_by(run_id=first["runs"][0]["run_id"]).one()
        running.status = "running"
        running.started_at = cs._now()
        self.db.commit()

        edited = update_task_comment(item.id, first["comment"]["id"], {
            "body": "[@所有人](mention://all/all) 已撤回", "expected_revision": 1,
            "agent_mentions": [],
        }, request, BackgroundTasks(), self.db)

        self.assertEqual(edited["runs"], [])
        self.db.refresh(running)
        self.assertIsNotNone(running.cancel_requested_at)
        self.assertEqual(running.to_dict()["trigger_comment_ids"], [second["comment"]["id"]])
        replay = self.db.query(cs.WorkItemRun).filter(
            cs.WorkItemRun.run_id.startswith("comment-replay-"),
            cs.WorkItemRun.work_item_id == item.id,
        ).one()
        self.assertEqual(replay.to_dict()["trigger_comment_ids"], [second["comment"]["id"]])
        self.assertIn("仍需处理", cs.comment_trigger_context(self.db, replay))
        self.assertNotIn("需要撤回", cs.comment_trigger_context(self.db, replay))

    def test_assignee_fallback_is_suppressed_by_all_and_requires_triage(self):
        team = Team(slug="comment-member-mention", name="成员提及团队", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()
        item = cs.create_item(self.db, creator="alice", title="负责人回落门禁",
                              status="todo", triage_state="triaged",
                              assignee_kind="agent", assignee_id=str(self.agent.id),
                              team_id=str(team.id))
        request = self._request("alice")
        all_preview = preview_task_comment(item.id, {
            "body": "[@所有人](mention://all/all) 同步一下",
        }, request, self.db)
        self.assertEqual(all_preview["agents"], [])
        self.assertEqual(all_preview["reason"], "all_mention_suppresses_implicit_routes")

        member_preview = preview_task_comment(item.id, {
            "body": "[@Alice](mention://member/alice) 请看一下",
        }, request, self.db)
        self.assertEqual(member_preview["agents"], [])
        self.assertEqual(member_preview["reason"], "member_mention_suppresses_implicit_routes")
        posted = comment_task(item.id, {
            "body": "[@bob](mention://member/bob) 请看一下", "mentions": ["bob"],
        }, request, BackgroundTasks(), self.db)
        self.assertEqual(posted["runs"], [])
        self.assertEqual(posted["mentioned"], 1)

        item.triage_state = "needs_triage"
        self.db.commit()
        untriaged = preview_task_comment(item.id, {"body": "补充一下"}, request, self.db)
        self.assertEqual(untriaged["agents"], [])
        self.assertEqual(untriaged["reason"], "plain_top_level_comment_does_not_trigger")

    def test_team_assignee_comment_fallback_targets_leader_with_caller_permission(self):
        team = Team(slug="comment-assignee-leader", name="负责人团队",
                    owner_user_id="alice", leader_agent_id=self.agent.id)
        self.db.add(team)
        self.db.commit()
        item = cs.create_item(self.db, creator="alice", title="团队负责人评论回落",
                              status="todo", triage_state="triaged",
                              assignee_kind="team", assignee_id=str(team.id))
        request = self._request("alice")
        preview = preview_task_comment(item.id, {"body": "请继续"}, request, self.db)
        self.assertEqual([target["agent_id"] for target in preview["agents"]], [self.agent.id])
        self.assertEqual(preview["agents"][0]["trigger"], "assignee_fallback")

        self.agent.owner_id = "bob"
        self.agent.visibility = "private"
        self.db.commit()
        denied = preview_task_comment(item.id, {"body": "继续"}, request, self.db)
        self.assertEqual(denied["agents"], [])

    def test_member_thread_reply_continues_root_comment_agent_owner(self):
        team = Team(slug="comment-thread-owner", name="线程归属团队", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=self.agent.id))
        self.db.commit()
        item = cs.create_item(self.db, creator="alice", title="线程负责人续接", team_id=str(team.id),
                              status="todo", triage_state="triaged")
        root = cs.add_comment(self.db, item, "alice", "请帮忙检查", agent_mentions=[self.agent.id])
        request = self._request("alice")

        preview = preview_task_comment(item.id, {
            "body": "补充好了", "parent_id": root["comment"]["id"],
        }, request, self.db)

        self.assertEqual(preview["agents"], [{
            "agent_id": self.agent.id, "name": self.agent.name,
            "trigger": "thread_owner", "would_queue": True, "queue_action": "queue",
        }])

    def test_reply_to_deleted_agent_comment_does_not_wake_its_author(self):
        team = Team(slug="comment-deleted-agent", name="已删除 Agent 评论", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=self.agent.id))
        self.db.commit()
        item = cs.create_item(self.db, creator="alice", title="已删除 Agent 评论回复", team_id=str(team.id),
                              status="todo", triage_state="triaged")
        parent = cs.add_comment(self.db, item, str(self.agent.id), "已撤回的执行建议", author_kind="agent")
        parent_row = self.db.query(cs.WorkItemComment).filter_by(id=parent["comment"]["id"]).one()
        parent_row.deleted_at = cs._now()
        parent_row.body = ""
        self.db.commit()
        request = self._request("alice")

        preview = preview_task_comment(item.id, {
            "body": "我回复一下", "parent_id": parent_row.id,
        }, request, self.db)

        self.assertEqual(preview["agents"], [])
        self.assertEqual(preview["reason"], "no_eligible_agent")

    def test_all_mention_suppresses_implicit_reply_but_not_explicit_agent_target(self):
        team = Team(slug="comment-all", name="全体提及", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=self.agent.id))
        self.db.commit()
        item = cs.create_item(self.db, creator="alice", title="全体提及测试", team_id=str(team.id),
                              status="todo", triage_state="triaged")
        parent = cs.add_comment(self.db, item, str(self.agent.id), "Agent 等待回复", author_kind="agent")
        request = self._request("alice")
        all_body = "[@所有人](mention://all/all) 先同步一下"

        preview = preview_task_comment(item.id, {
            "body": all_body, "parent_id": parent["comment"]["id"],
        }, request, self.db)
        self.assertEqual(preview["agents"], [])
        self.assertEqual(preview["reason"], "all_mention_suppresses_implicit_routes")

        explicit = preview_task_comment(item.id, {
            "body": all_body, "parent_id": parent["comment"]["id"],
            "agent_mentions": [self.agent.id],
        }, request, self.db)
        self.assertEqual([target["agent_id"] for target in explicit["agents"]], [self.agent.id])

        posted = comment_task(item.id, {
            "body": all_body, "parent_id": parent["comment"]["id"],
        }, request, BackgroundTasks(), self.db)
        self.assertEqual(posted["runs"], [])
        self.assertEqual(posted["comment"]["body"], all_body)

        explicitly_posted = comment_task(item.id, {
            "body": all_body, "parent_id": parent["comment"]["id"],
            "agent_mentions": [self.agent.id],
        }, request, BackgroundTasks(), self.db)
        self.assertEqual([run["agent_id"] for run in explicitly_posted["runs"]], [self.agent.id])

    def test_comment_preview_reports_unavailable_explicit_target_without_weakening_write_gate(self):
        team = Team(slug="comment-blocked", name="阻塞预览", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        item = cs.create_item(self.db, creator="alice", title="不可调用目标", team_id=str(team.id),
                              status="todo", triage_state="triaged")
        request = self._request("alice")
        payload = {"body": "请处理", "agent_mentions": [self.agent.id]}

        preview = preview_task_comment(item.id, payload, request, self.db)

        self.assertEqual(preview["agents"], [])
        self.assertEqual(preview["blocked"], [{
            "agent_id": self.agent.id, "status": "blocked", "reason": "not_invocable_or_not_in_team",
        }])
        with self.assertRaises(HTTPException) as caught:
            comment_task(item.id, payload, request, BackgroundTasks(), self.db)
        self.assertEqual(caught.exception.status_code, 403)

    def test_editing_comment_cancels_old_trigger_and_recomputes_targets(self):
        team = Team(slug="comment-edit", name="评论编辑", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=self.agent.id))
        self.db.commit()
        item = cs.create_item(self.db, creator="alice", title="编辑触发评论", team_id=str(team.id),
                              status="todo", triage_state="triaged")
        request = self._request("alice")
        created = comment_task(item.id, {"body": "@agent 请检查", "agent_mentions": [self.agent.id]},
                               request, BackgroundTasks(), self.db)
        old_run_id = created["runs"][0]["run_id"]

        result = update_task_comment(item.id, created["comment"]["id"], {
            "body": "更正：不需要执行", "expected_revision": 1, "agent_mentions": [],
        }, request, BackgroundTasks(), self.db)

        old_run = self.db.query(cs.WorkItemRun).filter_by(run_id=old_run_id).one()
        self.assertEqual(old_run.status, "cancelled")
        self.assertEqual(result["comment"]["body"], "更正：不需要执行")
        self.assertEqual(result["comment"]["revision"], 2)
        self.assertEqual(result["runs"], [])

    def test_deleting_comment_with_replies_keeps_thread_tombstone(self):
        item = cs.create_item(self.db, creator="alice", title="删除线程评论")
        parent = cs.add_comment(self.db, item, "alice", "原评论")
        reply = cs.add_comment(self.db, item, "alice", "回复", parent_id=parent["comment"]["id"])
        request = self._request("alice")

        result = delete_task_comment(item.id, parent["comment"]["id"], request, BackgroundTasks(), self.db)

        self.assertTrue(result["comment"]["deleted_at"])
        self.assertEqual(result["comment"]["body"], "")
        self.assertIsNotNone(self.db.query(cs.WorkItemComment).filter_by(id=reply["comment"]["id"]).one())
        self.assertEqual(self.db.query(cs.WorkItemComment).filter_by(id=reply["comment"]["id"]).one().parent_id,
                         parent["comment"]["id"])

    def test_creator_can_directly_complete_and_reopen_through_route(self):
        item = cs.create_item(self.db, creator="alice", title="直接改状态")
        request = self._request("alice")
        for target in ("done", "todo", "cancelled", "in_progress"):
            result = change_task_status(item.id, {"status": target}, request, BackgroundTasks(), self.db)
            self.assertEqual(result["task"]["status"], target)

    def test_task_run_transcript_uses_task_visibility(self):
        item = cs.create_item(self.db, creator="alice", title="运行日志")
        run = cs.record_run(self.db, item, "task-transcript-test", agent_id=self.agent.id)
        conv = Conversation(agent_id=self.agent.id, owner_id="agent-owner", channel_type="task")
        self.db.add(conv)
        self.db.flush()
        self.db.add(Message(conversation_id=conv.id, role="assistant", content="实际执行内容"))
        run.conversation_id = conv.id
        self.db.commit()
        alice = self._request("alice")
        result = task_run_messages(item.id, run.id, alice, self.db)
        self.assertTrue(result["available"])
        self.assertEqual(result["messages"][0]["content"], "实际执行内容")
        bob = self._request("bob")
        with self.assertRaises(HTTPException) as caught:
            task_run_messages(item.id, run.id, bob, self.db)
        self.assertEqual(caught.exception.status_code, 404)

    def test_task_run_transcript_rejects_conversation_from_another_workspace(self):
        item = cs.create_item(self.db, creator="alice", title="工作区运行日志")
        run = cs.record_run(self.db, item, "task-transcript-foreign-workspace",
                            agent_id=self.agent.id)
        foreign_workspace = Workspace(name="其他工作区", slug="transcript-foreign",
                                      created_by="bob")
        self.db.add(foreign_workspace)
        self.db.flush()
        conv = Conversation(agent_id=self.agent.id, owner_id="alice", channel_type="task",
                            workspace_id=foreign_workspace.id)
        self.db.add(conv)
        self.db.flush()
        self.db.add(Message(conversation_id=conv.id, role="assistant",
                            content="不应泄露的跨工作区内容"))
        run.conversation_id = conv.id
        self.db.commit()

        result = task_run_messages(item.id, run.id, self._request("alice"), self.db)

        self.assertFalse(result["available"])
        self.assertEqual(result["messages"], [])

    def test_task_run_transcript_rejects_conversation_from_another_project(self):
        task_project = Project(owner_id="alice", name="任务所属项目", visibility="private")
        other_project = Project(owner_id="bob", name="其他项目", visibility="private")
        self.db.add_all([task_project, other_project])
        self.db.flush()
        item = cs.create_item(self.db, creator="alice", title="项目运行日志",
                              project_id=task_project.id)
        run = cs.record_run(self.db, item, "task-transcript-foreign-project",
                            agent_id=self.agent.id)
        conv = Conversation(agent_id=self.agent.id, owner_id="alice", channel_type="task",
                            workspace_id=item.workspace_id, project_id=other_project.id)
        self.db.add(conv)
        self.db.flush()
        self.db.add(Message(conversation_id=conv.id, role="assistant",
                            content="不应泄露的跨项目内容"))
        run.conversation_id = conv.id
        # This represents the project snapshot recorded when this run's
        # transcript was first linked. It is absent on historical runs.
        run.project_id_snapshot = task_project.id
        run.project_snapshot_recorded = True
        self.db.commit()

        result = task_run_messages(item.id, run.id, self._request("alice"), self.db)

        self.assertFalse(result["available"])
        self.assertEqual(result["messages"], [])

    def test_task_run_transcript_keeps_project_snapshot_after_task_moves(self):
        original_project = Project(owner_id="alice", name="执行时项目", visibility="private")
        later_project = Project(owner_id="alice", name="迁移后项目", visibility="private")
        self.db.add_all([original_project, later_project])
        self.db.flush()
        item = cs.create_item(self.db, creator="alice", title="迁移后仍可查看的运行",
                              project_id=original_project.id)
        run = cs.record_run(self.db, item, "task-transcript-project-snapshot",
                            agent_id=self.agent.id)
        conv = Conversation(agent_id=self.agent.id, owner_id="bob", channel_type="task",
                            workspace_id=item.workspace_id, project_id=original_project.id)
        self.db.add(conv)
        self.db.flush()
        self.db.add(Message(conversation_id=conv.id, role="assistant",
                            content="原项目上下文下的结果"))
        run.conversation_id = conv.id
        run.project_id_snapshot = original_project.id
        run.project_snapshot_recorded = True
        item.project_id = later_project.id
        self.db.commit()

        result = task_run_messages(item.id, run.id, self._request("alice"), self.db)

        self.assertTrue(result["available"])
        self.assertEqual(result["messages"][0]["content"], "原项目上下文下的结果")

    def test_legacy_task_run_transcript_without_project_snapshot_remains_available(self):
        item = cs.create_item(self.db, creator="alice", title="旧版任务运行日志")
        run = cs.record_run(self.db, item, "legacy-task-transcript", agent_id=self.agent.id)
        conv = Conversation(agent_id=self.agent.id, owner_id="agent-owner", channel_type="task",
                            workspace_id=item.workspace_id)
        self.db.add(conv)
        self.db.flush()
        self.db.add(Message(conversation_id=conv.id, role="assistant",
                            content="旧版同任务运行内容"))
        run.conversation_id = conv.id
        self.db.commit()

        result = task_run_messages(item.id, run.id, self._request("alice"), self.db)

        self.assertIsNone(getattr(run, "project_id_snapshot", None))
        self.assertFalse(getattr(run, "project_snapshot_recorded", False))
        self.assertTrue(result["available"])
        self.assertEqual(result["messages"][0]["content"], "旧版同任务运行内容")

    def test_current_projectless_task_run_rejects_conversation_with_project(self):
        other_project = Project(owner_id="alice", name="无关项目", visibility="private")
        self.db.add(other_project)
        self.db.flush()
        item = cs.create_item(self.db, creator="alice", title="无项目任务运行")
        run = cs.record_run(self.db, item, "projectless-task-transcript",
                            agent_id=self.agent.id)
        conv = Conversation(agent_id=self.agent.id, owner_id="bob", channel_type="task",
                            workspace_id=item.workspace_id, project_id=other_project.id)
        self.db.add(conv)
        self.db.flush()
        self.db.add(Message(conversation_id=conv.id, role="assistant",
                            content="不应关联无项目任务的内容"))
        run.conversation_id = conv.id
        run.project_id_snapshot = None
        run.project_snapshot_recorded = True
        self.db.commit()

        result = task_run_messages(item.id, run.id, self._request("alice"), self.db)

        self.assertFalse(result["available"])
        self.assertEqual(result["messages"], [])

    def test_team_usage_includes_roster_agent_once(self):
        team = Team(slug="usage-test", name="Usage", owner_user_id="alice")
        self.agent.team_id = None
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=self.agent.id))
        self.db.add(SessionMetric(session_id="usage-session", entity_type="agent",
                                  entity_id=self.agent.id, owner_id="alice", model_name="test",
                                  total_tokens=17))
        self.db.commit()
        self.assertEqual(team_token_usage(self.db, team), 17)
        self.agent.team_id = team.id
        self.db.commit()
        self.assertEqual(team_token_usage(self.db, team), 17)

    def test_children_are_filtered_before_pagination(self):
        parent = cs.create_item(self.db, creator="alice", title="parent")
        cs.create_item(self.db, creator="bob", title="hidden", parent_id=parent.id)
        visible = cs.create_item(self.db, creator="alice", title="visible", parent_id=parent.id)
        request = self._request("alice")
        result = list_task_children(parent.id, request, 1, 0, self.db)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["tasks"][0]["id"], visible.id)

    def test_explicit_parked_assignment_does_not_queue_run(self):
        item = cs.create_item(self.db, creator="alice", title="先不开工")
        item.status = "in_progress"
        item.triage_state = "triaged"
        self.db.commit()
        request = self._request("alice")
        result = assign_task(item.id, {"assignee_kind": "agent", "assignee_id": str(self.agent.id), "start": False},
                             request, BackgroundTasks(), self.db)
        self.assertNotIn("run", result)
        self.assertEqual(self.db.query(cs.WorkItemRun).filter_by(work_item_id=item.id).count(), 0)

    def test_assignment_automatically_queues_accepted_task(self):
        item = cs.create_item(self.db, creator="alice", title="自动派发",
                              status="todo", triage_state="triaged")
        request = self._request("alice")
        result = assign_task(item.id, {"assignee_kind": "agent", "assignee_id": str(self.agent.id)},
                             request, BackgroundTasks(), self.db)
        self.assertIsNotNone(result.get("run"))
        self.assertEqual(result["run"]["status"], "queued")

    def test_archived_or_disabled_agent_is_not_queued_by_auto_dispatch(self):
        for status in ("archived", "disabled"):
            with self.subTest(status=status):
                self.agent.status = status
                item = cs.create_item(
                    self.db, creator="alice", title=f"不可运行 Agent · {status}",
                    assignee_kind="agent", assignee_id=str(self.agent.id),
                    status="todo", triage_state="triaged",
                )
                run = cs.queue_auto_dispatch(self.db, item, "alice")
                self.assertIsNone(run)
                self.assertEqual(self.db.query(cs.WorkItemRun).filter_by(
                    work_item_id=item.id).count(), 0)

    def test_assignment_of_backlog_task_saves_without_running(self):
        item = cs.create_item(self.db, creator="alice", title="暂存任务", status="backlog", triage_state="triaged")
        request = self._request("alice")
        result = assign_task(item.id, {"assignee_kind": "agent", "assignee_id": str(self.agent.id)},
                             request, BackgroundTasks(), self.db)
        self.assertEqual(result["task"]["assignee_id"], str(self.agent.id))
        self.assertIsNone(result.get("run"))

    def test_public_run_registration_rejected(self):
        item = cs.create_item(self.db, creator="alice", title="拒绝伪造运行")
        request = self._request("alice")
        with self.assertRaises(HTTPException) as caught:
            register_run(item.id, {"run_id": "forged", "status": "succeeded"}, request, self.db)
        self.assertEqual(caught.exception.status_code, 403)
        self.assertEqual(self.db.query(cs.WorkItemRun).count(), 0)

    def test_agent_track_off_parking_creates_queued_run(self):
        item = self._assigned(status="in_progress")
        run = cs.run_from_assignment(self.db, item, "alice")
        self.assertEqual(run.status, "queued")
        self.assertEqual(run.agent_id, self.agent.id)
        self.assertIn("指派开跑", run.summary)

    def test_backlog_parking_gate_rejects(self):
        item = self._assigned(status="backlog")
        with self.assertRaises(ValueError) as ctx:
            cs.run_from_assignment(self.db, item, "alice")
        self.assertIn("不允许开始运行", str(ctx.exception))

    def test_todo_can_start(self):
        item = self._assigned(status="todo")
        run = cs.run_from_assignment(self.db, item, "alice")
        self.assertEqual(run.status, "queued")

    def test_nonterminal_blocked_task_can_start(self):
        item = self._assigned(status="blocked")
        run = cs.run_from_assignment(self.db, item, "alice")
        self.assertEqual(run.status, "queued")

    def test_terminal_state_rejected(self):
        item = self._assigned(status="done")
        with self.assertRaises(ValueError):
            cs.run_from_assignment(self.db, item, "alice")

    def test_member_track_has_no_run(self):
        item = self._assigned(status="in_progress", kind="member")
        with self.assertRaises(ValueError) as ctx:
            cs.run_from_assignment(self.db, item, "alice")
        self.assertIn("agent 轨", str(ctx.exception))

    def test_missing_agent_rejected(self):
        item = self._assigned(status="in_progress")
        self.agent.owner_id = "someone-else"   # alice 既非 owner 也非 admin → 查不到
        self.db.commit()
        with self.assertRaises(ValueError):
            cs.run_from_assignment(self.db, item, "alice")


class TestAssignStartRoute(AuthHarness, unittest.TestCase):
    """路由层双入口：start 参数在入口也各判一次轨与停车闸，不假设服务层覆盖。"""

    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        agent = Agent(owner_id="alice", name="可执行助手", model_provider="openai",
                      model_name="test", api_key_encrypted="x", status="standby")
        self.db.add(agent)
        self.db.commit()
        self.agent_id = str(agent.id)

    def _make(self, uid, assignee_id):
        r = self.client(uid).post("/api/tasks", json={"title": "看板用例", "domain_id": 1})
        self.assertEqual(r.status_code, 200, r.text)
        t = r.json()["task"]
        return t

    def test_start_in_parking_rejected_at_entry(self):
        c = self.client("alice")
        t = self._make("alice", None)
        # 新任务在 backlog = 停车闸：start=true 应被入口拒
        r = c.post(f"/api/tasks/{t['id']}/assign",
                   json={"assignee_kind": "agent", "assignee_id": self.agent_id, "start": True})
        self.assertEqual(r.status_code, 400)
        self.assertIn("待开始", r.json()["detail"])
        stored = c.get(f"/api/tasks/{t['id']}").json()["task"]
        self.assertIsNone(stored.get("assignee_id"))
        self.assertEqual(c.get(f"/api/tasks/{t['id']}/runs").json()["runs"], [])

    def test_start_on_nonterminal_blocked_status_is_allowed(self):
        c = self.client("alice")
        created = c.post("/api/tasks", json={
            "title": "阻塞状态允许开始", "status": "blocked", "triage_state": "triaged",
        })
        self.assertEqual(created.status_code, 200, created.text)
        task = created.json()["task"]

        started = c.post(f"/api/tasks/{task['id']}/assign", json={
            "assignee_kind": "agent", "assignee_id": self.agent_id, "start": True,
        })

        self.assertEqual(started.status_code, 200, started.text)
        self.assertEqual(started.json()["run"]["status"], "queued")

    def test_start_on_member_rejected(self):
        c = self.client("alice")
        t = self._make("alice", None)
        c.post(f"/api/tasks/{t['id']}/status", json={"status": "in_progress"})
        r = c.post(f"/api/tasks/{t['id']}/assign",
                   json={"assignee_kind": "member", "assignee_id": "bob", "start": True})
        self.assertEqual(r.status_code, 400)
        self.assertIn("人类", r.json()["detail"])
        stored = c.get(f"/api/tasks/{t['id']}").json()["task"]
        self.assertIsNone(stored.get("assignee_id"))

    def test_explicit_parked_assign_registers_only(self):
        """显式先不开工：只登记负责人，无 run。"""
        c = self.client("alice")
        t = self._make("alice", None)
        c.post(f"/api/tasks/{t['id']}/status", json={"status": "in_progress"})
        r = c.post(f"/api/tasks/{t['id']}/assign",
                   json={"assignee_kind": "agent", "assignee_id": self.agent_id, "start": False})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("run", r.json())


if __name__ == "__main__":
    unittest.main()
