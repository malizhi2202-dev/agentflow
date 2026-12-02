"""Task quick-action definitions are workspace-scoped resources."""
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from tests._auth_harness import AuthHarness


class TestQuickActionDefinitions(AuthHarness, unittest.TestCase):
    def _workspace_id(self):
        from models.workspace import Workspace
        return self.db.query(Workspace).filter_by(slug="default").one().id

    def _agent(self, client, workspace_id, name="Review Agent"):
        response = client.post("/api/agents", json={
            "name": name, "runtime": "codex", "model_name": "test-model",
            "workspace_id": workspace_id,
        })
        self.assertEqual(response.status_code, 200, response.text)
        agent_id = response.json()["id"]
        public = client.put(f"/api/agents/{agent_id}", json={"visibility": "public"})
        self.assertEqual(public.status_code, 200, public.text)
        return agent_id

    def _task(self, client, title="Build pipeline"):
        response = client.post("/api/tasks", json={
            "title": title, "status": "todo", "triage_state": "triaged",
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["task"]["id"]

    def _action(self, client, workspace_id, agent_id, **overrides):
        payload = {
            "name": "Review task", "prompt": "Review the task for risks.",
            "target_agent_id": agent_id, "visibility": "private",
        }
        payload.update(overrides)
        response = client.post(f"/api/workspaces/{workspace_id}/quick-actions", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_owner_can_create_and_list_workspace_quick_action(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id)

        created = owner.post(f"/api/workspaces/{workspace_id}/quick-actions", json={
            "name": "Review task",
            "prompt": "Review the task and identify risks.",
            "target_agent_id": agent_id,
            "visibility": "public",
        })

        self.assertEqual(created.status_code, 201, created.text)
        action = created.json()
        self.assertEqual(action["workspace_id"], workspace_id)
        self.assertEqual(action["target_agent_id"], agent_id)
        self.assertEqual(action["visibility"], "public")
        listed = owner.get(f"/api/workspaces/{workspace_id}/quick-actions")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([row["id"] for row in listed.json()], [action["id"]])

    def test_private_actions_are_creator_only_and_public_actions_are_manager_written(self):
        owner = self.client("root")
        member = self.client("alice")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id)
        base = {"name": "Review", "prompt": "Review risks.", "target_agent_id": agent_id}

        private = member.post(f"/api/workspaces/{workspace_id}/quick-actions", json={
            **base, "visibility": "private",
        })
        self.assertEqual(private.status_code, 201, private.text)
        public_denied = member.post(f"/api/workspaces/{workspace_id}/quick-actions", json={
            **base, "name": "Public review", "visibility": "public",
        })
        self.assertEqual(public_denied.status_code, 403, public_denied.text)
        self.assertEqual(owner.get(
            f"/api/workspaces/{workspace_id}/quick-actions",
        ).json(), [])
        owner_public = owner.post(f"/api/workspaces/{workspace_id}/quick-actions", json={
            **base, "name": "Shared review", "visibility": "public",
        })
        self.assertEqual(owner_public.status_code, 201, owner_public.text)
        visible_ids = {row["id"] for row in member.get(
            f"/api/workspaces/{workspace_id}/quick-actions",
        ).json()}
        self.assertEqual(visible_ids, {private.json()["id"], owner_public.json()["id"]})
        edit_denied = member.patch(
            f"/api/workspaces/{workspace_id}/quick-actions/{owner_public.json()['id']}",
            json={"prompt": "Take over"},
        )
        self.assertEqual(edit_denied.status_code, 404)

    def test_private_action_run_is_creator_only_even_for_workspace_admin(self):
        owner = self.client("root")
        member = self.client("alice")
        workspace_id = self._workspace_id()
        agent_id = self._agent(member, workspace_id, "Alice review agent")
        action = self._action(member, workspace_id, agent_id)
        task_id = self._task(member, title="Private action permission check")

        admin_list = owner.get(f"/api/tasks/{task_id}/quick-actions")
        self.assertEqual(admin_list.status_code, 200, admin_list.text)
        self.assertNotIn(action["id"], {row["id"] for row in admin_list.json()})
        admin_preview = owner.post(
            f"/api/tasks/{task_id}/quick-actions/{action['id']}/render", json={},
        )
        self.assertEqual(admin_preview.status_code, 404, admin_preview.text)
        admin_run = owner.post(
            f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
            json={"idempotency_key": "admin-must-not-run-private"},
        )
        self.assertEqual(admin_run.status_code, 404, admin_run.text)

        member_list = member.get(f"/api/tasks/{task_id}/quick-actions")
        self.assertEqual(member_list.status_code, 200, member_list.text)
        self.assertIn(action["id"], {row["id"] for row in member_list.json()})
        with patch("services.collab_service.execute_queued_task_run") as execute:
            member_run = member.post(
                f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
                json={"idempotency_key": "creator-can-run-private"},
            )
        self.assertEqual(member_run.status_code, 200, member_run.text)
        self.assertEqual(execute.call_count, 1)

        from models.collab import WorkItemComment, WorkItemRun
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 1)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 1)

    def test_prompt_template_and_mention_syntax_are_rejected(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id)
        for prompt in ("Review {{task.title}}", "Please notify [team](mention://all/all)"):
            response = owner.post(f"/api/workspaces/{workspace_id}/quick-actions", json={
                "name": "Unsafe", "prompt": prompt, "target_agent_id": agent_id,
                "visibility": "private",
            })
            self.assertEqual(response.status_code, 400, response.text)

    def test_private_quick_action_supports_update_archive_and_delete(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id)
        created = owner.post(f"/api/workspaces/{workspace_id}/quick-actions", json={
            "name": "Draft review", "prompt": "Review the task.",
            "target_agent_id": agent_id, "visibility": "private",
        })
        self.assertEqual(created.status_code, 201, created.text)
        action_id = created.json()["id"]

        updated = owner.patch(f"/api/workspaces/{workspace_id}/quick-actions/{action_id}", json={
            "name": "Final review", "archived": True,
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertTrue(updated.json()["archived"])
        self.assertEqual(owner.get(
            f"/api/workspaces/{workspace_id}/quick-actions?include_archived=false",
        ).json(), [])
        self.assertEqual(owner.get(
            f"/api/workspaces/{workspace_id}/quick-actions?include_archived=true",
        ).json()[0]["name"], "Final review")

        deleted = owner.delete(f"/api/workspaces/{workspace_id}/quick-actions/{action_id}")
        self.assertEqual(deleted.status_code, 204, deleted.text)
        self.assertEqual(owner.get(
            f"/api/workspaces/{workspace_id}/quick-actions",
        ).json(), [])

    def test_action_cannot_target_agent_from_another_workspace(self):
        from models.workspace import Workspace, WorkspaceMember
        owner = self.client("root")
        workspace_id = self._workspace_id()
        other = Workspace(name="Other", slug="other-qact", created_by="root")
        self.db.add(other)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=other.id, user_id="root", role="owner"))
        self.db.commit()
        foreign_agent_id = self._agent(owner, other.id, "Foreign Agent")

        response = owner.post(f"/api/workspaces/{workspace_id}/quick-actions", json={
            "name": "Cross workspace", "prompt": "Review this task.",
            "target_agent_id": foreign_agent_id, "visibility": "private",
        })
        self.assertEqual(response.status_code, 400, response.text)

    def test_task_render_is_read_only_and_run_creates_attributed_idempotent_comment(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id)
        action = self._action(owner, workspace_id, agent_id)
        task_id = self._task(owner)
        from models.collab import WorkItemComment, WorkItemRun

        render = owner.post(
            f"/api/tasks/{task_id}/quick-actions/{action['id']}/render", json={},
        )
        self.assertEqual(render.status_code, 200, render.text)
        self.assertEqual(render.json()["prompt"], action["prompt"])
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 0)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 0)

        with patch("services.collab_service.execute_queued_task_run") as execute:
            run = owner.post(
                f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
                json={"idempotency_key": "review-once"},
            )
            self.assertEqual(run.status_code, 200, run.text)
            comment = run.json()["comment"]
            self.assertEqual(comment["quick_action_id"], action["id"])
            self.assertEqual(comment["body"], action["prompt"])
            self.assertEqual(run.json()["run"]["agent_id"], agent_id)

            replay = owner.post(
                f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
                json={"idempotency_key": "review-once"},
            )
            self.assertEqual(execute.call_count, 1)
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json()["comment"]["id"], comment["id"])
        self.assertEqual(replay.json()["run"]["id"], run.json()["run"]["id"])
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 1)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 1)
        from models.quick_action import QuickAction
        self.assertEqual(self.db.query(QuickAction).filter_by(id=action["id"]).one().usage_count, 1)

    def test_concurrent_quick_action_retries_share_one_comment_and_run(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id)
        action = self._action(owner, workspace_id, agent_id)
        task_id = self._task(owner, title="Concurrent quick action")
        from models.collab import WorkItemComment, WorkItemRun

        start_barrier = threading.Barrier(2)

        def submit():
            from fastapi import BackgroundTasks
            from starlette.requests import Request
            from routes.tasks_api import run_task_quick_action

            db = self.Session()
            try:
                start_barrier.wait(timeout=10)
                request = Request({"type": "http", "method": "POST", "path": "/",
                                   "headers": [], "query_string": b""})
                request.state.workspace_user = {
                    "id": "root", "role": "admin", "workspace_id": workspace_id,
                }
                background = BackgroundTasks()
                result = run_task_quick_action(
                    task_id, action["id"], {"idempotency_key": "same-concurrent-request"},
                    request, background, db,
                )
                return result, background.tasks
            finally:
                db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _index: submit(), range(2)))

        payloads = [result for result, _background in results]
        self.assertEqual(len({payload["comment"]["id"] for payload in payloads}), 1)
        self.assertEqual(len({payload["run"]["id"] for payload in payloads}), 1)
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 1)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 1)
        self.assertEqual(sum(len(background) for _result, background in results), 1)
        from models.quick_action import QuickAction
        self.assertEqual(self.db.query(QuickAction).filter_by(id=action["id"]).one().usage_count, 1)

    def test_quick_action_retry_recovers_after_comment_commit_but_run_queue_failure(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id)
        action = self._action(owner, workspace_id, agent_id)
        task_id = self._task(owner, title="Retry after queue failure")
        from models.collab import WorkItemComment, WorkItemRun
        from models.quick_action import QuickAction

        with patch("services.collab_service.queue_comment_trigger_run",
                   side_effect=RuntimeError("temporary queue failure")):
            with self.assertRaisesRegex(RuntimeError, "temporary queue failure"):
                owner.post(
                    f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
                    json={"idempotency_key": "recover-same-action"},
                )

        committed_comment = self.db.query(WorkItemComment).filter_by(work_item_id=task_id).one()
        self.assertEqual(committed_comment.quick_action_id, action["id"])
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 0)
        self.assertEqual(self.db.query(QuickAction).filter_by(id=action["id"]).one().usage_count, 1)

        with patch("services.collab_service.execute_queued_task_run") as execute:
            retry = owner.post(
                f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
                json={"idempotency_key": "recover-same-action"},
            )
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertEqual(retry.json()["comment"]["id"], committed_comment.id)
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 1)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 1)
        self.assertEqual(execute.call_count, 1)
        self.assertEqual(self.db.query(QuickAction).filter_by(id=action["id"]).one().usage_count, 1)

    def test_quick_action_rechecks_agent_after_revocation_before_comment(self):
        owner = self.client("root")
        member = self.client("alice")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id, "Revocable public agent")
        action = self._action(owner, workspace_id, agent_id, visibility="public")
        task_id = self._task(member, title="Agent permission race")
        from models.agent import Agent
        from models.collab import WorkItemComment, WorkItemRun
        from routes import tasks_api

        original_check = tasks_api._quick_action_for_task
        checks = 0

        def revoke_after_initial_check(*args, **kwargs):
            nonlocal checks
            result = original_check(*args, **kwargs)
            checks += 1
            if checks == 1:
                concurrent = self.Session()
                try:
                    concurrent.query(Agent).filter_by(id=agent_id).update(
                        {"visibility": "private"}, synchronize_session=False,
                    )
                    concurrent.commit()
                finally:
                    concurrent.close()
            return result

        with patch.object(tasks_api, "_quick_action_for_task", side_effect=revoke_after_initial_check):
            response = member.post(
                f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
                json={"idempotency_key": "must-stop-after-revocation"},
            )

        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(checks, 1, "the locked recheck must reject before returning an Agent")
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 0)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 0)

    def test_quick_action_rechecks_caller_credential_before_comment(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItemComment, WorkItemRun
        from models.quick_action import QuickAction
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import session_service

        owner = self.client("root")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id, "Quick action credential race agent")
        original_check = tasks_api._quick_action_for_task
        for credential_kind in ("cookie", "pat"):
            action = self._action(
                owner, workspace_id, agent_id, name=f"撤权快捷操作-{credential_kind}",
                visibility="public",
            )
            task_id = self._task(self.client("alice"), title=f"快捷操作撤权-{credential_kind}")
            if credential_kind == "cookie":
                client = self.client("alice")
                credential_id = self.db.query(SessionToken.id).filter_by(
                    user_id="alice",
                ).order_by(SessionToken.id.desc()).first()[0]
                headers = None
            else:
                issued = session_service.create_pat("alice", "快捷操作撤权回归", [])
                client = TestClient(app, client=("127.0.0.1", 50000))
                credential_id = self.db.query(PatToken.id).filter_by(
                    user_id="alice",
                ).order_by(PatToken.id.desc()).first()[0]
                headers = {"Authorization": f"Bearer {issued['token']}"}

            revoked = []
            checks = 0

            def action_check_then_revoke(*args, **kwargs):
                nonlocal checks
                result = original_check(*args, **kwargs)
                checks += 1
                if checks == 1:
                    if credential_kind == "cookie":
                        revoked.append(session_service.revoke_session(session_id=credential_id))
                    else:
                        revoked.append(session_service.revoke_pat("alice", credential_id))
                return result

            with patch.object(tasks_api, "_quick_action_for_task", side_effect=action_check_then_revoke), \
                    patch("services.collab_service.execute_queued_task_run") as execute:
                response = client.post(
                    f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
                    json={"idempotency_key": f"credential-revoke-{credential_kind}"},
                    headers=headers,
                )

            self.assertEqual(revoked, [True])
            self.assertEqual(response.status_code, 401, response.text[:500])
            self.assertEqual(execute.call_count, 0)
            self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 0)
            self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 0)
            self.assertEqual(self.db.query(QuickAction).filter_by(id=action["id"]).one().usage_count, 0)

    def test_quick_action_does_not_queue_after_agent_revoked_at_comment_commit(self):
        owner = self.client("root")
        member = self.client("alice")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id, "Revocable public agent")
        action = self._action(owner, workspace_id, agent_id, visibility="public")
        task_id = self._task(member, title="Agent permission commit race")
        from models.agent import Agent
        from models.collab import WorkItemComment, WorkItemRun
        from models.quick_action import QuickAction
        from services import collab_service

        original_add_comment = collab_service.add_comment

        def revoke_after_comment_commit(*args, **kwargs):
            result = original_add_comment(*args, **kwargs)
            concurrent = self.Session()
            try:
                concurrent.query(Agent).filter_by(id=agent_id).update(
                    {"visibility": "private"}, synchronize_session=False,
                )
                concurrent.commit()
            finally:
                concurrent.close()
            return result

        with patch.object(collab_service, "add_comment", side_effect=revoke_after_comment_commit):
            response = member.post(
                f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
                json={"idempotency_key": "must-not-queue-after-comment"},
            )

        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 1)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 0)
        self.assertEqual(self.db.query(QuickAction).filter_by(id=action["id"]).one().usage_count, 1)

    def test_queued_quick_action_run_is_cancelled_if_agent_access_is_revoked_before_worker_start(self):
        owner = self.client("root")
        member = self.client("alice")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id, "Revocable queued agent")
        action = self._action(owner, workspace_id, agent_id, visibility="public")
        task_id = self._task(member, title="Queued run revoked before start")
        from models.agent import Agent
        from models.collab import WorkItemRun
        from models.execution_event import ExecutionEvent
        from routes.tasks_api import run_task_quick_action
        from fastapi import BackgroundTasks
        from starlette.requests import Request

        request = Request({"type": "http", "method": "POST", "path": "/",
                           "headers": [], "query_string": b""})
        request.state.workspace_user = {
            "id": "alice", "role": "member", "workspace_id": workspace_id,
        }
        background = BackgroundTasks()
        with patch("services.collab_service.execute_queued_task_run") as scheduled:
            result = run_task_quick_action(
                task_id, action["id"], {"idempotency_key": "revoke-before-worker"},
                request, background, self.db,
            )
        self.assertEqual(scheduled.call_count, 0)
        self.assertEqual(len(background.tasks), 1)
        run_id = result["run"]["run_id"]
        queued = self.db.query(WorkItemRun).filter_by(run_id=run_id).one()
        self.assertEqual(queued.status, "queued")

        self.db.query(Agent).filter_by(id=agent_id).update(
            {"visibility": "private"}, synchronize_session=False,
        )
        self.db.commit()
        from services.collab_service import execute_queued_task_run
        with patch("services.chat_service.ChatService.send_message") as send_message:
            execute_queued_task_run(run_id, task_id, agent_id)

        self.db.expire_all()
        terminal = self.db.query(WorkItemRun).filter_by(run_id=run_id).one()
        self.assertEqual(terminal.status, "cancelled")
        self.assertEqual(terminal.cancel_reason, "context_revoked")
        self.assertEqual(send_message.call_count, 0)
        event = self.db.query(ExecutionEvent).filter_by(run_id=run_id).one()
        self.assertEqual(event.event_type, "cancelled")
        self.assertIn("无权调用此 Agent", event.payload_json)

    def test_triage_and_archived_agent_gate_quick_action_without_side_effects(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        agent_id = self._agent(owner, workspace_id)
        action = self._action(owner, workspace_id, agent_id)
        task_id = self._task(owner, title="Needs triage")
        from models.collab import WorkItem, WorkItemComment, WorkItemRun

        task = self.db.query(WorkItem).filter_by(id=task_id).one()
        task.triage_state = "needs_triage"
        self.db.commit()
        rejected = owner.post(
            f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
            json={"idempotency_key": "not-yet-triaged"},
        )
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 0)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 0)
        task.triage_state = "triaged"
        from models.agent import Agent
        self.db.query(Agent).filter_by(id=agent_id).update({"status": "archived"})
        self.db.commit()
        unavailable = owner.post(
            f"/api/tasks/{task_id}/quick-actions/{action['id']}/run",
            json={"idempotency_key": "archived-target"},
        )
        self.assertEqual(unavailable.status_code, 409, unavailable.text)
        self.assertEqual(self.db.query(WorkItemComment).filter_by(work_item_id=task_id).count(), 0)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task_id).count(), 0)


if __name__ == "__main__":
    unittest.main()
