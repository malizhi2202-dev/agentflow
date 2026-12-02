"""Workspace runtime profile CRUD and authorization regression tests."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from tests._auth_harness import AuthHarness


class TestRuntimeProfiles(AuthHarness, unittest.TestCase):
    def _workspace_id(self):
        from models.workspace import Workspace
        return self.db.query(Workspace).filter_by(slug="default").one().id

    def test_member_reads_enabled_and_disabled_profiles_but_cannot_write(self):
        owner = self.client("root")
        member = self.client("alice")
        workspace_id = self._workspace_id()
        created = owner.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
            "display_name": "Company Codex",
            "runtime_type": "codex",
            "command_name": "company-codex",
            "fixed_args": ["--profile", "team"],
            "description": "Managed Codex wrapper",
        })
        self.assertEqual(created.status_code, 201, created.text)
        profile = created.json()
        self.assertEqual(profile["visibility"], "workspace")
        self.assertEqual(profile["protocol_family"], "codex")
        self.assertNotIn("api_key", profile)
        self.assertNotIn("custom_env", profile)

        listed = member.get(f"/api/workspaces/{workspace_id}/runtime-profiles")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([row["id"] for row in listed.json()], [profile["id"]])
        self.assertEqual(member.patch(
            f"/api/workspaces/{workspace_id}/runtime-profiles/{profile['id']}",
            json={"enabled": False},
        ).status_code, 403)

    def test_cross_workspace_reads_are_not_found(self):
        member = self.client("alice")
        response = member.get("/api/workspaces/987654321/runtime-profiles")
        self.assertEqual(response.status_code, 404)

    def test_invalid_command_and_empty_fixed_arg_are_rejected(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        invalid_commands = ("codex --danger", "codex\n--danger", "")
        for command in invalid_commands:
            response = owner.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
                "display_name": "Invalid",
                "runtime_type": "codex",
                "command_name": command,
                "fixed_args": ["safe"],
            })
            self.assertEqual(response.status_code, 400, response.text)
        response = owner.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
            "display_name": "Invalid Args",
            "runtime_type": "codex",
            "command_name": "codex",
            "fixed_args": [""],
        })
        self.assertEqual(response.status_code, 400, response.text)
        unsupported = owner.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
            "display_name": "Unsupported",
            "runtime_type": "hermes",
            "command_name": "hermes-wrapper",
            "fixed_args": [],
        })
        self.assertEqual(unsupported.status_code, 400, unsupported.text)

    def test_daemon_pull_is_workspace_member_fenced_and_enabled_only(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        for name, enabled in (("Enabled", True), ("Disabled", False)):
            created = owner.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
                "display_name": name,
                "runtime_type": "codex",
                "command_name": "company-codex",
                "fixed_args": ["--profile", "shared"],
                "enabled": enabled,
            })
            self.assertEqual(created.status_code, 201, created.text)
        executor_response = owner.post("/api/runtimes/executors", json={"name": "RTP test daemon"})
        self.assertEqual(executor_response.status_code, 201, executor_response.text)
        executor = executor_response.json()
        headers = {"X-Executor-ID": executor["executor"]["id"],
                   "X-Executor-Token": executor["token"]}
        pulled = owner.get(f"/api/executor/runtime-profiles?workspace_id={workspace_id}",
                           headers=headers)
        self.assertEqual(pulled.status_code, 200, pulled.text)
        profiles = pulled.json()["runtime_profiles"]
        self.assertEqual([profile["display_name"] for profile in profiles], ["Enabled"])
        self.assertEqual(pulled.headers["cache-control"], "no-store")
        denied = owner.get("/api/executor/runtime-profiles?workspace_id=987654321", headers=headers)
        self.assertEqual(denied.status_code, 404)
        invalid = owner.get(f"/api/executor/runtime-profiles?workspace_id={workspace_id}",
                            headers={**headers, "X-Executor-Token": "wrong"})
        self.assertEqual(invalid.status_code, 401)

    def test_agent_runtime_profile_binding_is_workspace_scoped(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        profile_response = owner.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
            "display_name": "Codex for tasks", "runtime_type": "codex",
            "command_name": "company-codex", "fixed_args": [],
        })
        self.assertEqual(profile_response.status_code, 201, profile_response.text)
        profile_id = profile_response.json()["id"]
        from services import runtime_executor_service, runtime_registry
        executor, _token = runtime_executor_service.create(self.db, "root", "agent profile binding")
        runtime_registry.report(self.db, "root", {"runtimes": [{
            "cli": "codex", "protocol_family": "codex", "profile_id": profile_id,
            "binary_path": "/opt/company-codex", "capabilities": ["task_execute_v1"],
        }]}, executor_id=executor.id)
        from models.runtime_registry import RuntimeRegistry
        runtime_row = self.db.query(RuntimeRegistry).filter_by(profile_id=profile_id).one()
        created = owner.post("/api/agents", json={
            "name": "Profile-backed Agent", "runtime": "codex", "model_name": "gpt-4o",
            "workspace_id": workspace_id, "runtime_profile_id": profile_id,
            "runtime_registry_id": runtime_row.id,
        })
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(created.json()["runtime_profile_id"], profile_id)
        self.assertEqual(created.json()["workspace_id"], workspace_id)
        other_profile = owner.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
            "display_name": "Another Codex profile", "runtime_type": "codex",
            "command_name": "another-codex", "fixed_args": [],
        }).json()
        mismatched = owner.post("/api/agents", json={
            "name": "Mismatched Agent", "runtime": "codex", "model_name": "gpt-4o",
            "workspace_id": workspace_id, "runtime_profile_id": other_profile["id"],
            "runtime_registry_id": runtime_row.id,
        })
        self.assertEqual(mismatched.status_code, 400)

        outsider = self.client("alice")
        denied = outsider.post("/api/agents", json={
            "name": "Cross-workspace Agent", "runtime": "codex", "model_name": "gpt-4o",
            "workspace_id": 987654321, "runtime_profile_id": profile_id,
        })
        self.assertEqual(denied.status_code, 404)

    def test_profile_delete_is_fenced_by_active_agent_and_detaches_inactive_agent(self):
        owner = self.client("root")
        workspace_id = self._workspace_id()
        profile_response = owner.post(f"/api/workspaces/{workspace_id}/runtime-profiles", json={
            "display_name": "Delete guard", "runtime_type": "codex",
            "command_name": "company-codex", "fixed_args": [],
        })
        self.assertEqual(profile_response.status_code, 201, profile_response.text)
        profile_id = profile_response.json()["id"]
        agent_response = owner.post("/api/agents", json={
            "name": "Bound Agent", "runtime": "codex", "model_name": "gpt-4o",
            "workspace_id": workspace_id, "runtime_profile_id": profile_id,
        })
        self.assertEqual(agent_response.status_code, 200, agent_response.text)
        delete_url = f"/api/workspaces/{workspace_id}/runtime-profiles/{profile_id}"
        blocked = owner.delete(delete_url)
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["detail"]["active_agent_count"], 1)

        from models.agent import Agent
        agent = self.db.query(Agent).filter_by(id=agent_response.json()["id"]).one()
        agent.status = "archived"
        self.db.commit()
        deleted = owner.delete(delete_url)
        self.assertEqual(deleted.status_code, 204, deleted.text)
        self.db.refresh(agent)
        self.assertIsNone(agent.runtime_profile_id)
        self.assertIsNone(agent.runtime_registry_id)

    def test_daemon_reports_keep_distinct_profile_runtime_identities(self):
        from models.workspace_runtime_profile import WorkspaceRuntimeProfile
        from services import runtime_executor_service, runtime_registry

        workspace_id = self._workspace_id()
        executor, _token = runtime_executor_service.create(self.db, "root", "profile identity daemon")
        profiles = []
        for name in ("Codex A", "Codex B"):
            response = self.client("root").post(
                f"/api/workspaces/{workspace_id}/runtime-profiles", json={
                    "display_name": name, "runtime_type": "codex",
                    "command_name": name.lower().replace(" ", "-"), "fixed_args": [],
                })
            self.assertEqual(response.status_code, 201, response.text)
            profiles.append(response.json()["id"])
        for profile_id in profiles:
            runtime_registry.report(self.db, "root", {"runtimes": [{
                "cli": "codex", "protocol_family": "codex", "profile_id": profile_id,
                "binary_path": f"/opt/{profile_id}/codex", "capabilities": ["task_execute_v1"],
            }]}, executor_id=executor.id)
        from models.runtime_registry import RuntimeRegistry
        rows = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).all()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row.profile_id for row in rows}, set(profiles))
        from services import runtime_registry
        self.assertTrue(all(runtime_registry._task_execution_ready(self.db, row) for row in rows))
        profile = self.db.query(WorkspaceRuntimeProfile).filter_by(id=profiles[0]).one()
        profile.enabled = False
        self.db.commit()
        disabled_runtime = self.db.query(RuntimeRegistry).filter_by(profile_id=profiles[0]).one()
        self.assertFalse(runtime_registry._task_execution_ready(self.db, disabled_runtime))


if __name__ == "__main__":
    unittest.main()
