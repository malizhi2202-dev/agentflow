"""Workspace membership is an outer access boundary for task APIs."""
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from models.workspace import Workspace, WorkspaceMember
from models.collab import WorkItemComment, WorkItemRun
from models.execution_event import ExecutionEvent
from models.project import Project, ProjectMember
from models.teams import Team, TeamMember
from models.user import AppUser
from services.collab_service import create_item
from tests._auth_harness import AuthHarness


class WorkspaceTaskScopeTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def test_task_list_and_detail_are_limited_to_selected_workspace_membership(self):
        default_task = create_item(self.db, creator="alice", title="默认空间任务")
        other_workspace = Workspace(name="研发", slug="engineering", description="",
                                    issue_prefix="ENG", issue_counter=0, created_by="root")
        self.db.add(other_workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=other_workspace.id, user_id="root", role="owner"))
        self.db.commit()
        other_task = create_item(self.db, creator="root", title="研发空间任务",
                                 workspace_id=other_workspace.id)
        admin = self.client("root")

        default_list = admin.get("/api/tasks").json()["tasks"]
        self.assertEqual({row["id"] for row in default_list}, {default_task.id})
        selected_list = admin.get("/api/tasks", headers={
            "X-Workspace-ID": str(other_workspace.id),
        }).json()["tasks"]
        self.assertEqual({row["id"] for row in selected_list}, {other_task.id})
        hidden = admin.get(f"/api/tasks/{default_task.id}", headers={
            "X-Workspace-ID": str(other_workspace.id),
        })
        self.assertEqual(hidden.status_code, 404)

    def test_non_member_cannot_select_another_workspace_even_when_resource_is_public(self):
        workspace = Workspace(name="私有空间", slug="private-space", description="",
                              issue_prefix="PRV", issue_counter=0, created_by="root")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="root", role="owner"))
        self.db.commit()
        response = self.client("alice").get("/api/tasks", headers={
            "X-Workspace-ID": str(workspace.id),
        })
        self.assertEqual(response.status_code, 404)

    def test_task_query_rechecks_workspace_membership_after_rows_are_read(self):
        from routes import tasks_api

        task = create_item(self.db, creator="alice", title="撤权中的私有任务")
        workspace_id = task.workspace_id
        alice = self.client("alice")
        original = tasks_api._revalidate_task_query_scopes
        for endpoint in ("/api/tasks", "/api/tasks/groups?group_by=status", "/api/tasks/facets"):
            with self.subTest(endpoint=endpoint):
                if not self.db.query(WorkspaceMember).filter_by(
                        workspace_id=workspace_id, user_id="alice").first():
                    self.db.add(WorkspaceMember(workspace_id=workspace_id, user_id="alice", role="member"))
                    self.db.commit()
                revoked = []

                def revoke_before_response(db, user, **kwargs):
                    with self.Session.begin() as other:
                        other.query(WorkspaceMember).filter_by(
                            workspace_id=workspace_id, user_id="alice").delete()
                    revoked.append(True)
                    return original(db, user, **kwargs)

                with patch.object(tasks_api, "_revalidate_task_query_scopes", revoke_before_response):
                    response = alice.get(endpoint)
                self.assertEqual(revoked, [True])
                self.assertEqual(response.status_code, 404, response.text[:500])

    def test_task_list_rechecks_account_disabled_during_read(self):
        import auth
        from routes import tasks_api
        from services import user_store

        user_store.replace_all(auth.load_users()["users"], db=self.db)
        task = create_item(self.db, creator="bob", title="账号停用前读取的私有任务")
        bob = self.client("bob")
        original = tasks_api._revalidate_task_query_scopes
        disabled = []

        def disable_before_response(db, user, **kwargs):
            with self.Session.begin() as other:
                other.query(AppUser).filter_by(id="bob").update({AppUser.active: False})
            disabled.append(True)
            return original(db, user, **kwargs)

        with patch.object(tasks_api, "_revalidate_task_query_scopes", disable_before_response):
            response = bob.get("/api/tasks")
        self.assertEqual(disabled, [True])
        self.assertEqual(response.status_code, 401, response.text[:500])

    def test_task_detail_rechecks_account_disabled_during_read(self):
        import auth
        from routes import tasks_api
        from services import user_store

        user_store.replace_all(auth.load_users()["users"], db=self.db)
        task = create_item(self.db, creator="bob", title="详情读取中账号停用")
        bob = self.client("bob")
        original = tasks_api._task_metadata
        disabled = []

        def disable_after_metadata(db, user, item):
            result = original(db, user, item)
            with self.Session.begin() as other:
                other.query(AppUser).filter_by(id="bob").update({AppUser.active: False})
            disabled.append(True)
            return result

        with patch.object(tasks_api, "_task_metadata", disable_after_metadata):
            response = bob.get(f"/api/tasks/{task.id}")
        self.assertEqual(disabled, [True])
        self.assertEqual(response.status_code, 401, response.text[:500])

    def test_task_detail_rejects_revoked_cookie_session_during_read(self):
        from routes import tasks_api
        from models.session import SessionToken
        from services import session_service

        task = create_item(self.db, creator="bob", title="会话撤销中的任务")
        bob = self.client("bob")
        session_id = self.db.query(SessionToken.id).filter_by(user_id="bob").order_by(
            SessionToken.id.desc()).scalar()
        original = tasks_api._visible
        revoked = []

        def revoke_after_visible(db, user, task_id):
            item = original(db, user, task_id)
            revoked.append(session_service.revoke_session(session_id=session_id))
            return item

        with patch.object(tasks_api, "_visible", revoke_after_visible):
            response = bob.get(f"/api/tasks/{task.id}")
        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 401, response.text[:500])
        self.assertNotIn("会话撤销中的任务", response.text)

    def test_task_detail_rejects_revoked_pat_during_read(self):
        from fastapi.testclient import TestClient
        from main import app
        from routes import tasks_api
        from models.session import PatToken
        from services import session_service, user_store
        import auth

        user_store.replace_all(auth.load_users()["users"], db=self.db)
        task = create_item(self.db, creator="bob", title="PAT 撤销中的任务")
        issued = session_service.create_pat("bob", "任务详情撤销回归", [])
        pat_id = self.db.query(PatToken.id).filter_by(user_id="bob").order_by(
            PatToken.id.desc()).scalar()
        original = tasks_api._visible
        revoked = []

        def revoke_after_visible(db, user, task_id):
            item = original(db, user, task_id)
            revoked.append(session_service.revoke_pat("bob", pat_id))
            return item

        client = TestClient(app, client=("127.0.0.1", 50000))
        with patch.object(tasks_api, "_visible", revoke_after_visible):
            response = client.get(f"/api/tasks/{task.id}", headers={
                "Authorization": f"Bearer {issued['token']}",
            })
        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 401, response.text[:500])
        self.assertNotIn("PAT 撤销中的任务", response.text)

    def test_task_list_rejects_revoked_cookie_session_during_read(self):
        from routes import tasks_api
        from models.session import SessionToken
        from services import session_service

        create_item(self.db, creator="bob", title="列表会话撤销任务")
        bob = self.client("bob")
        session_id = self.db.query(SessionToken.id).filter_by(user_id="bob").order_by(
            SessionToken.id.desc()).scalar()
        original = tasks_api._task_dicts_with_labels
        revoked = []

        def revoke_after_rows(db, rows, user):
            result = original(db, rows, user)
            revoked.append(session_service.revoke_session(session_id=session_id))
            return result

        with patch.object(tasks_api, "_task_dicts_with_labels", revoke_after_rows):
            response = bob.get("/api/tasks")
        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 401, response.text[:500])
        self.assertNotIn("列表会话撤销任务", response.text)

    def test_task_list_rejects_revoked_pat_during_read(self):
        from fastapi.testclient import TestClient
        from main import app
        from routes import tasks_api
        from models.session import PatToken
        from services import session_service, user_store
        import auth

        user_store.replace_all(auth.load_users()["users"], db=self.db)
        create_item(self.db, creator="bob", title="列表 PAT 撤销任务")
        issued = session_service.create_pat("bob", "任务列表撤销回归", [])
        pat_id = self.db.query(PatToken.id).filter_by(user_id="bob").order_by(
            PatToken.id.desc()).scalar()
        original = tasks_api._task_dicts_with_labels
        revoked = []

        def revoke_after_rows(db, rows, user):
            result = original(db, rows, user)
            revoked.append(session_service.revoke_pat("bob", pat_id))
            return result

        client = TestClient(app, client=("127.0.0.1", 50000))
        with patch.object(tasks_api, "_task_dicts_with_labels", revoke_after_rows):
            response = client.get("/api/tasks", headers={
                "Authorization": f"Bearer {issued['token']}",
            })
        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 401, response.text[:500])
        self.assertNotIn("列表 PAT 撤销任务", response.text)

    def test_task_group_facet_and_children_reads_reject_revoked_credentials(self):
        import auth
        from fastapi.testclient import TestClient
        from main import app
        from routes import tasks_api
        from services import session_service, user_store

        user_store.replace_all(auth.load_users()["users"], db=self.db)
        parent = create_item(self.db, creator="bob", title="列表撤权父任务")
        create_item(self.db, creator="bob", title="列表撤权子任务", parent_id=parent.id)
        endpoints = (
            "/api/tasks/groups?group_by=status",
            "/api/tasks/facets",
            f"/api/tasks/{parent.id}/children",
        )
        original = tasks_api._revalidate_task_query_scopes
        for endpoint in endpoints:
            for source in ("session", "pat"):
                with self.subTest(endpoint=endpoint, source=source):
                    revoked = []
                    if source == "session":
                        client = self.client("bob")
                        headers = None
                    else:
                        issued = session_service.create_pat("bob", "任务查询撤销回归", [])
                        client = TestClient(app, client=("127.0.0.1", 50000))
                        headers = {"Authorization": f"Bearer {issued['token']}"}

                    def revoke_before_scope_recheck(db, user, *args, **kwargs):
                        request = kwargs.get("request")
                        credential = getattr(request.state, "session", None) or {}
                        if request.state.auth_source == "session":
                            revoked.append(session_service.revoke_session(
                                session_id=credential.get("id"),
                            ))
                        else:
                            revoked.append(session_service.revoke_pat(
                                "bob", credential.get("id"),
                            ))
                        return original(db, user, *args, **kwargs)

                    with patch.object(tasks_api, "_revalidate_task_query_scopes",
                                      revoke_before_scope_recheck):
                        response = client.get(endpoint, headers=headers)
                    self.assertEqual(revoked, [True])
                    self.assertEqual(response.status_code, 401, response.text[:500])
                    self.assertNotIn("列表撤权", response.text)

    def test_task_comment_rejects_revoked_cookie_or_pat_before_persisting(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItemComment
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import session_service

        original_resolve = tasks_api._resolve_comment_agent_triggers
        for credential_kind in ("cookie", "pat"):
            with self.subTest(credential_kind=credential_kind):
                task = create_item(
                    self.db, creator="bob", title=f"评论提交撤销-{credential_kind}",
                )
                if credential_kind == "cookie":
                    client = self.client("bob")
                    credential_id = self.db.query(SessionToken.id).filter_by(
                        user_id="bob",
                    ).order_by(SessionToken.id.desc()).scalar()
                else:
                    issued = session_service.create_pat("bob", "评论撤销回归", [])
                    client = TestClient(app, client=("127.0.0.1", 50000))
                    credential_id = self.db.query(PatToken.id).filter_by(
                        user_id="bob",
                    ).order_by(PatToken.id.desc()).scalar()

                revoked = []

                def resolve_then_revoke(db, user, item, agent_mentions, parent_comment, body):
                    targets = original_resolve(
                        db, user, item, agent_mentions, parent_comment, body,
                    )
                    if credential_kind == "cookie":
                        revoked.append(session_service.revoke_session(session_id=credential_id))
                    else:
                        revoked.append(session_service.revoke_pat("bob", credential_id))
                    return targets

                headers = ({"Authorization": f"Bearer {issued['token']}"}
                           if credential_kind == "pat" else None)
                with patch.object(tasks_api, "_resolve_comment_agent_triggers", resolve_then_revoke):
                    response = client.post(
                        f"/api/tasks/{task.id}/comment",
                        json={"body": f"must not persist {credential_kind}"},
                        headers=headers,
                    )

                self.assertEqual(revoked, [True])
                self.assertEqual(response.status_code, 401, response.text[:500])
                persisted = self.db.query(WorkItemComment.id).filter_by(
                    work_item_id=task.id,
                    body=f"must not persist {credential_kind}",
                ).first()
                self.assertIsNone(persisted)

    def test_comment_and_reaction_writes_reject_credentials_revoked_mid_request(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItemComment, WorkItemCommentReaction, WorkItemReaction
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import session_service

        cases = (
            ("edit-comment", "put", "comment", {"body": "edited", "expected_revision": 1}),
            ("delete-comment", "delete", "comment", None),
            ("add-task-reaction", "post", "task-reaction", {"emoji": "👍"}),
            ("remove-task-reaction", "delete", "task-reaction", {"emoji": "👍"}),
            ("add-comment-reaction", "post", "comment-reaction", {"emoji": "👍"}),
            ("remove-comment-reaction", "delete", "comment-reaction", {"emoji": "👍"}),
        )
        original_visible = tasks_api._visible
        for case_name, method, kind, payload in cases:
            for credential_kind in ("cookie", "pat"):
                with self.subTest(case=case_name, credential=credential_kind):
                    task = create_item(self.db, creator="bob", title=f"{case_name}-{credential_kind}")
                    comment = WorkItemComment(
                        work_item_id=task.id, author_kind="member", author_id="bob", body="original",
                    )
                    self.db.add(comment)
                    self.db.commit()
                    client = self.client("bob")
                    if kind == "task-reaction" and method == "delete":
                        self.assertEqual(
                            client.post(f"/api/tasks/{task.id}/reactions", json=payload).status_code,
                            201,
                        )
                    if kind == "comment-reaction" and method == "delete":
                        self.assertEqual(client.post(
                            f"/api/tasks/{task.id}/comments/{comment.id}/reactions", json=payload,
                        ).status_code, 201)

                    if credential_kind == "cookie":
                        credential_id = self.db.query(SessionToken.id).filter_by(
                            user_id="bob",
                        ).order_by(SessionToken.id.desc()).first()[0]
                        headers = None
                    else:
                        issued = session_service.create_pat("bob", "评论回应撤销回归", [])
                        client = TestClient(app, client=("127.0.0.1", 50000))
                        credential_id = self.db.query(PatToken.id).filter_by(
                            user_id="bob",
                        ).order_by(PatToken.id.desc()).first()[0]
                        headers = {"Authorization": f"Bearer {issued['token']}"}

                    revoked = []

                    def revoke_after_entry(db, user, task_id):
                        item = original_visible(db, user, task_id)
                        if credential_kind == "cookie":
                            revoked.append(session_service.revoke_session(session_id=credential_id))
                        else:
                            revoked.append(session_service.revoke_pat("bob", credential_id))
                        return item

                    with patch.object(tasks_api, "_visible", revoke_after_entry):
                        if kind == "comment":
                            url = f"/api/tasks/{task.id}/comments/{comment.id}"
                            body = {"body": "edited", "expected_revision": 1} if method == "put" else None
                        elif kind == "task-reaction":
                            url = f"/api/tasks/{task.id}/reactions"
                            body = payload
                        else:
                            url = f"/api/tasks/{task.id}/comments/{comment.id}/reactions"
                            body = payload
                        if method == "delete" and body is not None:
                            response = client.request("DELETE", url, json=body, headers=headers)
                        elif method == "delete":
                            response = client.delete(url, headers=headers)
                        else:
                            response = client.request(method.upper(), url, json=body, headers=headers)

                    self.assertEqual(revoked, [True])
                    self.assertEqual(response.status_code, 401, response.text[:500])
                    self.db.expire_all()
                    current_comment = self.db.get(WorkItemComment, comment.id)
                    if case_name == "edit-comment":
                        self.assertEqual(current_comment.body, "original")
                        self.assertEqual(current_comment.revision, 1)
                    elif case_name == "delete-comment":
                        self.assertIsNone(current_comment.deleted_at)
                    elif kind == "task-reaction":
                        count = self.db.query(WorkItemReaction).filter_by(work_item_id=task.id).count()
                        self.assertEqual(count, 1 if method == "delete" else 0)
                    elif kind == "comment-reaction":
                        count = self.db.query(WorkItemCommentReaction).filter_by(comment_id=comment.id).count()
                        self.assertEqual(count, 1 if method == "delete" else 0)

    def test_task_write_holds_final_credential_lock_until_commit(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItemReaction
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import session_service

        original_finalize = tasks_api._finalize_task_read
        for credential_kind in ("cookie", "pat"):
            with self.subTest(credential=credential_kind):
                task = create_item(self.db, creator="bob", title=f"撤权提交顺序-{credential_kind}")
                if credential_kind == "cookie":
                    client = self.client("bob")
                    credential_id = self.db.query(SessionToken.id).filter_by(
                        user_id="bob",
                    ).order_by(SessionToken.id.desc()).first()[0]
                else:
                    issued = session_service.create_pat("bob", "撤权提交顺序", [])
                    client = TestClient(app, client=("127.0.0.1", 50000))
                    credential_id = self.db.query(PatToken.id).filter_by(
                        user_id="bob",
                    ).order_by(PatToken.id.desc()).first()[0]
                headers = ({"Authorization": f"Bearer {issued['token']}"}
                           if credential_kind == "pat" else None)
                revoke_started = threading.Event()
                revoke_finished = threading.Event()

                def revoke_credential():
                    revoke_started.set()
                    try:
                        if credential_kind == "cookie":
                            return session_service.revoke_session(session_id=credential_id)
                        return session_service.revoke_pat("bob", credential_id)
                    finally:
                        revoke_finished.set()

                def finalize_then_start_revoke(db, user, task_id, request=None):
                    result = original_finalize(db, user, task_id, request)
                    revoke_future = pool.submit(revoke_credential)
                    self.assertTrue(revoke_started.wait(2))
                    # The revocation UPDATE must wait while this response owns
                    # the final credential row lock, then commit after the write.
                    self.assertFalse(revoke_finished.wait(0.2))
                    futures.append(revoke_future)
                    return result

                futures = []
                with ThreadPoolExecutor(max_workers=1) as pool:
                    with patch.object(tasks_api, "_finalize_task_read", finalize_then_start_revoke):
                        response = client.post(
                            f"/api/tasks/{task.id}/reactions", json={"emoji": "🔒"}, headers=headers,
                        )
                    self.assertEqual(response.status_code, 201, response.text[:500])
                    self.assertTrue(revoke_finished.wait(3))
                    self.assertEqual(futures[0].result(timeout=1), True)

                self.db.expire_all()
                self.assertEqual(
                    self.db.query(WorkItemReaction).filter_by(work_item_id=task.id, emoji="🔒").count(),
                    1,
                )

    def test_core_task_mutations_reject_credentials_revoked_after_manager_check(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItem
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import session_service

        cases = (
            ("edit", "put", lambda task: f"/api/tasks/{task.id}", {"title": "changed"}),
            ("delete", "delete", lambda task: f"/api/tasks/{task.id}", None),
            ("status", "post", lambda task: f"/api/tasks/{task.id}/status", {"status": "in_progress"}),
            ("assign", "post", lambda task: f"/api/tasks/{task.id}/assign",
             {"assignee_kind": "member", "assignee_id": "alice"}),
            ("triage", "post", lambda task: f"/api/tasks/{task.id}/triage", {"triage_state": "triaged"}),
            ("move", "post", lambda task: f"/api/tasks/{task.id}/move",
             {"status": "in_progress", "before_id": None, "after_id": None, "expected_revision": 1}),
        )
        original_manager_check = tasks_api._require_task_manager
        for case_name, method, url_for_task, payload in cases:
            for credential_kind in ("cookie", "pat"):
                with self.subTest(mutation=case_name, credential=credential_kind):
                    task = create_item(self.db, creator="bob", title=f"核心写撤权-{case_name}-{credential_kind}")
                    if credential_kind == "cookie":
                        client = self.client("bob")
                        credential_id = self.db.query(SessionToken.id).filter_by(
                            user_id="bob",
                        ).order_by(SessionToken.id.desc()).first()[0]
                        headers = None
                    else:
                        issued = session_service.create_pat("bob", "核心写撤权回归", [])
                        client = TestClient(app, client=("127.0.0.1", 50000))
                        credential_id = self.db.query(PatToken.id).filter_by(
                            user_id="bob",
                        ).order_by(PatToken.id.desc()).first()[0]
                        headers = {"Authorization": f"Bearer {issued['token']}"}

                    before = {
                        "title": task.title,
                        "status": task.status,
                        "assignee_kind": task.assignee_kind,
                        "assignee_id": task.assignee_id,
                        "triage_state": task.triage_state,
                    }

                    revoked = []

                    def manager_check_then_revoke(db, user, item):
                        result = original_manager_check(db, user, item)
                        if not revoked:
                            if credential_kind == "cookie":
                                revoked.append(session_service.revoke_session(session_id=credential_id))
                            else:
                                revoked.append(session_service.revoke_pat("bob", credential_id))
                        return result

                    with patch.object(tasks_api, "_require_task_manager", manager_check_then_revoke):
                        response = client.request(
                            method.upper(), url_for_task(task), json=payload, headers=headers,
                        )

                    self.assertEqual(revoked, [True])
                    self.assertEqual(response.status_code, 401, response.text[:500])
                    self.db.expire_all()
                    current = self.db.query(WorkItem).filter_by(id=task.id).one_or_none()
                    self.assertIsNotNone(current)
                    self.assertEqual(current.title, before["title"])
                    self.assertEqual(current.status, before["status"])
                    self.assertEqual(current.assignee_kind, before["assignee_kind"])
                    self.assertEqual(current.assignee_id, before["assignee_id"])
                    self.assertEqual(current.triage_state, before["triage_state"])

    def test_batch_task_mutations_reject_credentials_revoked_after_manager_check(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItem
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import session_service

        cases = (
            ("batch_update", "/api/tasks/batch",
             lambda task: {"ids": [task.id], "updates": {"priority": 2}}, "post"),
            ("batch_delete", "/api/tasks/batch-delete",
             lambda task: {"ids": [task.id]}, "post"),
        )
        original_manager_check = tasks_api._require_task_manager
        for case_name, path, payload_for_task, method in cases:
            for credential_kind in ("cookie", "pat"):
                with self.subTest(mutation=case_name, credential=credential_kind):
                    task = create_item(self.db, creator="bob", title=f"批量撤权-{case_name}-{credential_kind}")
                    before_title = task.title
                    before_priority = task.priority
                    if credential_kind == "cookie":
                        client = self.client("bob")
                        credential_id = self.db.query(SessionToken.id).filter_by(
                            user_id="bob",
                        ).order_by(SessionToken.id.desc()).first()[0]
                        headers = None
                    else:
                        issued = session_service.create_pat("bob", "批量撤权回归", [])
                        client = TestClient(app, client=("127.0.0.1", 50000))
                        credential_id = self.db.query(PatToken.id).filter_by(
                            user_id="bob",
                        ).order_by(PatToken.id.desc()).first()[0]
                        headers = {"Authorization": f"Bearer {issued['token']}"}

                    revoked = []

                    def manager_check_then_revoke(db, user, item):
                        result = original_manager_check(db, user, item)
                        if not revoked:
                            if credential_kind == "cookie":
                                revoked.append(session_service.revoke_session(session_id=credential_id))
                            else:
                                revoked.append(session_service.revoke_pat("bob", credential_id))
                        return result

                    with patch.object(tasks_api, "_require_task_manager", manager_check_then_revoke):
                        response = client.request(
                            method.upper(), path, json=payload_for_task(task), headers=headers,
                        )

                    self.assertEqual(revoked, [True])
                    self.assertEqual(response.status_code, 401, response.text[:500])
                    self.db.expire_all()
                    current = self.db.query(WorkItem).filter_by(id=task.id).one_or_none()
                    self.assertIsNotNone(current)
                    self.assertEqual(current.title, before_title)
                    self.assertEqual(current.priority, before_priority)

    def test_stop_run_rejects_credentials_revoked_after_manager_check(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItemRun
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import session_service

        original_manager_check = tasks_api._require_task_manager
        for credential_kind in ("cookie", "pat"):
            with self.subTest(credential=credential_kind):
                task = create_item(self.db, creator="bob", title=f"停止撤权-{credential_kind}")
                run = WorkItemRun(
                    work_item_id=task.id, run_id=f"stop-revocation-{credential_kind}",
                    status="queued", summary="queued before revoke",
                )
                self.db.add(run)
                self.db.commit()
                if credential_kind == "cookie":
                    client = self.client("bob")
                    credential_id = self.db.query(SessionToken.id).filter_by(
                        user_id="bob",
                    ).order_by(SessionToken.id.desc()).first()[0]
                    headers = None
                else:
                    issued = session_service.create_pat("bob", "停止撤权回归", [])
                    client = TestClient(app, client=("127.0.0.1", 50000))
                    credential_id = self.db.query(PatToken.id).filter_by(
                        user_id="bob",
                    ).order_by(PatToken.id.desc()).first()[0]
                    headers = {"Authorization": f"Bearer {issued['token']}"}

                revoked = []

                def manager_check_then_revoke(db, user, item):
                    result = original_manager_check(db, user, item)
                    if not revoked:
                        if credential_kind == "cookie":
                            revoked.append(session_service.revoke_session(session_id=credential_id))
                        else:
                            revoked.append(session_service.revoke_pat("bob", credential_id))
                    return result

                with patch.object(tasks_api, "_require_task_manager", manager_check_then_revoke):
                    response = client.post(
                        f"/api/tasks/{task.id}/runs/{run.id}/stop", headers=headers,
                    )

                self.assertEqual(revoked, [True])
                self.assertEqual(response.status_code, 401, response.text[:500])
                self.db.expire_all()
                self.assertEqual(self.db.query(WorkItemRun.status).filter_by(id=run.id).scalar(), "queued")

    def test_retry_run_rejects_credentials_revoked_after_manager_check(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.agent import Agent
        from models.collab import WorkItemRun
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import session_service

        original_manager_check = tasks_api._require_task_manager
        for credential_kind in ("cookie", "pat"):
            with self.subTest(credential=credential_kind):
                agent = Agent(owner_id="bob", name=f"重试撤权Agent-{credential_kind}",
                              model_provider="openai", model_name="test",
                              api_key_encrypted="x", status="standby")
                self.db.add(agent)
                self.db.flush()
                task = create_item(self.db, creator="bob", title=f"重试撤权-{credential_kind}")
                task.status = "todo"
                task.triage_state = "triaged"
                run = WorkItemRun(
                    work_item_id=task.id, run_id=f"retry-revocation-{credential_kind}",
                    agent_id=agent.id, status="failed", summary="failed before retry",
                )
                self.db.add(run)
                self.db.commit()
                if credential_kind == "cookie":
                    client = self.client("bob")
                    credential_id = self.db.query(SessionToken.id).filter_by(
                        user_id="bob",
                    ).order_by(SessionToken.id.desc()).first()[0]
                    headers = None
                else:
                    issued = session_service.create_pat("bob", "重试撤权回归", [])
                    client = TestClient(app, client=("127.0.0.1", 50000))
                    credential_id = self.db.query(PatToken.id).filter_by(
                        user_id="bob",
                    ).order_by(PatToken.id.desc()).first()[0]
                    headers = {"Authorization": f"Bearer {issued['token']}"}

                revoked = []

                def manager_check_then_revoke(db, user, item):
                    result = original_manager_check(db, user, item)
                    if not revoked:
                        if credential_kind == "cookie":
                            revoked.append(session_service.revoke_session(session_id=credential_id))
                        else:
                            revoked.append(session_service.revoke_pat("bob", credential_id))
                    return result

                with patch.object(tasks_api, "_require_task_manager", manager_check_then_revoke):
                    response = client.post(
                        f"/api/tasks/{task.id}/runs/{run.id}/retry", headers=headers,
                    )

                self.assertEqual(revoked, [True])
                self.assertEqual(response.status_code, 401, response.text[:500])
                self.db.expire_all()
                self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=task.id).count(), 1)

    def test_task_subscriptions_reject_credentials_revoked_after_visibility(self):
        from fastapi.testclient import TestClient
        from main import app
        from models.collab import WorkItemSubscription
        from models.session import PatToken, SessionToken
        from routes import tasks_api
        from services import collab_service, session_service

        team = Team(slug="task-subscription-revoke", name="订阅撤权团队", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()
        original_visible = tasks_api._visible
        for operation in ("subscribe", "unsubscribe"):
            task = create_item(self.db, creator="alice", title=f"订阅撤权-{operation}", team_id=str(team.id))
            if operation == "unsubscribe":
                collab_service.subscribe(self.db, task, "bob", source="commenter")
            for credential_kind in ("cookie", "pat"):
                with self.subTest(operation=operation, credential=credential_kind):
                    if credential_kind == "cookie":
                        client = self.client("bob")
                        credential_id = self.db.query(SessionToken.id).filter_by(
                            user_id="bob",
                        ).order_by(SessionToken.id.desc()).first()[0]
                        headers = None
                    else:
                        issued = session_service.create_pat("bob", "任务订阅撤权回归", [])
                        client = TestClient(app, client=("127.0.0.1", 50000))
                        credential_id = self.db.query(PatToken.id).filter_by(
                            user_id="bob",
                        ).order_by(PatToken.id.desc()).first()[0]
                        headers = {"Authorization": f"Bearer {issued['token']}"}

                    revoked = []

                    def visible_then_revoke(db, user, task_id):
                        item = original_visible(db, user, task_id)
                        if not revoked:
                            if credential_kind == "cookie":
                                revoked.append(session_service.revoke_session(session_id=credential_id))
                            else:
                                revoked.append(session_service.revoke_pat("bob", credential_id))
                        return item

                    with patch.object(tasks_api, "_visible", visible_then_revoke):
                        response = client.post(
                            f"/api/tasks/{task.id}/{operation}", headers=headers,
                        )

                    self.assertEqual(revoked, [True])
                    self.assertEqual(response.status_code, 401, response.text[:500])
                    self.db.expire_all()
                    subscription = self.db.query(WorkItemSubscription).filter_by(
                        work_item_id=task.id, user_id="bob",
                    ).one_or_none()
                    if operation == "subscribe":
                        self.assertIsNone(subscription)
                    else:
                        self.assertIsNotNone(subscription)
                        self.assertEqual(subscription.unsubscribed, 0)

        normal_task = create_item(
            self.db, creator="alice", title="订阅正常路径", team_id=str(team.id),
        )
        normal_client = self.client("bob")
        subscribed = normal_client.post(f"/api/tasks/{normal_task.id}/subscribe")
        self.assertEqual(subscribed.status_code, 200, subscribed.text[:500])
        subscription = self.db.query(WorkItemSubscription).filter_by(
            work_item_id=normal_task.id, user_id="bob",
        ).one()
        self.assertEqual(subscription.unsubscribed, 0)
        unsubscribed = normal_client.post(f"/api/tasks/{normal_task.id}/unsubscribe")
        self.assertEqual(unsubscribed.status_code, 200, unsubscribed.text[:500])
        self.db.refresh(subscription)
        self.assertEqual(subscription.unsubscribed, 1)

    def test_task_mutation_rechecks_revoked_team_owner_access(self):
        from models.collab import WorkItem
        from routes import tasks_api

        team = Team(slug="task-owner-revocation", name="Owner撤权团队", owner_user_id="bob")
        self.db.add(team)
        self.db.commit()
        task = create_item(
            self.db, creator="alice", title="撤销拥有者后不能编辑", team_id=str(team.id),
        )
        original_manager_check = tasks_api._require_task_manager
        revoked = []

        def manager_check_then_revoke(db, user, item):
            result = original_manager_check(db, user, item)
            if not revoked:
                with self.Session.begin() as other:
                    current_team = other.query(Team).filter_by(id=team.id).one()
                    current_team.owner_user_id = "alice"
                revoked.append(True)
            return result

        with patch.object(tasks_api, "_require_task_manager", manager_check_then_revoke):
            response = self.client("bob").put(
                f"/api/tasks/{task.id}", json={"title": "越权修改"},
            )

        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 404, response.text[:500])
        self.db.expire_all()
        self.assertEqual(self.db.query(WorkItem).filter_by(id=task.id).one().title,
                         "撤销拥有者后不能编辑")

    def test_task_creation_rejects_revoked_workspace_and_project_access(self):
        from models.collab import WorkItem
        from models.project import ProjectMember
        from routes import tasks_api

        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        project = Project(owner_id="root", workspace_id=workspace.id,
                          name="创建任务撤权项目", visibility="private")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="alice", added_by="root"))
        self.db.commit()
        alice = self.client("alice")
        normal_standalone = alice.post("/api/tasks", json={"title": "创建任务正常独立路径"})
        self.assertEqual(normal_standalone.status_code, 200, normal_standalone.text[:500])
        normal_project = alice.post("/api/tasks", json={
            "title": "创建任务正常项目路径", "project_id": project.id,
        })
        self.assertEqual(normal_project.status_code, 200, normal_project.text[:500])
        team = Team(slug="task-create-normal-team", name="正常创建团队任务", owner_user_id="alice")
        self.db.add(team)
        self.db.commit()
        normal_team = alice.post("/api/tasks", json={
            "title": "创建任务正常团队路径", "team_id": str(team.id),
        })
        self.assertEqual(normal_team.status_code, 200, normal_team.text[:500])
        original_validate_status = tasks_api._validate_task_status
        cases = ("project", "workspace")
        for scope in cases:
            with self.subTest(scope=scope):
                title = f"创建任务撤权-{scope}"
                revoked = []

                def validate_then_revoke(db, user, status):
                    result = original_validate_status(db, user, status)
                    if not revoked:
                        with self.Session.begin() as other:
                            if scope == "workspace":
                                other.query(WorkspaceMember).filter_by(
                                    workspace_id=workspace.id, user_id="alice",
                                ).delete()
                            else:
                                other.query(ProjectMember).filter_by(
                                    project_id=project.id, user_id="alice",
                                ).delete()
                        revoked.append(True)
                    return result

                payload = {"title": title}
                if scope == "project":
                    payload["project_id"] = project.id
                with patch.object(tasks_api, "_validate_task_status", validate_then_revoke):
                    response = self.client("alice").post("/api/tasks", json=payload)

                self.assertEqual(revoked, [True])
                self.assertEqual(response.status_code, 404, response.text[:500])
                self.db.expire_all()
                self.assertEqual(self.db.query(WorkItem).filter_by(title=title).count(), 0)

    def test_task_query_final_membership_lock_orders_later_revocation(self):
        from routes.tasks_api import _revalidate_task_query_scopes

        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        _revalidate_task_query_scopes(
            self.db, {"id": "alice", "role": "member", "workspace_id": workspace_id},
        )
        started = threading.Event()
        finished = threading.Event()

        def revoke_member():
            with self.Session.begin() as other:
                started.set()
                other.query(WorkspaceMember).filter_by(
                    workspace_id=workspace_id, user_id="alice").delete()
            finished.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(revoke_member)
            self.assertTrue(started.wait(2))
            self.assertFalse(finished.wait(.2), "revocation must wait for the final response read")
            self.db.commit()
            future.result(timeout=5)
        self.assertFalse(self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="alice").count())

    def test_task_query_final_project_grant_lock_orders_later_revocation(self):
        from routes.tasks_api import _revalidate_task_query_scopes

        project = Project(owner_id="alice", name="项目授权最终读锁")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
        self.db.commit()
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        _revalidate_task_query_scopes(
            self.db, {"id": "bob", "role": "member", "workspace_id": workspace_id},
            access_scope_snapshot={("user", "bob"), ("project", str(project.id))},
        )
        started = threading.Event()
        finished = threading.Event()

        def revoke_member():
            with self.Session.begin() as other:
                started.set()
                other.query(ProjectMember).filter_by(project_id=project.id, user_id="bob").delete()
            finished.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(revoke_member)
            self.assertTrue(started.wait(2))
            self.assertFalse(finished.wait(.2), "project revocation must wait for final response read")
            self.db.commit()
            future.result(timeout=5)

    def test_task_query_final_team_grant_lock_orders_later_revocation(self):
        from routes.tasks_api import _revalidate_task_query_scopes

        team = Team(slug="task-team-final-lock", name="团队授权最终读锁", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        _revalidate_task_query_scopes(
            self.db, {"id": "bob", "role": "member", "workspace_id": workspace_id},
            access_scope_snapshot={("user", "bob"), ("team", str(team.id))},
        )
        started = threading.Event()
        finished = threading.Event()

        def revoke_member():
            with self.Session.begin() as other:
                started.set()
                other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
            finished.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(revoke_member)
            self.assertTrue(started.wait(2))
            self.assertFalse(finished.wait(.2), "team revocation must wait for final response read")
            self.db.commit()
            future.result(timeout=5)

    def test_task_query_final_account_lock_orders_later_disable(self):
        import auth
        from routes.tasks_api import _revalidate_task_query_scopes
        from services import user_store

        user_store.replace_all(auth.load_users()["users"], db=self.db)
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        _revalidate_task_query_scopes(
            self.db, {"id": "bob", "role": "member", "workspace_id": workspace_id},
        )
        started = threading.Event()
        finished = threading.Event()

        def disable_account():
            with self.Session.begin() as other:
                started.set()
                other.query(AppUser).filter_by(id="bob").update({AppUser.active: False})
            finished.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(disable_account)
            self.assertTrue(started.wait(2))
            self.assertFalse(finished.wait(.2), "account disable must wait for final response read")
            self.db.commit()
            future.result(timeout=5)

    def test_task_list_accepts_identity_only_pat_without_admin_bypass(self):
        import auth
        from services import session_service, user_store
        from fastapi.testclient import TestClient
        from main import app

        user_store.replace_all(auth.load_users()["users"], db=self.db)
        own_task = create_item(self.db, creator="root", title="PAT 本人任务")
        create_item(self.db, creator="alice", title="PAT 不可看的其他用户任务")
        token = session_service.create_pat("root", "任务列表权限回归", [])["token"]
        response = TestClient(app, client=("127.0.0.1", 50000)).get(
            "/api/tasks", headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertEqual([row["id"] for row in response.json()["tasks"]], [own_task.id])

    def test_task_detail_rechecks_workspace_membership_after_metadata_read(self):
        from routes import tasks_api

        task = create_item(self.db, creator="alice", title="详情撤权中的私有任务")
        original = tasks_api._task_metadata
        revoked = []

        def revoke_after_metadata(db, user, item):
            result = original(db, user, item)
            with self.Session.begin() as other:
                other.query(WorkspaceMember).filter_by(
                    workspace_id=task.workspace_id, user_id="alice").delete()
            revoked.append(True)
            return result

        with patch.object(tasks_api, "_task_metadata", revoke_after_metadata):
            response = self.client("alice").get(f"/api/tasks/{task.id}")
        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 404, response.text[:500])

    def test_children_reject_revoked_implicit_project_and_team_grants(self):
        from routes import tasks_api

        project = Project(owner_id="alice", name="子任务项目撤权")
        team = Team(slug="child-team-revoke", name="子任务团队撤权", owner_user_id="alice")
        self.db.add_all([project, team])
        self.db.flush()
        self.db.add_all([
            ProjectMember(project_id=project.id, user_id="bob", added_by="alice"),
            TeamMember(team_id=team.id, user_id="bob", role="member"),
        ])
        self.db.commit()
        project_parent = create_item(self.db, creator="bob", title="本人项目父任务")
        project_child = create_item(self.db, creator="alice", title="私有项目子任务",
                                    parent_id=project_parent.id, project_id=project.id)
        team_parent = create_item(self.db, creator="bob", title="本人团队父任务")
        team_child = create_item(self.db, creator="alice", title="私有团队子任务",
                                 parent_id=team_parent.id, team_id=str(team.id))
        bob = self.client("bob")
        original = tasks_api._stage_summary
        for parent, child, kind in (
            (project_parent, project_child, "project"),
            (team_parent, team_child, "team"),
        ):
            with self.subTest(kind=kind):
                endpoint = f"/api/tasks/{parent.id}/children?limit=1&offset=0"
                normal = bob.get(endpoint)
                self.assertEqual(normal.status_code, 200, normal.text[:500])
                self.assertEqual([row["id"] for row in normal.json()["tasks"]], [child.id])

                def revoke_after_summary(db, workspace_id, rows):
                    result = original(db, workspace_id, rows)
                    with self.Session.begin() as other:
                        if kind == "project":
                            other.query(ProjectMember).filter_by(
                                project_id=project.id, user_id="bob").delete()
                        else:
                            other.query(TeamMember).filter_by(
                                team_id=team.id, user_id="bob").delete()
                    return result

                with patch.object(tasks_api, "_stage_summary", revoke_after_summary):
                    revoked = bob.get(endpoint)
                self.assertEqual(revoked.status_code, 404, revoked.text[:500])
                self.assertNotIn(child.title, revoked.text)

    def test_child_tasks_recheck_workspace_membership_after_stage_read(self):
        from routes import tasks_api

        parent = create_item(self.db, creator="alice", title="撤权中的父任务")
        create_item(self.db, creator="alice", title="撤权中的子任务", parent_id=parent.id)
        original = tasks_api._stage_summary
        revoked = []

        def revoke_after_stages(db, workspace_id, rows):
            result = original(db, workspace_id, rows)
            with self.Session.begin() as other:
                other.query(WorkspaceMember).filter_by(
                    workspace_id=parent.workspace_id, user_id="alice").delete()
            revoked.append(True)
            return result

        with patch.object(tasks_api, "_stage_summary", revoke_after_stages):
            response = self.client("alice").get(f"/api/tasks/{parent.id}/children")
        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 404, response.text[:500])

    def test_project_member_revocation_during_detail_read_hides_private_task(self):
        from routes import tasks_api

        project = Project(owner_id="alice", name="私有项目撤权测试")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
        self.db.commit()
        task = create_item(self.db, creator="alice", title="项目成员才能查看的任务",
                           project_id=project.id)
        bob = self.client("bob")
        self.assertEqual(bob.get(f"/api/tasks/{task.id}").status_code, 200)
        original = tasks_api._task_metadata
        revoked = []

        def revoke_after_metadata(db, user, item):
            result = original(db, user, item)
            with self.Session.begin() as other:
                other.query(ProjectMember).filter_by(
                    project_id=project.id, user_id="bob").delete()
            revoked.append(True)
            return result

        with patch.object(tasks_api, "_task_metadata", revoke_after_metadata):
            response = bob.get(f"/api/tasks/{task.id}")
        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 404, response.text[:500])

    def test_team_member_revocation_during_detail_read_hides_private_task(self):
        from routes import tasks_api

        team = Team(slug="task-detail-revoke", name="任务详情撤权团队", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()
        task = create_item(self.db, creator="alice", title="团队成员才能查看的任务",
                           team_id=str(team.id))
        bob = self.client("bob")
        self.assertEqual(bob.get(f"/api/tasks/{task.id}").status_code, 200)
        original = tasks_api._task_metadata
        revoked = []

        def revoke_after_metadata(db, user, item):
            result = original(db, user, item)
            with self.Session.begin() as other:
                other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
            revoked.append(True)
            return result

        with patch.object(tasks_api, "_task_metadata", revoke_after_metadata):
            response = bob.get(f"/api/tasks/{task.id}")
        self.assertEqual(revoked, [True])
        self.assertEqual(response.status_code, 404, response.text[:500])

    def test_task_aggregates_reject_revoked_implicit_project_scope(self):
        from routes import tasks_api

        project = Project(owner_id="alice", name="隐式项目范围撤权")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
        self.db.commit()
        create_item(self.db, creator="alice", title="隐式项目任务", project_id=project.id)
        bob = self.client("bob")
        original = tasks_api._revalidate_task_query_scopes
        for endpoint in ("/api/tasks", "/api/tasks/groups?group_by=status", "/api/tasks/facets"):
            with self.subTest(endpoint=endpoint):
                if not self.db.query(ProjectMember).filter_by(project_id=project.id, user_id="bob").first():
                    self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
                    self.db.commit()
                revoked = []

                def revoke_before_response(db, user, **kwargs):
                    with self.Session.begin() as other:
                        other.query(ProjectMember).filter_by(project_id=project.id, user_id="bob").delete()
                    revoked.append(True)
                    return original(db, user, **kwargs)

                with patch.object(tasks_api, "_revalidate_task_query_scopes", revoke_before_response):
                    response = bob.get(endpoint)
                self.assertEqual(revoked, [True])
                self.assertEqual(response.status_code, 404, response.text[:500])

    def test_task_aggregates_reject_revoked_implicit_team_scope(self):
        from routes import tasks_api

        team = Team(slug="task-aggregate-revoke", name="聚合撤权团队", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()
        create_item(self.db, creator="alice", title="隐式团队任务", team_id=str(team.id))
        bob = self.client("bob")
        original = tasks_api._revalidate_task_query_scopes
        for endpoint in ("/api/tasks", "/api/tasks/groups?group_by=status", "/api/tasks/facets"):
            with self.subTest(endpoint=endpoint):
                if not self.db.query(TeamMember).filter_by(team_id=team.id, user_id="bob").first():
                    self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
                    self.db.commit()
                revoked = []

                def revoke_before_response(db, user, **kwargs):
                    with self.Session.begin() as other:
                        other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
                    revoked.append(True)
                    return original(db, user, **kwargs)

                with patch.object(tasks_api, "_revalidate_task_query_scopes", revoke_before_response):
                    response = bob.get(endpoint)
                self.assertEqual(revoked, [True])
                self.assertEqual(response.status_code, 404, response.text[:500])

    def test_task_subresource_reads_recheck_revoked_team_member(self):
        from routes import tasks_api

        team = Team(slug="task-subread-revoke", name="子路由撤权团队", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()
        task = create_item(self.db, creator="alice", title="子路由私有任务", team_id=str(team.id))
        self.db.add(WorkItemComment(work_item_id=task.id, author_kind="member",
                                    author_id="alice", body="私有任务评论正文"))
        run = WorkItemRun(work_item_id=task.id, run_id="task-subread-revocation-run",
                          status="succeeded", summary="私有运行摘要")
        self.db.add(run)
        self.db.add_all([
            ExecutionEvent(run_id=run.run_id, sequence=1, event_type="text",
                           payload_json='{"text":"私有执行日志"}'),
            ExecutionEvent(run_id=run.run_id, sequence=2, event_type="workspace_diff",
                           payload_json='{"text":"diff --git a/a b/a\\n+私有补丁"}'),
        ])
        self.db.commit()
        bob = self.client("bob")
        original = tasks_api._visible
        endpoints = (
            (f"/api/tasks/{task.id}/comments", "私有任务评论正文"),
            (f"/api/tasks/{task.id}/timeline", "私有任务评论正文"),
            (f"/api/tasks/{task.id}/runs", "私有运行摘要"),
            (f"/api/tasks/{task.id}/runs/{run.id}/messages", None),
            (f"/api/tasks/{task.id}/runs/{run.id}/events", "私有执行日志"),
            (f"/api/tasks/{task.id}/runs/{run.id}/diff.patch", "私有补丁"),
            (f"/api/tasks/{task.id}/reactions", None),
            (f"/api/tasks/{task.id}/quick-actions", None),
        )
        for endpoint, private_text in endpoints:
            with self.subTest(endpoint=endpoint):
                if not self.db.query(TeamMember).filter_by(team_id=team.id, user_id="bob").first():
                    self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
                    self.db.commit()
                normal = bob.get(endpoint)
                self.assertEqual(normal.status_code, 200, normal.text[:500])
                if private_text:
                    self.assertIn(private_text, normal.text)

                def revoke_after_visible(db, user, task_id):
                    item = original(db, user, task_id)
                    with self.Session.begin() as other:
                        other.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
                    return item

                with patch.object(tasks_api, "_visible", revoke_after_visible):
                    revoked = bob.get(endpoint)
                self.assertEqual(revoked.status_code, 404, revoked.text[:500])
                if private_text:
                    self.assertNotIn(private_text, revoked.text)

    def test_task_subresource_reads_recheck_revoked_project_member(self):
        from routes import tasks_api

        project = Project(owner_id="alice", workspace_id=1, name="子路由项目撤权")
        self.db.add(project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
        self.db.commit()
        task = create_item(self.db, creator="alice", title="子路由项目任务", project_id=project.id)
        self.db.add(WorkItemComment(work_item_id=task.id, author_kind="member",
                                    author_id="alice", body="项目撤权后的私有评论"))
        run = WorkItemRun(work_item_id=task.id, run_id="task-subread-project-revocation-run",
                          status="succeeded", summary="项目撤权后的运行摘要")
        self.db.add(run)
        self.db.add_all([
            ExecutionEvent(run_id=run.run_id, sequence=1, event_type="text",
                           payload_json='{"text":"项目撤权后的执行日志"}'),
            ExecutionEvent(run_id=run.run_id, sequence=2, event_type="workspace_diff",
                           payload_json='{"text":"diff --git a/x b/x\\n+private"}'),
        ])
        self.db.commit()
        bob = self.client("bob")
        original = tasks_api._visible
        endpoints = (
            (f"/api/tasks/{task.id}/comments", "项目撤权后的私有评论"),
            (f"/api/tasks/{task.id}/timeline", "项目撤权后的私有评论"),
            (f"/api/tasks/{task.id}/runs", "项目撤权后的运行摘要"),
            (f"/api/tasks/{task.id}/runs/{run.id}/messages", None),
            (f"/api/tasks/{task.id}/runs/{run.id}/events", "项目撤权后的执行日志"),
            (f"/api/tasks/{task.id}/runs/{run.id}/diff.patch", None),
            (f"/api/tasks/{task.id}/reactions", None),
            (f"/api/tasks/{task.id}/quick-actions", None),
        )
        for endpoint, private_text in endpoints:
            with self.subTest(endpoint=endpoint):
                if not self.db.query(ProjectMember).filter_by(
                        project_id=project.id, user_id="bob").first():
                    self.db.add(ProjectMember(project_id=project.id, user_id="bob", added_by="alice"))
                    self.db.commit()
                normal = bob.get(endpoint)
                self.assertEqual(normal.status_code, 200, normal.text[:500])
                if private_text:
                    self.assertIn(private_text, normal.text)

                def revoke_after_visible(db, user, task_id):
                    item = original(db, user, task_id)
                    with self.Session.begin() as other:
                        other.query(ProjectMember).filter_by(
                            project_id=project.id, user_id="bob").delete()
                    return item

                with patch.object(tasks_api, "_visible", revoke_after_visible):
                    revoked = bob.get(endpoint)
                self.assertEqual(revoked.status_code, 404, revoked.text[:500])
                if private_text:
                    self.assertNotIn(private_text, revoked.text)

    def test_task_subresource_reads_reject_account_disabled_mid_response(self):
        import auth
        from routes import tasks_api
        from services import user_store

        user_store.replace_all(auth.load_users()["users"], db=self.db)
        team = Team(slug="task-subread-account", name="子路由账号撤权团队", owner_user_id="alice")
        self.db.add(team)
        self.db.flush()
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()
        task = create_item(self.db, creator="alice", title="子路由账号停用任务", team_id=str(team.id))
        self.db.add(WorkItemComment(work_item_id=task.id, author_kind="member",
                                    author_id="alice", body="停用后的私有评论"))
        run = WorkItemRun(work_item_id=task.id, run_id="task-subread-account-disable-run",
                          status="succeeded", summary="停用后的运行摘要")
        self.db.add(run)
        self.db.add(ExecutionEvent(run_id=run.run_id, sequence=1, event_type="text",
                                   payload_json='{"text":"停用后的执行日志"}'))
        self.db.add(ExecutionEvent(run_id=run.run_id, sequence=2, event_type="workspace_diff",
                                   payload_json='{"text":"diff --git a/x b/x\\n+private"}'))
        self.db.commit()
        bob = self.client("bob")
        original = tasks_api._visible
        endpoints = (
            f"/api/tasks/{task.id}/comments",
            f"/api/tasks/{task.id}/timeline",
            f"/api/tasks/{task.id}/runs",
            f"/api/tasks/{task.id}/runs/{run.id}/messages",
            f"/api/tasks/{task.id}/runs/{run.id}/events",
            f"/api/tasks/{task.id}/runs/{run.id}/diff.patch",
            f"/api/tasks/{task.id}/reactions",
            f"/api/tasks/{task.id}/quick-actions",
        )
        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint):
                with self.Session.begin() as enable:
                    enable.query(AppUser).filter_by(id="bob").update({AppUser.active: True})
                revoked = []

                def disable_after_visible(db, user, task_id):
                    item = original(db, user, task_id)
                    with self.Session.begin() as other:
                        other.query(AppUser).filter_by(id="bob").update({AppUser.active: False})
                    revoked.append(True)
                    return item

                with patch.object(tasks_api, "_visible", disable_after_visible):
                    response = bob.get(endpoint)
                self.assertEqual(revoked, [True])
                self.assertEqual(response.status_code, 401, response.text[:500])
                self.assertNotIn("停用后的私有评论", response.text)
                self.assertNotIn("停用后的运行摘要", response.text)
                self.assertNotIn("停用后的执行日志", response.text)
