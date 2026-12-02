"""Workspace-scoped installation, consent and configuration for plugin packages."""
from __future__ import annotations

import math
import uuid
from copy import deepcopy

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.plugin_package import (
    PluginInstallation, PluginInstallationSecret, PluginPackage,
    PluginPackageVersion,
)
from models.workspace import WorkspaceMember
from services.plugin_package_publishing import PackageError
from services.workspaces import lock_workspace_for_admission
from time_utils import utcnow


_MAX_CONFIG_VALUE_LENGTH = 16384


def _uuid(raw: object, field: str) -> str:
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError, AttributeError):
        raise PackageError(404, f"{field} not found") from None


def _manager(db: Session, workspace_id: int, user_id: str) -> None:
    lock_workspace_for_admission(db, workspace_id)
    membership = db.query(WorkspaceMember).filter_by(
        workspace_id=workspace_id, user_id=user_id,
    ).with_for_update().first()
    if membership is None:
        raise PackageError(404, "workspace not found")
    if membership.role not in {"owner", "admin"}:
        raise PackageError(403, "only workspace owners or admins can manage plugin installations")


def _package(db: Session, workspace_id: int, package_id: str, *, lock: bool = False) -> PluginPackage:
    query = db.query(PluginPackage).filter_by(workspace_id=workspace_id, id=package_id)
    if lock:
        query = query.with_for_update()
    row = query.first()
    if row is None:
        raise PackageError(404, "plugin package not found")
    return row


def _version(db: Session, workspace_id: int, package_id: str, version_id: str) -> PluginPackageVersion:
    row = db.query(PluginPackageVersion).filter_by(
        workspace_id=workspace_id, package_id=package_id, id=version_id,
    ).first()
    if row is None:
        raise PackageError(404, "published plugin version not found")
    return row


def _installation(db: Session, workspace_id: int, installation_id: str,
                  *, lock: bool = False) -> PluginInstallation:
    query = db.query(PluginInstallation).filter_by(
        workspace_id=workspace_id, id=installation_id,
    )
    if lock:
        query = query.with_for_update()
    row = query.first()
    if row is None:
        raise PackageError(404, "plugin installation not found")
    return row


def _secret_keys(db: Session, installation_id: str) -> set[str]:
    return {row[0] for row in db.query(PluginInstallationSecret.key_name).filter_by(
        installation_id=installation_id,
    ).all()}


def _view(db: Session, row: PluginInstallation) -> dict:
    package = db.query(PluginPackage).filter_by(id=row.package_id).first()
    version = db.query(PluginPackageVersion).filter_by(id=row.package_version_id).first()
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "package_id": row.package_id,
        "plugin_key": package.plugin_key if package else "",
        "name": package.name if package else "",
        "package_version_id": row.package_version_id,
        "version": version.version if version else "",
        "digest": version.digest if version else "",
        "manifest": deepcopy(row.manifest_snapshot or {}),
        "config_values": deepcopy(row.config_values or {}),
        "granted_scopes": list(row.granted_scopes or []),
        "configured_secret_keys": sorted(_secret_keys(db, row.id)),
        "enabled": bool(row.enabled),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def list_installations(db: Session, workspace_id: int) -> list[dict]:
    rows = db.query(PluginInstallation).filter_by(workspace_id=workspace_id).order_by(
        PluginInstallation.created_at.desc(), PluginInstallation.id.desc(),
    ).all()
    return [_view(db, row) for row in rows]


def preview(db: Session, workspace_id: int, package_id: object, version_id: object) -> dict:
    package_key = _uuid(package_id, "plugin package")
    version_key = _uuid(version_id, "plugin version")
    package = _package(db, workspace_id, package_key)
    version = _version(db, workspace_id, package.id, version_key)
    installed = db.query(PluginInstallation).filter_by(
        workspace_id=workspace_id, package_id=package.id,
    ).first()
    return {
        "package_id": package.id,
        "plugin_key": package.plugin_key,
        "name": package.name,
        "version_id": version.id,
        "version": version.version,
        "digest": version.digest,
        "manifest": deepcopy(version.manifest),
        "requested_scopes": list((version.manifest or {}).get("scopes") or []),
        "installation": _view(db, installed) if installed else None,
    }


def _validate_scope_consent(manifest: dict, approved_scopes: object) -> list[str]:
    requested = manifest.get("scopes") or []
    if (not isinstance(approved_scopes, list)
            or any(not isinstance(scope, str) for scope in approved_scopes)
            or len(approved_scopes) != len(set(approved_scopes))
            or set(approved_scopes) != set(requested)):
        raise PackageError(400, "approved_scopes must exactly match the scopes shown in the version preview")
    return list(requested)


def _field_types(manifest: dict) -> dict:
    config = manifest.get("config") or {}
    if not isinstance(config, dict):
        raise PackageError(409, "published plugin configuration is invalid")
    return config


