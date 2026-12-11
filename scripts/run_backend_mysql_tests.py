#!/usr/bin/env python3
"""Run backend tests in a disposable MySQL database and drop it afterward."""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def _child_environment(test_url: str, source: dict[str, str] | None = None) -> dict[str, str]:
    """Keep deployment/runtime settings and unrelated credentials out of test processes."""
    source = source if source is not None else os.environ
    env = {key: source[key] for key in ("PATH", "HOME", "TMPDIR", "TEMP", "TMP", "LANG",
                                        "SystemRoot", "SYSTEMROOT", "WINDIR", "COMSPEC",
                                        "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                                        "AGENTFLOW_RT04_REAL_CODEX", "AGENTFLOW_RT04_REAL_HERMES")
           if source.get(key)}
    env["DATABASE_URL"] = test_url
    env["AGENTFLOW_TEST_DATABASE_URL"] = test_url
    env["ENCRYPTION_KEY"] = "test-key-for-ci-32bytes!!"
    return env


def main() -> int:
    source = os.environ.get("AGENTFLOW_TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not source:
        raise SystemExit("Set AGENTFLOW_TEST_DATABASE_URL to a MySQL URL with CREATE/DROP DATABASE privileges")
    url = make_url(source)
    if url.get_backend_name() != "mysql":
        raise SystemExit("Backend tests require MySQL; SQLite URLs are not supported")
    database_name = f"af_test_{os.getpid()}_{secrets.token_hex(4)}"
    admin_engine = create_engine(url.set(database=""), pool_pre_ping=True)
    try:
        with admin_engine.begin() as connection:
            connection.execute(text(
                f"CREATE DATABASE `{database_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            ))
        test_url = url.set(database=database_name)
        # SQLAlchemy masks passwords in str(URL); the child needs the actual
        # disposable database credentials to connect.
        env = _child_environment(test_url.render_as_string(hide_password=False))
        command = sys.argv[1:] or ["-m", "unittest", "discover", "-s", "tests", "-q"]
        return subprocess.call([sys.executable, *command], cwd=BACKEND, env=env)
    finally:
        with admin_engine.begin() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS `{database_name}`"))
        admin_engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
