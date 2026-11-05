#!/usr/bin/env python3
"""Fail-closed verification of acceptance evidence without printing match values."""
from __future__ import annotations

import argparse
import re
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHANGE = ROOT / ".specs/web-delivery-acceptance"
EVIDENCE = CHANGE / "evidence"
KINDS = {
    "har": lambda p: p.suffix.lower() == ".har",
    "screenshot": lambda p: p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"},
    "response": lambda p: "response" in p.name.lower() and p.suffix.lower() in {".json", ".txt", ".html"},
    "request-log": lambda p: "log" in p.name.lower() and p.suffix.lower() in {".jsonl", ".log", ".txt"},
}
SECRET_KEY = re.compile(
    r'''(?i)(?:"|')?(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|authorization|cookie)(?:"|')?\s*[:=]'''
)
BEARER = re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]{8,}")
EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
JWT = re.compile(r"\beyJ[a-zA-Z0-9_-]{8,}\.[a-zA-Z0-9_-]{8,}\.[a-zA-Z0-9_-]{8,}\b")
CN_MOBILE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
CN_ID = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    task = parser.parse_args().task.upper()
    problems: list[str] = []
    env_path = EVIDENCE / "01-env.md"
    env = env_path.read_text(encoding="utf-8") if env_path.is_file() else ""
    if not env:
        problems.append("01-env.md: missing environment record")
    required_markers = (
        "ISOLATED SERVICE", "ISOLATED MYSQL/SCHEMA", "FIVE SYNTHETIC IDENTITIES",
        "READ-ONLY DB/LOG PRINCIPALS", "DATASOURCE ASSOCIATION", "RETENTION PERIOD",
        "EXPIRY CLEANUP",
    )
    for marker in required_markers:
        if marker not in env.upper():
            problems.append(f"01-env.md: missing {marker.lower()} evidence")
    for marker in ("service_probe_exit=0", "mysql_probe_exit=0", "identity_probe_exit=0"):
        if marker not in env:
            problems.append(f"01-env.md: missing successful {marker.split('_')[0]} probe")

    raw = EVIDENCE / task / "raw"
    if not raw.is_dir() or raw.is_symlink():
        problems.append(f"{task}/raw: missing controlled originals directory or path is a symlink")
    else:
        if stat.S_IMODE(raw.stat().st_mode) & 0o077:
            problems.append(f"{rel(raw)}: directory permissions are not owner-only")
        for kind, predicate in KINDS.items():
            originals = [p for p in raw.rglob("*") if p.is_file() and predicate(p)]
            if not originals:
                problems.append(f"{rel(raw)}: missing {kind} original")
            for path in originals:
                if path.is_symlink():
                    problems.append(f"{rel(path)}: original path is a symlink")
                    continue
                if stat.S_IMODE(path.stat().st_mode) & 0o077:
                    problems.append(f"{rel(path)}: file permissions are not owner-only")
                try:
                    texts = [path.read_bytes().decode("utf-8", errors="ignore")]
                    if kind == "screenshot":
                        ocr_record = path.with_suffix(path.suffix + ".ocr.txt")
                        if not ocr_record.is_file() or ocr_record.is_symlink():
                            problems.append(f"{rel(path)}: OCR scan evidence missing or unsafe")
                        else:
                            if stat.S_IMODE(ocr_record.stat().st_mode) & 0o077:
                                problems.append(f"{rel(ocr_record)}: OCR evidence permissions are not owner-only")
                            ocr_text = ocr_record.read_text(encoding="utf-8")
                            if not ocr_text.strip():
                                problems.append(f"{rel(path)}: OCR scan evidence is empty")
                            else:
                                texts.append(ocr_text)
                    patterns = (SECRET_KEY, BEARER, EMAIL, JWT, CN_MOBILE, CN_ID, PRIVATE_KEY)
                    if any(pattern.search(text) for text in texts for pattern in patterns):
                        location = f"{rel(path)} (image/OCR)" if kind == "screenshot" else rel(path)
                        problems.append(f"{location}: sensitive-data scan hit (redact and rescan)")
                except (OSError, UnicodeError):
                    problems.append(f"{rel(path)}: cannot scan original/OCR")

    if task == "T01":
        for kind in KINDS:
            if not re.search(rf"(?im)^\s*\|\s*{re.escape(kind)}\s*\|", env):
                problems.append(f"01-env.md: missing per-item {kind} scan/index row")
        tracked = subprocess.run(
            ["git", "ls-files", "--", f"{CHANGE.as_posix()}/evidence/**/raw/**", f"{CHANGE.as_posix()}/evidence/**/local-runtime/**"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        if tracked.returncode != 0:
            problems.append("git ls-files: tracked-original check failed")
        elif tracked.stdout.strip():
            problems.append("repository: tracked raw/local-runtime evidence exists")
        retention = re.search(r"(?m)^-\s+`retention_period=([^`]+)`", env)
        if not retention or not retention.group(1).strip() or "cleanup_verified=yes" not in env:
            problems.append("01-env.md: retention period or expiry cleanup not verified")
        ignore_probes = (
            ".specs/web-delivery-acceptance/evidence/T01/raw/probe.har",
            ".specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log",
        )
        for probe in ignore_probes:
            result = subprocess.run(["git", "check-ignore", "-q", probe], cwd=ROOT, check=False)
            if result.returncode != 0:
                problems.append(f".gitignore: check-ignore failed for {probe}")

    if problems:
        print(f"{task}: BLOCKED ({len(problems)} issue(s))")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"{task}: evidence checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
