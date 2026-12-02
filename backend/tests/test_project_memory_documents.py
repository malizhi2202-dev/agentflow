import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import migrations
from models import Base
from models.memory_space import MemorySpaceDocument, MemorySpaceDocumentChunk
from sqlalchemy.orm import Session
from tests._mysql_harness import disposable_mysql_database, reset_mysql_test_engine
from tests.test_migrations import MySQLConnection


class TestProjectMemoryDocumentModels(unittest.TestCase):
    def test_shared_document_extraction_and_chunking(self):
        from services.document_ingestion import chunk_text, extract_text, sanitize_filename

        self.assertEqual(sanitize_filename("../../团队 资料.txt"), "团队_资料.txt")
        self.assertEqual(extract_text("unused.txt", ".txt", data=b"hello"), "hello")
        chunks = chunk_text("a" * 11, max_chars=5)
        self.assertEqual(chunks, ["a" * 5, "a" * 5, "a"])

    def test_models_cascade_document_chunks(self):
        engine = reset_mysql_test_engine()
        with Session(engine) as db:
            from models.memory_space import MemorySpace
            from models.project import Project
            project = Project(name="P", owner_id="alice")
            db.add(project)
            db.flush()
            space = MemorySpace(project_id=project.id, owner_id="alice", name="P memory")
            db.add(space)
            db.flush()
            document = MemorySpaceDocument(memory_space_id=space.id, owner_id="alice", name="guide",
                filename="guide.txt", extension=".txt", file_path="/tmp/guide.txt", size_bytes=11,
                status="indexed", chunk_count=1, total_chars=5)
            db.add(document)
            db.flush()
            db.add(MemorySpaceDocumentChunk(document_id=document.id, memory_space_id=space.id,
                chunk_index=0, content="hello"))
            db.commit()
            doc_id = document.id
            db.delete(document)
            db.commit()
            self.assertEqual(db.query(MemorySpaceDocumentChunk).filter_by(document_id=doc_id).count(), 0)

    def test_migration_063_is_idempotent_and_creates_indexes(self):
        with disposable_mysql_database() as engine:
            Base.metadata.create_all(bind=engine)
            conn = MySQLConnection(engine.raw_connection())
            migration = next(fn for version, _description, fn in migrations.MIGRATIONS
                             if version == "063_project_memory_documents")
            migration(conn, "mysql")
            migration(conn, "mysql")
            tables = {row[0] for row in conn.execute(
                "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
            ).fetchall()}
            self.assertIn("memory_space_documents", tables)
            self.assertIn("memory_space_document_chunks", tables)
            indexes = {row[0] for row in conn.execute(
                "SELECT DISTINCT INDEX_NAME FROM information_schema.STATISTICS "
                "WHERE TABLE_SCHEMA=DATABASE()"
            ).fetchall()}
            self.assertIn("ix_memory_space_documents_memory_space_id", indexes)
            self.assertIn("ix_memory_space_document_chunks_memory_space_id", indexes)
            conn.close()


if __name__ == "__main__":
    unittest.main()

from tests._auth_harness import AuthHarness
from models.memory_space import MemorySpace
from models.project import Project


