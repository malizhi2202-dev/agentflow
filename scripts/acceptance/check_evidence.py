#!/usr/bin/env python3
"""Fail-closed checks for the web acceptance evidence ledger.

This checker never reads process environment or prints evidence contents. It
checks durable ignore coverage, tracked originals, and scans controlled raw
text/image files without exposing matching values.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CHANGE = ".specs/web-delivery-acceptance"
EVIDENCE = ROOT / CHANGE / "evidence"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__"}
SENSITIVE = {
    "credential-like assignment": re.compile(
        r"(?i)['\"]?\b(password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|private[_-]?key|cookie)\b['\"]?\s*[:=]\s*['\"]?[^\s'\",}]+"
    ),
    "bearer token": re.compile(r"(?i)['\"]?authorization['\"]?\s*[:=]\s*['\"]?bearer\s+\S+"),
    "email address": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone number": re.compile(
        r"(?<!\d)(?:\+?86[- .]?)?1[3-9](?:[- .]?\d){9}(?!\d)|"
        r"(?<!\d)\+\d(?:[- .]?\d){9,14}(?!\d)|"
        r"(?<!\d)(?:\+?1[- .]?)?\(?\d{3}\)?[- .]\d{3}[- .]\d{4}(?!\d)"
    ),
    "JWT-like token": re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    "national identity number": re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
}
TEXT_SUFFIXES = {".txt", ".log", ".json", ".har", ".html", ".htm", ".xml", ".csv", ".md", ".yaml", ".yml"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


def git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def fail(message: str) -> None:
    print(f"BLOCKED: {message}")


def raw_roots() -> list[Path]:
    roots: list[Path] = []
    walk_errors: list[OSError] = []
    for base, dirs, _files in os.walk(ROOT, onerror=walk_errors.append):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in tuple(dirs):
            if name in {"raw", "local-runtime"}:
                roots.append(Path(base) / name)
                dirs.remove(name)
    if walk_errors:
        raise OSError("one or more repository paths could not be enumerated")
    return roots


def scan_file(path: Path) -> list[str]:
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        tool = next((candidate for candidate in (Path("/usr/bin/tesseract"), Path("/usr/local/bin/tesseract")) if candidate.is_file()), None)
        if tool is None:
            return ["image OCR unavailable"]
        result = subprocess.run([str(tool), str(path), "stdout"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
        if result.returncode:
            return ["image OCR failed"]
        content = result.stdout.decode("utf-8", errors="replace")
    elif suffix in TEXT_SUFFIXES or not suffix:
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return ["text decoding/read failed"]
    else:
        return ["unsupported original format"]
    # IPv4 endpoints are network metadata, not telephone numbers.
    content = re.sub(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", "[ipv4]", content)
    return [category for category, pattern in SENSITIVE.items() if pattern.search(content)]


def validate_task_records(task: str, evidence: str) -> list[str]:
    """Require traceable batch records instead of accepting a file's existence."""
    required_columns = {
        "batch_id", "ID", "identity", "command", "exit_code", "output_index",
        "status", "reason",
    }
    if task in {"T01", "T02"}:
        required_columns.update({"version", "timestamp", "difference"})
    if task in {"T03", "T04", "T05"}:
        required_columns.update({"response", "database_before_after", "request_log"})
    if task in {"T06", "T07", "T08"}:
        required_columns.update({"request_response", "page_feedback", "request_log", "raw_scan"})
    if task == "T09":
        required_columns.update({"B_ID", "I_chain", "project_task_id", "operation_result", "dependency_status"})
    if task == "T11":
        required_columns.update({"AC", "TEST_UAT", "raw_scan", "retention", "cleanup"})

    normalized = evidence.lower()
    missing_headers = sorted(column for column in required_columns if column.lower() not in normalized)
    problems = [f"evidence record contract missing field: {field}" for field in missing_headers]

    # Every declared record must identify a concrete batch/ID, command result,
    # output index and disposition. A status-only PASS marker is not evidence.
    records = [line for line in evidence.splitlines() if line.lstrip().startswith("|")]
    if len(records) < 3:
        problems.append("evidence record contract has no tabular header and data rows")
    else:
        header = [cell.strip().lower().replace(" ", "_") for cell in records[0].strip().strip("|").split("|")]
        indexes = {name: index for index, name in enumerate(header)}
        missing = sorted(name for name in required_columns if name.lower() not in indexes)
        for field in missing:
            problems.append(f"evidence record table missing column: {field}")
        for row_number, line in enumerate(records[2:], start=3):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            for field in ("batch_id", "ID", "command", "exit_code", "output_index", "status"):
                index = indexes.get(field.lower())
                if index is None:
                    continue
                if index >= len(cells) or not cells[index] or cells[index].lower() in {"-", "n/a", "待补", "todo"}:
                    problems.append(f"evidence record row {row_number} missing {field}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True, choices=[f"T{i:02}" for i in range(1, 12)])
    args = parser.parse_args()
    problems: list[str] = []

    # Prove ignore rules for every task, both directory classes, and nested paths.
    probes = [
        f".specs/web-delivery-acceptance/T{i:02}/{kind}/{nested}/sample.dat"
        for i in range(1, 12)
        for kind in ("raw", "local-runtime")
        for nested in ("sample", "nested/deeper")
    ]
    ignored_paths_checked = 0
    for candidate in probes:
        ignored_paths_checked += 1
        if git("check-ignore", "-q", "--", candidate).returncode != 0:
            problems.append(f"ignore rule missing for {candidate}")

    tracked = git("ls-files", "-z")
    tracked_count = 0
    tracked_original_count = 0
    if tracked.returncode:
        problems.append("git ls-files failed; tracked-original audit unavailable")
    else:
        for item in tracked.stdout.decode("utf-8", errors="replace").split("\0"):
            if item:
                tracked_count += 1
                if any(part in {"raw", "local-runtime"} for part in Path(item).parts):
                    tracked_original_count += 1
                    problems.append(f"tracked original exists: {item}")

    try:
        roots = raw_roots()
    except OSError:
        roots = []
        problems.append("repository paths could not be fully enumerated; original scan incomplete")
    for root in roots:
        if root.is_symlink():
            problems.append(f"controlled original directory is a symlink: {root.relative_to(ROOT)}")
            continue
        try:
            files = [p for p in root.rglob("*") if p.is_file()]
        except OSError:
            problems.append(f"cannot enumerate controlled originals: {root.relative_to(ROOT)}")
            continue
        for path in files:
            try:
                relative = path.relative_to(ROOT).as_posix()
                if not path.resolve().is_relative_to(ROOT.resolve()):
                    problems.append(f"controlled original resolves outside repository: {relative}")
                    continue
            except ValueError:
                problems.append("controlled original resolves outside repository")
                continue
            for category in scan_file(path):
                problems.append(f"original scan {category}: {relative}")

    evidence_file = EVIDENCE / ("01-env.md" if args.task == "T01" else f"{int(args.task[1:]):02d}-" + {
        "T02": "denominator", "T03": "api", "T04": "api", "T05": "api",
        "T06": "web", "T07": "web", "T08": "web", "T09": "project",
        "T10": "ci", "T11": "final",
    }[args.task] + ".md")
    if not evidence_file.is_file():
        problems.append(f"required evidence file missing: {evidence_file.relative_to(ROOT)}")
    else:
        evidence = evidence_file.read_text(encoding="utf-8", errors="replace")
        for category in scan_file(evidence_file):
            problems.append(f"public evidence scan {category}: {evidence_file.relative_to(ROOT)}")
        problems.extend(validate_task_records(args.task, evidence))
        if args.task == "T01":
            for marker, label in (
                ("datasource_association: PASS", "service-to-approved-schema association"),
                ("runtime_versions: PASS", "service/runtime versions"),
                ("browser_version: PASS", "browser version"),
                ("synthetic_identities: PASS", "five synthetic identities and role mapping"),
                ("database_log_read_only: PASS", "database/log read-only permissions"),
                ("raw_original_scan: PASS", "raw-original scan and controlled storage"),
                ("probe_status: PASS", "required live probes"),
            ):
                if marker not in evidence:
                    problems.append(f"evidence gate incomplete: {label}")

    for problem in problems:
        fail(problem)
    print(f"STATIC: ignore probes {ignored_paths_checked}/{len(probes)}; tracked files {tracked_count}; tracked originals {tracked_original_count}")
    if problems:
        print(f"{args.task} evidence gate: {len(problems)} blocking issue(s); no evidence values were printed")
        return 1
    print(f"{args.task} evidence gate: PASS; 44 ignore probes checked; no tracked originals; scan clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
