import os
import sys
import unittest
from datetime import timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models.project import Project, ProjectMember
from models.project_resource import ProjectResource
from models.runtime_executor import RuntimeExecutor
from models.runtime_registry import RuntimeRegistry
from models.workspace import WorkspaceMember
from services import project_file_operations as operations
from services.runtime_executor_service import _digest
from tests._mysql_harness import reset_mysql_test_engine
from sqlalchemy.orm import sessionmaker


class ProjectFileOperationTests(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.executor = RuntimeExecutor(
            id="executor-alice", owner_id="alice", machine_id="machine-alice",
            name="Alice laptop", token_digest=_digest("executor-token"),
        )
        self.project = Project(owner_id="alice", name="Private project", visibility="private")
        self.db.add_all((self.executor, self.project))
        self.db.commit()
        self.db.refresh(self.project)
        self.db.add_all((
            WorkspaceMember(workspace_id=self.project.workspace_id, user_id="alice", role="member"),
            WorkspaceMember(workspace_id=self.project.workspace_id, user_id="bob", role="member"),
            ProjectMember(project_id=self.project.id, user_id="bob", added_by="alice"),
        ))
        self.db.commit()
        self.auth_users_patch = patch("auth.load_users", return_value={"users": [
            {"id": "alice", "role": "member", "active": True,
             "custom_permissions": ["project:read", "project:write"]},
            {"id": "bob", "role": "member", "active": True,
             "custom_permissions": ["project:read", "project:write"]},
        ]})
        self.auth_users_patch.start()
        self.addCleanup(self.auth_users_patch.stop)
        self.resource = ProjectResource(
            project_id=self.project.id, type="local_directory", url="/home/alice/project",
            ref="", executor_id=self.executor.id, execution_mode="in_place", created_by="alice",
        )
        self.runtime = RuntimeRegistry(
            machine_id="machine-alice", machine_name="Alice laptop", cli="codex",
            protocol_family="exec", executor_id=self.executor.id, owner_id="alice",
            capabilities_json='["local_directory_v1"]',
        )
        self.db.add_all((self.resource, self.runtime))
        self.db.commit()
        self.db.refresh(self.resource)
        self.user = {"id": "alice", "role": "member", "active": True,
                     "custom_permissions": ["project:read", "project:write"]}
        self.bob_user = {"id": "bob", "role": "member", "active": True,
                         "custom_permissions": ["project:read", "project:write"]}

    def tearDown(self):
        self.db.close()

    def test_create_queue_claim_and_complete_is_idempotent(self):
        with patch("services.runtime_registry._runtime_status",
                   return_value="online"):
            operation = operations.create(
                self.db, user=self.user, project_id=self.project.id,
                relative_path="docs/brief.md", content="# Brief\n", source_message_id=101,
            )
        self.assertEqual(operation["status"], "queued")
        self.assertEqual(self.db.query(ProjectResource).count(), 1)
        from models.collab import WorkItem
        self.assertEqual(self.db.query(WorkItem).count(), 0)
        claim = operations.claim_next(self.db, self.executor)
        self.assertEqual(claim["relative_path"], "docs/brief.md")
        self.assertEqual(claim["content"], "# Brief\n")
        result = {"path": "docs/brief.md", "bytes": 8, "sha256": "a" * 64}
        operations.complete(self.db, self.executor, claim["id"], claim["lease_token"], result)
        operations.complete(self.db, self.executor, claim["id"], claim["lease_token"], result)
        self.assertEqual(operations.get_for_user(self.db, 101, "alice")["status"], "succeeded")

    def test_claim_waits_for_workspace_delete_lock_then_fails_after_teardown(self):
        import threading
        import time
        from sqlalchemy.orm import sessionmaker
        from models.project_file_operation import ProjectFileOperation
        from models.workspace import Workspace, WorkspaceMember

        workspace = Workspace(name="文件操作删除围栏", slug="file-op-delete-fence",
                              created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="owner"))
        self.project.workspace_id = workspace.id
        self.db.commit()
        with patch("services.runtime_registry._runtime_status", return_value="online"):
            operation = operations.create(
                self.db, user={**self.user, "workspace_id": workspace.id},
                project_id=self.project.id,
                relative_path="delete-fence.md", content="must not escape", source_message_id=717,
            )
        operation_id = operation["id"]

        self.db.query(Workspace).filter_by(id=workspace.id).with_for_update().one()
        started, completed = threading.Event(), threading.Event()
        outcomes = []

        def claim():
            worker_db = sessionmaker(bind=self.engine, expire_on_commit=False)()
            try:
                started.set()
                outcomes.append(operations.claim_next(worker_db, self.executor))
            except Exception as exc:
                outcomes.append(exc)
            finally:
                worker_db.close()
                completed.set()

        thread = threading.Thread(target=claim, daemon=True)
        thread.start()
        try:
            self.assertTrue(started.wait(timeout=2))
            time.sleep(0.2)
            self.assertFalse(completed.is_set(), "claim must wait behind workspace teardown lock")
            self.db.query(ProjectFileOperation).filter_by(id=operation_id).delete(
                synchronize_session=False)
            self.db.query(ProjectResource).filter_by(project_id=self.project.id).delete(
                synchronize_session=False)
            self.db.query(Project).filter_by(id=self.project.id).delete(synchronize_session=False)
            self.db.query(WorkspaceMember).filter_by(workspace_id=workspace.id).delete(
                synchronize_session=False)
            self.db.query(Workspace).filter_by(id=workspace.id).delete(synchronize_session=False)
            self.db.commit()
        finally:
            if self.db.in_transaction():
                self.db.rollback()
            thread.join(timeout=5)

        self.assertFalse(thread.is_alive(), "file-operation claim did not resolve after teardown")
        self.assertEqual(outcomes, [None])

    def test_create_waits_for_workspace_delete_lock_and_rejects_after_teardown(self):
        import threading
        import time
        from sqlalchemy.orm import sessionmaker
        from models.project_file_operation import ProjectFileOperation
        from models.workspace import Workspace, WorkspaceMember

        workspace = Workspace(name="文件操作创建删除围栏", slug="file-op-create-delete-fence",
                              created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="owner"))
        self.project.workspace_id = workspace.id
        self.db.commit()

        self.db.query(Workspace).filter_by(id=workspace.id).with_for_update().one()
        started, completed = threading.Event(), threading.Event()
        outcomes = []

        def create():
            worker_db = sessionmaker(bind=self.engine, expire_on_commit=False)()
            try:
                started.set()
                with patch("services.runtime_registry._runtime_status", return_value="online"):
                    outcomes.append(operations.create(
                        worker_db, user={**self.user, "workspace_id": workspace.id},
                        project_id=self.project.id, relative_path="late.md",
                        content="must not outlive workspace", source_message_id=718,
                    ))
            except Exception as exc:
                outcomes.append(exc)
            finally:
                worker_db.close()
                completed.set()

        thread = threading.Thread(target=create, daemon=True)
        thread.start()
        try:
            self.assertTrue(started.wait(timeout=2))
            time.sleep(0.2)
            self.assertFalse(completed.is_set(), "create must wait behind workspace teardown lock")
            self.db.query(ProjectResource).filter_by(project_id=self.project.id).delete(
                synchronize_session=False)
            self.db.query(Project).filter_by(id=self.project.id).delete(synchronize_session=False)
            self.db.query(WorkspaceMember).filter_by(workspace_id=workspace.id).delete(
                synchronize_session=False)
            self.db.query(Workspace).filter_by(id=workspace.id).delete(synchronize_session=False)
            self.db.commit()
        finally:
            if self.db.in_transaction():
                self.db.rollback()
            thread.join(timeout=5)

        self.assertFalse(thread.is_alive(), "file-operation create did not resolve after teardown")
        self.assertEqual(len(outcomes), 1)
        self.assertIsInstance(outcomes[0], operations.FileOperationDenied)
        self.assertEqual(self.db.query(ProjectFileOperation).filter_by(source_message_id=718).count(), 0)

    def test_project_read_access_is_not_enough_for_file_creation(self):
        reader = {"id": "bob", "role": "member", "active": True,
                  "custom_permissions": ["project:read"]}
        with self.assertRaises(operations.FileOperationDenied):
            operations.create(self.db, user=reader, project_id=self.project.id,
                              relative_path="readme.md", content="x", source_message_id=202)

    def test_project_worktree_resource_is_not_written_in_place(self):
        self.resource.execution_mode = "worktree"
        self.db.commit()
        with patch("services.runtime_registry._runtime_status",
                   return_value="online"):
            with self.assertRaises(operations.FileOperationUnavailable):
                operations.create(self.db, user=self.user, project_id=self.project.id,
                                  relative_path="readme.md", content="x", source_message_id=303)

    def test_claim_cancels_queued_operation_after_requester_workspace_revocation(self):
        with patch("services.runtime_registry._runtime_status", return_value="online"):
            operation = operations.create(
                self.db, user=self.user, project_id=self.project.id,
                relative_path="readme.md", content="content", source_message_id=505,
            )
        self.db.query(WorkspaceMember).filter_by(
            workspace_id=self.project.workspace_id, user_id="alice",
        ).delete()
        self.db.commit()

        self.assertIsNone(operations.claim_next(self.db, self.executor))
        stored = operations.get_model(self.db, operation["id"])
        self.assertEqual(stored.status, "failed")
        self.assertIsNone(stored.result_json)

    def test_complete_does_not_persist_result_after_requester_project_membership_revocation(self):
        with patch("services.runtime_registry._runtime_status", return_value="online"):
            operation = operations.create(
                self.db, user=self.bob_user, project_id=self.project.id,
                relative_path="docs/member.md", content="member content", source_message_id=606,
            )
        claim = operations.claim_next(self.db, self.executor)
        self.assertIsNotNone(claim)
        self.db.query(ProjectMember).filter_by(
            project_id=self.project.id, user_id="bob",
        ).delete()
        self.db.commit()

        result = operations.complete(
            self.db, self.executor, operation["id"], claim["lease_token"],
            {"path": "docs/member.md", "bytes": 14, "sha256": "c" * 64},
        )
        self.assertEqual(result["status"], "failed")
        self.assertIsNone(result["result"])

    def test_claim_lease_expiry_allows_retry_but_stale_lease_cannot_complete(self):
        with patch("services.runtime_registry._runtime_status",
                   return_value="online"):
            operation = operations.create(
                self.db, user=self.user, project_id=self.project.id,
                relative_path="readme.md", content="content", source_message_id=404,
            )
        first = operations.claim_next(self.db, self.executor)
        row = operations.get_model(self.db, operation["id"])
        row.lease_expires_at = row.lease_expires_at - timedelta(minutes=5)
        self.db.commit()
        second = operations.claim_next(self.db, self.executor)
        self.assertNotEqual(first["lease_token"], second["lease_token"])
        with self.assertRaises(operations.LeaseConflict):
            operations.complete(self.db, self.executor, row.id, first["lease_token"], {
                "path": "readme.md", "bytes": 7, "sha256": "b" * 64,
            })


if __name__ == "__main__":
    unittest.main()
