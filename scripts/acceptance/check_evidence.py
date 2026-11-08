#!/usr/bin/env python3
"""Fail closed when task evidence is absent, exposed, or contains sensitive data."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path


CHANGE_ROOT = Path(".specs/web-delivery-acceptance")
EVIDENCE_ROOT = CHANGE_ROOT / "evidence"
TASKS = tuple(f"T{i:02d}" for i in range(1, 12))
PUBLIC_RECORDS = {
    "T01": (EVIDENCE_ROOT / "01-env.md",),
    "T02": (EVIDENCE_ROOT / "02-denominator.md",),
    "T03": (EVIDENCE_ROOT / "03-api.md",),
    "T04": (EVIDENCE_ROOT / "04-api.md",),
    "T05": (EVIDENCE_ROOT / "05-api.md",),
    "T06": (EVIDENCE_ROOT / "06-web.md",),
    "T07": (EVIDENCE_ROOT / "07-web.md",),
    "T08": (EVIDENCE_ROOT / "08-web.md",),
    "T09": (EVIDENCE_ROOT / "09-project.md",),
    "T10": (EVIDENCE_ROOT / "10-supply-chain.md",),
    "T11": (CHANGE_ROOT / "TEST.md", CHANGE_ROOT / "UAT.md"),
}

REQUIRED_GROUPS = {
    "network_har": {"har", "json"},
    "screenshots": {"png", "jpg", "jpeg", "webp"},
    "responses": {"txt", "json", "xml", "html"},
    "request_logs": {"log", "jsonl", "ndjson", "txt"},
}

# This policy is copied from the registered test-environment entry. Raw files
# may prove a probe result, but cannot expand the registered authorization.
REGISTERED_AUTHORITY = {
    "principal": "workspace owner",
    "scope_fragments": ("192.168.36.129", "agentflow schema", "./logs", "guest/admin/owner/participant/operator"),
    # SHA-256 of the registered test-environments/SKILL.md source used for
    # this run. A raw self-assertion or a copied approval sentence is not proof.
    "source_sha256": "9756a1d0bd7b64bafc7e9ac45de20f8d974db9c82387d699cef5600ccef39c07",
}
LOCAL_T01_AUTHORIZATION_SOURCE_ID = "01a1b6d4-af3f-7162-af89-de9077307076"
LOCAL_T01_AUTHORIZATION_SOURCE_SHA256 = "07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40"
T01_RUNTIME_ASSET_DIRS = {"mysql-data", "mysql-dist", "mysql-log", "keyring"}

PATTERNS = (
    ("credential", re.compile(r'''(?i)(?:password|passwd|secret|api[_-]?key|client[_-]?secret)["']?\s*[=:]\s*["']?[^\s,;"'}]+''')),
    ("token", re.compile(r'''(?i)(?:bearer\s+[A-Za-z0-9._~+/=-]{8,}|(?:access|refresh|auth)[_-]?token["']?\s*[=:]\s*["']?[^\s,;"'}]{8,})''')),
    ("cookie", re.compile(r'''(?i)(?:cookie|set-cookie)["']?\s*[=:]\s*["']?[^\s,;"'}]+''')),
    ("basic_authorization", re.compile(r'''(?i)authorization["']?\s*[=:]\s*["']?basic\s+[A-Za-z0-9+/=]{8,}''')),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("email", re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")),
    ("phone", re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)")),
)


def report(path: Path, category: str) -> None:
    # Deliberately report only a relative location and category, never matched text.
    print(f"BLOCKED {path.as_posix()}: {category}")


def sensitive_categories(text: str) -> set[str]:
    categories = {category for category, pattern in PATTERNS if pattern.search(text)}
    try:
        document = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return categories

    credential_keys = {"password", "passwd", "secret", "api_key", "client_secret"}
    sensitive_header_keys = {"cookie", "set_cookie", "authorization"}

    def inspect(value: object) -> None:
        if isinstance(value, dict):
            header_name = str(value.get("name", "")).strip().lower().replace("-", "_")
            if header_name in {"cookie", "set_cookie", "authorization"} and value.get("value") not in (None, "", [], {}):
                categories.add("cookie" if header_name in {"cookie", "set_cookie"} else "authorization")
            for key, child in value.items():
                normalized = re.sub(r"[- ]", "_", str(key).lower())
                if child not in (None, "", [], {}):
                    if normalized in credential_keys:
                        categories.add("credential")
                    if normalized in sensitive_header_keys:
                        categories.add("cookie" if normalized in {"cookie", "set_cookie"} else "authorization")
                    if normalized == "token" or normalized.endswith("_token"):
                        categories.add("token")
                inspect(child)
        elif isinstance(value, list):
            for child in value:
                inspect(child)
        elif isinstance(value, str):
            # HAR request/response bodies are often JSON encoded inside a
            # string. Decode nested JSON so escaped key names cannot bypass
            # the structured sensitive-field checks.
            try:
                nested = json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return
            if isinstance(nested, (dict, list)):
                inspect(nested)

    inspect(document)
    return categories


def authorization_matches_registration(
    output_index: object, authorization_index: object, principal: object,
    scope: object, authorization: str,
) -> bool:
    """Reject probe output reused as approval and self-declared authority."""
    return (
        isinstance(output_index, str)
        and isinstance(authorization_index, str)
        and output_index != authorization_index
        and principal == REGISTERED_AUTHORITY["principal"]
        and isinstance(scope, str)
        and all(fragment in scope for fragment in REGISTERED_AUTHORITY["scope_fragments"])
        and hashlib.sha256(authorization.encode("utf-8")).hexdigest()
        == REGISTERED_AUTHORITY["source_sha256"]
    )


def tracked(path: Path) -> bool:
    result = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", path.as_posix()],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def reject_protected_paths_in_index() -> int:
    """Keep restricted runtime credentials and raw evidence out of Git's index."""
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--", str(EVIDENCE_ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        report(EVIDENCE_ROOT, "git_index_could_not_be_checked")
        return 1
    failures = 0
    for name in result.stdout.splitlines():
        parts = Path(name).parts
        if "raw" in parts or "local-runtime" in parts:
            report(Path(name), "restricted_evidence_must_not_be_tracked_or_staged")
            failures += 1
    return failures


