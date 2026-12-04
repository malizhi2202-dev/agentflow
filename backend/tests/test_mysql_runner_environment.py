import os
import sys
import unittest
from contextlib import contextmanager
from unittest.mock import patch
from sqlalchemy.engine import make_url

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "e2e"))
sys.path.insert(0, os.path.dirname(__file__))
import run_backend_mysql_tests
import mysql_acceptance_db
import _mysql_harness


class _FakeConnection:
    def execute(self, *_args, **_kwargs):
        return None


class _FakeEngine:
    @contextmanager
    def begin(self):
        yield _FakeConnection()

    def dispose(self):
        return None


class MySQLRunnerEnvironmentTests(unittest.TestCase):
    def test_child_gets_only_test_database_and_basic_process_environment(self):
        child = run_backend_mysql_tests._child_environment(
            "mysql+pymysql://test@127.0.0.1/af_test_example",
            {"PATH": "/usr/bin", "HOME": "/tmp/test-home", "LANG": "C.UTF-8",
             "RSI_JUDGE_PROVIDER": "deployed-provider", "L0_EXTRACT_INTERVAL_SECONDS": "30",
             "OPENAI_API_KEY": "must-not-leak", "DATABASE_URL": "production-db"},
        )
        self.assertEqual(child["DATABASE_URL"], "mysql+pymysql://test@127.0.0.1/af_test_example")
        self.assertEqual(child["AGENTFLOW_TEST_DATABASE_URL"], child["DATABASE_URL"])
        self.assertEqual(child["PATH"], "/usr/bin")
        self.assertEqual(child["HOME"], "/tmp/test-home")
        self.assertNotIn("RSI_JUDGE_PROVIDER", child)
        self.assertNotIn("L0_EXTRACT_INTERVAL_SECONDS", child)
        self.assertNotIn("OPENAI_API_KEY", child)

    def test_backend_runner_admin_connection_has_no_selected_schema(self):
        source = "mysql+pymysql://test:ci-password@127.0.0.1/production_schema"
        admin_urls = []
        child_urls = []

        def fake_create_engine(url, **_kwargs):
            admin_urls.append(url)
            return _FakeEngine()

        def fake_call(_command, **kwargs):
            child_urls.append(kwargs["env"]["DATABASE_URL"])
            return 0

        with patch.dict(os.environ, {"AGENTFLOW_TEST_DATABASE_URL": source}, clear=True), \
                patch.object(run_backend_mysql_tests, "create_engine", fake_create_engine), \
                patch.object(run_backend_mysql_tests.subprocess, "call", side_effect=fake_call), \
                patch.object(run_backend_mysql_tests.sys, "argv", ["run_backend_mysql_tests.py"]):
            self.assertEqual(run_backend_mysql_tests.main(), 0)

        self.assertEqual(len(admin_urls), 1)
        self.assertEqual(admin_urls[0].database, "")
        self.assertIn(":ci-password@", child_urls[0])

    def test_acceptance_admin_connection_has_no_selected_schema(self):
        source = "mysql+pymysql://test:acceptance-password@127.0.0.1/production_schema"
        admin_urls = []
        previous_admin_engine = mysql_acceptance_db._admin_engine
        previous_test_url = mysql_acceptance_db._test_url

        def fake_create_engine(url, **_kwargs):
            admin_urls.append(url)
            return _FakeEngine()

        try:
            mysql_acceptance_db._admin_engine = None
            mysql_acceptance_db._test_url = None
            with patch.dict(os.environ, {"AGENTFLOW_TEST_DATABASE_URL": source}, clear=True), \
                    patch.object(mysql_acceptance_db, "create_engine", fake_create_engine), \
                    patch.object(mysql_acceptance_db.atexit, "register"):
                test_url = mysql_acceptance_db.disposable_mysql_url()
            self.assertTrue(make_url(test_url).database.startswith("af_test_"))
            self.assertIn(":acceptance-password@", test_url)
            self.assertEqual(len(admin_urls), 1)
            self.assertEqual(admin_urls[0].database, "")
        finally:
            mysql_acceptance_db._admin_engine = previous_admin_engine
            mysql_acceptance_db._test_url = previous_test_url

    def test_nested_test_schema_admin_connection_has_no_selected_schema(self):
        source = "mysql+pymysql://test@127.0.0.1/af_test_production_schema"
        admin_urls = []

        def fake_create_engine(url, **_kwargs):
            admin_urls.append(url)
            return _FakeEngine()

        with patch.dict(os.environ, {"AGENTFLOW_TEST_DATABASE_URL": source}, clear=True), \
                patch.object(_mysql_harness, "create_engine", fake_create_engine):
            with _mysql_harness.disposable_mysql_database():
                pass

        self.assertEqual(len(admin_urls), 2)
        self.assertEqual(admin_urls[0].database, "")


if __name__ == "__main__":
    unittest.main()
