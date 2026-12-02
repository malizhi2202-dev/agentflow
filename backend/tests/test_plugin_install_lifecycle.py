"""Workspace plugin install consent, configuration and lifecycle contracts."""
import importlib
import os
import unittest
from unittest.mock import patch

from sqlalchemy import text

from tests._auth_harness import AuthHarness
from tests.test_plugin_package_publishing import _bundle


def _manifest(version, *, scopes=None, config=None):
    return {
        "manifest_version": 1,
        "key": "com.example.lifecycle",
        "name": "Lifecycle plugin",
        "version": version,
        "author": {"name": "Example"},
        "scopes": scopes if scopes is not None else ["issues:read"],
        "config": config or {},
        "contributes": {"surfaces": [{
            "key": "panel", "type": "issue_panel", "name": "Panel",
            "entry": "ui/main.js",
        }]},
    }


class PluginInstallationLifecycleTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        from models.workspace import WorkspaceMember
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.workspace = self.alice.post("/api/workspaces", json={
            "name": "Plugin installation workspace",
        }).json()["workspace"]["id"]
        self.db.add(WorkspaceMember(
            workspace_id=self.workspace, user_id="bob", role="member",
        ))
        self.db.commit()
        self.base = f"/api/workspaces/{self.workspace}/plugins"

    def _publish(self, version="1.0.0", *, scopes=None, config=None):
        manifest = _manifest(version, scopes=scopes, config=config)
        response = self.alice.post(
            f"{self.base}/packages",
            files={"bundle": ("plugin.zip", _bundle(version, manifest_override=manifest), "application/zip")},
        )
        self.assertEqual(201, response.status_code, response.text)
        package = response.json()
        version_row = next(row for row in package["versions"] if row["version"] == version)
        return package, version_row

    def _install(self, package, version, *, client=None, scopes=None, values=None, secrets=None):
        return (client or self.alice).post(
            f"{self.base}/packages/{package['id']}/install",
            json={
                "version_id": version["id"],
                "approved_scopes": scopes if scopes is not None else version["manifest"]["scopes"],
                "config_values": values or {},
                "secrets": secrets or {},
            },
        )

    def test_member_preview_is_read_only_and_members_cannot_install(self):
        package, version = self._publish()
        preview = self.bob.post(
            f"{self.base}/packages/{package['id']}/preview",
            json={"version_id": version["id"]},
        )
        self.assertEqual(200, preview.status_code, preview.text)
        self.assertEqual(version["id"], preview.json()["version_id"])
        self.assertEqual(version["digest"], preview.json()["digest"])
        self.assertEqual(["issues:read"], preview.json()["requested_scopes"])
        self.assertEqual(0, self.db.execute(text("SELECT COUNT(*) FROM plugin_installations")).scalar())
        self.assertEqual(0, self.db.execute(text("SELECT COUNT(*) FROM plugin_installation_secrets")).scalar())
        self.assertEqual(403, self._install(package, version, client=self.bob).status_code)

    def test_install_requires_exact_scope_consent_and_binds_selected_version(self):
        package, v1 = self._publish(scopes=["issues:read", "tasks:read"])
        missing_scope = self._install(package, v1, scopes=["issues:read"])
        self.assertEqual(400, missing_scope.status_code, missing_scope.text)
        self.assertEqual(0, self.db.execute(text("SELECT COUNT(*) FROM plugin_installations")).scalar())
        malformed_config = self.alice.post(
            f"{self.base}/packages/{package['id']}/install",
            json={"version_id": v1["id"], "approved_scopes": ["issues:read", "tasks:read"],
                  "config_values": [], "secrets": {}},
        )
        self.assertEqual(400, malformed_config.status_code, malformed_config.text)
        self.assertEqual(0, self.db.execute(text("SELECT COUNT(*) FROM plugin_installations")).scalar())

        installed = self._install(package, v1)
        self.assertEqual(201, installed.status_code, installed.text)
        row = installed.json()
        self.assertEqual(v1["id"], row["package_version_id"])
        self.assertEqual(["issues:read", "tasks:read"], row["granted_scopes"])
        self.assertEqual(v1["digest"], row["digest"])
        self.assertTrue(row["enabled"])

        service = importlib.import_module("services.plugin_installations")
        self.assertEqual(v1["id"], service.resolve_enabled_installation(
            self.db, self.workspace, row["id"],
        ).package_version_id)
        from models.plugin_package import PluginInstallation
        legacy = self.db.query(PluginInstallation).filter_by(id=row["id"]).one()
        legacy.granted_scopes = []
        self.db.commit()
        self.db.expire_all()
        with self.assertRaises(service.PackageError):
            service.resolve_enabled_installation(self.db, self.workspace, row["id"])

        # Workspace admins have the same lifecycle write capability as owners.
        from models.workspace import WorkspaceMember
        membership = self.db.query(WorkspaceMember).filter_by(
            workspace_id=self.workspace, user_id="bob",
        ).one()
        membership.role = "admin"
        self.db.commit()
        v2_package, v2 = self._publish("1.0.1", scopes=["issues:read"])
        upgraded = self.bob.post(
            f"{self.base}/installations/{row['id']}/upgrade",
            json={"version_id": v2["id"], "approved_scopes": ["issues:read"]},
        )
        self.assertEqual(200, upgraded.status_code, upgraded.text)
        self.assertEqual(v2["id"], upgraded.json()["package_version_id"])
        self.assertEqual(v2_package["id"], upgraded.json()["package_id"])

    def test_config_secrets_are_encrypted_write_only_and_required_fields_gate_enable(self):
        config = {
            "endpoint": {"type": "string", "label": "Endpoint", "required": True},
            "mode": {"type": "enum", "label": "Mode", "options": ["safe", "fast"]},
            "api_key": {"type": "secret", "label": "API key", "required": True},
        }
        package, version = self._publish(config=config)
        installed = self._install(package, version)
        self.assertEqual(201, installed.status_code, installed.text)
        row = installed.json()
        self.assertFalse(row["enabled"])
        path = f"{self.base}/installations/{row['id']}"
        self.assertEqual(409, self.alice.post(f"{path}/enable").status_code)

        with patch.dict(os.environ, {"ENCRYPTION_KEY": "plugin-install-test-key-32-bytes!!"}):
            configured = self.alice.put(f"{path}/config", json={
                "values": {"endpoint": "https://example.test", "mode": "safe"},
                "secrets": {"api_key": "top-secret-value"},
                "clear_secrets": [],
            })
            self.assertEqual(200, configured.status_code, configured.text)
            body = configured.json()
            self.assertNotIn("top-secret-value", configured.text)
            self.assertEqual(["api_key"], body["configured_secret_keys"])
            self.assertEqual("https://example.test", body["config_values"]["endpoint"])
            encrypted = self.db.execute(text(
                "SELECT value_encrypted FROM plugin_installation_secrets WHERE installation_id=:id"
            ), {"id": row["id"]}).scalar_one()
            self.assertNotEqual("top-secret-value", encrypted)
            from services.encryption_service import decrypt
            self.assertEqual("top-secret-value", decrypt(encrypted))

            enabled = self.alice.post(f"{path}/enable")
            self.assertEqual(200, enabled.status_code, enabled.text)
            self.assertTrue(enabled.json()["enabled"])
            configured_clear = self.alice.put(f"{path}/config", json={
                "values": {}, "secrets": {}, "clear_secrets": ["api_key"],
            })
            self.assertEqual(200, configured_clear.status_code, configured_clear.text)
            self.assertFalse(configured_clear.json()["enabled"])
            self.assertEqual([], configured_clear.json()["configured_secret_keys"])
            self.assertEqual(0, self.db.execute(text(
                "SELECT COUNT(*) FROM plugin_installation_secrets WHERE installation_id=:id"
            ), {"id": row["id"]}).scalar())

    def test_upgrade_prunes_removed_config_and_uninstall_removes_only_installation(self):
        old_config = {
            "endpoint": {"type": "string", "label": "Endpoint", "required": True},
            "api_key": {"type": "secret", "label": "API key", "required": True},
        }
        package, v1 = self._publish(config=old_config)
        with patch.dict(os.environ, {"ENCRYPTION_KEY": "plugin-install-test-key-32-bytes!!"}):
            installed = self._install(package, v1, values={"endpoint": "https://old.test"},
                                       secrets={"api_key": "old-secret"})
            self.assertEqual(201, installed.status_code, installed.text)
            row = installed.json()
            service = importlib.import_module("services.plugin_installations")
            resolved = service.resolve_enabled_installation(self.db, self.workspace, row["id"])
            self.assertEqual(v1["id"], resolved.package_version_id)
            new_config = {"region": {"type": "enum", "label": "Region", "required": True,
                                      "options": ["us", "eu"]}}
            _same_package, v2 = self._publish("1.0.1", scopes=["tasks:read"], config=new_config)
            wrong_consent = self.alice.post(
                f"{self.base}/installations/{row['id']}/upgrade",
                json={"version_id": v2["id"], "approved_scopes": ["issues:read"]},
            )
            self.assertEqual(400, wrong_consent.status_code, wrong_consent.text)
            upgraded = self.alice.post(
                f"{self.base}/installations/{row['id']}/upgrade",
                json={"version_id": v2["id"], "approved_scopes": ["tasks:read"]},
            )
            self.assertEqual(200, upgraded.status_code, upgraded.text)
            self.assertEqual({}, upgraded.json()["config_values"])
            self.assertEqual([], upgraded.json()["configured_secret_keys"])
            self.assertFalse(upgraded.json()["enabled"])
            self.assertEqual(0, self.db.execute(text(
                "SELECT COUNT(*) FROM plugin_installation_secrets WHERE installation_id=:id"
            ), {"id": row["id"]}).scalar())

            self.db.expire_all()
            with self.assertRaises(service.PackageError):
                service.resolve_enabled_installation(self.db, self.workspace, row["id"])
            disabled = self.alice.post(f"{self.base}/installations/{row['id']}/disable")
            self.assertEqual(200, disabled.status_code, disabled.text)
            with self.assertRaises(service.PackageError):
                service.resolve_enabled_installation(self.db, self.workspace, row["id"])

            removed = self.alice.delete(f"{self.base}/installations/{row['id']}")
            self.assertEqual(204, removed.status_code, removed.text)
            with self.assertRaises(service.PackageError):
                service.resolve_enabled_installation(self.db, self.workspace, row["id"])
            self.assertEqual(0, self.db.execute(text(
                "SELECT COUNT(*) FROM plugin_installations WHERE id=:id"
            ), {"id": row["id"]}).scalar())
            self.assertEqual(1, self.alice.get(f"{self.base}/packages").json()["packages"].__len__())

    def test_member_can_read_installation_without_secret_values_and_foreign_workspace_is_hidden(self):
        package, version = self._publish()
        installed = self._install(package, version)
        self.assertEqual(201, installed.status_code, installed.text)
        listed = self.bob.get(f"{self.base}/installations")
        self.assertEqual(200, listed.status_code, listed.text)
        self.assertEqual(version["id"], listed.json()["installations"][0]["package_version_id"])
        self.assertNotIn("secret_values", listed.json()["installations"][0])
        changed = self.bob.post(f"{self.base}/installations/{installed.json()['id']}/disable")
        self.assertEqual(403, changed.status_code, changed.text)

        other_workspace = self.bob.post("/api/workspaces", json={
            "name": "Other plugin workspace",
        }).json()["workspace"]["id"]
        foreign = self.bob.get(f"/api/workspaces/{other_workspace}/plugins/installations")
        self.assertEqual(200, foreign.status_code, foreign.text)
        self.assertEqual([], foreign.json()["installations"])


if __name__ == "__main__":
    unittest.main()
