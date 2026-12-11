"""R5-3/R5-4：Team（组织容器）与 Squad（可指派编组）——两词两义、无外键。"""
import os
import json
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from sqlalchemy.orm import sessionmaker
from sqlalchemy import text

from models.agent import Agent
from models.agent_memory import AgentMemory
from models.collab import WorkItem, WorkItemComment, WorkItemRun
from models.knowledge_source import KnowledgeSource
from models.teams import Team, TeamMember, TeamAgentMember
from models.workspace import WorkspaceMember
from models.user import AppUser
from services import collab_service as cs
from services import team_service as ts
from tests._mysql_harness import reset_mysql_test_engine

ADMIN = {"id": "root", "role": "admin", "workspace_id": 1}
ALICE = {"id": "alice", "role": "member", "workspace_id": 1}
BOB = {"id": "bob", "role": "member", "workspace_id": 1}
CAROL = {"id": "carol", "role": "member", "workspace_id": 1}


class _Base(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self.db = self.Session()
        workspace_id = self.db.execute(text("SELECT id FROM workspaces WHERE slug='default'")).scalar_one()
        self.db.add_all(WorkspaceMember(workspace_id=workspace_id, user_id=user["id"], role="member")
                        for user in (ADMIN, ALICE, BOB, CAROL))
        self.db.add_all(AppUser(id=user["id"], name=user["id"], role=user["role"], active=True,
                                password_hash="") for user in (ADMIN, ALICE, BOB, CAROL))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def _team(self, slug="agentflow", owner=ALICE):
        return ts.create_team(self.db, owner, slug=slug, name="AgentFlow 平台团队",
                              owner_user_id=owner["id"])

    def _agent(self, name="汇总 Agent", owner="alice", status="active"):
        a = Agent(name=name, owner_id=owner, runtime="claude_code",
                  model_provider="deepseek", model_name="deepseek-flash",
                  api_key_encrypted="", status=status)
        self.db.add(a)
        self.db.commit()
        self.db.refresh(a)
        return a

    def _squad(self, slug="code-review", leader=None):
        leader = leader or self._agent()
        return ts.create_squad(self.db, slug=slug, name="代码审查小队",
                               leader_agent_id=leader.id)


class TestTeamDiscussion(_Base):
    def test_team_context_ignores_document_chunks_injected_by_another_owner(self):
        from types import SimpleNamespace
        from routes.agent_knowledge_api import upsert_memory
        from services.team_agent_actions import visible_context

        team = self._team()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        from models.domain import Domain
        from time_utils import utcnow
        import datetime
        active_domain = Domain(name="team-source", owner_id="alice")
        other_domain = Domain(name="other-source", owner_id="alice")
        self.db.add_all([active_domain, other_domain])
        self.db.flush()
        agent = self._agent(name="团队资料 Agent")
        agent.domain_id = active_domain.id
        team.leader_agent_id = agent.id
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="leader"))
        task = cs.create_item(self.db, creator="alice", title="校验资料来源", team_id=str(team.id))
        source = KnowledgeSource(
            agent_id=agent.id, owner_id="alice", team_id=team.id,
            name="团队授权资料", source_type="local_file", url="file:///team.md",
            status="indexed", enabled=True,
        )
        self.db.add(source)
        self.db.flush()
        self.db.add(AgentMemory(
            agent_id=agent.id, owner_id="alice", key="trusted_team_chunk",
            value=json.dumps({"source_id": source.id, "text": "TRUSTED_TEAM_SOURCE_5841"}),
            memory_type="document", domain_id=active_domain.id,
        ))
        self.db.add(AgentMemory(
            agent_id=agent.id, owner_id="alice", key="wrong_domain_chunk",
            value=json.dumps({"source_id": source.id, "text": "WRONG_DOMAIN_CHUNK_1843"}),
            memory_type="document", domain_id=other_domain.id,
        ))
        self.db.add(AgentMemory(
            agent_id=agent.id, owner_id="alice", key="expired_team_chunk",
            value=json.dumps({"source_id": source.id, "text": "EXPIRED_TEAM_CHUNK_2954"}),
            memory_type="document", domain_id=active_domain.id,
            expires_at=utcnow() - datetime.timedelta(seconds=60),
        ))
        self.db.commit()

        upsert_memory(agent.id, {
            "key": "forged_team_chunk", "memory_type": "document",
            "value": {"source_id": source.id, "text": "INJECTED_OTHER_OWNER_CHUNK_7392"},
        }, SimpleNamespace(state=SimpleNamespace(user=BOB)), self.db)

        context = visible_context(self.db, task, agent, caller_id="bob")

        self.assertIn("TRUSTED_TEAM_SOURCE_5841", context)
        self.assertNotIn("INJECTED_OTHER_OWNER_CHUNK_7392", context)
        self.assertNotIn("WRONG_DOMAIN_CHUNK_1843", context)
        self.assertNotIn("EXPIRED_TEAM_CHUNK_2954", context)

    def test_team_context_uses_actual_run_caller_for_private_knowledge(self):
        from services.team_agent_actions import visible_context

        team = self._team()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        agent = self._agent(name="公共团队助手")
        agent.visibility = "public"
        team.leader_agent_id = agent.id
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="leader"))
        task = cs.create_item(self.db, creator="alice", title="读取团队资料", team_id=str(team.id))
        source = KnowledgeSource(
            agent_id=agent.id, owner_id="alice", name="Alice 私有资料",
            source_type="local_file", url="file:///alice-private.md",
            status="indexed", enabled=True,
        )
        self.db.add(source)
        self.db.flush()
        self.db.add(AgentMemory(
            agent_id=agent.id, owner_id="alice", key="alice_private_chunk",
            value=json.dumps({"source_id": source.id, "text": "PRIVATE_ALICE_TEAM_CONTEXT_4821"}),
            memory_type="document",
        ))
        self.db.commit()

        context = visible_context(self.db, task, agent, caller_id="bob")

        self.assertNotIn("PRIVATE_ALICE_TEAM_CONTEXT_4821", context)

    def test_remote_task_prompt_uses_run_caller_for_team_knowledge(self):
        from unittest.mock import patch
        from services.executor_queue import _run_prompt

        team = self._team()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        agent = self._agent(name="远程公共团队助手")
        agent.visibility = "public"
        team.leader_agent_id = agent.id
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="leader"))
        task = cs.create_item(self.db, creator="alice", title="远程读取团队资料", team_id=str(team.id))
        source = KnowledgeSource(
            agent_id=agent.id, owner_id="alice", name="Alice 私有远程资料",
            source_type="local_file", url="file:///alice-private-remote.md",
            status="indexed", enabled=True,
        )
        self.db.add(source)
        self.db.flush()
        self.db.add(AgentMemory(
            agent_id=agent.id, owner_id="alice", key="alice_private_remote_chunk",
            value=json.dumps({"source_id": source.id, "text": "PRIVATE_REMOTE_ALICE_CONTEXT_8394"}),
            memory_type="document",
        ))
        self.db.commit()
        run = cs.record_run(self.db, task, "remote-caller-context", status="queued",
                            agent_id=agent.id, originator_id="bob")

        with patch("services.agent_execution_context.skill_context", return_value=""), \
             patch("services.agent_execution_context.memory_knowledge_context", return_value=""):
            prompt = _run_prompt(
                self.db, task, run, "", agent,
                {"id": "bob", "role": "member", "active": True}, tool_catalog=[],
            )

        self.assertNotIn("PRIVATE_REMOTE_ALICE_CONTEXT_8394", prompt)

    def test_frozen_leader_review_does_not_repeat_worker_assignment(self):
        from unittest.mock import patch
        from services.executor_queue import _run_prompt
        team=self._team(); agent=self._agent(name='Reviewer')
        team.leader_agent_id=agent.id
        self.db.add(TeamAgentMember(team_id=team.id,agent_id=agent.id,role='leader'))
        task=cs.create_item(self.db,creator='alice',title='Worker deliverable',team_id=str(team.id))
        task.description='Only revise the report and submit for review.'
        self.db.commit()
        run=cs.record_run(self.db,task,'leader-comment-fixture',agent_id=agent.id,
            originator_id='alice',leader_team_id_override=team.id)
        with patch('services.agent_execution_context.skill_context',return_value=''), patch(
                'services.agent_execution_context.memory_knowledge_context',return_value=''):
            prompt=_run_prompt(self.db,task,run,'',agent,ALICE,tool_catalog=[])
            self.assertIn('本轮身份：小队负责人复核',prompt)
            self.assertIn(task.description,prompt)
            run.is_leader_run=0
            ordinary=_run_prompt(self.db,task,run,'',agent,ALICE,tool_catalog=[])
            self.assertNotIn('本轮身份：小队负责人复核',ordinary)

    def test_team_context_excludes_stale_knowledge_index(self):
        from services.team_agent_actions import visible_context

        team = self._team()
        leader = self._agent(name="知识领导者")
        team.leader_agent_id = leader.id
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=leader.id, role="leader"))
        task = cs.create_item(self.db, creator="alice", title="更新资料", team_id=str(team.id))
        current = KnowledgeSource(agent_id=leader.id, owner_id="alice", name="当前资料",
                                  source_type="local_file", url="file:///current.md",
                                  status="indexed", enabled=True)
        stale = KnowledgeSource(agent_id=leader.id, owner_id="alice", name="旧资料",
                                source_type="local_file", url="file:///old.md",
                                status="stale", enabled=True)
        self.db.add_all([current, stale])
        self.db.flush()
        self.db.add_all([
            AgentMemory(agent_id=leader.id, owner_id="alice", key="current_chunk",
                        value=json.dumps({"source_id": current.id, "text": "当前制度 cobalt-current-43"}),
                        memory_type="document"),
            AgentMemory(agent_id=leader.id, owner_id="alice", key="stale_chunk",
                        value=json.dumps({"source_id": stale.id, "text": "旧制度 cobalt-old-12"}),
                        memory_type="document"),
        ])
        self.db.commit()

        context = visible_context(self.db, task, leader)

        self.assertIn("cobalt-current-43", context)
        self.assertNotIn("cobalt-old-12", context)

    def test_agent_action_parser_accepts_cli_action_key_alias(self):
        from services.team_agent_actions import parse_actions

        actions = parse_actions('<team_actions>{"actions":[{"action":"comment","body":"完成"}]}</team_actions>')

        self.assertEqual(actions, [{"type": "comment", "body": "完成"}])

    def test_reply_to_agent_comment_links_thread_and_queues_that_agent(self):
        from types import SimpleNamespace
        from fastapi import BackgroundTasks
        from routes.tasks_api import comment_task
        from models.collab import WorkItemRun
        team = self._team()
        agent = self._agent(owner="alice")
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="member"))
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="讨论任务", team_id=str(team.id))
        parent = cs.add_comment(self.db, task, str(agent.id), "我需要补充需求", author_kind="agent")
        request = SimpleNamespace(state=SimpleNamespace(user=ALICE))
        background = BackgroundTasks()

        result = comment_task(task.id, {"body": "请继续处理", "parent_id": parent["comment"]["id"]},
                              request, background, self.db)

        self.assertEqual(result["comment"]["parent_id"], parent["comment"]["id"])
        run = self.db.query(WorkItemRun).filter_by(work_item_id=task.id, agent_id=agent.id).one()
        self.assertEqual(run.status, "queued")
        self.assertEqual(run.originator_id, "alice")
        self.assertEqual(len(background.tasks), 1)

    def test_reply_to_agent_reopens_in_review_task_before_queueing_continuation(self):
        from types import SimpleNamespace
        from fastapi import BackgroundTasks
        from routes.tasks_api import comment_task
        from models.collab import WorkItemRun, WorkItemStatusEvent
        from unittest.mock import patch
        team = self._team()
        agent = self._agent(owner="alice")
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="member"))
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="验收后补充", team_id=str(team.id),
                              status="in_progress", triage_state="triaged")
        cs.change_status(self.db, task, "alice", "in_review")
        parent = cs.add_comment(self.db, task, str(agent.id), "请确认验收意见", author_kind="agent")
        request = SimpleNamespace(state=SimpleNamespace(user=ALICE))
        background = BackgroundTasks()

        result = comment_task(task.id, {"body": "按意见再改一次", "parent_id": parent["comment"]["id"]},
                              request, background, self.db)

        self.db.refresh(task)
        run = self.db.query(WorkItemRun).filter_by(work_item_id=task.id, agent_id=agent.id).one()
        event = self.db.query(WorkItemStatusEvent).filter_by(work_item_id=task.id).order_by(
            WorkItemStatusEvent.id.desc()).first()
        self.assertEqual(result["comment"]["parent_id"], parent["comment"]["id"])
        self.assertEqual(task.status, "in_progress")
        self.assertEqual((event.from_status, event.to_status, event.actor_id),
                         ("in_review", "in_progress", "alice"))
        self.assertEqual(run.status, "queued")
        self.assertEqual(run.summary, "回复 Agent 评论：按意见再改一次")
        self.assertEqual(len(background.tasks), 1)

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", return_value={
                 "conversation_id": 42, "agent_message": {"content": "已按意见更新"},
             }), \
             patch("services.team_agent_actions.visible_context", return_value=""), \
             patch("services.team_agent_actions.apply_run_actions", return_value=[]):
            cs.execute_queued_task_run(run.run_id, task.id, agent.id)

        self.db.refresh(run)
        self.assertEqual(run.status, "succeeded")

    def test_reply_inside_member_thread_continues_thread_root_agent_owner(self):
        from types import SimpleNamespace
        from fastapi import BackgroundTasks
        from routes.tasks_api import comment_task
        from models.collab import WorkItemRun
        team = self._team()
        agent = self._agent(owner="alice")
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="member"))
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="线程内继续", team_id=str(team.id),
                              status="in_progress", triage_state="triaged")
        request = SimpleNamespace(state=SimpleNamespace(user=ALICE))
        root_result = comment_task(
            task.id, {"body": "@Agent-{} 请评审".format(agent.id), "agent_mentions": [agent.id]},
            request, BackgroundTasks(), self.db,
        )
        intermediate = cs.add_comment(
            self.db, task, "alice", "补充背景", parent_id=root_result["comment"]["id"],
        )

        result = comment_task(
            task.id, {"body": "基于补充背景继续", "parent_id": intermediate["comment"]["id"]},
            request, BackgroundTasks(), self.db,
        )

        runs = self.db.query(WorkItemRun).filter_by(work_item_id=task.id, agent_id=agent.id).order_by(
            WorkItemRun.id.asc()).all()
        self.assertEqual(result["runs"][0]["run_id"],
                         f"mention-{root_result['comment']['id']}-{agent.id}")
        self.assertEqual([run.status for run in runs], ["queued"])
        self.assertEqual(json.loads(runs[0].trigger_comment_ids_json),
                         [root_result["comment"]["id"], result["comment"]["id"]])
        self.assertEqual(runs[0].originator_id, "alice")

    def test_plain_top_level_member_comment_does_not_wake_team_agents(self):
        from types import SimpleNamespace
        from fastapi import BackgroundTasks
        from routes.tasks_api import comment_task
        from models.collab import WorkItemRun
        team = self._team()
        agent = self._agent(owner="alice")
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="member"))
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="普通讨论", team_id=str(team.id))
        request = SimpleNamespace(state=SimpleNamespace(user=ALICE))

        result = comment_task(task.id, {"body": "补充背景，不需要执行"}, request,
                              BackgroundTasks(), self.db)

        self.assertEqual(result["runs"], [])
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task.id).count(), 0)
        self.assertEqual(task.status, "backlog")

    def test_reply_parent_must_belong_to_same_task(self):
        from types import SimpleNamespace
        from fastapi import BackgroundTasks, HTTPException
        from routes.tasks_api import comment_task
        first = cs.create_item(self.db, creator="alice", title="任务 A")
        second = cs.create_item(self.db, creator="alice", title="任务 B")
        parent = cs.add_comment(self.db, first, "alice", "A 的评论")
        request = SimpleNamespace(state=SimpleNamespace(user=ALICE))
        with self.assertRaises(HTTPException) as error:
            comment_task(second.id, {"body": "跨任务回复", "parent_id": parent["comment"]["id"]},
                         request, BackgroundTasks(), self.db)
        self.assertEqual(error.exception.status_code, 404)

    def test_comment_mention_queues_once_without_reassigning(self):
        from types import SimpleNamespace
        from fastapi import BackgroundTasks
        from routes.tasks_api import comment_task
        from models.collab import WorkItemRun
        team = self._team()
        agent = self._agent()
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="member"))
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="讨论任务", team_id=str(team.id))
        request = SimpleNamespace(state=SimpleNamespace(user=ALICE))
        payload = {"body": "请检查方案", "agent_mentions": [agent.id], "idempotency_key": "same-request"}
        first = comment_task(task.id, payload, request, BackgroundTasks(), self.db)
        second = comment_task(task.id, payload, request, BackgroundTasks(), self.db)
        self.assertEqual(first["comment"]["id"], second["comment"]["id"])
        self.assertEqual(self.db.query(WorkItemComment).count(), 1)
        self.assertEqual(self.db.query(WorkItemRun).count(), 1)
        self.assertIsNone(task.assignee_id)

    def test_member_and_agent_comments_persist_with_distinct_identity(self):
        team = self._team()
        task = cs.create_item(self.db, creator="alice", title="协作任务", team_id=str(team.id))
        human = cs.add_comment(self.db, task, "alice", "请补充方案")
        agent = cs.add_comment(self.db, task, "7", "方案已补充", author_kind="agent",
                               originator_id="alice", source_run_id="run-7")
        duplicate = cs.add_comment(self.db, task, "7", "重复结果", author_kind="agent",
                                   originator_id="alice", source_run_id="run-7")
        rows = self.db.query(WorkItemComment).order_by(WorkItemComment.id).all()
        self.assertEqual(len(rows), 2)
        self.assertEqual([row.author_kind for row in rows], ["member", "agent"])
        self.assertEqual(agent["comment"]["id"], duplicate["comment"]["id"])
        self.assertTrue(duplicate["deduped"])
        self.assertEqual(human["comment"]["body"], "请补充方案")

    def test_agent_actions_create_comment_and_subtask_once(self):
        from services.team_agent_actions import apply_run_actions
        team = self._team()
        agent = self._agent()
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="member"))
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="总任务", team_id=str(team.id))
        cs.record_run(self.db, task, "test-run", status="running", agent_id=agent.id, originator_id="alice")
        reply = '<team_actions>{"actions":[{"type":"comment","body":"正在处理"},{"type":"create_subtask","title":"查资料"}]}</team_actions>'
        first = apply_run_actions(self.db, "test-run", task, agent, reply)
        second = apply_run_actions(self.db, "test-run", task, agent, reply)
        self.assertEqual([row["result_ref"] for row in first], [row["result_ref"] for row in second])
        self.assertEqual(self.db.query(WorkItemComment).count(), 1)
        self.assertEqual(self.db.query(WorkItem).count(), 2)

    def test_leader_dispatches_rostered_agent_once(self):
        from services.team_agent_actions import apply_run_actions

        team = self._team()
        leader = self._agent(name="团队领导者")
        worker = self._agent(name="执行成员")
        ts.update_execution_profile(self.db, team, leader.id, "")
        ts.add_agent_member(self.db, team, worker.id, "alice")
        task = cs.create_item(self.db, creator="alice", title="领导者协调任务",
                              team_id=str(team.id), assignee_kind="agent",
                              assignee_id=str(leader.id), status="todo",
                              triage_state="triaged")
        cs.record_run(self.db, task, "leader-dispatches-roster-agent",
                      status="running", agent_id=leader.id, originator_id="alice")
        reply = (f'<team_actions>{{"actions":['
                 f'{{"type":"create_subtask","title":"执行核查",'
                 f'"assignee_id":{worker.id}}},'
                 f'{{"type":"set_status","task_id":{task.id},"status":"in_progress"}}'
                 f']}}</team_actions>')

        first = apply_run_actions(self.db, "leader-dispatches-roster-agent", task, leader, reply)
        second = apply_run_actions(self.db, "leader-dispatches-roster-agent", task, leader, reply)

        child = self.db.query(WorkItem).filter_by(parent_id=task.id).one()
        runs = self.db.query(WorkItemRun).filter_by(work_item_id=child.id,
                                                    agent_id=worker.id).all()
        self.db.refresh(task)
        self.assertEqual(child.assignee_id, str(worker.id))
        self.assertEqual([run.status for run in runs], ["queued"])
        self.assertEqual(task.status, "in_progress")
        self.assertEqual(len(first), 2)
        self.assertTrue(all(action.get("deduped") for action in second))

    def test_worker_agent_comment_wakes_team_leader_once(self):
        from models.collab import WorkItemRun
        from services.team_agent_actions import apply_run_actions
        team = self._team()
        leader = self._agent(name="团队领导者")
        worker = self._agent(name="执行成员")
        team.leader_agent_id = leader.id
        self.db.add_all([
            TeamAgentMember(team_id=team.id, agent_id=leader.id, role="leader"),
            TeamAgentMember(team_id=team.id, agent_id=worker.id, role="member"),
        ])
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="Leader 回路", team_id=str(team.id),
                              status="in_progress", triage_state="triaged")
        cs.record_run(self.db, task, "worker-run", status="running", agent_id=worker.id,
                      originator_id="alice")

        result = apply_run_actions(
            self.db, "worker-run", task, worker,
            '<team_actions>{"actions":[{"type":"comment","body":"子任务结果已返回"}]}</team_actions>',
        )

        leader_runs = self.db.query(WorkItemRun).filter_by(
            work_item_id=task.id, agent_id=leader.id, status="queued",
        ).all()
        self.assertEqual(len(leader_runs), 1)
        self.assertIn("子任务结果已返回", leader_runs[0].summary)
        self.assertIn("领导者", leader_runs[0].summary)
        self.assertEqual(result[0]["type"], "comment")

    def test_team_leader_comment_does_not_wake_itself(self):
        team = self._team()
        leader = self._agent(name="团队领导者")
        team.leader_agent_id = leader.id
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=leader.id, role="leader"))
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="领导者自评论", team_id=str(team.id),
                              status="in_progress", triage_state="triaged")
        comment = cs.add_comment(self.db, task, str(leader.id), "处理结果", author_kind="agent",
                                 originator_id="alice", source_run_id="leader-source")

        queued = cs.queue_team_leader_after_agent_comment(
            self.db, task, leader.id, comment["comment"], "alice",
        )

        self.assertIsNone(queued)

    def test_worker_result_waits_for_leader_run_before_task_enters_review(self):
        from unittest.mock import patch
        from models.collab import WorkItemRun
        team = self._team()
        leader = self._agent(name="团队领导者")
        worker = self._agent(name="执行成员")
        team.leader_agent_id = leader.id
        self.db.add_all([
            TeamAgentMember(team_id=team.id, agent_id=leader.id, role="leader"),
            TeamAgentMember(team_id=team.id, agent_id=worker.id, role="member"),
        ])
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="团队协作闭环", team_id=str(team.id),
                              status="in_progress", triage_state="triaged")
        from services.team_agent_actions import visible_context
        self.assertIn("你是本团队领导者", visible_context(self.db, task, leader))
        self.assertIn("你是团队执行成员", visible_context(self.db, task, worker))
        worker_run = cs.record_run(self.db, task, "worker-cycle", status="queued", agent_id=worker.id,
                                   originator_id="alice")
        def model_reply(**kwargs):
            if kwargs["agent_id"] == worker.id:
                return {"conversation_id": 101, "agent_message": {
                    "content": '执行结果已就绪 <team_actions>{"actions":[{"type":"comment","body":"请领导者确认"}]}</team_actions>',
                }}
            return {"conversation_id": 202, "agent_message": {"content": "领导者已确认"}}

        with patch("database.SessionLocal", self.Session), \
             patch("auth.get_user", return_value={"id": "alice", "role": "member", "active": True}), \
             patch("services.llm_providers.get_provider", return_value=object()), \
             patch("services.chat_service.ChatService.send_message", side_effect=model_reply), \
             patch("services.team_agent_actions.visible_context", return_value=""):
            cs.execute_queued_task_run(worker_run.run_id, task.id, worker.id)
            self.db.refresh(task)
            leader_runs = self.db.query(WorkItemRun).filter_by(
                work_item_id=task.id, agent_id=leader.id, status="queued",
            ).order_by(WorkItemRun.id.asc()).all()
            self.db.refresh(worker_run)
            self.assertEqual(task.status, "in_progress")
            self.assertEqual(len(leader_runs), 1,
                f"worker={worker_run.status}: {worker_run.summary}")
            self.assertEqual(json.loads(leader_runs[0].trigger_comment_ids_json), [1, 2])
            from models.collab import WorkItemComment
            merged_comments = self.db.query(WorkItemComment).filter(
                WorkItemComment.work_item_id == task.id,
                WorkItemComment.id.in_(json.loads(leader_runs[0].trigger_comment_ids_json)),
            ).order_by(WorkItemComment.id.asc()).all()
            self.assertIn("执行结果已就绪", merged_comments[0].body)
            self.assertIn("请领导者确认", merged_comments[1].body)
            for leader_run in leader_runs:
                cs.execute_queued_task_run(leader_run.run_id, task.id, leader.id)
                self.db.refresh(task)
            self.assertEqual(task.status, "in_review")

        self.db.refresh(task)
        self.db.refresh(leader_runs[0])
        self.assertEqual([row.status for row in leader_runs], ["succeeded"])
        self.assertEqual(task.status, "in_review")

    def test_successful_child_dispatch_survives_later_action_failure(self):
        from services.team_agent_actions import apply_run_actions, ActionRejected
        from models.collab import WorkItemRun
        team = self._team()
        agent = self._agent()
        worker = self._agent(name="Worker")
        self.db.add_all([TeamAgentMember(team_id=team.id, agent_id=a.id, role="member") for a in (agent, worker)])
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="总任务", team_id=str(team.id),
                              status="in_progress", triage_state="triaged")
        cs.record_run(self.db, task, "partial-run", status="running", agent_id=agent.id, originator_id="alice")
        reply = '<team_actions>{"actions":[{"type":"create_subtask","title":"查资料","assignee_id":' + str(worker.id) + '},{"type":"invalid"}]}</team_actions>'
        with self.assertRaises(ActionRejected):
            apply_run_actions(self.db, "partial-run", task, agent, reply)
        child = self.db.query(WorkItem).filter_by(parent_id=task.id).one()
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=child.id, status="queued").count(), 1)
        with self.assertRaises(ActionRejected):
            apply_run_actions(self.db, "partial-run", task, agent, reply)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=child.id).count(), 1)
        dispatched = self.db.query(WorkItemRun).filter_by(work_item_id=child.id).one()
        dispatched.status = "succeeded"
        child.status = "in_progress"
        self.db.commit()
        with self.assertRaises(ActionRejected):
            apply_run_actions(self.db, "partial-run", task, agent, reply)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=child.id).count(), 1)

    def test_agent_cannot_assign_outside_team(self):
        from services.team_agent_actions import apply_run_actions, ActionRejected
        team = self._team()
        agent = self._agent()
        outside = self._agent(name="外部 Agent")
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id, role="member"))
        self.db.commit()
        task = cs.create_item(self.db, creator="alice", title="总任务", team_id=str(team.id))
        cs.record_run(self.db, task, "denied-run", status="running", agent_id=agent.id, originator_id="alice")
        reply = f'<team_actions>{{"actions":[{{"type":"assign","task_id":{task.id},"assignee_id":{outside.id}}}]}}</team_actions>'
        with self.assertRaises(ActionRejected):
            apply_run_actions(self.db, "denied-run", task, agent, reply)
        self.assertIsNone(task.assignee_id)


