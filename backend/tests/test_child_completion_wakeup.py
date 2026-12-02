"""Parent synthesis is driven by a closed child barrier, not each child reply."""
import unittest
from sqlalchemy.orm import sessionmaker
from models import Base
from models.agent import Agent
from models.collab import WorkItemRun, WorkItemComment
from models.conversation import Conversation
from services import collab_service as cs
from time_utils import utcnow


class ChildCompletionWakeupTests(unittest.TestCase):
    def setUp(self):
        from tests._mysql_harness import reset_mysql_test_engine
        self.engine = reset_mysql_test_engine()
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        from models.workspace import Workspace, WorkspaceMember
        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        self.db.commit()
        agent = Agent(owner_id='alice', name='Leader', status='standby',
                      model_provider='openai', model_name='test', api_key_encrypted='')
        self.db.add(agent)
        self.db.commit()
        self.parent = cs.create_item(self.db, creator='alice', title='Synthesize',
            status='in_progress', triage_state='triaged', assignee_kind='agent', assignee_id=str(agent.id))
        self.children = [cs.create_item(self.db, creator='alice', title=f'Part {i}',
            parent_id=self.parent.id, status='todo', triage_state='triaged') for i in range(2)]

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def close(self):
        cs.change_status(self.db, self.children[0], 'alice', 'done')
        cs.change_status(self.db, self.children[1], 'alice', 'cancelled')

    def test_only_last_terminal_child_queues_parent_once(self):
        cs.change_status(self.db, self.children[0], 'alice', 'done')
        self.assertEqual(self.db.query(WorkItemRun).count(), 0)
        cs.change_status(self.db, self.children[1], 'alice', 'cancelled')
        runs = self.db.query(WorkItemRun).all()
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].work_item_id, self.parent.id)
        self.assertEqual(runs[0].originator_id, 'alice')
        comment = self.db.query(WorkItemComment).filter_by(work_item_id=self.parent.id).one()
        self.assertEqual(comment.author_kind, 'system')
        self.assertIn('取消', comment.body)
        cs.change_status(self.db, self.children[1], 'alice', 'done')
        self.assertEqual(self.db.query(WorkItemRun).count(), 1)

    def test_run_admission_rejects_a_task_whose_workspace_is_gone(self):
        from unittest.mock import patch

        with patch("services.workspaces.lock_workspace_for_admission",
                   side_effect=ValueError("工作区不存在或已删除")) as admission:
            with self.assertRaisesRegex(ValueError, "工作区"):
                cs.record_run(self.db, self.parent, "deleted-workspace-run", agent_id=1)

        admission.assert_called_once()
        self.assertEqual(self.db.query(WorkItemRun).filter_by(
            run_id="deleted-workspace-run").count(), 0)

    def test_record_run_does_not_create_orphan_for_missing_workspace(self):
        from types import SimpleNamespace

        task = SimpleNamespace(
            id=987654321, workspace_id=987654321, creator_id="alice",
            originator_id="alice", accountable_id="alice", team_id=None,
            squad_id=None, assignee_kind=None, assignee_id=None, is_leader_task=False,
        )
        with self.assertRaisesRegex(ValueError, "工作区"):
            cs.record_run(self.db, task, "real-missing-workspace-run", agent_id=1)

        self.assertEqual(self.db.query(WorkItemRun).filter_by(
            run_id="real-missing-workspace-run").count(), 0)

    def test_comment_admission_rejects_missing_workspace_before_persisting(self):
        from types import SimpleNamespace

        task = SimpleNamespace(
            id=987654322, workspace_id=987654322, creator_id="alice",
            originator_id="alice", accountable_id="alice", assignee_kind=None,
            assignee_id=None,
        )
        with self.assertRaisesRegex(ValueError, "工作区"):
            cs.add_comment(self.db, task, "alice", "不应成为孤儿评论", author_kind="agent")

        self.assertEqual(self.db.query(WorkItemComment).filter_by(
            work_item_id=task.id).count(), 0)

    def test_child_barrier_wakeup_rejects_a_task_whose_workspace_is_gone(self):
        from unittest.mock import patch

        self.children[0].status = "done"
        self.children[1].status = "cancelled"
        self.db.commit()
        with patch("services.workspaces.lock_workspace_for_admission",
                   side_effect=ValueError("工作区不存在或已删除")) as admission:
            result = cs.queue_child_barrier_wakeup(self.db, self.parent)

        admission.assert_called_once()
        self.assertIsNone(result)
        self.assertEqual(self.db.query(WorkItemRun).count(), 0)

    def test_custom_done_category_child_closes_barrier_and_wakes_parent(self):
        from models.task_status import TaskStatusCatalog
        self.db.add(TaskStatusCatalog(
            workspace_id=1, status_key="verified", name="Verified", category="done",
            is_system=False, position=7,
        ))
        self.db.commit()

        cs.change_status(self.db, self.children[0], "alice", "verified")
        self.assertEqual(self.db.query(WorkItemRun).count(), 0)
        cs.change_status(self.db, self.children[1], "alice", "done")

        run = self.db.query(WorkItemRun).filter_by(work_item_id=self.parent.id).one()
        self.assertIn("done 2", run.summary)
        self.assertIn("open 0", run.summary)

    def test_parked_and_human_parents_are_not_activated(self):
        self.parent.status = 'backlog'
        self.db.commit()
        self.close()
        self.assertEqual(self.db.query(WorkItemRun).count(), 0)
        self.parent.status = 'in_progress'
        self.parent.assignee_kind = 'member'
        self.db.commit()
        cs.change_status(self.db, self.children[0], 'alice', 'todo')
        cs.change_status(self.db, self.children[0], 'alice', 'done')
        self.assertEqual(self.db.query(WorkItemRun).count(), 0)

    def test_reopened_child_can_trigger_new_barrier_after_previous_run(self):
        self.close()
        first = self.db.query(WorkItemRun).one()
        first.status = 'succeeded'
        self.db.commit()
        cs.change_status(self.db, self.children[0], 'alice', 'todo')
        cs.change_status(self.db, self.children[0], 'alice', 'done')
        self.assertEqual(self.db.query(WorkItemRun).count(), 2)

    def test_parent_synthesis_receives_authorized_child_results(self):
        cs.add_comment(self.db, self.children[0], "7", "Verified output: 42", author_kind="agent")
        context = cs.child_results_context(self.db, self.parent,
                                           {"id": "alice", "role": "member", "workspace_id": 1})
        self.assertIn("Verified output: 42", context)

    def test_parent_synthesis_excludes_deleted_child_results_before_applying_limit(self):
        child = self.children[0]
        cs.add_comment(self.db, child, "7", "Current child result", author_kind="agent")
        for i in range(3):
            result = cs.add_comment(self.db, child, "7", f"Removed child result {i}",
                                    author_kind="agent")
            self.db.get(WorkItemComment, result["comment"]["id"]).deleted_at = utcnow()
        self.db.commit()

        context = cs.child_results_context(self.db, self.parent,
                                           {"id": "alice", "role": "member", "workspace_id": 1})

        self.assertNotIn("Removed child result", context)
        self.assertIn("Current child result", context)

    def test_running_parent_defers_wakeup_until_run_finishes(self):
        running = cs.record_run(self.db, self.parent, "already-running", status="running", agent_id=1)
        self.close()
        self.assertEqual(self.db.query(WorkItemRun).count(), 1)
        running.status = "succeeded"
        self.db.commit()
        cs.queue_child_barrier_wakeup(self.db, self.parent)
        cs.queue_child_barrier_wakeup(self.db, self.parent)
        self.assertEqual(self.db.query(WorkItemRun).count(), 2)

    def test_child_final_output_is_saved_before_parent_is_woken(self):
        child_run = cs.record_run(self.db, self.children[0], "child-still-writing", status="running", agent_id=1)
        self.close()
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=self.parent.id).count(), 0)
        child_run.status = "succeeded"
        self.db.commit()
        cs.queue_child_barrier_wakeup(self.db, self.parent)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=self.parent.id).count(), 1)

    def test_synthesis_does_not_disclose_inaccessible_child(self):
        self.children[0].creator_id = "bob"
        self.children[0].originator_id = "bob"
        self.db.commit()
        cs.add_comment(self.db, self.children[0], "7", "Bob private result", author_kind="agent")
        context = cs.child_results_context(self.db, self.parent,
                                           {"id": "alice", "role": "member", "workspace_id": 1})
        self.assertNotIn("Bob private result", context)

    def test_child_stage_is_persisted_and_serialized(self):
        child = cs.create_item(self.db, creator="alice", title="Stage one",
                               parent_id=self.parent.id, stage=1)
        self.assertEqual(child.stage, 1)
        self.assertEqual(child.to_dict()["stage"], 1)

    def test_later_stage_finishing_first_does_not_wake_parent(self):
        self.children[0].stage = 1
        self.children[1].stage = 2
        self.db.commit()
        cs.change_status(self.db, self.children[1], 'alice', 'done')
        self.assertEqual(self.db.query(WorkItemRun).count(), 0)
        cs.change_status(self.db, self.children[0], 'alice', 'done')
        run = self.db.query(WorkItemRun).filter_by(work_item_id=self.parent.id).one()
        self.assertIn('阶段 2', run.summary)
        self.assertIn('阶段 1：done 1', run.summary)
        self.assertIn('阶段 2：done 1', run.summary)
        self.assertIn('cancelled 0', run.summary)
        self.assertIn('open 0', run.summary)

    def test_cancelled_stage_closes_barrier_but_is_counted_separately(self):
        self.children[0].stage = 1
        self.children[1].stage = 2
        self.db.commit()
        cs.change_status(self.db, self.children[0], 'alice', 'cancelled')
        run = self.db.query(WorkItemRun).filter_by(work_item_id=self.parent.id).one()
        self.assertIn('阶段 1', run.summary)
        self.assertIn('done 0', run.summary)
        self.assertIn('cancelled 1', run.summary)
        self.assertIn('open 1', run.summary)


    def test_team_parent_wakes_current_team_leader(self):
        from models.teams import Team
        team = Team(slug="review", name="Review", owner_user_id="alice", status="active", leader_agent_id=1)
        self.db.add(team)
        self.db.flush()
        self.parent.assignee_kind = "team"
        self.parent.assignee_id = str(team.id)
        self.db.commit()
        self.close()
        self.assertEqual(self.db.query(WorkItemRun).one().agent_id, 1)

    def test_parent_wakeup_does_not_deduplicate_away_delivered_result(self):
        from unittest.mock import patch
        self.close()
        run = self.db.query(WorkItemRun).one()
        sessions = sessionmaker(bind=self.engine, autoflush=False)
        with patch('database.SessionLocal', sessions), \
             patch('auth.get_user', return_value={'id': 'alice', 'role': 'member', 'active': True}), \
             patch('services.llm_providers.get_provider'), \
             patch('services.chat_service.ChatService.send_message', return_value={
                 'conversation_id': 7, 'agent_message': {'status': 'done', 'content': '42'}}):
            cs.execute_queued_task_run(run.run_id, self.parent.id, run.agent_id)
        self.db.expire_all()
        self.assertEqual(run.summary, '42')
        self.assertEqual(run.conversation_id, 7)
        self.assertEqual(self.db.query(WorkItemComment).filter_by(
            work_item_id=self.parent.id, author_kind='agent', body='42').count(), 1)

    def test_task_run_links_conversation_before_agent_execution_starts(self):
        from unittest.mock import patch
        run = cs.record_run(self.db, self.parent, 'live-transcript',
                            status='queued', agent_id=self.parent.assignee_id and int(self.parent.assignee_id))
        observed = {}
        sessions = sessionmaker(bind=self.engine, autoflush=False)

        def send_message(**kwargs):
            observed.update(kwargs)
            with sessions() as observer:
                live_run = observer.query(WorkItemRun).filter_by(run_id='live-transcript').one()
                observed['conversation_id_at_start'] = live_run.conversation_id
                observed['conversation_at_start'] = observer.query(Conversation).filter_by(
                    id=live_run.conversation_id, channel_type='task', owner_id='alice').first()
                observed['project_snapshot_recorded_at_start'] = getattr(
                    live_run, 'project_snapshot_recorded', False)
                observed['project_id_snapshot_at_start'] = getattr(
                    live_run, 'project_id_snapshot', 'missing')
            return {'conversation_id': kwargs['conversation_id'],
                    'agent_message': {'status': 'done', 'content': '42'}}

        with patch('database.SessionLocal', sessions), \
             patch('auth.get_user', return_value={'id': 'alice', 'role': 'member', 'active': True}), \
             patch('services.llm_providers.get_provider'), \
             patch('services.chat_service.ChatService.send_message', side_effect=send_message):
            cs.execute_queued_task_run(run.run_id, self.parent.id, run.agent_id)

        self.assertIsNotNone(observed['conversation_id_at_start'])
        self.assertIsNotNone(observed['conversation_at_start'])
        self.assertTrue(observed['project_snapshot_recorded_at_start'])
        self.assertIsNone(observed['project_id_snapshot_at_start'])
        self.assertEqual(observed['conversation_id'], observed['conversation_id_at_start'])
