"""Workspace MCP library is member-visible but credentials are write-only."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from tests._auth_harness import AuthHarness


class TestWorkspaceMcp(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def _workspace(self):
        response = self.client("alice").post("/api/workspaces", json={"name": "MCP workspace"})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["workspace"]["id"]

    def test_workspace_mcp_library_redacts_credentials_for_members(self):
        workspace_id = self._workspace()
        alice = self.client("alice")
        created = alice.post(f"/api/workspaces/{workspace_id}/mcp-servers", json={
            "name": "search", "config": {
                "type": "http", "url": "https://mcp.example.test",
                "headers": {"Authorization": "Bearer never-return-this"},
            },
        })
        self.assertEqual(created.status_code, 201, created.text)
        self.assertNotIn("never-return-this", created.text)
        self.assertEqual(created.json()["transport"], "http")

        from models.workspace import WorkspaceMember
        self.db.add(WorkspaceMember(workspace_id=workspace_id, user_id="bob", role="member"))
        self.db.commit()
        bob = self.client("bob")
        listed = bob.get(f"/api/workspaces/{workspace_id}/mcp-servers",
                         headers={"X-Workspace-ID": str(workspace_id)})
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()[0]["name"], "search")
        self.assertNotIn("never-return-this", listed.text)
        self.assertNotIn("headers", listed.text)
        renamed = alice.put(f"/api/workspaces/{workspace_id}/mcp-servers/{created.json()['id']}",
                            json={"name": "search_v2"})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["name"], "search_v2")
        self.assertNotIn("url", renamed.text)
        self.assertNotIn("headers", renamed.text)

    def test_non_member_cannot_read_or_write_workspace_mcp_library(self):
        workspace_id = self._workspace()
        bob = self.client("bob")
        path = f"/api/workspaces/{workspace_id}/mcp-servers"
        self.assertEqual(bob.get(path).status_code, 404)
        self.assertEqual(bob.post(path, json={"name": "steal", "config": {"url": "https://x"}}).status_code, 404)

    def test_agent_mcp_grants_are_workspace_scoped_and_can_be_paused(self):
        alice = self.client("alice")
        workspace_a = self._workspace()
        workspace_b = self._workspace()
        agent_response = alice.post("/api/agents", json={"name": "Shared Agent", "runtime": "hermes"})
        self.assertEqual(agent_response.status_code, 200, agent_response.text)
        agent_id = agent_response.json()["id"]
        server_a = alice.post(f"/api/workspaces/{workspace_a}/mcp-servers", json={
            "name": "workspace-search", "config": {"type": "http", "url": "https://a.example.test"},
        })
        server_b = alice.post(f"/api/workspaces/{workspace_b}/mcp-servers", json={
            "name": "workspace-search", "config": {"type": "http", "url": "https://b.example.test"},
        })
        self.assertEqual(server_a.status_code, 201, server_a.text)
        self.assertEqual(server_b.status_code, 201, server_b.text)

        agent_path = f"/api/agents/{agent_id}/mcp-servers"
        headers_a = {"X-Workspace-ID": str(workspace_a)}
        headers_b = {"X-Workspace-ID": str(workspace_b)}
        mounted = alice.post(agent_path, headers=headers_a,
                             json={"server_id": server_a.json()["id"]})
        self.assertEqual(mounted.status_code, 200, mounted.text)
        self.assertEqual([(row["id"], row["enabled"]) for row in mounted.json()],
                         [(server_a.json()["id"], True)])
        duplicate = alice.post(agent_path, headers=headers_a,
                               json={"server_id": server_a.json()["id"]})
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        self.assertEqual(len(duplicate.json()), 1)
        self.assertEqual(alice.get(agent_path, headers=headers_b).json(), [])
        cross_workspace = alice.post(agent_path, headers=headers_b,
                                     json={"server_id": server_a.json()["id"]})
        self.assertEqual(cross_workspace.status_code, 404)

        paused = alice.put(f"{agent_path}/{server_a.json()['id']}/enabled",
                           headers=headers_a, json={"enabled": False})
        self.assertEqual(paused.status_code, 200, paused.text)
        self.assertFalse(paused.json()[0]["enabled"])

        from models.agent import Agent
        from services.mcp_execution import servers
        agent = self.db.get(Agent, agent_id)
        self.assertEqual(servers(self.db, agent, {"id": "alice", "workspace_id": workspace_a}), {})
        enabled = alice.put(f"{agent_path}/{server_a.json()['id']}/enabled",
                            headers=headers_a, json={"enabled": True})
        self.assertEqual(enabled.status_code, 200, enabled.text)
        available = servers(self.db, agent, {"id": "alice", "workspace_id": workspace_a})
        self.assertEqual(list(available), [f"workspace:{workspace_a}:workspace-search"])
        self.assertEqual(available[f"workspace:{workspace_a}:workspace-search"]["url"],
                         "https://a.example.test")
        self.assertEqual(alice.delete(
            f"/api/workspaces/{workspace_a}/mcp-servers/{server_a.json()['id']}"
        ).status_code, 204)
        self.assertEqual(alice.get(agent_path, headers=headers_a).json(), [])
        self.assertEqual(servers(self.db, agent, {"id": "alice", "workspace_id": workspace_a}), {})


if __name__ == "__main__":
    unittest.main()
