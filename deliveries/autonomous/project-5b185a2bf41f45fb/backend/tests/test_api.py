from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend import database
from backend.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "api.sqlite3")
    monkeypatch.setenv("AF_BOOTSTRAP_ADMIN_USERNAME", "root")
    monkeypatch.setenv("AF_BOOTSTRAP_ADMIN_PASSWORD", "A-long-test-password-42")
    monkeypatch.delenv("AF_PROJECT_INFERENCE_URL", raising=False)
    monkeypatch.delenv("AF_PROJECT_INFERENCE_TOKEN", raising=False)
    with TestClient(app) as test_client:
        yield test_client


def test_login_failure_is_audited_and_login_logout_revoke_session(client):
    failed = client.post("/api/auth/login", json={"username": "root", "password": "wrong"})
    assert failed.status_code == 401
    with database.transaction() as conn:
        failure = conn.execute("SELECT outcome FROM audit_events WHERE action='auth.login'").fetchone()
    assert failure[0] == "failure"

    logged_in = client.post("/api/auth/login", json={"username": "root", "password": "A-long-test-password-42"})
    assert logged_in.status_code == 200
    assert logged_in.json()["user"]["roles"] == ["admin"]
    cookie = logged_in.cookies.get("af_session")
    assert cookie
    assert client.get("/api/auth/me").json()["username"] == "root"
    logged_out = client.post("/api/auth/logout")
    assert logged_out.status_code == 204
    assert "af_session" in logged_out.headers.get("set-cookie", "")
    assert client.get("/api/auth/me").status_code == 401
    with database.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0


def test_permission_enforcement_last_admin_and_missing_inference(client):
    client.post("/api/auth/login", json={"username": "root", "password": "A-long-test-password-42"})
    created = client.post("/api/users", json={"username": "reader", "password": "Another-long-password-43", "role_ids": [2]})
    assert created.status_code == 201
    reader = TestClient(app)
    # Authenticate a second client with its own isolated cookie jar.
    assert reader.post("/api/auth/login", json={"username": "reader", "password": "Another-long-password-43"}).status_code == 200
    assert reader.get("/api/audit").status_code == 403
    assert reader.post("/api/ask", json={"question": "How should access be reviewed?"}).status_code == 503
    assert client.patch("/api/users/1", json={"active": False}).status_code == 409
    with database.transaction() as conn:
        outcomes = {r[0] for r in conn.execute("SELECT outcome FROM audit_events WHERE action='authorization.denied'")}
        assert "denied" in outcomes
        assert conn.execute("SELECT count(*) FROM audit_events WHERE action='ask' AND outcome='failure'").fetchone()[0] == 1
    reader.close()


def test_migration_down_removes_schema(tmp_path):
    path = tmp_path / "migration.sqlite3"
    monkeypatch_path = database.DB_PATH
    try:
        database.DB_PATH = path
        database.initialize()
        with sqlite3.connect(path) as conn:
            conn.executescript((database.MIGRATIONS / "001_core_down.sql").read_text(encoding="utf-8"))
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "users" not in tables
        assert "sessions" not in tables
    finally:
        database.DB_PATH = monkeypatch_path
