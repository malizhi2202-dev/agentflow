"""Public knowledge sources are live, read-only references on Projects and Agents."""
import unittest
import json

from models.agent import Agent
from models.agent_memory import AgentMemory
from models.knowledge_source import KnowledgeSource
from models.project import Project
from tests._auth_harness import AuthHarness


class KnowledgeSourceMountTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        agent = self.alice.post("/api/agents", json={"name": "Alice Agent", "runtime": "hermes"})
        self.assertEqual(agent.status_code, 200, agent.text)
        self.agent_id = agent.json()["id"]
        project = self.alice.post("/api/projects", json={"name": "Alice Project"})
        self.assertEqual(project.status_code, 200, project.text)
        self.project_id = project.json()["id"]

        source_agent = self.bob.post("/api/agents", json={"name": "Bob Agent", "runtime": "hermes"})
        self.assertEqual(source_agent.status_code, 200, source_agent.text)
        self.source_agent_id = source_agent.json()["id"]
        created = self.bob.post(f"/api/agents/{self.source_agent_id}/knowledge-sources", json={
            "name": "公开产品手册", "source_type": "local_file",
            "url": "file:///private/bob/guide.md", "config_json": {"api_key": "never-return-this"},
            "visibility": "public",
        })
        self.assertEqual(created.status_code, 200, created.text)
        self.source_id = created.json()["source"]["id"]
        source = self.db.get(KnowledgeSource, self.source_id)
        source.status = "indexed"
        source.file_path = "/private/bob/guide.md"
        self.db.commit()

    def test_public_source_mounts_to_project_as_safe_live_reference(self):
        mounted = self.alice.post(
            f"/api/projects/{self.project_id}/knowledge-source-mounts",
            json={"knowledge_source_id": self.source_id},
        )
        self.assertEqual(mounted.status_code, 201, mounted.text)
        data = mounted.json()
        self.assertTrue(data["available"])
        self.assertEqual(data["source"]["name"], "公开产品手册")
        for private_field in ("owner_id", "agent_id", "url", "config_json", "file_path"):
            self.assertNotIn(private_field, data["source"])
        self.assertNotIn("never-return-this", mounted.text)
        self.assertNotIn("/private/bob/guide.md", mounted.text)

        listed = self.alice.get(f"/api/projects/{self.project_id}/knowledge-source-mounts")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["total"], 1)

    def test_mount_catalog_lists_only_readable_indexed_sources_and_redacts_public_metadata(self):
        catalog = self.alice.get("/api/knowledge-source-catalog")
        self.assertEqual(catalog.status_code, 200, catalog.text)
        data = catalog.json()
        self.assertEqual(data["total"], 1)
        source = data["sources"][0]
        self.assertEqual(source["name"], "公开产品手册")
        for private_field in ("owner_id", "agent_id", "url", "config_json", "file_path"):
            self.assertNotIn(private_field, source)
        self.assertNotIn("never-return-this", catalog.text)
        self.assertNotIn("/private/bob/guide.md", catalog.text)

    def test_private_source_cannot_be_mounted_across_owners(self):
        source = self.db.get(KnowledgeSource, self.source_id)
        source.visibility = "private"
        self.db.commit()

        result = self.alice.post(
            f"/api/projects/{self.project_id}/knowledge-source-mounts",
            json={"knowledge_source_id": self.source_id},
        )
        self.assertEqual(result.status_code, 404, result.text)
        self.assertEqual(self.db.query(Project).filter_by(id=self.project_id).count(), 1)

    def test_public_source_mounts_to_owned_agent_but_revoke_disables_without_blocking_unmount(self):
        path = f"/api/agents/{self.agent_id}/knowledge-source-mounts"
        mounted = self.alice.post(path, json={"knowledge_source_id": self.source_id})
        self.assertEqual(mounted.status_code, 201, mounted.text)
        self.assertTrue(mounted.json()["available"])
        self.assertNotIn("never-return-this", mounted.text)
        self.assertNotIn("/private/bob/guide.md", mounted.text)

        revoked = self.bob.put(
            f"/api/agents/{self.source_agent_id}/knowledge-sources/{self.source_id}",
            json={"visibility": "private"},
        )
        self.assertEqual(revoked.status_code, 200, revoked.text)
        listed = self.alice.get(path)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertFalse(listed.json()["mounts"][0]["available"])
        removed = self.alice.delete(f"{path}/{self.source_id}")
        self.assertEqual(removed.status_code, 200, removed.text)

    def test_mounted_public_chunks_enter_agent_context_and_revoke_fences_snapshot(self):
        path = f"/api/agents/{self.agent_id}/knowledge-source-mounts"
        mounted = self.alice.post(path, json={"knowledge_source_id": self.source_id})
        self.assertEqual(mounted.status_code, 201, mounted.text)
        source_agent_chunk = AgentMemory(
            agent_id=self.source_agent_id, owner_id="bob", key="手册_chunk_1",
            value=json.dumps({"source_id": self.source_id, "text": "申请退款需要在三十天内提交订单号。"}, ensure_ascii=False),
            memory_type="document", priority=5,
        )
        self.db.add(source_agent_chunk)
        self.db.commit()
        from services.agent_execution_context import memory_knowledge_context
        from services.memory_run_snapshots import assert_execution_memory_current
        target_agent = self.db.get(Agent, self.agent_id)
        manifest = []
        context = memory_knowledge_context(
            self.db, target_agent, "alice", "如何申请退款", memory_source_manifest=manifest,
        )
        self.assertIn("三十天内提交订单号", context)
        snapshot_args = dict(
            agent_id=self.agent_id, agent_owner_id="alice", caller_id="alice",
            rsi_sources=[], memory_sources=manifest, query="如何申请退款",
            actor={"id": "alice", "role": "member"}, db_bind=self.engine,
        )
        self.assertIsNone(assert_execution_memory_current(**snapshot_args))

        self.bob.put(
            f"/api/agents/{self.source_agent_id}/knowledge-sources/{self.source_id}",
            json={"visibility": "private"},
        )
        from services.execution_control import ExecutionCancelled
        with self.assertRaises(ExecutionCancelled):
            assert_execution_memory_current(**snapshot_args)

    def test_project_mount_enters_project_context_and_revocation_changes_execution_snapshot(self):
        mounted = self.alice.post(
            f"/api/projects/{self.project_id}/knowledge-source-mounts",
            json={"knowledge_source_id": self.source_id},
        )
        self.assertEqual(mounted.status_code, 201, mounted.text)
        self.db.add(AgentMemory(
            agent_id=self.source_agent_id, owner_id="bob", key="手册_chunk_2",
            value=json.dumps({"source_id": self.source_id, "text": "项目资料必须每周归档并保留审计记录。"}, ensure_ascii=False),
            memory_type="document", priority=5,
        ))
        self.db.commit()
        from services.chat_service import _project_context
        from services.memory_run_snapshots import assert_execution_memory_current
        manifest = []
        context = _project_context(
            self.db, self.project_id, "alice", source_manifest=manifest,
            actor={"id": "alice", "role": "member"},
        )
        self.assertIn("每周归档并保留审计记录", context)
        snapshot_args = dict(
            agent_id=self.agent_id, agent_owner_id="alice", caller_id="alice",
            rsi_sources=[], memory_sources=manifest, query="项目资料",
            actor={"id": "alice", "role": "member"}, db_bind=self.engine,
        )
        self.assertIsNone(assert_execution_memory_current(**snapshot_args))
        self.bob.put(
            f"/api/agents/{self.source_agent_id}/knowledge-sources/{self.source_id}",
            json={"visibility": "private"},
        )
        from services.execution_control import ExecutionCancelled
        with self.assertRaises(ExecutionCancelled):
            assert_execution_memory_current(**snapshot_args)

    def test_foreign_user_cannot_mount_to_someone_elses_project_or_agent(self):
        with self.subTest(target="project"):
            result = self.bob.post(
                f"/api/projects/{self.project_id}/knowledge-source-mounts",
                json={"knowledge_source_id": self.source_id},
            )
            self.assertEqual(result.status_code, 404, result.text)
        with self.subTest(target="agent"):
            result = self.bob.post(
                f"/api/agents/{self.agent_id}/knowledge-source-mounts",
                json={"knowledge_source_id": self.source_id},
            )
            self.assertEqual(result.status_code, 404, result.text)


if __name__ == "__main__":
    unittest.main()