def check_evidence_ignore_rules() -> int:
    """Require durable ignore coverage for every task's restricted trees."""
    failures = 0
    for number in range(1, 12):
        task = f"T{number:02d}"
        for directory in ("raw", "local-runtime"):
            for nesting in ("nested", "nested/level-two"):
                sample = CHANGE_ROOT / "evidence" / task / directory / nesting / "probe.dat"
                result = subprocess.run(
                    ["git", "check-ignore", "--quiet", "--", sample.as_posix()],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                if result.returncode != 0:
                    report(sample, "restricted_evidence_not_ignored")
                    failures += 1
    return failures


def check_permissions(path: Path, is_dir: bool) -> bool:
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        report(path, "unreadable")
        return False
    readonly_runtime_log = path == EVIDENCE_ROOT / "T01" / "local-runtime" / "audit.log"
    allowed = 0o700 if is_dir else (0o400 if readonly_runtime_log else 0o600)
    if mode != allowed:
        report(path, "raw_evidence_permissions_must_be_0700_directories_and_0600_files")
        return False
    return True


def scan_text(path: Path) -> bool:
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        report(path, "unscannable_text")
        return False
    categories = sensitive_categories(content)
    for category in sorted(categories):
        report(path, f"possible_{category}")
    return not categories


def scan_har(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        report(path, "unscannable_har")
        return False
    # Scan serialized request/response content without writing or printing it.
    try:
        serialized = json.dumps(data, ensure_ascii=False)
    except (TypeError, ValueError):
        report(path, "unscannable_har")
        return False
    categories = sensitive_categories(serialized)
    for category in sorted(categories):
        report(path, f"possible_{category}")
    return not categories


def scan_image(path: Path) -> bool:
    tesseract = shutil.which("tesseract")
    if tesseract is None:
        portable = EVIDENCE_ROOT / "T01" / "local-runtime" / "portable-tools" / "bin" / "tesseract"
        if portable.is_file() and not portable.is_symlink():
            tesseract = str(portable)
    if tesseract is None:
        report(path, "ocr_unavailable")
        return False
    try:
        result = subprocess.run(
            [tesseract, str(path), "stdout"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        report(path, "ocr_unavailable")
        return False
    if result.returncode != 0:
        report(path, "ocr_failed")
        return False
    categories = sensitive_categories(result.stdout)
    for category in sorted(categories):
        report(path, f"possible_{category}_in_image_text")
    return not categories


def validate_t01_local_substitute(raw_root: Path, index: str) -> bool:
    """Accept a complete, explicitly local substitute while preserving remote gaps."""
    root = raw_root / "local-substitute"
    required_files = (
        "probe-summary.txt", "identity-results.json", "browser-result.json",
        "sqlite-readonly.txt", "service-db-association.txt", "log-readonly.txt", "network.har", "network.json",
        "live-login-page.png", "live-authenticated-page.png", "health-response.json",
        "browser-requests.log", "service-requests.log", "screenshot-ocr.txt",
        "mysql-probe-summary.txt", "mysql-identity-results.json",
    )
    if any(not (root / name).is_file() or (root / name).is_symlink() for name in required_files):
        return False
    try:
        identities = json.loads((root / "identity-results.json").read_text(encoding="utf-8"))
        browser = json.loads((root / "browser-result.json").read_text(encoding="utf-8"))
        network = json.loads((root / "network.json").read_text(encoding="utf-8"))
        health = json.loads((root / "health-response.json").read_text(encoding="utf-8"))
        mysql_identities = json.loads((root / "mysql-identity-results.json").read_text(encoding="utf-8"))
        summary = (root / "probe-summary.txt").read_text(encoding="utf-8")
        mysql_summary = (root / "mysql-probe-summary.txt").read_text(encoding="utf-8")
        readonly = (root / "sqlite-readonly.txt").read_text(encoding="utf-8")
        association = (root / "service-db-association.txt").read_text(encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    expected = {"t01-guest", "t01-admin", "t01-owner", "t01-participant", "t01-operator"}
    results = identities.get("results") if isinstance(identities, dict) else None
    identity_ok = (
        identities.get("batch") == "T01-local-substitute-20261106-03"
        and isinstance(results, list)
        and {item.get("identity") for item in results if isinstance(item, dict)} == expected
        and all(item.get("status") == 200 for item in results if isinstance(item, dict))
    )
    browser_ok = (
        browser.get("health") == 200 and browser.get("identities") == 5
        and browser.get("browser") == "1.64.1" and browser.get("chromium") == "156.0.8078.4"
        and network.get("batch") == "T01-local-substitute-20261106-03"
        and any(item.get("method") == "POST" and item.get("url") == "/api/auth/login" and item.get("status") == 200 for item in network.get("api", []))
        and any(item.get("method") == "GET" and item.get("url") == "/api/auth/me" and item.get("status") == 200 for item in network.get("api", []))
        and isinstance(health, dict)
    )
    readonly_ok = (
        "status=PASS" in readonly and "write_probe=rejected_read_only" in readonly
        and "scope=own local SQLite file only" in readonly
        and re.search(r"schema_table_count=[1-9][0-9]*", readonly) is not None
    )
    association_ok = (
        "status=PASS" in association and "database=own local SQLite file" in association
        and re.search(r"service_db_fd_count=[1-9][0-9]*", association) is not None
        and "no environ" in association
    )
    try:
        log_scope = (root / "log-readonly.txt").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        log_scope = ""
    log_ok = (
        "status=PASS" in log_scope and "mode=0o400" in log_scope
        and "read_ok=True" in log_scope and "write_denied=True" in log_scope
        and "scope=own local-runtime/audit.jsonl only" in log_scope
    )
    mysql_results = mysql_identities.get("results") if isinstance(mysql_identities, dict) else None
    expected_mysql = {"t01-guest", "t01-admin", "t01-owner", "t01-participant", "t01-operator"}
    mysql_identity_ok = (
        mysql_identities.get("batch") == "T01-local-mysql-substitute-20261106-02"
        and mysql_identities.get("environment_policy") == "explicit-whitelist"
        and mysql_identities.get("database") == "agentflow_t01_local"
        and mysql_identities.get("host") == "127.0.0.1"
        and mysql_identities.get("port") == 3307
        and isinstance(mysql_results, list)
        and {item.get("identity") for item in mysql_results if isinstance(item, dict)} == expected_mysql
        and all(item.get("login_status") == 200 and item.get("me_status") == 200 for item in mysql_results if isinstance(item, dict))
        and "status=PASS" in mysql_summary and "exit_code=0" in mysql_summary
        and "batch=T01-local-mysql-substitute-20261106-02" in mysql_summary
        and "environment_policy=explicit-whitelist" in mysql_summary
        and "service_db_socket=127.0.0.1:3307" in mysql_summary
        and "read_only_role_select_exit=0" in mysql_summary
        and "read_only_role_write_denied=yes" in mysql_summary
    )
    indexed = all(f"raw/local-substitute/{name}" in index for name in required_files)
    return (
        identity_ok and browser_ok and readonly_ok and association_ok and log_ok and mysql_identity_ok and indexed
        and "status=PASS" in summary and "exit_code=0" in summary
        and "T01 当前本地替代闭环 **PASS**" in index
        and "登记 MySQL / 远端身份实权仍为 **BLOCKED**" in index
    )


def validate_t01_index(raw_root: Path, files: list[Path], index_path: Path) -> tuple[int, bool]:
    try:
        index = index_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        report(index_path, "unreadable_t01_index")
        return 1

    failures = 0
    local_substitute_ok = validate_t01_local_substitute(raw_root, index)
    if not local_substitute_ok:
        report(raw_root / "local-substitute", "local_substitute_batch_incomplete_or_unindexed")
        failures += 1
    required_records = (
        "Python 3.14.0", "FastAPI 0.139.0", "SQLAlchemy 2.0.51",
        "Uvicorn 0.49.0", "PyMySQL 2.2.8", "Playwright 1.64.1",
        "Chromium 156.0.8078.4", "身份→角色→项目权限",
        "T01-local-substitute-20261106-03",
        "DB 最小只读主体与范围：**BLOCKED**",
        "日志最小只读主体与范围", "目录均为 `0700`，文件均为 `0600`",
        "T01-handoff-20261106-01", "mysql_tcp=connected", "health_http=200",
        "playwright=unavailable", "T01 当前状态 **BLOCKED**",
    )
    for marker in required_records:
        if marker not in index:
            report(index_path, "t01_environment_identity_permission_or_live_probe_record_missing")
            failures += 1
    if (not local_substitute_ok and ("DB 最小只读主体与范围：**BLOCKED**" in index
            or "T01 当前状态 **BLOCKED**" in index
            or "本轮浏览器实时探针未运行" in index
            or "五类登录、数据库 schema/主体、日志主体本轮未完整复探" in index)):
        report(index_path, "t01_required_live_environment_evidence_blocked")
        failures += 1

    for path in files:
        reference = (Path("raw") / path.relative_to(raw_root)).as_posix()
        if reference not in index:
            report(index_path, "raw_evidence_missing_from_public_index")
            failures += 1

    probe_manifest = raw_root / "probes.json"
    try:
        manifest = json.loads(probe_manifest.read_text(encoding="utf-8"))
        probes = manifest["probes"]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        report(probe_manifest, "unscannable_probe_manifest")
        return failures + 1, False

    required_probes = {
        "registered_mysql_schema": "registered_mysql_schema_probe_unverified",
        "remote_synthetic_roles": "remote_synthetic_role_probe_unverified",
        "registered_log_authorization": "registered_log_authorization_probe_unverified",
    }
    if not isinstance(probes, list):
        report(probe_manifest, "probe_manifest_entries_invalid")
        return failures + 1, False
    by_name: dict[str, list[dict[str, object]]] = {}
    for probe_entry in probes:
        if isinstance(probe_entry, dict) and isinstance(probe_entry.get("name"), str):
            by_name.setdefault(probe_entry["name"], []).append(probe_entry)
    authority_probe_pass: dict[str, bool] = {}
    for name, category in required_probes.items():
        candidates = by_name.get(name, [])
        probe = candidates[0] if len(candidates) == 1 else None
        valid = isinstance(probe, dict)
        status: object = None
        exit_code: object = None
        if valid:
            batch_id = probe.get("batch_id")
            command = probe.get("command")
            output_index = probe.get("output_index")
            exit_code = probe.get("exit_code")
            status = probe.get("status")
            principal = probe.get("authorized_principal")
            scope = probe.get("authorized_scope")
            authorization_index = probe.get("authorization_index")
            valid = (
                isinstance(batch_id, str) and bool(batch_id.strip()) and batch_id in index
                and isinstance(command, str) and bool(command.strip()) and command in index
                and isinstance(output_index, str) and f"raw/{output_index}" in index
                and not Path(output_index).is_absolute() and ".." not in Path(output_index).parts
                and output_index.startswith("probes/")
                and isinstance(principal, str) and bool(principal.strip()) and principal in index
                and isinstance(scope, str) and bool(scope.strip()) and scope in index
                and isinstance(authorization_index, str) and bool(authorization_index.strip())
                and not Path(authorization_index).is_absolute()
                and ".." not in Path(authorization_index).parts
                and authorization_index.startswith("probes/")
                and f"raw/{authorization_index}" in index
                and output_index != authorization_index
                and (exit_code is None if status == "NOT_RUN" else isinstance(exit_code, int) and not isinstance(exit_code, bool))
                and status in {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}
            )
            output_path = raw_root / output_index if isinstance(output_index, str) else raw_root
            authorization_path = raw_root / authorization_index if isinstance(authorization_index, str) else raw_root
            valid = valid and output_path in files and authorization_path in files
            try:
                output = output_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                output = ""
                valid = False
            try:
                authorization = authorization_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                authorization = ""
                valid = False
            valid = valid and batch_id in output
            expected_exit = "null" if exit_code is None else str(exit_code)
            valid = valid and f"status={status}" in output and f"exit_code={expected_exit}" in output
            valid = valid and command in output
            valid = valid and f"authorized_principal={principal}" in output
            valid = valid and f"authorized_scope={scope}" in output
            valid = valid and f"batch_id={batch_id}" in authorization
            valid = valid and f"authorized_principal={principal}" in authorization
            valid = valid and f"authorized_scope={scope}" in authorization
            valid = valid and authorization_matches_registration(
                output_index, authorization_index, principal, scope, authorization
            )
            if status == "PASS":
                success_evidence = probe.get("success_evidence")
                valid = valid and exit_code == 0 and isinstance(success_evidence, str) and bool(success_evidence.strip()) and success_evidence in output
            elif status == "NOT_RUN":
                valid = valid and bool(probe.get("reason"))
            else:
                valid = valid and exit_code != 0 and bool(probe.get("reason"))
        if not valid:
            report(probe_manifest, "probe_command_batch_exit_output_not_correlated")
            failures += 1
        elif status != "PASS":
            report(probe_manifest, category)
            failures += 1
        authority_probe_pass[name] = bool(valid and status == "PASS" and exit_code == 0)

    # The historic datasource probe read /proc/<pid>/environ. It is not
    # accepted as evidence. Require the replacement's safe socket/session
    # correlation to be recorded in the public, redacted T01 index.
    datasource_sections = index.split("## 服务 datasource/schema 归属复核", 1)
    datasource_record = datasource_sections[1] if len(datasource_sections) == 2 else ""
    safe_association = (
        local_substitute_ok
        and "T01-local-service-db-20261106-01" in datasource_record
        and "database=own local SQLite file" in datasource_record
        and "service_db_fd_count=" in datasource_record
        and "no environ" in datasource_record
    ) or (
        "T01-service-datasource-safe-20261105-01" in datasource_record
        and "实际命令（退出码 0）" in datasource_record
        and "information_schema.PROCESSLIST" in datasource_record
        and "ss" in datasource_record
        and "datasource_association=socket_pid_to_mysql_processlist" in datasource_record
        and "datasource_schema=agentflow" in datasource_record
        and "health_http=200" in datasource_record
        and re.search(r"active_mysql_schema_sessions=[1-9][0-9]*", datasource_record) is not None
        and "credential_access=none" in datasource_record
        and "DATABASE_URL" not in datasource_record
        and 'open("/proc/' not in datasource_record
        and "credentials=redacted" not in datasource_record
    )
    if not safe_association:
        report(index_path, "safe_datasource_schema_association_missing")
        failures += 1

    metadata_path = raw_root / "network" / "live-login-page.json"
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        report(metadata_path, "unscannable_batch_metadata")
        return failures + 1, False

    if metadata.get("batch") != "T01-live-page-20261105-01" or metadata["batch"] not in index:
        report(metadata_path, "batch_id_missing_or_unindexed")
        failures += 1

    for path_key, digest_key in (
        ("network_path", "network_sha256"),
        ("screenshot_path", "screenshot_sha256"),
        ("browser_request_log_path", "browser_request_log_sha256"),
        ("service_request_log_path", "service_request_log_sha256"),
    ):
        relative = Path(metadata.get(path_key, ""))
        if relative.parts and relative.parts[0] == "raw":
            relative = Path(*relative.parts[1:])
        if not relative.parts or relative.is_absolute() or ".." in relative.parts:
            report(metadata_path, "batch_evidence_path_invalid")
            failures += 1
            continue
        artifact = raw_root / relative
        try:
            digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        except OSError:
            report(artifact, "batch_evidence_missing_or_unreadable")
            failures += 1
            continue
        if digest != metadata.get(digest_key):
            report(artifact, "batch_evidence_hash_mismatch")
            failures += 1

    if not metadata.get("service_journal_command") or metadata.get("service_journal_exit_code") != 0:
        report(metadata_path, "service_probe_command_or_exit_code_missing")
        failures += 1
    try:
        service_log_path = Path(metadata["service_request_log_path"])
        if service_log_path.parts and service_log_path.parts[0] == "raw":
            service_log_path = Path(*service_log_path.parts[1:])
        service_lines = (raw_root / service_log_path).read_text(encoding="utf-8").splitlines()
        actual = Counter(tuple(line.split()[1:]) for line in service_lines)
        expected = Counter((entry["method"], entry["path"], str(entry["status"])) for entry in metadata["api_entries"])
        if not expected or actual < expected:
            report(metadata_path, "batch_api_entries_not_correlated_with_service_log")
            failures += 1
    except (OSError, UnicodeError, KeyError, TypeError):
        report(metadata_path, "batch_service_log_unreadable_or_unlinked")
        failures += 1

    return failures, all(authority_probe_pass.get(name, False) for name in required_probes)


def validate_t02_batches(raw_root: Path, index_path: Path) -> int:
    """Require an auditable per-batch probe manifest for the live denominator."""
    failures = 0
    manifest_path = raw_root / "batches.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        report(manifest_path, "t02_batch_manifest_missing")
        return 1
    indexed_manifest = (Path("raw") / manifest_path.relative_to(raw_root)).as_posix()
    if indexed_manifest not in index_path.read_text(encoding="utf-8"):
        report(index_path, "t02_batch_manifest_not_indexed")
        failures += 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        report(manifest_path, "t02_batch_manifest_unreadable")
        return failures + 1

    failures += validate_t02_local_closure(manifest, raw_root, index_path)

    batches = manifest.get("batches") if isinstance(manifest, dict) else None
    if not isinstance(batches, list) or not batches:
        report(manifest_path, "t02_batches_required")
        return failures + 1
    seen: set[str] = set()
    seen_by_denominator: dict[str, list[str]] = {"I": [], "B": [], "C": []}
    batch_membership: dict[str, tuple[str, str, str, str]] = {}
    required = {
        "batch_id", "ids", "identity", "resource_prefix", "browser_profile",
        "prerequisite_i", "command", "exit_code", "output_index", "status",
        "denominator", "owner", "use_case_file",
    }
    for batch in batches:
        if not isinstance(batch, dict) or not required.issubset(batch):
            report(manifest_path, "t02_batch_fields_incomplete")
            failures += 1
            continue
        batch_id = batch["batch_id"]
        ids = batch["ids"]
        if not isinstance(batch_id, str) or not batch_id.strip() or batch_id in seen:
            report(manifest_path, "t02_batch_id_missing_or_duplicate")
            failures += 1
            continue
        seen.add(batch_id)
        if (not isinstance(ids, list) or not ids or len(ids) > 5
                or any(not isinstance(item, str) or not item.strip() for item in ids)
                or len(set(ids)) != len(ids)):
            report(manifest_path, "t02_batch_id_set_invalid")
            failures += 1
            if not isinstance(ids, list):
                continue
        denominator = batch["denominator"]
        if denominator not in seen_by_denominator:
            report(manifest_path, "t02_batch_denominator_invalid")
            failures += 1
        elif isinstance(ids, list):
            seen_by_denominator[denominator].extend(ids)
            if denominator in seen_by_denominator and isinstance(batch_id, str):
                for item in ids:
                    if isinstance(item, str):
                        batch_membership[item] = (
                            batch_id, str(denominator), str(batch.get("owner", "")),
                            str(batch.get("use_case_file", "")),
                        )
        for field in ("identity", "resource_prefix", "browser_profile", "command"):
            if not isinstance(batch[field], str) or not batch[field].strip():
                report(manifest_path, f"t02_batch_{field}_missing")
                failures += 1
        if not isinstance(batch["prerequisite_i"], list):
            report(manifest_path, "t02_batch_prerequisite_i_invalid")
            failures += 1
        if not isinstance(batch["exit_code"], int) or isinstance(batch["exit_code"], bool):
            report(manifest_path, "t02_batch_exit_code_invalid")
            failures += 1
        if batch["status"] not in {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}:
            report(manifest_path, "t02_batch_status_invalid")
            failures += 1
        if batch["status"] != "PASS" or batch["exit_code"] != 0:
            report(manifest_path, "t02_batch_not_passed")
            failures += 1
        if batch["exit_code"] != 0 and not str(batch.get("reason", "")).strip():
            report(manifest_path, "t02_failed_batch_reason_missing")
            failures += 1

        output_index = batch["output_index"]
        if not isinstance(output_index, list) or not output_index:
            report(manifest_path, "t02_batch_output_index_missing")
            failures += 1
            continue
        for reference in output_index:
            if not isinstance(reference, str):
                report(manifest_path, "t02_batch_output_reference_invalid")
                failures += 1
                continue
            relative = Path(reference)
            if relative.is_absolute() or ".." in relative.parts:
                report(manifest_path, "t02_batch_output_path_invalid")
                failures += 1
                continue
            output_path = raw_root / relative
            try:
                output = output_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                report(output_path, "t02_batch_output_missing_or_unreadable")
                failures += 1
                continue
            if batch_id not in output or any(item not in output for item in ids):
                report(output_path, "t02_batch_output_not_correlated")
                failures += 1
    expected = t02_expected_ids()
    if not expected:
        report(manifest_path, "t02_expected_denominator_unreadable")
        failures += 1
    else:
        for kind in ("I", "B", "C"):
            values = seen_by_denominator[kind]
            if len(values) != len(set(values)) or set(values) != expected[kind]:
                report(manifest_path, f"t02_{kind.lower()}_batch_set_mismatch")
                failures += 1
    for assignment in manifest.get("assignments", []):
        if not isinstance(assignment, dict):
            continue
        item_id = assignment.get("id")
        member = batch_membership.get(item_id) if isinstance(item_id, str) else None
        if (member is None or assignment.get("batch_id") != member[0]
                or assignment.get("denominator") != member[1]
                or assignment.get("owner") != member[2]
                or assignment.get("use_case_file") != member[3]):
            report(manifest_path, "t02_assignment_batch_membership_mismatch")
            failures += 1
    return failures


T02_I_T03_MODULES = {
    "routes.auth_api", "routes.roles_api", "routes.roles_custom_api",
    "routes.agents_api", "routes.agent_knowledge_api", "routes.chat_api",
    "routes.channel_api", "routes.tools_api", "routes.workflows_api",
    "routes.orchestration_api", "routes.assembly_api", "routes.a2a_api",
}
T02_I_T04_MODULES = {
    "routes.projects_api", "routes.tasks_api", "routes.execution_api",
    "routes.runtime_api", "routes.runtimes_api", "routes.metrics_api",
    "routes.prom_metrics", "routes.alerts_api", "routes.audit_api",
    "routes.inbox_api", "routes.watch_api", "routes.token_usage",
}


def t02_expected_ids() -> dict[str, set[str]]:
    """Read the approved denominator directly from the requirement appendices."""
    try:
        text = (CHANGE_ROOT / "REQUIREMENT.md").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return {}
    sections = {}
    for name, start, end in (
        ("I", "### 附录 A", "### 附录 B"),
        ("B", "### 附录 B", "### 附录 C"),
        ("C", "### 附录 C", "### 附录 D"),
    ):
        try:
            sections[name] = text.split(start, 1)[1].split(end, 1)[0]
        except IndexError:
            return {}
    return {
        "I": set(re.findall(r"\| (I-\d+) \| `[^`]+` \|", sections["I"])),
        "B": set(re.findall(r"\| (B-\d+) / P-\d+ \|", sections["B"])),
        "C": set(re.findall(r"\| (C\d+\.\d+) \|", sections["C"])),
    }


def t02_expected_operations() -> set[str]:
    try:
        text = (CHANGE_ROOT / "REQUIREMENT.md").read_text(encoding="utf-8")
        appendix = text.split("### 附录 A", 1)[1].split("### 附录 B", 1)[0]
    except (OSError, UnicodeError, IndexError):
        return set()
    return {
        match.group(1)
        for line in appendix.splitlines()
        if (match := re.match(r"\| I-\d+ \| `([^`]+)` \|", line))
    }


def t02_expected_operation_by_id() -> dict[str, str]:
    """Map every approved I-ID to its method/path from REQUIREMENT.md."""
    try:
        text = (CHANGE_ROOT / "REQUIREMENT.md").read_text(encoding="utf-8")
        appendix = text.split("### 附录 A", 1)[1].split("### 附录 B", 1)[0]
    except (OSError, UnicodeError, IndexError):
        return {}
    return {
        match.group(1): match.group(2)
        for line in appendix.splitlines()
        if (match := re.match(r"\| (I-\d+) \| `([^`]+)` \|", line))
    }


def t02_runtime_route_modules() -> dict[str, set[str]]:
    """Read method/path -> endpoint module from the actual FastAPI route table.

    FastAPI currently stores included routers as lazy _IncludedRouter entries;
    recursively walk their registered APIRoutes. SQLite memory is used only to
    allow app construction without touching a configured or persistent DB.
    """
    backend = Path("backend").resolve()
    old_database_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"
    added_path = str(backend) not in sys.path
    if added_path:
        sys.path.insert(0, str(backend))
    try:
        app = importlib.import_module("main").app
    except Exception:
        return {}
    finally:
        if added_path:
            sys.path.remove(str(backend))
        if old_database_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old_database_url

    routes: dict[str, set[str]] = {}

    def visit(entries: object, prefix: str = "") -> None:
        for route in entries if isinstance(entries, (list, tuple)) else ():
            child = getattr(route, "original_router", None)
            if child is not None:
                include_prefix = getattr(getattr(route, "include_context", None), "prefix", "")
                visit(getattr(child, "routes", ()), prefix + include_prefix)
                continue
            path = getattr(route, "path_format", None) or getattr(route, "path", None)
            endpoint = getattr(route, "endpoint", None)
            module = getattr(endpoint, "__module__", None)
            if not isinstance(path, str) or not isinstance(module, str):
                continue
            if prefix and not path.startswith(prefix):
                path = prefix.rstrip("/") + "/" + path.lstrip("/")
            for method in getattr(route, "methods", ()) or ():
                key = f"{method.upper()} {path}"
                routes.setdefault(key, set()).add(module)

    visit(getattr(app, "routes", ()))
    return routes


def t02_route_module_issues(
    assignments: object, runtime_routes: dict[str, set[str]],
) -> list[str]:
    """Require each I owner module to match its live method/path handler."""
    if not isinstance(assignments, list):
        return ["t02_runtime_route_assignment_missing"]
    operation_by_id = t02_expected_operation_by_id()
    issues: list[str] = []
    for assignment in assignments:
        if not isinstance(assignment, dict) or assignment.get("denominator") != "I":
            continue
        item_id = assignment.get("id")
        operation = operation_by_id.get(item_id) if isinstance(item_id, str) else None
        if operation is None:
            issues.append("t02_runtime_route_operation_missing")
            continue
        modules = runtime_routes.get(operation, set())
        if len(modules) != 1:
            issues.append("t02_runtime_route_handler_ambiguous_or_missing")
            continue
        actual_module = next(iter(modules))
        if assignment.get("module") != actual_module:
            issues.append("t02_runtime_route_module_mismatch")
        expected_owner = (
            "T03" if actual_module in T02_I_T03_MODULES
            else "T04" if actual_module in T02_I_T04_MODULES
            else "T05"
        )
        if assignment.get("owner") != expected_owner:
            issues.append("t02_runtime_route_owner_mismatch")
    return issues


def t02_expected_flow_ids() -> set[str]:
    try:
        text = (CHANGE_ROOT / "REQUIREMENT.md").read_text(encoding="utf-8")
        appendix = text.split("### 附录 C", 1)[1].split("### 附录 D", 1)[0]
    except (OSError, UnicodeError, IndexError):
        return set()
    return set(re.findall(r"\bI-\d+\b", appendix))


def current_t01_local_binding() -> dict[str, object]:
    """Read the one W0 batch and bind its public code ID and private final HEAD."""
    index_path = EVIDENCE_ROOT / "01-env.md"
    manifest_path = EVIDENCE_ROOT / "T01" / "local-runtime" / "originals.manifest.json"
    text = index_path.read_text(encoding="utf-8")
    batches = re.findall(
        r"- 批次：`([A-Za-z0-9_-]+)`；代码内容标识：`sha256:([0-9a-f]{64})`。", text
    )
    schemas = re.findall(r"隔离 schema `([A-Za-z0-9_]+)`", text)
    sources = re.findall(
        r"授权来源：评论 `([0-9a-f-]{36})`；原文 SHA-256：`([0-9a-f]{64})`", text
    )
    if (len(batches) != 1 or len(schemas) != 1 or len(sources) != 1
            or "W0 evidence checks: PASS" not in text):
        raise ValueError("T01 current W0 index is missing or ambiguous")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    batch_id, code_tree_sha256 = batches[0]
    source_id, source_sha256 = sources[0]
    code_tree = subprocess.check_output(
        ["git", "ls-tree", "-r", "HEAD", "--", "backend", "frontend", "scripts", ".gitignore"],
        cwd=ROOT,
    )
    actual_code_tree_sha256 = hashlib.sha256(code_tree).hexdigest()
    current_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    source = manifest.get("source")
    entries = manifest.get("originals")
    if (not batch_id.startswith(f"T01-w0-{code_tree_sha256[:12]}-")
            or code_tree_sha256 != actual_code_tree_sha256
            or (source_id, source_sha256) != (
                LOCAL_T01_AUTHORIZATION_SOURCE_ID, LOCAL_T01_AUTHORIZATION_SOURCE_SHA256
            )
            or not isinstance(source, str)
            or hashlib.sha256(source.encode("utf-8")).hexdigest() != source_sha256
            or manifest.get("authorization_source_id") != source_id
            or manifest.get("authorization_source_sha256") != source_sha256
            or manifest.get("code_tree_sha256") != code_tree_sha256
            or manifest.get("batch_id") != batch_id
            or manifest.get("schema") != schemas[0]
            or manifest.get("port") != 3307
            or "127.0.0.1:3307" not in manifest.get("authorization_basis", "")
            or "isolated schema" not in manifest.get("authorization_basis", "")
            or manifest.get("sha") != current_sha
            or not isinstance(entries, list) or not entries):
        raise ValueError("T01 current W0 manifest does not bind this checkout")
    base = EVIDENCE_ROOT / "T01"
    listed: dict[str, tuple[int, str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("T01 current W0 original manifest is invalid")
        relative, size, digest = entry.get("path"), entry.get("bytes"), entry.get("sha256")
        if (not isinstance(relative, str) or Path(relative).is_absolute()
                or ".." in Path(relative).parts or relative in listed
                or not isinstance(size, int) or isinstance(size, bool) or size < 0
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise ValueError("T01 current W0 original manifest entry is invalid")
        listed[relative] = (size, digest)
    actual: dict[str, Path] = {}
    for root in (base / "raw", base / "local-runtime"):
        if root.is_symlink() or not root.is_dir():
            raise ValueError("T01 current W0 original directory is missing or unsafe")
        for path in root.rglob("*"):
            if path.is_symlink():
                raise ValueError("T01 current W0 original path is unsafe")
            if (path.is_file() and path != manifest_path
                    and not (root == base / "local-runtime"
                             and path.relative_to(root).parts[0] in T01_RUNTIME_ASSET_DIRS)):
                actual[path.relative_to(base).as_posix()] = path
    if set(actual) != set(listed):
        raise ValueError("T01 current W0 original set differs from its manifest")
    for relative, path in actual.items():
        content = path.read_bytes()
        if len(content) != listed[relative][0] or hashlib.sha256(content).hexdigest() != listed[relative][1]:
            raise ValueError("T01 current W0 original hash does not match its manifest")
    return {
        "batch_id": batch_id, "schema": schemas[0], "port": 3307,
        "sha": current_sha, "code_tree_sha256": code_tree_sha256,
    }


def t02_local_closure_issues(manifest: object, index_text: str = "") -> list[str]:
    """Fail closed unless local MySQL, API, browser and denominator sets align."""
    issues: list[str] = []
    if not isinstance(manifest, dict):
        return ["t02_local_manifest_invalid"]
    if manifest.get("environment") != "local substitute":
        issues.append("t02_local_environment_not_declared")
    try:
        t01_binding = current_t01_local_binding()
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, subprocess.SubprocessError):
        t01_binding = None
    if (t01_binding is None or manifest.get("database") != t01_binding.get("schema")
            or manifest.get("database_port") != t01_binding.get("port")
            or manifest.get("t01_batch_id") != t01_binding.get("batch_id")
            or manifest.get("service_sha") != t01_binding.get("sha")):
        issues.append("t02_local_mysql_schema_mismatch")
    umbrella = manifest.get("batch_id")
    if not isinstance(umbrella, str) or not umbrella.strip():
        issues.append("t02_batch_id_missing")
    probes = manifest.get("probes")
    if not isinstance(probes, dict):
        issues.append("t02_local_probe_evidence_missing")
        probes = {}
    for name in ("mysql", "api", "browser"):
        probe = probes.get(name)
        if not isinstance(probe, dict):
            issues.append(f"t02_{name}_probe_evidence_missing")
            continue
        if probe.get("batch_id") != umbrella:
            issues.append(f"t02_{name}_probe_wrong_batch")
        if probe.get("status") != "PASS" or probe.get("exit_code") != 0:
            issues.append(f"t02_{name}_probe_not_passed")
        if not isinstance(probe.get("output_index"), list) or not probe["output_index"]:
            issues.append(f"t02_{name}_probe_output_missing")
    if manifest.get("remote_environment") != "NOT_VERIFIED":
        issues.append("t02_remote_environment_must_remain_not_verified")
    if "remote_environment=NOT_VERIFIED" not in index_text:
        issues.append("t02_remote_not_verified_missing_from_public_index")

    expected = t02_expected_ids()
    declared = manifest.get("denominator_ids")
    if not expected or not isinstance(declared, dict):
        issues.append("t02_denominator_sets_missing")
    else:
        for kind in ("I", "B", "C"):
            values = declared.get(kind)
            if (not isinstance(values, list)
                    or any(not isinstance(value, str) for value in values)
                    or len(values) != len(set(values))
                    or set(values) != expected[kind]):
                issues.append(f"t02_{kind.lower()}_denominator_set_mismatch")
    flow_ids = t02_expected_flow_ids()
    counts = manifest.get("counts")
    if (not flow_ids or not isinstance(counts, dict)
            or counts.get("I") != len(expected.get("I", set()))
            or counts.get("I_flow") != len(flow_ids)
            or counts.get("I_standalone") != len(expected.get("I", set()) - flow_ids)
            or counts.get("B") != len(expected.get("B", set()))
            or counts.get("C") != len(expected.get("C", set()))
            or counts.get("C_unique_flow_I_refs") != len(flow_ids)):
        issues.append("t02_denominator_count_reconciliation_mismatch")

    live_operations = manifest.get("live_api_operations")
    if (not isinstance(live_operations, list)
            or any(not isinstance(value, str) for value in live_operations)
            or len(live_operations) != len(set(live_operations))
            or set(live_operations) != t02_expected_operations()):
        issues.append("t02_live_api_operation_set_mismatch")

    assignments = manifest.get("assignments")
    if not isinstance(assignments, list):
        issues.append("t02_unique_owner_assignments_missing")
        assignments = []
    seen: dict[str, int] = Counter()
    for assignment in assignments:
        if not isinstance(assignment, dict):
            issues.append("t02_assignment_invalid")
            continue
        item_id = assignment.get("id")
        kind = assignment.get("denominator")
        if not isinstance(item_id, str) or kind not in {"I", "B", "C"}:
            issues.append("t02_assignment_invalid")
            continue
        seen[item_id] += 1
        owner = assignment.get("owner")
        page_id = assignment.get("page_id")
        module = assignment.get("module")
        expected_owner = "T09" if kind == "C" else None
        if kind == "B" and isinstance(page_id, str):
            try:
                page_number = int(page_id.removeprefix("P-"))
                expected_owner = "T06" if page_number <= 13 else "T07" if page_number <= 27 else "T08"
            except ValueError:
                pass
        if kind == "I":
            expected_owner = "T03" if module in T02_I_T03_MODULES else "T04" if module in T02_I_T04_MODULES else "T05"
        if owner != expected_owner:
            issues.append("t02_unique_owner_mapping_invalid")
        if not isinstance(assignment.get("use_case_file"), str) or not assignment["use_case_file"].strip():
            issues.append("t02_use_case_file_missing")
        if not isinstance(assignment.get("batch_id"), str) or not assignment["batch_id"].strip():
            issues.append("t02_assignment_batch_missing")
        if kind == "I" and not isinstance(module, str):
            issues.append("t02_runtime_route_module_missing")
        expected_cases = {
            "T03": "backend/tests/test_acceptance_03.py",
            "T04": "backend/tests/test_acceptance_04.py",
            "T05": "backend/tests/test_acceptance_05.py",
            "T06": "scripts/e2e/cases/06-run.mjs",
            "T07": "scripts/e2e/cases/07-run.mjs",
            "T08": "scripts/e2e/cases/08-run.mjs",
            "T09": "scripts/e2e/cases/09-run.mjs",
        }
        if expected_owner in expected_cases and assignment.get("use_case_file") != expected_cases[expected_owner]:
            issues.append("t02_use_case_owner_mapping_invalid")
    if expected:
        expected_all = set().union(*expected.values())
        if set(seen) != expected_all:
            issues.append("t02_assignment_id_set_mismatch")
        if any(count != 1 for count in seen.values()):
            issues.append("t02_duplicate_owner_assignment")
    issues.extend(t02_route_module_issues(assignments, t02_runtime_route_modules()))
    return issues


def validate_t02_local_closure(manifest: object, raw_root: Path, index_path: Path) -> int:
    try:
        index_text = index_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        index_text = ""
    issues = t02_local_closure_issues(manifest, index_text)
    if isinstance(manifest, dict):
        for name, probe in (manifest.get("probes") or {}).items():
            if not isinstance(probe, dict):
                continue
            for reference in probe.get("output_index", []):
                if not isinstance(reference, str):
                    issues.append(f"t02_{name}_probe_output_reference_invalid")
                    continue
                relative = Path(reference)
                if relative.is_absolute() or ".." in relative.parts:
                    issues.append(f"t02_{name}_probe_output_path_invalid")
                    continue
                output = raw_root / relative
                try:
                    text = output.read_text(encoding="utf-8")
                except (OSError, UnicodeError):
                    issues.append(f"t02_{name}_probe_output_missing")
                    continue
                if manifest.get("batch_id") not in text or name not in text:
                    issues.append(f"t02_{name}_probe_output_wrong_batch")
    for issue in issues:
        report(raw_root / "batches.json", issue)
    return len(issues)


def validate_task_batches(task: str, raw_root: Path, index_path: Path) -> int:
    """Fail closed unless each downstream task batch is linked to its evidence."""
    failures = 0
    manifest_path = raw_root / "batches.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        report(manifest_path, "task_batch_manifest_missing")
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        index = index_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError):
        report(manifest_path, "task_batch_manifest_unreadable")
        return 1
    batches = manifest.get("batches") if isinstance(manifest, dict) else None
    expected_ids = manifest.get("expected_ids") if isinstance(manifest, dict) else None
    expected_batches = manifest.get("expected_batches") if isinstance(manifest, dict) else None
    if not isinstance(batches, list) or not batches:
        report(manifest_path, "task_batches_required")
        return 1
    if (not isinstance(expected_ids, list) or not expected_ids
            or any(not isinstance(item, str) or not item.strip() for item in expected_ids)
            or len(set(expected_ids)) != len(expected_ids)):
        report(manifest_path, "task_expected_id_set_invalid")
        failures += 1
        expected_ids = []
    if (not isinstance(expected_batches, list) or not expected_batches
            or any(not isinstance(item, str) or not item.strip() for item in expected_batches)
            or len(set(expected_batches)) != len(expected_batches)):
        report(manifest_path, "task_expected_batch_set_invalid")
        failures += 1
        expected_batches = []
    task_ids = set(expected_ids)
    if task in {"T03", "T04", "T05", "T06", "T07", "T08", "T09", "T11"}:
        denominator = EVIDENCE_ROOT / "02-denominator.md"
        try:
            lines = denominator.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            report(denominator, "task_denominator_missing_or_unreadable")
            failures += 1
            lines = []
        id_pattern = re.compile(r"\b(?:I-\d{3}|B-\d{3}|C\d+\.\d+)\b")
        owned_ids: set[str] = set()
        all_ids: set[str] = set()
        for line in lines:
            found = set(id_pattern.findall(line))
            all_ids.update(found)
            if task == "T11":
                owned_ids.update(found)
            elif re.search(rf"\b{task}\b", line):
                prefixes = {"T03": "I-", "T04": "I-", "T05": "I-",
                            "T06": "B-", "T07": "B-", "T08": "B-", "T09": "C"}
                owned_ids.update(item for item in found if item.startswith(prefixes[task]))
        if not task_ids or task_ids != (all_ids if task == "T11" else owned_ids):
            report(manifest_path, "task_expected_ids_do_not_match_frozen_denominator")
            failures += 1
    if f"raw/{manifest_path.relative_to(raw_root).as_posix()}" not in index:
        report(index_path, "task_batch_manifest_not_indexed")
        failures += 1
    seen_batches: set[str] = set()
    seen_ids: list[str] = []
    batch_ids: dict[str, set[str]] = {}
    required = {"batch_id", "ids", "command", "exit_code", "status", "output_index"}
    for batch in batches:
        if not isinstance(batch, dict) or not required.issubset(batch):
            report(manifest_path, "task_batch_fields_incomplete")
            failures += 1
            continue
        batch_id, ids = batch["batch_id"], batch["ids"]
        if not isinstance(batch_id, str) or not batch_id.strip() or batch_id in seen_batches:
            report(manifest_path, "task_batch_id_missing_or_duplicate")
            failures += 1
            continue
        seen_batches.add(batch_id)
        batch_ids[batch_id] = set(ids) if isinstance(ids, list) else set()
        limit = 10000 if task == "T11" else 5
        if (not isinstance(ids, list) or not ids or len(ids) > limit
                or any(not isinstance(item, str) or not item.strip() for item in ids)
                or len(set(ids)) != len(ids)):
            report(manifest_path, "task_batch_id_set_invalid")
            failures += 1
            continue
        seen_ids.extend(ids)
        command, exit_code, status = batch["command"], batch["exit_code"], batch["status"]
        if not isinstance(command, str) or not command.strip():
            report(manifest_path, "task_batch_command_missing")
            failures += 1
        if status not in {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}:
            report(manifest_path, "task_batch_status_invalid")
            failures += 1
        if status == "NOT_RUN":
            if exit_code is not None or not str(batch.get("reason", "")).strip():
                report(manifest_path, "task_not_run_reason_or_exit_invalid")
                failures += 1
        elif not isinstance(exit_code, int) or isinstance(exit_code, bool):
            report(manifest_path, "task_batch_exit_code_invalid")
            failures += 1
        elif status == "PASS" and exit_code != 0:
            report(manifest_path, "task_pass_has_nonzero_exit")
            failures += 1
        elif status != "PASS" and (exit_code == 0 or not str(batch.get("reason", "")).strip()):
            report(manifest_path, "task_failed_batch_reason_or_exit_invalid")
            failures += 1
        if status != "PASS":
            report(manifest_path, "task_batch_not_passed")
            failures += 1
        refs = batch["output_index"]
        if not isinstance(refs, list) or not refs:
            report(manifest_path, "task_batch_output_index_missing")
            failures += 1
            continue
        if not isinstance(batch.get("command"), str):
            continue
        for reference in refs:
            if not isinstance(reference, str):
                report(manifest_path, "task_batch_output_reference_invalid")
                failures += 1
                continue
            relative = Path(reference)
            if relative.is_absolute() or ".." in relative.parts:
                report(manifest_path, "task_batch_output_path_invalid")
                failures += 1
                continue
            path = raw_root / relative
            try:
                output = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                report(path, "task_batch_output_missing_or_unreadable")
                failures += 1
                continue
            expected_exit = "null" if exit_code is None else str(exit_code)
            if (f"raw/{relative.as_posix()}" not in index or batch_id not in output
                    or command not in output or f"exit_code={expected_exit}" not in output
                    or any(item not in output for item in ids)):
                report(path, "task_batch_command_id_exit_output_not_correlated")
                failures += 1
    if sorted(seen_ids) != sorted(expected_ids):
        report(manifest_path, "task_batch_ids_do_not_match_expected_set")
        failures += 1
    if sorted(seen_batches) != sorted(expected_batches):
        report(manifest_path, "task_batch_ids_do_not_match_expected_batch_set")
        failures += 1
    if len(seen_ids) != len(set(seen_ids)):
        report(manifest_path, "task_batch_id_assigned_more_than_once")
        failures += 1

    cases = manifest.get("cases") if isinstance(manifest, dict) else None
    if not isinstance(cases, dict) or set(cases) != task_ids:
        report(manifest_path, "task_per_id_results_missing_or_extra")
        failures += 1
        cases = cases if isinstance(cases, dict) else {}
    required_layers = {
        "T03": {"request", "response", "database_before", "database_after", "request_log", "identity"},
        "T04": {"request", "response", "database_before", "database_after", "request_log", "identity"},
        "T05": {"request", "response", "database_before", "database_after", "request_log", "identity"},
        "T06": {"interaction", "feedback", "network", "screenshot", "accessibility", "request_log", "computed_style", "contrast"},
        "T07": {"interaction", "feedback", "network", "screenshot", "accessibility", "request_log", "computed_style", "contrast"},
        "T08": {"interaction", "feedback", "network", "screenshot", "accessibility", "request_log", "computed_style", "contrast"},
        "T09": {"operation", "b_chain", "i_chain", "project_id", "task_id", "dependency", "request_log"},
        "T10": {"npm_source", "lock", "audit", "failure_injection_test", "failure_injection_build", "typecheck", "lint", "test", "ci"},
        "T11": {"backend", "frontend", "shared_e2e", "ac_reconciliation", "test_report", "uat_report", "id_reconciliation", "raw_scan", "cleanup"},
    }[task]
    for item_id in task_ids:
        case = cases.get(item_id)
        if not isinstance(case, dict) or not {"status", "batch_id", "evidence"}.issubset(case):
            report(manifest_path, "task_per_id_result_fields_incomplete")
            failures += 1
            continue
        status, batch_id, evidence = case["status"], case["batch_id"], case["evidence"]
        if status not in {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}:
            report(manifest_path, "task_per_id_status_invalid")
            failures += 1
        if status != "PASS":
            if not str(case.get("reason", "")).strip():
                report(manifest_path, "task_per_id_failure_reason_missing")
            report(manifest_path, "task_per_id_not_passed")
            failures += 1
        if batch_id not in batch_ids or item_id not in batch_ids.get(batch_id, set()):
            report(manifest_path, "task_per_id_batch_link_invalid")
            failures += 1
        if not isinstance(evidence, dict) or not required_layers.issubset(evidence):
            report(manifest_path, "task_per_id_evidence_layers_incomplete")
            failures += 1
            continue
        for layer in required_layers:
            value = evidence[layer]
            if isinstance(value, dict) and set(value) == {"not_applicable"} and str(value["not_applicable"]).strip():
                continue
            refs = value if isinstance(value, list) else [value]
            if not refs or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
                report(manifest_path, "task_per_id_evidence_reference_invalid")
                failures += 1
                continue
            for reference in refs:
                relative = Path(reference)
                if relative.is_absolute() or ".." in relative.parts:
                    report(manifest_path, "task_per_id_evidence_path_invalid")
                    failures += 1
                    continue
                path = raw_root / relative
                try:
                    content = path.read_text(encoding="utf-8")
                except (OSError, UnicodeError):
                    report(path, "task_per_id_evidence_missing_or_unreadable")
                    failures += 1
                    continue
                if f"raw/{relative.as_posix()}" not in index or item_id not in content:
                    report(path, "task_per_id_evidence_not_correlated")
                    failures += 1
    return failures


def scan_t01_manifest(path: Path) -> bool:
    """Scan a manifest's approval basis as provenance, after binding it to the approved ruling."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        report(path, "unscannable_t01_manifest")
        return False
    if not isinstance(document, dict):
        report(path, "unscannable_t01_manifest")
        return False
    source = document.get("source")
    authorization = document.get("authorization_basis")
    if (not isinstance(source, str)
            or hashlib.sha256(source.encode("utf-8")).hexdigest() != LOCAL_T01_AUTHORIZATION_SOURCE_SHA256
            or document.get("authorization_source_id") != "01a1b6d4-af3f-7162-af89-de9077307076"
            or document.get("authorization_source_sha256") != LOCAL_T01_AUTHORIZATION_SOURCE_SHA256
            or not isinstance(authorization, str)
            or "isolated MySQL" not in authorization
            or "127.0.0.1:3307" not in authorization):
        report(path, "t01_manifest_authorization_basis_invalid")
        return False
    # The approval's field name describes provenance, not an Authorization
    # header or bearer credential. Keep scanning its value and every other
    # manifest field while renaming only this verified field for the scanner.
    document["approval_provenance"] = document.pop("authorization_basis")
    categories = sensitive_categories(json.dumps(document, ensure_ascii=False))
    for category in sorted(categories):
        report(path, f"possible_{category}")
    return not categories


def scan_t01_w0() -> int:
    """Validate only W0 artifacts; later login, browser, and batch evidence is out of scope."""
    raw_root = EVIDENCE_ROOT / "T01" / "raw"
    local_root = EVIDENCE_ROOT / "T01" / "local-runtime"
    index_path = EVIDENCE_ROOT / "01-env.md"
    failures = 0
    try:
        index = index_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        report(index_path, "unreadable_t01_index")
        return 1

    for path in (raw_root, local_root):
        if path.is_symlink() or not path.is_dir():
            report(path, "t01_restricted_directory_missing_or_unsafe")
            failures += 1
        elif not check_permissions(path, True):
            failures += 1

    expected_ignores = (
        EVIDENCE_ROOT / "T01" / "raw" / "nested" / "probe.txt",
        EVIDENCE_ROOT / "T01" / "local-runtime" / "nested" / "probe.txt",
        EVIDENCE_ROOT / "T02-1" / "raw" / "nested" / "probe.txt",
        EVIDENCE_ROOT / "T02" / "raw" / "browser" / "nested" / "probe.txt",
    )
    for sample in expected_ignores:
        result = subprocess.run(
            ["git", "check-ignore", "--quiet", "--", sample.as_posix()],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
        if result.returncode != 0:
            report(sample, "t01_restricted_evidence_not_ignored")
            failures += 1

    # Tool distributions, GPG keyring state, and the isolated MySQL datadir are
    # private execution dependencies, not captured raw evidence. Keep them
    # inside the ignored runtime tree, but do not parse binary assets as evidence.
    all_files: list[Path] = []
    for root in (raw_root, local_root):
        if not root.is_dir() or root.is_symlink():
            continue
        for path in root.rglob("*"):
            if path.is_symlink():
                report(path, "t01_restricted_evidence_symlink")
                failures += 1
            elif path.is_dir():
                if not check_permissions(path, True):
                    failures += 1
            elif path.is_file():
                if root == local_root and path.relative_to(local_root).parts[0] in T01_RUNTIME_ASSET_DIRS:
                    continue
                all_files.append(path)
                if tracked(path):
                    report(path, "t01_restricted_evidence_is_tracked")
                    failures += 1
                if not check_permissions(path, False):
                    failures += 1
                    continue
                if path.suffix.lower() not in {".txt", ".json", ".jsonl", ".log", ".md"}:
                    report(path, "t01_unsupported_or_unscannable_evidence_format")
                    failures += 1
                    continue
                if path == local_root / "originals.manifest.json":
                    scan_ok = scan_t01_manifest(path)
                else:
                    scan_ok = scan_text(path)
                if not scan_ok:
                    failures += 1

    # A separately stored, private manifest is the integrity authority for
    # restored/recollected W0 originals.  It is deliberately outside raw/ and
    # excludes itself from the enumerated original set.
    manifest_path = local_root / "originals.manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = manifest["originals"]
        source = manifest.get("source")
        authorization = manifest.get("authorization_basis")
        authorization_hash = manifest.get("authorization_source_sha256")
        port_match = re.search(r"隔离 MySQL：`127\.0\.0\.1:(\d+)`；schema：`(wda_t01_[A-Za-z0-9_]+)`", index)
        batch_match = re.search(r"- 批次：`([A-Za-z0-9_-]+)`；代码内容标识：`sha256:([0-9a-f]{64})`。", index)
        source_id = manifest.get("authorization_source_id")
        source_sha = hashlib.sha256(source.encode("utf-8")).hexdigest() if isinstance(source, str) else ""
        current_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        if (not isinstance(source, str) or not source.strip()
                or not isinstance(authorization, str)
                or port_match is None or batch_match is None
                or f"127.0.0.1:{port_match.group(1)}" not in authorization
                or "isolated MySQL" not in authorization
                or source_id != "01a1b6d4-af3f-7162-af89-de9077307076"
                or authorization_hash != LOCAL_T01_AUTHORIZATION_SOURCE_SHA256
                or source_sha != authorization_hash
                or manifest.get("port") != int(port_match.group(1))
                or manifest.get("schema") != port_match.group(2)
                or manifest.get("batch_id") != batch_match.group(1)
                or manifest.get("code_tree_sha256") != batch_match.group(2)
                or manifest.get("sha") != current_sha):
            report(manifest_path, "t01_original_manifest_source_or_authorization_missing")
            failures += 1
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        report(manifest_path, "t01_independent_original_manifest_missing_or_invalid")
        failures += 1
        entries = []
    if not isinstance(entries, list):
        report(manifest_path, "t01_independent_original_manifest_entries_invalid")
        failures += 1
        entries = []
    listed: dict[str, tuple[int, str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            report(manifest_path, "t01_independent_original_manifest_entry_invalid")
            failures += 1
            continue
        relative = entry.get("path")
        size = entry.get("bytes")
        digest = entry.get("sha256")
        if (not isinstance(relative, str) or Path(relative).is_absolute()
                or ".." in Path(relative).parts or relative in listed
                or not isinstance(size, int) or isinstance(size, bool) or size < 0
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            report(manifest_path, "t01_independent_original_manifest_entry_invalid")
            failures += 1
            continue
        listed[relative] = (size, digest)
    actual: dict[str, Path] = {}
    for root in (raw_root, local_root):
        if root.is_dir() and not root.is_symlink():
            for path in root.rglob("*"):
                if (root == local_root and path.relative_to(local_root).parts
                        and path.relative_to(local_root).parts[0] in T01_RUNTIME_ASSET_DIRS):
                    continue
                if path.is_file() and path != manifest_path:
                    actual[path.relative_to(EVIDENCE_ROOT / "T01").as_posix()] = path
    for relative in sorted(set(listed) - set(actual)):
        report(manifest_path, "t01_original_manifest_item_missing")
        failures += 1
    for relative in sorted(set(actual) - set(listed)):
        report(actual[relative], "t01_original_not_in_independent_manifest")
        failures += 1
    for relative in sorted(set(actual) & set(listed)):
        path = actual[relative]
        expected_size, expected_digest = listed[relative]
        try:
            content = path.read_bytes()
        except OSError:
            report(path, "t01_original_unreadable_for_integrity_check")
            failures += 1
            continue
        if len(content) != expected_size:
            report(path, "t01_original_byte_count_mismatch")
            failures += 1
        if hashlib.sha256(content).hexdigest() != expected_digest:
            report(path, "t01_original_sha256_mismatch")
            failures += 1

    for path in all_files:
        relative = path.relative_to(EVIDENCE_ROOT / "T01").as_posix()
        if f"{relative}" not in index:
            report(index_path, "t01_raw_evidence_not_indexed")
            failures += 1

    if manifest_path.is_file() and "local-runtime/originals.manifest.json" not in index:
        report(index_path, "t01_independent_original_manifest_not_indexed")
        failures += 1

    batch_match = re.search(r"- 批次：`([A-Za-z0-9_-]+)`；代码内容标识：`sha256:([0-9a-f]{64})`。", index)
    port_match = re.search(r"隔离 MySQL：`127\.0\.0\.1:(\d+)`；schema：`(wda_t01_[A-Za-z0-9_]+)`", index)
    required_markers = (
        "mysql-read.txt", "mysql-write-denied.txt",
        "service-health.txt", "service-attribution.txt",
        "local-runtime/audit.log", "local-runtime/permission-check.txt",
        "W1a locked", "NOT_VERIFIED", "保留期限：NOT_VERIFIED",
    )
    if batch_match is None or port_match is None:
        report(index_path, "t01_current_batch_or_local_mysql_binding_missing")
        failures += 1
        batch_id = ""
        schema = ""
        port = ""
    else:
        batch_id, _, port, schema = batch_match.group(1), batch_match.group(2), port_match.group(1), port_match.group(2)
    required_markers = (*required_markers, batch_id)
    for marker in required_markers:
        if marker not in index:
            report(index_path, "t01_w0_evidence_marker_missing")
            failures += 1

    read_output = raw_root / "mysql-read.txt"
    denied_output = raw_root / "mysql-write-denied.txt"
    health_output = raw_root / "service-health.txt"
    attribution_output = raw_root / "service-attribution.txt"
    try:
        read_text = read_output.read_text(encoding="utf-8")
        denied_text = denied_output.read_text(encoding="utf-8")
        health_text = health_output.read_text(encoding="utf-8")
        attribution_text = attribution_output.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        report(raw_root, "t01_required_probe_output_missing")
        return failures + 1
    if (not re.search(r"CURRENT_USER\(\)=wda_t01_ro_[^@\n]+@", read_text)
            or f"DATABASE()={schema}" not in read_text
            or f"@@port={port}" not in read_text
            or "marker=synthetic" not in read_text):
        report(read_output, "t01_mysql_read_probe_not_correlated")
        failures += 1
    if "error_code=1142" not in denied_text:
        report(denied_output, "t01_mysql_write_denial_not_proven")
        failures += 1
    if (f"batch={batch_id}" not in health_text
            or "exit_code=0" not in health_text
            or "http_status=200" not in health_text
            or "body=" not in health_text):
        report(health_output, "t01_same_sha_health_probe_not_passed")
        failures += 1
    if (f"batch={batch_id}" not in attribution_text
            or "cwd=" not in attribution_text
            or "sha=" not in attribution_text
            or "database=" not in attribution_text
            or "service_db_session=" not in attribution_text):
        report(attribution_output, "t01_service_database_association_missing")
        failures += 1

    local_log = local_root / "audit.log"
    try:
        log_text = local_log.read_text(encoding="utf-8")
        permission_text = (local_root / "permission-check.txt").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        report(local_root, "t01_local_log_probe_missing")
        return failures + 1
    if (batch_id not in log_text
            or "readable=true writable=false exit=0" not in permission_text):
        report(local_root, "t01_local_log_readonly_probe_not_correlated")
        failures += 1

    print("T01 W0 local MySQL and service evidence: PASS" if failures == 0
          else "T01 W0 local evidence: BLOCKED")
    if ("W0 evidence checks: PASS" not in index
            or "W0 MySQL read probe: PASS" not in index
            or "W0 MySQL write denial: PASS" not in index
            or "W0 local log read-only probe: PASS" not in index):
        report(index_path, "t01_w0_prerequisites_not_all_passed")
        failures += 1
    if failures:
        print(f"T01 W0 evidence check blocked: {failures} issue(s); values were not emitted.")
        return 1
    print("T01 W0 evidence check passed: only W0 evidence was evaluated.")
    return 0


def scan_task(task: str) -> int:
    if task == "T01":
        return scan_t01_w0()
    raw_root = EVIDENCE_ROOT / task / "raw"
    public_records = PUBLIC_RECORDS[task]
    failures = reject_protected_paths_in_index()
    if task == "T01":
        failures += check_evidence_ignore_rules()
    if raw_root.is_symlink():
        report(raw_root, "raw_evidence_path_must_not_be_a_symlink")
        failures += 1
    elif not raw_root.is_dir():
        report(raw_root, "raw_evidence_directory_missing")
        failures += 1
    elif not check_permissions(raw_root, True):
        failures += 1

    files = [p for p in raw_root.rglob("*") if p.is_file()] if raw_root.is_dir() else []
    directories = [p for p in raw_root.rglob("*") if p.is_dir()] if raw_root.is_dir() else []
    for directory in directories:
        if directory.is_symlink():
            report(directory, "raw_evidence_path_must_not_be_a_symlink")
            failures += 1
        elif not check_permissions(directory, True):
            failures += 1

    found_groups = {group: set() for group in REQUIRED_GROUPS}
    for path in files:
        if path.is_symlink():
            report(path, "raw_evidence_path_must_not_be_a_symlink")
            failures += 1
            continue
        if tracked(path):
            report(path, "raw_evidence_is_tracked_publicly")
            failures += 1
        if not check_permissions(path, False):
            failures += 1
            continue
        ext = path.suffix.lower().lstrip(".")
        group = next((name for name, extensions in REQUIRED_GROUPS.items() if ext in extensions), None)
        if group is None:
            report(path, "unsupported_or_unscannable_raw_evidence_format")
            failures += 1
            # Still attempt a text scan so an unknown extension cannot hide a
            # readable secret. The unsupported format remains a hard failure.
            if not scan_text(path):
                failures += 1
            continue
        found_groups[group].add(ext)
        is_image = ext in {"png", "jpg", "jpeg", "webp"}
        ok = scan_har(path) if ext == "har" else scan_image(path) if is_image else scan_text(path)
        if not ok:
            failures += 1

    # Every task keeps the same evidence layers in its own restricted raw directory.
    for group, found in found_groups.items():
        if group == "network_har":
            missing = {"har", "json"} - found
            if missing:
                report(raw_root, "network_and_har_evidence_required")
                failures += 1
        elif not found:
            report(raw_root, f"{group}_evidence_missing")
            failures += 1

    for public_path in public_records:
        if public_path.is_symlink() or not public_path.is_file():
            report(public_path, "public_redacted_index_missing")
            failures += 1
        elif not scan_text(public_path):
            failures += 1

    local_substitute_ok = False
    authoritative_ok = False
    t01_index_path = public_records[0] if task == "T01" and len(public_records) == 1 else None
    t01_index = ""
    if t01_index_path is not None and t01_index_path.is_file():
        try:
            t01_index = t01_index_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            pass
    if task == "T01" and raw_root.is_dir() and len(public_records) == 1 and public_records[0].is_file():
        local_substitute_ok = validate_t01_local_substitute(raw_root, t01_index)
        t01_failures, authoritative_ok = validate_t01_index(raw_root, files, public_records[0])
        failures += t01_failures
    if task == "T02" and raw_root.is_dir() and len(public_records) == 1 and public_records[0].is_file():
        failures += validate_t02_batches(raw_root, public_records[0])
    if task not in {"T01", "T02"} and raw_root.is_dir():
        manifest_path = raw_root / "batches.json"
        if not manifest_path.is_file():
            report(manifest_path, "task_batch_manifest_missing")
            failures += 1
        else:
            failures += validate_task_batches(task, raw_root, public_records[0])

    if task == "T01":
        # The local substitute result and remote registration remain separate.
        if not authoritative_ok:
            report(raw_root / "probes.json", "t01_authoritative_environment_prerequisite_unverified")
            failures += 1
        print(
            "T01 local substitute: PASS" if local_substitute_ok
            else "T01 local substitute: BLOCKED"
        )
        print(
            "T01 authoritative prerequisite: PASS"
            if authoritative_ok
            else "T01 authoritative prerequisite: BLOCKED"
        )
    if failures:
        print(f"{task} evidence check blocked: {failures} issue(s); values were not emitted.")
        return 1
    print(f"{task} evidence check passed: raw evidence scanned; public index contains no detected sensitive data.")
    return 0


TASK_PREREQUISITES = {
    # T02 itself proves the approved local MySQL/API/browser closure. The
    # registered remote environment remains NOT_VERIFIED and is not a local gate.
    "T02": (),
    "T03": ("T02",),
    "T04": ("T02",),
    "T05": ("T02",),
    "T06": ("T02",),
    "T07": ("T02",),
    "T08": ("T02",),
    "T09": ("T02",),
    "T10": ("T02",),
    "T11": tuple(f"T{i:02d}" for i in range(2, 11)),
}


def scan_task_with_prerequisites(task: str) -> int:
    """A task cannot pass while any required upstream evidence is blocked."""
    failures = 0
    for prerequisite in TASK_PREREQUISITES.get(task, ()):
        if scan_task(prerequisite) != 0:
            report(EVIDENCE_ROOT / task, f"required_prerequisite_{prerequisite}_blocked")
            failures += 1
    if failures:
        print(f"{task} evidence check blocked: {failures} prerequisite(s) failed; values were not emitted.")
        return 1
    return scan_task(task)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=TASKS)
    args = parser.parse_args()
    return scan_task_with_prerequisites(args.task)


if __name__ == "__main__":
    raise SystemExit(main())