class TestTeamMembers(_Base):
    def test_create_creates_owner_membership(self):
        team = self._team()
        self.assertEqual(team.status, "active")
        rows = self.db.query(TeamMember).filter(TeamMember.team_id == team.id).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].user_id, "alice")
        self.assertEqual(rows[0].role, "owner")

    def test_slug_rules_and_conflict(self):
        with self.assertRaises(ts.TeamError):
            ts.create_team(self.db, ALICE, slug="Bad Slug", name="x")
        with self.assertRaises(ts.TeamError):
            ts.create_team(self.db, ALICE, slug="ok-slug", name="  ")
        self._team()
        with self.assertRaises(ts.TeamConflict):
            self._team()

    def test_member_lifecycle_and_quota(self):
        team = self._team()
        team.max_members = 2
        self.db.commit()
        ts.add_member(self.db, team, "bob", "member")
        with self.assertRaises(ts.TeamError):
            ts.add_member(self.db, team, "carol", "member")   # 超上限
        with self.assertRaises(ts.TeamError):
            ts.add_member(self.db, team, "carol", "owner")    # owner 只能转让
        with self.assertRaises(ts.TeamError):
            ts.add_member(self.db, team, "bob", "viewer")     # 重复
        with self.assertRaises(ts.TeamError):
            ts.remove_member(self.db, team, "alice")          # 不能移除 owner
        self.assertTrue(ts.remove_member(self.db, team, "bob"))
        self.assertFalse(ts.remove_member(self.db, team, "bob"))

    def test_transfer_owner_needs_confirm_and_membership(self):
        team = self._team()
        ts.add_member(self.db, team, "bob", "member")
        with self.assertRaises(ts.TeamError):
            ts.transfer_owner(self.db, team, "bob", confirm=False)
        with self.assertRaises(ts.TeamError):
            ts.transfer_owner(self.db, team, "carol", confirm=True)
        team = ts.transfer_owner(self.db, team, "bob", confirm=True)
        self.assertEqual(team.owner_user_id, "bob")
        roles = {r.user_id: r.role for r in self.db.query(TeamMember).filter(
            TeamMember.team_id == team.id).all()}
        self.assertEqual(roles, {"alice": "member", "bob": "owner"})

    def test_non_member_is_404_but_admin_passes(self):
        self._team()
        with self.assertRaises(ts.NotFound):
            ts.get_for_member(self.db, BOB, "agentflow")
        self.assertEqual(ts.get_for_member(self.db, ALICE, "agentflow").slug, "agentflow")
        self.assertEqual(ts.get_for_member(self.db, ADMIN, "agentflow").slug, "agentflow")
        with self.assertRaises(ts.NotFound):
            ts.get_for_member(self.db, ALICE, "nope")

    def test_status_gates_writes(self):
        team = self._team()
        ts.set_status(self.db, team, "archived")
        with self.assertRaises(ts.TeamError):
            ts.add_member(self.db, team, "bob")
        with self.assertRaises(ts.TeamError):
            ts.set_status(self.db, team, "weird")


