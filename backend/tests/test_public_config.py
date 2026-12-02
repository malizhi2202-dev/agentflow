"""Public, client-safe deployment config and workspace creation gate."""
import unittest
from unittest.mock import patch

from models.workspace import Workspace
from tests._auth_harness import AuthHarness


class PublicConfigTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def test_anonymous_config_exposes_only_supported_public_flags(self):
        client = self._anonymous_client()
        with patch("config.DEPLOY_MODE", "lan"), \
             patch("config.DISABLE_WORKSPACE_CREATION", True, create=True):
            response = client.get("/api/config")

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body, {
            "allow_signup": False,
            "workspace_creation_disabled": True,
            "cdn_domain": "",
            "posthog_key": "",
            "posthog_host": "",
            "analytics_environment": "",
            "local_worktree_supported": True,
            "feature_flags": {
                "password_login": True,
                "anonymous_user_directory": False,
                "workspace_creation": False,
            },
        })
        serialized = response.text.lower()
        for secret_key in ("password_hash", "api_key", "client_secret", "daemon_token", "trusted_proxy_ips"):
            self.assertNotIn(secret_key, serialized)

    def test_workspace_creation_flag_matches_api_gate(self):
        client = self.client("alice")
        with patch("config.DISABLE_WORKSPACE_CREATION", True, create=True):
            response = client.post("/api/workspaces", json={"name": "Blocked workspace"})
        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(self.db.query(Workspace).filter_by(name="Blocked workspace").count(), 0)

    def test_product_analytics_is_off_by_default_and_only_uses_public_configuration(self):
        from routes.public_config_api import public_config

        with patch("config.POSTHOG_API_KEY", "", create=True), \
             patch("config.POSTHOG_HOST", "https://analytics.example.test", create=True), \
             patch("config.ANALYTICS_ENVIRONMENT", "production", create=True), \
             patch("config.ANALYTICS_DISABLED", False, create=True):
            self.assertEqual(public_config()["posthog_key"], "")

        with patch("config.POSTHOG_API_KEY", "public-project-key", create=True), \
             patch("config.POSTHOG_HOST", "https://analytics.example.test", create=True), \
             patch("config.ANALYTICS_ENVIRONMENT", "production", create=True), \
             patch("config.ANALYTICS_DISABLED", False, create=True):
            enabled = public_config()
        self.assertEqual(enabled["posthog_key"], "public-project-key")
        self.assertEqual(enabled["posthog_host"], "https://analytics.example.test")
        self.assertEqual(enabled["analytics_environment"], "production")

        with patch("config.POSTHOG_API_KEY", "public-project-key", create=True), \
             patch("config.POSTHOG_HOST", "https://analytics.example.test", create=True), \
             patch("config.ANALYTICS_ENVIRONMENT", "production", create=True), \
             patch("config.ANALYTICS_DISABLED", True, create=True):
            self.assertEqual(public_config()["posthog_key"], "")

    def _anonymous_client(self):
        from fastapi.testclient import TestClient
        from main import app
        return TestClient(app, client=("127.0.0.1", 50000))


if __name__ == "__main__":
    unittest.main()
