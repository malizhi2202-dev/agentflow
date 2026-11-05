#!/usr/bin/env python3
"""Fail closed when task evidence is absent, exposed, or contains sensitive data."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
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

PATTERNS = (
    ("credential", re.compile(r'''(?i)(?:password|passwd|secret|api[_-]?key|client[_-]?secret)["']?\s*[=:]\s*["']?[^\s,;"'}]+''')),
    ("token", re.compile(r'''(?i)(?:bearer\s+[A-Za-z0-9._~+/=-]{8,}|(?:access|refresh|auth)[_-]?token["']?\s*[=:]\s*["']?[^\s,;"'}]{8,})''')),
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

    def inspect(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = re.sub(r"[- ]", "_", str(key).lower())
                if child not in (None, "", [], {}):
                    if normalized in credential_keys:
                        categories.add("credential")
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


def tracked(path: Path) -> bool:
    result = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", path.as_posix()],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def check_permissions(path: Path, is_dir: bool) -> bool:
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        report(path, "unreadable")
        return False
    allowed = 0o700 if is_dir else 0o600
    if mode & 0o077 or mode & 0o700 != allowed:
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
    try:
        result = subprocess.run(
            ["tesseract", str(path), "stdout"],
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


def validate_t01_index(raw_root: Path, files: list[Path], index_path: Path) -> int:
    try:
        index = index_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        report(index_path, "unreadable_t01_index")
        return 1

    failures = 0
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
        return failures + 1

    required_probes = {
        "registered_mysql_schema": "registered_mysql_schema_probe_unverified",
        "remote_synthetic_roles": "remote_synthetic_role_probe_unverified",
    }
    if not isinstance(probes, list):
        report(probe_manifest, "probe_manifest_entries_invalid")
        return failures + 1
    by_name = {p.get("name"): p for p in probes if isinstance(p, dict)}
    for name, category in required_probes.items():
        probe = by_name.get(name)
        valid = isinstance(probe, dict)
        if valid:
            batch_id = probe.get("batch_id")
            command = probe.get("command")
            output_index = probe.get("output_index")
            exit_code = probe.get("exit_code")
            status = probe.get("status")
            valid = (
                isinstance(batch_id, str) and bool(batch_id.strip()) and batch_id in index
                and isinstance(command, str) and bool(command.strip()) and command in index
                and isinstance(output_index, str) and output_index in index
                and not Path(output_index).is_absolute() and ".." not in Path(output_index).parts
                and (exit_code is None if status == "NOT_RUN" else isinstance(exit_code, int) and not isinstance(exit_code, bool))
                and status in {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}
            )
            output_path = raw_root / output_index if isinstance(output_index, str) else raw_root
            try:
                output = output_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                output = ""
                valid = False
            valid = valid and batch_id in output
            expected_exit = "null" if exit_code is None else str(exit_code)
            valid = valid and f"status={status}" in output and f"exit_code={expected_exit}" in output
            valid = valid and command in output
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

    metadata_path = raw_root / "network" / "live-login-page.json"
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        report(metadata_path, "unscannable_batch_metadata")
        return failures + 1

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

    return failures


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

    batches = manifest.get("batches") if isinstance(manifest, dict) else None
    if not isinstance(batches, list) or not batches:
        report(manifest_path, "t02_batches_required")
        return failures + 1
    seen: set[str] = set()
    required = {
        "batch_id", "ids", "identity", "resource_prefix", "browser_profile",
        "prerequisite_i", "command", "exit_code", "output_index", "status",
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
        if batch["status"] == "PASS" and batch["exit_code"] != 0:
            report(manifest_path, "t02_batch_pass_has_nonzero_exit")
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
    return failures


def scan_task(task: str) -> int:
    raw_root = EVIDENCE_ROOT / task / "raw"
    public_records = PUBLIC_RECORDS[task]
    failures = 0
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
        if not public_path.is_file():
            report(public_path, "public_redacted_index_missing")
            failures += 1
        elif not scan_text(public_path):
            failures += 1

    if task == "T01" and raw_root.is_dir() and len(public_records) == 1 and public_records[0].is_file():
        failures += validate_t01_index(raw_root, files, public_records[0])
    if task == "T02" and raw_root.is_dir() and len(public_records) == 1 and public_records[0].is_file():
        failures += validate_t02_batches(raw_root, public_records[0])

    if failures:
        print(f"{task} evidence check blocked: {failures} issue(s); values were not emitted.")
        return 1
    print(f"{task} evidence check passed: raw evidence scanned; public index contains no detected sensitive data.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=TASKS)
    args = parser.parse_args()
    return scan_task(args.task)


if __name__ == "__main__":
    raise SystemExit(main())