class TestAssets(_Base):
    def test_claim_and_release(self):
        team = self._team()
        agent = self._agent(owner="alice")
        self.assertEqual(agent.owner_kind, "personal")
        result = ts.claim_asset(self.db, team, "alice", "agents", agent.id)
        self.assertEqual(result["team_id"], team.id)
        self.assertEqual(result["owner_kind"], "team")
        self.assertEqual(ts.list_agent_members(self.db, team)[0]["agent_id"], agent.id)
        self.db.refresh(agent)
        self.assertEqual(agent.owner_id, "alice")   # owner_id 不动（零回填）
        # 再 claim 幂等
        again = ts.claim_asset(self.db, team, "alice", "agents", agent.id)
        self.assertEqual(again["team_id"], team.id)
        # release 回个人
        released = ts.release_asset(self.db, team, "alice", "agents", agent.id)
        self.assertEqual(released["owner_kind"], "personal")
        self.assertIsNone(released["team_id"])

    def test_cannot_claim_others_or_cross_team(self):
        team = self._team()
        other = ts.create_team(self.db, BOB, slug="dev-qa", name="研发/测试", owner_user_id="bob")
        agent = self._agent(owner="alice")
        with self.assertRaises(ts.TeamError):
            ts.claim_asset(self.db, team, "bob", "agents", agent.id)   # 不是自己的
        ts.claim_asset(self.db, team, "alice", "agents", agent.id)
        with self.assertRaises(ts.TeamError):
            ts.claim_asset(self.db, other, "bob", "agents", agent.id)  # 已属别的团队

    def test_agent_quota(self):
        team = self._team()
        team.max_agents = 1
        self.db.commit()
        a1, a2 = self._agent(name="a1"), self._agent(name="a2")
        ts.claim_asset(self.db, team, "alice", "agents", a1.id)
        with self.assertRaises(ts.TeamError):
            ts.claim_asset(self.db, team, "alice", "agents", a2.id)

    def test_unknown_kind_and_asset(self):
        team = self._team()
        with self.assertRaises(ts.TeamError):
            ts.claim_asset(self.db, team, "alice", "orchestrations", 1)
        with self.assertRaises(ts.NotFound):
            ts.claim_asset(self.db, team, "alice", "agents", 999)

    def test_list_assets_and_counts(self):
        team = self._team()
        agent = self._agent()
        ts.claim_asset(self.db, team, "alice", "agents", agent.id)
        assets = ts.list_assets(self.db, team)
        self.assertEqual(len(assets["agents"]), 1)
        self.assertEqual(len(assets["tools"]), 0)
        self.assertEqual(ts.asset_counts(self.db, team)["agents"], 1)
        self.assertEqual(set(assets), {"agents", "workflows", "tools", "knowledge_sources", "domains"})


