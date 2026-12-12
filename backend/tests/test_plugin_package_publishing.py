"""Workspace plugin package publishing keeps approved artifacts immutable."""
import io
import json
import os
import tempfile
import unittest
import zipfile
import hashlib
from unittest.mock import patch
from sqlalchemy import inspect, text

from tests._auth_harness import AuthHarness
from tests._mysql_harness import disposable_mysql_database


def _bundle(version="1.0.0", *, manifest_override=None, extra_entries=None):
    manifest = manifest_override or {
        "manifest_version": 1,
        "key": "com.example.panel",
        "name": "Example panel",
        "version": version,
        "author": {"name": "Example"},
        "scopes": ["issues:read"],
        "contributes": {
            "surfaces": [{
                "key": "panel", "type": "issue_panel", "name": "Panel",
                "entry": "ui/main.js",
            }],
        },
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("agentflow.plugin.json", json.dumps(manifest))
        archive.writestr("ui/main.js", "console.log('published');")
        archive.writestr("README.md", "not part of the published artifact")
        for name, content in (extra_entries or {}).items():
            archive.writestr(name, content)
    return out.getvalue()


class PluginPackagePublishingTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        from models.workspace import Workspace, WorkspaceMember
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.workspace = self.alice.post("/api/workspaces", json={
            "name": "Plugin package workspace",
        }).json()["workspace"]["id"]
        self.db.add(WorkspaceMember(workspace_id=self.workspace, user_id="bob", role="member"))
        self.db.commit()

    def _upload(self, client=None, workspace=None, content=None):
        client = client or self.alice
        workspace = self.workspace if workspace is None else workspace
        return client.post(
            f"/api/workspaces/{workspace}/plugins/packages",
            files={"bundle": ("plugin.zip", content or _bundle(), "application/zip")},
        )

    def test_owner_can_publish_list_and_cannot_overwrite_published_version(self):
        published = self._upload()
        self.assertEqual(201, published.status_code, published.text)
        row = published.json()
        self.assertEqual("com.example.panel", row["plugin_key"])
        self.assertEqual("1.0.0", row["versions"][0]["version"])
        self.assertEqual(64, len(row["versions"][0]["digest"]))
        self.assertEqual(["panel"], [item["key"] for item in
                         row["versions"][0]["manifest"]["contributes"]["surfaces"]])
        from models.plugin_package import PluginPackageFile
        stored = self.db.query(PluginPackageFile).all()
        self.assertEqual(["ui/main.js"], [item.path for item in stored])
        digest = hashlib.sha256(json.dumps(
            row["versions"][0]["manifest"], ensure_ascii=False,
            separators=(",", ":"), sort_keys=True,
        ).encode("utf-8"))
        for item in stored:
            digest.update(f"\n{item.path}\n{len(item.content)}\n".encode("utf-8"))
            digest.update(item.content)
            self.assertEqual(hashlib.sha256(item.content).hexdigest(), item.sha256)
        self.assertEqual(digest.hexdigest(), row["versions"][0]["digest"])

        listed = self.bob.get(f"/api/workspaces/{self.workspace}/plugins/packages")
        self.assertEqual(200, listed.status_code, listed.text)
        self.assertEqual(row["versions"][0]["digest"], listed.json()["packages"][0]["versions"][0]["digest"])

        changed_bytes_same_version = self._upload(content=_bundle().replace(b"published", b"changed"))
        self.assertEqual(409, changed_bytes_same_version.status_code, changed_bytes_same_version.text)
        next_version = self._upload(content=_bundle("1.0.1"))
        self.assertEqual(201, next_version.status_code, next_version.text)
        self.assertEqual(2, len(next_version.json()["versions"]))

    def test_publish_rejects_member_invalid_zip_and_cross_workspace_access(self):
        self.assertEqual(403, self._upload(self.bob).status_code)
        self.assertEqual(400, self._upload(content=b"not a zip archive").status_code)
        malformed_manifest = self._upload(content=_bundle(manifest_override={
            "manifest_version": 1, "key": "com.example.panel", "name": "bad",
            "version": "1.0.0", "author": {"name": "Example"},
            "scopes": ["everything:admin"],
            "contributes": {"surfaces": [{
                "key": "panel", "type": "issue_panel", "name": "Panel",
                "entry": "ui/main.js",
            }]},
        }))
        self.assertEqual(400, malformed_manifest.status_code, malformed_manifest.text)
        invalid_config = self._upload(content=_bundle(manifest_override={
            "manifest_version": 1, "key": "com.example.panel", "name": "bad",
            "version": "1.0.0", "author": {"name": "Example"}, "scopes": [],
            "config": {"choice": {"type": "enum", "label": "Choice", "options": [{}]}},
            "contributes": {"surfaces": [{
                "key": "panel", "type": "issue_panel", "name": "Panel",
                "entry": "ui/main.js",
            }]},
        }))
        self.assertEqual(400, invalid_config.status_code, invalid_config.text)
        traversal = self._upload(content=_bundle(extra_entries={"../escaped.txt": "no"}))
        self.assertEqual(400, traversal.status_code, traversal.text)
        self.assertEqual([], self.alice.get(
            f"/api/workspaces/{self.workspace}/plugins/packages"
        ).json()["packages"])

        other = self.client("bob").post("/api/workspaces", json={
            "name": "Other workspace",
        }).json()["workspace"]["id"]
        self.assertEqual(404, self.bob.get(
            f"/api/workspaces/{self.workspace}/plugins/packages",
            headers={"X-Workspace-ID": str(other)},
        ).status_code)

    def test_workspace_admin_can_publish_and_nonmember_cannot_write_or_delete(self):
        from models.workspace import WorkspaceMember

        member = self.db.query(WorkspaceMember).filter_by(
            workspace_id=self.workspace, user_id="bob",
        ).one()
        member.role = "admin"
        self.db.commit()
        admin_publish = self._upload(client=self.bob)
        self.assertEqual(201, admin_publish.status_code, admin_publish.text)

        foreign_workspace = self.bob.post("/api/workspaces", json={
            "name": "Foreign plugin package workspace",
        }).json()["workspace"]["id"]
        foreign_package = self._upload(client=self.bob, workspace=foreign_workspace)
        self.assertEqual(201, foreign_package.status_code, foreign_package.text)
        foreign_package_id = foreign_package.json()["id"]

        rejected_publish = self._upload(client=self.alice, workspace=foreign_workspace)
        self.assertEqual(404, rejected_publish.status_code, rejected_publish.text)
        rejected_delete = self.alice.delete(
            f"/api/workspaces/{foreign_workspace}/plugins/packages/{foreign_package_id}"
        )
        self.assertEqual(404, rejected_delete.status_code, rejected_delete.text)

    def test_delete_is_blocked_while_any_installation_references_a_published_version(self):
        from models.plugin_package import PluginInstallation

        published = self._upload()
        self.assertEqual(201, published.status_code, published.text)
        package = published.json()
        version_id = package["versions"][0]["id"]
        installation = PluginInstallation(
            id="test-installation", workspace_id=self.workspace,
            package_id=package["id"], package_version_id=version_id,
            installed_by="alice", manifest_snapshot=package["versions"][0]["manifest"],
            config_values={}, enabled=True,
        )
        self.db.add(installation)
        self.db.commit()

        blocked = self.alice.delete(
            f"/api/workspaces/{self.workspace}/plugins/packages/{package['id']}"
        )
        self.assertEqual(409, blocked.status_code, blocked.text)
        self.assertEqual(1, len(self.alice.get(
            f"/api/workspaces/{self.workspace}/plugins/packages"
        ).json()["packages"]))

        self.db.delete(installation)
        self.db.commit()
        deleted = self.alice.delete(
            f"/api/workspaces/{self.workspace}/plugins/packages/{package['id']}"
        )
        self.assertEqual(204, deleted.status_code, deleted.text)

    def test_local_publish_is_contained_and_creates_immutable_dev_versions(self):
        with tempfile.TemporaryDirectory() as local_root:
            plugin_dir = os.path.join(local_root, "example")
            os.makedirs(os.path.join(plugin_dir, "ui"))
            with open(os.path.join(plugin_dir, "multica.plugin.json"), "w", encoding="utf-8") as handle:
                handle.write(_bundle_manifest_text())
            with open(os.path.join(plugin_dir, "ui", "main.js"), "w", encoding="utf-8") as handle:
                handle.write("console.log('local');")
            with patch.dict(os.environ, {"AGENTFLOW_PLUGIN_DIR": local_root}):
                path = f"/api/workspaces/{self.workspace}/plugins/packages/local"
                first = self.alice.post(path, json={"name": "example"})
                second = self.alice.post(path, json={"name": "example"})
            self.assertEqual(201, first.status_code, first.text)
            self.assertEqual(201, second.status_code, second.text)
            self.assertEqual("1.0.0", first.json()["versions"][0]["version"])
            self.assertEqual("1.0.0+dev.1", second.json()["versions"][0]["version"])

            with patch.dict(os.environ, {"AGENTFLOW_PLUGIN_DIR": local_root}):
                escaped = self.alice.post(path, json={"name": "../outside"})
            self.assertEqual(400, escaped.status_code, escaped.text)

    def test_mysql_migration_is_repeatable_and_creates_install_delete_reference(self):
        import migrations
        with disposable_mysql_database() as engine:
            with engine.begin() as connection:
                connection.execute(text(
                    "CREATE TABLE workspaces (id INT NOT NULL PRIMARY KEY) ENGINE=InnoDB"
                ))
            raw = engine.raw_connection()
            try:
                migrations.m191_workspace_plugin_packages(raw, "mysql")
                migrations.m191_workspace_plugin_packages(raw, "mysql")
                tables = set(inspect(engine).get_table_names())
                self.assertTrue({"plugin_packages", "plugin_package_versions",
                                 "plugin_package_files", "plugin_installations"} <= tables)
                migrations.DOWN["191_workspace_plugin_packages"](raw, "mysql")
                tables = set(inspect(engine).get_table_names())
                self.assertFalse({"plugin_packages", "plugin_package_versions",
                                  "plugin_package_files", "plugin_installations"} & tables)
            finally:
                raw.close()


def _bundle_manifest_text():
    import json
    return json.dumps({
        "manifest_version": 1, "key": "com.example.panel", "name": "Example panel",
        "version": "1.0.0", "author": {"name": "Example"},
        "scopes": ["issues:read"],
        "contributes": {"surfaces": [{
            "key": "panel", "type": "issue_panel", "name": "Panel", "entry": "ui/main.js",
        }]},
    })


if __name__ == "__main__":
    unittest.main()
