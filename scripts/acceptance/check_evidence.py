#!/usr/bin/env python3
"""Fail-closed checks for the web acceptance evidence ledger."""

from __future__ import annotations

import argparse
import json
import re
import stat
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / ".specs" / "web-delivery-acceptance" / "evidence"
T01_FILE = EVIDENCE_DIR / "01-env.md"
INDEX_MARKER = "```raw-evidence-index"
REQUIRED_CATEGORIES = {"network_har", "screenshot", "response", "request_log"}

# Report only the file and category. Never include matched secret/PII values.
SENSITIVE_PATTERNS = (
    ("credential", re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token)\b\s*[=:]\s*[^\s\"']+")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("phone", re.compile(r"(?<!\d)(?:\+?\d[\d ()-]{8,}\d)(?!\d)")),
)


def fail(message: str) -> None:
    print(f"BLOCKED: {message}")


def read_index(markdown: str) -> list[dict[str, str]]:
    start = markdown.find(INDEX_MARKER)
    if start < 0:
        raise ValueError("raw evidence index is missing")
    start = markdown.find("\n", start) + 1
    end = markdown.find("```", start)
    if end < 0:
        raise ValueError("raw evidence index is not closed")
    raw = json.loads(markdown[start:end])
    if not isinstance(raw, list):
        raise ValueError("raw evidence index must be a JSON list")
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("category"), str) or not isinstance(item.get("path"), str):
            raise ValueError("raw evidence index entries need category and path")
    return raw


def scan_text(path: Path, content: str) -> bool:
    found = False
    for category, pattern in SENSITIVE_PATTERNS:
        if pattern.search(content):
            fail(f"{path.relative_to(ROOT)}: possible {category} match")
            found = True
    return found


def scan_entry(entry: dict[str, str]) -> bool:
    category = entry["category"]
    if category not in REQUIRED_CATEGORIES:
        fail(f"raw evidence index: unsupported category {category}")
        return False
    candidate = (ROOT / entry["path"]).resolve()
    try:
        candidate.relative_to(EVIDENCE_DIR.resolve())
    except ValueError:
        fail(f"raw evidence index: {category} path is outside the controlled evidence directory")
        return False
    if not candidate.is_file():
        fail(f"raw evidence index: {category} file is missing")
        return False
    parent_mode = stat.S_IMODE(candidate.parent.stat().st_mode)
    file_mode = stat.S_IMODE(candidate.stat().st_mode)
    if parent_mode & 0o077 or file_mode & 0o077:
        fail(f"{candidate.relative_to(ROOT)}: {category} permissions are broader than owner-only")
        return False
    if candidate.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        try:
            result = subprocess.run(["tesseract", str(candidate), "stdout"], capture_output=True, text=True, check=False)
        except FileNotFoundError:
            fail(f"{candidate.relative_to(ROOT)}: screenshot OCR tool unavailable")
            return False
        if result.returncode:
            fail(f"{candidate.relative_to(ROOT)}: screenshot OCR failed (exit {result.returncode})")
            return False
        return not scan_text(candidate, result.stdout)
    try:
        content = candidate.read_text(encoding="utf-8")
    except (UnicodeError, OSError):
        fail(f"{candidate.relative_to(ROOT)}: {category} cannot be scanned as UTF-8 text")
        return False
    return not scan_text(candidate, content)


def check_t01() -> int:
    failures = 0
    if not T01_FILE.is_file():
        fail("T01 evidence file is missing")
        return 1
    markdown = T01_FILE.read_text(encoding="utf-8")
    required_fields = (
        "T01 决策与范围",
        "环境与边界",
        "五类合成身份",
        "只读数据库与日志范围",
        "实时探针",
        "证据生命周期与原始件",
        "最新精确 verify",
    )
    for field in required_fields:
        if field not in markdown:
            fail(f"T01 evidence missing section: {field}")
            failures += 1
    if "本地替代环境" not in markdown:
        fail("T01 environment difference is not identified as local substitute")
        failures += 1
    try:
        entries = read_index(markdown)
    except (ValueError, json.JSONDecodeError) as exc:
        fail(f"T01 evidence index invalid: {exc}")
        return failures + 1

    indexed = {entry["category"] for entry in entries}
    for category in sorted(REQUIRED_CATEGORIES - indexed):
        fail(f"T01 raw original missing from index: {category}")
        failures += 1
    for entry in entries:
        if not scan_entry(entry):
            failures += 1

    if "LIVE_ENVIRONMENT=VERIFIED" not in markdown:
        fail("T01 live environment evidence is incomplete")
        failures += 1
    if "RETENTION_CLEANUP=VERIFIED" not in markdown:
        fail("T01 retention and cleanup evidence is incomplete")
        failures += 1
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True, choices=("T01", "T02", "T03", "T04", "T05", "T06", "T07", "T08", "T09", "T10", "T11"))
    args = parser.parse_args()
    if args.task != "T01":
        fail(f"{args.task} evidence validation is not implemented in this T01 slice")
        return 1
    failures = check_t01()
    if failures:
        print(f"T01 evidence blocked: {failures} issue(s)")
        return 1
    print("T01 evidence scan passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
