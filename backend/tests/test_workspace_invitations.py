"""Workspace email invitation lifecycle and membership authorization."""
import json
import threading
import unittest
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event

from tests._auth_harness import AuthHarness
from time_utils import utcnow
from models.workspace_invitation import WorkspaceInvitation


class WorkspaceInvitationsApiTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member"), ("root", "admin")]

    def setUp(self):  # noqa: N802
        super().setUp()
        with open(self.users_file, encoding="utf-8") as handle:
            users = json.load(handle)
        for user in users["users"]:
            user["email"] = f"{user['id']}@example.com"
        with open(self.users_file, "w", encoding="utf-8") as handle:
            json.dump(users, handle)
        self.alice = self.client("alice")
        self.bob = self.client("bob")

    def test_invitee_can_accept_email_invitation_and_become_member(self):
        workspace = self.alice.post("/api/workspaces", json={"name": "邀请工作区"}).json()["workspace"]
        invite = self.alice.post(f"/api/workspaces/{workspace['id']}/members", json={
            "email": "  BOB@example.com ", "role": "member",
        })
        self.assertEqual(201, invite.status_code, invite.text)
        self.assertEqual("bob@example.com", invite.json()["invitation"]["invitee_email"])
        self.assertEqual("pending", invite.json()["invitation"]["status"])
        self.assertEqual(404, self.bob.get(f"/api/workspaces/{workspace['id']}/members").status_code)

        pending = self.bob.get("/api/invitations")
        self.assertEqual(200, pending.status_code, pending.text)
        self.assertEqual([invite.json()["invitation"]["id"]], [row["id"] for row in pending.json()["invitations"]])
        accepted = self.bob.post(f"/api/invitations/{invite.json()['invitation']['id']}/accept")
        self.assertEqual(200, accepted.status_code, accepted.text)
        self.assertEqual(200, self.bob.get(f"/api/workspaces/{workspace['id']}/members").status_code)
        self.assertEqual([], self.bob.get("/api/invitations").json()["invitations"])

    def test_invitation_is_scoped_to_invitee_and_manager_can_revoke(self):
        workspace = self.alice.post("/api/workspaces", json={"name": "撤销邀请"}).json()["workspace"]
        invite = self.alice.post(f"/api/workspaces/{workspace['id']}/members", json={
            "email": "bob@example.com", "role": "admin",
        })
        self.assertEqual(201, invite.status_code, invite.text)
        duplicate = self.alice.post(f"/api/workspaces/{workspace['id']}/members", json={
            "email": "bob@example.com", "role": "member",
        })
        self.assertEqual(409, duplicate.status_code, duplicate.text)
        invitation_id = invite.json()["invitation"]["id"]
        self.assertEqual(403, self.client("root").get(f"/api/invitations/{invitation_id}").status_code)
        listed = self.alice.get(f"/api/workspaces/{workspace['id']}/invitations")
        self.assertEqual(200, listed.status_code, listed.text)
        self.assertEqual([invitation_id], [row["id"] for row in listed.json()["invitations"]])
        revoked = self.alice.delete(f"/api/workspaces/{workspace['id']}/invitations/{invitation_id}")
        self.assertEqual(204, revoked.status_code, revoked.text)
        self.assertEqual(400, self.bob.post(f"/api/invitations/{invitation_id}/accept").status_code)
        resent = self.alice.post(f"/api/workspaces/{workspace['id']}/members", json={
            "email": "bob@example.com", "role": "member",
        })
        self.assertEqual(201, resent.status_code, resent.text)

    def test_invitee_can_decline_and_expired_invitation_cannot_be_accepted(self):
        workspace = self.alice.post("/api/workspaces", json={"name": "接受拒绝"}).json()["workspace"]
        path = f"/api/workspaces/{workspace['id']}/members"
        declined = self.alice.post(path, json={"email": "bob@example.com"})
        declined_id = declined.json()["invitation"]["id"]
        self.assertEqual(204, self.bob.post(f"/api/invitations/{declined_id}/decline").status_code)
        self.assertEqual(204, self.bob.post(f"/api/invitations/{declined_id}/decline").status_code)

        expired = self.alice.post(path, json={"email": "bob@example.com"})
        expired_id = expired.json()["invitation"]["id"]
        row = self.db.query(WorkspaceInvitation).filter_by(id=expired_id).one()
        row.expires_at = utcnow() - timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(410, self.bob.post(f"/api/invitations/{expired_id}/accept").status_code)
        listed = self.alice.get(f"/api/workspaces/{workspace['id']}/invitations")
        self.assertEqual([], listed.json()["invitations"])

    def test_unregistered_email_invitation_can_be_claimed_after_admin_creates_account(self):
        workspace = self.alice.post("/api/workspaces", json={"name": "新账号邀请"}).json()["workspace"]
        invite = self.alice.post(f"/api/workspaces/{workspace['id']}/members", json={
            "email": "charlie@example.com", "role": "member",
        })
        self.assertEqual(201, invite.status_code, invite.text)
        self.assertIsNone(invite.json()["invitation"]["invitee_user_id"])

        root = self.client("root")
        created = root.post("/api/auth/users", json={
            "id": "charlie", "name": "Charlie", "email": "CHARLIE@example.com",
            "password": "long-test-password-123",
        })
        self.assertEqual(200, created.status_code, created.text)
        from fastapi.testclient import TestClient
        charlie = TestClient(self._app, client=("127.0.0.1", 50000))
        login = charlie.post("/api/auth/login", json={
            "user_id": "charlie", "password": "long-test-password-123",
        })
        self.assertEqual(200, login.status_code, login.text)
        self.assertEqual([invite.json()["invitation"]["id"]], [
            row["id"] for row in charlie.get("/api/invitations").json()["invitations"]
        ])
        accepted = charlie.post(f"/api/invitations/{invite.json()['invitation']['id']}/accept")
        self.assertEqual(200, accepted.status_code, accepted.text)
        self.assertEqual(200, charlie.get(f"/api/workspaces/{workspace['id']}/members").status_code)

    def test_accept_and_revoke_use_a_consistent_lock_order(self):
        workspace = self.alice.post("/api/workspaces", json={"name": "邀请并发"}).json()["workspace"]
        invite = self.alice.post(f"/api/workspaces/{workspace['id']}/members", json={
            "email": "bob@example.com",
        })
        invitation_id = invite.json()["invitation"]["id"]
        invitation_locked = threading.Event()
        workspace_locked = threading.Event()
        locked_queries = []

        def pause_after_first_lock(_conn, _cursor, statement, _params, _context, _many):
            normalized = statement.lower()
            if "for update" not in normalized:
                return
            locked_queries.append(normalized)
            if "workspace_invitations" in normalized:
                invitation_locked.set()
                workspace_locked.wait(timeout=2)
            elif "workspaces" in normalized:
                workspace_locked.set()
                invitation_locked.wait(timeout=2)

        event.listen(self.engine, "after_cursor_execute", pause_after_first_lock)

        def accept():
            return self.bob.post(f"/api/invitations/{invitation_id}/accept").status_code

        def revoke():
            return self.alice.delete(
                f"/api/workspaces/{workspace['id']}/invitations/{invitation_id}"
            ).status_code

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                accepted = pool.submit(accept)
                revoked = pool.submit(revoke)
                statuses = {accepted.result(timeout=10), revoked.result(timeout=10)}
        finally:
            event.remove(self.engine, "after_cursor_execute", pause_after_first_lock)
        self.assertTrue(invitation_locked.is_set(), f"acceptance must acquire the invitation row lock: {locked_queries}")
        self.assertTrue(workspace_locked.is_set(), f"revocation must acquire the workspace row lock: {locked_queries}")
        self.assertNotIn(500, statuses)
        self.assertTrue(statuses <= {200, 204, 400, 404}, statuses)

    def test_invitation_requires_manager_valid_email_and_non_owner_role(self):
        workspace = self.alice.post("/api/workspaces", json={"name": "邀请门禁"}).json()["workspace"]
        path = f"/api/workspaces/{workspace['id']}/members"
        self.assertEqual(201, self.alice.post(path, json={"user_id": "bob"}).status_code)
        self.assertEqual(403, self.bob.post(path, json={"email": "new@example.com"}).status_code)
        self.assertEqual(400, self.alice.post(path, json={"email": "not-an-email"}).status_code)
        self.assertEqual(400, self.alice.post(path, json={"email": "bob@example.com", "role": "owner"}).status_code)
