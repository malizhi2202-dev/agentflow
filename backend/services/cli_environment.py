"""Environment filtering shared by the API's local CLI adapters."""
from __future__ import annotations

import os


_DATABASE_ENV_PREFIXES = (
    "DATABASE_", "DB_", "MYSQL_", "MARIADB_", "POSTGRES_", "POSTGRESQL_",
    "PG", "REDIS_", "CONTEXT_REDIS_", "CONTEXT_CACHE_KEY", "CONTEXT_SENTINEL_PASSWORD", "ENCRYPTION_KEY", "MONGO", "ELASTICSEARCH_",
)
_DATABASE_ENV_NAMES = frozenset({
    "AGENTFLOW_TEST_DATABASE_URL", "SQLALCHEMY_DATABASE_URI",
})
_DATABASE_ENV_SUFFIXES = (
    "_DATABASE_URL", "_DATABASE_URI", "_DATABASE_DSN", "_DB_URL", "_DB_URI", "_DB_DSN",
)
APP_TRANSPORT_ENV = frozenset({
    'CODEX_APP_RUNTIME_CLI_PATH', 'CODEX_APP_TOOLS_PIPE_PATH',
    'CODEX_INTERNAL_ORIGINATOR_OVERRIDE', 'CODEX_SESSION_ID',
    'CODEX_THREAD_ID', 'CODEX_TOOL_CALL_ID',
    'CODEX_WINDOWS_REGISTERED_CORE', 'CODEX_WINDOWS_SANDBOX_PACKAGE_FAMILY',
    'CODEX_PERMISSION_PROFILE', 'CODEX_TECTONIC_PATH', 'CODEX_SHELL',
})


def is_database_credential_env(key: str) -> bool:
    normalized = key.upper()
    return (normalized in _DATABASE_ENV_NAMES
            or normalized.startswith(_DATABASE_ENV_PREFIXES)
            or normalized.endswith(_DATABASE_ENV_SUFFIXES))


def build_cli_child_env(source: dict[str, str] | None = None,
                        overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Copy the process environment without passing database credentials to a CLI."""
    env = dict(os.environ if source is None else source)
    if overrides:
        blocked = [key for key in overrides if is_database_credential_env(key)]
        if blocked:
            raise ValueError("数据库凭据不允许传递给 CLI")
        env.update(overrides)
    # Rust CLIs do not read WinINET settings used by Windows HTTP clients.
    # Respect explicit process configuration, including an explicitly empty proxy.
    if os.name == 'nt' and not any(key.upper() in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY') for key in env):
        import urllib.request
        try:
            proxies = urllib.request.getproxies_registry()
        except (OSError, AttributeError):
            proxies = {}
        for protocol in ('http','https'):
            if proxies.get(protocol):
                env[protocol.upper() + '_PROXY'] = proxies[protocol]
    return {key: value for key, value in env.items()
            if not is_database_credential_env(key) and key.upper() not in APP_TRANSPORT_ENV}
