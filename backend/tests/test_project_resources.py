import unittest
from unittest.mock import patch

from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateTable

from models.project import Project
from models.project_resource import ProjectResource
from tests._auth_harness import AuthHarness


class ProjectResourceSchemaTests(unittest.TestCase):
    def test_mysql_unique_identity_does_not_index_the_full_repository_url(self):
        ddl = str(CreateTable(ProjectResource.__table__).compile(dialect=mysql.dialect()))
        self.assertIn("UNIQUE (project_id, type, identity_key)", ddl)
        self.assertNotIn("UNIQUE (project_id, type, url, ref)", ddl)


class ProjectResourceApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member"), ("carol", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        import routes.runtimes_api as runtimes_api
        runtime_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        runtime_patch.start()
        self.addCleanup(runtime_patch.stop)
        project = Project(owner_id="alice", name="Repo project", visibility="private")
        self.db.add(project)
        self.db.commit()
        self.project_id = project.id

    def _add_executor(self, executor_id="executor-alice", owner_id="alice", *, revoked=False,
                     local_worktree=False, local_directory=True):
        from models.runtime_executor import RuntimeExecutor
        from models.runtime_registry import RuntimeRegistry
        from time_utils import utcnow

        now = utcnow()
        executor = RuntimeExecutor(
            id=executor_id, owner_id=owner_id, machine_id=f"machine-{executor_id}",
            name="Alice workstation", token_digest="x" * 64,
            revoked_at=now if revoked else None, created_at=now, updated_at=now,
        )
        self.db.add(executor)
        self.db.add(RuntimeRegistry(
            machine_id=executor.machine_id, machine_name=executor.name, cli="codex",
            protocol_family="exec", capabilities_json='["task_execute_v1"' +
            (',"local_directory_v1"' if local_directory else '') +
            (',"local_directory_worktree_v1"' if local_worktree else '') + ']',
            executor_id=executor.id, owner_id=owner_id, visibility="private", last_seen=now,
        ))
        self.db.commit()
        return executor

    def test_owner_can_manage_repo_resources_and_project_detail_returns_them(self):
        alice = self.client("alice")
        created = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/service.git", "ref": "main",
        })
        self.assertEqual(created.status_code, 201, created.text)
        resource = created.json()["resource"]
        self.assertEqual(resource["type"], "github_repo")
        self.assertEqual(resource["ref"], "main")
        detail = alice.get(f"/api/projects/{self.project_id}").json()
        self.assertEqual(detail["resources"], [resource])

        updated = alice.put(f"/api/projects/{self.project_id}/resources/{resource['id']}", json={
            "ref": "release/2.0", "default_branch_hint": "main",
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["resource"]["ref"], "release/2.0")
        self.assertEqual(alice.delete(
            f"/api/projects/{self.project_id}/resources/{resource['id']}"
        ).status_code, 200)
        self.assertEqual(alice.get(f"/api/projects/{self.project_id}").json()["resources"], [])

    def test_github_resource_url_can_change_but_duplicate_and_invalid_urls_are_rejected(self):
        alice = self.client("alice")
        first = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/first.git", "ref": "main",
        })
        second = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/second.git", "ref": "main",
        })
        self.assertEqual(201, first.status_code, first.text)
        self.assertEqual(201, second.status_code, second.text)
        first_id = first.json()["resource"]["id"]
        second_url = second.json()["resource"]["url"]

        updated = alice.put(f"/api/projects/{self.project_id}/resources/{first_id}", json={
            "url": "https://github.com/example/renamed.git",
        })
        self.assertEqual(200, updated.status_code, updated.text)
        self.assertEqual("https://github.com/example/renamed.git", updated.json()["resource"]["url"])

        duplicate = alice.put(f"/api/projects/{self.project_id}/resources/{first_id}", json={
            "url": second_url,
        })
        self.assertEqual(409, duplicate.status_code, duplicate.text)
        invalid = alice.put(f"/api/projects/{self.project_id}/resources/{first_id}", json={
            "url": "ftp://example.com/not-git",
        })
        self.assertEqual(400, invalid.status_code, invalid.text)
        listing = alice.get(f"/api/projects/{self.project_id}/resources").json()["resources"]
        self.assertEqual("https://github.com/example/renamed.git", listing[0]["url"])
        self.assertEqual(second_url, listing[1]["url"])

    def test_resource_label_and_position_persist_update_clear_and_sort(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.runtime_registry import RuntimeRegistry

        alice = self.client("alice")
        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        agent = Agent(owner_id="alice", name="resource display metadata agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice", title="display-only update task",
                        status="todo", triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        queued_run = WorkItemRun(work_item_id=item.id, run_id="resource-display-only-run",
                                 agent_id=agent.id, status="queued", originator_id="alice")
        self.db.add(queued_run)
        self.db.commit()

        first = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/first.git",
            "label": "  primary API  ",
        })
        second = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/second.git",
            "label": "web", "position": 0,
        })
        self.assertEqual(201, first.status_code, first.text)
        self.assertEqual(201, second.status_code, second.text)
        first_row, second_row = first.json()["resource"], second.json()["resource"]
        self.assertEqual(("primary API", 0), (first_row["label"], first_row["position"]))
        self.assertEqual(("web", 0), (second_row["label"], second_row["position"]))

        ordered = alice.get(f"/api/projects/{self.project_id}/resources").json()["resources"]
        self.assertEqual([first_row["id"], second_row["id"]], [row["id"] for row in ordered])

        moved = alice.put(
            f"/api/projects/{self.project_id}/resources/{first_row['id']}",
            json={"label": "main API", "position": 20},
        )
        self.assertEqual(200, moved.status_code, moved.text)
        self.db.expire_all()
        persisted = alice.get(f"/api/projects/{self.project_id}/resources").json()["resources"]
        self.assertEqual([second_row["id"], first_row["id"]], [row["id"] for row in persisted])
        self.assertEqual(("main API", 20),
                         (persisted[1]["label"], persisted[1]["position"]))
        self.db.refresh(queued_run)
        self.assertEqual("queued", queued_run.status,
                         "a display-only label/order change must not cancel execution")
        self.assertIsNone(queued_run.cancel_requested_at)

        cleared = alice.put(
            f"/api/projects/{self.project_id}/resources/{first_row['id']}",
            json={"label": "", "position": 0},
        )
        self.assertEqual(200, cleared.status_code, cleared.text)
        self.assertIsNone(cleared.json()["resource"]["label"])
        self.assertEqual(0, cleared.json()["resource"]["position"])
        unchanged = alice.put(
            f"/api/projects/{self.project_id}/resources/{first_row['id']}",
            json={"position": "first"},
        )
        self.assertEqual(400, unchanged.status_code, unchanged.text)
        final = alice.get(f"/api/projects/{self.project_id}/resources").json()["resources"]
        self.assertEqual([first_row["id"], second_row["id"]], [row["id"] for row in final])
        self.assertIsNone(final[0]["label"])
        self.db.refresh(queued_run)
        self.assertEqual("queued", queued_run.status,
                         "clearing a display label must not cancel execution")

    def test_new_resource_appends_after_highest_custom_position(self):
        alice = self.client("alice")
        first = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/first-position.git",
            "position": 12,
        })
        second = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/second-position.git",
        })
        self.assertEqual(201, first.status_code, first.text)
        self.assertEqual(201, second.status_code, second.text)
        self.assertEqual(12, first.json()["resource"]["position"])
        self.assertEqual(13, second.json()["resource"]["position"],
                         "a new resource must append after the maximum configured position")

    def test_resource_id_from_another_project_cannot_be_updated_or_removed(self):
        alice = self.client("alice")
        other_project = alice.post("/api/projects", json={"name": "Other repo project"})
        self.assertEqual(other_project.status_code, 200, other_project.text)
        other_project_id = other_project.json()["id"]
        resource = alice.post(f"/api/projects/{other_project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/other.git", "ref": "main",
        })
        self.assertEqual(resource.status_code, 201, resource.text)
        resource_id = resource.json()["resource"]["id"]

        update = alice.put(f"/api/projects/{self.project_id}/resources/{resource_id}",
                           json={"ref": "attacker-change"})
        delete = alice.delete(f"/api/projects/{self.project_id}/resources/{resource_id}")

        self.assertEqual(update.status_code, 404, update.text)
        self.assertEqual(delete.status_code, 404, delete.text)
        persisted = self.db.query(ProjectResource).filter_by(id=resource_id).one()
        self.assertEqual(persisted.project_id, other_project_id)
        self.assertEqual(persisted.ref, "main")
        self.assertEqual(alice.get(f"/api/projects/{other_project_id}/resources").json()["resources"][0]["id"],
                         resource_id)

    def test_project_cli_pat_cannot_update_or_remove_another_project_resource(self):
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice = self.client("alice")
        other_project = alice.post("/api/projects", json={"name": "CLI other repo project"})
        self.assertEqual(200, other_project.status_code, other_project.text)
        other_project_id = other_project.json()["id"]
        created_resource = alice.post(f"/api/projects/{other_project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/cli-other.git", "ref": "main",
        })
        self.assertEqual(201, created_resource.status_code, created_resource.text)
        resource_id = created_resource.json()["resource"]["id"]
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-isolation", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        token = pat.json()["token"]["token"]

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            cli_env = {
                **os.environ,
                "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                "AGENTFLOW_API_TOKEN": token,
                "AGENTFLOW_WORKSPACE_ID": "1",
                "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli.json"),
            }
            for operation in ("update", "remove"):
                args = [sys.executable, str(cli), "project", "resource", operation,
                        str(self.project_id), str(resource_id)]
                if operation == "update":
                    args.extend(("--ref", "must-not-change"))
                result = subprocess.run(args, env=cli_env, capture_output=True,
                                        text=True, check=False, timeout=20)
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertIn("HTTP 404", result.stderr)

            self.db.expire_all()
            persisted = self.db.query(ProjectResource).filter_by(id=resource_id).one()
            self.assertEqual(other_project_id, persisted.project_id)
            self.assertEqual("main", persisted.ref)
            listed = alice.get(f"/api/projects/{other_project_id}/resources")
            self.assertEqual(200, listed.status_code, listed.text)
            self.assertEqual([resource_id], [row["id"] for row in listed.json()["resources"]])
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_typed_resource_update_round_trips_through_mysql(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice = self.client("alice")
        token_response = alice.post("/api/auth/tokens", json={"name": "project-cli-typed-update", "scopes": []})
        self.assertEqual(200, token_response.status_code, token_response.text)
        token = token_response.json()["token"]["token"]
        resource_response = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/typed-update.git", "ref": "main",
        })
        self.assertEqual(201, resource_response.status_code, resource_response.text)
        resource_id = resource_response.json()["resource"]["id"]

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            result = subprocess.run(
                [sys.executable, str(cli), "project", "resource", "update", str(self.project_id),
                 str(resource_id), "--ref", json.dumps({
                     "url": "https://github.com/example/typed-update.git", "ref": "release/2",
                 }), "--label", "Typed update", "--position", "6", "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": token,
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-typed-update.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            cli_resource = json.loads(result.stdout)
            self.assertEqual("github_repo", cli_resource["resource_type"])
            self.assertEqual({"url": "https://github.com/example/typed-update.git", "ref": "release/2"},
                             cli_resource["resource_ref"])
            self.assertEqual(("release/2", "Typed update", 6), (
                cli_resource["ref"], cli_resource["label"], cli_resource["position"],
            ))

            fresh_session = self.Session()
            try:
                persisted = fresh_session.query(ProjectResource).filter_by(
                    id=resource_id, project_id=self.project_id,
                ).one()
                self.assertEqual(("https://github.com/example/typed-update.git", "release/2",
                                  "Typed update", 6),
                                 (persisted.url, persisted.ref, persisted.label, persisted.position))
            finally:
                fresh_session.close()
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_resource_remove_round_trips_through_mysql(self):
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice = self.client("alice")
        token_response = alice.post("/api/auth/tokens", json={"name": "project-cli-resource-remove", "scopes": []})
        self.assertEqual(200, token_response.status_code, token_response.text)
        token = token_response.json()["token"]["token"]
        resource_response = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/remove-cli.git", "ref": "main",
        })
        self.assertEqual(201, resource_response.status_code, resource_response.text)
        resource_id = resource_response.json()["resource"]["id"]

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            result = subprocess.run(
                [sys.executable, str(cli), "project", "resource", "remove", str(self.project_id),
                 str(resource_id), "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": token,
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-resource-remove.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertEqual("", result.stdout)
            self.assertIn(f"项目资源 {resource_id} 已移除", result.stderr)

            fresh_session = self.Session()
            try:
                self.assertIsNone(fresh_session.query(ProjectResource).filter_by(
                    id=resource_id, project_id=self.project_id,
                ).first())
                self.assertIsNotNone(fresh_session.query(Project).filter_by(id=self.project_id).first())
            finally:
                fresh_session.close()
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_all_ten_actions_round_trip_through_live_api_and_mysql(self):
        """Exercise the project command family through the real CLI, auth and DB."""
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-roundtrip", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        token = pat.json()["token"]["token"]

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            cli_env = {
                **os.environ,
                "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                "AGENTFLOW_API_TOKEN": token,
                "AGENTFLOW_WORKSPACE_ID": "1",
                "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-roundtrip.json"),
            }

            def run(*args):
                result = subprocess.run(
                    [sys.executable, str(cli), *args], env=cli_env, capture_output=True,
                    text=True, check=False, timeout=20,
                )
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                return result.stdout.strip()

            # project create + list + get + update + status
            created = json.loads(run(
                "project", "create", "--title", "CLI lifecycle project",
                "--description", "created through the real CLI", "--status", "in_progress",
                "--icon", "🧭", "--repo", "https://github.com/example/cli-api.git",
                "--repo", "https://github.com/example/cli-web.git", "--output", "json",
            ))
            project_id = created["id"]
            self.assertEqual(("CLI lifecycle project", "in_progress", "🧭"),
                             (created["name"], created["planning_status"], created["icon"]))
            self.assertEqual(2, len(created["resources"]))
            self.assertEqual([0, 1], [row["position"] for row in created["resources"]])

            listed = json.loads(run("project", "list", "--status", "in_progress", "--output", "json"))
            self.assertIn(project_id, [row["id"] for row in listed])
            detail = json.loads(run("project", "get", "CLI lifecycle project", "--output", "json"))
            self.assertEqual(project_id, detail["id"])

            updated = json.loads(run(
                "project", "update", str(project_id), "--title", "CLI lifecycle updated",
                "--description", "updated through the real CLI", "--start-date", "2026-11-29",
                "--output", "json",
            ))
            self.assertEqual(("CLI lifecycle updated", "updated through the real CLI", "2026-11-29"),
                             (updated["name"], updated["description"], updated["start_date"]))
            status = json.loads(run("project", "status", str(project_id), "paused", "--output", "json"))
            self.assertEqual("paused", status["planning_status"])

            # resource add + list + update + remove
            added = json.loads(run(
                "project", "resource", "add", str(project_id), "--url",
                "https://github.com/example/cli-extra.git", "--ref", "release",
                "--label", "Extra source", "--output", "json",
            ))
            resource_id = added["id"]
            self.assertEqual(("Extra source", 2), (added["label"], added["position"]))
            resources = json.loads(run("project", "resource", "list", str(project_id), "--output", "json"))
            self.assertIn(resource_id, [row["id"] for row in resources])
            resource_update = json.loads(run(
                "project", "resource", "update", str(project_id),
                "https://github.com/example/cli-extra.git", "--ref", "stable", "--label", "Stable source",
                "--position", "8", "--output", "json",
            ))
            self.assertEqual(("stable", "Stable source", 8),
                             (resource_update["ref"], resource_update["label"], resource_update["position"]))
            cleared_label = json.loads(run(
                "project", "resource", "update", str(project_id), str(resource_id),
                "--clear-label", "--output", "json",
            ))
            self.assertIsNone(cleared_label["label"])
            self.assertEqual(8, cleared_label["position"])
            run("project", "resource", "remove", str(project_id), str(resource_id))

            self.db.expire_all()
            persisted = self.db.query(Project).filter_by(id=project_id).one()
            self.assertEqual(("CLI lifecycle updated", "paused"),
                             (persisted.name, persisted.planning_status))
            self.assertEqual(2, self.db.query(ProjectResource).filter_by(project_id=project_id).count())

            # Project members may read the project but do not inherit owner write authority.
            added_member = alice.post(f"/api/projects/{project_id}/members", json={"user_id": "bob"})
            self.assertEqual(201, added_member.status_code, added_member.text)
            bob = self.client("bob")
            bob_pat = bob.post("/api/auth/tokens", json={"name": "project-cli-member", "scopes": []})
            self.assertEqual(200, bob_pat.status_code, bob_pat.text)
            member_env = {
                **cli_env,
                "AGENTFLOW_API_TOKEN": bob_pat.json()["token"]["token"],
                "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-member.json"),
            }

            def run_member(*args):
                result = subprocess.run(
                    [sys.executable, str(cli), *args], env=member_env, capture_output=True,
                    text=True, check=False, timeout=20,
                )
                return result

            member_detail = run_member("project", "get", str(project_id), "--output", "json")
            self.assertEqual(0, member_detail.returncode, member_detail.stdout + member_detail.stderr)
            self.assertEqual(project_id, json.loads(member_detail.stdout)["id"])
            for args in (
                ("project", "update", str(project_id), "--title", "must-not-change"),
                ("project", "resource", "add", str(project_id), "--url",
                 "https://github.com/example/forbidden.git"),
                ("project", "delete", str(project_id)),
            ):
                denied = run_member(*args)
                self.assertEqual(1, denied.returncode, denied.stdout + denied.stderr)
                self.assertIn("HTTP 404", denied.stderr)
            self.db.expire_all()
            self.assertEqual("CLI lifecycle updated",
                             self.db.query(Project).filter_by(id=project_id).one().name)
            self.assertEqual(2, self.db.query(ProjectResource).filter_by(project_id=project_id).count())

            # project delete; history-preservation behavior is covered separately.
            run("project", "delete", str(project_id))
            self.db.expire_all()
            self.assertIsNone(self.db.query(Project).filter_by(id=project_id).first())
            self.assertEqual(0, self.db.query(ProjectResource).filter_by(project_id=project_id).count())
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_add_local_directory_persists_without_creating_configured_path(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        executor = self._add_executor()
        configured_path = Path(self.tmp.name) / "cli-configured-but-not-created"
        self.assertFalse(configured_path.exists())
        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-local-add", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            result = subprocess.run(
                [sys.executable, str(cli), "project", "resource", "add", str(self.project_id),
                 "--type", "local_directory", "--ref", json.dumps({
                     "local_path": str(configured_path), "daemon_id": executor.id,
                     "execution_mode": "in_place", "label": "CLI local",
                 }), "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-local-add.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            cli_resource = json.loads(result.stdout)
            self.assertEqual("local_directory", cli_resource["type"])
            self.assertEqual(str(configured_path), cli_resource["url"])
            self.assertEqual("CLI local", cli_resource["label"])

            fresh_session = self.Session()
            try:
                saved = fresh_session.query(ProjectResource).filter_by(
                    id=cli_resource["id"], project_id=self.project_id,
                ).one()
                self.assertEqual(
                    ("local_directory", str(configured_path), executor.id, "in_place",
                     "CLI local", "alice"),
                    (saved.type, saved.url, saved.executor_id, saved.execution_mode,
                     saved.label, saved.created_by),
                )
            finally:
                fresh_session.close()
            self.assertFalse(configured_path.exists(), "CLI binding must not create the configured path")
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_add_git_resource_is_metadata_only_under_network_and_process_guard(self):
        import ipaddress
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        from unittest import mock
        import uvicorn

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-git-add-network-guard", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            guard_dir = Path(self.tmp.name) / "cli-network-guard"
            guard_dir.mkdir()
            (guard_dir / "sitecustomize.py").write_text("""
import ipaddress
import socket
import subprocess

def _is_local(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except (ValueError, TypeError):
        return False

_getaddrinfo = socket.getaddrinfo
def _guard_getaddrinfo(host, *args, **kwargs):
    if not _is_local(host):
        raise OSError("acceptance guard blocked DNS/network access")
    return _getaddrinfo(host, *args, **kwargs)
socket.getaddrinfo = _guard_getaddrinfo

_connect = socket.socket.connect
def _guard_connect(sock, address):
    if isinstance(address, tuple) and not _is_local(address[0]):
        raise OSError("acceptance guard blocked outbound socket")
    return _connect(sock, address)
socket.socket.connect = _guard_connect

def _guard_popen(*args, **kwargs):
    raise OSError("acceptance guard blocked child process during metadata-only add")
subprocess.Popen = _guard_popen
""".lstrip())

            repo_url = "https://github.com/example/metadata-only.git"
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            cli_env = {
                **os.environ,
                "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                "AGENTFLOW_WORKSPACE_ID": "1",
                "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-git-add-network-guard.json"),
                "PYTHONPATH": ":".join(filter(None, (
                    str(guard_dir), str(Path(__file__).resolve().parents[1]),
                    os.environ.get("PYTHONPATH", ""),
                ))),
            }

            real_connect = socket.socket.connect
            real_getaddrinfo = socket.getaddrinfo
            blocked_parent_attempts = []

            def guarded_getaddrinfo(host, *args, **kwargs):
                try:
                    local = host == "localhost" or ipaddress.ip_address(host).is_loopback
                except (ValueError, TypeError):
                    local = False
                if not local:
                    blocked_parent_attempts.append(("dns", host))
                    raise OSError("acceptance guard blocked DNS/network access")
                return real_getaddrinfo(host, *args, **kwargs)

            def guarded_connect(sock, address):
                if isinstance(address, tuple):
                    try:
                        local = ipaddress.ip_address(address[0]).is_loopback
                    except (ValueError, TypeError):
                        local = False
                    if not local:
                        blocked_parent_attempts.append(("connect", address))
                        raise OSError("acceptance guard blocked outbound socket")
                return real_connect(sock, address)

            with mock.patch("socket.getaddrinfo", guarded_getaddrinfo), \
                    mock.patch.object(socket.socket, "connect", guarded_connect):
                result = subprocess.run(
                    [sys.executable, str(cli), "project", "resource", "add", str(self.project_id),
                     "--type", "github_repo", "--url", repo_url, "--ref", "release/1",
                     "--label", "Metadata only", "--output", "json"],
                    env=cli_env, capture_output=True, text=True, check=False, timeout=20,
                )

            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertEqual([], blocked_parent_attempts)
            cli_row = json.loads(result.stdout)
            self.assertEqual("github_repo", cli_row["resource_type"])
            self.assertEqual({"url": repo_url, "ref": "release/1"}, cli_row["resource_ref"])
            fresh_session = self.Session()
            try:
                saved = fresh_session.query(ProjectResource).filter_by(
                    id=cli_row["id"], project_id=self.project_id,
                ).one()
                self.assertEqual((repo_url, "release/1", "Metadata only", "alice"), (
                    saved.url, saved.ref, saved.label, saved.created_by,
                ))
            finally:
                fresh_session.close()
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_resource_add_rejections_preserve_mysql_rows(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice_executor = self._add_executor()
        bob_executor = self._add_executor("executor-bob", "bob")
        repo = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/already-associated.git", ref="",
            default_branch_hint="", created_by="alice",
        )
        self.db.add(repo)
        self.db.commit()
        expected_rows = [("github_repo", repo.url, "", "", None, "in_place", None, "alice")]
        paths = [
            Path(self.tmp.name) / "foreign-executor-path",
            Path(self.tmp.name) / "relative-path-must-not-exist",
            Path(self.tmp.name) / "invalid-mode-path",
        ]
        self.assertTrue(all(not path.exists() for path in paths))

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-resource-add-errors", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            cli_env = {
                **os.environ,
                "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                "AGENTFLOW_WORKSPACE_ID": "1",
                "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-resource-add-errors.json"),
            }
            attempts = [
                ("duplicate repository", [
                    "--type", "github_repo", "--url", repo.url,
                ], 409),
                ("foreign executor", [
                    "--type", "local_directory", "--ref", json.dumps({
                        "local_path": str(paths[0]), "daemon_id": bob_executor.id,
                        "execution_mode": "in_place",
                    }),
                ], 404),
                ("relative path", [
                    "--type", "local_directory", "--ref", json.dumps({
                        "local_path": "relative/path", "daemon_id": alice_executor.id,
                        "execution_mode": "in_place",
                    }),
                ], 400),
                ("invalid execution mode", [
                    "--type", "local_directory", "--ref", json.dumps({
                        "local_path": str(paths[2]), "daemon_id": alice_executor.id,
                        "execution_mode": "unsafe_mode",
                    }),
                ], 400),
                ("invalid execution mode shortcut", [
                    "--type", "local_directory", "--local-path", str(paths[1]),
                    "--daemon-id", alice_executor.id, "--execution-mode", "unsafe_mode",
                ], 400),
            ]
            for label, resource_args, status_code in attempts:
                with self.subTest(resource_add=label):
                    result = subprocess.run(
                        [sys.executable, str(cli), "project", "resource", "add",
                         str(self.project_id), *resource_args, "--output", "json"],
                        env=cli_env, capture_output=True, text=True, check=False, timeout=20,
                    )
                    self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                    self.assertIn(f"HTTP {status_code}", result.stderr)

                    fresh_session = self.Session()
                    try:
                        rows = fresh_session.query(ProjectResource).filter_by(
                            project_id=self.project_id,
                        ).order_by(ProjectResource.id).all()
                        snapshot = [(
                            row.type, row.url, row.ref, row.default_branch_hint,
                            row.executor_id, row.execution_mode, row.label, row.created_by,
                        ) for row in rows]
                        self.assertEqual(expected_rows, snapshot)
                    finally:
                        fresh_session.close()
            self.assertTrue(all(not path.exists() for path in paths))
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_update_invalid_date_rolls_back_other_fields(self):
        """A CLI patch with one invalid field must not persist its valid fields."""
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-invalid-update", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        before = self.db.query(Project).filter_by(id=self.project_id).one()
        before_values = (before.name, before.start_date, before.due_date)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            result = subprocess.run(
                [sys.executable, str(cli), "project", "update", str(self.project_id),
                 "--title", "must not persist", "--due-date", "2026-02-30", "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-invalid-update.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertIn("HTTP 400", result.stderr)
            self.db.expire_all()
            after = self.db.query(Project).filter_by(id=self.project_id).one()
            self.assertEqual(before_values, (after.name, after.start_date, after.due_date))
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_update_explicit_empty_fields_match_mutica(self):
        """Explicit empty text is retained; empty calendar dates clear to NULL."""
        import datetime
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-empty-update", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        project = self.db.query(Project).filter_by(id=self.project_id).one()
        project.description = "old description"
        project.icon = "🧭"
        project.start_date = datetime.date(2026, 11, 1)
        project.due_date = datetime.date(2026, 11, 30)
        self.db.commit()

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="critical", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            result = subprocess.run(
                [sys.executable, str(cli), "project", "update", str(self.project_id),
                 "--description", "", "--icon", "", "--start-date", "", "--due-date", "",
                 "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-empty-update.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            updated = json.loads(result.stdout)
            self.assertEqual("", updated["description"])
            self.assertEqual("", updated["icon"])
            self.assertIsNone(updated["start_date"])
            self.assertIsNone(updated["due_date"])

            self.db.expire_all()
            stored = self.db.query(Project).filter_by(id=self.project_id).one()
            self.assertEqual("", stored.description)
            self.assertEqual("", stored.icon)
            self.assertIsNone(stored.start_date)
            self.assertIsNone(stored.due_date)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_concurrent_project_partial_updates_preserve_disjoint_fields(self):
        """A row-locked patch must retain a distinct field changed by a waiter."""
        import threading
        import time

        project = self.db.query(Project).filter_by(id=self.project_id).one()
        project.description = "before"
        project.icon = "before-icon"
        self.db.commit()
        first_client = self.client("alice")
        second_client = self.client("alice")
        first_entered_commit = threading.Event()
        release_first = threading.Event()
        second_route_entered = threading.Event()
        second_finished = threading.Event()
        responses = {}
        errors = {}
        gate_lock = threading.Lock()
        route_lock = threading.Lock()
        route_count = 0
        original_workspace_user = __import__(
            "routes.projects_api", fromlist=["_workspace_user"],
        )._workspace_user
        original_append = __import__("services.declarative", fromlist=["append_change"]).append_change

        def signal_workspace_user(request):
            nonlocal route_count
            result = original_workspace_user(request)
            with route_lock:
                route_count += 1
                if route_count == 2:
                    second_route_entered.set()
            return result

        def controlled_append(db, *args, **kwargs):
            project = db.query(Project).filter_by(id=self.project_id).one()
            with gate_lock:
                should_block = (project.description == "description-v2"
                                and project.icon == "before-icon"
                                and not first_entered_commit.is_set())
            if should_block:
                first_entered_commit.set()
                if not release_first.wait(5):
                    raise TimeoutError("test did not release the first project update")
            return original_append(db, *args, **kwargs)

        def send_first():
            try:
                responses["first"] = first_client.put(
                    f"/api/projects/{self.project_id}", json={"description": "description-v2"},
                )
            except Exception as exc:
                errors["first"] = exc

        def send_second():
            try:
                responses["second"] = second_client.put(
                    f"/api/projects/{self.project_id}", json={"icon": "icon-v2"},
                )
            finally:
                second_finished.set()

        first = threading.Thread(target=send_first, name="project-description-update")
        second = threading.Thread(target=send_second, name="project-icon-update")
        try:
            with patch("routes.projects_api._workspace_user", side_effect=signal_workspace_user):
                with patch("services.declarative.append_change", side_effect=controlled_append):
                    first.start()
                    self.assertTrue(
                        first_entered_commit.wait(3),
                        f"first update did not reach its locked write; response={responses.get('first')!r}; error={errors.get('first')!r}",
                    )
                    second.start()
                    self.assertTrue(second_route_entered.wait(3), "second request did not reach project update")
                    time.sleep(0.2)
                    self.assertFalse(second_finished.is_set(), "second update bypassed the project row lock")
                    release_first.set()
                    first.join(5)
                    second.join(5)
                    self.assertFalse(first.is_alive(), "first project update did not finish")
                    self.assertFalse(second.is_alive(), "second project update did not finish")
        finally:
            release_first.set()
            if first.is_alive():
                first.join(5)
            if second.is_alive():
                second.join(5)

        self.assertEqual(200, responses["first"].status_code, responses["first"].text)
        self.assertEqual(200, responses["second"].status_code, responses["second"].text)
        self.db.expire_all()
        stored = self.db.query(Project).filter_by(id=self.project_id).one()
        self.assertEqual(("description-v2", "icon-v2"), (stored.description, stored.icon))

    def test_project_cli_status_lifecycle_is_separate_from_runtime_status_and_scoped(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice = self.client("alice")
        alice_pat = alice.post("/api/auth/tokens", json={"name": "project-cli-status-owner", "scopes": []})
        self.assertEqual(200, alice_pat.status_code, alice_pat.text)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            def invoke(token, config_name, *args):
                return subprocess.run(
                    [sys.executable, str(cli), *args],
                    env={**os.environ,
                         "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                         "AGENTFLOW_API_TOKEN": token,
                         "AGENTFLOW_WORKSPACE_ID": "1",
                         "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / config_name)},
                    capture_output=True, text=True, check=False, timeout=20,
                )

            owner_token = alice_pat.json()["token"]["token"]
            for planning_status in ("planned", "in_progress", "paused", "completed", "cancelled"):
                result = invoke(owner_token, "cli-status-owner.json", "project", "status",
                                str(self.project_id), planning_status, "--output", "json")
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                response = json.loads(result.stdout)
                self.assertEqual(planning_status, response["planning_status"])
                self.assertEqual("pending", response["status"])
                self.db.expire_all()
                persisted = self.db.query(Project).filter_by(id=self.project_id).one()
                self.assertEqual((planning_status, "pending"),
                                 (persisted.planning_status, persisted.status))

            filtered = invoke(owner_token, "cli-status-owner.json", "project", "list",
                              "--status", "cancelled", "--output", "json")
            self.assertEqual(0, filtered.returncode, filtered.stdout + filtered.stderr)
            self.assertIn(self.project_id, [row["id"] for row in json.loads(filtered.stdout)])
            other_filter = invoke(owner_token, "cli-status-owner.json", "project", "list",
                                  "--status", "in_progress", "--output", "json")
            self.assertEqual(0, other_filter.returncode, other_filter.stdout + other_filter.stderr)
            self.assertNotIn(self.project_id, [row["id"] for row in json.loads(other_filter.stdout)])

            invalid = invoke(owner_token, "cli-status-owner.json", "project", "status",
                             str(self.project_id), "running")
            self.assertEqual(2, invalid.returncode, invalid.stdout + invalid.stderr)
            self.assertIn("invalid choice", invalid.stderr)

            self.assertEqual(201, alice.post(f"/api/projects/{self.project_id}/members",
                                             json={"user_id": "bob"}).status_code)
            bob = self.client("bob")
            bob_pat = bob.post("/api/auth/tokens", json={"name": "project-cli-status-member", "scopes": []})
            self.assertEqual(200, bob_pat.status_code, bob_pat.text)
            denied = invoke(bob_pat.json()["token"]["token"], "cli-status-member.json",
                            "project", "status", str(self.project_id), "planned")
            self.assertEqual(1, denied.returncode, denied.stdout + denied.stderr)
            self.assertIn("HTTP 404", denied.stderr)
            member_resource_denied = invoke(
                bob_pat.json()["token"]["token"], "cli-status-member.json",
                "project", "resource", "add", str(self.project_id), "--url",
                "https://github.com/example/member-must-not-add.git",
            )
            self.assertEqual(1, member_resource_denied.returncode,
                             member_resource_denied.stdout + member_resource_denied.stderr)
            self.assertIn("HTTP 404", member_resource_denied.stderr)

            public_project = Project(owner_id="alice", workspace_id=1,
                                     name="Public CLI status denial", visibility="public")
            self.db.add(public_project)
            self.db.commit()
            public_project_id = public_project.id
            carol = self.client("carol")
            carol_pat = carol.post("/api/auth/tokens", json={
                "name": "project-cli-status-public-reader", "scopes": [],
            })
            self.assertEqual(200, carol_pat.status_code, carol_pat.text)
            public_reader_token = carol_pat.json()["token"]["token"]
            public_read = invoke(public_reader_token, "cli-status-public-reader.json",
                                 "project", "get", str(public_project_id), "--output", "json")
            self.assertEqual(0, public_read.returncode, public_read.stdout + public_read.stderr)
            self.assertEqual(public_project_id, json.loads(public_read.stdout)["id"])
            public_write_denied = invoke(
                public_reader_token, "cli-status-public-reader.json", "project", "status",
                str(public_project_id), "completed",
            )
            self.assertEqual(1, public_write_denied.returncode,
                             public_write_denied.stdout + public_write_denied.stderr)
            self.assertIn("HTTP 404", public_write_denied.stderr)
            self.db.expire_all()
            persisted_public_project = self.db.query(Project).filter_by(id=public_project_id).one()
            self.assertEqual("planned", persisted_public_project.planning_status)

            root = self.client("root")
            identity_pat = root.post("/api/auth/tokens", json={
                "name": "project-cli-status-identity", "scopes": [],
            })
            self.assertEqual(200, identity_pat.status_code, identity_pat.text)
            identity_denied = invoke(identity_pat.json()["token"]["token"],
                                     "cli-status-identity.json", "project", "status",
                                     str(self.project_id), "planned")
            self.assertEqual(1, identity_denied.returncode,
                             identity_denied.stdout + identity_denied.stderr)
            self.assertIn("HTTP 404", identity_denied.stderr)

            root_pat = root.post("/api/auth/tokens", json={
                "name": "project-cli-status-admin", "scopes": ["project:write"],
            })
            self.assertEqual(200, root_pat.status_code, root_pat.text)
            admin_update = invoke(root_pat.json()["token"]["token"], "cli-status-admin.json",
                                  "project", "status", str(self.project_id), "planned", "--output", "json")
            self.assertEqual(0, admin_update.returncode, admin_update.stdout + admin_update.stderr)
            self.assertEqual("planned", json.loads(admin_update.stdout)["planning_status"])
            self.db.expire_all()
            persisted = self.db.query(Project).filter_by(id=self.project_id).one()
            self.assertEqual(("planned", "pending"),
                             (persisted.planning_status, persisted.status))

            resource_url = "https://github.com/example/scoped-project-write.git"
            identity_resource_denied = invoke(identity_pat.json()["token"]["token"],
                                             "cli-status-identity.json", "project", "resource", "add",
                                             str(self.project_id), "--url", resource_url)
            self.assertEqual(1, identity_resource_denied.returncode,
                             identity_resource_denied.stdout + identity_resource_denied.stderr)
            self.assertIn("HTTP 404", identity_resource_denied.stderr)

            resource_created = invoke(root_pat.json()["token"]["token"], "cli-status-admin.json",
                                      "project", "resource", "add", str(self.project_id),
                                      "--url", resource_url, "--output", "json")
            self.assertEqual(0, resource_created.returncode,
                             resource_created.stdout + resource_created.stderr)
            created_resource = json.loads(resource_created.stdout)
            self.assertEqual(resource_url, created_resource["url"])
            self.db.expire_all()
            stored_resource = self.db.query(ProjectResource).filter_by(
                project_id=self.project_id, url=resource_url,
            ).one()
            self.assertEqual(created_resource["id"], stored_resource.id)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_list_filters_planning_status_and_orders_by_creation_time(self):
        import datetime
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        contracts = [
            ("created-oldest", "planned", "completed"),
            ("created-second", "in_progress", "pending"),
            ("created-middle", "paused", "running"),
            ("created-fourth", "completed", "error"),
            ("created-newest", "cancelled", "stopped"),
        ]
        base = datetime.datetime(2026, 1, 1, 12, 0, 0)
        existing = self.db.query(Project).filter_by(id=self.project_id).one()
        existing.name, existing.planning_status, existing.status = contracts[0]
        existing.lead_kind, existing.lead_id = "member", "alice"
        existing.created_at = base
        existing.updated_at = base + datetime.timedelta(days=5)
        rows = [existing]
        for offset, (name, planning_status, runtime_status) in enumerate(contracts[1:], start=1):
            rows.append(Project(
                owner_id="alice", workspace_id=1, name=name,
                planning_status=planning_status, status=runtime_status,
                created_at=base + datetime.timedelta(days=offset),
                updated_at=base + datetime.timedelta(days=5 - offset),
            ))
        self.db.add_all(rows[1:])
        self.db.commit()
        expected_ids = {
            planning_status: row.id for row, (_, planning_status, _) in zip(rows, contracts)
        }
        creation_order = [row.id for row in reversed(rows)]

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-list-order", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            def invoke(*args):
                return subprocess.run(
                    [sys.executable, str(cli), *args],
                    env={**os.environ,
                         "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                         "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                         "AGENTFLOW_WORKSPACE_ID": "1",
                         "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "project-list-order.json")},
                    capture_output=True, text=True, check=False, timeout=20,
                )

            all_projects = invoke("project", "list", "--output", "json")
            self.assertEqual(0, all_projects.returncode, all_projects.stdout + all_projects.stderr)
            listed_rows = json.loads(all_projects.stdout)
            self.assertEqual(creation_order, [row["id"] for row in listed_rows])
            runtime_statuses = {row.id: runtime for row, (_, _, runtime) in zip(rows, contracts)}
            self.assertTrue(all(row["status"] == row["planning_status"] for row in listed_rows))
            self.assertEqual(runtime_statuses,
                             {row["id"]: row["runtime_status"] for row in listed_rows})
            table = invoke("project", "list", "--output", "table")
            self.assertEqual(0, table.returncode, table.stdout + table.stderr)
            table_lines = table.stdout.splitlines()
            self.assertEqual("ID  TITLE  STATUS  LEAD  CREATED", table_lines[0])
            self.assertEqual([str(rows[-1].id), contracts[-1][0], contracts[-1][1], "", "2026-01-05"],
                             table_lines[1].split("  "))
            self.assertEqual([str(existing.id), contracts[0][0], contracts[0][1], "member:alice", "2026-01-01"],
                             table_lines[-1].split("  "))
            for planning_status, expected_id in expected_ids.items():
                filtered = invoke("project", "list", "--status", planning_status, "--output", "json")
                self.assertEqual(0, filtered.returncode, filtered.stdout + filtered.stderr)
                self.assertEqual([expected_id], [row["id"] for row in json.loads(filtered.stdout)])
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_list_visibility_and_public_redaction(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.project import Project, ProjectMember
        from models.workspace import Workspace, WorkspaceMember

        private_unshared = Project(owner_id="alice", workspace_id=1, name="Alice private unshared")
        public_project = Project(owner_id="alice", workspace_id=1, name="Alice public project",
                                 visibility="public", lead_kind="member", lead_id="alice")
        self.db.add_all((private_unshared, public_project))
        self.db.flush()
        public_resource = ProjectResource(
            project_id=public_project.id, type="github_repo",
            url="https://github.com/example/private-source.git", ref="main", created_by="alice",
        )
        foreign_workspace = Workspace(
            name="Bob project CLI isolated workspace", slug="bob-project-cli-list-isolated",
            created_by="bob",
        )
        self.db.add(foreign_workspace)
        self.db.flush()
        foreign_project = Project(
            owner_id="bob", workspace_id=foreign_workspace.id,
            name="Foreign workspace project", visibility="private",
        )
        self.db.add_all((
            public_resource,
            ProjectMember(project_id=self.project_id, user_id="bob", added_by="alice"),
        ))
        self.db.add(WorkspaceMember(workspace_id=foreign_workspace.id, user_id="bob", role="member"))
        self.db.add(foreign_project)
        self.db.flush()
        self.db.add(ProjectMember(project_id=foreign_project.id, user_id="alice", added_by="bob"))
        self.db.commit()

        alice = self.client("alice")
        bob = self.client("bob")
        alice_pat = alice.post("/api/auth/tokens", json={"name": "project-cli-list-alice", "scopes": []})
        bob_pat = bob.post("/api/auth/tokens", json={"name": "project-cli-list-bob", "scopes": []})
        self.assertEqual(200, alice_pat.status_code, alice_pat.text)
        self.assertEqual(200, bob_pat.status_code, bob_pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            def invoke(token, config_name):
                return subprocess.run(
                    [sys.executable, str(cli), "project", "list", "--output", "json"],
                    env={**os.environ,
                         "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                         "AGENTFLOW_API_TOKEN": token,
                         "AGENTFLOW_WORKSPACE_ID": "1",
                         "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / config_name)},
                    capture_output=True, text=True, check=False, timeout=20,
                )

            alice_result = invoke(alice_pat.json()["token"]["token"], "project-list-alice.json")
            self.assertEqual(0, alice_result.returncode, alice_result.stdout + alice_result.stderr)
            alice_rows = json.loads(alice_result.stdout)
            self.assertEqual(
                {self.project_id, private_unshared.id, public_project.id},
                {row["id"] for row in alice_rows},
            )
            alice_public = next(row for row in alice_rows if row["id"] == public_project.id)
            self.assertEqual("alice", alice_public["owner_id"])
            self.assertEqual("https://github.com/example/private-source.git",
                             alice_public["resources"][0]["url"])

            bob_result = invoke(bob_pat.json()["token"]["token"], "project-list-bob.json")
            self.assertEqual(0, bob_result.returncode, bob_result.stdout + bob_result.stderr)
            bob_rows = json.loads(bob_result.stdout)
            self.assertEqual(
                {self.project_id, public_project.id},
                {row["id"] for row in bob_rows},
            )
            bob_public = next(row for row in bob_rows if row["id"] == public_project.id)
            for field in ("owner_id", "lead_kind", "lead_id", "agent_id", "workflow_id", "orchestration_id"):
                self.assertNotIn(field, bob_public)
            self.assertEqual(1, len(bob_public["resources"]))
            resource = bob_public["resources"][0]
            self.assertEqual("", resource["url"])
            for field in ("id", "executor_id", "created_by"):
                self.assertNotIn(field, resource)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_list_task_counts_follow_terminal_status_and_task_acl(self):
        import datetime
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.collab import WorkItem
        from models.project import ProjectMember
        from models.task_status import TaskStatusCatalog

        public_project = Project(owner_id="alice", workspace_id=1, name="Public task-count project",
                                 visibility="public")
        private_project = Project(owner_id="alice", workspace_id=1, name="Private task-count project")
        self.db.add_all((public_project, private_project))
        self.db.flush()
        self.db.add_all((
            ProjectMember(project_id=self.project_id, user_id="bob", added_by="alice"),
            TaskStatusCatalog(workspace_id=1, status_key="resolved", name="Resolved",
                              category="closed", is_system=False, position=7),
        ))
        now = datetime.datetime(2026, 11, 30, 7, 0, 0)
        tasks = [
            WorkItem(workspace_id=1, project_id=self.project_id, title="Active task",
                     creator_id="alice", status="todo"),
            WorkItem(workspace_id=1, project_id=self.project_id, title="Completed task",
                     creator_id="alice", status="done"),
            WorkItem(workspace_id=1, project_id=self.project_id, title="Archived resolved task",
                     creator_id="alice", status="resolved", archived_at=now),
            WorkItem(workspace_id=1, project_id=private_project.id, title="Private project task",
                     creator_id="alice", status="done"),
            WorkItem(workspace_id=1, project_id=public_project.id, title="Hidden public-project task",
                     creator_id="alice", status="done"),
            WorkItem(workspace_id=1, project_id=public_project.id, title="Assigned public-project task",
                     creator_id="alice", status="todo", assignee_kind="member", assignee_id="bob"),
        ]
        self.db.add_all(tasks)
        self.db.commit()

        alice = self.client("alice")
        bob = self.client("bob")
        alice_pat = alice.post("/api/auth/tokens", json={"name": "project-task-count-alice", "scopes": []})
        bob_pat = bob.post("/api/auth/tokens", json={"name": "project-task-count-bob", "scopes": []})
        self.assertEqual(200, alice_pat.status_code, alice_pat.text)
        self.assertEqual(200, bob_pat.status_code, bob_pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            def invoke(token, config_name, *project_args):
                command = [sys.executable, str(cli), "project"]
                command.extend(project_args or ("list", "--output", "json"))
                return subprocess.run(
                    command,
                    env={**os.environ,
                         "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                         "AGENTFLOW_API_TOKEN": token,
                         "AGENTFLOW_WORKSPACE_ID": "1",
                         "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / config_name)},
                    capture_output=True, text=True, check=False, timeout=20,
                )

            alice_result = invoke(alice_pat.json()["token"]["token"], "task-count-alice.json")
            self.assertEqual(0, alice_result.returncode, alice_result.stdout + alice_result.stderr)
            alice_rows = {row["id"]: row for row in json.loads(alice_result.stdout)}
            self.assertEqual((3, 2), (alice_rows[self.project_id].get("issue_count"),
                                     alice_rows[self.project_id].get("done_count")))
            self.assertEqual((2, 1), (alice_rows[public_project.id].get("issue_count"),
                                     alice_rows[public_project.id].get("done_count")))
            self.assertEqual((1, 1), (alice_rows[private_project.id].get("issue_count"),
                                     alice_rows[private_project.id].get("done_count")))

            bob_result = invoke(bob_pat.json()["token"]["token"], "task-count-bob.json")
            self.assertEqual(0, bob_result.returncode, bob_result.stdout + bob_result.stderr)
            bob_rows = {row["id"]: row for row in json.loads(bob_result.stdout)}
            self.assertEqual({self.project_id, public_project.id}, set(bob_rows))
            self.assertEqual((3, 2), (bob_rows[self.project_id].get("issue_count"),
                                     bob_rows[self.project_id].get("done_count")))
            self.assertEqual((1, 0), (bob_rows[public_project.id].get("issue_count"),
                                     bob_rows[public_project.id].get("done_count")))

            alice_get = invoke(alice_pat.json()["token"]["token"], "task-count-alice-get.json",
                               "get", str(self.project_id), "--output", "json")
            self.assertEqual(0, alice_get.returncode, alice_get.stdout + alice_get.stderr)
            alice_detail = json.loads(alice_get.stdout)
            self.assertEqual((self.project_id, "Repo project", "planned", "pending", 3, 2), (
                alice_detail["id"], alice_detail["title"], alice_detail["status"],
                alice_detail["runtime_status"], alice_detail["issue_count"], alice_detail["done_count"],
            ))

            alice_update = invoke(
                alice_pat.json()["token"]["token"], "task-count-alice-update.json",
                "update", str(self.project_id), "--title", "Repo project updated", "--output", "json",
            )
            self.assertEqual(0, alice_update.returncode, alice_update.stdout + alice_update.stderr)
            update_row = json.loads(alice_update.stdout)
            self.assertEqual(("Repo project updated", 3, 2), (
                update_row["title"], update_row["issue_count"], update_row["done_count"],
            ))

            bob_get = invoke(bob_pat.json()["token"]["token"], "task-count-bob-get.json",
                             "get", str(public_project.id), "--output", "json")
            self.assertEqual(0, bob_get.returncode, bob_get.stdout + bob_get.stderr)
            bob_detail = json.loads(bob_get.stdout)
            self.assertEqual((1, 0), (bob_detail["issue_count"], bob_detail["done_count"]))
            self.assertNotIn("owner_id", bob_detail)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_list_admin_pat_does_not_bypass_private_project_visibility(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        public_project = Project(owner_id="bob", name="Public admin-list row", visibility="public")
        self.db.add(public_project)
        self.db.commit()
        private_project_id = self.project_id
        public_project_id = public_project.id

        root = self.client("root")
        session_rows = root.get("/api/projects", headers={"X-Workspace-ID": "1"})
        self.assertEqual(200, session_rows.status_code, session_rows.text)
        self.assertEqual({private_project_id, public_project_id}, {
            row["id"] for row in session_rows.json()["projects"]
        })
        admin_pat = root.post("/api/auth/tokens", json={
            "name": "project-list-admin-read", "scopes": ["project:read"],
        })
        self.assertEqual(200, admin_pat.status_code, admin_pat.text)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            result = subprocess.run(
                [sys.executable, str(cli), "project", "list", "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": admin_pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "admin-list-pat.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            cli_rows = json.loads(result.stdout)
            self.assertEqual([public_project_id], [row["id"] for row in cli_rows])
            self.assertEqual("Public admin-list row", cli_rows[0]["title"])
            self.assertNotIn(private_project_id, {row["id"] for row in cli_rows})
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_get_admin_pat_respects_private_visibility_and_hides_missing_ids(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        public_project = Project(owner_id="bob", name="Public get row", visibility="public")
        self.db.add(public_project)
        self.db.commit()
        public_project_id = public_project.id
        missing_project_id = max(self.db.query(Project.id).all())[0] + 1000

        root = self.client("root")
        private_session_get = root.get(
            f"/api/projects/{self.project_id}", headers={"X-Workspace-ID": "1"},
        )
        public_session_get = root.get(
            f"/api/projects/{public_project_id}", headers={"X-Workspace-ID": "1"},
        )
        self.assertEqual(200, private_session_get.status_code, private_session_get.text)
        self.assertEqual(200, public_session_get.status_code, public_session_get.text)
        admin_pat = root.post("/api/auth/tokens", json={
            "name": "project-get-admin-read", "scopes": ["project:read"],
        })
        self.assertEqual(200, admin_pat.status_code, admin_pat.text)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        def invoke(project_id: int, config_name: str):
            return subprocess.run(
                [sys.executable, str(cli), "project", "get", str(project_id), "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": admin_pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / config_name)},
                capture_output=True, text=True, check=False, timeout=20,
            )

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            private_get = invoke(self.project_id, "admin-get-private.json")
            self.assertEqual(1, private_get.returncode, private_get.stdout + private_get.stderr)
            self.assertIn("HTTP 404", private_get.stderr)

            public_get = invoke(public_project_id, "admin-get-public.json")
            self.assertEqual(0, public_get.returncode, public_get.stdout + public_get.stderr)
            public_row = json.loads(public_get.stdout)
            self.assertEqual(public_project_id, public_row["id"])
            self.assertEqual("Public get row", public_row["name"])
            self.assertEqual(("Public get row", "planned", "pending", None, 0, 0, 0), (
                public_row.get("title"), public_row.get("status"), public_row.get("runtime_status"),
                public_row.get("lead_type"), public_row.get("resource_count"),
                public_row.get("issue_count"), public_row.get("done_count"),
            ))
            self.assertNotIn("owner_id", public_row)

            missing_get = invoke(missing_project_id, "admin-get-missing.json")
            self.assertEqual(1, missing_get.returncode, missing_get.stdout + missing_get.stderr)
            self.assertIn("HTTP 404", missing_get.stderr)

            oversized_get = invoke(2**63, "admin-get-oversized.json")
            self.assertEqual(1, oversized_get.returncode, oversized_get.stdout + oversized_get.stderr)
            self.assertIn("HTTP 404", oversized_get.stderr)
            self.assertNotIn("HTTP 500", oversized_get.stderr)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_update_lead_and_execution_context_round_trip(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-lead", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        def invoke(*args):
            return subprocess.run(
                [sys.executable, str(cli), *args],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-project-lead.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            update = invoke("project", "update", str(self.project_id), "--lead", "user:alice",
                            "--description", "CLI_EXECUTION_BRIEF", "--output", "json")
            self.assertEqual(0, update.returncode, update.stdout + update.stderr)
            updated = json.loads(update.stdout)
            self.assertEqual(("member", "alice"), (updated["lead_kind"], updated["lead_id"]))

            self.db.expire_all()
            stored = self.db.query(Project).filter_by(id=self.project_id).one()
            self.assertEqual(("member", "alice", "CLI_EXECUTION_BRIEF"),
                             (stored.lead_kind, stored.lead_id, stored.description))
            from services.chat_service import _project_context
            context = _project_context(self.db, self.project_id, "alice")
            self.assertIn("项目描述：CLI_EXECUTION_BRIEF", context)

            clear = invoke("project", "update", str(self.project_id), "--clear-lead", "--output", "json")
            self.assertEqual(0, clear.returncode, clear.stdout + clear.stderr)
            cleared = json.loads(clear.stdout)
            self.assertIsNone(cleared["lead_kind"])
            self.assertIsNone(cleared["lead_id"])
            self.db.expire_all()
            stored = self.db.query(Project).filter_by(id=self.project_id).one()
            self.assertIsNone(stored.lead_kind)
            self.assertIsNone(stored.lead_id)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_update_lead_display_names_round_trip(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.agent import Agent

        user_data = json.loads(Path(self.users_file).read_text(encoding="utf-8"))
        next(user for user in user_data["users"] if user["id"] == "alice")["name"] = "Alice Owner"
        Path(self.users_file).write_text(json.dumps(user_data, ensure_ascii=False), encoding="utf-8")
        agent = Agent(owner_id="alice", name="Release Agent", runtime="codex", status="standby",
                      model_provider="openai", model_name="gpt-6-luna", api_key_encrypted="")
        self.db.add(agent)
        self.db.commit()
        agent_id = agent.id

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-lead-name", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        def invoke(*args):
            return subprocess.run(
                [sys.executable, str(cli), *args],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-project-lead-name.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            member_update = invoke("project", "update", str(self.project_id), "--lead", "Alice Owner", "--output", "json")
            self.assertEqual(0, member_update.returncode, member_update.stdout + member_update.stderr)
            self.assertEqual(("member", "alice"),
                             (json.loads(member_update.stdout)["lead_kind"], json.loads(member_update.stdout)["lead_id"]))

            agent_update = invoke("project", "update", str(self.project_id), "--lead", "Release", "--output", "json")
            self.assertEqual(0, agent_update.returncode, agent_update.stdout + agent_update.stderr)
            self.assertEqual(("agent", str(agent_id)),
                             (json.loads(agent_update.stdout)["lead_kind"], json.loads(agent_update.stdout)["lead_id"]))

            self.db.expire_all()
            stored = self.db.query(Project).filter_by(id=self.project_id).one()
            self.assertEqual(("agent", str(agent_id)), (stored.lead_kind, stored.lead_id))
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_create_lead_display_names_and_fail_closed(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.agent import Agent
        from models.memory_space import MemorySpace

        users_path = Path(self.users_file)
        users_data = json.loads(users_path.read_text(encoding="utf-8"))
        users_by_id = {user["id"]: user for user in users_data["users"]}
        users_by_id["alice"]["name"] = "Alice Owner"
        users_by_id["bob"]["name"] = "Review Owner"
        users_path.write_text(json.dumps(users_data, ensure_ascii=False), encoding="utf-8")

        release_agent = Agent(owner_id="alice", name="Release Agent", runtime="codex", status="standby",
                              model_provider="openai", model_name="gpt-6-luna", api_key_encrypted="")
        ambiguous_agent = Agent(owner_id="alice", name="Review Owner", runtime="codex", status="standby",
                                model_provider="openai", model_name="gpt-6-luna", api_key_encrypted="")
        self.db.add_all([release_agent, ambiguous_agent])
        self.db.commit()
        project_count_before = self.db.query(Project).count()
        memory_space_count_before = self.db.query(MemorySpace).count()

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-create-lead", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        def invoke(*args):
            return subprocess.run(
                [sys.executable, str(cli), *args],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-project-create-lead.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            member_create = invoke("project", "create", "--title", "Member lead project",
                                   "--lead", "Alice Owner", "--output", "json")
            self.assertEqual(0, member_create.returncode, member_create.stdout + member_create.stderr)
            member_project = json.loads(member_create.stdout)
            self.assertEqual(("member", "alice"),
                             (member_project["lead_kind"], member_project["lead_id"]))

            agent_create = invoke("project", "create", "--title", "Agent lead project",
                                  "--lead", "Release", "--output", "json")
            self.assertEqual(0, agent_create.returncode, agent_create.stdout + agent_create.stderr)
            agent_project = json.loads(agent_create.stdout)
            self.assertEqual(("agent", str(release_agent.id)),
                             (agent_project["lead_kind"], agent_project["lead_id"]))

            ambiguous_create = invoke("project", "create", "--title", "Must not exist ambiguous",
                                      "--lead", "Review Owner", "--output", "json")
            self.assertEqual(1, ambiguous_create.returncode, ambiguous_create.stdout + ambiguous_create.stderr)
            self.assertIn("匹配多个", ambiguous_create.stderr)
            self.assertIn("member:bob", ambiguous_create.stderr)
            self.assertIn(f"agent:{ambiguous_agent.id}", ambiguous_create.stderr)

            missing_create = invoke("project", "create", "--title", "Must not exist missing",
                                    "--lead", "No Such Lead", "--output", "json")
            self.assertEqual(1, missing_create.returncode, missing_create.stdout + missing_create.stderr)
            self.assertIn("未匹配到", missing_create.stderr)

            self.db.expire_all()
            member_id = member_project["id"]
            agent_id = agent_project["id"]
            stored_projects = self.db.query(Project).filter(Project.id.in_([member_id, agent_id])).all()
            self.assertEqual(2, len(stored_projects))
            self.assertEqual({
                member_id: ("member", "alice"),
                agent_id: ("agent", str(release_agent.id)),
            }, {row.id: (row.lead_kind, row.lead_id) for row in stored_projects})
            self.assertEqual(2, self.db.query(MemorySpace).filter(
                MemorySpace.project_id.in_([member_id, agent_id]),
            ).count())
            self.assertEqual(project_count_before + 2, self.db.query(Project).count())
            self.assertEqual(memory_space_count_before + 2, self.db.query(MemorySpace).count())
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_create_invalid_bundled_repository_rolls_back_every_row(self):
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.memory_space import MemorySpace

        project_name = "CLI invalid bundled repository rollback"
        project_count_before = self.db.query(Project).count()
        memory_space_count_before = self.db.query(MemorySpace).count()
        resource_count_before = self.db.query(ProjectResource).count()
        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-create-invalid-resource", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            result = subprocess.run(
                [sys.executable, str(cli), "project", "create", "--title", project_name,
                 "--repo", "https://github.com/example/valid.git",
                 "--repo", "ftp://example.com/not-git", "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-project-create-invalid-resource.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertIn("HTTP 400", result.stderr)

            self.db.expire_all()
            self.assertEqual(project_count_before, self.db.query(Project).count())
            self.assertEqual(memory_space_count_before, self.db.query(MemorySpace).count())
            self.assertEqual(resource_count_before, self.db.query(ProjectResource).count())
            self.assertIsNone(self.db.query(Project).filter_by(name=project_name).first())
            self.assertIsNone(self.db.query(MemorySpace).filter_by(name=f"{project_name} 记忆空间").first())
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_create_dates_round_trip_and_invalid_date_creates_nothing(self):
        import json
        import os
        from datetime import date
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.memory_space import MemorySpace

        project_count_before = self.db.query(Project).count()
        memory_space_count_before = self.db.query(MemorySpace).count()
        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-create-dates", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        config_path = str(Path(self.tmp.name) / "cli-project-create-dates.json")

        def invoke(*args):
            return subprocess.run(
                [sys.executable, str(cli), *args],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": config_path},
                capture_output=True, text=True, check=False, timeout=20,
            )

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            created = invoke("project", "create", "--title", "CLI create date fields",
                             "--start-date", "2026-12-01", "--due-date", "2026-12-31",
                             "--output", "json")
            self.assertEqual(0, created.returncode, created.stdout + created.stderr)
            created_row = json.loads(created.stdout)
            project_id = created_row["id"]
            self.assertEqual(("CLI create date fields", "CLI create date fields", "planned", "pending", 0, 0, 0), (
                created_row.get("title"), created_row.get("name"), created_row.get("status"),
                created_row.get("runtime_status"), created_row.get("issue_count"),
                created_row.get("done_count"), created_row.get("resource_count"),
            ))
            self.assertEqual(("2026-12-01", "2026-12-31"),
                             (created_row["start_date"], created_row["due_date"]))

            fetched = invoke("project", "get", str(project_id), "--output", "json")
            self.assertEqual(0, fetched.returncode, fetched.stdout + fetched.stderr)
            self.assertEqual(("2026-12-01", "2026-12-31"),
                             (json.loads(fetched.stdout)["start_date"], json.loads(fetched.stdout)["due_date"]))

            self.db.expire_all()
            stored = self.db.query(Project).filter_by(id=project_id).one()
            self.assertEqual((date(2026, 12, 1), date(2026, 12, 31)),
                             (stored.start_date, stored.due_date))

            invalid = invoke("project", "create", "--title", "Invalid CLI create date",
                             "--start-date", "2026-12-01", "--due-date", "2026-02-30", "--output", "json")
            self.assertEqual(1, invalid.returncode, invalid.stdout + invalid.stderr)
            self.assertIn("HTTP 400", invalid.stderr)
            self.db.expire_all()
            self.assertEqual(project_count_before + 1, self.db.query(Project).count())
            self.assertEqual(memory_space_count_before + 1, self.db.query(MemorySpace).count())
            self.assertIsNone(self.db.query(Project).filter_by(name="Invalid CLI create date").first())
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_create_rejects_workspace_without_membership(self):
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.memory_space import MemorySpace
        from models.project import ProjectMember
        from models.workspace import Workspace, WorkspaceMember

        workspace = Workspace(name="Bob private workspace", slug="bob-project-cli-private",
                              created_by="bob")
        self.db.add(workspace)
        self.db.flush()
        workspace_id = workspace.id
        self.db.add(WorkspaceMember(workspace_id=workspace_id, user_id="bob", role="member"))
        self.db.commit()
        self.assertIsNone(self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="alice",
        ).first())

        project_count_before = self.db.query(Project).count()
        memory_space_count_before = self.db.query(MemorySpace).count()
        resource_count_before = self.db.query(ProjectResource).count()
        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-create-nonmember-workspace", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        project_name = "Must not create in Bob workspace"
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            result = subprocess.run(
                [sys.executable, str(cli), "project", "create", "--workspace-id", str(workspace_id),
                 "--title", project_name, "--repo", "https://github.com/example/private.git", "--output", "json"],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": str(workspace_id),
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "cli-project-nonmember-workspace.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertIn("HTTP 404", result.stderr)

            self.db.expire_all()
            self.assertEqual(project_count_before, self.db.query(Project).count())
            self.assertEqual(memory_space_count_before, self.db.query(MemorySpace).count())
            self.assertEqual(resource_count_before, self.db.query(ProjectResource).count())
            self.assertIsNone(self.db.query(Project).filter_by(name=project_name).first())
            self.assertIsNone(self.db.query(MemorySpace).filter_by(name=f"{project_name} 记忆空间").first())
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_create_commit_failure_rolls_back_bundle_and_events(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from sqlalchemy.orm import Session as OrmSession
        from unittest.mock import patch
        from models.declarative import ChangeLog
        from models.memory_space import MemorySpace
        from models.project import Project
        from models.project_resource import ProjectResource

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={
            "name": "project-cli-create-commit-failure", "scopes": [],
        })
        self.assertEqual(200, pat.status_code, pat.text)
        before = {
            "projects": self.db.query(Project).count(),
            "memory_spaces": self.db.query(MemorySpace).count(),
            "resources": self.db.query(ProjectResource).count(),
            "project_events": self.db.query(ChangeLog).filter_by(resource_type="project").count(),
        }
        project_name = "CLI create commit rollback bundle"

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="critical", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            real_commit = OrmSession.commit

            def fail_project_commit(session):
                # The route has already flushed Project, MemorySpace, resources and events.
                if session.query(Project.id).filter_by(name=project_name).first():
                    session.flush()
                    raise RuntimeError("injected project commit failure")
                return real_commit(session)

            with patch.object(OrmSession, "commit", fail_project_commit):
                result = subprocess.run(
                    [sys.executable, str(cli), "project", "create", "--title", project_name,
                     "--repo", "https://github.com/example/rollback-one.git",
                     "--repo", "https://github.com/example/rollback-two.git", "--output", "json"],
                    env={**os.environ,
                         "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                         "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                         "AGENTFLOW_WORKSPACE_ID": "1",
                         "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "create-commit-failure.json")},
                    capture_output=True, text=True, check=False, timeout=20,
                )

            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertIn("HTTP 500", result.stderr)

            verify = self.Session()
            try:
                self.assertEqual(before, {
                    "projects": verify.query(Project).count(),
                    "memory_spaces": verify.query(MemorySpace).count(),
                    "resources": verify.query(ProjectResource).count(),
                    "project_events": verify.query(ChangeLog).filter_by(resource_type="project").count(),
                })
                self.assertIsNone(verify.query(Project).filter_by(name=project_name).first())
                self.assertIsNone(verify.query(MemorySpace).filter_by(
                    name=f"{project_name} 记忆空间",
                ).first())
            finally:
                verify.close()
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_delete_retains_history_and_cleans_project_data(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        import config
        from models.agent import Agent
        from models.collab import WorkItem
        from models.conversation import Conversation
        from models.memory_space import (MemorySpace, MemorySpaceDocument, MemorySpaceDocumentChunk,
                                         MemorySpaceEntry)
        from models.project import ProjectMember
        from routes import projects_api

        project = self.db.query(Project).filter_by(id=self.project_id).one()
        space = MemorySpace(project_id=project.id, owner_id="alice", name="Delete lifecycle memory",
                            description="memory belonging to the project", visibility="private")
        agent = Agent(owner_id="alice", name="Delete lifecycle agent", runtime="codex", status="standby",
                      model_provider="openai", model_name="gpt-6-luna", api_key_encrypted="")
        self.db.add_all([space, agent])
        self.db.flush()
        upload_root = Path(self.tmp.name) / "project-delete-memory-files"
        memory_directory = upload_root / str(space.id)
        memory_directory.mkdir(parents=True)
        document_path = memory_directory / "delete-checklist.md"
        document_path.write_text("retain audit notes only while project exists", encoding="utf-8")
        entry = MemorySpaceEntry(memory_space_id=space.id, owner_id="alice", title="Release note",
                                 content="Project memory is project-scoped.")
        document = MemorySpaceDocument(
            memory_space_id=space.id, owner_id="alice", name="Delete checklist",
            filename="delete-checklist.md", extension="md", file_path=str(document_path),
            size_bytes=document_path.stat().st_size, status="indexed", chunk_count=1,
        )
        task = WorkItem(workspace_id=project.workspace_id, project_id=project.id,
                        title="Keep task history", creator_id="alice")
        conversation = Conversation(agent_id=agent.id, owner_id="alice", workspace_id=project.workspace_id,
                                    project_id=project.id, title="Keep conversation history")
        resource = ProjectResource(project_id=project.id, type="github_repo",
                                   url="https://github.com/example/delete-lifecycle.git", ref="main",
                                   created_by="alice")
        self.db.add_all([entry, document, task, conversation, resource,
                         ProjectMember(project_id=project.id, user_id="bob", added_by="alice")])
        self.db.flush()
        chunk = MemorySpaceDocumentChunk(document_id=document.id, memory_space_id=space.id,
                                         chunk_index=0, content="checklist content")
        self.db.add(chunk)
        self.db.commit()
        project_id = project.id
        space_id, entry_id, document_id, chunk_id = space.id, entry.id, document.id, chunk.id
        task_id, conversation_id, resource_id, agent_id = task.id, conversation.id, resource.id, agent.id

        alice = self.client("alice")
        alice_pat = alice.post("/api/auth/tokens", json={"name": "project-cli-delete-owner", "scopes": []})
        self.assertEqual(200, alice_pat.status_code, alice_pat.text)
        bob = self.client("bob")
        bob_pat = bob.post("/api/auth/tokens", json={"name": "project-cli-delete-member", "scopes": []})
        self.assertEqual(200, bob_pat.status_code, bob_pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        def invoke(token, config_name):
            return subprocess.run(
                [sys.executable, str(cli), "project", "delete", str(project_id)],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": token,
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / config_name)},
                capture_output=True, text=True, check=False, timeout=20,
            )

        memory_root_patch = patch.object(projects_api, "_MEMORY_UPLOAD_ROOT", str(upload_root))
        config_root_patch = patch.object(config, "MEMORY_UPLOAD_ROOT", str(upload_root))
        memory_root_patch.start()
        config_root_patch.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            denied = invoke(bob_pat.json()["token"]["token"], "cli-project-delete-member.json")
            self.assertEqual(1, denied.returncode, denied.stdout + denied.stderr)
            self.assertIn("HTTP 403", denied.stderr)
            self.db.expire_all()
            self.assertIsNotNone(self.db.get(Project, project_id))
            self.assertEqual(project_id, self.db.get(WorkItem, task_id).project_id)
            self.assertEqual(project_id, self.db.get(Conversation, conversation_id).project_id)
            self.assertIsNotNone(self.db.get(ProjectResource, resource_id))
            self.assertTrue(document_path.is_file())

            deleted = invoke(alice_pat.json()["token"]["token"], "cli-project-delete-owner.json")
            self.assertEqual(0, deleted.returncode, deleted.stdout + deleted.stderr)
            self.assertIn("已删除", deleted.stdout)
            self.db.expire_all()
            self.assertIsNone(self.db.get(Project, project_id))
            self.assertIsNone(self.db.get(ProjectResource, resource_id))
            self.assertIsNone(self.db.get(MemorySpace, space_id))
            self.assertIsNone(self.db.get(MemorySpaceEntry, entry_id))
            self.assertIsNone(self.db.get(MemorySpaceDocument, document_id))
            self.assertIsNone(self.db.get(MemorySpaceDocumentChunk, chunk_id))
            self.assertIsNone(self.db.query(ProjectMember).filter_by(
                project_id=project_id, user_id="bob",
            ).first())
            self.assertFalse(document_path.exists())

            retained_task = self.db.get(WorkItem, task_id)
            retained_conversation = self.db.get(Conversation, conversation_id)
            self.assertIsNotNone(retained_task)
            self.assertIsNotNone(retained_conversation)
            self.assertEqual((None, "Keep task history"), (retained_task.project_id, retained_task.title))
            self.assertEqual((None, "Keep conversation history"),
                             (retained_conversation.project_id, retained_conversation.title))
            self.assertIsNotNone(self.db.get(Agent, agent_id))
        finally:
            config_root_patch.stop()
            memory_root_patch.stop()
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_delete_denies_public_viewer_and_cross_workspace_identity(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.memory_space import MemorySpace
        from models.project import ProjectMember
        from models.workspace import Workspace, WorkspaceMember

        public_project = self.db.query(Project).filter_by(id=self.project_id).one()
        public_project.visibility = "public"
        public_project.lead_kind = "member"
        public_project.lead_id = "alice"
        public_space = MemorySpace(project_id=public_project.id, owner_id="alice",
                                   name="Public project memory", description="public project", visibility="public")
        public_resource = ProjectResource(
            project_id=public_project.id, type="github_repo",
            url="https://github.com/example/public-delete-guard.git", ref="main", created_by="alice",
        )
        public_local_resource = ProjectResource(
            project_id=public_project.id, type="local_directory",
            url="/srv/alice/private-source", ref="main", created_by="alice",
            executor_id="executor-private-id",
        )

        other_workspace = Workspace(name="Bob delete scope", slug="bob-delete-scope", created_by="bob")
        self.db.add(other_workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=other_workspace.id, user_id="bob", role="member"))
        foreign_project = Project(owner_id="bob", workspace_id=other_workspace.id,
                                  name="Cross-workspace delete target", visibility="private")
        self.db.add_all([public_space, public_resource, public_local_resource, foreign_project])
        self.db.flush()
        foreign_space = MemorySpace(project_id=foreign_project.id, owner_id="bob",
                                    name="Foreign project memory", description="private", visibility="private")
        foreign_resource = ProjectResource(
            project_id=foreign_project.id, type="github_repo",
            url="https://github.com/example/foreign-delete-guard.git", ref="main", created_by="bob",
        )
        self.db.add_all([foreign_space, foreign_resource])
        self.db.commit()
        public_project_id, foreign_project_id = public_project.id, foreign_project.id
        public_resource_id = public_resource.id
        public_local_resource_id = public_local_resource.id
        foreign_resource_id = foreign_resource.id
        public_space_id, foreign_space_id = public_space.id, foreign_space.id
        self.assertIsNone(self.db.query(ProjectMember).filter_by(
            project_id=public_project_id, user_id="bob",
        ).first())

        alice = self.client("alice")
        bob = self.client("bob")
        alice_pat = alice.post("/api/auth/tokens", json={"name": "project-delete-cross-workspace", "scopes": []})
        bob_pat = bob.post("/api/auth/tokens", json={"name": "project-delete-public-viewer", "scopes": []})
        self.assertEqual(200, alice_pat.status_code, alice_pat.text)
        self.assertEqual(200, bob_pat.status_code, bob_pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        def invoke(token, config_name, *args):
            return subprocess.run(
                [sys.executable, str(cli), *args],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": token,
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / config_name)},
                capture_output=True, text=True, check=False, timeout=20,
            )

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            public_detail = invoke(bob_pat.json()["token"]["token"], "cli-public-project-reader.json",
                                  "project", "get", str(public_project_id), "--output", "json")
            self.assertEqual(0, public_detail.returncode, public_detail.stdout + public_detail.stderr)
            detail = json.loads(public_detail.stdout)
            self.assertEqual((public_project_id, "public"), (detail["id"], detail["visibility"]))
            for field in ("owner_id", "lead_kind", "lead_id", "agent_id", "workflow_id",
                          "orchestration_id"):
                self.assertNotIn(field, detail)
            self.assertIsInstance(detail["memory_space"], dict)
            self.assertNotIn("owner_id", detail["memory_space"])
            resources_by_type = {resource["type"]: resource for resource in detail["resources"]}
            self.assertEqual({"github_repo", "local_directory"}, set(resources_by_type))
            for resource in resources_by_type.values():
                self.assertEqual("", resource["url"])
                for field in ("id", "executor_id", "created_by"):
                    self.assertNotIn(field, resource)
            self.assertTrue(resources_by_type["local_directory"]["path_configured"])
            self.assertNotIn("/srv/alice/private-source", public_detail.stdout)
            self.assertNotIn("executor-private-id", public_detail.stdout)

            foreign_get = invoke(alice_pat.json()["token"]["token"], "cli-cross-workspace-project-get.json",
                                 "project", "get", str(foreign_project_id), "--output", "json")
            self.assertEqual(1, foreign_get.returncode, foreign_get.stdout + foreign_get.stderr)
            self.assertIn("HTTP 404", foreign_get.stderr)
            public_delete = invoke(bob_pat.json()["token"]["token"], "cli-public-project-delete.json",
                                   "project", "delete", str(public_project_id))
            self.assertEqual(1, public_delete.returncode, public_delete.stdout + public_delete.stderr)
            self.assertIn("HTTP 403", public_delete.stderr)

            foreign_delete = invoke(alice_pat.json()["token"]["token"], "cli-cross-workspace-project-delete.json",
                                    "project", "delete", str(foreign_project_id))
            self.assertEqual(1, foreign_delete.returncode, foreign_delete.stdout + foreign_delete.stderr)
            self.assertIn("HTTP 404", foreign_delete.stderr)

            self.db.expire_all()
            self.assertIsNotNone(self.db.get(Project, public_project_id))
            self.assertIsNotNone(self.db.get(Project, foreign_project_id))
            self.assertIsNotNone(self.db.get(ProjectResource, public_resource_id))
            self.assertIsNotNone(self.db.get(ProjectResource, public_local_resource_id))
            self.assertIsNotNone(self.db.get(ProjectResource, foreign_resource_id))
            self.assertIsNotNone(self.db.get(MemorySpace, public_space_id))
            self.assertIsNotNone(self.db.get(MemorySpace, foreign_space_id))
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_delete_allows_scoped_admin_and_preserves_unrelated_project(self):
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.memory_space import MemorySpace

        target = self.db.query(Project).filter_by(id=self.project_id).one()
        target_space = MemorySpace(
            project_id=target.id, owner_id="alice", name="Target memory",
            description="target only", visibility="private",
        )
        target_resource = ProjectResource(
            project_id=target.id, type="github_repo",
            url="https://github.com/example/admin-delete-target.git", ref="main", created_by="alice",
        )
        unrelated = Project(owner_id="bob", name="Unrelated project", visibility="private")
        self.db.add_all([target_space, target_resource, unrelated])
        self.db.flush()
        unrelated_space = MemorySpace(
            project_id=unrelated.id, owner_id="bob", name="Unrelated memory",
            description="must remain", visibility="private",
        )
        unrelated_resource = ProjectResource(
            project_id=unrelated.id, type="github_repo",
            url="https://github.com/example/admin-delete-unrelated.git", ref="main", created_by="bob",
        )
        self.db.add_all([unrelated_space, unrelated_resource])
        self.db.commit()
        target_id, unrelated_id = target.id, unrelated.id
        target_space_id, unrelated_space_id = target_space.id, unrelated_space.id
        target_resource_id, unrelated_resource_id = target_resource.id, unrelated_resource.id

        root = self.client("root")
        identity_pat = root.post("/api/auth/tokens", json={
            "name": "project-delete-admin-identity", "scopes": [],
        })
        delete_pat = root.post("/api/auth/tokens", json={
            "name": "project-delete-admin-scoped", "scopes": ["project:delete"],
        })
        self.assertEqual(200, identity_pat.status_code, identity_pat.text)
        self.assertEqual(200, delete_pat.status_code, delete_pat.text)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        def invoke(token, config_name):
            return subprocess.run(
                [sys.executable, str(cli), "project", "delete", str(target_id)],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": token,
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / config_name)},
                capture_output=True, text=True, check=False, timeout=20,
            )

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            identity_delete = invoke(identity_pat.json()["token"]["token"], "admin-identity-delete.json")
            self.assertEqual(1, identity_delete.returncode, identity_delete.stdout + identity_delete.stderr)
            self.assertIn("HTTP 403", identity_delete.stderr)
            self.db.expire_all()
            self.assertIsNotNone(self.db.get(Project, target_id))
            self.assertIsNotNone(self.db.get(ProjectResource, target_resource_id))
            self.assertIsNotNone(self.db.get(MemorySpace, target_space_id))

            scoped_delete = invoke(delete_pat.json()["token"]["token"], "admin-scoped-delete.json")
            self.assertEqual(0, scoped_delete.returncode, scoped_delete.stdout + scoped_delete.stderr)
            self.assertIn("已删除", scoped_delete.stdout)
            self.db.expire_all()
            self.assertIsNone(self.db.get(Project, target_id))
            self.assertIsNone(self.db.get(ProjectResource, target_resource_id))
            self.assertIsNone(self.db.get(MemorySpace, target_space_id))
            retained = self.db.get(Project, unrelated_id)
            self.assertIsNotNone(retained)
            self.assertEqual("Unrelated project", retained.name)
            self.assertIsNotNone(self.db.get(ProjectResource, unrelated_resource_id))
            retained_space = self.db.get(MemorySpace, unrelated_space_id)
            self.assertIsNotNone(retained_space)
            self.assertEqual("Unrelated memory", retained_space.name)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_delete_retries_memory_unlink_via_durable_cleanup_intent(self):
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        import config
        from models.memory_space import MemorySpace, MemorySpaceDocument
        from models.workspace_file_cleanup import WorkspaceFileCleanup
        from routes import projects_api
        from services.workspace_file_cleanup import process_pending_cleanup

        project = self.db.query(Project).filter_by(id=self.project_id).one()
        space = MemorySpace(
            project_id=project.id, owner_id="alice", name="Unlink failure memory",
            description="cleanup error fixture", visibility="private",
        )
        self.db.add(space)
        self.db.flush()
        upload_root = Path(self.tmp.name) / "project-delete-unlink-failure"
        memory_directory = upload_root / str(space.id)
        memory_directory.mkdir(parents=True)
        document_path = memory_directory / "retained-on-failure.md"
        document_path.write_text("test cleanup failure", encoding="utf-8")
        document = MemorySpaceDocument(
            memory_space_id=space.id, owner_id="alice", name="Cleanup failure document",
            filename=document_path.name, extension="md", file_path=str(document_path),
            size_bytes=document_path.stat().st_size, status="indexed", chunk_count=0,
        )
        self.db.add(document)
        self.db.commit()
        project_id, space_id, document_id = project.id, space.id, document.id

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-cli-delete-durable-cleanup", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        invoke = lambda: subprocess.run(
            [sys.executable, str(cli), "project", "delete", str(project_id)],
            env={**os.environ,
                 "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                 "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                 "AGENTFLOW_WORKSPACE_ID": "1",
                 "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "durable-cleanup-cli.json")},
            capture_output=True, text=True, check=False, timeout=20,
        )

        memory_root_patch = patch.object(projects_api, "_MEMORY_UPLOAD_ROOT", str(upload_root))
        config_root_patch = patch.object(config, "MEMORY_UPLOAD_ROOT", str(upload_root))
        memory_root_patch.start()
        config_root_patch.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            with patch("routes.projects_api.os.unlink",
                       side_effect=OSError("simulated unlink failure")) as unlink_mock:
                deleted = invoke()
                self.assertEqual(0, deleted.returncode, deleted.stdout + deleted.stderr)
                self.assertIn("已删除", deleted.stdout)
                unlink_mock.assert_called_once_with(str(document_path))

            self.db.expire_all()
            self.assertIsNone(self.db.get(Project, project_id))
            self.assertIsNone(self.db.get(MemorySpace, space_id))
            self.assertIsNone(self.db.get(MemorySpaceDocument, document_id))
            self.assertTrue(document_path.is_file())
            queued = self.db.query(WorkspaceFileCleanup).filter_by(
                memory_space_id=space_id, file_path=str(document_path),
            ).one()
            self.assertEqual("pending", queued.status)
            self.assertEqual(1, queued.attempts)
            self.assertIn("simulated unlink failure", queued.last_error)

            self.assertEqual(1, process_pending_cleanup(self.db))
            self.assertFalse(document_path.exists())
            self.db.expire_all()
            self.assertIsNone(self.db.get(WorkspaceFileCleanup, queued.id))
        finally:
            config_root_patch.stop()
            memory_root_patch.stop()
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_delete_clears_only_deleted_project_view_preferences(self):
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn
        from models.project import Project, ProjectMember
        from models.task_view_preference import TaskViewPreference

        target = self.db.query(Project).filter_by(id=self.project_id).one()
        other = Project(owner_id="bob", name="Other preference project", visibility="private")
        self.db.add(other)
        self.db.flush()
        self.db.add(ProjectMember(project_id=other.id, user_id="alice", added_by="bob"))
        target_id, other_id = target.id, other.id
        workspace_id = target.workspace_id
        target_pref = TaskViewPreference(
            workspace_id=workspace_id, user_id="alice", scope_type="project",
            scope_id=str(target_id), prefs_json='{"order":["builtin:all"]}',
        )
        other_pref = TaskViewPreference(
            workspace_id=workspace_id, user_id="alice", scope_type="project",
            scope_id=str(other_id), prefs_json='{"hidden":["builtin:done"]}',
        )
        workspace_pref = TaskViewPreference(
            workspace_id=workspace_id, user_id="alice", scope_type="workspace",
            scope_id=str(workspace_id), prefs_json='{"order":["builtin:assigned"]}',
        )
        personal_pref = TaskViewPreference(
            workspace_id=workspace_id, user_id="alice", scope_type="my",
            scope_id="alice", prefs_json='{"hidden":["builtin:mine"]}',
        )
        self.db.add_all([target_pref, other_pref, workspace_pref, personal_pref])
        self.db.commit()

        alice = self.client("alice")
        pat = alice.post("/api/auth/tokens", json={"name": "project-delete-view-preference", "scopes": []})
        self.assertEqual(200, pat.status_code, pat.text)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
        deleted = None
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")
            deleted = subprocess.run(
                [sys.executable, str(cli), "project", "delete", str(target_id)],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": pat.json()["token"]["token"],
                     "AGENTFLOW_WORKSPACE_ID": str(workspace_id),
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / "delete-view-preference-cli.json")},
                capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(0, deleted.returncode, deleted.stdout + deleted.stderr)
            self.assertIn("已删除", deleted.stdout)
            self.db.expire_all()
            self.assertIsNone(self.db.get(TaskViewPreference, (
                workspace_id, "alice", "project", str(target_id),
            )))
            self.assertEqual('{"hidden":["builtin:done"]}', self.db.get(TaskViewPreference, (
                workspace_id, "alice", "project", str(other_id),
            )).prefs_json)
            self.assertEqual('{"order":["builtin:assigned"]}', self.db.get(TaskViewPreference, (
                workspace_id, "alice", "workspace", str(workspace_id),
            )).prefs_json)
            self.assertEqual('{"hidden":["builtin:mine"]}', self.db.get(TaskViewPreference, (
                workspace_id, "alice", "my", "alice",
            )).prefs_json)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_cli_public_write_is_denied_and_same_value_update_is_audited(self):
        import json
        import os
        from pathlib import Path
        import socket
        import subprocess
        import sys
        import threading
        import time
        import uvicorn

        from models.user import AuditLog

        project = self.db.query(Project).filter_by(id=self.project_id).one()
        project.visibility = "public"
        self.db.commit()
        original_name = project.name
        original_updated_at = project.updated_at
        audit_before = self.db.query(AuditLog).filter_by(action="project.update").count()
        alice = self.client("alice")
        bob = self.client("bob")
        alice_pat = alice.post("/api/auth/tokens", json={"name": "project-cli-owner-audit", "scopes": []})
        bob_pat = bob.post("/api/auth/tokens", json={"name": "project-cli-public-viewer", "scopes": []})
        self.assertEqual(200, alice_pat.status_code, alice_pat.text)
        self.assertEqual(200, bob_pat.status_code, bob_pat.text)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        cli = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"

        def invoke(token, config_name, *args):
            return subprocess.run(
                [sys.executable, str(cli), *args],
                env={**os.environ,
                     "AGENTFLOW_API_URL": f"http://127.0.0.1:{port}",
                     "AGENTFLOW_API_TOKEN": token,
                     "AGENTFLOW_WORKSPACE_ID": "1",
                     "AGENTFLOW_CLI_CONFIG": str(Path(self.tmp.name) / config_name)},
                capture_output=True, text=True, check=False, timeout=20,
            )

        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started, "AgentFlow HTTP server did not start")

            public_update = invoke(bob_pat.json()["token"]["token"], "cli-public-viewer.json",
                                   "project", "update", str(self.project_id), "--status", "completed")
            self.assertEqual(1, public_update.returncode, public_update.stdout + public_update.stderr)
            self.assertIn("HTTP 404", public_update.stderr)
            self.db.expire_all()
            unchanged = self.db.query(Project).filter_by(id=self.project_id).one()
            self.assertEqual((original_name, "planned", original_updated_at),
                             (unchanged.name, unchanged.planning_status, unchanged.updated_at))
            self.assertEqual(audit_before,
                             self.db.query(AuditLog).filter_by(action="project.update").count())

            same_value = invoke(alice_pat.json()["token"]["token"], "cli-owner-audit.json",
                                "project", "update", str(self.project_id), "--title", original_name,
                                "--output", "json")
            self.assertEqual(0, same_value.returncode, same_value.stdout + same_value.stderr)
            self.assertEqual(original_name, json.loads(same_value.stdout)["name"])
            self.db.expire_all()
            updated = self.db.query(Project).filter_by(id=self.project_id).one()
            self.assertEqual(original_name, updated.name)
            self.assertGreater(updated.updated_at, original_updated_at)
            audit = self.db.query(AuditLog).filter_by(
                action="project.update", target=original_name, target_type="project",
            ).order_by(AuditLog.id.desc()).first()
            self.assertIsNotNone(audit)
            self.assertEqual("alice", audit.user_id)
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_project_update_change_event_commits_with_project_state(self):
        import json
        from models.declarative import ChangeLog
        from services import declarative

        alice = self.client("alice")
        updated = alice.put(f"/api/projects/{self.project_id}", json={
            "planning_status": "paused",
        })
        self.assertEqual(200, updated.status_code, updated.text)
        event = self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(self.project_id), action="update",
        ).one()
        self.assertEqual("alice", event.actor)
        self.assertEqual({"project_id": self.project_id}, json.loads(event.payload_json))

        with patch.object(declarative, "append_change", side_effect=RuntimeError("change log unavailable")):
            with self.assertRaises(RuntimeError):
                alice.put(f"/api/projects/{self.project_id}", json={
                    "planning_status": "completed",
                })
        self.db.expire_all()
        persisted = self.db.query(Project).filter_by(id=self.project_id).one()
        self.assertEqual("paused", persisted.planning_status)
        self.assertEqual(1, self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(self.project_id),
        ).count())

    def test_resource_mutations_emit_id_only_project_events_to_current_readers(self):
        import json
        from models.declarative import ChangeLog
        from models.project import Project, ProjectMember

        self.db.add(ProjectMember(project_id=self.project_id, user_id="bob", added_by="alice"))
        self.db.commit()
        alice = self.client("alice")
        endpoint = f"/api/projects/{self.project_id}/resources"
        created = alice.post(endpoint, json={
            "type": "github_repo", "url": "https://github.com/example/event-private.git",
            "ref": "main",
        })
        self.assertEqual(201, created.status_code, created.text)
        resource_id = created.json()["resource"]["id"]
        updated = alice.put(f"{endpoint}/{resource_id}", json={"ref": "release"})
        self.assertEqual(200, updated.status_code, updated.text)
        removed = alice.delete(f"{endpoint}/{resource_id}")
        self.assertEqual(200, removed.status_code, removed.text)

        self._add_executor()
        local_created = alice.post(endpoint, json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/private-event-path", "execution_mode": "in_place",
        })
        self.assertEqual(201, local_created.status_code, local_created.text)
        local_id = local_created.json()["resource"]["id"]
        local_updated = alice.put(f"{endpoint}/{local_id}", json={
            "local_path": "/home/alice/updated-private-event-path",
        })
        self.assertEqual(200, local_updated.status_code, local_updated.text)
        local_removed = alice.delete(f"{endpoint}/{local_id}")
        self.assertEqual(200, local_removed.status_code, local_removed.text)

        events = self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(self.project_id), action="update",
        ).order_by(ChangeLog.id.asc()).all()
        self.assertEqual(6, len(events))
        for event in events:
            self.assertEqual("alice", event.actor)
            self.assertEqual({"project_id": self.project_id}, json.loads(event.payload_json))
            for uid in ("alice", "bob"):
                from routes import watch_api
                with patch.object(watch_api, "SessionLocal", self.Session):
                    response = self.client(uid).get(
                        f"/api/watch?since={event.id - 1}&max_polls=0",
                    )
                self.assertEqual(200, response.status_code, response.text)
                self.assertIn(f"id: {event.id}", response.text)
                self.assertIn("event: project:updated", response.text)
                self.assertIn(f'"project_id": {self.project_id}', response.text)
                self.assertNotIn("event-private", response.text)
                self.assertNotIn("release", response.text)
                self.assertNotIn("private-event-path", response.text)
                self.assertNotIn("updated-private-event-path", response.text)
            from routes import watch_api
            with patch.object(watch_api, "SessionLocal", self.Session):
                private_nonreader = self.client("carol").get(
                    f"/api/watch?since={event.id - 1}&max_polls=0",
                )
            self.assertNotIn("project:updated", private_nonreader.text)
            self.assertNotIn(f'"project_id": {self.project_id}', private_nonreader.text)

        # Public readers receive the same ID-only hint once the project is public.
        project = self.db.query(Project).filter_by(id=self.project_id).one()
        project.visibility = "public"
        self.db.commit()
        public_resource = alice.post(endpoint, json={
            "type": "github_repo", "url": "https://github.com/example/event-public.git",
            "ref": "public-branch",
        })
        self.assertEqual(201, public_resource.status_code, public_resource.text)
        public_event = self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(self.project_id), action="update",
        ).order_by(ChangeLog.id.desc()).first()
        self.assertEqual({"project_id": self.project_id}, json.loads(public_event.payload_json))
        from routes import watch_api
        with patch.object(watch_api, "SessionLocal", self.Session):
            public_reader = self.client("carol").get(
                f"/api/watch?since={public_event.id - 1}&max_polls=0",
            )
        self.assertIn(f"id: {public_event.id}", public_reader.text)
        self.assertIn("event: project:updated", public_reader.text)
        self.assertNotIn("event-public", public_reader.text)
        self.assertNotIn("public-branch", public_reader.text)

    def test_resource_add_preserves_queued_and_running_task_runs(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent

        agent = Agent(owner_id="alice", name="resource add task agent", runtime="codex",
                      model_provider="cli", model_name="", api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        queued_item = WorkItem(project_id=self.project_id, creator_id="alice",
                               title="queued before resource add", status="todo",
                               triage_state="triaged", assignee_kind="agent",
                               assignee_id=str(agent.id))
        running_item = WorkItem(project_id=self.project_id, creator_id="alice",
                                title="running before resource add", status="in_progress",
                                triage_state="triaged", assignee_kind="agent",
                                assignee_id=str(agent.id))
        self.db.add_all((queued_item, running_item))
        self.db.flush()
        queued = WorkItemRun(work_item_id=queued_item.id, run_id="resource-add-queued-run",
                             agent_id=agent.id, status="queued", originator_id="alice",
                             summary="queued snapshot")
        running = WorkItemRun(work_item_id=running_item.id, run_id="resource-add-running-run",
                              agent_id=agent.id, status="running", originator_id="alice",
                              summary="partial output remains")
        self.db.add_all((queued, running))
        self.db.commit()

        response = self.client("alice").post(
            f"/api/projects/{self.project_id}/resources", json={
                "type": "github_repo",
                "url": "https://github.com/example/add-does-not-cancel.git",
                "ref": "main",
            },
        )

        self.assertEqual(201, response.status_code, response.text)
        self.db.refresh(queued)
        self.db.refresh(running)
        self.assertEqual("queued", queued.status)
        self.assertIsNone(queued.cancel_requested_at)
        self.assertIsNone(queued.finished_at)
        self.assertEqual("queued snapshot", queued.summary)
        self.assertEqual("running", running.status)
        self.assertIsNone(running.cancel_requested_at)
        self.assertIsNone(running.finished_at)
        self.assertEqual("partial output remains", running.summary)
        self.assertEqual(0, self.db.query(ExecutionEvent).filter(
            ExecutionEvent.run_id.in_((queued.run_id, running.run_id)),
        ).count())

    def test_resource_add_update_delete_roll_back_when_event_append_fails(self):
        from models.declarative import ChangeLog
        from models.project_resource import ProjectResource
        from services import declarative

        resource = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/event-rollback.git", ref="main",
            created_by="alice",
        )
        self.db.add(resource)
        self.db.commit()
        resource_id = resource.id
        alice = self.client("alice")

        real_append = declarative.append_change
        def append_then_fail(*args, **kwargs):
            real_append(*args, **kwargs)
            raise RuntimeError("event append failed")

        operations = (
            ("add", lambda: alice.post(
                f"/api/projects/{self.project_id}/resources", json={
                    "type": "github_repo", "url": "https://github.com/example/event-rollback-new.git",
                },
            )),
            ("update", lambda: alice.put(
                f"/api/projects/{self.project_id}/resources/{resource_id}", json={"ref": "changed"},
            )),
            ("delete", lambda: alice.delete(
                f"/api/projects/{self.project_id}/resources/{resource_id}",
            )),
        )
        for action, invoke in operations:
            with self.subTest(action=action):
                with patch.object(declarative, "append_change", side_effect=append_then_fail):
                    with self.assertRaisesRegex(RuntimeError, "event append failed"):
                        invoke()
                self.db.expire_all()
                rows = self.db.query(ProjectResource).filter_by(project_id=self.project_id).all()
                self.assertEqual(1, len(rows))
                self.assertEqual("https://github.com/example/event-rollback.git", rows[0].url)
                self.assertEqual("main", rows[0].ref)
                self.assertEqual(0, self.db.query(ChangeLog).filter_by(
                    resource_type="project", resource_id=str(self.project_id),
                ).count())

    def test_same_value_resource_update_emits_id_only_project_event(self):
        import json
        from models.declarative import ChangeLog
        from models.project_resource import ProjectResource

        alice = self.client("alice")
        endpoint = f"/api/projects/{self.project_id}/resources"
        created = alice.post(endpoint, json={
            "type": "github_repo", "url": "https://github.com/example/noop-event.git",
            "ref": "main", "default_branch_hint": "main", "label": "same", "position": 4,
        })
        self.assertEqual(201, created.status_code, created.text)
        resource_id = created.json()["resource"]["id"]
        before_event_id = self.db.query(ChangeLog.id).filter_by(
            resource_type="project", resource_id=str(self.project_id),
        ).order_by(ChangeLog.id.desc()).scalar()

        unchanged = alice.put(f"{endpoint}/{resource_id}", json={
            "url": "https://github.com/example/noop-event.git", "ref": "main",
            "default_branch_hint": "main", "label": "same", "position": 4,
        })
        self.assertEqual(200, unchanged.status_code, unchanged.text)
        self.db.expire_all()
        persisted = self.db.query(ProjectResource).filter_by(id=resource_id).one()
        self.assertEqual(("https://github.com/example/noop-event.git", "main", "main", "same", 4),
                         (persisted.url, persisted.ref, persisted.default_branch_hint,
                          persisted.label, persisted.position))
        events = self.db.query(ChangeLog).filter(
            ChangeLog.resource_type == "project", ChangeLog.resource_id == str(self.project_id),
            ChangeLog.id > before_event_id,
        ).order_by(ChangeLog.id.asc()).all()
        self.assertEqual(1, len(events))
        self.assertEqual("update", events[0].action)
        self.assertEqual({"project_id": self.project_id}, json.loads(events[0].payload_json))

    def test_project_create_with_bundled_resources_persists_ordered_id_only_events(self):
        import json
        from models.declarative import ChangeLog
        from models.project import Project, ProjectMember
        from models.project_resource import ProjectResource
        from models.memory_space import MemorySpace
        from routes import watch_api

        self._add_executor()
        alice = self.client("alice")
        name = "Project create notification bundle"
        created = alice.post("/api/projects", json={
            "name": name, "visibility": "private",
            "resources": [
                {"type": "github_repo", "url": "https://github.com/example/create-event.git", "ref": "main"},
                {"type": "local_directory", "executor_id": "executor-alice",
                 "local_path": "/home/alice/private-create-path", "execution_mode": "in_place"},
            ],
        })
        self.assertEqual(200, created.status_code, created.text)
        project_id = created.json()["id"]
        self.assertEqual(2, len(created.json()["resources"]))

        events = self.db.query(ChangeLog).filter_by(
            resource_type="project", resource_id=str(project_id),
        ).order_by(ChangeLog.id.asc()).all()
        self.assertEqual(["create", "update", "update"], [row.action for row in events])
        for event in events:
            self.assertEqual("alice", event.actor)
            self.assertEqual({"project_id": project_id}, json.loads(event.payload_json))
        self.assertEqual(2, self.db.query(ProjectResource).filter_by(project_id=project_id).count())
        self.assertIsNotNone(self.db.query(MemorySpace).filter_by(project_id=project_id).first())

        self.db.add(ProjectMember(project_id=project_id, user_id="bob", added_by="alice"))
        self.db.commit()
        for uid in ("alice", "bob"):
            with patch.object(watch_api, "SessionLocal", self.Session):
                response = self.client(uid).get(
                    f"/api/watch?since={events[0].id - 1}&max_polls=0",
                )
            self.assertIn("event: project:created", response.text)
            self.assertIn("event: project:updated", response.text)
            for event in events:
                self.assertIn(f"id: {event.id}", response.text)
            self.assertNotIn("create-event.git", response.text)
            self.assertNotIn("private-create-path", response.text)

        with patch.object(watch_api, "SessionLocal", self.Session):
            private_nonreader = self.client("carol").get(
                f"/api/watch?since={events[0].id - 1}&max_polls=0",
            )
        self.assertNotIn("project:created", private_nonreader.text)
        self.assertNotIn(f'"project_id": {project_id}', private_nonreader.text)

    def test_project_create_rolls_back_bundle_if_event_append_fails(self):
        from models.declarative import ChangeLog
        from models.memory_space import MemorySpace
        from models.project import Project
        from models.project_resource import ProjectResource
        from services import declarative

        self._add_executor()
        name = "Project create event rollback"
        real_append = declarative.append_change

        def append_then_fail(*args, **kwargs):
            real_append(*args, **kwargs)
            raise RuntimeError("event append failed")

        with patch.object(declarative, "append_change", side_effect=append_then_fail):
            with self.assertRaisesRegex(RuntimeError, "event append failed"):
                self.client("alice").post("/api/projects", json={
                    "name": name,
                    "resources": [
                        {"type": "github_repo", "url": "https://github.com/example/rollback-event.git"},
                        {"type": "local_directory", "executor_id": "executor-alice",
                         "local_path": "/home/alice/rollback-create-path", "execution_mode": "in_place"},
                    ],
                })

        self.db.expire_all()
        self.assertIsNone(self.db.query(Project).filter_by(name=name).first())
        self.assertEqual(0, self.db.query(MemorySpace).filter(
            MemorySpace.name == f"{name} 记忆空间",
        ).count())
        self.assertEqual(0, self.db.query(ProjectResource).filter(
            ProjectResource.url.in_((
                "https://github.com/example/rollback-event.git", "/home/alice/rollback-create-path",
            )),
        ).count())
        self.assertEqual(0, self.db.query(ChangeLog).filter(
            ChangeLog.resource_type == "project", ChangeLog.action == "create",
        ).count())

    def test_project_creation_can_attach_git_repository(self):
        created = self.client("alice").post("/api/projects", json={
            "name": "Created with repository",
            "code_resource": {
                "type": "github_repo", "url": "https://github.com/example/new-project.git",
                "ref": "main", "default_branch_hint": "main",
            },
        })
        self.assertEqual(created.status_code, 200, created.text)
        resources = created.json()["resources"]
        self.assertEqual(len(resources), 1)
        self.assertEqual((resources[0]["type"], resources[0]["ref"]), ("github_repo", "main"))

    def test_project_creation_can_attach_multiple_repositories_atomically(self):
        created = self.client("alice").post("/api/projects", json={
            "name": "Created with two repositories",
            "resources": [
                {"type": "github_repo", "url": "https://github.com/example/api.git", "ref": "main", "position": 12},
                {"type": "github_repo", "url": "https://github.com/example/web.git", "ref": "release"},
            ],
        })
        self.assertEqual(created.status_code, 200, created.text)
        resources = created.json()["resources"]
        self.assertEqual([(row["url"], row["ref"]) for row in resources], [
            ("https://github.com/example/api.git", "main"),
            ("https://github.com/example/web.git", "release"),
        ])
        self.assertEqual([12, 13], [row["position"] for row in resources])

    def test_invalid_bundled_repository_rolls_back_project_and_memory_space(self):
        project_name = "Invalid bundled repository rollback"
        created = self.client("alice").post("/api/projects", json={
            "name": project_name,
            "resources": [
                {"type": "github_repo", "url": "https://github.com/example/api.git"},
                {"type": "github_repo", "url": "ftp://example.com/not-git"},
            ],
        })
        self.assertEqual(created.status_code, 400, created.text)
        self.db.expire_all()
        self.assertIsNone(self.db.query(Project).filter_by(name=project_name).first())

    def test_project_creation_can_attach_local_directory_to_owned_executor(self):
        executor = self._add_executor(local_worktree=True)
        created = self.client("alice").post("/api/projects", json={
            "name": "Created with local directory",
            "code_resource": {
                "type": "local_directory", "executor_id": executor.id,
                "local_path": "/home/alice/project", "execution_mode": "worktree",
            },
        })
        self.assertEqual(created.status_code, 200, created.text)
        resources = created.json()["resources"]
        self.assertEqual(len(resources), 1)
        self.assertEqual(resources[0]["type"], "local_directory")
        self.assertEqual(resources[0]["url"], "/home/alice/project")

    def test_public_project_does_not_grant_repo_resource_mutation(self):
        self.db.query(Project).filter_by(id=self.project_id).one().visibility = "public"
        self.db.add(ProjectResource(project_id=self.project_id, type="github_repo",
                                    url="https://github.com/example/service", ref="main",
                                    default_branch_hint="main", created_by="alice"))
        self.db.commit()
        bob = self.client("bob")
        detail = bob.get(f"/api/projects/{self.project_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.json()["resources"]), 1)
        self.assertEqual(bob.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/other/repo",
        }).status_code, 404)

    def test_resource_mutation_owner_member_public_admin_and_pat_matrix(self):
        from fastapi.testclient import TestClient
        from models.project import ProjectMember

        private_resource = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/rbac-private.git", ref="main", created_by="alice",
        )
        public_project = Project(
            owner_id="alice", workspace_id=1, name="Public resource mutation RBAC",
            visibility="public",
        )
        self.db.add(public_project)
        self.db.flush()
        public_resource = ProjectResource(
            project_id=public_project.id, type="github_repo",
            url="https://github.com/example/rbac-public.git", ref="main", created_by="alice",
        )
        self.db.add_all((private_resource, public_resource,
                         ProjectMember(project_id=self.project_id, user_id="bob", added_by="alice")))
        self.db.commit()

        bob = self.client("bob")
        for project_id, resource_id, url in (
            (self.project_id, private_resource.id, "https://github.com/example/member-write.git"),
            (public_project.id, public_resource.id, "https://github.com/example/public-write.git"),
        ):
            endpoint = f"/api/projects/{project_id}/resources"
            created = bob.post(endpoint, json={"type": "github_repo", "url": url})
            updated = bob.put(f"{endpoint}/{resource_id}", json={"ref": "must-not-write"})
            removed = bob.delete(f"{endpoint}/{resource_id}")
            self.assertEqual(404, created.status_code, created.text)
            self.assertEqual(404, updated.status_code, updated.text)
            self.assertEqual(404, removed.status_code, removed.text)

        root = self.client("root")
        identity_pat = root.post("/api/auth/tokens", json={
            "name": "resource-mutation-identity-only", "scopes": [],
        })
        scoped_pat = root.post("/api/auth/tokens", json={
            "name": "resource-mutation-project-write", "scopes": ["project:write"],
        })
        self.assertEqual(200, identity_pat.status_code, identity_pat.text)
        self.assertEqual(200, scoped_pat.status_code, scoped_pat.text)

        identity_client = TestClient(self._app, client=("127.0.0.1", 50000))
        identity_headers = {
            "Authorization": f"Bearer {identity_pat.json()['token']['token']}",
            "X-Workspace-ID": "1",
        }
        identity_endpoint = f"/api/projects/{self.project_id}/resources"
        identity_create = identity_client.post(identity_endpoint, headers=identity_headers, json={
            "type": "github_repo", "url": "https://github.com/example/identity-write.git",
        })
        identity_update = identity_client.put(
            f"{identity_endpoint}/{private_resource.id}", headers=identity_headers,
            json={"ref": "identity-must-not-write"},
        )
        identity_remove = identity_client.delete(
            f"{identity_endpoint}/{private_resource.id}", headers=identity_headers,
        )
        self.assertEqual([404, 404, 404], [
            identity_create.status_code, identity_update.status_code, identity_remove.status_code,
        ], [identity_create.text, identity_update.text, identity_remove.text])

        def assert_crud(client, headers, base_url):
            created = client.post(base_url, headers=headers, json={
                "type": "github_repo", "url": "https://github.com/example/authorized-write.git",
            })
            self.assertEqual(201, created.status_code, created.text)
            resource_id = created.json()["resource"]["id"]
            updated = client.put(f"{base_url}/{resource_id}", headers=headers, json={
                "ref": "release/authorized",
            })
            self.assertEqual(200, updated.status_code, updated.text)
            self.assertEqual("release/authorized", updated.json()["resource"]["ref"])
            removed = client.delete(f"{base_url}/{resource_id}", headers=headers)
            self.assertEqual(200, removed.status_code, removed.text)
            self.assertIsNone(self.db.query(ProjectResource).filter_by(id=resource_id).first())

        # Admin session uses its account permissions; the PAT must carry the
        # explicit project:write grant because PATs do not inherit admin bypass.
        assert_crud(root, {}, identity_endpoint)
        scoped_client = TestClient(self._app, client=("127.0.0.1", 50000))
        scoped_headers = {
            "Authorization": f"Bearer {scoped_pat.json()['token']['token']}",
            "X-Workspace-ID": "1",
        }
        assert_crud(scoped_client, scoped_headers, identity_endpoint)

        self.db.expire_all()
        self.assertEqual("main", self.db.query(ProjectResource).filter_by(
            id=private_resource.id,
        ).one().ref)
        self.assertEqual("main", self.db.query(ProjectResource).filter_by(
            id=public_resource.id,
        ).one().ref)

    def test_rejects_non_git_urls_credentials_duplicates_and_unknown_types(self):
        alice = self.client("alice")
        for payload in (
            {"type": "github_repo", "url": "file:///etc/passwd"},
            {"type": "github_repo", "url": "https://user:secret@example.com/repo.git"},
            {"type": "local_directory", "url": "/tmp/repo"},
        ):
            response = alice.post(f"/api/projects/{self.project_id}/resources", json=payload)
            self.assertEqual(response.status_code, 400, response.text)
        payload = {"type": "github_repo", "url": "https://github.com/example/service.git", "ref": "main"}
        self.assertEqual(alice.post(f"/api/projects/{self.project_id}/resources", json=payload).status_code, 201)
        self.assertEqual(alice.post(f"/api/projects/{self.project_id}/resources", json=payload).status_code, 409)

    def test_repo_resource_is_included_in_authorized_project_execution_context(self):
        alice = self.client("alice")
        response = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo", "url": "https://github.com/example/service.git",
            "ref": "feature/search", "default_branch_hint": "main",
        })
        self.assertEqual(response.status_code, 201, response.text)
        from services.chat_service import _project_context
        context = _project_context(self.db, self.project_id, "alice")
        self.assertIn("https://github.com/example/service.git", context)
        self.assertIn("feature/search", context)
        self.assertIn("默认分支提示：main", context)

    def test_project_description_create_and_update_reach_execution_context(self):
        from services.chat_service import _project_context

        alice = self.client("alice")
        created = alice.post("/api/projects", json={
            "name": "Execution brief project", "description": "FIRST_PROJECT_BRIEF",
        })
        self.assertEqual(created.status_code, 200, created.text)
        project_id = created.json()["id"]
        self.db.expire_all()
        first_context = _project_context(self.db, project_id, "alice")
        self.assertIn("项目描述：FIRST_PROJECT_BRIEF", first_context)

        updated = alice.put(f"/api/projects/{project_id}", json={
            "description": "UPDATED_PROJECT_BRIEF",
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.db.expire_all()
        current_context = _project_context(self.db, project_id, "alice")
        self.assertIn("项目描述：UPDATED_PROJECT_BRIEF", current_context)
        self.assertNotIn("FIRST_PROJECT_BRIEF", current_context)
        with self.assertRaises(ValueError):
            _project_context(self.db, project_id, "bob")

        from models.workspace import Workspace, WorkspaceMember
        other_workspace = Workspace(name="Other project workspace", slug="other-project-brief",
                                    created_by="alice")
        self.db.add(other_workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=other_workspace.id, user_id="alice",
                                    role="member"))
        other_project = Project(owner_id="alice", workspace_id=other_workspace.id,
                                name="Other workspace project",
                                description="CROSS_WORKSPACE_PRIVATE_BRIEF")
        self.db.add(other_project)
        self.db.commit()
        with self.assertRaises(ValueError):
            _project_context(self.db, other_project.id, "alice",
                             actor={"id": "alice", "role": "member", "workspace_id": 1})

    def test_resource_removal_cancels_queued_and_requests_stop_for_running_executor_runs(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.runtime_registry import RuntimeRegistry
        from time_utils import utcnow

        alice = self.client("alice")
        executor_data = alice.post("/api/runtimes/executors", json={"name": "resource executor"}).json()
        executor = executor_data["executor"]
        runtime = RuntimeRegistry(
            machine_id=executor["machine_id"], machine_name=executor["name"], cli="codex",
            protocol_family="exec", capabilities_json='["task_execute_v1"]',
            executor_id=executor["id"], owner_id="alice", visibility="private", last_seen=utcnow(),
        )
        self.db.add(runtime)
        self.db.flush()
        resource = ProjectResource(project_id=self.project_id, type="github_repo",
                                   url="https://github.com/example/service.git", ref="main",
                                   created_by="alice")
        self.db.add(resource)
        queued_agent = Agent(owner_id="alice", name="queued", runtime="codex",
                             runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                             api_key_encrypted="")
        running_agent = Agent(owner_id="alice", name="running", runtime="codex",
                              runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                              api_key_encrypted="")
        self.db.add_all([queued_agent, running_agent])
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice", title="queued resource task",
                        status="todo", triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(queued_agent.id))
        running_item = WorkItem(project_id=self.project_id, creator_id="alice", title="running resource task",
                                status="todo", triage_state="triaged", assignee_kind="agent",
                                assignee_id=str(running_agent.id))
        self.db.add_all([item, running_item])
        self.db.flush()
        queued_run = WorkItemRun(work_item_id=item.id, run_id="resource-queued-run-a",
                                 agent_id=queued_agent.id, status="queued", originator_id="alice")
        pending_run = WorkItemRun(work_item_id=running_item.id, run_id="resource-queued-run-b",
                                  agent_id=running_agent.id, status="queued", originator_id="alice")
        self.db.add_all([queued_run, pending_run])
        self.db.commit()

        claimed = alice.post("/api/executor/claim", headers={
            "X-Executor-ID": executor["id"], "X-Executor-Token": executor_data["token"],
        }, json={})
        self.assertEqual(claimed.status_code, 200, claimed.text)
        run_id = claimed.json()["claim"]["run_id"]
        running_run = queued_run if queued_run.run_id == run_id else pending_run
        queued_run = pending_run if running_run is queued_run else queued_run

        response = alice.delete(
            f"/api/projects/{self.project_id}/resources/{resource.id}")
        self.assertEqual(response.status_code, 200, response.text)
        self.db.refresh(queued_run)
        self.db.refresh(running_run)
        self.assertEqual(queued_run.status, "cancelled")
        self.assertIsNotNone(queued_run.finished_at)
        self.assertIn("项目资源", queued_run.summary)
        self.assertIsNotNone(running_run.cancel_requested_at)
        self.assertEqual(running_run.status, "running")
        from models.execution_event import ExecutionEvent
        self.assertEqual(self.db.query(ExecutionEvent.event_type).filter_by(
            run_id=queued_run.run_id).one()[0], "cancelled")
        warning = self.db.query(ExecutionEvent).filter_by(
            run_id=running_run.run_id, event_type="warning").one()
        self.assertIn("资源已变更", warning.to_dict()["data"]["text"])
        heartbeat = alice.post(f"/api/executor/runs/{running_run.run_id}/heartbeat", headers={
            "X-Executor-ID": executor["id"], "X-Executor-Token": executor_data["token"],
            "X-Run-Token": claimed.json()["claim"]["run_token"],
            "X-Fencing-Token": str(claimed.json()["claim"]["fencing_token"]),
        })
        self.assertEqual(heartbeat.status_code, 200, heartbeat.text)
        self.assertTrue(heartbeat.json()["cancel_requested"])

    def test_resource_removal_cancels_profile_bound_runs_without_registry_agent_binding(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.runtime_registry import RuntimeRegistry
        from models.workspace import Workspace
        from services import runtime_registry

        alice = self.client("alice")
        root = self.client("root")
        workspace = self.db.query(Workspace).filter_by(slug="default").one()
        self.db.query(Project).filter_by(id=self.project_id).update({"workspace_id": workspace.id})
        self.db.commit()
        executor_response = alice.post("/api/runtimes/executors", json={"name": "profile resource executor"})
        self.assertEqual(executor_response.status_code, 201, executor_response.text)
        executor_data = executor_response.json()
        executor_id = executor_data["executor"]["id"]
        profile_response = root.post(f"/api/workspaces/{workspace.id}/runtime-profiles", json={
            "display_name": "resource cancellation profile", "runtime_type": "codex",
            "command_name": "codex-workspace", "fixed_args": [],
        })
        self.assertEqual(profile_response.status_code, 201, profile_response.text)
        profile_id = profile_response.json()["id"]
        runtime_registry.report(self.db, "alice", {"runtimes": [{
            "cli": "codex", "protocol_family": "codex", "profile_id": profile_id,
            "binary_path": "/opt/agentflow/codex-workspace", "capabilities": ["task_execute_v1"],
        }]}, executor_id=executor_id)
        self.assertIsNotNone(self.db.query(RuntimeRegistry).filter_by(profile_id=profile_id).one())
        resource = ProjectResource(project_id=self.project_id, type="github_repo",
                                   url="https://github.com/example/profile-resource.git", ref="main",
                                   created_by="alice")
        agent = Agent(owner_id="alice", name="profile agent", runtime="codex",
                      runtime_profile_id=profile_id, workspace_id=workspace.id,
                      runtime_registry_id=None, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all([resource, agent])
        self.db.flush()

        runs = []
        for index in range(2):
            item = WorkItem(project_id=self.project_id, workspace_id=workspace.id,
                            creator_id="alice", title=f"profile resource task {index}",
                            status="todo", triage_state="triaged", assignee_kind="agent",
                            assignee_id=str(agent.id))
            self.db.add(item)
            self.db.flush()
            run = WorkItemRun(work_item_id=item.id, run_id=f"profile-resource-run-{index}",
                              agent_id=agent.id, status="queued", originator_id="alice")
            self.db.add(run)
            runs.append(run)
        self.db.commit()

        claim = alice.post("/api/executor/claim", headers={
            "X-Executor-ID": executor_id, "X-Executor-Token": executor_data["token"],
        }, json={})
        self.assertEqual(claim.status_code, 200, claim.text)
        self.assertIsNotNone(claim.json()["claim"])
        running = next(run for run in runs if run.run_id == claim.json()["claim"]["run_id"])
        queued = next(run for run in runs if run is not running)

        deleted = alice.delete(f"/api/projects/{self.project_id}/resources/{resource.id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.db.refresh(running); self.db.refresh(queued)
        self.assertEqual(running.status, "running")
        self.assertIsNotNone(running.cancel_requested_at)
        self.assertEqual(queued.status, "cancelled")
        self.assertIsNotNone(queued.finished_at)
        heartbeat = alice.post(f"/api/executor/runs/{running.run_id}/heartbeat", headers={
            "X-Executor-ID": executor_id, "X-Executor-Token": executor_data["token"],
            "X-Run-Token": claim.json()["claim"]["run_token"],
            "X-Fencing-Token": str(claim.json()["claim"]["fencing_token"]),
        })
        self.assertEqual(heartbeat.status_code, 200, heartbeat.text)
        self.assertTrue(heartbeat.json()["cancel_requested"])

    def test_resource_delete_commit_failure_rolls_back_resource_and_run_invalidation(self):
        from fastapi.testclient import TestClient
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry
        from sqlalchemy import text
        from tests._auth_harness import PW

        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/delete-atomic.git", ref="main",
            label="Retain on failure", position=4, created_by="alice",
        )
        queued_agent = Agent(owner_id="alice", name="delete atomic queued agent", runtime="codex",
                             runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                             api_key_encrypted="")
        running_agent = Agent(owner_id="alice", name="delete atomic running agent", runtime="codex",
                              runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                              api_key_encrypted="")
        self.db.add_all((resource, queued_agent, running_agent))
        self.db.flush()
        queued_item = WorkItem(project_id=self.project_id, creator_id="alice",
                               title="delete atomic queued task", status="todo",
                               triage_state="triaged", assignee_kind="agent",
                               assignee_id=str(queued_agent.id))
        running_item = WorkItem(project_id=self.project_id, creator_id="alice",
                                title="delete atomic running task", status="in_progress",
                                triage_state="triaged", assignee_kind="agent",
                                assignee_id=str(running_agent.id))
        self.db.add_all((queued_item, running_item))
        self.db.flush()
        queued_run = WorkItemRun(
            work_item_id=queued_item.id, run_id="resource-delete-commit-fail-queued",
            agent_id=queued_agent.id, status="queued", originator_id="alice",
            summary="queued before failed delete",
        )
        running_run = WorkItemRun(
            work_item_id=running_item.id, run_id="resource-delete-commit-fail-running",
            agent_id=running_agent.id, status="running", originator_id="alice",
            summary="running partial output",
        )
        self.db.add_all((queued_run, running_run))
        resource_id = resource.id
        queued_run_id = queued_run.run_id
        running_run_id = running_run.run_id
        before_resource = (resource.url, resource.ref, resource.label, resource.position)
        self.db.commit()

        trigger_name = "trg_test_resource_delete_commit_fail"
        trigger_sql = (
            f"CREATE TRIGGER {trigger_name} BEFORE DELETE ON project_resources "
            "FOR EACH ROW SIGNAL SQLSTATE '45000' "
            "SET MESSAGE_TEXT='injected project resource delete failure'"
        )
        with self.engine.begin() as connection:
            connection.execute(text(trigger_sql))

        def drop_delete_failure_trigger():
            with self.engine.begin() as connection:
                connection.execute(text(f"DROP TRIGGER IF EXISTS {trigger_name}"))

        self.addCleanup(drop_delete_failure_trigger)

        client = TestClient(self._app, client=("127.0.0.1", 50000),
                            raise_server_exceptions=False)
        self.addCleanup(client.close)
        login = client.post("/api/auth/login", json={"user_id": "alice", "password": PW})
        self.assertEqual(200, login.status_code, login.text)

        response = client.delete(f"/api/projects/{self.project_id}/resources/{resource_id}")

        self.assertEqual(500, response.status_code, response.text)
        self.db.expire_all()
        persisted_resource = self.db.query(ProjectResource).filter_by(id=resource_id).one()
        self.assertEqual(before_resource, (persisted_resource.url, persisted_resource.ref,
                                            persisted_resource.label, persisted_resource.position))
        for run_id, expected_status, expected_summary in (
            (queued_run_id, "queued", "queued before failed delete"),
            (running_run_id, "running", "running partial output"),
        ):
            persisted_run = self.db.query(WorkItemRun).filter_by(run_id=run_id).one()
            self.assertEqual(expected_status, persisted_run.status)
            self.assertIsNone(persisted_run.cancel_requested_at)
            self.assertIsNone(persisted_run.finished_at)
            self.assertEqual(expected_summary, persisted_run.summary)
            self.assertEqual(0, self.db.query(ExecutionEvent).filter_by(run_id=run_id).count())

    def test_resource_update_commit_failure_rolls_back_config_and_run_invalidation(self):
        from fastapi.testclient import TestClient
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry
        from sqlalchemy.orm import Session as SQLAlchemySession
        from tests._auth_harness import PW

        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/update-commit-fail.git", ref="main",
            default_branch_hint="main", label="Retain update", position=3, created_by="alice",
        )
        queued_agent = Agent(owner_id="alice", name="update commit queued agent", runtime="codex",
                             runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                             api_key_encrypted="")
        running_agent = Agent(owner_id="alice", name="update commit running agent", runtime="codex",
                              runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                              api_key_encrypted="")
        self.db.add_all((resource, queued_agent, running_agent))
        self.db.flush()
        queued_item = WorkItem(project_id=self.project_id, creator_id="alice",
                               title="update commit queued task", status="todo",
                               triage_state="triaged", assignee_kind="agent",
                               assignee_id=str(queued_agent.id))
        running_item = WorkItem(project_id=self.project_id, creator_id="alice",
                                title="update commit running task", status="in_progress",
                                triage_state="triaged", assignee_kind="agent",
                                assignee_id=str(running_agent.id))
        self.db.add_all((queued_item, running_item))
        self.db.flush()
        queued_run = WorkItemRun(
            work_item_id=queued_item.id, run_id="resource-update-commit-fail-queued",
            agent_id=queued_agent.id, status="queued", originator_id="alice",
            summary="queued before failed update",
        )
        running_run = WorkItemRun(
            work_item_id=running_item.id, run_id="resource-update-commit-fail-running",
            agent_id=running_agent.id, status="running", originator_id="alice",
            summary="running output before failed update",
        )
        self.db.add_all((queued_run, running_run))
        resource_id = resource.id
        queued_run_id, running_run_id = queued_run.run_id, running_run.run_id
        before_resource = (resource.url, resource.ref, resource.default_branch_hint,
                           resource.label, resource.position)
        self.db.commit()

        client = TestClient(self._app, client=("127.0.0.1", 50000),
                            raise_server_exceptions=False)
        self.addCleanup(client.close)
        login = client.post("/api/auth/login", json={"user_id": "alice", "password": PW})
        self.assertEqual(200, login.status_code, login.text)

        with patch.object(SQLAlchemySession, "commit", side_effect=RuntimeError("injected commit failure")):
            response = client.put(
                f"/api/projects/{self.project_id}/resources/{resource_id}",
                json={"ref": "release/must-roll-back"},
            )

        self.assertEqual(500, response.status_code, response.text)
        self.db.expire_all()
        persisted_resource = self.db.query(ProjectResource).filter_by(id=resource_id).one()
        self.assertEqual(before_resource, (persisted_resource.url, persisted_resource.ref,
                                            persisted_resource.default_branch_hint,
                                            persisted_resource.label, persisted_resource.position))
        for run_id, expected_status, expected_summary in (
            (queued_run_id, "queued", "queued before failed update"),
            (running_run_id, "running", "running output before failed update"),
        ):
            persisted_run = self.db.query(WorkItemRun).filter_by(run_id=run_id).one()
            self.assertEqual(expected_status, persisted_run.status)
            self.assertIsNone(persisted_run.cancel_requested_at)
            self.assertIsNone(persisted_run.finished_at)
            self.assertEqual(expected_summary, persisted_run.summary)
            self.assertEqual(0, self.db.query(ExecutionEvent).filter_by(run_id=run_id).count())

    def test_resource_configuration_change_cancels_queued_remote_run(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.runtime_registry import RuntimeRegistry

        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(project_id=self.project_id, type="github_repo",
                                   url="https://github.com/example/service.git", ref="main",
                                   created_by="alice")
        agent = Agent(owner_id="alice", name="configured agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all([resource, agent])
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice", title="queued task",
                        status="todo", triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id="resource-update-run",
                          agent_id=agent.id, status="queued", originator_id="alice")
        self.db.add(run)
        self.db.commit()

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource.id}",
            json={"ref": "release/next"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.db.refresh(run)
        self.assertEqual(run.status, "cancelled")
        self.assertIn("资源已变更", run.summary)

    def test_resource_configuration_change_requests_stop_for_running_remote_run(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry

        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/running-update.git", ref="main", created_by="alice",
        )
        agent = Agent(owner_id="alice", name="running resource update agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all((resource, agent))
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice", title="running update task",
                        status="in_progress", triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id="resource-running-update-run",
                          agent_id=agent.id, status="running", originator_id="alice",
                          summary="partial output must remain")
        self.db.add(run)
        self.db.commit()

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource.id}",
            json={"ref": "release/running"},
        )

        self.assertEqual(200, response.status_code, response.text)
        self.db.refresh(run)
        self.assertEqual("running", run.status)
        self.assertIsNotNone(run.cancel_requested_at)
        self.assertIsNone(run.finished_at)
        self.assertEqual("partial output must remain", run.summary)
        event = self.db.query(ExecutionEvent).filter_by(
            run_id=run.run_id,
        ).one()
        self.assertEqual("warning", event.event_type)
        self.assertIn("项目资源已变更", event.payload_json)

    def test_same_value_repo_resource_update_preserves_queued_and_running_runs(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry

        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/same-value.git", ref="main",
            default_branch_hint="main", label="Stable", position=4, created_by="alice",
        )
        queued_agent = Agent(owner_id="alice", name="same value queued agent", runtime="codex",
                             runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                             api_key_encrypted="")
        running_agent = Agent(owner_id="alice", name="same value running agent", runtime="codex",
                              runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                              api_key_encrypted="")
        self.db.add_all((resource, queued_agent, running_agent))
        self.db.flush()
        queued_item = WorkItem(project_id=self.project_id, creator_id="alice",
                               title="same value queued task", status="todo",
                               triage_state="triaged", assignee_kind="agent",
                               assignee_id=str(queued_agent.id))
        running_item = WorkItem(project_id=self.project_id, creator_id="alice",
                                title="same value running task", status="in_progress",
                                triage_state="triaged", assignee_kind="agent",
                                assignee_id=str(running_agent.id))
        self.db.add_all((queued_item, running_item))
        self.db.flush()
        queued_run = WorkItemRun(work_item_id=queued_item.id, run_id="same-value-queued-run",
                                 agent_id=queued_agent.id, status="queued", originator_id="alice",
                                 summary="queued original")
        running_run = WorkItemRun(work_item_id=running_item.id, run_id="same-value-running-run",
                                  agent_id=running_agent.id, status="running", originator_id="alice",
                                  summary="running output")
        self.db.add_all((queued_run, running_run))
        self.db.commit()
        resource_id = resource.id

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource_id}",
            json={"url": "https://github.com/example/same-value.git", "ref": "main",
                  "default_branch_hint": "main", "label": "Stable", "position": 4},
        )

        self.assertEqual(200, response.status_code, response.text)
        self.db.refresh(resource)
        self.assertEqual(("https://github.com/example/same-value.git", "main", "main", "Stable", 4),
                         (resource.url, resource.ref, resource.default_branch_hint,
                          resource.label, resource.position))
        for run_id, status, summary in (
            (queued_run.run_id, "queued", "queued original"),
            (running_run.run_id, "running", "running output"),
        ):
            saved = self.db.query(WorkItemRun).filter_by(run_id=run_id).one()
            self.assertEqual(status, saved.status)
            self.assertIsNone(saved.cancel_requested_at)
            self.assertIsNone(saved.finished_at)
            self.assertEqual(summary, saved.summary)
            self.assertEqual(0, self.db.query(ExecutionEvent).filter_by(run_id=run_id).count())

    def test_local_directory_path_change_requests_stop_for_running_remote_run(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry

        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(
            project_id=self.project_id, type="local_directory",
            url="/home/alice/work/current", executor_id=executor.id,
            execution_mode="in_place", label="Local", position=2, created_by="alice",
        )
        agent = Agent(owner_id="alice", name="local running update agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all((resource, agent))
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice",
                        title="local running update task", status="in_progress",
                        triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id="local-resource-running-change",
                          agent_id=agent.id, status="running", originator_id="alice",
                          summary="local task partial output")
        self.db.add(run)
        self.db.flush()
        resource_id, run_id = resource.id, run.run_id
        self.db.commit()

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource_id}",
            json={"local_path": "/home/alice/work/next"},
        )

        self.assertEqual(200, response.status_code, response.text)
        self.db.expire_all()
        saved_resource = self.db.query(ProjectResource).filter_by(id=resource_id).one()
        self.assertEqual("/home/alice/work/next", saved_resource.url)
        saved_run = self.db.query(WorkItemRun).filter_by(run_id=run_id).one()
        self.assertEqual("running", saved_run.status)
        self.assertIsNotNone(saved_run.cancel_requested_at)
        self.assertIsNone(saved_run.finished_at)
        self.assertEqual("local task partial output", saved_run.summary)
        event = self.db.query(ExecutionEvent).filter_by(run_id=run_id).one()
        self.assertEqual("warning", event.event_type)
        self.assertIn("本地目录配置被修改", event.payload_json)

    def test_local_execution_mode_change_requests_stop_for_running_remote_run(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry

        executor = self._add_executor(local_worktree=True)
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(
            project_id=self.project_id, type="local_directory",
            url="/home/alice/work/mode-change", executor_id=executor.id,
            execution_mode="in_place", label="Local", position=2, created_by="alice",
        )
        agent = Agent(owner_id="alice", name="local mode running update agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all((resource, agent))
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice",
                        title="local mode running update task", status="in_progress",
                        triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id="local-mode-running-change",
                          agent_id=agent.id, status="running", originator_id="alice",
                          summary="mode-change partial output")
        self.db.add(run)
        self.db.flush()
        resource_id, run_id = resource.id, run.run_id
        self.db.commit()

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource_id}",
            json={"execution_mode": "worktree"},
        )

        self.assertEqual(200, response.status_code, response.text)
        self.db.expire_all()
        saved_resource = self.db.query(ProjectResource).filter_by(id=resource_id).one()
        self.assertEqual("worktree", saved_resource.execution_mode)
        saved_run = self.db.query(WorkItemRun).filter_by(run_id=run_id).one()
        self.assertEqual("running", saved_run.status)
        self.assertIsNotNone(saved_run.cancel_requested_at)
        self.assertIsNone(saved_run.finished_at)
        self.assertEqual("mode-change partial output", saved_run.summary)
        event = self.db.query(ExecutionEvent).filter_by(run_id=run_id).one()
        self.assertEqual("warning", event.event_type)
        self.assertIn("本地目录配置被修改", event.payload_json)

    def test_local_executor_change_requests_stop_for_running_remote_run(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry

        current_executor = self._add_executor("executor-alice", local_worktree=True)
        replacement_executor = self._add_executor("executor-alice-2", local_worktree=True)
        runtime = self.db.query(RuntimeRegistry).filter_by(
            executor_id=current_executor.id,
        ).one()
        resource = ProjectResource(
            project_id=self.project_id, type="local_directory",
            url="/home/alice/work/executor-change", executor_id=current_executor.id,
            execution_mode="in_place", label="Local", position=2, created_by="alice",
        )
        agent = Agent(owner_id="alice", name="local executor running update agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all((resource, agent))
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice",
                        title="local executor running update task", status="in_progress",
                        triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id="local-executor-running-change",
                          agent_id=agent.id, status="running", originator_id="alice",
                          summary="executor-change partial output")
        self.db.add(run)
        self.db.flush()
        resource_id, run_id = resource.id, run.run_id
        self.db.commit()

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource_id}",
            json={"executor_id": replacement_executor.id},
        )

        self.assertEqual(200, response.status_code, response.text)
        self.db.expire_all()
        saved_resource = self.db.query(ProjectResource).filter_by(id=resource_id).one()
        self.assertEqual(replacement_executor.id, saved_resource.executor_id)
        saved_run = self.db.query(WorkItemRun).filter_by(run_id=run_id).one()
        self.assertEqual("running", saved_run.status)
        self.assertIsNotNone(saved_run.cancel_requested_at)
        self.assertIsNone(saved_run.finished_at)
        self.assertEqual("executor-change partial output", saved_run.summary)
        event = self.db.query(ExecutionEvent).filter_by(run_id=run_id).one()
        self.assertEqual("warning", event.event_type)
        self.assertIn("本地目录配置被修改", event.payload_json)

    def test_invalid_mixed_repo_resource_update_rolls_back_resource_and_run_state(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry

        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/atomic-update.git", ref="main",
            default_branch_hint="main", label="Stable", position=4, created_by="alice",
        )
        agent = Agent(owner_id="alice", name="atomic resource update agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all((resource, agent))
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice", title="atomic update task",
                        status="todo", triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id="resource-atomic-rejected-run",
                          agent_id=agent.id, status="queued", originator_id="alice",
                          summary="initial queued summary")
        self.db.add(run)
        self.db.commit()
        before = (resource.url, resource.ref, resource.default_branch_hint,
                  resource.label, resource.position)

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource.id}",
            json={"ref": "release/valid-first", "default_branch_hint": 7,
                  "label": "must roll back", "position": 20},
        )

        self.assertEqual(400, response.status_code, response.text)
        self.db.refresh(resource)
        self.db.refresh(run)
        self.assertEqual(before, (resource.url, resource.ref, resource.default_branch_hint,
                                  resource.label, resource.position))
        self.assertEqual("queued", run.status)
        self.assertIsNone(run.cancel_requested_at)
        self.assertIsNone(run.finished_at)
        self.assertEqual("initial queued summary", run.summary)
        self.assertEqual(0, self.db.query(ExecutionEvent).filter_by(run_id=run.run_id).count())

    def test_invalid_mixed_local_resource_update_rolls_back_resource_and_run_state(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.runtime_registry import RuntimeRegistry

        executor = self._add_executor()
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id=executor.id).one()
        resource = ProjectResource(
            project_id=self.project_id, type="local_directory",
            url="/home/alice/work/old", executor_id=executor.id,
            execution_mode="in_place", label="Stable", position=4, created_by="alice",
        )
        agent = Agent(owner_id="alice", name="local atomic update agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all((resource, agent))
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice", title="local atomic task",
                        status="todo", triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id="local-resource-atomic-run",
                          agent_id=agent.id, status="queued", originator_id="alice",
                          summary="initial queued summary")
        self.db.add(run)
        self.db.commit()
        before = (resource.url, resource.executor_id, resource.execution_mode,
                  resource.label, resource.position)

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource.id}",
            json={"local_path": "/home/alice/work/new", "execution_mode": "invalid-mode",
                  "label": "must roll back", "position": 20},
        )

        self.assertEqual(400, response.status_code, response.text)
        self.db.refresh(resource)
        self.db.refresh(run)
        self.assertEqual(before, (resource.url, resource.executor_id, resource.execution_mode,
                                  resource.label, resource.position))
        self.assertEqual("queued", run.status)
        self.assertIsNone(run.cancel_requested_at)
        self.assertIsNone(run.finished_at)
        self.assertEqual("initial queued summary", run.summary)
        self.assertEqual(0, self.db.query(ExecutionEvent).filter_by(run_id=run.run_id).count())

    def test_local_directory_is_bound_to_owner_executor_and_path_is_redacted_for_members(self):
        from models.project_resource import ProjectResource

        self.db.query(Project).filter_by(id=self.project_id).one().visibility = "public"
        self._add_executor()
        alice = self.client("alice")
        response = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/work/service", "execution_mode": "in_place",
        })
        self.assertEqual(response.status_code, 201, response.text)
        resource = response.json()["resource"]
        self.assertEqual(resource["executor_id"], "executor-alice")
        self.assertEqual(resource["execution_mode"], "in_place")
        self.assertEqual(resource["url"], "/home/alice/work/service")

        bob = self.client("bob")
        detail = bob.get(f"/api/projects/{self.project_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["resources"][0]["url"], "")
        self.assertTrue(detail.json()["resources"][0]["path_configured"])
        listed = bob.get(f"/api/projects/{self.project_id}/resources").json()
        self.assertEqual(listed["resources"][0]["url"], "")
        self.assertEqual(alice.get(f"/api/projects/{self.project_id}/resources").json()["resources"][0]["url"],
                         "/home/alice/work/service")
        self.assertNotIn("/home/alice/work/service", str(detail.json()))

        saved = self.db.query(ProjectResource).filter_by(project_id=self.project_id).one()
        self.assertEqual(saved.executor_id, "executor-alice")

    def test_repo_and_local_resource_add_persist_from_fresh_mysql_session_without_creating_path(self):
        from pathlib import Path

        executor = self._add_executor()
        configured_path = Path(self.tmp.name) / "configured-but-not-created"
        self.assertFalse(configured_path.exists())
        alice = self.client("alice")

        repo_response = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "github_repo",
            "url": "https://github.com/example/persist-only.git",
            "ref": "release/1.2",
            "default_branch_hint": "main",
            "label": "source",
            "position": 3,
        })
        self.assertEqual(201, repo_response.status_code, repo_response.text)
        local_response = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "local_directory",
            "executor_id": executor.id,
            "local_path": str(configured_path),
            "execution_mode": "in_place",
            "label": "workspace",
            "position": 4,
        })
        self.assertEqual(201, local_response.status_code, local_response.text)
        self.assertFalse(configured_path.exists(), "resource binding must not create the configured path")

        # Read through a distinct SQLAlchemy session so the assertion covers
        # committed MySQL state rather than the request session identity map.
        fresh_session = self.Session()
        try:
            rows = fresh_session.query(ProjectResource).filter_by(
                project_id=self.project_id,
            ).order_by(ProjectResource.position, ProjectResource.id).all()
            self.assertEqual(2, len(rows))
            repo, local = rows
            self.assertEqual(
                ("github_repo", "https://github.com/example/persist-only.git", "release/1.2",
                 "main", "source", 3, "alice"),
                (repo.type, repo.url, repo.ref, repo.default_branch_hint,
                 repo.label, repo.position, repo.created_by),
            )
            self.assertEqual(
                ("local_directory", str(configured_path), executor.id, "in_place",
                 "workspace", 4, "alice"),
                (local.type, local.url, local.executor_id, local.execution_mode,
                 local.label, local.position, local.created_by),
            )
        finally:
            fresh_session.close()
        self.assertFalse(configured_path.exists(), "fresh-session readback must not create the path")

    def test_resource_list_acl_shape_order_empty_and_workspace_isolation(self):
        from models.project import ProjectMember
        from models.workspace import Workspace

        self._add_executor()
        private_project = self.db.query(Project).filter_by(id=self.project_id).one()
        private_project.name = "Private mixed resources"
        private_repo = ProjectResource(
            project_id=self.project_id, type="github_repo",
            url="https://github.com/example/private.git", ref="release",
            default_branch_hint="main", label="Repository", position=2, created_by="alice",
        )
        private_local = ProjectResource(
            project_id=self.project_id, type="local_directory",
            url="/home/alice/work/private", executor_id="executor-alice",
            execution_mode="worktree", label="Checkout", position=1, created_by="alice",
        )
        public_project = Project(
            owner_id="alice", workspace_id=private_project.workspace_id,
            name="Public mixed resources", visibility="public",
        )
        empty_project = Project(
            owner_id="alice", workspace_id=private_project.workspace_id,
            name="Empty resource list",
        )
        foreign_workspace = Workspace(
            name="Resource list foreign workspace", slug="resource-list-foreign-workspace",
            created_by="alice",
        )
        self.db.add_all((private_repo, private_local, public_project, empty_project, foreign_workspace))
        self.db.flush()
        public_repo = ProjectResource(
            project_id=public_project.id, type="github_repo",
            url="https://github.com/example/public.git", ref="main",
            label="Public repo", position=2, created_by="alice",
        )
        public_local = ProjectResource(
            project_id=public_project.id, type="local_directory",
            url="/home/alice/work/public", executor_id="executor-alice",
            execution_mode="in_place", label="Public local", position=1, created_by="alice",
        )
        foreign_project = Project(
            owner_id="alice", workspace_id=foreign_workspace.id,
            name="Foreign workspace resource list",
        )
        self.db.add_all((public_repo, public_local, foreign_project,
                         ProjectMember(project_id=self.project_id, user_id="bob", added_by="alice")))
        self.db.commit()

        private_url = f"/api/projects/{self.project_id}/resources"
        owner_list = self.client("alice").get(private_url)
        self.assertEqual(200, owner_list.status_code, owner_list.text)
        owner_rows = owner_list.json()["resources"]
        self.assertEqual(2, owner_list.json()["total"])
        self.assertEqual([private_local.id, private_repo.id], [row["id"] for row in owner_rows])
        self.assertEqual("/home/alice/work/private", owner_rows[0]["url"])
        self.assertEqual("https://github.com/example/private.git", owner_rows[1]["url"])

        member_list = self.client("bob").get(private_url)
        self.assertEqual(200, member_list.status_code, member_list.text)
        member_rows = member_list.json()["resources"]
        self.assertEqual(2, member_list.json()["total"])
        self.assertEqual([private_local.id, private_repo.id], [row["id"] for row in member_rows])
        self.assertEqual("", member_rows[0]["url"])
        self.assertTrue(member_rows[0]["path_configured"])
        self.assertNotIn("/home/alice/work/private", member_list.text)

        public_list = self.client("bob").get(f"/api/projects/{public_project.id}/resources")
        self.assertEqual(200, public_list.status_code, public_list.text)
        public_body = public_list.json()
        self.assertEqual(2, public_body["total"])
        self.assertEqual(["Public local", "Public repo"],
                         [row["label"] for row in public_body["resources"]])
        self.assertEqual(["", ""], [row["url"] for row in public_body["resources"]])
        self.assertTrue(public_body["resources"][0]["path_configured"])
        for row in public_body["resources"]:
            for hidden in ("id", "executor_id", "created_by"):
                self.assertNotIn(hidden, row)
        self.assertNotIn("/home/alice/work/public", public_list.text)
        self.assertNotIn("https://github.com/example/public.git", public_list.text)

        admin_list = self.client("root").get(private_url)
        self.assertEqual(200, admin_list.status_code, admin_list.text)
        self.assertEqual(2, admin_list.json()["total"])
        self.assertEqual("/home/alice/work/private",
                         admin_list.json()["resources"][0]["url"])

        empty_list = self.client("alice").get(f"/api/projects/{empty_project.id}/resources")
        self.assertEqual({"resources": [], "total": 0}, empty_list.json())
        missing = self.client("alice").get("/api/projects/99999999/resources")
        foreign = self.client("alice").get(f"/api/projects/{foreign_project.id}/resources")
        self.assertEqual(404, missing.status_code, missing.text)
        self.assertEqual(404, foreign.status_code, foreign.text)

    def test_local_directory_worktree_mode_can_be_created_and_updated(self):
        self._add_executor(local_worktree=True)
        alice = self.client("alice")
        endpoint = f"/api/projects/{self.project_id}/resources"
        created = alice.post(endpoint, json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/work/service", "execution_mode": "worktree",
        })
        self.assertEqual(created.status_code, 201, created.text)
        resource = created.json()["resource"]
        self.assertEqual(resource["execution_mode"], "worktree")
        updated = alice.put(f"{endpoint}/{resource['id']}", json={"execution_mode": "in_place"})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["resource"]["execution_mode"], "in_place")

    def test_local_directory_executor_can_be_changed_to_another_owned_executor(self):
        from models.project_resource import ProjectResource

        self._add_executor("executor-alice")
        self._add_executor("executor-alice-2")
        alice = self.client("alice")
        created = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/work/service", "execution_mode": "in_place",
        })
        self.assertEqual(created.status_code, 201, created.text)
        resource_id = created.json()["resource"]["id"]

        updated = alice.put(f"/api/projects/{self.project_id}/resources/{resource_id}", json={
            "executor_id": "executor-alice-2",
        })

        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["resource"]["executor_id"], "executor-alice-2")
        saved = self.db.query(ProjectResource).filter_by(id=resource_id).one()
        self.assertEqual(saved.executor_id, "executor-alice-2")

    def test_local_directory_executor_update_rejects_other_owner_and_duplicate(self):
        self._add_executor("executor-alice")
        self._add_executor("executor-alice-2")
        self._add_executor("executor-bob", "bob")
        alice = self.client("alice")
        endpoint = f"/api/projects/{self.project_id}/resources"
        first = alice.post(endpoint, json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/work/service", "execution_mode": "in_place",
        })
        second = alice.post(endpoint, json={
            "type": "local_directory", "executor_id": "executor-alice-2",
            "local_path": "/home/alice/other", "execution_mode": "in_place",
        })
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 201, second.text)
        first_id, second_id = first.json()["resource"]["id"], second.json()["resource"]["id"]

        other_owner = alice.put(f"{endpoint}/{first_id}", json={"executor_id": "executor-bob"})
        duplicate = alice.put(f"{endpoint}/{first_id}", json={"executor_id": "executor-alice-2"})

        self.assertEqual(other_owner.status_code, 404, other_owner.text)
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        resources = self.db.query(ProjectResource).filter(
            ProjectResource.id.in_([first_id, second_id])
        ).order_by(ProjectResource.id).all()
        self.assertEqual([resource.executor_id for resource in resources],
                         ["executor-alice", "executor-alice-2"])

    def test_local_directory_executor_change_cancels_queued_remote_run(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.runtime_registry import RuntimeRegistry

        self._add_executor("executor-alice")
        self._add_executor("executor-alice-2")
        runtime = self.db.query(RuntimeRegistry).filter_by(executor_id="executor-alice").one()
        resource = ProjectResource(project_id=self.project_id, type="local_directory",
                                   url="/home/alice/work/service", ref="",
                                   executor_id="executor-alice", execution_mode="in_place",
                                   created_by="alice")
        agent = Agent(owner_id="alice", name="configured agent", runtime="codex",
                      runtime_registry_id=runtime.id, model_provider="cli", model_name="",
                      api_key_encrypted="")
        self.db.add_all([resource, agent])
        self.db.flush()
        item = WorkItem(project_id=self.project_id, creator_id="alice", title="queued task",
                        status="todo", triage_state="triaged", assignee_kind="agent",
                        assignee_id=str(agent.id))
        self.db.add(item)
        self.db.flush()
        run = WorkItemRun(work_item_id=item.id, run_id="executor-update-run",
                          agent_id=agent.id, status="queued", originator_id="alice")
        self.db.add(run)
        self.db.commit()

        response = self.client("alice").put(
            f"/api/projects/{self.project_id}/resources/{resource.id}",
            json={"executor_id": "executor-alice-2"},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.db.refresh(run)
        self.assertEqual(run.status, "cancelled")
        self.assertIn("项目资源已变更", run.summary)

    def test_local_directory_worktree_requires_executor_capability(self):
        self._add_executor()
        response = self.client("alice").post(f"/api/projects/{self.project_id}/resources", json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/work/service", "execution_mode": "worktree",
        })
        self.assertEqual(response.status_code, 400, response.text)
        self.assertIn("worktree", response.text.lower())

    def test_local_directory_requires_executor_capability(self):
        self._add_executor(local_directory=False)
        response = self.client("alice").post(f"/api/projects/{self.project_id}/resources", json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/work/service", "execution_mode": "in_place",
        })
        self.assertEqual(response.status_code, 400, response.text)
        self.assertIn("能力", response.text)

    def test_local_directory_requires_active_task_capable_owner_executor(self):
        alice = self.client("alice")
        self._add_executor("executor-bob", "bob")
        wrong_owner = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "local_directory", "executor_id": "executor-bob",
            "local_path": "/home/bob/work", "execution_mode": "in_place",
        })
        self.assertEqual(wrong_owner.status_code, 404)

        self._add_executor("executor-revoked", "alice", revoked=True)
        revoked = alice.post(f"/api/projects/{self.project_id}/resources", json={
            "type": "local_directory", "executor_id": "executor-revoked",
            "local_path": "/home/alice/work", "execution_mode": "in_place",
        })
        self.assertEqual(revoked.status_code, 404)

    def test_local_directory_is_unique_per_executor_and_path_input_is_syntax_checked(self):
        alice = self.client("alice")
        self._add_executor()
        endpoint = f"/api/projects/{self.project_id}/resources"
        first = alice.post(endpoint, json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/work", "execution_mode": "in_place",
        })
        self.assertEqual(first.status_code, 201, first.text)
        duplicate = alice.post(endpoint, json={
            "type": "local_directory", "executor_id": "executor-alice",
            "local_path": "/home/alice/other", "execution_mode": "in_place",
        })
        self.assertEqual(duplicate.status_code, 409)
        for path in ("relative/path", "", "/tmp/has\ncontrol"):
            rejected = alice.post(endpoint, json={
                "type": "local_directory", "executor_id": "executor-alice",
                "local_path": path, "execution_mode": "in_place",
            })
            self.assertEqual(rejected.status_code, 400, rejected.text)

    def test_local_path_is_not_injected_into_agent_project_prompt_context(self):
        self._add_executor()
        self.db.add(ProjectResource(
            project_id=self.project_id, type="local_directory", url="/home/alice/private/source",
            executor_id="executor-alice", execution_mode="in_place", created_by="alice",
        ))
        self.db.commit()
        from services.chat_service import _project_context
        context = _project_context(self.db, self.project_id, "alice")
        self.assertNotIn("/home/alice/private/source", context)


if __name__ == "__main__":
    unittest.main()