class TestProjectDocumentApi(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.upload_temp = tempfile.TemporaryDirectory(prefix="agentflow-memory-upload-test-")
        self.addCleanup(self.upload_temp.cleanup)
        self.upload_root = self.upload_temp.name
        self.upload_patch = patch("routes.projects_api._MEMORY_UPLOAD_ROOT", self.upload_root)
        self.upload_patch.start()
        self.addCleanup(self.upload_patch.stop)
        project = Project(owner_id="alice", name="Docs Project")
        self.db.add(project)
        self.db.flush()
        self.space = MemorySpace(project_id=project.id, owner_id="alice", name="Docs memory")
        self.db.add(self.space)
        self.db.commit()
        self.project_id, self.space_id = project.id, self.space.id
        self.upload_dir = os.path.join(self.upload_root, str(self.space_id))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.upload_dir, ignore_errors=True)
        super().tearDown()

    def test_private_access_public_read_only_upload_pagination_and_delete(self):
        alice = self.client("alice")
        bob = self.client("bob")
        private = bob.get(f"/api/projects/{self.project_id}/memory-space/documents")
        self.assertEqual(private.status_code, 404)

        uploaded = alice.post(f"/api/projects/{self.project_id}/memory-space/documents/upload",
            files={"file": ("guide.txt", b"project-blue-needle " + b"x" * 1990 + b" second paragraph", "text/plain")},
            data={"name": "Project guide", "description": "Reference"})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        document = uploaded.json()["document"]
        self.assertNotIn("file_path", document)
        self.assertEqual(document["chunk_count"], 2)
        listed = alice.get(f"/api/projects/{self.project_id}/memory-space/documents?limit=1&offset=0")
        self.assertEqual((listed.status_code, listed.json()["total"]), (200, 1))
        chunks = alice.get(f"/api/projects/{self.project_id}/memory-space/documents/{document['id']}/chunks?limit=1")
        self.assertEqual(chunks.json()["total"], 2)

        self.space.visibility = "public"
        self.db.commit()
        public_list = bob.get(f"/api/projects/{self.project_id}/memory-space/documents")
        self.assertEqual(public_list.status_code, 200)
        self.assertEqual(public_list.json()["documents"][0]["name"], "Project guide")
        public_chunks = bob.get(f"/api/projects/{self.project_id}/memory-space/documents/{document['id']}/chunks")
        self.assertEqual(public_chunks.status_code, 200)
        rejected = bob.post(f"/api/projects/{self.project_id}/memory-space/documents/upload",
            files={"file": ("other.txt", b"no", "text/plain")})
        self.assertEqual(rejected.status_code, 404)
        rejected_delete = bob.delete(f"/api/projects/{self.project_id}/memory-space/documents/{document['id']}")
        self.assertEqual(rejected_delete.status_code, 404)

        stored_path = os.path.join(self.upload_dir, os.listdir(self.upload_dir)[0])
        deleted = alice.delete(f"/api/projects/{self.project_id}/memory-space/documents/{document['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertFalse(os.path.exists(stored_path))

    def test_memory_space_owner_cannot_access_project_from_another_workspace(self):
        from models.workspace import Workspace, WorkspaceMember
        alice = self.client("alice")
        workspace = Workspace(name="Alice docs workspace", slug="alice-docs-scope", created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        project = Project(owner_id="alice", workspace_id=workspace.id, name="Other workspace docs")
        self.db.add(project)
        self.db.flush()
        space = MemorySpace(project_id=project.id, owner_id="alice", name="Other workspace memory")
        self.db.add(space)
        self.db.commit()

        denied_list = alice.get(f"/api/projects/{project.id}/memory-space/entries", headers={"X-Workspace-ID": "1"})
        self.assertEqual(denied_list.status_code, 404)
        denied_update = alice.put(f"/api/projects/{project.id}/memory-space", json={"name": "changed"},
                                  headers={"X-Workspace-ID": "1"})
        self.assertEqual(denied_update.status_code, 404)
        self.db.refresh(space)
        self.assertEqual(space.name, "Other workspace memory")

    def test_invalid_or_unextractable_upload_leaves_no_document(self):
        alice = self.client("alice")
        invalid = alice.post(f"/api/projects/{self.project_id}/memory-space/documents/upload",
            files={"file": ("payload.exe", b"bad", "application/octet-stream")})
        self.assertEqual(invalid.status_code, 400)
        oversized = alice.post(f"/api/projects/{self.project_id}/memory-space/documents/upload",
            files={"file": ("large.txt", b"x" * (10 * 1024 * 1024 + 1), "text/plain")})
        self.assertEqual(oversized.status_code, 400)
        failed = alice.post(f"/api/projects/{self.project_id}/memory-space/documents/upload",
            files={"file": ("empty.txt", b" \n ", "text/plain")})
        self.assertEqual(failed.status_code, 400)
        listing = alice.get(f"/api/projects/{self.project_id}/memory-space/documents")
        self.assertEqual(listing.json()["total"], 0)
        self.assertTrue(not os.path.isdir(self.upload_dir) or not os.listdir(self.upload_dir),
                        "rejected uploads must leave no stored file")
