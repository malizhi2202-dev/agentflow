import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request

from tests._auth_harness import AuthHarness
from routes import runtime_api


class RuntimeApiIsolationTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def test_member_cannot_read_global_runtime_sessions_or_write_retry_markers(self):
        with patch.object(runtime_api._scanner, "summary", return_value={"sessions": 1}) as summary, \
             patch.object(runtime_api._scanner, "sessions", return_value=[{
                 "session_id": "private-cli-session", "summary": "private prompt",
             }]) as sessions, \
             patch.object(runtime_api._scanner, "scan", return_value=[{
                 "change_id": "private-cli-session", "agent": "private-agent",
                 "summary": "private prompt", "timestamp": "2026-11-20T00:00:00Z",
             }]) as scan, \
             patch.object(runtime_api._scanner, "stats", return_value={"summary": {"total": 1}}) as stats:
            client = self.client("alice")
            responses = [
                client.get("/api/runtime/summary"),
                client.get("/api/runtime/sessions"),
                client.get("/api/runtime/stats"),
                client.get("/api/runtime/sessions/private-cli-session"),
                client.post("/api/runtime/sessions/private-cli-session/retry"),
            ]
            request = Request({
                "type": "http", "method": "GET", "path": "/api/runtime/stream",
                "headers": [], "query_string": b"", "server": ("test", 80),
                "client": ("127.0.0.1", 50000), "scheme": "http",
            })
            request.state.user = {"id": "alice", "role": "member"}

        self.assertEqual([response.status_code for response in responses], [403] * 5)
        summary.assert_not_called()
        sessions.assert_not_called()
        scan.assert_not_called()
        stats.assert_not_called()

    def test_member_cannot_open_global_runtime_stream(self):
        request = Request({
            "type": "http", "method": "GET", "path": "/api/runtime/stream",
            "headers": [], "query_string": b"", "server": ("test", 80),
            "client": ("127.0.0.1", 50000), "scheme": "http",
        })
        request.state.user = {"id": "alice", "role": "member"}

        with self.assertRaises(HTTPException) as raised:
            asyncio.run(runtime_api.runtime_stream(request))

        self.assertEqual(raised.exception.status_code, 403)

    def test_admin_can_read_global_runtime_summary(self):
        with patch.object(runtime_api._scanner, "summary", return_value={"sessions": 3}):
            response = self.client("root").get("/api/runtime/summary")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"sessions": 3})

    def test_open_runtime_stream_stops_after_admin_role_revocation(self):
        request = Request({
            "type": "http", "method": "GET", "path": "/api/runtime/stream",
            "headers": [], "query_string": b"", "server": ("test", 80),
            "client": ("127.0.0.1", 50000), "scheme": "http",
        })
        request.state.user = {"id": "root", "role": "admin", "active": True}

        async def connected():
            return False
        request.is_disconnected = connected

        async def demote_root():
            with open(self.users_file, encoding="utf-8") as source:
                data = json.load(source)
            next(user for user in data["users"] if user["id"] == "root")["role"] = "member"
            with open(self.users_file, "w", encoding="utf-8") as target:
                json.dump(data, target)

        responses = iter([
            [{"session_id": "first", "status": "running", "summary": "visible to admin"}],
            [{"session_id": "after-demotion", "status": "running", "summary": "private host prompt"}],
        ])

        async def exercise_stream():
            response = await runtime_api.runtime_stream(request)
            iterator = response.body_iterator
            first = await iterator.__anext__()
            heartbeat = await iterator.__anext__()
            self.assertIn("session_started", first)
            self.assertIn("heartbeat", heartbeat)
            with self.assertRaises(StopAsyncIteration):
                await iterator.__anext__()

        with patch.object(runtime_api._scanner, "sessions", side_effect=lambda: next(responses)), \
             patch.object(runtime_api._scanner, "summary", return_value={}), \
             patch("routes.runtime_api._runtime_stream_poll_sleep", side_effect=demote_root):
            asyncio.run(exercise_stream())


if __name__ == "__main__":
    unittest.main()
