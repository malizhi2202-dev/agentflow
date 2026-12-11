"""Shared knowledge mounts consume only existing, currently authorized chunks."""
import json
import unittest
from tests.test_l0_job import TestL0Job
from models.agent import Agent
from models.agent_memory import AgentMemory
from models.knowledge_source import KnowledgeSource
from models.knowledge_mount import AgentKnowledgeSourceMount
from models.resource_acl import ResourceAclGrant
from services.agent_execution_context import _mounted_knowledge_documents

class TestSharedKnowledgeContext(unittest.TestCase):
    setUp = TestL0Job.setUp
    tearDown = TestL0Job.tearDown

    def source(self, standalone=False):
        target = self.db.query(Agent).first()
        source_agent = Agent(owner_id="bob", name="source", model_provider="cli", model_name="m", api_key_encrypted="")
        self.db.add(source_agent)
        self.db.flush()
        source = KnowledgeSource(agent_id=None if standalone else source_agent.id,
            workspace_id=1, owner_id="bob", visibility="private", name="manual", source_type="local_file",
            url="file://private", status="indexed", enabled=True)
        self.db.add(source)
        self.db.flush()
        self.db.add(AgentKnowledgeSourceMount(agent_id=target.id, knowledge_source_id=source.id, mounted_by="alice"))
        self.db.add(AgentMemory(agent_id=source_agent.id, owner_id="bob", key="manual",
            memory_type="document", value=json.dumps({"source_id":source.id,"text":"PRIVATE_CANARY"})))
        self.db.commit()
        return target, source

    def grant(self, source):
        grant = ResourceAclGrant(workspace_id=1, resource_type="knowledge_source", resource_id=source.id,
            subject_type="user", subject_id="alice", permission="read", granted_by="bob")
        self.db.add(grant)
        self.db.commit()
        return grant

    def test_standalone_indexed_source_has_explicit_empty_context(self):
        target, source = self.source(standalone=True)
        source.visibility = "public"
        self.db.commit()
        self.assertEqual(_mounted_knowledge_documents(self.db, target, "alice", set()), "")

    def test_private_acl_grant_is_consumed_and_revocation_takes_effect(self):
        target, source = self.source()
        grant = self.grant(source)
        self.assertIn("PRIVATE_CANARY", _mounted_knowledge_documents(self.db, target, "alice", set()))
        self.db.delete(grant)
        self.db.commit()
        manifest = []
        self.assertEqual(_mounted_knowledge_documents(self.db, target, "alice", set(), source_manifest=manifest), "")
        self.assertEqual(manifest, [])

    def test_mount_without_current_source_permission_cannot_read(self):
        target, source = self.source()
        self.assertEqual(_mounted_knowledge_documents(self.db, target, "alice", set()), "")

del TestL0Job
