from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest


MODULE_PATH = Path(__file__).with_name("bootstrap_local_auth.py")
SPEC = importlib.util.spec_from_file_location("bootstrap_local_auth", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


class BootstrapLocalAuthTests(unittest.TestCase):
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
