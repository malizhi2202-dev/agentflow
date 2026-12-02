"""User-scoped CLI task assignment contract."""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from urllib.parse import urlsplit


CLI = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"


class IssueAssignCliTests(unittest.TestCase):
    def serve(self, *, name="Alpha", members=None, agents=None, teams=None,
              directory_status=200, assignment_status=200):
        seen = []
        members = members if members is not None else [{"id": 1, "user_id": "alice", "name": "Alice"}]
        agents = agents if agents is not None else [{"id": 11, "name": name}]
        teams = teams if teams is not None else [
            {"id": 5, "name": "Team One", "status": "active", "leader_agent_id": 11}
        ]

        class Handler(BaseHTTPRequestHandler):
            def _json(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                seen.append(("GET", self.path, self.headers.get("Authorization"),
                             self.headers.get("X-Workspace-ID")))
                if directory_status != 200:
                    self._json(directory_status, {"detail": "directory unavailable"})
                    return
                if self.path == "/api/workspaces/42/members":
                    self._json(200, {"members": members})
                elif urlsplit(self.path).path == "/api/agents":
                    self._json(200, {"agents": agents, "total": len(agents)})
                elif self.path == "/api/teams":
                    self._json(200, {"teams": teams})
                else:
                    self._json(404, {"detail": "not found"})

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                seen.append(("POST", self.path, payload, self.headers.get("Authorization"),
                             self.headers.get("X-Workspace-ID")))
                if assignment_status != 200:
                    self._json(assignment_status, {"detail": "assignment rejected"})
                else:
                    self._json(200, {"ok": True, "task": {"id": 17, **payload}, "run": None})

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 5)
        self.addCleanup(server.shutdown)
        return server, seen

    def run_cli(self, server, *args):
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            env={**os.environ,
                 "AGENTFLOW_API_URL": f"http://127.0.0.1:{server.server_port}",
                 "AGENTFLOW_API_TOKEN": "test-pat",
                 "AGENTFLOW_WORKSPACE_ID": "",
                 "AGENTFLOW_CLI_CONFIG": "/tmp/agentflow-cli-issue-no-config.json"},
            capture_output=True, text=True, check=False,
        )

    def test_assign_by_name_uses_workspace_directory_and_can_suppress_run(self):
        server, seen = self.serve()
        result = self.run_cli(server, "issue", "assign", "17", "--workspace-id", "42",
                              "--to", "Alpha", "--no-start", "--expected-revision", "4",
                              "--output", "json")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["task"]["assignee_kind"], "agent")
        posts = [row for row in seen if row[0] == "POST"]
        self.assertEqual(posts, [("POST", "/api/tasks/17/assign",
                                  {"assignee_kind": "agent", "assignee_id": "11", "start": False,
                                   "expected_revision": 4},
                                  "Bearer test-pat", "42")])
        self.assertEqual({row[1] for row in seen if row[0] == "GET"}, {
            "/api/workspaces/42/members", "/api/agents?workspace_id=42", "/api/teams",
        })
        self.assertTrue(all((row[2], row[3]) == ("Bearer test-pat", "42")
                            for row in seen if row[0] == "GET"))

    def test_assign_by_id_and_unassign_send_explicit_actor_pair(self):
        server, seen = self.serve()
        result = self.run_cli(server, "issue", "assign", "17", "--workspace-id", "42",
                              "--to-id", "alice", "--output", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([row[2] for row in seen if row[0] == "POST"], [
            {"assignee_kind": "member", "assignee_id": "alice"},
        ])

        server2, seen2 = self.serve()
        unassigned = self.run_cli(server2, "issue", "assign", "17", "--workspace-id", "42",
                                  "--unassign", "--output", "json")
        self.assertEqual(unassigned.returncode, 0, unassigned.stderr)
        self.assertEqual([row[2] for row in seen2 if row[0] == "POST"], [
            {"assignee_kind": None, "assignee_id": None},
        ])

    def test_ambiguous_name_and_invalid_flag_combinations_do_not_write(self):
        server, seen = self.serve(agents=[
            {"id": 11, "name": "Alpha"}, {"id": 12, "name": "Alpha Two"},
        ])
        ambiguous = self.run_cli(server, "issue", "assign", "17", "--workspace-id", "42",
                                 "--to", "Al", "--output", "json")
        self.assertEqual(ambiguous.returncode, 1, ambiguous.stderr)
        self.assertIn("匹配多个负责人", ambiguous.stderr)
        self.assertFalse(any(row[0] == "POST" for row in seen))

        server2, seen2 = self.serve()
        invalid = self.run_cli(server2, "issue", "assign", "17", "--workspace-id", "42",
                               "--to", "Alpha", "--to-id", "11")
        self.assertNotEqual(invalid.returncode, 0)
        self.assertFalse(seen2)

        invalid_unassign = self.run_cli(server2, "issue", "assign", "17", "--workspace-id", "42",
                                        "--unassign", "--no-start")
        self.assertNotEqual(invalid_unassign.returncode, 0)
        self.assertFalse(seen2)

    def test_workspace_and_directory_failures_do_not_write(self):
        server, seen = self.serve()
        missing = self.run_cli(server, "issue", "assign", "17", "--to-id", "11")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("需要 --workspace-id", missing.stderr)
        invalid = self.run_cli(server, "issue", "assign", "17", "--workspace-id", "0",
                               "--to-id", "11")
        self.assertEqual(invalid.returncode, 1)
        self.assertIn("workspace_id 必须是正整数", invalid.stderr)
        self.assertFalse(seen)

        unavailable_server, unavailable_seen = self.serve(directory_status=503)
        unavailable = self.run_cli(unavailable_server, "issue", "assign", "17",
                                   "--workspace-id", "42", "--to-id", "11")
        self.assertEqual(unavailable.returncode, 1)
        self.assertIn("无法读取工作区负责人目录", unavailable.stderr)
        self.assertFalse(any(row[0] == "POST" for row in unavailable_seen))

    def test_http_assignment_error_does_not_echo_bearer_token(self):
        server, seen = self.serve(assignment_status=401)
        result = self.run_cli(server, "issue", "assign", "17", "--workspace-id", "42",
                              "--to-id", "11")
        self.assertEqual(result.returncode, 1)
        self.assertIn("HTTP 401", result.stderr)
        self.assertIn("auth login", result.stderr)
        self.assertNotIn("test-pat", result.stderr)
        self.assertTrue(any(row[0] == "POST" for row in seen))


if __name__ == "__main__":
    unittest.main()