class TestUnifiedTeam(_Base):
    def test_team_routes_enforce_member_and_admin_permissions(self):
        from fastapi import HTTPException, Request
        from routes.teams_api import add_team_agent, delete_team, get_team
        team = self._team()
        agent = self._agent()

        def request(user):
            return Request({"type": "http", "method": "GET", "path": "/api/teams", "headers": [],
                            "state": {"user": user}})

        with self.assertRaises(HTTPException) as ctx:
            get_team(team.slug, request(BOB), self.db)
        self.assertEqual(ctx.exception.status_code, 404)
        with self.assertRaises(HTTPException) as ctx:
            delete_team(team.slug, request(ALICE), self.db)
        self.assertEqual(ctx.exception.status_code, 403)
        row = add_team_agent(team.slug, {"agent_id": agent.id}, request(ALICE), self.db)
        self.assertEqual(row["member"]["agent_id"], agent.id)
        self.assertEqual(len(get_team(team.slug, request(ALICE), self.db)["agent_members"]), 1)

    def test_deleting_non_leader_agent_clears_team_roster(self):
        from fastapi import Request
        from unittest.mock import patch
        from routes.agents_api import api_delete_agent
        team = self._team()
        agent = self._agent()
        agent_id = agent.id
        ts.add_agent_member(self.db, team, agent_id, "alice")
        request = Request({"type": "http", "method": "DELETE", "path": f"/api/agents/{agent_id}",
                           "headers": [], "state": {"user": ALICE}, "client": ("127.0.0.1", 1)})
        with patch("routes.agents_api.log_audit"):
            self.assertEqual(api_delete_agent(agent_id, request, self.db)["status"], "deleted")
        self.assertEqual(self.db.query(TeamAgentMember).filter_by(agent_id=agent_id).count(), 0)

    def test_startup_migration_preserves_even_known_test_teams(self):
        from migrations import m044_remove_known_mysql_test_teams
        team = ts.create_team(self.db, ALICE, "mysql-888987", "MySQL 团队 888987")
        ts.set_status(self.db, team, "paused")
        team_id = team.id
        connection = self.engine.raw_connection()
        try:
            m044_remove_known_mysql_test_teams(connection, "mysql")
            connection.commit()
        finally:
            connection.close()
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(Team, team_id))

    def test_known_empty_test_team_cleanup_preserves_real_team(self):
        from services.team_maintenance import cleanup_known_test_teams
        test_team = ts.create_team(self.db, ALICE, "mysql-888987", "MySQL 团队 888987")
        ts.set_status(self.db, test_team, "paused")
        real_team = self._team()
        test_id, real_id = test_team.id, real_team.id
        connection = self.engine.raw_connection()
        try:
            self.assertEqual(cleanup_known_test_teams(connection, "mysql"), [test_id])
            self.db.expire_all()
            self.assertIsNotNone(self.db.get(Team, test_id))
            self.assertEqual(cleanup_known_test_teams(connection, "mysql", apply=True), [test_id])
            connection.commit()
        finally:
            connection.close()
        self.db.expire_all()
        self.assertIsNone(self.db.query(Team).filter_by(id=test_id).first())
        self.assertIsNotNone(self.db.query(Team).filter_by(id=real_id).first())

    def test_test_cleanup_preserves_team_with_added_human_member(self):
        from services.team_maintenance import cleanup_known_test_teams
        team = ts.create_team(self.db, ALICE, "mysql-888987", "MySQL 团队 888987")
        ts.add_member(self.db, team, "bob", "member")
        ts.set_status(self.db, team, "paused")
        connection = self.engine.raw_connection()
        try:
            self.assertEqual(cleanup_known_test_teams(connection, "mysql", apply=True), [])
            connection.commit()
        finally:
            connection.close()
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(Team, team.id))

    def test_full_squad_to_team_migration_and_test_cleanup(self):
        from migrations import (m041_migrate_squads_into_teams,
                                m043_unified_team_agent_roster,
                                m044_remove_known_mysql_test_teams)
        from services.team_maintenance import cleanup_known_test_teams
        leader = self._agent()
        reviewer = self._agent(name="评审 Agent")
        squad = ts.create_squad(self.db, "delivery-squad", "研发交付小队", leader.id,
                                instructions="负责交付", created_by="alice")
        member = ts.add_squad_member(self.db, squad, "agent", str(reviewer.id))
        member.role = "expert-reviewer"
        self.db.commit()
        stale = ts.create_team(self.db, ALICE, "mysql-888987", "MySQL 团队 888987")
        stale_id = stale.id
        ts.set_status(self.db, stale, "paused")
        connection = self.engine.raw_connection()
        try:
            for migration in (m041_migrate_squads_into_teams,
                              m043_unified_team_agent_roster,
                              m044_remove_known_mysql_test_teams):
                migration(connection, "mysql")
            self.assertEqual(cleanup_known_test_teams(connection, "mysql", apply=True), [stale_id])
            connection.commit()
        finally:
            connection.close()
        self.db.expire_all()
        team = self.db.query(Team).filter_by(slug="delivery-squad").one()
        self.assertEqual(team.instructions, "负责交付")
        self.assertEqual(team.leader_agent_id, leader.id)
        self.assertEqual({r.agent_id: r.role for r in self.db.query(TeamAgentMember).filter_by(team_id=team.id)},
                         {leader.id: "leader", reviewer.id: "expert-reviewer"})
        self.assertIsNone(self.db.query(Team).filter_by(id=stale_id).first())

    def test_legacy_squad_uses_unified_team_permissions(self):
        from models.teams import Squad
        leader = self._agent()
        team = self._team()
        ts.update_execution_profile(self.db, team, leader.id, "")
        alias = Squad(slug="legacy-agentflow", name="Old team projection",
                      leader_agent_id=leader.id, created_by="stale-user")
        self.db.add(alias)
        self.db.flush()
        team.legacy_squad_id = alias.id
        self.db.commit()
        ts.add_member(self.db, team, "bob", "member")
        ts.assert_can_read_squad(self.db, team, BOB)
        with self.assertRaises(ts.SquadForbidden):
            ts.assert_can_manage_squad(self.db, team, BOB)
        with self.assertRaises(ts.NotFound):
            ts.assert_can_read_squad(self.db, team, CAROL)
        self.assertEqual(ts.list_squads(self.db, CAROL), [])

    def test_only_empty_team_can_be_deleted(self):
        team = self._team()
        agent = self._agent()
        ts.add_agent_member(self.db, team, agent.id, "alice")
        with self.assertRaises(ts.TeamConflict):
            ts.delete_empty_team(self.db, team)
        ts.remove_agent_member(self.db, team, agent.id)
        ts.delete_empty_team(self.db, team)
        self.assertIsNone(self.db.query(Team).filter_by(id=team.id).first())
        self.assertEqual(self.db.query(TeamMember).filter_by(team_id=team.id).count(), 0)

    def test_agent_roster_is_independent_of_asset_ownership(self):
        team = self._team()
        agent = self._agent()
        row = ts.add_agent_member(self.db, team, agent.id, "alice")
        self.assertEqual(row.role, "member")
        self.assertIsNone(agent.team_id)
        self.assertEqual(ts.list_agent_members(self.db, team)[0]["name"], agent.name)
        with self.assertRaises(ts.TeamError):
            ts.add_agent_member(self.db, team, agent.id, "alice")
        ts.update_execution_profile(self.db, team, agent.id, "负责架构设计")
        self.assertEqual(self.db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent.id).one().role, "leader")
        with self.assertRaises(ts.TeamError):
            ts.remove_agent_member(self.db, team, agent.id)
        ts.update_execution_profile(self.db, team, None, "")
        self.assertEqual(self.db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent.id).one().role, "member")
        self.assertTrue(ts.remove_agent_member(self.db, team, agent.id))

    def test_team_dispatch_uses_leader_and_dedupes(self):
        team = self._team()
        agent = self._agent()
        ts.update_execution_profile(self.db, team, agent.id, "测试")
        task = cs.create_item(self.db, creator="alice", title="修复任务")
        first = ts.assign_task_to_team(self.db, team, "alice", task.id)
        self.assertFalse(first["deduped"])
        self.assertEqual(first["leader_task"]["assignee_id"], str(agent.id))
        self.assertTrue(ts.assign_task_to_team(self.db, team, "alice", task.id)["deduped"])

    def test_revoked_public_leader_stops_new_team_dispatch(self):
        team = self._team()
        agent = self._agent(name="撤回共享的领导者", owner="bob")
        agent.visibility = "public"
        self.db.commit()
        ts.update_execution_profile(self.db, team, agent.id, "协作")
        task = cs.create_item(self.db, creator="alice", title="撤权后的团队任务")
        assigned = ts.assign_task_to_team(self.db, team, "alice", task.id)
        leader_task = self.db.get(WorkItem, assigned["leader_task"]["id"])
        leader_task.status = "in_progress"
        leader_task.triage_state = "triaged"
        self.db.commit()

        agent.visibility = "private"
        self.db.commit()

        with self.assertRaisesRegex(ts.TeamConflict, "撤回公开权限"):
            ts.assign_task_to_team(self.db, team, "alice", task.id)
        from services.collab_service import resolve_auto_dispatch
        decision = resolve_auto_dispatch(self.db, leader_task)
        self.assertFalse(decision["ready"])
        self.assertEqual(decision["reason"], "agent_share_revoked")

    def test_old_squad_agent_members_migrate_even_if_asset_belongs_elsewhere(self):
        from models.teams import Squad
        from migrations import m043_unified_team_agent_roster
        leader = self._agent()
        other = self._agent(name="协作者")
        team = self._team()
        ts.update_execution_profile(self.db, team, leader.id, "")
        alias = Squad(slug="legacy-agentflow", name="Old team projection",
                      leader_agent_id=leader.id, created_by="alice")
        self.db.add(alias)
        self.db.flush()
        team.legacy_squad_id = alias.id
        self.db.commit()
        squad = team
        reviewer = ts.add_squad_member(self.db, squad, "agent", str(other.id))
        reviewer.role = "expert-reviewer"
        self.db.commit()
        connection = self.engine.raw_connection()
        try:
            m043_unified_team_agent_roster(connection, "mysql")
            connection.commit()
        finally:
            connection.close()
        self.db.expire_all()
        self.assertEqual({m.agent_id for m in self.db.query(TeamAgentMember).filter_by(team_id=team.id).all()},
                         {leader.id, other.id})
        self.assertEqual(self.db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=other.id).one().role,
                         "expert-reviewer")
        self.assertIsNone(other.team_id)


