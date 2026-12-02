"""Workspace owned, immutable plugin package artifacts.

The installation table is the durable reference used by PLG-PKG-01's delete
gate and is extended by the subsequent installation lifecycle work.
"""
from __future__ import annotations

import uuid

from sqlalchemy import (BigInteger, Boolean, ForeignKey, Integer, JSON, String,
                        Text, UniqueConstraint)
from sqlalchemy.dialects.mysql import DATETIME, MEDIUMBLOB
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


def _id() -> str:
    return str(uuid.uuid4())


class PluginPackage(Base):
    __tablename__ = "plugin_packages"
    __table_args__ = (UniqueConstraint("workspace_id", "plugin_key",
                                       name="ux_plugin_package_workspace_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    plugin_key: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[object] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow)
    updated_at: Mapped[object] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow,
                                                  onupdate=utcnow)


class PluginPackageVersion(Base):
    __tablename__ = "plugin_package_versions"
    __table_args__ = (UniqueConstraint("package_id", "version",
                                       name="ux_plugin_package_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    package_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("plugin_packages.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest: Mapped[dict] = mapped_column(JSON, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    published_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[object] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow)


class PluginPackageFile(Base):
    __tablename__ = "plugin_package_files"
    __table_args__ = (UniqueConstraint("version_id", "path",
                                       name="ux_plugin_package_file_path"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("plugin_package_versions.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    # Paths are validated as ASCII; an ASCII binary collation keeps the full
    # contract length indexable under MySQL's 3072-byte InnoDB key limit.
    path: Mapped[str] = mapped_column(String(1024, collation="ascii_bin"), nullable=False)
    content: Mapped[bytes] = mapped_column(MEDIUMBLOB, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[object] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow)


class PluginInstallation(Base):
    """Workspace installation bound to an immutable package version."""
    __tablename__ = "plugin_installations"
    __table_args__ = (UniqueConstraint("workspace_id", "package_id",
                                       name="ux_plugin_installation_workspace_package"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    package_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("plugin_packages.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    package_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("plugin_package_versions.id", ondelete="RESTRICT"), nullable=False, index=True,
    )
    installed_by: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    config_values: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Older reference-only installations predate explicit consent and migrate to [].
    granted_scopes: Mapped[list] = mapped_column(JSON, nullable=True, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[object] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow)
    updated_at: Mapped[object] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow,
                                                  onupdate=utcnow)


class PluginInstallationSecret(Base):
    """Write-only encrypted configuration values for one workspace installation."""
    __tablename__ = "plugin_installation_secrets"
    __table_args__ = (UniqueConstraint("installation_id", "key_name",
                                       name="ux_plugin_installation_secret_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    installation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("plugin_installations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    key_name: Mapped[str] = mapped_column(String(64), nullable=False)
    value_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[object] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow)
    updated_at: Mapped[object] = mapped_column(DATETIME(fsp=6), nullable=False, default=utcnow,
                                                  onupdate=utcnow)
