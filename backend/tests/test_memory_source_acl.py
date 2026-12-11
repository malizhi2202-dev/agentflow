"""Source provenance cannot bypass live conversation ACL."""
from tests.test_l0_job import TestL0Job
from services import rsi_service as rsi
from models.rsi import Memory

import unittest

class TestMemorySourceAcl(unittest.TestCase):
    setUp = TestL0Job.setUp
    tearDown = TestL0Job.tearDown
    def test_run_source_read_does_not_hold_membership_write_lock(self):
        from models.collab import WorkItem, WorkItemRun
        from services.memory_source_access import source_is_readable
        from sqlalchemy import text
        item = WorkItem(workspace_id=1, creator_id='alice', title='Source read')
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id='source-read-lock-test', status='succeeded')
        self.db.add(run)
        self.db.commit()
        self.assertTrue(source_is_readable(self.db, 'alice', run_id=run.id))
        # Keep the reader transaction open, as prompt assembly does. A second
        # admission transaction must still be able to lock this membership.
        with self.engine.connect() as connection:
            connection.execute(text('SET SESSION innodb_lock_wait_timeout=1'))
            self.assertIsNotNone(connection.execute(text(
                "SELECT id FROM workspace_members WHERE workspace_id=1 AND user_id='alice' FOR UPDATE"
            )).first())

    def test_foreign_source_cannot_be_claimed(self):
        from models.conversation import Conversation
        conv = self.db.query(Conversation).first()
        with self.assertRaises(rsi.RsiError):
            rsi.propose_memory(self.db, layer="L1", cue="c", lesson="l", evidence=["e"],
                               owner_id="bob", source_conversation_id=conv.id)

    def test_public_source_memory_still_checks_private_chat(self):
        from models.conversation import Conversation
        conv = self.db.query(Conversation).first()
        row = Memory(owner_id="alice", visibility="public", status="promoted",
                     life_status="active", source_conversation_id=conv.id)
        self.assertFalse(rsi.memory_is_usable_by(row, "bob"))

    def test_deleted_source_reference_cannot_become_legacy(self):
        row = Memory(owner_id="alice", status="promoted", life_status="active",
                     source_ref="conversation:999999")
        self.assertFalse(rsi.memory_is_usable_by(row, "alice"))

    def test_group_exit_revokes_owner_memory_even_when_public(self):
        from models.conversation import Conversation
        from models.conversation_member import ConversationMember
        from time_utils import utcnow
        conv = Conversation(owner_id="alice", workspace_id=1, kind="group", agent_id=None)
        self.db.add(conv)
        self.db.flush()
        member = ConversationMember(conversation_id=conv.id, member_kind="user", user_id="alice", role="owner")
        self.db.add(member)
        self.db.commit()
        memory = Memory(owner_id="alice", visibility="public", status="promoted", life_status="active", source_conversation_id=conv.id)
        self.assertTrue(rsi.memory_is_usable_by(memory, "alice", db=self.db))
        from models.rsi import AgentRsiMemoryMount
        from models.agent import Agent
        from services.agent_execution_context import mounted_rsi_memory_context
        agent = self.db.query(Agent).first()
        memory.cue = "group-secret"
        memory.lesson = "group-secret-derived"
        self.db.add(memory)
        self.db.flush()
        self.db.add(AgentRsiMemoryMount(agent_id=agent.id, memory_id=memory.id, mounted_by="alice"))
        self.db.commit()
        manifest = []
        self.assertIn("group-secret-derived", mounted_rsi_memory_context(self.db, agent, "alice", "group-secret", source_manifest=manifest))
        from unittest.mock import patch
        from services.memory_run_snapshots import assert_execution_memory_current
        from services.execution_control import ExecutionCancelled
        actor = {"id": "alice", "workspace_id": 1, "role": "member", "active": True}
        with patch("services.memory_run_snapshots._current_actor", return_value=actor):
            assert_execution_memory_current(agent_id=agent.id, agent_owner_id="alice",
                caller_id="alice", rsi_sources=manifest, actor=actor, db_bind=self.engine)
        member.left_at = utcnow()
        self.db.commit()
        self.assertFalse(rsi.memory_is_usable_by(memory, "alice", db=self.db))
        self.assertEqual(mounted_rsi_memory_context(self.db, agent, "alice", "group-secret"), "")
        self.assertEqual(rsi.list_memories(self.db, owner_id="alice"), [])
        with patch("services.memory_run_snapshots._current_actor", return_value=actor):
            with self.assertRaisesRegex(ExecutionCancelled, "治理记忆"):
                assert_execution_memory_current(agent_id=agent.id, agent_owner_id="alice",
                    caller_id="alice", rsi_sources=manifest, actor=actor, db_bind=self.engine)

    def test_project_revocation_is_checked_for_source_chat(self):
        from models.conversation import Conversation
        from models.project import Project, ProjectMember
        project = Project(owner_id="bob", name="private", workspace_id=1)
        self.db.add(project)
        self.db.flush()
        member = ProjectMember(project_id=project.id, user_id="alice", added_by="bob")
        self.db.add(member)
        conv = self.db.query(Conversation).first()
        conv.project_id = project.id
        self.db.commit()
        memory = Memory(owner_id="alice", visibility="public", status="promoted", life_status="active", source_conversation_id=conv.id)
        self.assertTrue(rsi.memory_is_usable_by(memory, "alice", db=self.db))
        self.db.delete(member)
        self.db.commit()
        self.assertFalse(rsi.memory_is_usable_by(memory, "alice", db=self.db))

    def test_external_reference_and_unlinked_legacy_remain_compatible(self):
        for reference in ["", "https://example.com/guide"]:
            memory = Memory(owner_id="alice", status="promoted", life_status="active", source_ref=reference)
            self.assertTrue(rsi.memory_is_usable_by(memory, "alice", db=self.db))

    def test_run_source_missing_task_is_not_legacy(self):
        from models.collab import WorkItemRun
        run = WorkItemRun(work_item_id=999999, run_id="orphan-source", status="completed")
        self.db.add(run)
        self.db.commit()
        memory = Memory(owner_id="alice", visibility="public", status="promoted", life_status="active", source_run_id=run.id)
        self.assertFalse(rsi.memory_is_usable_by(memory, "alice", db=self.db))
        with self.assertRaises(rsi.RsiError):
            rsi.propose_memory(self.db, layer="L1", cue="c", lesson="l", evidence=["e"], owner_id="alice", source_run_id=run.id)

    def test_task_source_requires_current_project_access_even_for_creator(self):
        from models.collab import WorkItem, WorkItemRun
        from models.project import Project, ProjectMember
        project = Project(owner_id="bob", name="run-private", workspace_id=1)
        self.db.add(project)
        self.db.flush()
        member = ProjectMember(project_id=project.id, user_id="alice", added_by="bob")
        self.db.add(member)
        task = WorkItem(title="source", creator_id="alice", project_id=project.id, workspace_id=1)
        self.db.add(task)
        self.db.flush()
        run = WorkItemRun(work_item_id=task.id, run_id="private-task-source", status="completed")
        self.db.add(run)
        self.db.commit()
        memory = Memory(owner_id="alice", visibility="public", status="promoted", life_status="active", source_run_id=run.id)
        self.assertTrue(rsi.memory_is_usable_by(memory, "alice", db=self.db))
        self.db.delete(member)
        self.db.commit()
        self.assertFalse(rsi.memory_is_usable_by(memory, "alice", db=self.db))

    def test_revoked_source_is_rejected_before_model_call(self):
        from models.conversation import Conversation
        from models.workspace import WorkspaceMember
        from services.l0_extractor import extract, ExtractorError
        from unittest.mock import Mock
        conv = self.db.query(Conversation).first()
        self.db.query(WorkspaceMember).filter_by(workspace_id=1, user_id="alice").delete()
        self.db.commit()
        extractor = Mock()
        with self.assertRaises(ExtractorError):
            extract(self.db, conv, extractor=extractor)
        extractor.assert_not_called()

del TestL0Job
