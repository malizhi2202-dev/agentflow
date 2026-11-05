#!/usr/bin/env python3
"""Fail closed when task evidence is absent, exposed, or contains sensitive data."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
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
