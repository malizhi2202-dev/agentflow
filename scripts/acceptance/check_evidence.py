#!/usr/bin/env python3
"""Fail-closed scanner and evidence ledger check for web acceptance tasks.

Raw captures belong only under evidence/raw with owner-only permissions. The
public evidence ledger stores sanitized command/output references, never raw
credentials or personal data. Diagnostics intentionally omit matched values.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / ".specs" / "web-delivery-acceptance" / "evidence"
RAW = EVIDENCE / "raw"
LEDGER = EVIDENCE / "01-env.md"

# Report only a category and location. Never include a matching value.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", re.I)),
    ("authorization_credential", re.compile(r"\b(?:authorization\s*:\s*(?:basic|bearer)|bearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.I)),
    ("credential_assignment", re.compile(r"\b(?:password|passwd|token|api[_-]?key|secret)\s*[=:]\s*['\"]?[^\s'\"`,;]{6,}", re.I)),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("email_address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("phone_number", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("cn_identity_number", re.compile(r"(?<![0-9A-Z])\d{17}[0-9Xx](?![0-9A-Z])")),
)
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
TEXT_SUFFIXES = {
    ".txt", ".log", ".json", ".har", ".html", ".htm", ".xml", ".csv",
    ".md", ".yaml", ".yml", ".http", ".ndjson", ".jsonl", ".js",
}


def scan_text(text: str, location: str, issues: list[str]) -> None:
    for category, pattern in PATTERNS:
        if pattern.search(text):
            issues.append(f"{location}: sensitive_data:{category}")


def scan_file(path: Path, issues: list[str]) -> None:
    suffix = path.suffix.lower()
    display = path.relative_to(ROOT).as_posix()
    if suffix in IMAGE_SUFFIXES:
        tesseract = shutil.which("tesseract")
        if not tesseract:
            issues.append(f"{display}: scan_unavailable:ocr_tool_missing")
            return
        try:
            result = subprocess.run(
                [tesseract, str(path), "stdout"], capture_output=True,
                text=True, timeout=60, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            issues.append(f"{display}: scan_unavailable:ocr_failed")
            return
        if result.returncode:
            issues.append(f"{display}: scan_unavailable:ocr_exit_{result.returncode}")
            return
        scan_text(result.stdout, display, issues)
    elif suffix in TEXT_SUFFIXES or not suffix:
        try:
            scan_text(path.read_text(encoding="utf-8"), display, issues)
        except (OSError, UnicodeError):
            issues.append(f"{display}: scan_unavailable:text_decode_failed")
    else:
        issues.append(f"{display}: scan_unavailable:unsupported_file_type")


def read_manifest(issues: list[str]) -> dict | None:
    if not LEDGER.is_file():
        issues.append(f"{LEDGER.relative_to(ROOT)}: missing_evidence")
        return None
    content = LEDGER.read_text(encoding="utf-8")
    match = re.search(r"```json\s*\n(.*?)\n```", content, re.S)
    if not match:
        issues.append(f"{LEDGER.relative_to(ROOT)}: missing_manifest")
        return None
    try:
        manifest = json.loads(match.group(1))
    except json.JSONDecodeError:
        issues.append(f"{LEDGER.relative_to(ROOT)}: invalid_manifest_json")
        return None
    if manifest.get("task") != "T01":
        issues.append(f"{LEDGER.relative_to(ROOT)}: manifest_task_mismatch")
    probes = manifest.get("probes")
    if not isinstance(probes, list) or not probes:
        issues.append(f"{LEDGER.relative_to(ROOT)}: missing_probe_ledger")
        return manifest
    for number, probe in enumerate(probes, 1):
        prefix = f"{LEDGER.relative_to(ROOT)}: probe_{number}"
        for field in ("name", "status", "batch_id", "command", "exit_code", "output"):
            if field not in probe or probe[field] in (None, ""):
                issues.append(f"{prefix}: missing_{field}")
        if probe.get("status") not in {"passed", "blocked", "failed", "not_run"}:
            issues.append(f"{prefix}: invalid_status")
        if probe.get("status") != "passed":
            issues.append(f"{prefix}: {probe.get('status', 'unknown')}")
    return manifest


def check_raw_files(manifest: dict | None, issues: list[str]) -> None:
    declared = set()
    if manifest:
        files = manifest.get("raw_files", [])
        if not isinstance(files, list):
            issues.append(f"{LEDGER.relative_to(ROOT)}: invalid_raw_file_list")
        else:
            declared = {str(item) for item in files}
    actual: set[str] = set()
    if RAW.exists():
        if not RAW.is_dir():
            issues.append(f"{RAW.relative_to(ROOT)}: raw_path_not_directory")
            return
        raw_mode = stat.S_IMODE(RAW.stat().st_mode)
        if raw_mode & 0o077:
            issues.append(f"{RAW.relative_to(ROOT)}: access_too_broad:directory_mode_{raw_mode:04o}")
        if RAW.stat().st_uid != os.getuid():
            issues.append(f"{RAW.relative_to(ROOT)}: access_owner_mismatch")
        for path in sorted(p for p in RAW.rglob("*") if p.is_file()):
            rel = path.relative_to(ROOT).as_posix()
            if path.is_symlink():
                issues.append(f"{rel}: raw_file_symlink_forbidden")
                continue
            actual.add(rel)
            mode = stat.S_IMODE(path.stat().st_mode)
            if mode & 0o077:
                issues.append(f"{rel}: access_too_broad:file_mode_{mode:04o}")
            if path.stat().st_uid != os.getuid():
                issues.append(f"{rel}: access_owner_mismatch")
            scan_file(path, issues)
    if manifest is not None and actual != declared:
        issues.append(f"{LEDGER.relative_to(ROOT)}: raw_file_inventory_mismatch")
    for rel in sorted(declared - actual):
        issues.append(f"{rel}: declared_raw_file_missing")


def check_task(task: str, issues: list[str]) -> None:
    if task == "T01":
        manifest = read_manifest(issues)
        check_raw_files(manifest, issues)
    else:
        matches = sorted(EVIDENCE.glob(f"{task[1:]}-*.md"))
        if not matches:
            issues.append(f"{EVIDENCE.relative_to(ROOT)}/{task[1:]}-*.md: missing_evidence")
        check_raw_files(None, issues)
    # Scan every public evidence document as well as raw captures. Public
    # ledgers may contain masked references, but never secret or PII values.
    if EVIDENCE.is_dir():
        for path in sorted(p for p in EVIDENCE.rglob("*.md") if RAW not in p.parents):
            scan_text(path.read_text(encoding="utf-8"), path.relative_to(ROOT).as_posix(), issues)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=[f"T{i:02d}" for i in range(1, 12)])
    args = parser.parse_args()
    issues: list[str] = []
    check_task(args.task, issues)
    if issues:
        for issue in issues:
            print(f"BLOCKED {issue}")
        print(f"Evidence check: BLOCKED ({len(issues)} issue(s)); sensitive values were not printed.")
        return 2
    print(f"Evidence check: PASS ({args.task}); scanned evidence and confirmed raw-file access controls.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
