"""Task attachments are private to users who can currently read the task."""
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest
from unittest.mock import patch

from services.collab_service import create_item
from models.task_attachment import TaskAttachment, TaskAttachmentCleanup
from models.comment_attachment import WorkItemCommentAttachment
from models.project import Project, ProjectMember
from tests._auth_harness import AuthHarness


class TaskAttachmentTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.upload_temp = tempfile.TemporaryDirectory(prefix="agentflow-task-attachments-")
        self.addCleanup(self.upload_temp.cleanup)
        self.upload_patch = patch("config.TASK_ATTACHMENT_UPLOAD_ROOT", self.upload_temp.name,
                                  create=True)
        self.upload_patch.start()
        self.addCleanup(self.upload_patch.stop)
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.root = self.client("root")
        self.task = create_item(self.db, creator="alice", title="Attachment task")
        self.url = f"/api/tasks/{self.task.id}/attachments"

    def test_upload_list_download_and_delete_attachment(self):
        uploaded = self.alice.post(
            self.url,
            files={"file": ("notes.txt", b"private task file", "text/plain")},
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        metadata = uploaded.json()
        self.assertEqual(metadata["filename"], "notes.txt")
        self.assertEqual(metadata["size_bytes"], len(b"private task file"))
        self.assertNotIn("file_path", metadata)

        listed = self.alice.get(self.url)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([row["id"] for row in listed.json()["attachments"]], [metadata["id"]])

        downloaded = self.alice.get(metadata["download_url"])
        self.assertEqual(downloaded.status_code, 200, downloaded.text)
        self.assertEqual(downloaded.content, b"private task file")
        self.assertEqual(downloaded.headers.get("cache-control"), "no-store")
        self.assertEqual(downloaded.headers.get("x-content-type-options"), "nosniff")

        removed = self.alice.delete(f"{self.url}/{metadata['id']}")
        self.assertEqual(removed.status_code, 204, removed.text)
        self.assertEqual(self.alice.get(self.url).json()["attachments"], [])
        self.assertEqual(self.db.query(TaskAttachment).count(), 0)
        cleanup = self.db.query(TaskAttachmentCleanup).one()
        self.assertEqual(cleanup.status, "pending")
        from services.task_attachments import process_pending_cleanup
        self.assertEqual(process_pending_cleanup(self.db), 1)
        self.assertFalse(os.path.exists(cleanup.file_path))
        self.assertEqual(self.db.query(TaskAttachmentCleanup).count(), 0)

    def test_task_visibility_is_rechecked_for_upload_list_and_download(self):
        hidden_list = self.bob.get(self.url)
        self.assertEqual(hidden_list.status_code, 404, hidden_list.text)
        hidden_upload = self.bob.post(
            self.url,
            files={"file": ("private.txt", b"no", "text/plain")},
        )
        self.assertEqual(hidden_upload.status_code, 404, hidden_upload.text)

        uploaded = self.alice.post(
            self.url,
            files={"file": ("private.txt", b"secret", "text/plain")},
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        hidden_download = self.bob.get(uploaded.json()["download_url"])
        self.assertEqual(hidden_download.status_code, 404, hidden_download.text)

    def test_invalid_attachment_id_does_not_delete_other_files(self):
        uploaded = self.alice.post(
            self.url,
            files={"file": ("safe.txt", b"safe", "text/plain")},
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        wrong_task = create_item(self.db, creator="alice", title="Other task")
        response = self.alice.delete(f"/api/tasks/{wrong_task.id}/attachments/{uploaded.json()['id']}")
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.alice.get(self.url).json()["total"], 1)

    def test_upload_rejects_empty_and_oversized_files_without_persisting_rows(self):
        empty = self.alice.post(self.url, files={"file": ("empty.txt", b"", "text/plain")})
        self.assertEqual(empty.status_code, 400, empty.text)
        with patch("services.task_attachments.MAX_TASK_ATTACHMENT_BYTES", 4):
            oversized = self.alice.post(
                self.url, files={"file": ("large.txt", b"12345", "text/plain")},
            )
        self.assertEqual(oversized.status_code, 413, oversized.text)
        self.assertEqual(self.db.query(TaskAttachment).count(), 0)

    def test_deleting_task_queues_attachment_file_cleanup(self):
        uploaded = self.alice.post(
            self.url,
            files={"file": ("remove.txt", b"remove me", "text/plain")},
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        attachment = self.db.query(TaskAttachment).one()
        path = attachment.file_path

        deleted = self.alice.delete(f"/api/tasks/{self.task.id}")
        self.assertEqual(deleted.status_code, 204, deleted.text)
        self.assertEqual(self.db.query(TaskAttachment).count(), 0)
        self.assertEqual(self.db.query(TaskAttachmentCleanup).count(), 1)
        from services.task_attachments import process_pending_cleanup
        self.assertEqual(process_pending_cleanup(self.db), 1)
        self.assertFalse(os.path.exists(path))

    def test_project_member_can_read_but_not_delete_another_members_attachment(self):
        project = Project(owner_id="alice", workspace_id=self.task.workspace_id,
                          name="Shared project", visibility="private")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
        self.db.commit()
        shared_task = create_item(self.db, creator="alice", title="Shared task", project_id=project.id)
        shared_url = f"/api/tasks/{shared_task.id}/attachments"
        uploaded = self.alice.post(
            shared_url,
            files={"file": ("shared.txt", b"shared project attachment", "text/plain")},
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        attachment = uploaded.json()

        listed = self.bob.get(shared_url)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertFalse(listed.json()["attachments"][0]["can_delete"])
        self.assertEqual(self.bob.get(attachment["download_url"]).content, b"shared project attachment")
        denied = self.bob.delete(f"{shared_url}/{attachment['id']}")
        self.assertEqual(denied.status_code, 404, denied.text)
        self.assertEqual(self.db.query(TaskAttachment).count(), 1)

        admin_delete = self.root.delete(f"{shared_url}/{attachment['id']}")
        self.assertEqual(admin_delete.status_code, 204, admin_delete.text)

    def test_revoked_project_member_cannot_download_comment_attachment(self):
        project = Project(owner_id="alice", workspace_id=self.task.workspace_id,
                          name="Revoked project", visibility="private")
        self.db.add(project)
        self.db.flush()
        membership = ProjectMember(project_id=project.id, user_id="bob", added_by="alice")
        self.db.add(membership)
        self.db.commit()
        shared_task = create_item(self.db, creator="alice", title="Comment attachment task",
                                  project_id=project.id)
        upload = self.alice.post(
            f"/api/tasks/{shared_task.id}/comment-attachments",
            files={"file": ("revocable.txt", b"project secret", "text/plain")},
        )
        self.assertEqual(upload.status_code, 201, upload.text)
        metadata = upload.json()

        allowed = self.bob.get(metadata["download_url"])
        self.assertEqual(allowed.status_code, 200, allowed.text)
        self.assertEqual(allowed.content, b"project secret")

        self.db.delete(membership)
        self.db.commit()
        self.db.expire_all()
        denied = self.bob.get(metadata["download_url"])
        self.assertEqual(denied.status_code, 404, denied.text)
        stored = self.db.query(WorkItemCommentAttachment).filter_by(id=metadata["id"]).one()
        self.assertTrue(os.path.isfile(stored.file_path))

    def test_concurrent_task_and_unbound_comment_attachment_delete_cleanup(self):
        upload = self.alice.post(
            f"/api/tasks/{self.task.id}/comment-attachments",
            files={"file": ("race.txt", b"race cleanup", "text/plain")},
        )
        self.assertEqual(upload.status_code, 201, upload.text)
        attachment_id = upload.json()["id"]
        stored = self.db.query(WorkItemCommentAttachment).filter_by(id=attachment_id).one()
        stored_path = stored.file_path

        # Separate clients/sessions reproduce two independent authenticated requests.
        task_client = self.client("alice")
        attachment_client = self.client("alice")
        start = Barrier(2)

        def remove_task():
            start.wait(timeout=10)
            return task_client.delete(f"/api/tasks/{self.task.id}")

        def remove_attachment():
            start.wait(timeout=10)
            return attachment_client.delete(
                f"/api/tasks/{self.task.id}/comment-attachments/{attachment_id}",
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            task_future = pool.submit(remove_task)
            attachment_future = pool.submit(remove_attachment)
            task_response = task_future.result(timeout=30)
            attachment_response = attachment_future.result(timeout=30)

        self.assertEqual(task_response.status_code, 204, task_response.text)
        self.assertIn(attachment_response.status_code, (204, 404), attachment_response.text)
        self.assertEqual(self.db.query(WorkItemCommentAttachment).filter_by(
            id=attachment_id,
        ).count(), 0)
        self.assertEqual(self.db.query(type(self.task)).filter_by(id=self.task.id).count(), 0)

        from services.task_attachments import process_pending_cleanup
        processed = process_pending_cleanup(self.db)
        self.assertGreaterEqual(processed, 1)
        self.assertFalse(os.path.exists(stored_path))
        self.assertEqual(self.db.query(TaskAttachmentCleanup).count(), 0)


if __name__ == "__main__":
    unittest.main()
