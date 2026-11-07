from __future__ import annotations

import importlib.util
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
