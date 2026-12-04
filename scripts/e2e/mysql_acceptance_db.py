"""Create a private disposable MySQL schema for standalone acceptance runners."""
from __future__ import annotations

import atexit
import os
import secrets

import pymysql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


_admin_engine = None
_test_url = None


def disposable_mysql_url() -> str:
    """Create one random af_test_* schema and drop only that schema at process exit.

    Credentials come from AGENTFLOW_TEST_DATABASE_URL (preferred) or DATABASE_URL;
    the configured database itself is never selected for reads or writes.
    """
    global _admin_engine, _test_url
    if _test_url:
        return _test_url
    source = (os.environ.get("AGENTFLOW_TEST_DATABASE_URL")
              or os.environ.get("DATABASE_URL", "")).strip()
    if not source:
        raise RuntimeError("Set AGENTFLOW_TEST_DATABASE_URL to a MySQL URL with CREATE/DROP DATABASE privileges")
    base_url = make_url(source)
    if base_url.get_backend_name() != "mysql":
        raise RuntimeError("Acceptance runners require MySQL")
    schema = f"af_test_{os.getpid()}_{secrets.token_hex(5)}"
    _admin_engine = create_engine(base_url.set(database=""), pool_pre_ping=True)
    try:
        with _admin_engine.begin() as connection:
            connection.execute(text(
                f"CREATE DATABASE `{schema}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            ))
    except Exception as exc:
        _admin_engine.dispose()
        _admin_engine = None
        raise RuntimeError("Could not create disposable MySQL acceptance schema") from exc
    # str(URL) masks the password as ***; child servers need the real credential.
    _test_url = base_url.set(database=schema).render_as_string(hide_password=False)
    os.environ["DATABASE_URL"] = _test_url
    atexit.register(_drop_schema, schema)
    return _test_url


def _drop_schema(schema: str) -> None:
    global _admin_engine
    if _admin_engine is None:
        return
    try:
        with _admin_engine.begin() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS `{schema}`"))
    finally:
        _admin_engine.dispose()
        _admin_engine = None


class MySQLTestConnection:
    """Small DB-API query helper for acceptance assertions."""
    def __init__(self):
        url = make_url(disposable_mysql_url())
        self.raw = pymysql.connect(
            host=url.host or "127.0.0.1", port=url.port or 3306,
            user=url.username, password=url.password or "", database=url.database,
            charset="utf8mb4", autocommit=False,
        )
        atexit.register(self.close)

    def execute(self, statement: str, parameters=()):
        cursor = self.raw.cursor()
        cursor.execute(statement.replace("?", "%s"), parameters)
        return cursor

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        try:
            self.raw.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        self.close()
