"""Project CLI request, workspace and ID/name resolution contract."""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from urllib.parse import parse_qs, urlsplit


CLI = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"


class ProjectCliTests(unittest.TestCase):
    def run_cli(self, server, *args):
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            env={**os.environ, "AGENTFLOW_API_URL": f"http://127.0.0.1:{server.server_port}",
                 "AGENTFLOW_API_TOKEN": "test-pat", "AGENTFLOW_WORKSPACE_ID": "42",
                 "AGENTFLOW_CLI_CONFIG": "/tmp/agentflow-cli-project-no-config.json"},
            capture_output=True, text=True, check=False,
        )

    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server

    def test_list_uses_authenticated_workspace_and_planning_status(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization"), self.headers.get("X-Workspace-ID")))
                if urlsplit(self.path).path == "/api/projects":
                    payload = {"projects": [{"id": 7, "name": "编译器",
                                               "planning_status": "in_progress"}], "total": 1}
                else:
                    payload = {"groups": [], "group_total": 0, "limit": 500, "offset": 0}
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "list", "--status", "in_progress", "--output", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [{
            "id": 7, "name": "编译器", "planning_status": "in_progress",
            "title": "编译器", "status": "in_progress", "issue_count": 0, "done_count": 0,
        }])
        self.assertEqual(2, len(seen))
        project_path, auth, workspace = seen[0]
        count_path, count_auth, count_workspace = seen[1]
        self.assertEqual(urlsplit(project_path).path, "/api/projects")
        self.assertEqual(parse_qs(urlsplit(project_path).query), {"planning_status": ["in_progress"]})
        self.assertEqual(urlsplit(count_path).path, "/api/tasks/groups")
        self.assertEqual(parse_qs(urlsplit(count_path).query), {
            "group_by": ["project_status"], "include_archived": ["true"],
            "limit": ["500"], "offset": ["0"],
        })
        self.assertEqual((auth, workspace, count_auth, count_workspace),
                         ("Bearer test-pat", "42", "Bearer test-pat", "42"))

    def test_list_empty_response_is_stable_in_json_and_table_modes(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization"),
                             self.headers.get("X-Workspace-ID")))
                body = json.dumps({"projects": [], "total": 0}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        json_result = self.run_cli(server, "project", "list", "--output", "json")
        self.assertEqual(0, json_result.returncode, json_result.stderr)
        self.assertEqual([], json.loads(json_result.stdout))

        table_result = self.run_cli(server, "project", "list", "--output", "table")
        self.assertEqual(0, table_result.returncode, table_result.stderr)
        self.assertEqual("ID  TITLE  STATUS  LEAD  CREATED\n", table_result.stdout)
        self.assertEqual([("/api/projects", "Bearer test-pat", "42")] * 2, seen)

    def test_list_output_matches_mutica_cli_fields_and_table_columns(self):
        payload = {
            "projects": [
                {"id": 9, "name": "编译器", "planning_status": "completed", "status": "running",
                 "lead_kind": "agent", "lead_id": "21", "lead_name": "架构 Agent",
                 "resources": [{"id": 1}, {"id": 2}],
                 "created_at": "2026-11-30T09:10:00", "updated_at": "2026-11-30T09:20:00"},
                {"id": 8, "name": "旧项目", "planning_status": "planned", "status": "pending",
                 "lead_kind": None, "lead_id": None, "lead_name": "未设置",
                 "resources": [],
                 "created_at": "2026-11-29T08:00:00", "updated_at": "2026-11-29T08:10:00"},
            ],
            "total": 99,
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if urlsplit(self.path).path == "/api/tasks/groups":
                    response = {"groups": [
                        {"project_id": 9, "status": "done", "done": True, "count": 4},
                        {"project_id": 8, "status": "todo", "done": False, "count": 1},
                    ], "group_total": 2, "limit": 500, "offset": 0}
                else:
                    response = payload
                body = json.dumps(response, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        json_result = self.run_cli(server, "project", "list", "--output", "json")
        self.assertEqual(0, json_result.returncode, json_result.stderr)
        rows = json.loads(json_result.stdout)
        self.assertIsInstance(rows, list)
        self.assertEqual(2, len(rows))
        self.assertEqual(("编译器", "completed", "running", "agent", "21"),
                         (rows[0].get("title"), rows[0].get("status"), rows[0].get("runtime_status"),
                          rows[0].get("lead_type"), rows[0].get("lead_id")))
        self.assertEqual((2, 0), (rows[0].get("resource_count"), rows[1].get("resource_count")))
        self.assertEqual((4, 4, 1, 0), (rows[0].get("issue_count"), rows[0].get("done_count"),
                                        rows[1].get("issue_count"), rows[1].get("done_count")))
        self.assertEqual(("编译器", "completed", "completed", "agent"),
                         (rows[0].get("name"), rows[0].get("planning_status"), rows[0].get("status"),
                          rows[0].get("lead_kind")))

        table_result = self.run_cli(server, "project", "list", "--output", "table")
        self.assertEqual(0, table_result.returncode, table_result.stderr)
        lines = table_result.stdout.splitlines()
        self.assertEqual("ID  TITLE  STATUS  LEAD  CREATED", lines[0])
        self.assertEqual(["9", "编译器", "completed", "agent:架构 Agent", "2026-11-30"],
                         lines[1].split("  "))
        self.assertEqual(["8", "旧项目", "planned", "", "2026-11-29"],
                         lines[2].split("  "))

    def test_list_adds_paginated_acl_visible_task_counts(self):
        projects = [
            {"id": 9, "name": "编译器", "planning_status": "in_progress",
             "created_at": "2026-11-30T09:10:00", "resources": []},
            {"id": 8, "name": "数据管道", "planning_status": "planned",
             "created_at": "2026-11-29T08:00:00", "resources": []},
            {"id": 7, "name": "空项目", "planning_status": "planned",
             "created_at": "2026-11-28T08:00:00", "resources": []},
        ]
        seen_offsets = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urlsplit(self.path)
                if parsed.path == "/api/projects":
                    response = {"projects": projects, "total": 99}
                else:
                    query = parse_qs(parsed.query)
                    self.assert_task_count_query(parsed.path, query)
                    offset = int(query["offset"][0])
                    seen_offsets.append(offset)
                    pages = {
                        0: [{"project_id": 9, "status": "done", "done": True, "count": 2}],
                        1: [
                            {"project_id": 8, "status": "done", "done": True, "count": 1},
                            {"project_id": 8, "status": "backlog", "done": False, "count": 3},
                        ],
                    }
                    response = {"groups": pages[offset], "group_total": 3,
                                "limit": 500, "offset": offset}
                body = json.dumps(response, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def assert_task_count_query(self, path, query):
                if path != "/api/tasks/groups":
                    raise AssertionError(f"unexpected CLI request: {path}")
                if query.get("group_by") != ["project_status"]:
                    raise AssertionError(f"wrong group contract: {query}")
                if query.get("include_archived") != ["true"]:
                    raise AssertionError(f"archived tasks were excluded: {query}")

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "list", "--output", "json")
        self.assertEqual(0, result.returncode, result.stderr)
        rows = json.loads(result.stdout)
        self.assertEqual([(9, 2, 2), (8, 4, 1), (7, 0, 0)],
                         [(row["id"], row.get("issue_count"), row.get("done_count")) for row in rows])
        self.assertEqual([0, 1], seen_offsets)

    def test_get_resolves_exact_project_name_then_reads_numeric_id(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urlsplit(self.path)
                seen.append(self.path)
                if parsed.path == "/api/projects":
                    payload = {"projects": [{"id": 7, "name": "编译器"}], "total": 1}
                elif parsed.path == "/api/projects/7":
                    payload = {"id": 7, "name": "编译器", "planning_status": "planned"}
                elif parsed.path == "/api/tasks/groups":
                    payload = {"groups": [], "group_total": 0, "limit": 500, "offset": 0}
                else:
                    self.send_error(404)
                    return
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "get", "编译器", "--output", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["id"], 7)
        self.assertEqual(["/api/projects", "/api/projects/7", "/api/tasks/groups"],
                         [urlsplit(path).path for path in seen])

    def test_get_json_maps_mutica_fields_and_acl_visible_task_counts(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urlsplit(self.path)
                seen.append((self.path, self.headers.get("Authorization"),
                             self.headers.get("X-Workspace-ID")))
                if parsed.path == "/api/projects/7":
                    response = {
                        "id": 7, "workspace_id": 42, "name": "编译器", "description": "项目说明",
                        "planning_status": "in_progress", "status": "running",
                        "lead_kind": "agent", "lead_id": "21", "lead_name": "架构 Agent",
                        "resources": [{"id": 1}, {"id": 2}], "created_at": "2026-11-30T08:00:00",
                    }
                elif parsed.path == "/api/tasks/groups":
                    response = {"groups": [
                        {"project_id": 7, "status": "done", "done": True, "count": 2},
                        {"project_id": 7, "status": "todo", "done": False, "count": 3},
                    ], "group_total": 2, "limit": 500, "offset": 0}
                else:
                    self.send_error(404)
                    return
                body = json.dumps(response, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "get", "7", "--output", "json")
        self.assertEqual(0, result.returncode, result.stderr)
        row = json.loads(result.stdout)
        self.assertEqual(("编译器", "in_progress", "running", "agent", 2, 5, 2), (
            row.get("title"), row.get("status"), row.get("runtime_status"), row.get("lead_type"),
            row.get("resource_count"), row.get("issue_count"), row.get("done_count"),
        ))
        self.assertEqual("编译器", row["name"])
        self.assertIn("2", result.stderr)
        self.assertEqual("/api/projects/7", urlsplit(seen[0][0]).path)
        self.assertEqual("/api/tasks/groups", urlsplit(seen[1][0]).path)
        self.assertEqual({"group_by": ["project_status"], "include_archived": ["true"],
                          "limit": ["500"], "offset": ["0"]},
                         parse_qs(urlsplit(seen[1][0]).query))
        self.assertEqual([("Bearer test-pat", "42"), ("Bearer test-pat", "42")],
                         [(auth, workspace) for _, auth, workspace in seen])

    def test_get_table_matches_mutica_project_detail_columns(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/api/projects/7":
                    self.send_error(404)
                    return
                body = json.dumps({
                    "id": 7, "name": "编译器", "description": "项目说明",
                    "planning_status": "paused", "status": "running",
                    "lead_kind": "agent", "lead_id": "21", "lead_name": "架构 Agent",
                    "resources": [],
                }, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "get", "7", "--output", "table")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("ID  TITLE  STATUS  LEAD  DESCRIPTION", result.stdout.splitlines()[0])
        self.assertEqual(["7", "编译器", "paused", "agent:架构 Agent", "项目说明"],
                         result.stdout.splitlines()[1].split("  "))

    def test_get_rejects_ambiguous_name_without_reading_an_arbitrary_project(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                payload = {"projects": [{"id": 7, "name": "重名"}, {"id": 8, "name": "重名"}], "total": 2}
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "get", "重名", "--output", "json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("匹配多个项目", result.stderr)
        self.assertEqual(seen, ["/api/projects"])

    def test_get_rejects_zero_numeric_id_before_network_call(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_error(500)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "get", "0", "--output", "json")
        self.assertEqual(1, result.returncode)
        self.assertIn("project_id 必须是正整数", result.stderr)
        self.assertEqual([], seen)

    def test_get_treats_unknown_non_numeric_reference_as_name_not_project_id(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                body = json.dumps({"projects": [], "total": 0}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        reference = "not-a-uuid"
        result = self.run_cli(server, "project", "get", reference, "--output", "json")
        self.assertEqual(1, result.returncode)
        self.assertIn(f"找不到项目：{reference}", result.stderr)
        self.assertEqual(["/api/projects"], seen)

    def test_invalid_workspace_id_is_rejected_before_network_call(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_error(500)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = subprocess.run(
            [sys.executable, str(CLI), "project", "list"],
            env={**os.environ, "AGENTFLOW_API_URL": f"http://127.0.0.1:{server.server_port}",
                 "AGENTFLOW_API_TOKEN": "test-pat", "AGENTFLOW_WORKSPACE_ID": "0",
                 "AGENTFLOW_CLI_CONFIG": "/tmp/agentflow-cli-project-no-config.json"},
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("workspace_id 必须是正整数", result.stderr)

    def test_status_resolves_name_and_updates_planning_status(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.command, self.path))
                if urlsplit(self.path).path == "/api/tasks/groups":
                    payload = {"groups": [], "group_total": 0, "limit": 500, "offset": 0}
                else:
                    payload = {"projects": [{"id": 7, "name": "编译器"}], "total": 1}
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.command, self.path, body, self.headers.get("X-Workspace-ID")))
                response = json.dumps({"id": 7, "name": "编译器", **body}, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "status", "编译器", "paused", "--output", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["planning_status"], "paused")
        self.assertEqual(seen[0], ("GET", "/api/projects"))
        self.assertEqual(urlsplit(seen[1][1]).path, "/api/tasks/groups")
        self.assertEqual(parse_qs(urlsplit(seen[1][1]).query), {
            "group_by": ["project_status"], "include_archived": ["true"],
            "limit": ["500"], "offset": ["0"],
        })
        self.assertEqual(seen[2], ("PUT", "/api/projects/7", {"planning_status": "paused"}, "42"))

    def test_update_maps_title_and_status_and_preserves_explicit_date_clear(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.command, self.path))
                if urlsplit(self.path).path == "/api/tasks/groups":
                    payload = {"groups": [], "group_total": 0, "limit": 500, "offset": 0}
                else:
                    payload = {"projects": [{"id": 7, "name": "编译器"}], "total": 1}
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.command, self.path, body))
                response = json.dumps({"id": 7, "name": "编译器", **body}, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "update", "编译器", "--title", "编译器 2",
                              "--status", "in_progress", "--start-date", "", "--output", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(seen, [("GET", "/api/projects"),
                                ("GET", "/api/tasks/groups?group_by=project_status&include_archived=true&limit=500&offset=0"),
                                ("PUT", "/api/projects/7", {"name": "编译器 2",
                                                               "planning_status": "in_progress",
                                                               "start_date": ""})])

    def test_update_output_matches_mutica_project_fields_in_json_and_table(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, payload):
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                parsed = urlsplit(self.path)
                seen.append((self.command, self.path))
                if parsed.path == "/api/projects":
                    self._respond({"projects": [{"id": 7, "name": "编译器"}], "total": 1})
                elif parsed.path == "/api/tasks/groups":
                    query = parse_qs(parsed.query)
                    expected = {"group_by": ["project_status"],
                                "include_archived": ["true"], "limit": ["500"],
                                "offset": ["0"]}
                    if query != expected:
                        raise AssertionError(f"unexpected task-count query: {query}")
                    self._respond({"groups": [
                        {"project_id": 7, "status": "done", "done": True, "count": 1},
                        {"project_id": 7, "status": "todo", "done": False, "count": 3},
                    ], "group_total": 2, "limit": 500, "offset": 0})
                else:
                    self.fail(f"unexpected GET {self.path}")

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.command, self.path, body))
                self._respond({
                    "id": 7, "name": body.get("name", "编译器"),
                    "planning_status": body.get("planning_status", "planned"),
                    "status": "pending", **body,
                })

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        json_result = self.run_cli(
            server, "project", "update", "编译器", "--title", "编译器 2",
            "--status", "paused", "--output", "json",
        )
        self.assertEqual(0, json_result.returncode, json_result.stderr)
        row = json.loads(json_result.stdout)
        self.assertEqual(("编译器 2", "paused", "pending"), (
            row["title"], row["status"], row["runtime_status"],
        ))
        self.assertEqual((4, 1), (row["issue_count"], row["done_count"]))

        table_result = self.run_cli(
            server, "project", "update", "编译器", "--title", "编译器 3",
            "--status", "in_progress", "--output", "table",
        )
        self.assertEqual(0, table_result.returncode, table_result.stderr)
        self.assertEqual("ID  TITLE  STATUS\n7  编译器 3  in_progress", table_result.stdout.strip())
        self.assertEqual([
            ("GET", "/api/projects"),
            ("GET", "/api/tasks/groups?group_by=project_status&include_archived=true&limit=500&offset=0"),
            ("PUT", "/api/projects/7", {"name": "编译器 2", "planning_status": "paused"}),
            ("GET", "/api/projects"),
            ("PUT", "/api/projects/7", {"name": "编译器 3", "planning_status": "in_progress"}),
        ], seen)

    def test_update_json_does_not_mutate_when_task_count_preflight_fails(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = urlsplit(self.path).path
                seen.append((self.command, self.path))
                if path == "/api/projects":
                    return self._respond(200, {"projects": [{"id": 7, "name": "编译器"}], "total": 1})
                if path == "/api/tasks/groups":
                    return self._respond(503, {"detail": "count service unavailable"})
                return self._respond(404, {"detail": "not found"})

            def do_PUT(self):
                seen.append((self.command, self.path))
                return self._respond(200, {"id": 7, "name": "should not persist"})

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(
            server, "project", "update", "编译器", "--title", "新标题", "--output", "json",
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("HTTP 503", result.stderr)
        self.assertEqual([
            ("GET", "/api/projects"),
            ("GET", "/api/tasks/groups?group_by=project_status&include_archived=true&limit=500&offset=0"),
        ], seen)

    def test_update_maps_user_lead_alias_to_member_kind(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if urlsplit(self.path).path == "/api/tasks/groups":
                    payload = {"groups": [], "group_total": 0, "limit": 500, "offset": 0}
                else:
                    payload = {"projects": [{"id": 7, "name": "编译器"}], "total": 1}
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, body))
                response = json.dumps({"id": 7, "name": "编译器", **body}, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "update", "编译器", "--lead", "user:alice",
                              "--output", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(seen, [("/api/projects/7", {"lead_kind": "member", "lead_id": "alice"})])

    def test_update_resolves_display_names_exact_before_unique_partial_match(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = urlsplit(self.path).path
                if path == "/api/tasks/groups":
                    return self._respond(200, {"groups": [], "group_total": 0,
                                               "limit": 500, "offset": 0})
                seen.append((self.path, self.headers.get("X-Workspace-ID")))
                if self.path == "/api/workspaces/42/members":
                    return self._respond(200, {"members": [
                        {"user_id": "alice", "name": "Alice"},
                        {"user_id": "bob", "name": "Alice Cooper"},
                    ]})
                if self.path == "/api/agents":
                    return self._respond(200, {"agents": [
                        {"id": 31, "name": "Alice Automation"},
                        {"id": 32, "name": "Deploy Agent"},
                    ]})
                return self._respond(404, {"detail": "not found"})

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, self.headers.get("X-Workspace-ID"), body))
                return self._respond(200, {"id": 7, "name": "编译器", **body})

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        exact_member = self.run_cli(server, "project", "update", "7", "--lead", "Alice", "--output", "json")
        partial_agent = self.run_cli(server, "project", "update", "7", "--lead", "Deploy", "--output", "json")

        self.assertEqual(exact_member.returncode, 0, exact_member.stderr)
        self.assertEqual(partial_agent.returncode, 0, partial_agent.stderr)
        self.assertEqual(seen, [
            ("/api/workspaces/42/members", "42"), ("/api/agents", "42"),
            ("/api/projects/7", "42", {"lead_kind": "member", "lead_id": "alice"}),
            ("/api/workspaces/42/members", "42"), ("/api/agents", "42"),
            ("/api/projects/7", "42", {"lead_kind": "agent", "lead_id": "32"}),
        ])

    def test_update_rejects_ambiguous_display_name_before_project_write(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                seen.append(self.path)
                if self.path == "/api/workspaces/42/members":
                    return self._respond(200, {"members": [{"user_id": "alice", "name": "Morgan"}]})
                if self.path == "/api/agents":
                    return self._respond(200, {"agents": [{"id": 31, "name": "Morgan"}]})
                return self._respond(404, {"detail": "not found"})

            def do_PUT(self):
                seen.append("PUT")
                return self._respond(200, {})

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "update", "7", "--lead", "Morgan")

        self.assertEqual(result.returncode, 1)
        self.assertIn("匹配多个", result.stderr)
        self.assertIn("member:alice", result.stderr)
        self.assertIn("agent:31", result.stderr)
        self.assertEqual(seen, ["/api/workspaces/42/members", "/api/agents"])

    def test_update_rejects_missing_lead_name_without_mutating_project(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                seen.append(self.path)
                if self.path == "/api/workspaces/42/members":
                    return self._respond(200, {"members": []})
                if self.path == "/api/agents":
                    return self._respond(200, {"agents": []})
                return self._respond(404, {"detail": "not found"})

            def do_PUT(self):
                seen.append("PUT")
                return self._respond(500, {"detail": "must not mutate"})

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "update", "7", "--lead", "Nobody")

        self.assertEqual(result.returncode, 1)
        self.assertIn("未匹配到工作区成员或可见 Agent", result.stderr)
        self.assertEqual(seen, ["/api/workspaces/42/members", "/api/agents"])

    def test_update_fails_closed_when_a_lead_directory_cannot_be_loaded(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                if self.path == "/api/workspaces/42/members":
                    self.send_error(503)
                    return
                if self.path == "/api/agents":
                    body = json.dumps({"agents": [{"id": 31, "name": "Deploy Agent"}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_error(404)

            def do_PUT(self):
                seen.append("PUT")
                self.send_error(200)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "update", "7", "--lead", "Deploy")

        self.assertEqual(result.returncode, 1)
        self.assertIn("负责人名称解析失败", result.stderr)
        self.assertEqual(seen, ["/api/workspaces/42/members"])

    def test_create_resolves_workspace_member_display_name(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                seen.append(self.path)
                if self.path == "/api/workspaces/42/members":
                    return self._respond(200, {"members": [{"user_id": "alice", "name": "Alice"}]})
                if self.path == "/api/agents":
                    return self._respond(200, {"agents": []})
                return self._respond(404, {"detail": "not found"})

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, self.headers.get("X-Workspace-ID"), payload))
                return self._respond(200, {"id": 19, "name": payload["name"], **payload})

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "create", "--title", "新项目", "--lead", "Alice", "--output", "json")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(seen, [
            "/api/workspaces/42/members", "/api/agents",
            ("/api/projects", "42", {"name": "新项目", "lead_kind": "member", "lead_id": "alice"}),
        ])

    def test_create_rejects_empty_title_before_network_request(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self):
                seen.append((self.command, self.path))
                self.send_error(500, "invalid title must be rejected locally")

            def do_GET(self):
                self._respond()

            def do_POST(self):
                self._respond()

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "create", "--title", "", "--output", "json")

        self.assertEqual(1, result.returncode)
        self.assertIn("项目标题不能为空", result.stderr)
        self.assertEqual([], seen)

    def test_update_can_explicitly_clear_lead(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if urlsplit(self.path).path == "/api/tasks/groups":
                    payload = {"groups": [], "group_total": 0, "limit": 500, "offset": 0}
                else:
                    payload = {"projects": [{"id": 7, "name": "编译器"}], "total": 1}
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, body))
                response = json.dumps({"id": 7, "name": "编译器", **body}, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "update", "编译器", "--clear-lead", "--output", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(seen, [("/api/projects/7", {"lead_kind": None, "lead_id": None})])

    def test_update_rejects_lead_and_clear_lead_together_before_request(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_error(500)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "update", "7", "--lead", "user:alice",
                              "--clear-lead")
        self.assertEqual(result.returncode, 1)
        self.assertIn("不能同时使用", result.stderr)
        self.assertEqual(seen, [])

    def test_update_rejects_empty_patch_before_request(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_error(500)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "update", "7")
        self.assertEqual(result.returncode, 1)
        self.assertIn("没有可更新的字段", result.stderr)
        self.assertEqual(seen, [])

    def test_delete_resolves_name_and_treats_no_content_as_success(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.command, self.path))
                body = json.dumps({"projects": [{"id": 7, "name": "编译器"}], "total": 1},
                                  ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_DELETE(self):
                seen.append((self.command, self.path, self.headers.get("X-Workspace-ID")))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "delete", "编译器")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(seen, [("GET", "/api/projects"), ("DELETE", "/api/projects/7", "42")])

    def test_create_maps_title_and_bundles_repeated_repositories(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, self.headers.get("Authorization"),
                             self.headers.get("X-Workspace-ID"), body))
                response = json.dumps({"id": 19, "name": body["name"], "resources": body["resources"]},
                                      ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "create", "--title", "新项目",
                              "--status", "in_progress", "--repo", "",
                              "--repo", " https://github.com/a/api.git ",
                              "--repo", "https://github.com/a/web.git", "--output", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["id"], 19)
        self.assertEqual(seen, [("/api/projects", "Bearer test-pat", "42", {
            "name": "新项目", "planning_status": "in_progress",
            "resources": [
                {"type": "github_repo", "url": "https://github.com/a/api.git"},
                {"type": "github_repo", "url": "https://github.com/a/web.git"},
            ],
        })])

    def test_create_output_matches_mutica_project_fields_in_json_and_table(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append(body)
                response = json.dumps({
                    "id": 19, "name": body["name"], "planning_status": "in_progress",
                    "status": "pending", "lead_kind": None, "lead_id": None,
                    "resources": [{"id": 1}, {"id": 2}],
                }, ensure_ascii=False).encode()
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        json_result = self.run_cli(server, "project", "create", "--title", "新项目",
                                   "--output", "json")
        self.assertEqual(0, json_result.returncode, json_result.stderr)
        row = json.loads(json_result.stdout)
        self.assertEqual(("新项目", "新项目", "in_progress", "pending", 0, 0, 2), (
            row.get("title"), row.get("name"), row.get("status"), row.get("runtime_status"),
            row.get("issue_count"), row.get("done_count"), row.get("resource_count"),
        ))

        table_result = self.run_cli(server, "project", "create", "--title", "新项目",
                                    "--output", "table")
        self.assertEqual(0, table_result.returncode, table_result.stderr)
        self.assertEqual("ID  TITLE  STATUS", table_result.stdout.splitlines()[0])
        self.assertEqual(["19", "新项目", "in_progress"], table_result.stdout.splitlines()[1].split("  "))
        self.assertEqual([{"name": "新项目"}, {"name": "新项目"}], seen)

    def test_resource_add_list_update_remove_use_project_and_resource_scope(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, status, value=None):
                self.send_response(status)
                if value is None:
                    self.end_headers()
                    return
                body = json.dumps(value, ensure_ascii=False).encode()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                seen.append((self.command, self.path, self.headers.get("X-Workspace-ID")))
                if self.path == "/api/projects":
                    return self._respond(200, {"projects": [{"id": 7, "name": "编译器"}], "total": 1})
                if self.path == "/api/projects/7/resources":
                    return self._respond(200, {"resources": [{"id": 11, "url": "https://github.com/a/api.git",
                                                               "type": "github_repo", "ref": "main"}], "total": 1})
                return self._respond(404, {"detail": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.command, self.path, self.headers.get("X-Workspace-ID"), body))
                return self._respond(201, {"resource": {"id": 12, **body}})

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.command, self.path, self.headers.get("X-Workspace-ID"), body))
                return self._respond(200, {"resource": {"id": 11, "type": "github_repo",
                                                         "url": "https://github.com/a/api.git", **body}})

            def do_DELETE(self):
                seen.append((self.command, self.path, self.headers.get("X-Workspace-ID")))
                return self._respond(204)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        add = self.run_cli(server, "project", "resource", "add", "编译器", "--url",
                           "https://github.com/a/web.git", "--ref", "release", "--label", "Web",
                           "--output", "json")
        self.assertEqual(add.returncode, 0, add.stderr)
        listed = self.run_cli(server, "project", "resource", "list", "7", "--output", "json")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual(json.loads(listed.stdout)[0]["id"], 11)
        updated = self.run_cli(server, "project", "resource", "update", "7", "11", "--url",
                               "https://github.com/a/api-v2.git", "--ref", "stable",
                               "--label", "Stable Web", "--position", "12", "--output", "json")
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertEqual(json.loads(updated.stdout)["position"], 12)
        cleared = self.run_cli(server, "project", "resource", "update", "7", "11",
                               "--clear-label", "--output", "json")
        self.assertEqual(cleared.returncode, 0, cleared.stderr)
        self.assertIsNone(json.loads(cleared.stdout)["label"])
        removed = self.run_cli(server, "project", "resource", "remove", "7", "11")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertEqual(seen, [
            ("GET", "/api/projects", "42"),
            ("POST", "/api/projects/7/resources", "42", {"type": "github_repo",
                                                               "url": "https://github.com/a/web.git",
                                                               "ref": "release", "label": "Web"}),
            ("GET", "/api/projects/7/resources", "42"),
            ("GET", "/api/projects/7/resources", "42"),
            ("PUT", "/api/projects/7/resources/11", "42", {
                "url": "https://github.com/a/api-v2.git", "ref": "stable", "label": "Stable Web", "position": 12,
            }),
            ("GET", "/api/projects/7/resources", "42"),
            ("PUT", "/api/projects/7/resources/11", "42", {"label": None}),
            ("DELETE", "/api/projects/7/resources/11", "42"),
        ])

    def test_resource_remove_accepts_mutica_output_flag_and_writes_success_to_stderr(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_DELETE(self):
                requests.append((self.path, self.headers.get("X-Workspace-ID")))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "resource", "remove", "7", "11", "--output", "json")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual("", result.stdout)
        self.assertIn("项目资源 11 已移除", result.stderr)
        self.assertEqual([("/api/projects/7/resources/11", "42")], requests)

    def test_resource_update_output_matches_mutica_typed_json_and_table(self):
        updates = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, value):
                body = json.dumps(value, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._respond({"resources": [{
                    "id": 11, "type": "github_repo",
                    "url": "https://github.com/example/api.git", "ref": "main",
                }]})

            def do_PUT(self):
                update = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                updates.append((self.path, update))
                resource = {
                    "id": 11, "project_id": 7, "type": "github_repo",
                    "url": update.get("url", "https://github.com/example/api.git"),
                    "ref": update.get("ref", "main"),
                    "default_branch_hint": update.get("default_branch_hint", ""),
                    "label": update.get("label", "API"), "position": update.get("position", 3),
                }
                return self._respond({"resource": resource})

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        table = self.run_cli(server, "project", "resource", "update", "7", "11",
                             "--ref", "release/2", "--label", "Release",
                             "--output", "table")
        self.assertEqual(0, table.returncode, table.stderr)
        self.assertEqual("ID  TYPE  REF  LABEL\n11  github_repo  https://github.com/example/api.git @ release/2  Release",
                         table.stdout.strip())

        result = self.run_cli(server, "project", "resource", "update", "7", "11",
                              "--label", "JSON release", "--output", "json")
        self.assertEqual(0, result.returncode, result.stderr)
        row = json.loads(result.stdout)
        self.assertEqual("github_repo", row["resource_type"])
        self.assertEqual({"url": "https://github.com/example/api.git", "ref": "main"},
                         row["resource_ref"])
        self.assertEqual("JSON release", row["label"])
        self.assertEqual([
            ("/api/projects/7/resources/11", {"ref": "release/2", "label": "Release"}),
            ("/api/projects/7/resources/11", {"label": "JSON release"}),
        ], updates)

    def test_resource_update_maps_mutica_typed_refs_and_local_shortcuts(self):
        updates = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, value):
                body = json.dumps(value, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if updates:
                    resource = {"id": 11, "type": "local_directory",
                                "url": "/home/alice/source", "local_path": "/home/alice/source",
                                "executor_id": "executor-alice", "execution_mode": "in_place"}
                else:
                    resource = {"id": 11, "type": "github_repo",
                                "url": "https://github.com/example/api.git", "ref": "main"}
                self._respond({"resources": [resource]})

            def do_PUT(self):
                update = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                updates.append(update)
                if "local_path" in update or "executor_id" in update:
                    resource = {"id": 11, "project_id": 7, "type": "local_directory",
                                "url": update.get("local_path", "/home/alice/source"),
                                "executor_id": update.get("executor_id", "executor-alice"),
                                "execution_mode": update.get("execution_mode", "in_place"),
                                "label": update.get("label", "Local")}
                else:
                    resource = {"id": 11, "project_id": 7, "type": "github_repo",
                                "url": update.get("url", "https://github.com/example/api.git"),
                                "ref": update.get("ref", "main"),
                                "default_branch_hint": update.get("default_branch_hint", "")}
                return self._respond({"resource": resource})

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        git = self.run_cli(server, "project", "resource", "update", "7", "11",
                           "--ref", '{"url":"https://github.com/example/api.git","ref":"release/2"}',
                           "--position", "4", "--output", "json")
        self.assertEqual(0, git.returncode, git.stderr)
        local = self.run_cli(server, "project", "resource", "update", "7", "11",
                             "--ref", '{"local_path":"/home/alice/source","daemon_id":"executor-alice",'
                             '"execution_mode":"worktree","label":"JSON local"}', "--output", "json")
        self.assertEqual(0, local.returncode, local.stderr)
        shortcut = self.run_cli(server, "project", "resource", "update", "7", "11",
                                "--local-path", "/home/alice/next", "--daemon-id", "executor-alice-2",
                                "--ref-label", "Shortcut local", "--execution-mode", "in_place",
                                "--output", "json")
        self.assertEqual(0, shortcut.returncode, shortcut.stderr)
        self.assertEqual([
            {"url": "https://github.com/example/api.git", "ref": "release/2",
             "default_branch_hint": "", "position": 4},
            {"local_path": "/home/alice/source", "executor_id": "executor-alice",
             "execution_mode": "worktree", "label": "JSON local"},
            {"local_path": "/home/alice/next", "executor_id": "executor-alice-2",
             "execution_mode": "in_place", "label": "Shortcut local"},
        ], updates)

    def test_resource_update_rejects_empty_patch_before_http(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_PUT(self):
                requests.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "resource", "update", "7", "11")
        self.assertEqual(1, result.returncode)
        self.assertIn("至少提供", result.stderr)
        self.assertEqual([], requests)

    def test_resource_update_rejects_git_ref_shortcut_for_local_resource(self):
        updates = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, value):
                body = json.dumps(value, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._respond({"resources": [{"id": 11, "type": "local_directory",
                                               "url": "/home/alice/source",
                                               "local_path": "/home/alice/source",
                                               "executor_id": "executor-alice",
                                               "execution_mode": "in_place"}]})

            def do_PUT(self):
                updates.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self._respond({"resource": {"id": 11, "type": "local_directory",
                                             "url": "/home/alice/source"}})

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "resource", "update", "7", "11",
                              "--ref", "release/2")
        self.assertEqual(1, result.returncode)
        self.assertIn("local_directory", result.stderr)
        self.assertEqual([], updates)

    def test_resource_add_maps_mutica_typed_refs_and_daemon_id_to_agentflow_payload(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, body))
                resource = {
                    "id": len(seen), "project_id": 7, "type": body["type"],
                    "url": body.get("url", body.get("local_path", "")),
                    "ref": body.get("ref", ""),
                    "default_branch_hint": body.get("default_branch_hint", ""),
                    "executor_id": body.get("executor_id"),
                    "execution_mode": body.get("execution_mode", "in_place"),
                    "label": body.get("label"), "position": len(seen) - 1,
                    "created_by": "alice",
                }
                payload = json.dumps({"resource": resource}).encode()
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        repo = self.run_cli(
            server, "project", "resource", "add", "7", "--type", "github_repo",
            "--ref", '{"url":"https://github.com/example/repo.git","ref":"release/2",'
            '"default_branch_hint":"main"}', "--label", "JSON repository", "--output", "json",
        )
        self.assertEqual(0, repo.returncode, repo.stderr)
        local = self.run_cli(
            server, "project", "resource", "add", "7", "--type", "local_directory",
            "--ref", '{"local_path":"/home/alice/source","daemon_id":"executor-alice",'
            '"execution_mode":"worktree","label":"Local source"}', "--output", "json",
        )
        self.assertEqual(0, local.returncode, local.stderr)
        local_row = json.loads(local.stdout)
        self.assertEqual("worktree", local_row["resource_ref"]["execution_mode"])
        local_shortcut = self.run_cli(
            server, "project", "resource", "add", "7", "--type", "local_directory",
            "--local-path", "/home/alice/another-source", "--daemon-id", "executor-alice",
            "--execution-mode", "in_place", "--label", "Shortcut source", "--output", "json",
        )
        self.assertEqual(0, local_shortcut.returncode, local_shortcut.stderr)
        local_shortcut_row = json.loads(local_shortcut.stdout)
        self.assertEqual("in_place", local_shortcut_row["execution_mode"])
        self.assertNotIn("execution_mode", local_shortcut_row["resource_ref"])
        malformed = self.run_cli(
            server, "project", "resource", "add", "7", "--type", "github_repo",
            "--ref", '{"url":', "--output", "json",
        )
        self.assertEqual(1, malformed.returncode)
        self.assertIn("--ref 不是有效 JSON", malformed.stderr)

        self.assertEqual(seen, [
            ("/api/projects/7/resources", {
                "type": "github_repo", "url": "https://github.com/example/repo.git",
                "ref": "release/2", "default_branch_hint": "main", "label": "JSON repository",
            }),
            ("/api/projects/7/resources", {
                "type": "local_directory", "local_path": "/home/alice/source",
                "executor_id": "executor-alice", "execution_mode": "worktree",
                "label": "Local source",
            }),
            ("/api/projects/7/resources", {
                "type": "local_directory", "local_path": "/home/alice/another-source",
                "executor_id": "executor-alice", "execution_mode": "in_place",
                "label": "Shortcut source",
            }),
        ])

    def test_resource_add_output_matches_mutica_typed_json_and_table(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def _respond(self, status, value):
                body = json.dumps(value, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.assert_project_list(self.path)
                return self._respond(200, {"projects": [{"id": 7, "name": "编译器"}], "total": 1})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, body))
                url = body["url"]
                resource = {
                    "id": len(seen) + 8, "project_id": 7, "type": "github_repo",
                    "url": url, "ref": body.get("ref", ""),
                    "default_branch_hint": body.get("default_branch_hint", ""),
                    "label": body.get("label"), "position": len(seen) - 1,
                    "created_by": "alice",
                }
                return self._respond(201, {"resource": resource})

            def assert_project_list(self, path):
                if urlsplit(path).path != "/api/projects":
                    raise AssertionError(f"unexpected GET {path}")

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        json_result = self.run_cli(
            server, "project", "resource", "add", "编译器", "--url",
            "https://github.com/example/repo.git", "--ref", "release/2",
            "--label", "Code", "--output", "json",
        )
        self.assertEqual(0, json_result.returncode, json_result.stderr)
        row = json.loads(json_result.stdout)
        self.assertEqual("github_repo", row["resource_type"])
        self.assertEqual({"url": "https://github.com/example/repo.git", "ref": "release/2"},
                         row["resource_ref"])
        self.assertEqual(("github_repo", "https://github.com/example/repo.git", "release/2", 0), (
            row["type"], row["url"], row["ref"], row["position"],
        ))

        table_result = self.run_cli(
            server, "project", "resource", "add", "7", "--url",
            "https://github.com/example/repo.git", "--ref", "stable", "--output", "table",
        )
        self.assertEqual(0, table_result.returncode, table_result.stderr)
        self.assertEqual("ID  TYPE  REF\n10  github_repo  https://github.com/example/repo.git @ stable",
                         table_result.stdout.strip())
        self.assertEqual([
            ("/api/projects/7/resources", {"type": "github_repo",
                                            "url": "https://github.com/example/repo.git",
                                            "ref": "release/2", "label": "Code"}),
            ("/api/projects/7/resources", {"type": "github_repo",
                                            "url": "https://github.com/example/repo.git",
                                            "ref": "stable"}),
        ], seen)

    def test_resource_add_rejects_missing_git_url_before_project_lookup(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.command, self.path))
                self.send_error(500, "invalid add input must be rejected locally")

            def do_POST(self):
                seen.append((self.command, self.path))
                self.send_error(500, "invalid add input must be rejected locally")

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(
            server, "project", "resource", "add", "编译器", "--type", "github_repo", "--output", "json",
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("Git 仓库资源需要 --url", result.stderr)
        self.assertEqual([], seen)

    def test_resource_list_json_exposes_typed_refs_without_dropping_agentflow_fields(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                payload = {
                    "resources": [
                        {"id": 11, "project_id": 7, "type": "github_repo",
                         "url": "https://github.com/example/api.git", "ref": "main",
                         "default_branch_hint": "trunk", "label": "API", "position": 1},
                        {"id": 12, "project_id": 7, "type": "local_directory", "url": "",
                         "path_configured": True, "executor_id": "executor-alice",
                         "execution_mode": "worktree", "ref": "", "label": "Local",
                         "position": 2},
                        {"id": 13, "project_id": 7, "type": "github_repo",
                         "url": "https://github.com/example/default-branch.git", "ref": "",
                         "default_branch_hint": "", "label": None, "position": 3},
                    ],
                    "total": 2,
                }
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "resource", "list", "7", "--output", "json")

        self.assertEqual(0, result.returncode, result.stderr)
        resources = json.loads(result.stdout)
        self.assertIsInstance(resources, list)
        self.assertEqual([11, 12, 13], [resource["id"] for resource in resources])
        self.assertEqual("github_repo", resources[0]["resource_type"])
        self.assertEqual({"url": "https://github.com/example/api.git", "ref": "main",
                          "default_branch_hint": "trunk"}, resources[0]["resource_ref"])
        self.assertEqual("local_directory", resources[1]["resource_type"])
        self.assertEqual({"local_path": "", "path_configured": True,
                          "execution_mode": "worktree"}, resources[1]["resource_ref"])
        self.assertEqual("executor-alice", resources[1]["executor_id"])
        self.assertEqual("local_directory", resources[1]["type"])
        self.assertEqual({"url": "https://github.com/example/default-branch.git"},
                         resources[2]["resource_ref"])

    def test_resource_list_table_uses_mutica_columns_and_typed_ref_summaries(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                payload = {"resources": [
                    {"id": 11, "type": "github_repo", "url": "https://github.com/example/api.git",
                     "ref": "main", "label": "API", "position": 1},
                    {"id": 12, "type": "local_directory", "url": "/srv/agentflow",
                     "path_configured": True, "execution_mode": "in_place", "label": "Worktree",
                     "position": 2},
                    {"type": "local_directory", "url": "", "path_configured": True,
                     "execution_mode": "worktree", "label": "Shared path", "position": 3},
                ], "total": 2}
                body = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "resource", "list", "7", "--output", "table")

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([
            "ID  TYPE  REF  LABEL",
            "11  github_repo  https://github.com/example/api.git @ main  API",
            "12  local_directory  /srv/agentflow  Worktree",
            "  local_directory  （本地路径不可见）  Shared path",
        ], result.stdout.splitlines())

    def test_resource_list_json_keeps_public_redactions_in_typed_refs(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({"resources": [
                    {"project_id": 7, "type": "github_repo", "url": "", "ref": "main",
                     "label": "Public repo", "position": 1},
                    {"project_id": 7, "type": "local_directory", "url": "",
                     "path_configured": True, "execution_mode": "in_place",
                     "label": "Public local", "position": 2},
                ], "total": 2}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        result = self.run_cli(server, "project", "resource", "list", "7", "--output", "json")

        self.assertEqual(0, result.returncode, result.stderr)
        rows = json.loads(result.stdout)
        self.assertEqual(["github_repo", "local_directory"],
                         [row["resource_type"] for row in rows])
        self.assertEqual("", rows[0]["resource_ref"]["url"])
        self.assertEqual("", rows[1]["resource_ref"]["local_path"])
        self.assertTrue(rows[1]["resource_ref"]["path_configured"])
        for row in rows:
            self.assertNotIn("id", row)
            self.assertNotIn("executor_id", row)

    def test_resource_list_empty_json_and_table_are_stable(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"resources":[],"total":0}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = self.serve(Handler)
        json_result = self.run_cli(server, "project", "resource", "list", "7", "--output", "json")
        table_result = self.run_cli(server, "project", "resource", "list", "7", "--output", "table")

        self.assertEqual(0, json_result.returncode, json_result.stderr)
        self.assertEqual([], json.loads(json_result.stdout))
        self.assertEqual(0, table_result.returncode, table_result.stderr)
        self.assertEqual(["ID  TYPE  REF  LABEL"], table_result.stdout.splitlines())


if __name__ == "__main__":
    unittest.main()