class TestSquad(_Base):
    def test_create_requires_active_leader(self):
        dead = self._agent(name="归档 leader", status="archived")
        with self.assertRaises(ts.TeamConflict):
            ts.create_squad(self.db, slug="sq-dead", name="x", leader_agent_id=dead.id)
        with self.assertRaises(ts.TeamError):
            ts.create_squad(self.db, slug="sq", name="x", leader_agent_id=999)
        squad = self._squad()
        with self.assertRaises(ts.TeamConflict):
            self._squad(slug="code-review")

    def test_archived_leader_does_not_advance_or_enqueue_squad_task(self):
        squad = self._squad()
        task = cs.create_item(self.db, creator="alice", title="交给小队",
                              status="todo", triage_state="triaged")
        assigned = ts.assign_task_to_squad(self.db, squad, "alice", task.id)
        child = self.db.query(WorkItem).filter_by(id=assigned["leader_task"]["id"]).one()
        leader = self.db.query(Agent).filter_by(id=squad.leader_agent_id).one()
        leader.status = "archived"
        self.db.commit()

        run = cs.queue_auto_dispatch(self.db, task, "alice")

        self.assertIsNone(run)
        self.db.refresh(child)
        self.assertEqual(child.status, "todo")
        self.assertEqual(child.triage_state, "triaged")
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=child.id).count(), 0)

    def test_member_pool_dedupe_and_kinds(self):
        squad = self._squad()
        agent = self._agent(name="审查 Agent")
        ts.add_squad_member(self.db, squad, "agent", str(agent.id))
        ts.add_squad_member(self.db, squad, "member", "bob")
        with self.assertRaises(ts.TeamError):
            ts.add_squad_member(self.db, squad, "agent", str(agent.id))
        with self.assertRaises(ts.TeamError):
            ts.add_squad_member(self.db, squad, "robot", "x")
        self.assertTrue(ts.remove_squad_member(self.db, squad, "member", "bob"))
        self.assertFalse(ts.remove_squad_member(self.db, squad, "member", "bob"))

    def test_archive_semantics(self):
        squad = self._squad()
        leader = self.db.query(Agent).filter(Agent.id == squad.leader_agent_id).first()
        leader.status = "archived"
        self.db.commit()
        with self.assertRaises(ts.TeamConflict):
            ts.archive_squad(self.db, squad)     # leader_bound
        leader.status = "active"
        self.db.commit()
        squad = ts.archive_squad(self.db, squad)
        self.assertEqual(squad.status, "archived")
        with self.assertRaises(ts.TeamError):
            ts.add_squad_member(self.db, squad, "member", "bob")

    def test_assign_creates_leader_task_and_dedupes(self):
        squad = self._squad()
        task = cs.create_item(self.db, creator="alice", title="修复构建")
        result = ts.assign_task_to_squad(self.db, squad, "alice", task.id)
        self.assertFalse(result["deduped"])
        leader_task = result["leader_task"]
        self.assertTrue(leader_task["is_leader_task"])
        self.assertEqual(leader_task["assignee_kind"], "agent")
        self.assertEqual(leader_task["assignee_id"], str(squad.leader_agent_id))
        self.assertEqual(leader_task["parent_id"], task.id)
        self.db.refresh(task)
        self.assertEqual(task.assignee_kind, "team")
        self.assertEqual(task.assignee_id, str(squad.id))
        self.assertEqual(task.squad_id, squad.legacy_squad_id)
        # 重复指派不产生第二条
        again = ts.assign_task_to_squad(self.db, squad, "alice", task.id)
        self.assertTrue(again["deduped"])
        self.assertEqual(again["leader_task"]["id"], leader_task["id"])
        self.assertEqual(self.db.query(WorkItem).filter(
            WorkItem.is_leader_task == 1).count(), 1)

    def test_assign_gates(self):
        squad = self._squad()
        with self.assertRaises(ts.NotFound):
            ts.assign_task_to_squad(self.db, squad, "alice", 999)
        ts.archive_squad(self.db, squad)
        task = cs.create_item(self.db, creator="alice", title="t")
        with self.assertRaises(ts.TeamError):
            ts.assign_task_to_squad(self.db, squad, "alice", task.id)

    def test_squads_own_no_assets(self):
        squad = self._squad()
        self.assertFalse(hasattr(squad, "team_id"))


