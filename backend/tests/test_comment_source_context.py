"""Comment-origin subtask creation freezes the source thread at the anchor."""
import asyncio
import json
import os
import tempfile
import threading
import unittest
from datetime import timedelta
from unittest.mock import patch

from models.collab import WorkItem, WorkItemComment
from models.task_attachment import TaskAttachment
from services.collab_service import create_item
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class CommentSourceContextTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.addCleanup(AuthHarness.tearDown, self)
        self.upload_temp = tempfile.TemporaryDirectory(prefix="agentflow-comment-source-")
        self.addCleanup(self.upload_temp.cleanup)
        self.upload_patch = patch("config.TASK_ATTACHMENT_UPLOAD_ROOT", self.upload_temp.name,
                                  create=True)
        self.upload_patch.start()
        self.addCleanup(self.upload_patch.stop)
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.task = create_item(self.db, creator="alice", title="Source task",
                                description="Captured task description")
        now = utcnow()
        self.root = WorkItemComment(
            work_item_id=self.task.id, author_kind="member", author_id="alice",
            body="Root context", created_at=now,
        )
        self.db.add(self.root)
        self.db.flush()
        self.reply_before_anchor = WorkItemComment(
            work_item_id=self.task.id, author_kind="member", author_id="alice",
            body="Earlier reply", parent_id=self.root.id,
            created_at=now + timedelta(seconds=1),
        )
        self.anchor = WorkItemComment(
            work_item_id=self.task.id, author_kind="member", author_id="alice",
            body="Selected branch point", parent_id=self.root.id,
            created_at=now + timedelta(seconds=2),
        )
        self.reply_after_anchor = WorkItemComment(
            work_item_id=self.task.id, author_kind="member", author_id="alice",
            body="Later reply must not enter this capture", parent_id=self.anchor.id,
            created_at=now + timedelta(seconds=3),
        )
        self.db.add_all([self.reply_before_anchor, self.anchor, self.reply_after_anchor])
        self.db.commit()

    def test_preview_captures_source_thread_through_anchor_and_excludes_later_replies(self):
        response = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )

        self.assertEqual(response.status_code, 200, response.text)
        preview = response.json()
        self.assertEqual(preview["source_task"]["id"], self.task.id)
        self.assertEqual(preview["source_task"]["description"], "Captured task description")
        self.assertEqual(preview["anchor_comment_id"], self.anchor.id)
        self.assertEqual([row["body"] for row in preview["comment_thread"]], [
            "Root context", "Earlier reply", "Selected branch point",
        ])
        self.assertTrue(preview["capture_token"])

    def test_preview_uses_the_same_task_visibility_gate_as_comments(self):
        response = self.bob.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )

        self.assertEqual(response.status_code, 404, response.text)

    def test_preview_digest_changes_when_captured_comment_content_changes(self):
        url = f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview"
        before = self.alice.post(url, json={})
        self.assertEqual(before.status_code, 200, before.text)

        self.anchor.body = "Edited after the preview"
        self.db.commit()
        after = self.alice.post(url, json={})

        self.assertEqual(after.status_code, 200, after.text)
        self.assertNotEqual(before.json()["capture_token"], after.json()["capture_token"])

    def test_preview_rejects_deleted_or_cross_task_anchor_comments(self):
        self.anchor.deleted_at = utcnow()
        self.db.commit()
        deleted = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )
        self.assertEqual(deleted.status_code, 404, deleted.text)

        other_task = create_item(self.db, creator="alice", title="Other source task")
        other_comment = WorkItemComment(
            work_item_id=other_task.id, author_kind="member", author_id="alice", body="Other thread",
        )
        self.db.add(other_comment)
        self.db.commit()
        wrong_scope = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{other_comment.id}/subtask-preview", json={},
        )
        self.assertEqual(wrong_scope.status_code, 404, wrong_scope.text)

    def test_create_subtask_revalidates_preview_and_persists_immutable_source_snapshot(self):
        preview_url = f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview"
        create_url = f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks"
        preview = self.alice.post(preview_url, json={})
        self.assertEqual(preview.status_code, 200, preview.text)

        created = self.alice.post(create_url, json={
            "capture_token": preview.json()["capture_token"],
            "title": "Investigate source branch",
            "description": "Child task detail",
        })

        self.assertEqual(created.status_code, 201, created.text)
        child_id = created.json()["task"]["id"]
        child = self.db.query(WorkItem).filter_by(id=child_id).one()
        self.assertEqual(child.parent_id, self.task.id)
        self.assertEqual(child.project_id, self.task.project_id)
        from models.task_source_context import WorkItemSourceContext
        context = self.db.query(WorkItemSourceContext).filter_by(child_work_item_id=child_id).one()
        self.assertEqual(context.source_work_item_id, self.task.id)
        self.assertEqual(context.source_comment_id, self.anchor.id)
        self.assertEqual(context.requester_id, "alice")
        self.assertEqual([row["body"] for row in json.loads(context.snapshot_json)["comment_thread"]], [
            "Root context", "Earlier reply", "Selected branch point",
        ])

    def test_stale_preview_cannot_create_a_subtask_or_source_snapshot(self):
        preview = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        original_task_count = self.db.query(WorkItem).filter_by(workspace_id=self.task.workspace_id).count()
        self.anchor.body = "Changed after user confirmed preview"
        self.db.commit()

        stale = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks",
            json={"capture_token": preview.json()["capture_token"], "title": "Must not be created"},
        )

        self.assertEqual(stale.status_code, 409, stale.text)
        from models.task_source_context import WorkItemSourceContext
        self.assertEqual(self.db.query(WorkItem).filter_by(workspace_id=self.task.workspace_id).count(),
                         original_task_count)
        self.assertEqual(self.db.query(WorkItemSourceContext).count(), 0)

    def test_idempotency_key_replays_same_subtask_and_rejects_changed_payload(self):
        preview = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        key = "a" * 64
        url = f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks"
        body = {"capture_token": preview.json()["capture_token"], "title": "一次性创建"}

        created = self.alice.post(url, json=body, headers={"Idempotency-Key": key})
        replay = self.alice.post(url, json=body, headers={"Idempotency-Key": key})
        changed = self.alice.post(url, json={**body, "title": "不同内容"},
                                  headers={"Idempotency-Key": key})

        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(replay.status_code, 201, replay.text)
        self.assertTrue(replay.json()["idempotent_replay"])
        self.assertEqual(created.json()["task"]["id"], replay.json()["task"]["id"])
        self.assertEqual(changed.status_code, 409, changed.text)
        self.assertEqual(self.db.query(WorkItem).filter_by(parent_id=self.task.id).count(), 1)
        from models.task_source_context import WorkItemSourceContext
        self.assertEqual(self.db.query(WorkItemSourceContext).count(), 1)

    def test_concurrent_agent_tool_replay_creates_one_subtask_and_one_snapshot(self):
        from concurrent.futures import ThreadPoolExecutor
        from models.task_source_context import WorkItemSourceContext

        preview = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        url = f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks"
        body = {"capture_token": preview.json()["capture_token"], "title": "并发重放子任务"}
        barrier = threading.Barrier(2)

        def submit():
            client = self.client("alice")
            barrier.wait(timeout=5)
            return client.post(url, json=body, headers={"Idempotency-Key": "b" * 64})

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _index: submit(), range(2)))

        self.assertEqual([response.status_code for response in responses], [201, 201])
        self.assertEqual(responses[0].json()["task"]["id"], responses[1].json()["task"]["id"])
        self.assertEqual(sum(bool(response.json().get("idempotent_replay")) for response in responses), 1)
        self.assertEqual(self.db.query(WorkItem).filter_by(parent_id=self.task.id).count(), 1)
        self.assertEqual(self.db.query(WorkItemSourceContext).count(), 1)

    def test_only_original_requester_can_retry_source_context_task_run(self):
        from models.agent import Agent
        from models.collab import WorkItemRun
        from models.task_source_context import WorkItemSourceContext
        from models.teams import Team, TeamAgentMember, TeamMember
        from services import collab_service

        agent = Agent(owner_id="alice", name="来源上下文 Agent", model_provider="deepseek",
                      model_name="deepseek-chat", api_key_encrypted="x", status="active")
        self.db.add(agent)
        self.db.commit()
        team = Team(slug="source-retry", name="Source retry", owner_user_id="root", status="active")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="alice", role="member"))
        self.db.add(TeamAgentMember(team_id=team.id, agent_id=agent.id))
        child = create_item(
            self.db, creator="root", title="来源子任务", status="todo", triage_state="triaged",
            assignee_kind="agent", assignee_id=str(agent.id), team_id=str(team.id),
            parent_id=self.task.id,
        )
        self.db.add(WorkItemSourceContext(
            workspace_id=child.workspace_id, source_work_item_id=self.task.id,
            source_comment_id=self.anchor.id, child_work_item_id=child.id,
            requester_id="alice", digest="f" * 64,
            snapshot_json=json.dumps({"comment_thread": [{"body": "private source"}]}),
            state="attached",
        ))
        previous = collab_service.record_run(
            self.db, child, "failed-source-run", status="failed", agent_id=agent.id,
        )
        self.db.commit()
        original_run_count = self.db.query(WorkItemRun).filter_by(work_item_id=child.id).count()

        root = self.client("root")
        root_detail = root.get(f"/api/tasks/{child.id}")
        self.assertEqual(root_detail.status_code, 200, root_detail.text)
        self.assertFalse(root_detail.json()["task"]["source_context"]["can_retry"])
        with patch("routes.tasks_api.collab_service.execute_queued_task_run"):
            response = root.post(
                f"/api/tasks/{child.id}/runs/{previous.id}/retry",
            )

        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(
            self.db.query(WorkItemRun).filter_by(work_item_id=child.id).count(), original_run_count,
        )

        with patch("routes.tasks_api.collab_service.execute_queued_task_run"):
            allowed = self.alice.post(
                f"/api/tasks/{child.id}/runs/{previous.id}/retry",
            )
        self.assertEqual(allowed.status_code, 200, allowed.text)
        self.assertEqual(allowed.json()["run"]["originator_id"], "alice")
        self.assertEqual(
            self.db.query(WorkItemRun).filter_by(work_item_id=child.id).count(), original_run_count + 1,
        )

    def test_child_detail_keeps_snapshot_and_reports_source_changes(self):
        preview_url = f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview"
        preview = self.alice.post(preview_url, json={})
        self.assertEqual(preview.status_code, 200, preview.text)
        created = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks",
            json={"capture_token": preview.json()["capture_token"], "title": "Captured child"},
        )
        self.assertEqual(created.status_code, 201, created.text)
        child_id = created.json()["task"]["id"]

        self.task.title = "Source title changed"
        self.anchor.body = "Current comment content differs"
        self.db.commit()
        detail = self.alice.get(f"/api/tasks/{child_id}")

        self.assertEqual(detail.status_code, 200, detail.text)
        context = detail.json()["task"]["source_context"]
        self.assertEqual(context["display_state"], "changed")
        self.assertTrue(context["can_retry"])
        self.assertIn("source_task_title", context["change_reasons"])
        self.assertIn("comment_thread", context["change_reasons"])
        self.assertEqual(context["snapshot"]["source_task"]["title"], "Source task")
        captured_anchor = next(row for row in context["snapshot"]["comment_thread"]
                               if row["id"] == self.anchor.id)
        self.assertEqual(captured_anchor["body"], "Selected branch point")
        self.assertIn(self.anchor.id, context["change_details"]["changed_comment_ids"])

    def test_create_subtask_clones_source_task_attachments_and_owns_independent_copy(self):
        from services.task_attachments import store_task_upload

        attachment_id = "source-attachment-id"
        contents = b"evidence file content"
        path = store_task_upload(self.task.workspace_id, self.task.id, attachment_id, contents)
        self.db.add(TaskAttachment(
            id=attachment_id, work_item_id=self.task.id, workspace_id=self.task.workspace_id,
            uploader_id="alice", filename="evidence.txt", content_type="text/plain",
            size_bytes=len(contents), file_path=path,
        ))
        self.db.commit()
        preview_url = f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview"
        preview = self.alice.post(preview_url, json={})
        self.assertEqual(preview.status_code, 200, preview.text)

        created = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks",
            json={"capture_token": preview.json()["capture_token"], "title": "Child with evidence"},
        )

        self.assertEqual(created.status_code, 201, created.text)
        child_id = created.json()["task"]["id"]
        child_attachment = self.db.query(TaskAttachment).filter_by(work_item_id=child_id).one()
        from models.source_context_object_intent import SourceContextObjectIntent
        self.assertEqual(self.db.query(SourceContextObjectIntent).count(), 0)
        self.assertNotEqual(child_attachment.id, attachment_id)
        self.assertNotEqual(child_attachment.file_path, path)
        self.assertEqual(child_attachment.uploader_id, "alice")
        self.assertEqual(child_attachment.filename, "evidence.txt")
        self.assertEqual(child_attachment.size_bytes, len(contents))
        self.assertTrue(os.path.isfile(path))
        self.assertTrue(os.path.isfile(child_attachment.file_path))
        child_download = self.alice.get(
            f"/api/tasks/{child_id}/attachments/{child_attachment.id}/download",
        )
        self.assertEqual(child_download.status_code, 200, child_download.text)
        self.assertEqual(child_download.content, contents)

        from models.task_source_context import WorkItemSourceContext
        context = self.db.query(WorkItemSourceContext).filter_by(child_work_item_id=child_id).one()
        snapshot_attachment = json.loads(context.snapshot_json)["source_task"]["attachments"][0]
        self.assertEqual(snapshot_attachment["id"], attachment_id)
        self.assertEqual(json.loads(context.attachment_copies_json), {attachment_id: child_attachment.id})
        snapshot_bytes = json.dumps(
            json.loads(context.snapshot_json), ensure_ascii=False, sort_keys=True,
            separators=(",", ":"),
        ).encode()
        import hashlib
        self.assertEqual(context.digest, hashlib.sha256(snapshot_bytes).hexdigest())
        detail = self.alice.get(f"/api/tasks/{child_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["task"]["source_context"]["display_state"], "unchanged")

        deleted = self.alice.delete(f"/api/tasks/{self.task.id}")
        self.assertEqual(deleted.status_code, 204, deleted.text)
        child_detail = self.alice.get(f"/api/tasks/{child_id}")
        self.assertEqual(child_detail.status_code, 200, child_detail.text)
        source_context = child_detail.json()["task"]["source_context"]
        self.assertEqual(source_context["display_state"], "deleted")
        self.assertEqual(source_context["attachment_copies"], {attachment_id: child_attachment.id})
        copied_download = self.alice.get(
            f"/api/tasks/{child_id}/attachments/{source_context['attachment_copies'][attachment_id]}/download",
        )
        self.assertEqual(copied_download.status_code, 200, copied_download.text)
        self.assertEqual(copied_download.content, contents)
        self.assertTrue(os.path.isfile(child_attachment.file_path))
        child_detail_after_source_delete = self.alice.get(f"/api/tasks/{child_id}")
        self.assertEqual(child_detail_after_source_delete.status_code, 200,
                         child_detail_after_source_delete.text)
        self.assertEqual(
            child_detail_after_source_delete.json()["task"]["source_context"]["source_task_state"],
            "deleted",
        )
        child_download_after_source_delete = self.alice.get(
            f"/api/tasks/{child_id}/attachments/{child_attachment.id}/download",
        )
        self.assertEqual(child_download_after_source_delete.status_code, 200)
        self.assertEqual(child_download_after_source_delete.content, contents)

    def test_failed_subtask_commit_removes_unreferenced_cloned_attachment_files(self):
        from services.task_attachments import store_task_upload

        attachment_id = "source-attachment-for-rollback"
        source_path = store_task_upload(
            self.task.workspace_id, self.task.id, attachment_id, b"rollback evidence",
        )
        self.db.add(TaskAttachment(
            id=attachment_id, work_item_id=self.task.id, workspace_id=self.task.workspace_id,
            uploader_id="alice", filename="rollback.txt", content_type="text/plain",
            size_bytes=len(b"rollback evidence"), file_path=source_path,
        ))
        self.db.commit()
        preview = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        original_task_count = self.db.query(WorkItem).count()

        with patch("routes.tasks_api.WorkItemSourceContext", side_effect=RuntimeError("forced failure")):
            with self.assertRaisesRegex(RuntimeError, "forced failure"):
                self.alice.post(
                    f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks",
                    json={"capture_token": preview.json()["capture_token"], "title": "Will roll back"},
                )

        self.assertEqual(self.db.query(WorkItem).count(), original_task_count)
        self.assertEqual(self.db.query(TaskAttachment).count(), 1)
        self.assertTrue(os.path.isfile(source_path))
        files = []
        directories = []
        for root, _directories, names in os.walk(self.upload_temp.name):
            files.extend(os.path.join(root, name) for name in names)
            directories.extend(os.path.join(root, name) for name in _directories)
        self.assertEqual(files, [source_path])
        self.assertEqual(set(directories), {
            os.path.dirname(os.path.dirname(source_path)), os.path.dirname(source_path),
        })

    def test_failed_clone_unlink_is_durably_retried_after_request_exits(self):
        from sqlalchemy import text
        from services.task_attachments import store_task_upload

        attachment_id = "source-durable-cleanup"
        source_path = store_task_upload(
            self.task.workspace_id, self.task.id, attachment_id, b"durable rollback evidence",
        )
        self.db.add(TaskAttachment(
            id=attachment_id, work_item_id=self.task.id, workspace_id=self.task.workspace_id,
            uploader_id="alice", filename="durable.txt", content_type="text/plain",
            size_bytes=len(b"durable rollback evidence"), file_path=source_path,
        ))
        self.db.commit()
        preview = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )
        self.assertEqual(preview.status_code, 200, preview.text)

        with patch("routes.tasks_api.WorkItemSourceContext", side_effect=RuntimeError("forced failure")), \
             patch("routes.tasks_api.os.unlink", side_effect=OSError("temporary disk error")):
            with self.assertRaisesRegex(RuntimeError, "forced failure"):
                self.alice.post(
                    f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks",
                    json={"capture_token": preview.json()["capture_token"],
                          "title": "Retry durable cleanup"},
                )

        rows = self.db.execute(text(
            "SELECT id, file_path, status FROM work_item_source_context_object_intents "
            "WHERE work_item_id <> :source_task_id"
        ), {"source_task_id": self.task.id}).fetchall()
        self.assertEqual(len(rows), 1)
        intent_id, orphan_path, status = rows[0]
        self.assertEqual(status, "pending")
        self.assertTrue(os.path.isfile(orphan_path))
        with open(orphan_path + ".part", "wb") as partial:
            partial.write(b"interrupted upload")

        from models.source_context_object_intent import SourceContextObjectIntent
        from services.source_context_cleanup import process_pending_cleanup
        intent = self.db.get(SourceContextObjectIntent, intent_id)
        intent.not_before = utcnow() - timedelta(seconds=1)
        self.db.commit()
        with patch("services.source_context_cleanup.os.unlink",
                   side_effect=OSError("worker disk retry")):
            self.assertEqual(process_pending_cleanup(self.db), 0)
        self.db.expire_all()
        intent = self.db.get(SourceContextObjectIntent, intent_id)
        self.assertEqual(intent.status, "pending")
        self.assertEqual(intent.attempts, 1)
        self.assertIn("worker disk retry", intent.last_error)
        intent.not_before = utcnow() - timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(process_pending_cleanup(self.db), 1)
        self.assertFalse(os.path.exists(orphan_path))
        self.assertFalse(os.path.exists(orphan_path + ".part"))
        self.assertIsNone(self.db.get(SourceContextObjectIntent, intent_id))

    def test_sweeper_keeps_a_clone_that_has_a_committed_attachment_row(self):
        from models.source_context_object_intent import SourceContextObjectIntent
        from services.source_context_cleanup import process_pending_cleanup
        from services.task_attachments import store_task_upload

        attachment_id = "source-retained-clone"
        path = store_task_upload(self.task.workspace_id, self.task.id, attachment_id, b"keep")
        self.db.add(TaskAttachment(
            id=attachment_id, work_item_id=self.task.id, workspace_id=self.task.workspace_id,
            uploader_id="alice", filename="retained.txt", content_type="text/plain",
            size_bytes=4, file_path=path,
        ))
        intent = SourceContextObjectIntent(
            workspace_id=self.task.workspace_id, work_item_id=self.task.id,
            attachment_id=attachment_id, file_path=path,
            status="pending", not_before=utcnow() - timedelta(seconds=1),
        )
        self.db.add(intent)
        self.db.commit()

        self.assertEqual(process_pending_cleanup(self.db), 1)
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(self.db.query(SourceContextObjectIntent).count(), 0)

    def test_source_context_cleanup_worker_drains_persisted_intents(self):
        from main import _source_context_cleanup_loop
        from models.source_context_object_intent import SourceContextObjectIntent
        from services.task_attachments import store_task_upload

        attachment_id = "source-worker-recovery"
        path = store_task_upload(self.task.workspace_id, self.task.id, attachment_id, b"orphan")
        self.db.add(SourceContextObjectIntent(
            workspace_id=self.task.workspace_id, work_item_id=self.task.id,
            attachment_id=attachment_id, file_path=path,
            status="cleaning", not_before=utcnow() - timedelta(seconds=1),
            lease_token="interrupted-worker-lease",
            lease_expires_at=utcnow() - timedelta(seconds=1),
        ))
        self.db.commit()
        sleep_calls = 0

        async def one_round_then_stop(_delay):
            nonlocal sleep_calls
            sleep_calls += 1
            if sleep_calls > 1:
                raise asyncio.CancelledError

        with patch("main.asyncio.sleep", new=one_round_then_stop):
            asyncio.run(_source_context_cleanup_loop())

        self.assertEqual(sleep_calls, 2)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.db.query(SourceContextObjectIntent).count(), 0)

    def test_attached_snapshot_is_not_selected_by_orphan_file_sweeper(self):
        from models.task_source_context import WorkItemSourceContext
        from models.source_context_object_intent import SourceContextObjectIntent
        from services.source_context_cleanup import process_pending_cleanup

        preview = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtask-preview", json={},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        response = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{self.anchor.id}/subtasks",
            json={"capture_token": preview.json()["capture_token"], "title": "Retained snapshot"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        child_id = response.json()["task"]["id"]
        context = self.db.query(WorkItemSourceContext).filter_by(child_work_item_id=child_id).one()
        self.assertEqual(self.db.query(SourceContextObjectIntent).count(), 0)

        self.db.commit()
        self.assertEqual(process_pending_cleanup(self.db), 0)
        self.db.expire_all()
        self.assertIsNotNone(self.db.query(WorkItemSourceContext).filter_by(
            child_work_item_id=child_id,
        ).one_or_none())

    def test_comment_attachment_is_bound_listed_captured_and_cloned_into_child_task(self):
        upload = self.alice.post(
            f"/api/tasks/{self.task.id}/comment-attachments",
            files={"file": ("comment-proof.txt", b"comment attachment bytes", "text/plain")},
        )
        self.assertEqual(upload.status_code, 201, upload.text)
        uploaded = upload.json()

        comment_response = self.alice.post(f"/api/tasks/{self.task.id}/comment", json={
            "body": "Context that carries a file",
            "attachment_ids": [uploaded["id"]],
            "idempotency_key": "comment-with-source-file",
        })
        self.assertEqual(comment_response.status_code, 200, comment_response.text)
        comment = comment_response.json()["comment"]
        self.assertEqual([attachment["id"] for attachment in comment["attachments"]], [uploaded["id"]])
        replay = self.alice.post(f"/api/tasks/{self.task.id}/comment", json={
            "body": "Context that carries a file",
            "attachment_ids": [uploaded["id"]],
            "idempotency_key": "comment-with-source-file",
        })
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertTrue(replay.json()["deduped"])
        self.assertEqual(replay.json()["comment"]["id"], comment["id"])
        self.assertEqual([attachment["id"] for attachment in replay.json()["comment"]["attachments"]],
                         [uploaded["id"]])
        replay_without_attachment = self.alice.post(f"/api/tasks/{self.task.id}/comment", json={
            "body": "Context that carries a file",
            "idempotency_key": "comment-with-source-file",
        })
        self.assertEqual(replay_without_attachment.status_code, 409)

        listed = self.alice.get(f"/api/tasks/{self.task.id}/comments")
        listed_comment = next(row for row in listed.json()["comments"] if row["id"] == comment["id"])
        self.assertEqual(listed_comment["attachments"][0]["filename"], "comment-proof.txt")
        downloaded = self.alice.get(uploaded["download_url"])
        self.assertEqual(downloaded.status_code, 200, downloaded.text)
        self.assertEqual(downloaded.content, b"comment attachment bytes")

        preview = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{comment['id']}/subtask-preview", json={},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        captured = next(row for row in preview.json()["comment_thread"] if row["id"] == comment["id"])
        self.assertEqual(captured["attachments"][0]["id"], uploaded["id"])
        created = self.alice.post(
            f"/api/tasks/{self.task.id}/comments/{comment['id']}/subtasks",
            json={"capture_token": preview.json()["capture_token"], "title": "Child from comment file"},
        )
        self.assertEqual(created.status_code, 201, created.text)
        child_id = created.json()["task"]["id"]
        from models.task_attachment import TaskAttachment
        child_attachment = self.db.query(TaskAttachment).filter_by(work_item_id=child_id).one()
        clone_download = self.alice.get(
            f"/api/tasks/{child_id}/attachments/{child_attachment.id}/download",
        )
        self.assertEqual(clone_download.status_code, 200, clone_download.text)
        self.assertEqual(clone_download.content, b"comment attachment bytes")

        from models.comment_attachment import WorkItemCommentAttachment
        source_attachment = self.db.query(WorkItemCommentAttachment).filter_by(id=uploaded["id"]).one()
        source_path = source_attachment.file_path
        deleted = self.alice.delete(
            f"/api/tasks/{self.task.id}/comments/{comment['id']}",
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(self.db.query(WorkItemCommentAttachment).filter_by(id=uploaded["id"]).count(), 0)
        from services.task_attachments import process_pending_cleanup
        self.assertEqual(process_pending_cleanup(self.db), 1)
        self.assertFalse(os.path.exists(source_path))
        self.assertTrue(os.path.exists(child_attachment.file_path))
        child_detail = self.alice.get(f"/api/tasks/{child_id}")
        child_context = child_detail.json()["task"]["source_context"]
        self.assertEqual(child_context["attachment_copies"], {uploaded["id"]: child_attachment.id})
        child_download_after_comment_delete = self.alice.get(
            f"/api/tasks/{child_id}/attachments/{child_context['attachment_copies'][uploaded['id']]}/download",
        )
        self.assertEqual(child_download_after_comment_delete.status_code, 200)
        self.assertEqual(child_download_after_comment_delete.content, b"comment attachment bytes")
