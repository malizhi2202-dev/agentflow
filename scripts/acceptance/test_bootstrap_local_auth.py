from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


MODULE_PATH = Path(__file__).with_name("bootstrap_local_auth.py")
SPEC = importlib.util.spec_from_file_location("bootstrap_local_auth", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)

SHA = "d405f818812dfc6f2581ce8106a6a1e61bb92774"
TREE_SHA256 = "9a2cfa5255601cb18c5fe7df809e0fdd7b678686ab72b3daaef367b4d282f3a8"
BATCH = f"T01-w0-{TREE_SHA256[:12]}-20261108-01"
SCHEMA = "wda_t01_m79_20261107_d405"
AUTH_SOURCE_ID = "01a1b6d4-af3f-7162-af89-de9077307076"
AUTH_SOURCE = "我明确告诉你使用 mysql -h 127.0.0.1 -P 3307 -u root"
AUTH_SOURCE_SHA256 = "07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40"


class BootstrapLocalAuthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.change = Path(self.temporary.name)
        self.index = self.change / "evidence/01-env.md"
        self.raw = self.change / "evidence/T01/raw"
        self.local = self.change / "evidence/T01/local-runtime"
        self.raw.mkdir(parents=True)
        self.local.mkdir(parents=True)
        self.original = self.raw / "probe.txt"
        self.original.write_text("synthetic source\n", encoding="utf-8")
        self.manifest = self.local / "originals.manifest.json"
        self.write_manifest()
        self.write_index()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def write_index(self, rows: list[tuple[str, str, str]] | None = None) -> None:
        rows = rows or [(BATCH, SCHEMA, TREE_SHA256)]
        lines = []
        for batch, schema, tree_sha256 in rows:
            lines.append(f"- 批次：`{batch}`；代码内容标识：`sha256:{tree_sha256}`。")
            lines.append(f"- 本机 `127.0.0.1:3307` 隔离 schema `{schema}`；W0 evidence checks: PASS。")
        lines.append(f"- 授权来源：评论 `{AUTH_SOURCE_ID}`；原文 SHA-256：`{AUTH_SOURCE_SHA256}`。")
        self.index.write_text("\n".join(lines), encoding="utf-8")

    def write_manifest(self, *, schema: str = SCHEMA, batch: str = BATCH,
                       sha: str = SHA, entries: list[dict] | None = None) -> None:
        data = self.original.read_bytes()
        manifest = {
            "batch_id": batch, "schema": schema, "port": 3307, "sha": sha,
            "code_tree_sha256": TREE_SHA256,
            "authorization_basis": "127.0.0.1:3307 isolated schema",
            "source": AUTH_SOURCE, "authorization_source_id": AUTH_SOURCE_ID,
            "authorization_source_sha256": AUTH_SOURCE_SHA256,
            "originals": entries or [{
                "path": "raw/probe.txt", "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }],
        }
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")

    def resolve(self) -> dict[str, str]:
        with patch.object(bootstrap, "CHANGE", self.change), \
                patch.object(bootstrap, "code_tree_sha256", return_value=TREE_SHA256):
            return bootstrap.current_t01_batch(self.index, self.manifest, SHA)

    def test_resolves_only_current_manifest_bound_batch(self) -> None:
        result = self.resolve()
        self.assertEqual(result, {"batch_id": BATCH, "schema": SCHEMA, "port": "3307", "sha": SHA})

    def test_private_runtime_assets_are_not_counted_as_original_evidence(self) -> None:
        assets = self.local / "mysql-dist"
        assets.mkdir()
        (assets / "setup.py").write_text("synthetic helper, not an original", encoding="utf-8")
        self.assertEqual(self.resolve()["batch_id"], BATCH)

    def test_rejects_old_batch_before_current_batch(self) -> None:
        self.write_index([("T01-local-w0-old", "wda_old", SHA), (BATCH, SCHEMA, SHA)])
        with self.assertRaisesRegex(RuntimeError, "ambiguous"):
            self.resolve()

    def test_rejects_missing_manifest(self) -> None:
        self.manifest.unlink()
        with self.assertRaises(FileNotFoundError):
            self.resolve()

    def test_rejects_ambiguous_manifest_entries(self) -> None:
        entry = {"path": "raw/probe.txt", "bytes": 1, "sha256": "0" * 64}
        self.write_manifest(entries=[entry, entry])
        with self.assertRaisesRegex(RuntimeError, "invalid"):
            self.resolve()

    def test_rejects_schema_or_connection_target_mismatch(self) -> None:
        self.write_manifest(schema="wda_old")
        with self.assertRaisesRegex(RuntimeError, "invalid"):
            self.resolve()

    def test_rejects_sha_mismatch(self) -> None:
        with patch.object(bootstrap, "CHANGE", self.change), \
                patch.object(bootstrap, "code_tree_sha256", return_value=TREE_SHA256):
            with self.assertRaisesRegex(RuntimeError, "invalid"):
                bootstrap.current_t01_batch(self.index, self.manifest, "0" * 40)

    def test_rejects_wrong_authorization_source_id(self) -> None:
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        manifest["authorization_source_id"] = "01a1b6be-099c-7354-8836-4bc57d2fb157"
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "authorization"):
            self.resolve()

    def test_rejects_wrong_authorization_source_hash(self) -> None:
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        manifest["authorization_source_sha256"] = "0" * 64
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "authorization"):
            self.resolve()

    def test_rejects_code_tree_content_mismatch(self) -> None:
        with patch.object(bootstrap, "CHANGE", self.change), \
                patch.object(bootstrap, "code_tree_sha256", return_value="0" * 64):
            with self.assertRaisesRegex(RuntimeError, "code content"):
                bootstrap.current_t01_batch(self.index, self.manifest, SHA)

    def test_invalid_old_first_batch_causes_no_database_write_connection(self) -> None:
        self.write_index([("T01-local-w0-old", "wda_old", TREE_SHA256), (BATCH, SCHEMA, TREE_SHA256)])
        import pymysql
        with patch.object(bootstrap, "CHANGE", self.change), \
                patch.object(bootstrap, "code_tree_sha256", return_value=TREE_SHA256), \
                patch.object(bootstrap.subprocess, "check_output", return_value=SHA), \
                patch.object(bootstrap.sys, "argv", [str(MODULE_PATH), "--verify"]), \
                patch.object(pymysql, "connect") as connect:
            with self.assertRaisesRegex(RuntimeError, "ambiguous"):
                bootstrap.run()
            connect.assert_not_called()

    def assert_run_rejects_before_mysql(self) -> None:
        import pymysql

        with patch.object(bootstrap, "CHANGE", self.change), \
                patch.object(bootstrap, "code_tree_sha256", return_value=TREE_SHA256), \
                patch.object(bootstrap.subprocess, "check_output", return_value=SHA), \
                patch.object(bootstrap.sys, "argv", [str(MODULE_PATH), "--verify"]), \
                patch.object(pymysql, "connect") as connect:
            with self.assertRaises((RuntimeError, FileNotFoundError)):
                bootstrap.run()
            connect.assert_not_called()

    def test_wrong_approval_source_is_rejected_before_mysql(self) -> None:
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        manifest["authorization_source_id"] = "01a1b6be-099c-7354-8836-4bc57d2fb157"
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        self.assert_run_rejects_before_mysql()

    def test_stale_final_head_is_rejected_before_mysql(self) -> None:
        self.write_manifest(sha="0" * 40)
        self.assert_run_rejects_before_mysql()

    def test_missing_manifest_is_rejected_before_mysql(self) -> None:
        self.manifest.unlink()
        self.assert_run_rejects_before_mysql()

    def test_missing_original_is_rejected_before_mysql(self) -> None:
        self.original.unlink()
        self.assert_run_rejects_before_mysql()

    def test_admin_has_admin_permissions(self) -> None:
        self.assertTrue(bootstrap.validate_role("admin", "admin", ["project:read", "user:manage"], True))

    def test_non_admin_synthetic_roles_have_no_escalated_permissions(self) -> None:
        for identity in ("guest", "owner", "participant", "operator"):
            with self.subTest(identity=identity):
                self.assertTrue(bootstrap.validate_role(identity, "user", [], False))

    def test_non_admin_cannot_claim_admin_permissions(self) -> None:
        self.assertFalse(bootstrap.validate_role("guest", "admin", ["user:manage"], False))

    def test_private_raw_files_and_directories_are_restricted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            raw_root = Path(temporary) / "raw"
            nested = raw_root / "project"
            nested.mkdir(parents=True)
            evidence = nested / "audit.jsonl"
            evidence.write_text("synthetic\n", encoding="utf-8")
            bootstrap.secure_raw_permissions(raw_root)
            self.assertEqual(raw_root.stat().st_mode & 0o777, 0o700)
            self.assertEqual(nested.stat().st_mode & 0o777, 0o700)
            self.assertEqual(evidence.stat().st_mode & 0o777, 0o600)

    def test_t02_manifest_records_private_originals_and_provenance(self) -> None:
        raw = self.change / "evidence/T02-1/raw"
        (raw / "project").mkdir(parents=True)
        (raw / "auth-results.json").write_text(json.dumps({"batch": "auth-1", "t01_batch": BATCH,
            "service_sha": SHA}), encoding="utf-8")
        (raw / "identity-credentials.json").write_text('{"admin":"private"}', encoding="utf-8")
        (raw / "project/audit.jsonl").write_text("synthetic\n", encoding="utf-8")
        manifest_path = bootstrap.write_t02_originals_manifest(raw, BATCH, SHA, "auth-1")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["t01_batch_id"], BATCH)
        self.assertEqual(manifest["service_sha"], SHA)
        self.assertEqual(manifest["identity_batch"], "auth-1")
        self.assertEqual(manifest["authorization_source_id"], AUTH_SOURCE_ID)
        self.assertEqual({row["path"] for row in manifest["originals"]},
            {"auth-results.json", "identity-credentials.json", "project/audit.jsonl"})
        self.assertEqual(manifest_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(raw.stat().st_mode & 0o777, 0o700)
        self.assertEqual(bootstrap.verify_t02_originals_manifest(raw, BATCH, SHA, "auth-1"), manifest)

    def test_t02_manifest_rejects_tampered_missing_and_extra_originals(self) -> None:
        raw = self.change / "evidence/T02-1/raw"
        raw.mkdir(parents=True)
        original = raw / "auth-results.json"
        original.write_text(json.dumps({"batch": "auth-1", "t01_batch": BATCH, "service_sha": SHA}), encoding="utf-8")
        (raw / "identity-credentials.json").write_text('{"admin":"private"}', encoding="utf-8")
        bootstrap.write_t02_originals_manifest(raw, BATCH, SHA, "auth-1")
        original.write_text("tampered", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "hash|bytes"):
            bootstrap.verify_t02_originals_manifest(raw, BATCH, SHA, "auth-1")
        original.unlink()
        with self.assertRaisesRegex(RuntimeError, "set"):
            bootstrap.verify_t02_originals_manifest(raw, BATCH, SHA, "auth-1")
        original.write_text("extra", encoding="utf-8")
        (raw / "extra.txt").write_text("extra", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "set"):
            bootstrap.verify_t02_originals_manifest(raw, BATCH, SHA, "auth-1")

    def test_t02_manifest_rejects_stale_sha_and_unsafe_path(self) -> None:
        raw = self.change / "evidence/T02-1/raw"
        raw.mkdir(parents=True)
        (raw / "auth-results.json").write_text(json.dumps({"batch": "auth-1", "t01_batch": BATCH,
            "service_sha": SHA}), encoding="utf-8")
        (raw / "identity-credentials.json").write_text('{"admin":"private"}', encoding="utf-8")
        manifest_path = bootstrap.write_t02_originals_manifest(raw, BATCH, SHA, "auth-1")
        with self.assertRaisesRegex(RuntimeError, "SHA"):
            bootstrap.verify_t02_originals_manifest(raw, BATCH, "0" * 40, "auth-1")
        with patch.object(bootstrap, "ROOT", self.change):
            with self.assertRaisesRegex(RuntimeError, "checkout"):
                bootstrap.verify_t02_originals_manifest(raw, BATCH, SHA, "auth-1")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["originals"][0]["path"] = "../outside"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "path"):
            bootstrap.verify_t02_originals_manifest(raw, BATCH, SHA, "auth-1")


if __name__ == "__main__":
    unittest.main()
