#!/usr/bin/env python3
"""Fail-closed checks for private acceptance evidence; never print matched values."""
from __future__ import annotations

import argparse
import re
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHANGE = ROOT / ".specs/web-delivery-acceptance"
EVIDENCE = CHANGE / "evidence"
KINDS = ("har", "screenshot", "response", "request-log")

# Match credential-like JSON keys with or without literal JSON quotes.
SECRET_KEY = re.compile(
    r'''(?i)(?:"|')?(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|authorization|cookie)(?:"|')?\s*[:=]'''
)
BEARER = re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]{8,}")
EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    args = parser.parse_args()
    task = args.task.upper()
    problems: list[str] = []
    env_path = EVIDENCE / "01-env.md"
    if not env_path.is_file():
        problems.append("01-env.md: missing environment record")
    else:
        env = env_path.read_text(encoding="utf-8")
        for required in ("ISOLATED SERVICE", "ISOLATED MYSQL", "FIVE SYNTHETIC IDENTITIES",
                         "READ-ONLY DB/LOG PRINCIPALS", "RETENTION", "CLEANUP VERIFIED"):
            if required not in env.upper():
                problems.append(f"01-env.md: missing {required.lower()}")
        for kind in KINDS:
            if not re.search(rf"(?im)^\s*\|\s*{re.escape(kind)}\s*\|", env):
                problems.append(f"01-env.md: missing {kind} evidence index")
        for marker in ("probe_exit=0", "mysql_probe_exit=0", "identity_probe_exit=0"):
            if marker not in env:
                problems.append(f"01-env.md: missing successful {marker.split('_')[0]} probe")
    raw = EVIDENCE / task / "raw"
    if not raw.is_dir():
        problems.append(f"{task}/raw: missing controlled raw evidence directory")
    else:
        mode = stat.S_IMODE(raw.stat().st_mode)
        if mode & 0o077:
            problems.append(f"{task}/raw: permissions are not owner-only")
        for kind in KINDS:
            matches = [p for p in raw.rglob("*") if p.is_file() and _kind_matches(kind, p)]
            if not matches:
                problems.append(f"{task}/raw: missing {kind} original")
            for path in matches:
                if stat.S_IMODE(path.stat().st_mode) & 0o077:
                    problems.append(f"{_relative(path)}: permissions are not owner-only")
                try:
                    data = path.read_bytes()
                    if kind == "screenshot":
                        problems.append(f"{_relative(path)}: OCR scan unavailable")
                    text = data.decode("utf-8", errors="ignore")
                    if SECRET_KEY.search(text) or BEARER.search(text) or EMAIL.search(text):
                        problems.append(f"{_relative(path)}: sensitive-data scan hit (redact and rescan)")
                except OSError:
                    problems.append(f"{_relative(path)}: cannot scan original")
    if task == "T01":
        if not env_path.is_file() or "CLEANUP VERIFIED" not in env_path.read_text(encoding="utf-8").upper():
            problems.append("01-env.md: retention expiry and cleanup verification missing")
    if problems:
        print(f"{task}: BLOCKED ({len(problems)} issue(s))")
        for item in problems:
            print(f"- {item}")
        return 1
    print(f"{task}: evidence checks passed")
    return 0


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _kind_matches(kind: str, path: Path) -> bool:
    name = path.name.lower()
    if kind == "har":
        return name.endswith(".har")
    if kind == "screenshot":
        return path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    if kind == "response":
        return "response" in name and path.suffix.lower() in {".json", ".txt", ".html"}
    return "log" in name and path.suffix.lower() in {".jsonl", ".log", ".txt"}


if __name__ == "__main__":
    raise SystemExit(main())
