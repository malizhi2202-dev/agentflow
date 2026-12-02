"""Shared MySQL schema for one isolated test process, reset between test cases."""
from __future__ import annotations

import os
import secrets
import threading
from contextlib import contextmanager

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


_lock = threading.Lock()
_engine = None


@contextmanager
def disposable_mysql_database():
    """Create a nested random schema for tests that need a genuinely empty DB."""
    source = os.environ.get("AGENTFLOW_TEST_DATABASE_URL")
    if not source:
        raise RuntimeError("Run tests through scripts/run_backend_mysql_tests.py")
    base_url = make_url(source)
    if base_url.get_backend_name() != "mysql" or not (base_url.database or "").startswith("af_test_"):
        raise RuntimeError("Migration tests require a disposable MySQL database named af_test_*")
    database_name = f"af_test_{os.getpid()}_mig_{secrets.token_hex(4)}"
    admin_engine = create_engine(base_url.set(database=""), pool_pre_ping=True)
    with admin_engine.begin() as connection:
        connection.execute(text(
            f"CREATE DATABASE `{database_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        ))
    engine = create_engine(base_url.set(database=database_name), pool_pre_ping=True,
                           isolation_level="READ COMMITTED")
    try:
        yield engine
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS `{database_name}`"))
        admin_engine.dispose()


def mysql_test_engine():
    global _engine
    with _lock:
        if _engine is None:
            source = os.environ.get("AGENTFLOW_TEST_DATABASE_URL")
            if not source:
                raise RuntimeError("Run tests through scripts/run_backend_mysql_tests.py")
            url = make_url(source)
            if url.get_backend_name() != "mysql" or not (url.database or "").startswith("af_test_"):
                raise RuntimeError("Tests require a disposable MySQL database named af_test_*")
            # Long-lived assertion sessions coexist with HTTP sessions; READ COMMITTED
            # ensures each assertion sees commits made by the API session.
            _engine = create_engine(url, pool_pre_ping=True, isolation_level="READ COMMITTED")
            from models import Base
            Base.metadata.create_all(bind=_engine)
        return _engine


def reset_mysql_test_database(engine=None):
    engine = engine or mysql_test_engine()
    names = inspect(engine).get_table_names()
    # MySQL TRUNCATE commits each table separately. Running it for ~100 tables
    # before every authenticated API test multiplies schema/metadata-lock cost.
    # DELETE is transactional, preserves test isolation, and resets only rows.
    with engine.begin() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        try:
            for name in names:
                connection.execute(text(f"DELETE FROM `{name}`"))
            # DELETE preserves InnoDB counters; authenticated tests expect a
            # clean database, including the same deterministic first IDs.
            auto_increment_tables = connection.execute(text(
                "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND EXTRA LIKE '%auto_increment%'"
            )).scalars().all()
            for name in auto_increment_tables:
                connection.execute(text(f"ALTER TABLE `{name}` AUTO_INCREMENT = 1"))
        finally:
            connection.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        if "workspaces" in names:
            connection.execute(text(
                "INSERT INTO workspaces "
                "(id, name, slug, description, issue_prefix, issue_counter, created_by, created_at, updated_at) "
                "VALUES (1, '默认工作区', 'default', '', 'TASK', 0, 'system', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))


def reset_mysql_test_engine():
    """Return the process-isolated MySQL engine after truncating every table."""
    engine = mysql_test_engine()
    reset_mysql_test_database(engine)
    return engine
