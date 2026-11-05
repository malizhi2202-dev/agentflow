#!/usr/bin/env python3
"""Check acceptance evidence without printing its contents or sensitive values."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / ".specs/web-delivery-acceptance/evidence"
TASK_FILES = {
    "T01": "01-env.md",
    "T02": "02-denominator.md",
    "T03": "03-api.md",
    "T04": "04-api.md",
    "T05": "05-api.md",
    "T06": "06-web.md",
    "T07": "07-web.md",
    "T08": "08-web.md",
    "T09": "09-project.md",
    "T10": "10-supply-chain.md",
}

SECRET_PATTERNS = (
    ("credential-like assignment", re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key)\b\s*[:=]\s*[^\s,;\"']+")),
    ("bearer credential", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")),
    ("private key material", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("email-like personal data", re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)),
    ("phone-like personal data", re.compile(r"(?<!\d)(?:\+?\d[\d ()-]{8,}\d)(?!\d)")),
)
TEXT_SUFFIXES = {".har", ".json", ".txt", ".log", ".html", ".xml", ".csv", ".md", ".yaml", ".yml"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


class EvidenceError(Exception):
    pass


def check_ignored(path: Path) -> None:
    relative = path.relative_to(ROOT)
    result = subprocess.run(
        ["git", "check-ignore", "-q", str(relative)], cwd=ROOT, check=False
    )
    if result.returncode != 0:
        raise EvidenceError("raw evidence path is not ignored by git")


def scan_content(label: str, content: str) -> list[str]:
    hits = []
    for category, pattern in SECRET_PATTERNS:
        if pattern.search(content):
            hits.append(category)
    return hits


def scan_raw_evidence() -> list[str]:
    raw_root = ROOT / ".acceptance-raw/web-delivery-acceptance"
    if not raw_root.exists():
        return []  # T01 may have cleaned the run's raw directory after scanning.
    findings = []
    for run_dir in sorted(raw_root.glob("T01-*")):
        if not run_dir.is_dir():
            findings.append(f"{run_dir.relative_to(ROOT)}: not a directory")
            continue
        if run_dir.stat().st_mode & 0o777 != 0o700:
            findings.append(f"{run_dir.relative_to(ROOT)}: directory mode is not 0700")
        for item in sorted(run_dir.rglob("*")):
            if item.is_dir():
                if item.stat().st_mode & 0o777 != 0o700:
                    findings.append(f"{item.relative_to(ROOT)}: directory mode is not 0700")
                continue
            check_ignored(item)
            if item.stat().st_mode & 0o777 != 0o600:
                findings.append(f"{item.relative_to(ROOT)}: file mode is not 0600")
            suffix = item.suffix.lower()
            if suffix in TEXT_SUFFIXES:
                try:
                    contents = item.read_text(encoding="utf-8", errors="strict")
                except (OSError, UnicodeError):
                    findings.append(f"{item.relative_to(ROOT)}: text scan failed")
                    continue
                findings.extend(
                    f"{item.relative_to(ROOT)}: {category}"
                    for category in scan_content(str(item), contents)
                )
            elif suffix in IMAGE_SUFFIXES:
                tesseract = shutil.which("tesseract")
                if not tesseract:
                    findings.append(f"{item.relative_to(ROOT)}: image OCR unavailable")
                    continue
                result = subprocess.run(
                    [tesseract, str(item), "stdout"],
                    cwd=ROOT,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                if result.returncode:
                    findings.append(f"{item.relative_to(ROOT)}: image OCR failed")
                    continue
                findings.extend(
                    f"{item.relative_to(ROOT)}: {category}"
                    for category in scan_content(str(item), result.stdout)
                )
            else:
                findings.append(f"{item.relative_to(ROOT)}: unsupported evidence format")
    return findings


def validate_t01() -> tuple[bool, list[str]]:
    report = EVIDENCE / TASK_FILES["T01"]
    if not report.is_file():
        return False, ["T01 evidence file is missing"]
    content = report.read_text(encoding="utf-8")
    required = (
        "## Task status",
        "## Environment and authorization",
        "## Synthetic identities and effective permissions",
        "## Storage and evidence boundaries",
        "## Probe, scan, and cleanup record",
        "## Decision",
    )
    missing = [heading for heading in required if heading not in content]
    if missing:
        return False, [f"T01 evidence is missing section: {heading}" for heading in missing]
    if "BLOCKED" not in content:
        return False, ["T01 status must distinguish blocked evidence from a pass"]
    if "W1 released" in content or "全部通过" in content:
        return False, ["T01 blocked report must not claim downstream release or full pass"]
    try:
        check_ignored(ROOT / ".acceptance-raw/web-delivery-acceptance/T01-check/file.har")
    except EvidenceError as exc:
        return False, [str(exc)]
    findings = scan_raw_evidence()
    return not findings, findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=tuple(TASK_FILES))
    args = parser.parse_args()
    if args.task != "T01":
        print(f"BLOCKED: {args.task} evidence validation is not implemented yet")
        return 1
    okay, problems = validate_t01()
    if not okay:
        for problem in problems:
            print(f"BLOCKED: {problem}")
        return 1
    report = EVIDENCE / TASK_FILES["T01"]
    report_text = report.read_text(encoding="utf-8")
    if "**BLOCKED**" in report_text:
        print("OK: T01 evidence record is structurally valid; task remains BLOCKED")
    else:
        print("OK: T01 evidence record is structurally valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
