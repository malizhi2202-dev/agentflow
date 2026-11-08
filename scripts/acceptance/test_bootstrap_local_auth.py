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
CODE_SHA = bootstrap.current_code_content_sha()
BATCH = f"T01-w0-{CODE_SHA[:8]}-20261107-01"
SCHEMA = "wda_t01_m79_20261107_d405"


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
        rows = rows or [(BATCH, SCHEMA, SHA)]
        lines = []
        for batch, schema, sha in rows:
            lines.append(f"- 批次：`{batch}`；执行 SHA：`{sha}`。")
            lines.append(f"- 本机 `127.0.0.1:3307` 隔离 schema `{schema}`；W0 evidence checks: PASS。")
            lines.append(f"- 代码内容标识：`{CODE_SHA}`。")
        self.index.write_text("\n".join(lines), encoding="utf-8")

    def write_manifest(self, *, schema: str = SCHEMA, batch: str = BATCH,
                       sha: str = SHA, entries: list[dict] | None = None) -> None:
        data = self.original.read_bytes()
        manifest = {
            "batch_id": batch, "schema": schema, "port": 3307, "sha": sha,
            "code_content_sha256": CODE_SHA,
            "authorization_source_id": bootstrap.AUTHORIZATION_SOURCE_ID,
            "source": bootstrap.AUTHORIZATION_SOURCE,
            "authorization_basis": "127.0.0.1:3307 isolated schema",
            "authorization_source_sha256": bootstrap.AUTHORIZATION_SOURCE_SHA256,
            "originals": entries or [{
                "path": "raw/probe.txt", "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }],
        }
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")

    def resolve(self) -> dict[str, str]:
        with patch.object(bootstrap, "CHANGE", self.change):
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
        self.write_index([("T01-w0-old", "wda_old", SHA), (BATCH, SCHEMA, SHA)])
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
        with self.assertRaisesRegex(RuntimeError, "does not bind"):
            self.resolve()

    def test_rejects_sha_mismatch(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "different checkout"):
            bootstrap.current_t01_batch(self.index, self.manifest, "0" * 40)

    def test_accepts_limited_w0_evidence_check_without_claiming_all_ac_passed(self) -> None:
        index = self.index.read_text(encoding="utf-8")
        self.assertIn("W0 evidence checks: PASS", index)
        self.assertNotIn("W0 overall: PASS", index)
        self.assertEqual(self.resolve()["batch_id"], BATCH)

    def test_rejects_wrong_authorization_source_id_before_database_access(self) -> None:
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        manifest["authorization_source_id"] = "wrong-source"
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "does not bind"):
            self.resolve()

    def test_rejects_forged_authorization_digest_before_database_access(self) -> None:
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        manifest["authorization_source_sha256"] = "0" * 64
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "does not bind"):
            self.resolve()

    def test_invalid_old_first_batch_causes_no_database_write_connection(self) -> None:
        self.write_index([("T01-w0-old", "wda_old", SHA), (BATCH, SCHEMA, SHA)])
        import pymysql
        with patch.object(bootstrap, "CHANGE", self.change), \
                patch.object(bootstrap.subprocess, "check_output", return_value=SHA), \
                patch.object(bootstrap.sys, "argv", [str(MODULE_PATH), "--verify"]), \
                patch.object(pymysql, "connect") as connect:
            with self.assertRaisesRegex(RuntimeError, "ambiguous"):
                bootstrap.run()
            connect.assert_not_called()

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


if __name__ == "__main__":
    unittest.main()
