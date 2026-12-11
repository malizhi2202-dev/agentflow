"""P0-1 身份链：服务端会话 / PAT / must_change / 来源闸门（中间件级 + 服务级）。"""
from time_utils import utcnow
import datetime
from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import auth
import config
import database
from models import Base
from models.session import CliLoginGrant, PatToken, SessionToken
from passwords import hash_password
from services import cluster_store, session_service, user_store

PW = "correct-horse-battery-staple"


def _new_engine():
    from tests._mysql_harness import reset_mysql_test_engine
    engine = reset_mysql_test_engine()
    Base.metadata.create_all(engine)
    return engine


class _AuthTestBase(unittest.TestCase):
    """每个用例独立 users.json / audit.jsonl / 内存 DB / 配置基线。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.users_file = os.path.join(self.tmp.name, "users.json")
        self.audit_file = os.path.join(self.tmp.name, "audit.jsonl")
        self.engine = _new_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self._patchers = [
            patch.object(auth, "_users_file", return_value=self.users_file),
            patch.object(auth, "_audit_file", return_value=self.audit_file),
            patch.object(session_service, "SessionLocal", self.Session),
            patch.object(cluster_store, "SessionLocal", self.Session),
            patch.object(user_store, "SessionLocal", self.Session),
            # 隔离数据库：身份链用例不该依赖「仓库里恰好有一份已迁移的库」。
            # /api/admin/workflow 会读 change_log（波 5 声明式账本），不接这份内存库就会 500。
            patch.object(database, "SessionLocal", self.Session),
            patch.object(config, "DEPLOY_MODE", "localhost"),
            patch.object(config, "TRUSTED_PROXY_IPS", []),
            patch.object(config, "ALLOW_CIDRS", []),
            patch.object(config, "TLS_TERMINATED", False),
            patch.object(config, "AUTH_DEBUG_HEADER_ENABLED", False),
            patch.object(config, "AUTH_DEBUG_HEADER_ADMIT_USERS", []),
        ]
        for p in self._patchers:
            p.start()
        # 路由层统一走 get_db：显式覆盖到本用例的内存库（与 users.json / audit.jsonl 同一隔离强度）
        from database import get_db
        from main import app as _app

        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        self._app = _app
        self._get_db = get_db
        _app.dependency_overrides[get_db] = _override_db
        cluster_store.truncate_rate_limits()
        self._write_users([self._user("admin")])

    def tearDown(self):
        # 先清库再撤 patch：清场必须打在本用例的内存库上
        self._app.dependency_overrides.pop(self._get_db, None)
        cluster_store.truncate_rate_limits()
        for p in reversed(self._patchers):
            p.stop()
        self.engine.dispose()
        self.tmp.cleanup()

    # ── 夹具 ──
    def _user(self, uid, role="admin", must_change=False, password=PW, active=True):
        return {
            "id": uid,
            "name": uid,
            "role": role,
            "password_hash": hash_password(password),
            "must_change_password": must_change,
            "project_ids": [],
            "custom_permissions": [p for p in ("project:read", "project:write")] if role != "admin" else [],
            "created_at": datetime.datetime.now().isoformat(),
            "active": active,
        }

    def _write_users(self, users):
        with open(self.users_file, "w", encoding="utf-8") as f:
            json.dump({"users": users}, f)

    def _read_users(self):
        with open(self.users_file, encoding="utf-8") as f:
            return json.load(f)

    def _audit_lines(self):
        if not os.path.exists(self.audit_file):
            return []
        with open(self.audit_file, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def _client(self, host="127.0.0.1"):
        from main import app

        return TestClient(app, client=(host, 50000))

    def _login(self, client, uid="admin", pw=PW):
        return client.post("/api/auth/login", json={"user_id": uid, "password": pw})

    def _cookie(self, client):
        return client.cookies.get("af_session") or client.cookies.get("__Host-session")

    def _set_expiry(self, expires_at=None, absolute=None):
        db = self.Session()
        try:
            row = db.query(SessionToken).order_by(SessionToken.id.desc()).first()
            if expires_at is not None:
                row.expires_at = expires_at
            if absolute is not None:
                row.absolute_expires_at = absolute
            db.commit()
        finally:
            db.close()


class TestIdentityChain(_AuthTestBase):
    def test_self_profile_update_is_scoped_validated_and_round_trips(self):
        self._write_users([self._user("admin"), self._user("bob", role="user")])
        admin = self._client()
        bob = self._client()
        self._login(admin, "admin", PW)
        self._login(bob, "bob", PW)

        changed = admin.patch("/api/auth/me", json={
            "name": "  管理员  ", "language": "zh-Hans",
            "timezone": "Asia/Shanghai", "profile_description": "  项目协调者  ",
        })
        self.assertEqual(200, changed.status_code, changed.text)
        profile = changed.json()["user"]
        self.assertEqual("管理员", profile["name"])
        self.assertEqual("Asia/Shanghai", profile["timezone"])
        self.assertEqual("项目协调者", profile["profile_description"])
        self.assertEqual("admin", admin.get("/api/auth/me").json()["user"]["id"])
        self.assertEqual("bob", bob.get("/api/auth/me").json()["user"]["name"])

        invalid_timezone = admin.patch("/api/auth/me", json={"timezone": "Mars/Base"})
        self.assertEqual(400, invalid_timezone.status_code)
        invalid_language = admin.patch("/api/auth/me", json={"language": "xx"})
        self.assertEqual(400, invalid_language.status_code)
        too_long = admin.patch("/api/auth/me", json={"profile_description": "中" * 2001})
        self.assertEqual(400, too_long.status_code)

    def test_self_profile_update_cannot_change_role_or_permissions(self):
        client = self._client()
        self._login(client)
        changed = client.patch("/api/auth/me", json={
            "name": "Admin", "role": "member", "custom_permissions": ["user:manage"],
            "active": False,
        })
        self.assertEqual(200, changed.status_code, changed.text)
        self.assertEqual("admin", changed.json()["user"]["role"])
        self.assertEqual([], changed.json()["user"]["custom_permissions"])
        self.assertTrue(changed.json()["user"]["active"])

    def test_self_profile_update_persists_in_authoritative_user_table(self):
        user_store.replace_all([self._user("admin")])
        client = self._client()
        self._login(client)
        changed = client.patch("/api/auth/me", json={
            "name": "Table Admin", "language": "en", "timezone": "UTC",
            "profile_description": "Stored in MySQL",
        })
        self.assertEqual(200, changed.status_code, changed.text)
        persisted = user_store.get("admin")
        self.assertEqual("Table Admin", persisted["name"])
        self.assertEqual("en", persisted["language"])
        self.assertEqual("UTC", persisted["timezone"])
        self.assertEqual("Stored in MySQL", persisted["profile_description"])

    def test_missing_credentials_is_401(self):
        r = self._client().get("/api/admin/workflow")
        self.assertEqual(401, r.status_code)

    def test_x_user_id_no_longer_authenticates(self):
        r = self._client().get("/api/admin/workflow", headers={"X-User-Id": "admin"})
        self.assertEqual(401, r.status_code)

    def test_login_sets_httponly_cookie_and_me_has_no_hash(self):
        c = self._client()
        r = self._login(c)
        self.assertEqual(200, r.status_code, r.text)
        self.assertFalse(r.json()["must_change_password"])
        self.assertTrue(self._cookie(c))

        me = c.get("/api/auth/me")
        self.assertEqual(200, me.status_code)
        self.assertNotIn("password_hash", me.json()["user"])
        # 认证后普通接口可用
        self.assertEqual(200, c.get("/api/admin/workflow").status_code)

    def test_login_error_is_generic(self):
        c = self._client()
        unknown = c.post("/api/auth/login", json={"user_id": "ghost", "password": "x"})
        wrong = c.post("/api/auth/login", json={"user_id": "admin", "password": "x"})
        self.assertEqual(401, unknown.status_code)
        self.assertEqual(401, wrong.status_code)
        self.assertEqual(unknown.json()["detail"], wrong.json()["detail"])

    def test_invalid_cookie_is_401(self):
        c = self._client()
        c.cookies.set("af_session", "forged-token")
        self.assertEqual(401, c.get("/api/auth/me").status_code)

    def test_logout_revokes_session(self):
        c = self._client()
        self._login(c)
        old = self._cookie(c)
        self.assertEqual(200, c.post("/api/auth/logout").status_code)
        c2 = self._client()
        c2.cookies.set("af_session", old)
        self.assertEqual(401, c2.get("/api/auth/me").status_code)

    def test_refresh_rotates_near_deadline_and_replay_fails(self):
        c = self._client()
        self.assertEqual(200, self._login(c).status_code)
        original = self._cookie(c)

        early = c.post("/api/auth/refresh")
        self.assertEqual(200, early.status_code, early.text)
        self.assertFalse(early.json()["renewed"])
        self.assertEqual(original, self._cookie(c))
        self.assertNotIn("token", early.json())

        self._set_expiry(absolute=utcnow() + datetime.timedelta(minutes=10))
        renewed = c.post("/api/auth/refresh")
        self.assertEqual(200, renewed.status_code, renewed.text)
        self.assertTrue(renewed.json()["renewed"])
        self.assertNotIn("token", renewed.json())
        self.assertNotEqual(original, self._cookie(c))
        self.assertEqual(200, c.get("/api/auth/me").status_code)

        replay = self._client()
        replay.cookies.set("af_session", original)
        self.assertEqual(401, replay.post("/api/auth/refresh").status_code)
        self.assertEqual(401, replay.get("/api/auth/me").status_code)

    def test_refresh_rejects_pat_and_expired_cookie(self):
        c = self._client()
        self._login(c)
        pat = session_service.create_pat("admin", "refresh-denied", [])
        machine = self._client()
        machine.headers.update({"Authorization": f"Bearer {pat['token']}"})
        self.assertEqual(400, machine.post("/api/auth/refresh").status_code)
        self._set_expiry(absolute=utcnow() - datetime.timedelta(seconds=1))
        self.assertEqual(401, c.post("/api/auth/refresh").status_code)

    def test_concurrent_refresh_mints_only_one_replacement(self):
        c = self._client()
        self._login(c)
        original = self._cookie(c)
        self._set_expiry(absolute=utcnow() + datetime.timedelta(minutes=10))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(
                lambda _: session_service.refresh_session(original, "admin"), range(2)))
        self.assertEqual(1, sum(bool(result and result["renewed"]) for result in results))
        self.assertEqual(1, sum(result is None for result in results))
        with self.Session() as db:
            live = [row for row in db.query(SessionToken).filter_by(user_id="admin").all()
                    if row.revoked_at is None]
        self.assertEqual(1, len(live))

    def test_refreshed_session_still_obeys_account_changes(self):
        self._write_users([self._user("admin"), self._user("bob", role="user")])
        admin = self._client()
        bob = self._client()
        self._login(admin)
        self._login(bob, "bob")
        self._set_expiry(absolute=utcnow() + datetime.timedelta(minutes=10))
        self.assertTrue(bob.post("/api/auth/refresh").json()["renewed"])

        changed = admin.put("/api/auth/users/bob", json={"role": "admin"})
        self.assertEqual(200, changed.status_code, changed.text)
        self.assertEqual(401, bob.post("/api/auth/refresh").status_code)

        self._login(bob, "bob")
        disabled = admin.put("/api/auth/users/bob", json={"active": False})
        self.assertEqual(200, disabled.status_code, disabled.text)
        self.assertEqual(401, bob.post("/api/auth/refresh").status_code)

    def test_idle_and_absolute_expiry(self):
        c = self._client()
        self._login(c)
        self._set_expiry(expires_at=utcnow() - datetime.timedelta(seconds=1))
        self.assertEqual(401, c.get("/api/auth/me").status_code)

        c = self._client()
        self._login(c)
        self._set_expiry(
            expires_at=utcnow() + datetime.timedelta(minutes=30),
            absolute=utcnow() - datetime.timedelta(seconds=1),
        )
        self.assertEqual(401, c.get("/api/auth/me").status_code)

    def test_login_throttle(self):
        c = self._client()
        for _ in range(config.LOGIN_MAX_FAILURES):
            self.assertEqual(401, c.post(
                "/api/auth/login", json={"user_id": "admin", "password": "wrong"}).status_code)
        r = c.post("/api/auth/login", json={"user_id": "admin", "password": "wrong"})
        self.assertEqual(429, r.status_code)

    def test_active_false_cannot_login(self):
        self._write_users([self._user("admin"), self._user("bob", role="user", active=False)])
        c = self._client()
        r = self._login(c, "bob", PW)
        self.assertEqual(403, r.status_code)
        self.assertFalse(self._cookie(c))


class TestMustChangePassword(_AuthTestBase):
    def test_must_change_blocks_api_but_allows_auth_flow(self):
        self._write_users([self._user("admin", must_change=True)])
        c = self._client()
        r = self._login(c)
        self.assertEqual(200, r.status_code, r.text)
        self.assertTrue(r.json()["must_change_password"])

        blocked = c.get("/api/admin/workflow")
        self.assertEqual(403, blocked.status_code)
        self.assertEqual("password_change_required", blocked.json().get("code"))
        # /api/auth/* 是唯一豁免面
        self.assertEqual(200, c.get("/api/auth/me").status_code)

        changed = c.post("/api/auth/password", json={
            "old_password": PW, "new_password": "new-correct-horse-battery",
        })
        self.assertEqual(200, changed.status_code, changed.text)
        self.assertEqual(200, c.get("/api/admin/workflow").status_code)
        self.assertFalse(self._read_users()["users"][0]["must_change_password"])

    def test_weak_new_password_rejected(self):
        self._write_users([self._user("admin", must_change=True)])
        c = self._client()
        self._login(c)
        r = c.post("/api/auth/password", json={"old_password": PW, "new_password": "123456"})
        self.assertEqual(400, r.status_code)

    def test_wrong_old_password_rejected(self):
        self._write_users([self._user("admin", must_change=True)])
        c = self._client()
        self._login(c)
        r = c.post("/api/auth/password", json={
            "old_password": "not-the-password", "new_password": "new-correct-horse-battery",
        })
        self.assertEqual(400, r.status_code)


class TestSessionRotation(_AuthTestBase):
    def test_password_change_rotates_session(self):
        c = self._client()
        self._login(c)
        old_cookie = self._cookie(c)
        r = c.post("/api/auth/password", json={
            "old_password": PW, "new_password": "new-correct-horse-battery",
        })
        self.assertEqual(200, r.status_code, r.text)
        # 旧 cookie 作废，新 cookie 可用
        c_old = self._client()
        c_old.cookies.set("af_session", old_cookie)
        self.assertEqual(401, c_old.get("/api/auth/me").status_code)
        self.assertEqual(200, c.get("/api/auth/me").status_code)

    def test_permission_change_revokes_target_sessions(self):
        self._write_users([self._user("admin"), self._user("bob", role="user")])
        admin = self._client()
        self._login(admin)
        bob = self._client()
        self.assertEqual(200, self._login(bob, "bob").status_code)
        self.assertEqual(200, bob.get("/api/auth/me").status_code)

        r = admin.put("/api/auth/users/bob", json={"role": "admin"})
        self.assertEqual(200, r.status_code, r.text)
        self.assertEqual(401, bob.get("/api/auth/me").status_code)

    def test_sessions_list_and_manual_revoke(self):
        c = self._client()
        self._login(c)
        rows = c.get("/api/auth/sessions").json()["sessions"]
        self.assertEqual(1, len(rows))
        self.assertTrue(rows[0]["current"])
        self.assertEqual(200, c.delete(f"/api/auth/sessions/{rows[0]['id']}").status_code)
        self.assertEqual(401, c.get("/api/auth/me").status_code)

    def test_revoke_other_users_session_is_404(self):
        self._write_users([self._user("admin"), self._user("bob", role="user")])
        admin = self._client()
        self._login(admin)
        bob = self._client()
        self._login(bob, "bob")
        bob_session = bob.get("/api/auth/sessions").json()["sessions"][0]["id"]
        self.assertEqual(404, admin.delete(f"/api/auth/sessions/{bob_session}").status_code)


class TestPat(_AuthTestBase):
    def test_cli_subprocess_browser_handoff_saves_private_profile(self):
        import pathlib
        import select
        import socket
        import subprocess
        import threading
        import time
        from urllib.parse import parse_qs, urlencode, urlsplit
        from urllib.request import urlopen
        import uvicorn

        owner = self._client()
        self._login(owner)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            self._app, host="127.0.0.1", port=port, log_level="error", lifespan="off", ws="none",
        ))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        process = None
        try:
            deadline = time.monotonic() + 10
            while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(server.started)
            address = f"http://127.0.0.1:{port}"
            config_path = pathlib.Path(self.tmp.name) / "cli.json"
            cli = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "agentflow_cli.py"
            process = subprocess.Popen(
                [sys.executable, str(cli), "auth", "login", "--no-browser",
                 "--api-url", address, "--app-url", address],
                env={**os.environ, "AGENTFLOW_CLI_CONFIG": str(config_path)},
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            # Windows select() accepts sockets, not subprocess pipes.
            import queue
            login_lines = queue.Queue()
            reader = threading.Thread(target=lambda: login_lines.put(process.stderr.readline()), daemon=True)
            reader.start()
            login_line = login_lines.get(timeout=10)
            self.assertTrue(login_line, "CLI 没有输出登录地址")
            self.assertIn("/auth/cli?", login_line)
            params = parse_qs(urlsplit(login_line.split("：", 1)[1].strip()).query)
            callback = params["callback_url"][0]
            state = params["state"][0]
            issued = owner.post("/api/auth/cli-grants", json={
                "callback_url": callback, "state": state,
            })
            self.assertEqual(200, issued.status_code, issued.text)
            with urlopen(f"{callback}?{urlencode({'code': issued.json()['code'], 'state': state})}", timeout=10) as response:
                self.assertEqual(200, response.status)
            stdout, stderr = process.communicate(timeout=20)
            self.assertEqual(0, process.returncode, stderr)
            self.assertIn("已登录为 admin", stdout)
            if os.name == 'nt':
                # NTFS access is represented by the DACL, not POSIX mode bits.
                acl_script = ('$acl=Get-Acl -LiteralPath $env:AF_TEST_PROFILE_PATH; '
                    '$acl.Access | Where-Object AccessControlType -eq Allow | '
                    'ForEach-Object { $_.IdentityReference.Translate('
                    '[System.Security.Principal.SecurityIdentifier]).Value } | ConvertTo-Json -Compress')
                acl = subprocess.check_output(['powershell','-NoProfile','-NonInteractive','-Command',acl_script],
                    env={**os.environ,'AF_TEST_PROFILE_PATH':str(config_path)},text=True)
                identities = json.loads(acl)
                identities = [identities] if isinstance(identities,str) else identities
                self.assertFalse(set(identities or []) & {'S-1-1-0','S-1-5-11','S-1-5-32-545'})
            else:
                self.assertEqual(0o600, config_path.stat().st_mode & 0o777)
            saved = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual("admin", saved["user_id"])
            self.assertEqual(address, saved["api_url"])
            self.assertNotIn(saved["token"], stdout + stderr)
            self.assertEqual(200, self._client().get("/api/auth/me", headers={
                "Authorization": f"Bearer {saved['token']}",
            }).status_code)
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                process.communicate(timeout=5)
            server.should_exit = True
            server_thread.join(timeout=10)

    def test_cli_grant_is_single_use_state_bound_and_issues_identity_pat(self):
        owner = self._client()
        self._login(owner)
        callback = "http://127.0.0.1:45872/callback"
        state = "a" * 32
        issued = owner.post("/api/auth/cli-grants", json={
            "callback_url": callback, "state": state,
        })
        self.assertEqual(200, issued.status_code, issued.text)
        self.assertEqual("no-store", issued.headers.get("cache-control"))
        code = issued.json()["code"]
        with open(self.audit_file, encoding="utf-8") as audit:
            self.assertNotIn(code, audit.read())
        db = self.Session()
        try:
            grant = db.query(CliLoginGrant).one()
            self.assertNotEqual(code, grant.code_hash)
        finally:
            db.close()

        wrong = self._client().post("/api/auth/cli-grants/redeem", json={
            "code": code, "state": "b" * 32,
        })
        self.assertEqual(401, wrong.status_code)
        redeemed = self._client().post("/api/auth/cli-grants/redeem", json={
            "code": code, "state": state,
        })
        self.assertEqual(200, redeemed.status_code, redeemed.text)
        self.assertEqual("no-store", redeemed.headers.get("cache-control"))
        pat = redeemed.json()["token"]
        self.assertTrue(pat.startswith(session_service.PAT_PREFIX))
        self.assertEqual("admin", self._client().get("/api/auth/me", headers={
            "Authorization": f"Bearer {pat}",
        }).json()["user"]["id"])
        self.assertEqual(403, self._client().get("/api/auth/users", headers={
            "Authorization": f"Bearer {pat}",
        }).status_code)
        self.assertEqual(401, self._client().post("/api/auth/cli-grants/redeem", json={
            "code": code, "state": state,
        }).status_code)

    def test_cli_grant_rejects_bad_callback_pat_source_expiry_and_disabled_user(self):
        owner = self._client()
        self._login(owner)
        for callback in ("https://127.0.0.1:1234/callback", "http://evil.com:1234/callback",
                         "http://127.0.0.1:1234/other", "http://127.0.0.1:1234/callback?x=1",
                         "http://127.0.0.1:1234@evil.com/callback"):
            response = owner.post("/api/auth/cli-grants", json={
                "callback_url": callback, "state": "a" * 32,
            })
            self.assertEqual(400, response.status_code, callback)
        self.assertEqual(401, self._client().post("/api/auth/cli-grants", json={
            "callback_url": "http://localhost:1234/callback", "state": "a" * 32,
        }).status_code)
        limited = owner.post("/api/auth/tokens", json={"name": "identity", "scopes": []})
        self.assertEqual(200, limited.status_code, limited.text)
        self.assertEqual(403, self._client().post("/api/auth/cli-grants", json={
            "callback_url": "http://localhost:1234/callback", "state": "a" * 32,
        }, headers={"Authorization": f"Bearer {limited.json()['token']['token']}"}).status_code)

        issue = lambda: owner.post("/api/auth/cli-grants", json={
            "callback_url": "http://localhost:1234/callback", "state": "a" * 32,
        }).json()["code"]
        expired_code = issue()
        db = self.Session()
        try:
            db.query(CliLoginGrant).filter_by(code_hash=session_service.hash_token(expired_code)).update({
                "expires_at": utcnow() - datetime.timedelta(seconds=1),
            })
            db.commit()
        finally:
            db.close()
        self.assertEqual(401, self._client().post("/api/auth/cli-grants/redeem", json={
            "code": expired_code, "state": "a" * 32,
        }).status_code)

        disabled_code = issue()
        self._write_users([self._user("admin", active=False)])
        self.assertEqual(401, self._client().post("/api/auth/cli-grants/redeem", json={
            "code": disabled_code, "state": "a" * 32,
        }).status_code)

    def test_cli_grant_concurrent_redeem_creates_only_one_pat(self):
        from concurrent.futures import ThreadPoolExecutor

        owner = self._client()
        self._login(owner)
        state = "b" * 32
        issued = owner.post("/api/auth/cli-grants", json={
            "callback_url": "http://127.0.0.1:45679/callback", "state": state,
        })
        self.assertEqual(200, issued.status_code, issued.text)
        code = issued.json()["code"]

        def exchange():
            return self._client().post("/api/auth/cli-grants/redeem", json={
                "code": code, "state": state,
            }).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: exchange(), range(2)))
        self.assertEqual(sorted(results), [200, 401])
        db = self.Session()
        try:
            self.assertEqual(1, db.query(PatToken).filter_by(name="AgentFlow CLI").count())
        finally:
            db.close()

    def test_pat_cannot_request_permissions_the_user_does_not_have(self):
        self._write_users([self._user("admin"), self._user("bob", role="user")])
        bob = self._client()
        self._login(bob, "bob")

        response = bob.post("/api/auth/tokens", json={
            "name": "privilege-escalation", "scopes": ["user:manage"],
        })

        self.assertEqual(403, response.status_code, response.text)
        self.assertIn("权限", response.json()["detail"])

    def test_pat_scopes_restrict_permission_checks_even_for_an_admin_account(self):
        owner = self._client()
        self._login(owner)
        created = owner.post("/api/auth/tokens", json={
            "name": "read-only", "scopes": ["project:read"],
        })
        self.assertEqual(200, created.status_code, created.text)
        token = created.json()["token"]["token"]

        response = self._client().get("/api/auth/users", headers={
            "Authorization": f"Bearer {token}",
        })

        self.assertEqual(403, response.status_code, response.text)

        from models.agent import Agent
        db = self.Session()
        try:
            db.add(Agent(owner_id="alice", name="private-agent", runtime="codex",
                         model_provider="openai", model_name="test", api_key_encrypted=""))
            db.commit()
        finally:
            db.close()
        agents = self._client().get("/api/agents", headers={
            "Authorization": f"Bearer {token}",
        })
        self.assertEqual(200, agents.status_code, agents.text)
        self.assertNotIn("private-agent", [row["name"] for row in agents.json()["agents"]])

    def test_pat_loses_a_scope_when_the_account_permission_is_revoked(self):
        owner = self._client()
        self._login(owner)
        created = owner.post("/api/auth/tokens", json={
            "name": "temporary-user-manager", "scopes": ["user:manage"],
        })
        self.assertEqual(200, created.status_code, created.text)
        token = created.json()["token"]["token"]

        self._write_users([self._user("admin", role="user")])
        response = self._client().get("/api/auth/users", headers={
            "Authorization": f"Bearer {token}",
        })

        self.assertEqual(403, response.status_code, response.text)

    def test_pat_bearer_auth_and_revoke(self):
        c = self._client()
        self._login(c)
        created = c.post("/api/auth/tokens", json={
            "name": "ci", "scopes": ["project:read"], "expires_days": 5,
        })
        self.assertEqual(200, created.status_code, created.text)
        token = created.json()["token"]["token"]
        self.assertTrue(token.startswith(session_service.PAT_PREFIX))
        pat_id = created.json()["token"]["id"]

        ci = self._client()
        r = ci.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(200, r.status_code)
        self.assertEqual("admin", r.json()["user"]["id"])

        self.assertEqual(200, c.delete(f"/api/auth/tokens/{pat_id}").status_code)
        self.assertEqual(401, ci.get("/api/auth/me",
                                   headers={"Authorization": f"Bearer {token}"}).status_code)

    def test_pat_rejects_no_expiry_and_bad_scope(self):
        c = self._client()
        self._login(c)
        self.assertEqual(400, c.post("/api/auth/tokens", json={
            "name": "forever", "scopes": ["project:read"], "expires_days": 0}).status_code)
        self.assertEqual(400, c.post("/api/auth/tokens", json={
            "name": "x", "scopes": ["not-a-permission"]}).status_code)
        self.assertEqual(400, c.post("/api/auth/tokens", json={
            "name": "x"}).status_code)

    def test_member_can_create_identity_only_pat_without_global_permission(self):
        self._write_users([self._user("admin"), self._user("bob", role="user")])
        bob = self._client()
        self._login(bob, "bob")
        created = bob.post("/api/auth/tokens", json={
            "name": "member-cli", "scopes": [], "expires_days": 90,
        })
        self.assertEqual(200, created.status_code, created.text)
        self.assertEqual([], created.json()["token"]["scopes"])
        token = created.json()["token"]["token"]
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual("bob", self._client().get("/api/auth/me", headers=headers).json()["user"]["id"])
        self.assertEqual(403, self._client().get("/api/auth/users", headers=headers).status_code)

    def test_unknown_pat_is_401(self):
        c = self._client()
        self.assertEqual(401, c.get("/api/auth/me", headers={
            "Authorization": "Bearer af_pat_nope"}).status_code)

    def test_current_pat_renews_in_place_inside_seven_day_window(self):
        owner = self._client()
        self._login(owner)
        created = owner.post("/api/auth/tokens", json={
            "name": "daemon", "scopes": ["project:read"], "expires_days": 30,
        })
        self.assertEqual(200, created.status_code, created.text)
        issued = created.json()["token"]
        raw_token = issued["token"]
        db = self.Session()
        try:
            row = db.query(PatToken).filter_by(id=issued["id"]).one()
            row.expires_at = utcnow() + datetime.timedelta(days=3)
            db.commit()
        finally:
            db.close()

        cli = self._client()
        response = cli.post("/api/auth/tokens/current/renew", headers={
            "Authorization": f"Bearer {raw_token}",
        })

        self.assertEqual(200, response.status_code, response.text)
        result = response.json()
        self.assertTrue(result["renewed"])
        self.assertTrue(result["expires_at"].endswith("Z"))
        renewed_expiry = datetime.datetime.fromisoformat(result["expires_at"])
        self.assertGreater(renewed_expiry.astimezone(datetime.timezone.utc),
                           utcnow().replace(tzinfo=datetime.timezone.utc)
                           + datetime.timedelta(days=89))
        self.assertNotIn("token", result)
        self.assertEqual(200, cli.get("/api/auth/me", headers={
            "Authorization": f"Bearer {raw_token}",
        }).status_code)
        db = self.Session()
        try:
            row = db.query(PatToken).filter_by(id=issued["id"]).one()
            self.assertEqual(["project:read"], json.loads(row.scopes_json))
        finally:
            db.close()

    def test_current_pat_renewal_is_noop_outside_window_and_cookie_session_is_rejected(self):
        owner = self._client()
        self._login(owner)
        created = owner.post("/api/auth/tokens", json={
            "name": "later", "scopes": ["project:read"], "expires_days": 30,
        })
        issued = created.json()["token"]
        raw_token = issued["token"]
        expected = utcnow() + datetime.timedelta(days=30)
        db = self.Session()
        try:
            db.query(PatToken).filter_by(id=issued["id"]).update(
                {PatToken.expires_at: expected}, synchronize_session=False)
            db.commit()
        finally:
            db.close()

        response = self._client().post("/api/auth/tokens/current/renew", headers={
            "Authorization": f"Bearer {raw_token}",
        })
        self.assertEqual(200, response.status_code, response.text)
        self.assertFalse(response.json()["renewed"])
        self.assertAlmostEqual(expected.replace(tzinfo=datetime.timezone.utc).timestamp(),
                               datetime.datetime.fromisoformat(response.json()["expires_at"]).timestamp(),
                               delta=1)
        self.assertEqual(400, owner.post("/api/auth/tokens/current/renew").status_code)

    def test_current_pat_renewal_rejects_expired_and_revoked_credentials(self):
        owner = self._client()
        self._login(owner)
        for name, expiry_days, revoke in (("expired", -1, False), ("revoked", 3, True)):
            with self.subTest(name=name):
                created = owner.post("/api/auth/tokens", json={
                    "name": name, "scopes": ["project:read"], "expires_days": 30,
                })
                issued = created.json()["token"]
                db = self.Session()
                try:
                    row = db.query(PatToken).filter_by(id=issued["id"]).one()
                    row.expires_at = utcnow() + datetime.timedelta(days=expiry_days)
                    if revoke:
                        row.revoked_at = utcnow()
                    db.commit()
                finally:
                    db.close()
                response = self._client().post("/api/auth/tokens/current/renew", headers={
                    "Authorization": f"Bearer {issued['token']}",
                })
                self.assertEqual(401, response.status_code, response.text)

    def test_pat_renewal_service_requires_the_token_owner(self):
        owner = self._client()
        self._login(owner)
        issued = owner.post("/api/auth/tokens", json={
            "name": "owner-check", "scopes": ["project:read"], "expires_days": 3,
        }).json()["token"]

        self.assertIsNone(session_service.renew_pat(issued["token"], "bob"))

        db = self.Session()
        try:
            row = db.query(PatToken).filter_by(id=issued["id"]).one()
            self.assertGreater(row.expires_at, utcnow() + datetime.timedelta(days=2))
        finally:
            db.close()

    def test_current_pat_renewal_at_seven_day_boundary_is_eligible(self):
        owner = self._client()
        self._login(owner)
        issued = owner.post("/api/auth/tokens", json={
            "name": "boundary", "scopes": ["project:read"], "expires_days": 30,
        }).json()["token"]
        db = self.Session()
        try:
            row = db.query(PatToken).filter_by(id=issued["id"]).one()
            row.expires_at = utcnow() + datetime.timedelta(days=7)
            db.commit()
        finally:
            db.close()

        response = self._client().post("/api/auth/tokens/current/renew", headers={
            "Authorization": f"Bearer {issued['token']}",
        })

        self.assertEqual(200, response.status_code, response.text)
        self.assertTrue(response.json()["renewed"], response.text)

    def test_concurrent_current_pat_renewal_extends_once_and_keeps_token_live(self):
        from concurrent.futures import ThreadPoolExecutor

        owner = self._client()
        self._login(owner)
        issued = owner.post("/api/auth/tokens", json={
            "name": "parallel", "scopes": ["project:read"], "expires_days": 30,
        }).json()["token"]
        db = self.Session()
        try:
            row = db.query(PatToken).filter_by(id=issued["id"]).one()
            row.expires_at = utcnow() + datetime.timedelta(days=2)
            db.commit()
        finally:
            db.close()

        def renew():
            client = self._client()
            return client.post("/api/auth/tokens/current/renew", headers={
                "Authorization": f"Bearer {issued['token']}",
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _index: renew(), range(2)))
        self.assertEqual([200, 200], sorted(response.status_code for response in responses))
        self.assertEqual(1, sum(response.json()["renewed"] for response in responses))
        self.assertTrue(all(response.json()["expires_at"] for response in responses))
        self.assertEqual(200, self._client().get("/api/auth/me", headers={
            "Authorization": f"Bearer {issued['token']}",
        }).status_code)


class TestDeploymentGate(_AuthTestBase):
    def test_login_user_store_uses_the_isolated_test_database(self):
        self.assertIs(user_store.SessionLocal, self.Session)

    def test_source_gate_rejects_non_loopback_but_keeps_cors_headers(self):
        c = self._client(host="10.1.2.3")
        r = c.get("/api/auth/me", headers={"Origin": config.CORS_ORIGIN})
        self.assertEqual(403, r.status_code)
        self.assertEqual(config.CORS_ORIGIN, r.headers.get("access-control-allow-origin"))

    def test_health_is_exempt_from_source_gate(self):
        c = self._client(host="10.1.2.3")
        r = c.get("/api/health")
        self.assertEqual(200, r.status_code)

    def test_debug_header_triple_opt_in(self):
        with patch.object(config, "AUTH_DEBUG_HEADER_ENABLED", True), \
             patch.object(config, "AUTH_DEBUG_HEADER_ADMIT_USERS", ["admin"]):
            c = self._client()
            self.assertEqual(200, c.get("/api/auth/me",
                                        headers={"X-User-Id": "admin"}).status_code)
            self.assertTrue(any(e.get("action") == "auth:debug_header"
                                for e in self._audit_lines()))
            # admit 白名单外仍 401
            self.assertEqual(401, c.get("/api/auth/me",
                                        headers={"X-User-Id": "bob"}).status_code)
        # env 关闭 → 头完全失效
        self.assertEqual(401, self._client().get(
            "/api/auth/me", headers={"X-User-Id": "admin"}).status_code)

    def test_debug_header_off_outside_localhost(self):
        self._write_users([self._user("admin")])
        with patch.object(config, "AUTH_DEBUG_HEADER_ENABLED", True), \
             patch.object(config, "AUTH_DEBUG_HEADER_ADMIT_USERS", ["admin"]), \
             patch.object(config, "DEPLOY_MODE", "lan"), \
             patch.object(config, "ALLOW_CIDRS", ["127.0.0.0/8"]):
            self.assertEqual(401, self._client().get(
                "/api/auth/me", headers={"X-User-Id": "admin"}).status_code)

    def test_lan_mode_allows_cidr_and_blocks_others(self):
        with patch.object(config, "DEPLOY_MODE", "lan"), \
             patch.object(config, "ALLOW_CIDRS", ["10.1.0.0/16"]):
            c = self._client(host="10.1.2.3")
            self.assertEqual(401, c.get("/api/auth/me").status_code)  # 放行后仍要身份
            self.assertEqual(403, self._client(host="10.2.2.3").get(
                "/api/auth/me").status_code)

    def test_behind_proxy_uses_xff_for_audit_only(self):
        with patch.object(config, "DEPLOY_MODE", "behind-proxy"), \
             patch.object(config, "TRUSTED_PROXY_IPS", ["10.0.0.5"]):
            c = self._client(host="10.0.0.5")
            r = self._login(c)
            self.assertEqual(200, r.status_code, r.text)
            self.assertEqual(200, c.get("/api/auth/me").status_code)
            # 直连客户端（非可信代理）一律拒绝
            self.assertEqual(403, self._client(host="203.0.113.9").get(
                "/api/auth/me").status_code)


class TestSessionService(unittest.TestCase):
    """服务层边界：过期清理 / PAT 过期 / 列表过滤。"""

    def setUp(self):
        self.engine = _new_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)

    def tearDown(self):
        self.engine.dispose()

    def test_cleanup_removes_only_old_expired(self):
        db = self.Session()
        old = SessionToken(
            token_hash=session_service.hash_token("old"), user_id="u",
            created_at=utcnow(),
            last_seen=utcnow(),
            expires_at=utcnow() - datetime.timedelta(days=10),
            absolute_expires_at=utcnow() - datetime.timedelta(days=10),
        )
        fresh = SessionToken(
            token_hash=session_service.hash_token("fresh"), user_id="u",
            created_at=utcnow(),
            last_seen=utcnow(),
            expires_at=utcnow() + datetime.timedelta(minutes=10),
            absolute_expires_at=utcnow() + datetime.timedelta(hours=1),
        )
        db.add_all([old, fresh]); db.commit(); db.close()

        db = self.Session()
        try:
            removed = session_service.cleanup_expired(db=db)
        finally:
            db.close()
        self.assertEqual(1, removed)
        db = self.Session()
        try:
            self.assertEqual(1, len(session_service.list_sessions("u", db=db)))
        finally:
            db.close()

    def test_pat_expiry_filters_list_and_resolve(self):
        db = self.Session()
        try:
            row = session_service.create_pat("u", "t", ["project:read"], expires_days=1,
                                             db=db)
        finally:
            db.close()
        db = self.Session()
        try:
            self.assertEqual(1, len(session_service.list_pats("u", db=db)))
        finally:
            db.close()
        db = self.Session()
        tok = db.query(PatToken).filter(PatToken.id == row["id"]).first()
        tok.expires_at = utcnow() - datetime.timedelta(seconds=1)
        db.commit(); db.close()
        db = self.Session()
        try:
            self.assertIsNone(session_service.resolve_pat(row["token"], db=db))
        finally:
            db.close()
        db = self.Session()
        try:
            self.assertEqual([], session_service.list_pats("u", db=db))
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