def _valid_value(field: dict, value: object) -> bool:
    kind = field.get("type")
    if kind == "string":
        return isinstance(value, str) and len(value) <= _MAX_CONFIG_VALUE_LENGTH
    if kind == "number":
        return (not isinstance(value, bool) and isinstance(value, (int, float))
                and math.isfinite(float(value)))
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "enum":
        return isinstance(value, str) and value in (field.get("options") or [])
    return False


def _validate_config_patch(manifest: dict, values: object, secrets: object,
                           clear_secrets: object) -> tuple[dict, dict, list[str]]:
    if not isinstance(values, dict) or not isinstance(secrets, dict):
        raise PackageError(400, "values and secrets must be objects")
    if not isinstance(clear_secrets, list) or any(not isinstance(key, str) for key in clear_secrets):
        raise PackageError(400, "clear_secrets must be a list of secret field names")
    if len(clear_secrets) != len(set(clear_secrets)):
        raise PackageError(400, "clear_secrets contains duplicate fields")
    fields = _field_types(manifest)
    keys = set(values) | set(secrets) | set(clear_secrets)
    unknown = keys - set(fields)
    if unknown:
        raise PackageError(400, f"unknown plugin configuration fields: {', '.join(sorted(unknown))}")
    if set(secrets) & set(clear_secrets):
        raise PackageError(400, "a secret field cannot be set and cleared in the same request")
    clean_values = {}
    clean_secrets = {}
    for key, value in values.items():
        field = fields[key]
        if field.get("type") == "secret" or not _valid_value(field, value):
            raise PackageError(400, f"invalid value for plugin configuration field {key}")
        clean_values[key] = value
    for key, value in secrets.items():
        if (fields[key].get("type") != "secret" or not isinstance(value, str)
                or not value.strip() or len(value) > _MAX_CONFIG_VALUE_LENGTH):
            raise PackageError(400, f"invalid secret for plugin configuration field {key}")
        clean_secrets[key] = value
    for key in clear_secrets:
        if fields[key].get("type") != "secret":
            raise PackageError(400, f"configuration field {key} is not secret")
    return clean_values, clean_secrets, list(clear_secrets)


def _missing_required(manifest: dict, values: dict, secrets: set[str]) -> list[str]:
    missing = []
    for key, field in _field_types(manifest).items():
        if not field.get("required"):
            continue
        if field.get("type") == "secret":
            if key not in secrets:
                missing.append(key)
        elif key not in values or values[key] == "":
            missing.append(key)
    return missing


def _encrypt_secret(value: str) -> str:
    try:
        from services.encryption_service import encrypt
        return encrypt(value)
    except RuntimeError as exc:
        raise PackageError(503, "plugin secret storage is unavailable") from exc


def _store_secrets(db: Session, installation_id: str, secrets: dict) -> None:
    for key, value in secrets.items():
        row = db.query(PluginInstallationSecret).filter_by(
            installation_id=installation_id, key_name=key,
        ).with_for_update().first()
        encrypted = _encrypt_secret(value)
        if row is None:
            row = PluginInstallationSecret(
                id=str(uuid.uuid4()), installation_id=installation_id, key_name=key,
                value_encrypted=encrypted,
            )
            db.add(row)
        else:
            row.value_encrypted = encrypted
            row.updated_at = utcnow()


def install(db: Session, workspace_id: int, user_id: str, package_id: object,
            version_id: object, approved_scopes: object, *, config_values: object = None,
            secrets: object = None) -> dict:
    package_key = _uuid(package_id, "plugin package")
    version_key = _uuid(version_id, "plugin version")
    try:
        _manager(db, workspace_id, user_id)
        package = _package(db, workspace_id, package_key, lock=True)
        version = _version(db, workspace_id, package.id, version_key)
        manifest = deepcopy(version.manifest or {})
        granted = _validate_scope_consent(manifest, approved_scopes)
        values, new_secrets, _clear = _validate_config_patch(
            manifest,
            {} if config_values is None else config_values,
            {} if secrets is None else secrets,
            [],
        )
        existing = db.query(PluginInstallation).filter_by(
            workspace_id=workspace_id, package_id=package.id,
        ).with_for_update().first()
        if existing is not None:
            raise PackageError(409, "plugin is already installed; use upgrade to change its version")
        missing = _missing_required(manifest, values, set(new_secrets))
        row = PluginInstallation(
            id=str(uuid.uuid4()), workspace_id=workspace_id, package_id=package.id,
            package_version_id=version.id, installed_by=user_id,
            manifest_snapshot=manifest, config_values=values, granted_scopes=granted,
            enabled=not missing,
        )
        db.add(row)
        db.flush()
        _store_secrets(db, row.id, new_secrets)
        db.commit()
        db.refresh(row)
        return _view(db, row)
    except PackageError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise PackageError(409, "plugin installation conflicts with existing workspace data") from exc
    except Exception:
        db.rollback()
        raise


