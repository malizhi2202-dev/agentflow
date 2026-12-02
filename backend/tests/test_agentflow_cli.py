"""User CLI contract for the runtime activity endpoint."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


CLI = Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"


class RuntimeActivityCliTests(unittest.TestCase):
    def test_table_json_and_rejected_credential(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                if self.headers.get("Authorization") != "Bearer test-pat":
                    self.send_response(401)
                    self.end_headers()
                    return
                payload = json.dumps([{"hour": 8, "count": 2}]).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            env = {**os.environ,
                   "AGENTFLOW_API_URL": f"http://127.0.0.1:{server.server_port}",
                   "AGENTFLOW_API_TOKEN": "test-pat"}
            table = subprocess.run(
                [sys.executable, str(CLI), "runtime", "activity", "7"], env=env,
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(table.returncode, 0, table.stderr)
            self.assertEqual(table.stdout.strip().splitlines(), ["HOUR  COUNT", "8     2"])
            rendered = subprocess.run(
                [sys.executable, str(CLI), "runtime", "activity", "7", "--output", "json"],
                env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(rendered.returncode, 0, rendered.stderr)
            self.assertEqual(json.loads(rendered.stdout), [{"hour": 8, "count": 2}])
            denied = subprocess.run(
                [sys.executable, str(CLI), "runtime", "activity", "7"],
                env={**env, "AGENTFLOW_API_TOKEN": "invalid"},
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(denied.returncode, 1)
            self.assertIn("HTTP 401", denied.stderr)
            self.assertIn("auth login", denied.stderr)
            self.assertNotIn("invalid", denied.stderr)
            self.assertEqual(seen[0], ("/api/runtimes/7/activity", "Bearer test-pat"))
            with tempfile.TemporaryDirectory() as temp:
                config_path = Path(temp) / "cli.json"
                config_path.write_text(json.dumps({
                    "api_url": env["AGENTFLOW_API_URL"], "token": "test-pat", "user_id": "alice",
                }))
                from_saved = subprocess.run(
                    [sys.executable, str(CLI), "runtime", "activity", "7"],
                    env={**os.environ, "AGENTFLOW_CLI_CONFIG": str(config_path),
                         "AGENTFLOW_API_URL": "", "AGENTFLOW_API_TOKEN": ""},
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(0, from_saved.returncode, from_saved.stderr)
                wrong_server = subprocess.run(
                    [sys.executable, str(CLI), "runtime", "activity", "7"],
                    env={**os.environ, "AGENTFLOW_CLI_CONFIG": str(config_path),
                         "AGENTFLOW_API_URL": "http://127.0.0.1:39999", "AGENTFLOW_API_TOKEN": ""},
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(1, wrong_server.returncode)
                self.assertIn("提供用户访问令牌", wrong_server.stderr)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)
