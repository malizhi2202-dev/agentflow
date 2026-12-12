"""Publish immutable, workspace-private plugin artifacts.

This is the package-publishing portion of the plugin platform. Installation and
runtime execution are separate leaves; this module only accepts an artifact,
validates its manifest-referenced files, and stores one immutable version.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.plugin_package import (
    PluginInstallation, PluginPackage, PluginPackageFile, PluginPackageVersion,
)
from services.workspaces import lock_workspace_for_admission
from time_utils import utcnow


MAX_BUNDLE_SIZE = 2 * 1024 * 1024
MAX_FILE_SIZE = 1024 * 1024
MAX_TOTAL_SIZE = 4 * 1024 * 1024
MAX_ENTRIES = 512
MANIFEST_NAME = "agentflow.plugin.json"
# Accept existing local and ZIP packages without renaming files.
_MANIFEST_NAMES = (MANIFEST_NAME, "multica.plugin.json")
MAX_MANIFEST_SIZE = 1024 * 1024
MAX_SKILL_SIZE = 256 * 1024

_PLUGIN_SEGMENT = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
_CONTRIBUTION_KEY = re.compile(r"^[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*$")
_SEMVER = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_ALLOWED_SCOPES = {
    "issues:read", "issues:write", "comments:read", "comments:write",
    "tasks:read", "tasks:write", "agents:read", "members:read",
    "storage:user", "storage:workspace",
}
_ALLOWED_MANIFEST_KEYS = {
    "manifest_version", "key", "name", "description", "version", "author",
    "icon", "scopes", "config", "contributes",
}


class PackageError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class Bundle:
    manifest: dict
    canonical: bytes
    files: tuple[tuple[str, bytes], ...]


def _fail(detail: str) -> None:
    raise PackageError(400, detail)


def _byte_length(value: str, field: str) -> int:
    try:
        return len(value.encode("utf-8"))
    except UnicodeEncodeError:
        _fail(f"{field} contains invalid Unicode")


def _safe_relative_path(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        _fail(f"{field} must be a relative path of at most 1024 bytes")
    path_size = _byte_length(value, field)
    if path_size > 1024:
        _fail(f"{field} must be a relative path of at most 1024 bytes")
    if "\\" in value or "\x00" in value or value.startswith("/"):
        _fail(f"{field} must be a relative path without traversal")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        _fail(f"{field} must be a relative path without traversal")
    if not re.fullmatch(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*", value):
        _fail(f"{field} contains unsupported path characters")
    return value


def _display_text(value: object, field: str, max_bytes: int) -> str:
    if not isinstance(value, str) or not value or value != value.strip() or "\n" in value or "\r" in value:
        _fail(f"{field} must be non-empty, single-line text within {max_bytes} bytes")
    if _byte_length(value, field) > max_bytes:
        _fail(f"{field} must be non-empty, single-line text within {max_bytes} bytes")
    return value


def _validate_manifest(raw: bytes) -> tuple[dict, bytes, list[str]]:
    if not raw or len(raw) > MAX_MANIFEST_SIZE:
        _fail("plugin manifest is empty or exceeds the size limit")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        _fail(f"plugin manifest must be UTF-8 JSON: {exc}")
    if not isinstance(manifest, dict):
        _fail("plugin manifest must be a JSON object")
    unknown = set(manifest) - _ALLOWED_MANIFEST_KEYS
    if unknown:
        _fail(f"plugin manifest contains unknown fields: {', '.join(sorted(unknown))}")
    if manifest.get("manifest_version") != 1 or isinstance(manifest.get("manifest_version"), bool):
        _fail("manifest_version must be 1")

    key = manifest.get("key")
    if (not isinstance(key, str) or len(key) > 255
            or len(key.split(".")) < 2
            or not all(_PLUGIN_SEGMENT.fullmatch(segment) for segment in key.split("."))):
        _fail("key must use a valid reverse-DNS namespace")
    _display_text(manifest.get("name"), "name", 160)
    manifest_description = manifest.get("description", "")
    if not isinstance(manifest_description, str) or _byte_length(manifest_description, "description") > 2000:
        _fail("description exceeds 2000 bytes")
    version = manifest.get("version")
    if (not isinstance(version, str) or len(version) > 64 or not _SEMVER.fullmatch(version)):
        _fail("version must be semantic versioning within 64 bytes")
    author = manifest.get("author")
    if not isinstance(author, dict) or set(author) - {"name", "url"}:
        _fail("author must contain a name and optional HTTPS url")
    _display_text(author.get("name"), "author.name", 160)
    author_url = author.get("url", "")
    if author_url:
        parsed = urlparse(author_url) if isinstance(author_url, str) else None
        if not parsed or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            _fail("author.url must be a plain HTTPS URL")

    scopes = manifest.get("scopes")
    if not isinstance(scopes, list) or len(scopes) > 64 or not all(isinstance(s, str) for s in scopes):
        _fail("scopes must be a string array")
    if len(scopes) != len(set(scopes)):
        _fail("scopes must not contain duplicates")
    for scope in scopes:
        if scope in _ALLOWED_SCOPES:
            continue
        if scope.startswith("net:"):
            domain = scope[4:]
            if re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", domain):
                continue
        _fail(f"unsupported scope {scope!r}")

    config = manifest.get("config", {})
    if not isinstance(config, dict) or len(config) > 32:
        _fail("config must be an object with at most 32 fields")
    for key_name, field in config.items():
        field_name = f"config.{key_name}"
        if not isinstance(key_name, str) or not _CONTRIBUTION_KEY.fullmatch(key_name):
            _fail(f"config contains invalid field name {key_name!r}")
        allowed = {"type", "label", "description", "required", "options", "placeholder", "multiline"}
        if not isinstance(field, dict) or set(field) - allowed:
            _fail(f"{field_name} has an invalid shape")
        field_type = field.get("type")
        if not isinstance(field_type, str) or field_type not in {"string", "number", "bool", "enum", "secret"}:
            _fail(f"{field_name}.type is unsupported")
        _display_text(field.get("label"), f"{field_name}.label", 160)
        field_description = field.get("description", "")
        if not isinstance(field_description, str) or _byte_length(field_description, f"{field_name}.description") > 500:
            _fail(f"{field_name}.description exceeds 500 bytes")
        placeholder = field.get("placeholder", "")
        if not isinstance(placeholder, str) or _byte_length(placeholder, f"{field_name}.placeholder") > 160:
            _fail(f"{field_name}.placeholder exceeds 160 bytes")
        if "required" in field and not isinstance(field["required"], bool):
            _fail(f"{field_name}.required must be a boolean")
        if "multiline" in field and not isinstance(field["multiline"], bool):
            _fail(f"{field_name}.multiline must be a boolean")
        if field.get("multiline", False) and field_type != "string":
            _fail(f"{field_name}.multiline is only valid for string fields")
        options = field.get("options", [])
        if not isinstance(options, list):
            _fail(f"{field_name}.options must be an array")
        if field_type == "enum":
            if not 1 <= len(options) <= 64:
                _fail(f"{field_name}.options must contain 1 to 64 values")
            if not all(isinstance(option, str) for option in options):
                _fail(f"{field_name}.options must contain strings")
            if len(options) != len(set(options)):
                _fail(f"{field_name}.options contains duplicate values")
            for option in options:
                _display_text(option, f"{field_name}.options", 160)
        elif options:
            _fail(f"{field_name}.options is only valid for enum fields")

    contributes = manifest.get("contributes")
    if not isinstance(contributes, dict) or set(contributes) - {"surfaces", "hooks", "resources"}:
        _fail("contributes must contain only surfaces, hooks, and resources")
    surfaces = contributes.get("surfaces", [])
    hooks = contributes.get("hooks", [])
    resources = contributes.get("resources", [])
    if not all(isinstance(items, list) for items in (surfaces, hooks, resources)):
        _fail("plugin contributions must be arrays")
    if not 1 <= len(surfaces) + len(hooks) + len(resources) <= 64:
        _fail("contributes must declare between 1 and 64 entries")

    referenced: list[str] = []
    surface_keys: set[str] = set()
    for index, surface in enumerate(surfaces):
        field = f"contributes.surfaces[{index}]"
        allowed = {"key", "type", "name", "entry", "platforms"}
        if not isinstance(surface, dict) or set(surface) - allowed:
            _fail(f"{field} has an invalid shape")
        key_value = surface.get("key")
        if not isinstance(key_value, str) or not _CONTRIBUTION_KEY.fullmatch(key_value) or key_value in surface_keys:
            _fail(f"{field}.key is invalid or duplicated")
        surface_keys.add(key_value)
        if not isinstance(surface.get("type"), str) or surface.get("type") not in {"issue_panel", "modal"}:
            _fail(f"{field}.type is unsupported")
        _display_text(surface.get("name"), f"{field}.name", 160)
        entry = _safe_relative_path(surface.get("entry"), f"{field}.entry")
        if not entry.endswith((".js", ".mjs")):
            _fail(f"{field}.entry must be a .js or .mjs script")
        platforms = surface.get("platforms", [])
        if (not isinstance(platforms, list) or not all(isinstance(p, str) for p in platforms)
                or any(p not in {"web", "desktop"} for p in platforms)
                or len(platforms) != len(set(platforms))):
            _fail(f"{field}.platforms contains an unsupported or duplicate platform")
        referenced.append(entry)

    resource_keys: set[str] = set()
    for index, resource in enumerate(resources):
        field = f"contributes.resources[{index}]"
        if not isinstance(resource, dict) or set(resource) != {"type", "key", "entry"}:
            _fail(f"{field} has an invalid shape")
        key_value = resource.get("key")
        if (resource.get("type") != "skill" or not isinstance(key_value, str)
                or not _CONTRIBUTION_KEY.fullmatch(key_value) or key_value in resource_keys):
            _fail(f"{field} is unsupported or duplicated")
        resource_keys.add(key_value)
        entry = _safe_relative_path(resource.get("entry"), f"{field}.entry")
        if entry != f"skills/{key_value}/SKILL.md":
            _fail(f"{field}.entry must be skills/{key_value}/SKILL.md")
        referenced.append(entry)

    hook_keys: set[str] = set()
    for index, hook in enumerate(hooks):
        field = f"contributes.hooks[{index}]"
        if not isinstance(hook, dict):
            _fail(f"{field} must be an object")
        allowed = {"key", "name", "description", "input_schema", "triggers", "events",
                   "schedule", "transport", "timeout_ms"}
        if set(hook) - allowed:
            _fail(f"{field} has unknown fields")
        key_value = hook.get("key")
        if (not isinstance(key_value, str) or not _CONTRIBUTION_KEY.fullmatch(key_value)
                or key_value in hook_keys):
            _fail(f"{field}.key is invalid or duplicated")
        hook_keys.add(key_value)
        _display_text(hook.get("name"), f"{field}.name", 160)
        description = hook.get("description")
        if (not isinstance(description, str) or not description.strip()
                or _byte_length(description, f"{field}.description") > 2000):
            _fail(f"{field}.description must be non-empty and at most 2000 bytes")
        triggers = hook.get("triggers")
        if (not isinstance(triggers, list) or not triggers or not all(isinstance(t, str) for t in triggers)
                or any(t not in {"ui", "manual", "agent", "event", "schedule"} for t in triggers)
                or len(triggers) != len(set(triggers))):
            _fail(f"{field}.triggers is invalid")
        events = hook.get("events", [])
        known_events = {"issue.created", "issue.updated", "issue.status_changed",
                        "comment.created", "task.started", "task.completed", "task.failed"}
        if (not isinstance(events, list) or not all(isinstance(event, str) for event in events)
                or len(events) != len(set(events)) or any(event not in known_events for event in events)):
            _fail(f"{field}.events contains an unsupported or duplicate event")
        if ("event" in triggers) != bool(events):
            _fail(f"{field}.events must be present exactly when the event trigger is declared")
        required_scope = {"issue.created": "issues:read", "issue.updated": "issues:read",
                          "issue.status_changed": "issues:read", "comment.created": "comments:read",
                          "task.started": "tasks:read", "task.completed": "tasks:read",
                          "task.failed": "tasks:read"}
        for event in events:
            if required_scope[event] not in scopes:
                _fail(f"{field}.events {event!r} requires scope {required_scope[event]}")
        input_schema = hook.get("input_schema")
        if input_schema is not None and (not isinstance(input_schema, dict) or input_schema.get("type") != "object"):
            _fail(f"{field}.input_schema must be a JSON object schema")
        transport = hook.get("transport")
        if not isinstance(transport, dict) or set(transport) != {"type", "url"}:
            _fail(f"{field}.transport has an invalid shape")
        transport_type = transport.get("type")
        transport_url = transport.get("url")
        if not isinstance(transport_type, str) or not isinstance(transport_url, str):
            _fail(f"{field}.transport type and url must be strings")
        parsed = urlparse(transport_url)
        if (transport_type not in {"http", "mcp"} or parsed.scheme != "https"
                or not parsed.hostname or parsed.username or parsed.password
                or f"net:{parsed.hostname.lower().rstrip('.')}" not in scopes):
            _fail(f"{field}.transport must be HTTPS and covered by an exact net: scope")
        schedule = hook.get("schedule")
        if "schedule" in triggers:
            if not isinstance(schedule, dict) or set(schedule) != {"cron", "timezone"}:
                _fail(f"{field}.schedule is required for schedule trigger")
            if transport.get("type") != "http":
                _fail(f"{field}.schedule only supports HTTP transport")
            if not isinstance(schedule.get("cron"), str) or not isinstance(schedule.get("timezone"), str):
                _fail(f"{field}.schedule cron and timezone must be strings")
            try:
                from services.automation_service import parse_cron
                cron = parse_cron(schedule["cron"])
                ZoneInfo(schedule["timezone"])
            except (ValueError, ZoneInfoNotFoundError, KeyError) as exc:
                _fail(f"{field}.schedule is invalid: {exc}")
            minute_values = sorted(cron["minute"])
            gaps = [right - left for left, right in zip(minute_values, minute_values[1:])]
            if len(minute_values) > 1 and min(gaps) < 5:
                _fail(f"{field}.schedule must not run more often than every five minutes")
        elif schedule is not None:
            _fail(f"{field}.schedule requires the schedule trigger")
        timeout = hook.get("timeout_ms", 0)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or (timeout and not 100 <= timeout <= 30000):
            _fail(f"{field}.timeout_ms must be between 100 and 30000")

    icon = manifest.get("icon")
    if icon:
        referenced.append(_safe_relative_path(icon, "icon"))
    manifest["contributes"] = {
        **({"surfaces": surfaces} if "surfaces" in contributes else {}),
        **({"hooks": hooks} if "hooks" in contributes else {}),
        **({"resources": resources} if "resources" in contributes else {}),
    }
    try:
        canonical = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    except (UnicodeEncodeError, ValueError, TypeError) as exc:
        _fail(f"plugin manifest cannot be canonicalized: {exc}")
    return manifest, canonical, referenced


def _build_bundle(manifest_bytes: bytes, entries: dict[str, bytes]) -> Bundle:
    manifest, canonical, references = _validate_manifest(manifest_bytes)
    selected: dict[str, bytes] = {}
    total = 0
    for entry in references:
        content = entries.get(entry)
        if content is None:
            _fail(f"plugin package is missing {entry!r}, which the manifest declares")
        if len(content) > MAX_FILE_SIZE:
            _fail(f"plugin file {entry!r} exceeds {MAX_FILE_SIZE} bytes")
        if entry.endswith((".js", ".mjs")):
            try:
                content.decode("utf-8")
            except UnicodeDecodeError:
                _fail(f"surface entry {entry!r} must be UTF-8 text")
            if not content.strip():
                _fail(f"surface entry {entry!r} is empty")
        if entry.endswith("SKILL.md"):
            if len(content) > MAX_SKILL_SIZE:
                _fail(f"skill resource {entry!r} exceeds {MAX_SKILL_SIZE} bytes")
            try:
                content.decode("utf-8")
            except UnicodeDecodeError:
                _fail(f"skill file {entry!r} must be UTF-8 text")
        selected[entry] = content
        total += len(content)
        if total > MAX_TOTAL_SIZE:
            _fail(f"plugin package files exceed {MAX_TOTAL_SIZE} bytes")
    return Bundle(manifest, canonical, tuple(sorted(selected.items())))


def _zip_bundle(archive: bytes) -> Bundle:
    if not archive or len(archive) > MAX_BUNDLE_SIZE:
        _fail(f"plugin package is empty or exceeds {MAX_BUNDLE_SIZE} bytes")
    try:
        source = zipfile.ZipFile(BytesIO(archive))
    except (zipfile.BadZipFile, OSError) as exc:
        _fail(f"plugin package must be a zip archive: {exc}")
    with source:
        infos = source.infolist()
        if len(infos) > MAX_ENTRIES:
            _fail(f"plugin package contains more than {MAX_ENTRIES} entries")
        names: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            raw_name = info.filename.rstrip("/")
            if info.is_dir():
                continue
            normalized = _safe_relative_path(raw_name, "archive path")
            if normalized in names:
                _fail(f"plugin package contains duplicate path {normalized!r}")
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                _fail(f"plugin package entry {normalized!r} is a symbolic link")
            names[normalized] = info
        manifests = [name for name in names if name.rsplit("/", 1)[-1] in _MANIFEST_NAMES]
        if len(manifests) != 1:
            _fail(f"plugin package must contain exactly one {MANIFEST_NAME}")
        manifest_path = manifests[0]
        prefix = manifest_path.rpartition("/")[0] + ("/" if "/" in manifest_path else "")
        if prefix and (prefix.count("/") != 1 or not prefix.endswith("/")):
            _fail(f"{MANIFEST_NAME} must be at the root or one directory below it")
        manifest_info = names[manifest_path]
        if manifest_info.file_size > MAX_MANIFEST_SIZE:
            _fail("plugin manifest exceeds the size limit")
        try:
            with source.open(manifest_info) as handle:
                manifest_bytes = handle.read(MAX_MANIFEST_SIZE + 1)
                if handle.read(1):
                    _fail("plugin manifest exceeds the size limit")
        except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
            _fail(f"failed reading plugin manifest: {exc}")
        manifest, _canonical, references = _validate_manifest(manifest_bytes)
        selected = {}
        for entry in references:
            info = names.get(prefix + entry)
            if info is None:
                _fail(f"plugin package is missing {entry!r}, which the manifest declares")
            if info.file_size > MAX_FILE_SIZE:
                _fail(f"plugin file {entry!r} exceeds {MAX_FILE_SIZE} bytes")
            try:
                with source.open(info) as handle:
                    content = handle.read(MAX_FILE_SIZE + 1)
                    if len(content) > MAX_FILE_SIZE or handle.read(1):
                        _fail(f"plugin file {entry!r} exceeds {MAX_FILE_SIZE} bytes")
            except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
                _fail(f"failed reading plugin file {entry!r}: {exc}")
            selected[entry] = content
        return _build_bundle(manifest_bytes, selected)


def _local_bundle(name: object) -> Bundle:
    root = (os.environ.get("AGENTFLOW_PLUGIN_DIR") or os.environ.get("MULTICA_PLUGIN_DIR", "")).strip()
    if not root:
        _fail("local plugin sources require AGENTFLOW_PLUGIN_DIR")
    if (not isinstance(name, str) or not name or "/" in name or "\\" in name
            or name.startswith(".")):
        _fail("local plugin source must be one directory under AGENTFLOW_PLUGIN_DIR")
    root_real = os.path.realpath(root)
    plugin_real = os.path.realpath(os.path.join(root_real, name))
    if plugin_real == root_real or not plugin_real.startswith(root_real + os.sep):
        _fail("local plugin source escapes AGENTFLOW_PLUGIN_DIR")
    if os.path.islink(os.path.join(root_real, name)) or not os.path.isdir(plugin_real):
        _fail("local plugin source must be an existing directory, not a symbolic link")
    files: dict[str, str] = {}
    for current, directories, filenames in os.walk(plugin_real, followlinks=False):
        for directory in directories:
            path = os.path.join(current, directory)
            if os.path.islink(path):
                _fail("local plugin package must not contain symbolic links")
        for filename in filenames:
            path = os.path.join(current, filename)
            if os.path.islink(path):
                _fail("local plugin package must not contain symbolic links")
            relative = os.path.relpath(path, plugin_real).replace(os.sep, "/")
            files[_safe_relative_path(relative, "local plugin path")] = path
    if len(files) > MAX_ENTRIES:
        _fail(f"plugin package contains more than {MAX_ENTRIES} entries")
    manifests = [path for path in files if path.rsplit("/", 1)[-1] in _MANIFEST_NAMES]
    if len(manifests) != 1:
        _fail(f"local plugin package must contain exactly one {MANIFEST_NAME}")
    manifest_path = manifests[0]
    prefix = manifest_path.rpartition("/")[0] + ("/" if "/" in manifest_path else "")
    if prefix and (prefix.count("/") != 1 or not prefix.endswith("/")):
        _fail(f"{MANIFEST_NAME} must be at the root or one directory below it")
    try:
        manifest_bytes = Path(files[manifest_path]).read_bytes()
    except OSError as exc:
        _fail(f"failed reading local plugin manifest: {exc}")
    manifest, _canonical, references = _validate_manifest(manifest_bytes)
    entries = {}
    total = 0
    for entry in references:
        path = files.get(prefix + entry)
        if path is None:
            _fail(f"plugin package is missing {entry!r}, which the manifest declares")
        try:
            size = os.path.getsize(path)
            if size > MAX_FILE_SIZE:
                _fail(f"plugin file {entry!r} exceeds {MAX_FILE_SIZE} bytes")
            content = Path(path).read_bytes()
        except OSError as exc:
            _fail(f"failed reading local plugin file {entry!r}: {exc}")
        total += len(content)
        if total > MAX_TOTAL_SIZE:
            _fail(f"plugin package files exceed {MAX_TOTAL_SIZE} bytes")
        entries[entry] = content
    return _build_bundle(manifest_bytes, entries)


def _digest(bundle: Bundle) -> str:
    digest = hashlib.sha256()
    digest.update(bundle.canonical)
    for path, content in bundle.files:
        digest.update(f"\n{path}\n{len(content)}\n".encode("utf-8"))
        digest.update(content)
    return digest.hexdigest()


def _version_for_local(db: Session, package_id: str, version: str) -> str:
    rows = db.query(PluginPackageVersion.version).filter_by(package_id=package_id).all()
    taken = {row[0] for row in rows}
    if version not in taken:
        return version
    highest = 0
    prefix = version + "+dev."
    for (existing,) in rows:
        if existing.startswith(prefix):
            try:
                highest = max(highest, int(existing[len(prefix):]))
            except ValueError:
                continue
    candidate = f"{prefix}{highest + 1}"
    if len(candidate) > 64:
        _fail("version leaves no room for a development suffix; shorten it below 64 bytes")
    return candidate


def _timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _summary(db: Session, package: PluginPackage) -> dict:
    versions = db.query(PluginPackageVersion).filter_by(package_id=package.id).order_by(
        PluginPackageVersion.created_at.desc(), PluginPackageVersion.id.desc(),
    ).all()
    installed_version_ids = {
        row[0] for row in db.query(PluginInstallation.package_version_id).filter_by(
            workspace_id=package.workspace_id, package_id=package.id,
        ).all()
    }
    return {
        "id": package.id,
        "plugin_key": package.plugin_key,
        "name": package.name,
        "created_at": _timestamp(package.created_at),
        "versions": [{
            "id": row.id,
            "version": row.version,
            "digest": row.digest,
            "size_bytes": row.size_bytes,
            "manifest": row.manifest,
            "published_at": _timestamp(row.created_at),
            "installed": row.id in installed_version_ids,
        } for row in versions],
    }


def list_packages(db: Session, workspace_id: int) -> list[dict]:
    rows = db.query(PluginPackage).filter_by(workspace_id=workspace_id).order_by(
        PluginPackage.name.asc(), PluginPackage.id.asc(),
    ).all()
    return [_summary(db, row) for row in rows]


def publish_archive(db: Session, workspace_id: int, user_id: str, archive: bytes) -> dict:
    return _publish(db, workspace_id, user_id, _zip_bundle(archive), local=False)


def publish_local(db: Session, workspace_id: int, user_id: str, name: object) -> dict:
    return _publish(db, workspace_id, user_id, _local_bundle(name), local=True)


def _publish(db: Session, workspace_id: int, user_id: str, bundle: Bundle, *, local: bool) -> dict:
    try:
        lock_workspace_for_admission(db, workspace_id)
        package = db.query(PluginPackage).filter_by(
            workspace_id=workspace_id, plugin_key=bundle.manifest["key"],
        ).with_for_update().first()
        if package is None:
            package = PluginPackage(
                id=str(uuid.uuid4()), workspace_id=workspace_id,
                plugin_key=bundle.manifest["key"], name=bundle.manifest["name"],
                created_by=user_id,
            )
            db.add(package)
            db.flush()
        version = bundle.manifest["version"]
        if local:
            version = _version_for_local(db, package.id, version)
        elif db.query(PluginPackageVersion.id).filter_by(
                package_id=package.id, version=version).first():
            raise PackageError(409, f"version {version} is already published; published versions are immutable")

        package.name = bundle.manifest["name"]
        package.updated_at = utcnow()
        version_row = PluginPackageVersion(
            id=str(uuid.uuid4()), package_id=package.id, workspace_id=workspace_id,
            version=version, manifest=bundle.manifest, digest=_digest(bundle),
            size_bytes=sum(len(content) for _, content in bundle.files), published_by=user_id,
        )
        db.add(version_row)
        db.flush()
        for path, content in bundle.files:
            db.add(PluginPackageFile(
                id=str(uuid.uuid4()), version_id=version_row.id, path=path, content=content,
                size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest(),
            ))
        db.commit()
        db.refresh(package)
        return _summary(db, package)
    except PackageError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        if "ux_plugin_package_version" in str(exc) or "Duplicate entry" in str(exc):
            raise PackageError(409, "plugin version is already published; published versions are immutable") from None
        raise PackageError(409, "plugin package conflicts with existing workspace data") from None
    except Exception:
        db.rollback()
        raise


def delete_package(db: Session, workspace_id: int, package_id: str) -> None:
    try:
        parsed_id = str(uuid.UUID(package_id))
    except (ValueError, AttributeError):
        raise PackageError(404, "plugin package not found") from None
    try:
        lock_workspace_for_admission(db, workspace_id)
        package = db.query(PluginPackage).filter_by(
            workspace_id=workspace_id, id=parsed_id,
        ).with_for_update().first()
        if package is None:
            raise PackageError(404, "plugin package not found")
        install = db.query(PluginInstallation.id).filter_by(
            workspace_id=workspace_id, package_id=package.id,
        ).first()
        if install:
            raise PackageError(409, "plugin is still installed; uninstall it before deleting the published package")
        version_ids = [row[0] for row in db.query(PluginPackageVersion.id).filter_by(
            package_id=package.id,
        ).all()]
        if version_ids:
            db.query(PluginPackageFile).filter(
                PluginPackageFile.version_id.in_(version_ids),
            ).delete(synchronize_session=False)
        db.query(PluginPackageVersion).filter_by(package_id=package.id).delete(synchronize_session=False)
        db.delete(package)
        db.commit()
    except PackageError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise PackageError(503, "failed to delete plugin package") from None


def require_workspace_member(db: Session, workspace_id: int, request) -> tuple[dict, object]:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    selected = request.headers.get("X-Workspace-ID")
    if selected and selected != str(workspace_id):
        raise HTTPException(status_code=404, detail="工作区不存在")
    from models.workspace import WorkspaceMember
    member = db.query(WorkspaceMember).filter_by(
        workspace_id=workspace_id, user_id=user["id"],
    ).first()
    if member is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    return user, member


def require_package_manager(member) -> None:
    if member.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="只有工作区拥有者或管理员可以发布插件包")