def upgrade(db: Session, workspace_id: int, user_id: str, installation_id: object,
            version_id: object, approved_scopes: object) -> dict:
    installation_key = _uuid(installation_id, "plugin installation")
    version_key = _uuid(version_id, "plugin version")
    try:
        _manager(db, workspace_id, user_id)
        row = _installation(db, workspace_id, installation_key, lock=True)
        package = _package(db, workspace_id, row.package_id, lock=True)
        version = _version(db, workspace_id, package.id, version_key)
        manifest = deepcopy(version.manifest or {})
        granted = _validate_scope_consent(manifest, approved_scopes)
        fields = _field_types(manifest)
        new_values = {}
        for key, value in (row.config_values or {}).items():
            field = fields.get(key)
            if field and field.get("type") != "secret" and _valid_value(field, value):
                new_values[key] = value
        secret_rows = db.query(PluginInstallationSecret).filter_by(
            installation_id=row.id,
        ).with_for_update().all()
        for secret in secret_rows:
            if not fields.get(secret.key_name, {}).get("type") == "secret":
                db.delete(secret)
        retained_secrets = {secret.key_name for secret in secret_rows
                            if fields.get(secret.key_name, {}).get("type") == "secret"}
        was_enabled = bool(row.enabled)
        row.package_version_id = version.id
        row.manifest_snapshot = manifest
        row.config_values = new_values
        row.granted_scopes = granted
        row.enabled = was_enabled and not _missing_required(manifest, new_values, retained_secrets)
        row.updated_at = utcnow()
        db.commit()
        db.refresh(row)
        return _view(db, row)
    except PackageError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def update_config(db: Session, workspace_id: int, user_id: str, installation_id: object,
                  *, values: object, secrets: object, clear_secrets: object) -> dict:
    installation_key = _uuid(installation_id, "plugin installation")
    try:
        _manager(db, workspace_id, user_id)
        row = _installation(db, workspace_id, installation_key, lock=True)
        clean_values, clean_secrets, clear_keys = _validate_config_patch(
            row.manifest_snapshot or {}, values, secrets, clear_secrets,
        )
        current_values = dict(row.config_values or {})
        current_values.update(clean_values)
        row.config_values = current_values
        for key in clear_keys:
            db.query(PluginInstallationSecret).filter_by(
                installation_id=row.id, key_name=key,
            ).delete(synchronize_session=False)
        _store_secrets(db, row.id, clean_secrets)
        db.flush()
        secret_keys = _secret_keys(db, row.id)
        if row.enabled and _missing_required(row.manifest_snapshot or {}, current_values, secret_keys):
            row.enabled = False
        row.updated_at = utcnow()
        db.commit()
        db.refresh(row)
        return _view(db, row)
    except PackageError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def set_enabled(db: Session, workspace_id: int, user_id: str,
                installation_id: object, enabled: bool) -> dict:
    installation_key = _uuid(installation_id, "plugin installation")
    try:
        _manager(db, workspace_id, user_id)
        row = _installation(db, workspace_id, installation_key, lock=True)
        if enabled:
            missing = _missing_required(
                row.manifest_snapshot or {}, row.config_values or {}, _secret_keys(db, row.id),
            )
            if missing:
                raise PackageError(409, f"required plugin configuration is missing: {', '.join(missing)}")
        row.enabled = enabled
        row.updated_at = utcnow()
        db.commit()
        db.refresh(row)
        return _view(db, row)
    except PackageError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def uninstall(db: Session, workspace_id: int, user_id: str, installation_id: object) -> None:
    installation_key = _uuid(installation_id, "plugin installation")
    try:
        _manager(db, workspace_id, user_id)
        row = _installation(db, workspace_id, installation_key, lock=True)
        db.query(PluginInstallationSecret).filter_by(installation_id=row.id).delete(
            synchronize_session=False,
        )
        db.delete(row)
        db.commit()
    except PackageError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def resolve_enabled_installation(db: Session, workspace_id: int,
                                 installation_id: object) -> PluginInstallation:
    """Common fail-closed gate for future plugin call paths."""
    installation_key = _uuid(installation_id, "plugin installation")
    row = db.query(PluginInstallation).filter_by(
        workspace_id=workspace_id, id=installation_key,
    ).first()
    if row is None:
        raise PackageError(404, "plugin installation not found")
    if not row.enabled:
        raise PackageError(409, "plugin installation is disabled")
    requested = (row.manifest_snapshot or {}).get("scopes") or []
    granted = row.granted_scopes or []
    if (not isinstance(requested, list) or any(not isinstance(scope, str) for scope in requested)
            or not isinstance(granted, list) or any(not isinstance(scope, str) for scope in granted)
            or len(granted) != len(set(granted))
            or set(granted) != set(requested)):
        raise PackageError(409, "plugin installation scope consent requires review")
    version = db.query(PluginPackageVersion).filter_by(
        id=row.package_version_id, workspace_id=workspace_id, package_id=row.package_id,
    ).first()
    if version is None:
        raise PackageError(409, "plugin installation version is no longer available")
    return row
