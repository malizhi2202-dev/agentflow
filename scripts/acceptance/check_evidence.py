#!/usr/bin/env python3
"""Fail-closed evidence checks for web delivery acceptance tasks."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / ".specs/web-delivery-acceptance/evidence"
RAW_KINDS = {"har": {".har", ".json"}, "screenshot": {".png", ".jpg", ".jpeg"},
             "response": {".json", ".txt", ".html"}, "request-log": {".jsonl", ".log", ".txt"}}
SECRET_KEY = re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key|authorization|cookie|credential|private[_-]?key)")
PERSONAL_KEY = re.compile(r"(?i)(email|phone|mobile|address|birth[_-]?date|real[_-]?name)")
EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
PHONE = re.compile(r"(?<!\d)(?:\+?\d[ .()-]*){9,15}(?!\d)")
SECRET_VALUE = re.compile(r"(?i)\b(?:bearer\s+|basic\s+)?(?:eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{12,})")
TEXT_SECRET = re.compile(r"(?i)(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|credential|private[_-]?key)\s*[:=]\s*[^\s,;\]}]+")


def fail(message: str) -> None:
    print(f"BLOCKED: {message}")


def json_sensitive(value: object, location: str) -> list[str]:
    hits: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            here = f"{location}.{key}"
            if (SECRET_KEY.search(str(key)) or PERSONAL_KEY.search(str(key))) and has_unredacted_value(child):
                category = "credential" if SECRET_KEY.search(str(key)) else "personal-data"
                hits.append(f"{here}: {category}")
            hits.extend(json_sensitive(child, here))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            hits.extend(json_sensitive(child, f"{location}[{index}]"))
    elif isinstance(value, str):
        if EMAIL.search(value):
            hits.append(f"{location}: personal-data")
        if SECRET_VALUE.search(value):
            hits.append(f"{location}: credential")
    return hits


def has_unredacted_value(value: object) -> bool:
    if value is None or value == "" or value in ("***", "[REDACTED]", "<redacted>"):
        return False
    if isinstance(value, (dict, list)):
        return any(has_unredacted_value(item) for item in (value.values() if isinstance(value, dict) else value))
    return True


def scan_file(path: Path, kind: str) -> list[str]:
    relative = path.relative_to(ROOT).as_posix()
    try:
        content = path.read_bytes()
    except OSError:
        return [f"{relative}: unreadable"]
    if not content:
        return [f"{relative}: empty"]
    if kind == "screenshot":
        try:
            from PIL import Image
            with Image.open(path) as image:
                image.verify()
        except Exception:
            return [f"{relative}: unreadable-image"]
        try:
            result = subprocess.run(["tesseract", str(path), "stdout"], capture_output=True,
                                    text=True, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return [f"{relative}: OCR-unavailable"]
        if result.returncode:
            return [f"{relative}: OCR-failed"]
        return text_sensitive(result.stdout, relative)
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return [f"{relative}: unreadable-text"]
    hits = [] if path.suffix.lower() == ".json" or kind == "har" else text_sensitive(text, relative)
    if path.suffix.lower() == ".json" or kind == "har":
        try:
            hits.extend(json_sensitive(json.loads(text), relative))
        except json.JSONDecodeError:
            return hits + [f"{relative}: invalid-json"]
    return hits


def text_sensitive(text: str, location: str) -> list[str]:
    hits: list[str] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        if EMAIL.search(line):
            hits.append(f"{location}:{line_no}: personal-data")
        if SECRET_VALUE.search(line):
            hits.append(f"{location}:{line_no}: credential")
        if TEXT_SECRET.search(line):
            hits.append(f"{location}:{line_no}: credential-field")
    return hits


def check_ignore() -> list[str]:
    errors: list[str] = []
    probes = [
        ".specs/web-delivery-acceptance/evidence/T01/raw/probe.har",
        ".specs/web-delivery-acceptance/evidence/T01/raw/nested/probe.png",
        ".specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log",
        ".specs/web-delivery-acceptance/evidence/T11/nested/local-runtime/probe.log",
    ]
    for probe in probes:
        result = subprocess.run(["git", "check-ignore", "-q", probe], cwd=ROOT, check=False)
        if result.returncode != 0:
            errors.append(f".gitignore: rule-missing:{probe}")
    tracked = subprocess.run(["git", "ls-files", "-z", ".specs/web-delivery-acceptance/evidence"],
                             cwd=ROOT, capture_output=True, check=False)
    if tracked.returncode:
        errors.append("git: tracked-evidence-scan-failed")
    else:
        for name in tracked.stdout.decode().split("\0"):
            if name and ("/raw/" in name or "/local-runtime/" in name):
                errors.append(f"{name}: tracked-raw-evidence")
    return errors


def check_t01() -> int:
    evidence = EVIDENCE / "01-env.md"
    if not evidence.is_file():
        fail("missing evidence/01-env.md")
        return 1
    body = evidence.read_text(encoding="utf-8")
    errors: list[str] = []
    required = ("T01_STATUS:", "SOURCE_COMMIT:", "SERVICE_PROBE:", "DATABASE_PROBE:",
                "AUTH_PROBE:", "LOG_PROBE:", "IDENTITIES:", "RETENTION:", "CLEANUP:",
                "DATASOURCE_LINKAGE:", "RAW_INDEX:")
    for marker in required:
        if marker not in body:
            errors.append(f"01-env.md: missing-{marker[:-1]}")
    raw = "evidence/T01/raw"
    folder = EVIDENCE / "T01/raw"
    files = [p for p in folder.rglob("*") if p.is_file()] if folder.exists() else []
    for kind, extensions in RAW_KINDS.items():
        matches = [p for p in files if p.suffix.lower() in extensions and
                   (kind != "har" or p.suffix.lower() == ".har")]
        if not matches:
            errors.append(f"{raw}: missing-{kind}")
        for path in matches:
            errors.extend(scan_file(path, kind))
    for path in files:
        mode = path.stat().st_mode & 0o777
        if mode & 0o077:
            errors.append(f"{path.relative_to(ROOT)}: permissions-too-broad")
    if "T01_STATUS: PASS" not in body:
        errors.append("01-env.md: live-evidence-not-passing")
    errors.extend(check_ignore())
    if errors:
        for error in sorted(set(errors)):
            fail(error)
        return 1
    print("T01 evidence and raw artifact scans passed; ignore rules verified")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True, choices=[f"T{i:02}" for i in range(1, 12)])
    args = parser.parse_args()
    if args.task == "T01":
        return check_t01()
    fail(f"task {args.task} evidence contract is not implemented")
    return 1


if __name__ == "__main__":
    sys.exit(main())
