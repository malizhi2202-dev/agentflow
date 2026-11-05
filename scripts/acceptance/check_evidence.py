#!/usr/bin/env python3
"""Fail closed when T01 raw evidence is absent, exposed, or contains sensitive data."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


CHANGE_ROOT = Path(".specs/web-delivery-acceptance")
EVIDENCE_ROOT = CHANGE_ROOT / "evidence"
RAW_ROOT = EVIDENCE_ROOT / "T01" / "raw"
PUBLIC_RECORD = EVIDENCE_ROOT / "01-env.md"

REQUIRED_GROUPS = {
    "network_har": {"har", "json"},
    "screenshots": {"png", "jpg", "jpeg", "webp"},
    "responses": {"txt", "json", "xml", "html"},
    "request_logs": {"log", "jsonl", "ndjson", "txt"},
}

PATTERNS = (
    ("credential", re.compile(r"(?i)(?:password|passwd|secret|api[_-]?key|client[_-]?secret)\s*[=:]\s*[^\s,;\"']+")),
    ("token", re.compile(r"(?i)(?:bearer\s+[A-Za-z0-9._~+/=-]{8,}|(?:access|refresh|auth)[_-]?token\s*[=:]\s*[^\s,;\"']{8,})")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("email", re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")),
    ("phone", re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)")),
)


def report(path: Path, category: str) -> None:
    # Deliberately report only a relative location and category, never matched text.
    print(f"BLOCKED {path.as_posix()}: {category}")


def sensitive_categories(text: str) -> set[str]:
    return {category for category, pattern in PATTERNS if pattern.search(text)}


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=("T01",))
    args = parser.parse_args()
    del args

    failures = 0
    if RAW_ROOT.is_symlink():
        report(RAW_ROOT, "raw_evidence_path_must_not_be_a_symlink")
        failures += 1
    elif not RAW_ROOT.is_dir():
        report(RAW_ROOT, "raw_evidence_directory_missing")
        failures += 1
    elif not check_permissions(RAW_ROOT, True):
        failures += 1

    files = [p for p in RAW_ROOT.rglob("*") if p.is_file()] if RAW_ROOT.is_dir() else []
    directories = [p for p in RAW_ROOT.rglob("*") if p.is_dir()] if RAW_ROOT.is_dir() else []
    for directory in directories:
        if directory.is_symlink():
            report(directory, "raw_evidence_path_must_not_be_a_symlink")
            failures += 1
        elif not check_permissions(directory, True):
            failures += 1
    for group, extensions in REQUIRED_GROUPS.items():
        matches = [p for p in files if p.suffix.lower().lstrip(".") in extensions]
        # Each category has its own required evidence, including both network and HAR data.
        if group == "network_har":
            if not any(p.suffix.lower() == ".har" for p in matches) or not any(
                p.suffix.lower() == ".json" for p in matches
            ):
                report(RAW_ROOT, "network_and_har_evidence_required")
                failures += 1
                continue
        elif not matches:
            report(RAW_ROOT, f"{group}_evidence_missing")
            failures += 1
            continue
        for path in matches:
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
            ext = path.suffix.lower()
            ok = scan_har(path) if ext == ".har" else scan_image(path) if ext in {".png", ".jpg", ".jpeg", ".webp"} else scan_text(path)
            if not ok:
                failures += 1

    # T01's declared write set has one public artifact. Keep the redacted index
    # in 01-env.md instead of requiring an undeclared standalone index file.
    for public_path in (PUBLIC_RECORD,):
        if not public_path.is_file():
            report(public_path, "public_redacted_index_missing")
            failures += 1
        elif not scan_text(public_path):
            failures += 1

    if failures:
        print(f"T01 evidence check blocked: {failures} issue(s); values were not emitted.")
        return 1
    print("T01 evidence check passed: raw evidence scanned; public index contains no detected sensitive data.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
