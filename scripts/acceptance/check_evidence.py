#!/usr/bin/env python3
"""T01 evidence integrity gate. Raw inputs are optional; unsupported formats fail closed."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / ".specs/web-delivery-acceptance/evidence"
REPORT = EVIDENCE / "01-env.md"
RAW = EVIDENCE / "raw"
TEXT_TYPES = {".har", ".json", ".jsonl", ".txt", ".log", ".html", ".csv"}
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
SENSITIVE = (
    re.compile(r"(?i)\bauthorization\s*[:=]\s*bearer\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key)\s*[:=]\s*[\"']?[^\s\"',;}]{8,}"),
    re.compile(r"(?i)(__Host-session|af_session)\s*[:=]\s*[A-Za-z0-9._~-]{16,}"),
)


def scan_raw_files() -> tuple[int, list[str]]:
    if not RAW.exists():
        return 0, []
    errors: list[str] = []
    count = 0
    tesseract = shutil.which("tesseract")
    for path in sorted(RAW.rglob("*")):
        if path.is_dir():
            continue
        count += 1
        rel = path.relative_to(EVIDENCE).as_posix()
        if path.is_symlink():
            errors.append(f"{rel}: symlink")
            continue
        suffix = path.suffix.lower()
        if suffix in TEXT_TYPES:
            try:
                content = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                errors.append(f"{rel}: unreadable text")
                continue
        elif suffix in IMAGE_TYPES:
            if not tesseract:
                errors.append(f"{rel}: OCR tool unavailable")
                continue
            result = subprocess.run(
                [tesseract, str(path), "stdout", "quiet"],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode:
                errors.append(f"{rel}: OCR failed")
                continue
            content = result.stdout
        elif suffix == ".pdf":
            pdftotext = shutil.which("pdftotext")
            if not pdftotext:
                errors.append(f"{rel}: PDF scanner unavailable")
                continue
            result = subprocess.run(
                [pdftotext, "-layout", str(path), "-"],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode:
                errors.append(f"{rel}: PDF scan failed")
                continue
            content = result.stdout
        else:
            errors.append(f"{rel}: unsupported file type")
            continue
        if any(pattern.search(content) for pattern in SENSITIVE):
            errors.append(f"{rel}: sensitive-data pattern")
    return count, errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True, choices=("T01",))
    args = parser.parse_args()
    if not REPORT.is_file():
        print("BLOCKED: T01 evidence file missing")
        return 2
    report = REPORT.read_text(encoding="utf-8")
    required = (
        "T01 现场判定：BLOCKED",
        "命令与退出码",
        "五类合成身份",
        "schema",
        "审计日志",
        "W1：锁定",
        "工作区外副作用",
    )
    missing = [marker for marker in required if marker not in report]
    count, errors = scan_raw_files()
    if missing:
        print("BLOCKED: report fields missing: " + ", ".join(missing))
    if errors:
        print("BLOCKED: raw evidence scan issues: " + "; ".join(errors))
    if missing or errors:
        return 1
    print(f"OK: T01 evidence complete; raw files scanned={count}; unhandled scan findings=0")
    print("NOTE: evidence integrity passed; this does not release W1 when the report records BLOCKED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
