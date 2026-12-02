"""Workspace share-link lifecycle and authorization tests."""
import unittest
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from fastapi.testclient import TestClient

from tests._auth_harness import AuthHarness
from models.workspace import WorkspaceMember
from models.workspace_invitation import WorkspaceInvitation
from models.workspace_share_link import WorkspaceShareLink
from time_utils import utcnow


class WorkspaceShareLinksApiTests(AuthHarness, unittest.TestCase):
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
        self.anon = TestClient(self._app, client=("127.0.0.1", 50000))

    def create_workspace(self, name="分享链接"):
        response = self.alice.post("/api/workspaces", json={"name": name})
        self.assertEqual(201, response.status_code, response.text)
        return response.json()["workspace"]

    def create_link(self, workspace_id, **payload):
        response = self.alice.post(
            f"/api/workspaces/{workspace_id}/share-links", json=payload,
        )
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def test_owner_can_create_list_and_revoke_share_link(self):
        workspace = self.create_workspace()
        created = self.create_link(workspace["id"], role="admin", expires_in=168, max_uses=3)

        self.assertEqual("admin", created["role"])
        self.assertEqual(3, created["max_uses"])
        self.assertEqual(0, created["use_count"])
        self.assertEqual(24, len(created["code"]))
        self.assertTrue(created["is_active"])
        listed = self.alice.get(f"/api/workspaces/{workspace['id']}/share-links")
        self.assertEqual([created["id"]], [row["id"] for row in listed.json()["share_links"]])

        self.assertEqual(404, self.bob.get(
            f"/api/workspaces/{workspace['id']}/share-links").status_code)
        revoked = self.alice.delete(
            f"/api/workspaces/{workspace['id']}/share-links/{created['id']}"
        )
        self.assertEqual(204, revoked.status_code)
        self.assertEqual([], self.alice.get(
            f"/api/workspaces/{workspace['id']}/share-links").json()["share_links"])
        self.assertEqual(404, self.anon.get(
            f"/api/share-links/{created['code']}").status_code)

    def test_share_link_preview_is_public_and_discloses_only_join_details(self):
        workspace = self.create_workspace("公开预览空间")
        link = self.create_link(workspace["id"], role="member")

        preview = self.anon.get(f"/api/share-links/{link['code']}")
        self.assertEqual(200, preview.status_code, preview.text)
        self.assertEqual({"workspace_name", "workspace_slug", "creator_name", "role"},
                         set(preview.json()))
        self.assertEqual("公开预览空间", preview.json()["workspace_name"])
        self.assertEqual("alice", preview.json()["creator_name"])
        self.assertEqual("member", preview.json()["role"])

    def test_join_requires_login_adds_membership_and_duplicate_does_not_consume_use(self):
        workspace = self.create_workspace("加入空间")
        link = self.create_link(workspace["id"], max_uses=2)
        self.assertEqual(401, self.anon.post("/api/share-links/join", json={
            "code": link["code"],
        }).status_code)

        joined = self.bob.post("/api/share-links/join", json={"code": link["code"]})
        self.assertEqual(200, joined.status_code, joined.text)
        self.assertEqual(workspace["id"], joined.json()["workspace_id"])
        self.assertEqual(workspace["slug"], joined.json()["workspace_slug"])
        self.assertEqual(200, self.bob.get(
            f"/api/workspaces/{workspace['id']}/members").status_code)

        duplicate = self.bob.post("/api/share-links/join", json={"code": link["code"]})
        self.assertEqual(409, duplicate.status_code, duplicate.text)
        listed = self.alice.get(f"/api/workspaces/{workspace['id']}/share-links")
        self.assertEqual(1, listed.json()["share_links"][0]["use_count"])

    def test_only_one_concurrent_join_can_claim_last_use(self):
        workspace = self.create_workspace("限次加入")
        link = self.create_link(workspace["id"], max_uses=1)
        clients = [self.client("bob"), self.client("root")]
        start = Barrier(3)

        def join(client):
            start.wait(timeout=5)
            return client.post("/api/share-links/join", json={"code": link["code"]}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(join, client) for client in clients]
            start.wait(timeout=5)
            statuses = [future.result(timeout=10) for future in attempts]

        self.assertEqual(1, statuses.count(200), statuses)
        self.assertEqual(1, sum(status in {404, 409} for status in statuses), statuses)
        listed = self.alice.get(f"/api/workspaces/{workspace['id']}/share-links")
        self.assertEqual(1, listed.json()["share_links"][0]["use_count"])

    def test_invalid_role_expiry_and_usage_limits_are_rejected(self):
        workspace = self.create_workspace("参数校验")
        path = f"/api/workspaces/{workspace['id']}/share-links"
        for payload in (
            {"role": "owner"}, {"expires_in": 0}, {"expires_in": -1},
            {"max_uses": 0}, {"max_uses": -1}, {"max_uses": 2**31},
        ):
            response = self.alice.post(path, json=payload)
            self.assertEqual(400, response.status_code, (payload, response.text))

    def test_creating_new_link_deactivates_the_previous_link(self):
        workspace = self.create_workspace("轮换链接")
        old = self.create_link(workspace["id"], role="member")
        new = self.create_link(workspace["id"], role="admin")

        self.assertNotEqual(old["code"], new["code"])
        self.assertEqual(404, self.anon.get(f"/api/share-links/{old['code']}").status_code)
        listed = self.alice.get(f"/api/workspaces/{workspace['id']}/share-links")
        self.assertEqual([new["id"]], [row["id"] for row in listed.json()["share_links"]])

    def test_join_settles_matching_email_invitation_and_link_role_wins(self):
        workspace = self.create_workspace("邀请和分享链接")
        invitation_response = self.alice.post(f"/api/workspaces/{workspace['id']}/members", json={
            "email": "bob@example.com", "role": "member",
        })
        self.assertEqual(201, invitation_response.status_code, invitation_response.text)
        invitation_id = invitation_response.json()["invitation"]["id"]
        link = self.create_link(workspace["id"], role="admin")

        joined = self.bob.post("/api/share-links/join", json={"code": link["code"]})
        self.assertEqual(200, joined.status_code, joined.text)
        self.assertEqual("admin", joined.json()["member"]["role"])
        with self.Session() as db:
            invitation = db.query(WorkspaceInvitation).filter_by(id=invitation_id).one()
            membership = db.query(WorkspaceMember).filter_by(
                workspace_id=workspace["id"], user_id="bob").one()
            self.assertEqual("accepted", invitation.status)
            self.assertEqual("admin", membership.role)

    def test_expired_and_exhausted_links_are_not_publicly_joinable(self):
        workspace = self.create_workspace("失效链接")
        expired = self.create_link(workspace["id"], role="member")
        with self.Session() as db:
            row = db.query(WorkspaceShareLink).filter_by(id=expired["id"]).one()
            row.expires_at = utcnow() - timedelta(seconds=1)
            db.commit()
        self.assertEqual(404, self.anon.get(f"/api/share-links/{expired['code']}").status_code)
        exhausted = self.create_link(workspace["id"], max_uses=1)
        with self.Session() as db:
            row = db.query(WorkspaceShareLink).filter_by(id=exhausted["id"]).one()
            row.use_count = 1
            db.commit()
        self.assertEqual(404, self.anon.get(f"/api/share-links/{exhausted['code']}").status_code)


if __name__ == "__main__":
    unittest.main()
