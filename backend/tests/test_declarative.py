"""P2-5 声明式 API 四件组：ETag/If-Match→412 · apiVersion/kind · generation/conditions · 账本+SSE。"""
import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from sqlalchemy.orm import sessionmaker

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from models.declarative import ChangeLog, ResourceCondition
from models.collab import WorkItem, WorkItemRun
from models.workflow import Workflow
from services import declarative as d
from tests._mysql_harness import reset_mysql_test_engine
from tests._auth_harness import AuthHarness


class _Base(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self.db = self.Session()

    def tearDown(self):
        self.db.close()


class TestEtag(_Base):
    def test_canonical_hash_is_key_order_independent(self):
        self.assertEqual(d.canonical_hash({"a": 1, "b": [2, 3]}),
                         d.canonical_hash({"b": [2, 3], "a": 1}))
        self.assertNotEqual(d.canonical_hash({"a": 1}), d.canonical_hash({"a": 2}))
        self.assertTrue(d.etag_for({"a": 1}).startswith('"'))

    def _req(self, if_match=None):
        headers = {}
        if if_match is not None:
            headers["if-match"] = if_match
        return Request({"type": "http", "headers": [
            (k.encode(), v.encode()) for k, v in headers.items()
        ], "method": "PUT", "path": "/x"})

    def test_match_and_mismatch(self):
        payload = {"a": 1}
        d.check_if_match(self._req(d.etag_for(payload)), payload)      # 匹配：放行
        d.check_if_match(self._req("*"), {"any": True})                # 通配：放行
        d.check_if_match(self._req(None), payload)                     # 未带：不拦
        with self.assertRaises(d.PreconditionFailed) as ctx:
            d.check_if_match(self._req('"deadbeef"'), payload)
        self.assertEqual(ctx.exception.status_code, 412)


class TestDocumentMeta(_Base):
    def test_defaults_and_kind_validation(self):
        meta = d.validate_document({}, expected_kind="WorkflowConfig")
        self.assertEqual(meta["apiVersion"], "agentflow/v1")
        self.assertEqual(meta["kind"], "WorkflowConfig")
        meta = d.validate_document({"apiVersion": "agentflow/v1", "kind": "Workflow"})
        self.assertFalse(meta["deprecated"])
        with self.assertRaises(Exception):
            d.validate_document({"kind": "Nope"})
        with self.assertRaises(Exception):
            d.validate_document({"kind": "Workflow"}, expected_kind="WorkflowConfig")
        with self.assertRaises(Exception):
            d.validate_document({"apiVersion": "v9"})


class TestChangeLog(_Base):
    def test_generation_increments_and_events(self):
        first = d.append_change(self.db, "workflow", "1", "alice", "update",
                                before_hash="a", after_hash="b", payload={"x": 1})
        self.db.commit()
        second = d.append_change(self.db, "workflow", "1", "alice", "update")
        self.db.commit()
        self.assertEqual((first.generation, second.generation), (1, 2))
        events, resync = d.list_changes(self.db, since=0)
        self.assertEqual(len(events), 2)
        self.assertFalse(resync)
        self.assertEqual(events[0]["payload"], {"x": 1})
        # 增量游标
        events, _ = d.list_changes(self.db, since=events[0]["id"])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["id"], second.id)

    def test_cursor_expired_requests_resync(self):
        for _ in range(3):
            d.append_change(self.db, "workflow", "1", "alice", "update")
        self.db.commit()
        _, resync = d.list_changes(self.db, since=0)
        self.assertFalse(resync)                      # 0 = 从头，不算过期
        rows = self.db.query(ChangeLog).order_by(ChangeLog.id.asc()).all()
        self.assertTrue(d.list_changes(self.db, since=10 ** 6)[1] is False)
        # 模拟账本被裁剪：最早一行 id=5，游标 2 → resync
        self.db.query(ChangeLog).filter(ChangeLog.id == rows[0].id).delete()
        self.db.query(ChangeLog).filter(ChangeLog.id == rows[1].id).delete()
        self.db.commit()
        _, resync = d.list_changes(self.db, since=1)
        self.assertTrue(resync)

    def test_conditions_observed_generation(self):
        change = d.append_change(self.db, "workflow", "9", "alice", "update")
        d.set_condition(self.db, "workflow", "9", "True", reason="Applied",
                        message="ok", observed_generation=change.generation)
        self.db.commit()
        conds = d.conditions(self.db, "workflow", "9")
        self.assertEqual(conds[0]["status"], "True")
        self.assertEqual(conds[0]["observedGeneration"], 1)
        self.assertEqual(conds[0]["type"], "Ready")
        # 再次 set 覆盖而不是新增
        d.set_condition(self.db, "workflow", "9", "False", reason="Drift",
                        observed_generation=0)
        self.db.commit()
        conds = d.conditions(self.db, "workflow", "9")
        self.assertEqual(len(conds), 1)
        self.assertEqual(conds[0]["status"], "False")
        self.assertEqual(self.db.query(ResourceCondition).count(), 1)

    def test_envelope_reports_generations(self):
        d.append_change(self.db, "workflow", "5", "alice", "update")
        d.set_condition(self.db, "workflow", "5", "True", observed_generation=1)
        self.db.commit()
        env = d.envelope({"name": "wf"}, "workflow", "5", self.db)
        self.assertEqual(env["kind"], "Workflow")
        self.assertEqual(env["spec"], {"name": "wf"})
        self.assertEqual(env["status"]["generation"], 1)
        self.assertEqual(env["status"]["observedGeneration"], 1)
        self.assertEqual(env["status"]["conditions"][0]["status"], "True")


