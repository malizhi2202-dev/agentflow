"""Environment filtering shared by the API's local CLI adapters."""
from __future__ import annotations

import os


_DATABASE_ENV_PREFIXES = (
    "DATABASE_", "DB_", "MYSQL_", "MARIADB_", "POSTGRES_", "POSTGRESQL_",
    "PG", "REDIS_", "MONGO", "ELASTICSEARCH_",
)
_DATABASE_ENV_NAMES = frozenset({
    "AGENTFLOW_TEST_DATABASE_URL", "SQLALCHEMY_DATABASE_URI",
})
_DATABASE_ENV_SUFFIXES = (
    "_DATABASE_URL", "_DATABASE_URI", "_DATABASE_DSN", "_DB_URL", "_DB_URI", "_DB_DSN",
)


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
    return {key: value for key, value in env.items()
            if not is_database_credential_env(key)}