class TestTeamRoutes(unittest.TestCase):
    """路由层：非成员 404、leader_bound 409（确认 main 已挂载）。"""

    def setUp(self):
        import json
        import tempfile
        from unittest.mock import patch

        import auth
        import config
        import database
        from fastapi.testclient import TestClient
        from passwords import hash_password
        from services import cluster_store, session_service, user_store

        self.tmp = tempfile.TemporaryDirectory()
        self.users_file = os.path.join(self.tmp.name, "users.json")
        self.audit_file = os.path.join(self.tmp.name, "audit.jsonl")
        from tests._mysql_harness import reset_mysql_test_engine
        self.engine = reset_mysql_test_engine()
        self.Session2 = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self._patchers = [
            patch.object(auth, "_users_file", return_value=self.users_file),
            patch.object(auth, "_audit_file", return_value=self.audit_file),
            patch.object(session_service, "SessionLocal", self.Session2),
            patch.object(cluster_store, "SessionLocal", self.Session2),
            patch.object(user_store, "SessionLocal", self.Session2),
            patch.object(database, "SessionLocal", self.Session2),
            patch.object(config, "DEPLOY_MODE", "localhost"),
            patch.object(config, "AUTH_DEBUG_HEADER_ENABLED", False),
        ]
        for p in self._patchers:
            p.start()
        from database import get_db
        from main import app as _app

        def _override_db():
            db = self.Session2()
            try:
                yield db
            finally:
                db.close()

        self._app, self._get_db = _app, get_db
        _app.dependency_overrides[get_db] = _override_db
        us = []
        for uid, role in (("alice", "member"), ("bob", "member"), ("carol", "member"), ("root", "admin")):
            us.append({"id": uid, "name": uid, "role": role,
                       "password_hash": hash_password("correct-horse-battery-staple"),
                       "must_change_password": False, "project_ids": [],
                       "custom_permissions": [], "active": True})
        with open(self.users_file, "w", encoding="utf-8") as f:
            json.dump({"users": us}, f)

    def tearDown(self):
        from services import cluster_store

        cluster_store.truncate_rate_limits()
        self._app.dependency_overrides.pop(self._get_db, None)
        for p in reversed(self._patchers):
            p.stop()
        self.tmp.cleanup()

    def _client(self, uid):
        from fastapi.testclient import TestClient
        from main import app

        c = TestClient(app, client=("127.0.0.1", 50000))
        r = c.post("/api/auth/login", json={"user_id": uid, "password": "correct-horse-battery-staple"})
        self.assertEqual(r.status_code, 200, r.text)
        return c

    def _ensure_workspace_members(self, *user_ids):
        db = self.Session2()
        try:
            workspace_id = db.execute(text(
                "SELECT id FROM workspaces WHERE slug='default'")).scalar_one()
            for uid in user_ids:
                if not db.query(WorkspaceMember.id).filter_by(
                        workspace_id=workspace_id, user_id=uid).first():
                    db.add(WorkspaceMember(workspace_id=workspace_id, user_id=uid,
                                           role="member"))
            db.commit()
            return workspace_id
        finally:
            db.close()

    def _seed_team_agent_and_task(self, team_slug, workspace_id, *, project_task=False):
        from models.teams import Team

        db = self.Session2()
        try:
            team = db.query(Team).filter_by(slug=team_slug).one()
            leader = Agent(name="Team route leader", owner_id="alice", runtime="codex",
                           model_provider="openai", model_name="test-model",
                           api_key_encrypted="", status="active")
            db.add(leader)
            db.flush()
            project_id = None
            if project_task:
                from models.project import Project
                project = Project(owner_id="alice", workspace_id=workspace_id,
                                  name="Team execution project", visibility="private")
                db.add(project)
                db.flush()
                project_id = project.id
            task = cs.create_item(db, creator="alice", title="Team route task",
                                  workspace_id=workspace_id, team_id=str(team.id),
                                  project_id=project_id,
                                  status="todo", triage_state="triaged")
            db.commit()
            result = (leader.id, task.id, project_id)
            return result
        finally:
            db.close()

    def test_non_member_404_and_member_200(self):
        alice = self._client("alice")
        r = alice.post("/api/teams", json={"slug": "agentflow", "name": "AgentFlow"})
        self.assertEqual(r.status_code, 200, r.text)
        bob = self._client("bob")
        self.assertEqual(bob.get("/api/teams/agentflow").status_code, 404)
        self.assertEqual(alice.get("/api/teams/agentflow").status_code, 200)
        # 管理员可见
        root = self._client("root")
        self.assertEqual(root.get("/api/teams/agentflow").status_code, 200)

    def test_team_directory_marks_task_assignment_capability_without_exposing_membership(self):
        alice = self._client("alice")
        created = alice.post("/api/teams", json={"slug": "assignment-directory", "name": "指派团队"})
        self.assertEqual(created.status_code, 200, created.text)
        member = alice.post("/api/teams/assignment-directory/members",
                            json={"user_id": "bob", "role": "member"})
        self.assertEqual(member.status_code, 200, member.text)
        public = alice.put("/api/teams/assignment-directory/visibility", json={"visibility": "public"})
        self.assertEqual(public.status_code, 200, public.text)

        def capability(client, slug="assignment-directory"):
            listing = client.get("/api/teams")
            self.assertEqual(listing.status_code, 200, listing.text)
            team = next(team for team in listing.json()["teams"] if team["slug"] == slug)
            return team.get("can_assign_tasks")

        self.assertIs(capability(alice), True)
        self.assertIs(capability(self._client("bob")), True)
        self.assertIs(capability(self._client("carol")), False)
        self.assertIs(capability(self._client("root")), True)

    def test_revoked_public_agent_is_redacted_from_existing_team_reference(self):
        alice = self._client("alice")
        created = alice.post("/api/teams", json={"slug": "live-share", "name": "实时共享团队"})
        self.assertEqual(created.status_code, 200, created.text)
        added_bob = alice.post("/api/teams/live-share/members", json={"user_id": "bob", "role": "member"})
        self.assertEqual(added_bob.status_code, 200, added_bob.text)
        added_carol = alice.post("/api/teams/live-share/members", json={"user_id": "carol", "role": "member"})
        self.assertEqual(added_carol.status_code, 200, added_carol.text)

        db = self.Session2()
        try:
            shared_agent = Agent(name="PRIVATE_AFTER_REVOKE_745", owner_id="bob",
                                 runtime="claude_code", model_provider="deepseek",
                                 model_name="private-model-745", api_key_encrypted="",
                                 status="active", visibility="public")
            db.add(shared_agent)
            db.commit()
            db.refresh(shared_agent)
            agent_id = shared_agent.id
        finally:
            db.close()
        added_agent = alice.post("/api/teams/live-share/agents", json={"agent_id": agent_id})
        self.assertEqual(added_agent.status_code, 200, added_agent.text)
        configured = alice.put("/api/teams/live-share/execution",
                              json={"leader_agent_id": agent_id, "instructions": "协作目标"})
        self.assertEqual(configured.status_code, 200, configured.text)

        db = self.Session2()
        try:
            shared_agent = db.get(Agent, agent_id)
            shared_agent.visibility = "private"
            db.commit()
        finally:
            db.close()
        response = self._client("carol").get("/api/teams/live-share")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertIsNone(body["team"]["leader_agent_id"])
        self.assertEqual(body["team"]["owner_user_id"], "alice")
        self.assertIsNone(body["team"]["leader_name"])
        self.assertEqual(body["agent_members"][0]["name"], "已撤回公开权限的 Agent")
        self.assertEqual(body["agent_members"][0]["status"], "unavailable")
        serialized = json.dumps(body, ensure_ascii=False)
        self.assertNotIn("PRIVATE_AFTER_REVOKE_745", serialized)
        self.assertNotIn("private-model-745", serialized)

        # Even the team owner cannot keep a revoked external Agent as its execution leader.
        changed = self._client("alice").put("/api/teams/live-share/execution",
            json={"leader_agent_id": agent_id, "instructions": "再次设为领导者"})
        self.assertEqual(changed.status_code, 400, changed.text)
        cleared = self._client("alice").put("/api/teams/live-share/execution",
            json={"leader_agent_id": None, "instructions": "清理撤回的领导者"})
        self.assertEqual(cleared.status_code, 200, cleared.text)
        removed = self._client("alice").delete(f"/api/teams/live-share/agents/{agent_id}")
        self.assertEqual(removed.status_code, 200, removed.text)

    def test_leader_bound_is_409(self):
        alice = self._client("alice")
        db = self.Session2()
        try:
            leader = Agent(name="归档 leader", owner_id="alice", runtime="claude_code",
                           model_provider="deepseek", model_name="deepseek-flash",
                           api_key_encrypted="", status="archived")
            db.add(leader)
            db.commit()
            db.refresh(leader)
            leader_id = leader.id
        finally:
            db.close()
        r = alice.post("/api/squads", json={"slug": "sq-1", "name": "小队", "leader_agent_id": leader_id})
        self.assertEqual(r.status_code, 409, r.text)

    def test_owner_team_assignment_queues_one_leader_run(self):
        from unittest.mock import patch

        workspace_id = self._ensure_workspace_members("alice")
        alice = self._client("alice")
        created = alice.post("/api/teams", json={"slug": "queued-team", "name": "排队团队"})
        self.assertEqual(created.status_code, 200, created.text)
        leader_id, task_id, project_id = self._seed_team_agent_and_task(
            "queued-team", workspace_id, project_task=True,
        )
        configured = alice.put("/api/teams/queued-team/execution",
                               json={"leader_agent_id": leader_id, "instructions": "分派任务"})
        self.assertEqual(configured.status_code, 200, configured.text)

        with patch("services.collab_service.execute_queued_task_run") as execute:
            first = alice.post("/api/teams/queued-team/assign", json={"task_id": task_id})
            self.assertEqual(first.status_code, 200, first.text)
            first_body = first.json()
            self.assertFalse(first_body["deduped"])
            leader_task_id = first_body["leader_task"]["id"]
            self.assertEqual(first_body["run"]["status"], "queued")

            db = self.Session2()
            try:
                runs = db.query(WorkItemRun).filter_by(work_item_id=leader_task_id,
                                                       agent_id=leader_id).all()
                self.assertEqual([row.status for row in runs], ["queued"])
            finally:
                db.close()

            second = alice.post("/api/teams/queued-team/assign", json={"task_id": task_id})
            self.assertEqual(second.status_code, 200, second.text)
            self.assertTrue(second.json()["deduped"])
            self.assertEqual(execute.call_count, 1)

        db = self.Session2()
        try:
            leader_task = db.query(WorkItem).filter_by(parent_id=task_id,
                                                       is_leader_task=1).one()
            self.assertEqual(leader_task.project_id, project_id)
            self.assertEqual(db.query(WorkItemRun).filter_by(work_item_id=leader_task_id,
                                                              agent_id=leader_id).count(), 1)
        finally:
            db.close()

    def test_team_member_can_read_comment_but_cannot_manage(self):
        workspace_id = self._ensure_workspace_members("alice", "bob")
        alice = self._client("alice")
        created = alice.post("/api/teams", json={"slug": "member-team", "name": "成员团队"})
        self.assertEqual(created.status_code, 200, created.text)
        added = alice.post("/api/teams/member-team/members",
                           json={"user_id": "bob", "role": "member"})
        self.assertEqual(added.status_code, 200, added.text)
        leader_id, task_id, _ = self._seed_team_agent_and_task("member-team", workspace_id)
        configured = alice.put("/api/teams/member-team/execution",
                               json={"leader_agent_id": leader_id, "instructions": "分派任务"})
        self.assertEqual(configured.status_code, 200, configured.text)
        bob = self._client("bob")

        detail = bob.get(f"/api/tasks/{task_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        comment = bob.post(f"/api/tasks/{task_id}/comment", json={"body": "成员补充信息"})
        self.assertEqual(comment.status_code, 200, comment.text)

        denied_agent = bob.post("/api/teams/member-team/agents", json={"agent_id": leader_id})
        denied_execution = bob.put("/api/teams/member-team/execution",
                                   json={"leader_agent_id": leader_id, "instructions": "越权"})
        denied_dispatch = bob.post("/api/teams/member-team/assign", json={"task_id": task_id})
        self.assertEqual(denied_agent.status_code, 403, denied_agent.text)
        self.assertEqual(denied_execution.status_code, 403, denied_execution.text)
        self.assertEqual(denied_dispatch.status_code, 403, denied_dispatch.text)

        db = self.Session2()
        try:
            self.assertEqual(db.query(WorkItemComment).filter_by(work_item_id=task_id,
                                                                 author_id="bob").count(), 1)
            self.assertEqual(db.query(TeamAgentMember).filter_by(team_id=created.json()["team"]["id"]).count(), 1)
            self.assertEqual(db.query(WorkItem).filter_by(parent_id=task_id,
                                                          is_leader_task=1).count(), 0)
        finally:
            db.close()
