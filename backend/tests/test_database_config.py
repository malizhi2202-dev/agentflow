"""The application database must never silently fall back to SQLite."""
import os
import subprocess
import sys
import unittest


class DatabaseConfigTests(unittest.TestCase):
    def _import_database(self, database_url_marker):
        env = os.environ.copy()
        if database_url_marker is None:
            env.pop("DATABASE_URL", None)
        else:
            env["DATABASE_URL"] = database_url_marker
        env.pop("AGENTFLOW_TEST_DATABASE_URL", None)
        return subprocess.run(
            [sys.executable, "-c", "import database"],
            cwd=os.path.join(os.path.dirname(__file__), ".."),
            env=env, text=True, capture_output=True, check=False,
        )

    def test_missing_database_url_fails_instead_of_creating_local_file(self):
        result = self._import_database(None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("MySQL", result.stderr)

    def test_sqlite_database_url_is_rejected(self):
        result = self._import_database("sqlite:////tmp/agentflow-must-not-create.db")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("MySQL", result.stderr)
