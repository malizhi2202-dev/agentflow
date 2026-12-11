from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("AF_DATABASE_PATH", str(ROOT / "data" / "4a.sqlite3")))
MIGRATIONS = ROOT / "migrations"


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def transaction(immediate: bool = False) -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize() -> None:
    with transaction(immediate=True) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))) ")
        applied = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        for up_file in sorted(MIGRATIONS.glob("*_up.sql")):
            version = int(up_file.name.split("_", 1)[0])
            if version not in applied:
                # Keep DDL and the version marker inside the surrounding transaction.
                for statement in up_file.read_text(encoding="utf-8").split(";"):
                    if statement.strip():
                        conn.execute(statement)
                conn.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
        seed(conn)


def seed(conn: sqlite3.Connection) -> None:
    perms = ("users:read", "users:write", "audit:read")
    for code in perms:
        conn.execute("INSERT OR IGNORE INTO permissions(code) VALUES (?)", (code,))
    roles = (
        ("admin", "Account and audit administrator", "Review the question from an account security and access-control perspective."),
        ("analyst", "Operational analyst", "Analyze the question for operational impact, relevant evidence, and practical next steps."),
    )
    for name, description, prompt in roles:
        conn.execute("INSERT OR IGNORE INTO roles(name,description,analysis_prompt,enabled) VALUES (?,?,?,1)", (name, description, prompt))
    admin_id = conn.execute("SELECT id FROM roles WHERE name='admin'").fetchone()[0]
    for code in perms:
        pid = conn.execute("SELECT id FROM permissions WHERE code=?", (code,)).fetchone()[0]
        conn.execute("INSERT OR IGNORE INTO role_permissions(role_id,permission_id) VALUES (?,?)", (admin_id, pid))
    analyst_id = conn.execute("SELECT id FROM roles WHERE name='analyst'").fetchone()[0]
    read_id = conn.execute("SELECT id FROM permissions WHERE code='users:read'").fetchone()[0]
    conn.execute("INSERT OR IGNORE INTO role_permissions(role_id,permission_id) VALUES (?,?)", (analyst_id, read_id))
    username = os.getenv("AF_BOOTSTRAP_ADMIN_USERNAME")
    password = os.getenv("AF_BOOTSTRAP_ADMIN_PASSWORD")
    if username and password:
        from backend.security import hash_password

        existing = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if not existing:
            cur = conn.execute("INSERT INTO users(username,password_hash,active) VALUES (?,?,1)", (username, hash_password(password)))
            conn.execute("INSERT INTO user_roles(user_id,role_id) VALUES (?,?)", (cur.lastrowid, admin_id))


def close_stale_sessions(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM sessions WHERE expires_at <= strftime('%Y-%m-%dT%H:%M:%fZ','now')")