class TestWatchSse(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self._p = patch("routes.watch_api.SessionLocal", self.Session)
        self._p.start()
        db = self.Session()
        workflow = Workflow(owner_id="alice", name="visible", spec_json={})
        db.add(workflow)
        db.flush()
        d.append_change(db, "workflow", str(workflow.id), "alice", "update", payload={"k": "v"})
        db.commit()
        db.close()
        # 独立 app，只挂 watch 路由，避免整套认证中间件
        from routes.watch_api import router

        app = FastAPI()
        app.include_router(router)
        @app.middleware("http")
        async def fake_authenticated_user(request, call_next):
            request.state.user = {"id": "admin", "role": "admin", "active": True}
            return await call_next(request)
        self.client = TestClient(app)

    def tearDown(self):
        self._p.stop()

    def test_streams_history_then_stops(self):
        r = self.client.get("/api/watch?since=0&max_polls=0")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"].split(";")[0], "text/event-stream")
        body = r.text
        self.assertIn("event: change", body)
        self.assertIn('"resource_type": "workflow"', body)
        self.assertIn("id: 1", body)

    def test_cursor_endpoint_returns_current_change_log_high_water_mark(self):
        response = self.client.get("/api/watch/cursor")
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual({"cursor": 1}, response.json())

    def test_expired_cursor_emits_resync(self):
        # 账本被裁剪：最早剩余行 id=10，而客户端游标停在 1 → 中间事件已不存在，必须 resync
        db = self.Session()
        db.query(ChangeLog).delete()          # 清掉 setUp 里的 id=1，模拟历史被裁掉
        db.query(Workflow).delete()
        workflow = Workflow(id=9, owner_id="alice", name="visible", spec_json={})
        db.add(workflow)
        db.add(ChangeLog(id=10, resource_type="workflow", resource_id="9",
                         generation=1, actor="alice", action="update"))
        db.commit()
        db.close()
        r = self.client.get("/api/watch?since=1&max_polls=0")
        self.assertEqual(r.status_code, 200)
        self.assertIn("event: resync", r.text)
        self.assertIn('"reason": "cursor_expired"', r.text)


class TestWatchOwnerIsolation(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        from routes import watch_api
        self._watch_session_patch = patch.object(watch_api, "SessionLocal", self.Session)
        self._watch_session_patch.start()
        alice_wf = Workflow(owner_id="alice", name="alice-private", spec_json={})
        bob_wf = Workflow(owner_id="bob", name="bob-private", spec_json={})
        self.db.add_all([alice_wf, bob_wf])
        self.db.flush()
        d.append_change(self.db, "workflow", str(alice_wf.id), "alice", "update",
                        payload={"name": alice_wf.name})
        d.append_change(self.db, "workflow", str(bob_wf.id), "bob", "update",
                        payload={"name": bob_wf.name})
        self.db.commit()

    def tearDown(self):
        self._watch_session_patch.stop()
        AuthHarness.tearDown(self)

    def test_member_receives_only_owned_workflow_changes(self):
        response = self.client("alice").get("/api/watch?since=0&max_polls=0")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("alice-private", response.text)
        self.assertNotIn("bob-private", response.text)

    def test_admin_receives_all_workflow_changes(self):
        response = self.client("root").get("/api/watch?since=0&max_polls=0")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("alice-private", response.text)
        self.assertIn("bob-private", response.text)

    def test_revoked_user_stops_receiving_events_during_stream(self):
        import asyncio

        async def revoke_and_append():
            with open(self.users_file, encoding="utf-8") as source:
                data = json.load(source)
            next(user for user in data["users"] if user["id"] == "alice")["active"] = False
            with open(self.users_file, "w", encoding="utf-8") as target:
                json.dump(data, target)
            db = self.Session()
            try:
                bob_wf = db.query(Workflow).filter_by(owner_id="bob").one()
                d.append_change(db, "workflow", str(bob_wf.id), "bob", "update",
                                payload={"name": "bob-added-after-revoke"})
                db.commit()
            finally:
                db.close()

        client = self.client("alice")
        with patch("routes.watch_api._poll_sleep", side_effect=revoke_and_append):
            response = client.get("/api/watch?since=0&max_polls=1")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("alice-private", response.text)
        self.assertNotIn("bob-added-after-revoke", response.text)


class TestTaskWatchIsolation(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def test_inbox_hint_is_visible_only_to_recipient_and_tracks_read(self):
        from models.collab import InboxItem
        from routes import watch_api

        with patch.object(watch_api, "SessionLocal", self.Session):
            created = self.client("alice").post("/api/tasks", json={
                "title": "通知同步", "assignee_kind": "member", "assignee_id": "bob",
            })
            self.assertEqual(created.status_code, 200, created.text)
            task_id = created.json()["task"]["id"]
            notification = self.db.query(InboxItem).filter_by(
                work_item_id=task_id, user_id="bob",
            ).first()
            self.assertIsNotNone(notification)
            event = self.db.query(ChangeLog).filter_by(
                resource_type="inbox", resource_id=str(notification.id),
            ).order_by(ChangeLog.id).first()
            self.assertIsNotNone(event)
            recipient = self.client("bob").get(f"/api/watch?since={event.id - 1}&max_polls=0")
            other = self.client("alice").get(f"/api/watch?since={event.id - 1}&max_polls=0")
            self.assertIn("event: inbox:updated", recipient.text)
            self.assertNotIn("event: inbox:updated", other.text)
            read = self.client("bob").post(f"/api/inbox/{notification.id}/read")
            self.assertEqual(read.status_code, 200, read.text)
            self.assertEqual(self.db.query(ChangeLog).filter_by(
                resource_type="inbox", resource_id=str(notification.id),
            ).count(), 2)

    def test_delete_hint_reaches_only_previous_readers_still_in_workspace(self):
        from models.declarative import ChangeLog
        from models.workspace import WorkspaceMember
        from routes import watch_api

        with patch.object(watch_api, "SessionLocal", self.Session):
            client = self.client("bob")
            created = client.post("/api/tasks", json={"title": "private delete sync"})
            self.assertEqual(created.status_code, 200, created.text)
            task_id = created.json()["task"]["id"]
            deleted = client.delete(f"/api/tasks/{task_id}")
            self.assertEqual(deleted.status_code, 204, deleted.text)
            event = self.db.query(ChangeLog).filter_by(
                resource_type="task", resource_id=str(task_id), action="delete",
            ).one()
            readers = event.to_event()["payload"]["_acl"]["reader_ids"]
            self.assertIn("bob", readers)
            self.assertNotIn("alice", readers)
            owner = client.get(f"/api/watch?since={event.id - 1}&max_polls=0")
            other = self.client("alice").get(f"/api/watch?since={event.id - 1}&max_polls=0")
            self.assertIn("event: task:updated", owner.text)
            self.assertNotIn("_acl", owner.text)
            self.assertNotIn("event: task:updated", other.text)
            self.db.query(WorkspaceMember).filter_by(
                workspace_id=1, user_id="bob",
            ).delete()
            self.db.commit()
            revoked = client.get(f"/api/watch?since={event.id - 1}&max_polls=0")
            self.assertNotIn("event: task:updated", revoked.text)

    def test_task_hint_is_visible_only_to_current_task_readers(self):
        from routes import watch_api
        task = WorkItem(title="private sync task", creator_id="bob", workspace_id=1)
        self.db.add(task)
        self.db.flush()
        event = d.append_change(self.db, "task", str(task.id), "bob", "create",
                                payload={"id": task.id})
        self.db.commit()

        with patch.object(watch_api, "SessionLocal", self.Session):
            owner = self.client("bob").get(f"/api/watch?since={event.id - 1}&max_polls=0")
            other = self.client("alice").get(f"/api/watch?since={event.id - 1}&max_polls=0")
        self.assertIn("event: task:updated", owner.text)
        self.assertNotIn("event: task:updated", other.text)

    def test_run_hint_uses_the_linked_task_acl(self):
        from routes import watch_api
        task = WorkItem(title="private run task", creator_id="bob", workspace_id=1)
        self.db.add(task)
        self.db.flush()
        run = WorkItemRun(work_item_id=task.id, run_id="watch-private-run", status="queued")
        self.db.add(run)
        self.db.flush()
        event = d.append_change(self.db, "run", str(run.id), "bob", "create",
                                payload={"id": run.id})
        self.db.commit()

        with patch.object(watch_api, "SessionLocal", self.Session):
            owner = self.client("bob").get(f"/api/watch?since={event.id - 1}&max_polls=0")
            other = self.client("alice").get(f"/api/watch?since={event.id - 1}&max_polls=0")
        self.assertIn("event: run:updated", owner.text)
        self.assertNotIn("event: run:updated", other.text)


class TestProjectWatchIsolation(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member"), ("carol", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        from routes import watch_api
        self._watch_session_patch = patch.object(watch_api, "SessionLocal", self.Session)
        self._watch_session_patch.start()
        from models.project import Project, ProjectMember

        private = Project(owner_id="alice", workspace_id=1, name="alice private",
                          visibility="private")
        public = Project(owner_id="alice", workspace_id=1, name="alice public",
                         visibility="public")
        bob_private = Project(owner_id="bob", workspace_id=1, name="bob private",
                              visibility="private")
        self.db.add_all([private, public, bob_private])
        self.db.flush()
        self.db.add(ProjectMember(project_id=private.id, user_id="bob", added_by="alice"))
        self.project_ids = {"private": private.id, "public": public.id, "bob_private": bob_private.id}
        for project in (private, public, bob_private):
            d.append_change(self.db, "project", str(project.id), project.owner_id, "update",
                            payload={"project_id": project.id})
        self.db.commit()

    def tearDown(self):
        self._watch_session_patch.stop()
        AuthHarness.tearDown(self)

    def test_visible_changes_follow_project_workspace_visibility_and_membership(self):
        alice_events, _ = d.list_visible_changes(
            self.db, {"id": "alice", "role": "member"}, since=0,
        )
        bob_events, _ = d.list_visible_changes(
            self.db, {"id": "bob", "role": "member"}, since=0,
        )
        carol_events, _ = d.list_visible_changes(
            self.db, {"id": "carol", "role": "member"}, since=0,
        )
        admin_events, _ = d.list_visible_changes(
            self.db, {"id": "root", "role": "admin"}, since=0,
        )
        visible_ids = lambda events: {int(event["resource_id"]) for event in events}
        self.assertEqual({self.project_ids["private"], self.project_ids["public"]},
                         visible_ids(alice_events))
        self.assertEqual(set(self.project_ids.values()), visible_ids(bob_events))
        self.assertEqual({self.project_ids["public"]}, visible_ids(carol_events))
        self.assertEqual(set(self.project_ids.values()), visible_ids(admin_events))

    def test_watch_emits_project_updated_with_only_project_id_for_readers(self):
        from models.declarative import ChangeLog

        event = self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(self.project_ids["private"]),
        ).one()
        owner_response = self.client("alice").get(f"/api/watch?since={event.id - 1}&max_polls=0")
        self.assertEqual(200, owner_response.status_code, owner_response.text)
        self.assertIn("event: project:updated", owner_response.text)
        self.assertIn(f'"project_id": {self.project_ids["private"]}', owner_response.text)
        self.assertNotIn("alice private", owner_response.text)

        member_response = self.client("bob").get(f"/api/watch?since={event.id - 1}&max_polls=0")
        self.assertEqual(200, member_response.status_code, member_response.text)
        self.assertIn("event: project:updated", member_response.text)

        public_viewer = self.client("carol").get(f"/api/watch?since={event.id - 1}&max_polls=0")
        self.assertEqual(200, public_viewer.status_code, public_viewer.text)
        self.assertIn("event: project:updated", public_viewer.text)
        self.assertNotIn(f'"project_id": {self.project_ids["private"]}', public_viewer.text)

        public_event = self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(self.project_ids["public"]),
        ).one()
        public_viewer = self.client("carol").get(
            f"/api/watch?since={public_event.id - 1}&max_polls=0",
        )
        self.assertEqual(200, public_viewer.status_code, public_viewer.text)
        self.assertIn("event: project:updated", public_viewer.text)
        self.assertIn(f'"project_id": {self.project_ids["public"]}', public_viewer.text)

    def test_project_delete_event_uses_delete_time_acl_and_current_workspace_membership(self):
        from models.declarative import ChangeLog
        from models.project import Project
        from models.workspace import WorkspaceMember

        private_id = self.project_ids["private"]
        deleted = self.client("alice").delete(f"/api/projects/{private_id}")
        self.assertEqual(200, deleted.status_code, deleted.text)
        private_delete = self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(private_id), action="delete",
        ).one()
        self.assertEqual({
            "project_id": private_id,
            "_acl": {"workspace_id": 1, "reader_ids": ["alice", "bob"]},
        }, private_delete.to_event()["payload"])
        self.assertIsNone(self.db.query(Project).filter_by(id=private_id).first())

        private_owner = self.client("alice").get(
            f"/api/watch?since={private_delete.id - 1}&max_polls=0",
        )
        private_member = self.client("bob").get(
            f"/api/watch?since={private_delete.id - 1}&max_polls=0",
        )
        workspace_admin = self.client("root").get(
            f"/api/watch?since={private_delete.id - 1}&max_polls=0",
        )
        private_nonmember = self.client("carol").get(
            f"/api/watch?since={private_delete.id - 1}&max_polls=0",
        )
        for response in (private_owner, private_member, workspace_admin):
            self.assertEqual(200, response.status_code, response.text)
            self.assertIn("event: project:deleted", response.text)
            self.assertIn(f"id: {private_delete.id}", response.text)
            self.assertIn(f'data: {{"project_id": {private_id}}}', response.text)
            self.assertNotIn("_acl", response.text)
            self.assertNotIn("reader_ids", response.text)
        self.assertNotIn("project:deleted", private_nonmember.text)
        self.assertNotIn(str(private_id), private_nonmember.text)

        # Project membership is frozen at deletion, but loss of workspace access
        # must still revoke an unconsumed delete event.
        self.db.query(WorkspaceMember).filter_by(workspace_id=1, user_id="bob").delete()
        self.db.commit()
        self.assertFalse(d.can_view_change(
            self.db, private_delete.to_event(), {"id": "bob", "role": "member"},
        ))
        bob_events, _ = d.list_visible_changes(
            self.db, {"id": "bob", "role": "member"}, since=private_delete.id - 1,
        )
        self.assertNotIn(private_id, [event["payload"].get("project_id") for event in bob_events])

        public_id = self.project_ids["public"]
        public_deleted = self.client("alice").delete(f"/api/projects/{public_id}")
        self.assertEqual(200, public_deleted.status_code, public_deleted.text)
        public_delete = self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(public_id), action="delete",
        ).one()
        public_reader = self.client("carol").get(
            f"/api/watch?since={public_delete.id - 1}&max_polls=0",
        )
        self.assertIn("event: project:deleted", public_reader.text)
        self.assertIn(f'data: {{"project_id": {public_id}}}', public_reader.text)


