#!/usr/bin/env python3
"""Collect and verify the live denominator mapping for web-delivery T02.

The collector keeps public ownership rows in the approved markdown matrix and
stores runtime-only assignments and probe output beneath ignored ``raw/``.
It never executes a business action; B/C action outcomes remain NOT_RUN.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import check_evidence as checker


ROOT = Path(__file__).resolve().parents[2]
CHANGE = ROOT / ".specs/web-delivery-acceptance"
DENOMINATOR = CHANGE / "evidence/02-denominator.md"
RAW = CHANGE / "evidence/T02/raw"
USE_CASES = {
    "T03": "backend/tests/test_acceptance_03.py",
    "T04": "backend/tests/test_acceptance_04.py",
    "T05": "backend/tests/test_acceptance_05.py",
    "T06": "scripts/e2e/cases/06-run.mjs",
    "T07": "scripts/e2e/cases/07-run.mjs",
    "T08": "scripts/e2e/cases/08-run.mjs",
    "T09": "scripts/e2e/cases/09-run.mjs",
}


def parse_denominator_rows(text: str) -> list[dict[str, object]]:
    """Parse the approved I/B/C rows, rejecting duplicates and incomplete rows."""
    rows: list[dict[str, object]] = []
    seen: set[str] = set()
    for line in text.splitlines():
        if not line.startswith("| I | I-") and not line.startswith("| B | B-") and not line.startswith("| C | C"):
            continue
        columns = [column.strip() for column in line.strip().strip("|").split("|")]
        if len(columns) < 5:
            raise ValueError("denominator row has fewer than five columns")
        kind, item_id, owner, use_case = columns[:4]
        if kind not in {"I", "B", "C"} or not owner:
            raise ValueError("denominator row owner is missing")
        if item_id in seen:
            raise ValueError(f"duplicate denominator id: {item_id}")
        if not use_case:
            raise ValueError(f"denominator row use-case file is missing: {item_id}")
        seen.add(item_id)
        details = columns[4].replace("`", "")
        module_match = re.search(r"·\s*((?:routes\.)?[A-Za-z0-9_]+)\s*$", details)
        operation_match = re.match(r"([A-Z]+\s+/\S+)", details)
        page_match = re.search(r"\b(P-\d{2})\b", details)
        prerequisite_i = re.findall(r"\bI-\d{3}\b", details)
        row: dict[str, object] = {
            "id": item_id,
            "denominator": kind,
            "owner": owner,
            "use_case_file": use_case,
            "description": details,
            "prerequisite_i": list(dict.fromkeys(prerequisite_i)),
            "status": "NOT_RUN",
        }
        if kind == "I":
            if not operation_match or not module_match:
                raise ValueError(f"I row lacks a method/path or handler module: {item_id}")
            row["operation"] = operation_match.group(1)
            row["module"] = module_match.group(1)
        elif kind == "B":
            if not page_match:
                raise ValueError(f"B row lacks a page ID: {item_id}")
            row["page_id"] = page_match.group(1)
        elif page_match:
            row["page_id"] = page_match.group(1)
        rows.append(row)
    return rows


def identity_name(label: str) -> str:
    """Map the approved persona language to one of the five T02 identities."""
    if "访客" in label or "无权" in label:
        return "guest"
    if "管理员" in label or "审批人" in label:
        return "admin"
    if "参与者" in label or "成员" in label:
        return "participant"
    if "负责人" in label or "已登录用户" in label:
        return "owner"
    if "操作者" in label:
        return "operator"
    raise ValueError(f"unmapped approved identity persona: {label.strip()}")


def attach_requirement_context(
    rows: list[dict[str, object]], requirement: str,
) -> None:
    """Attach the approved identity and exact action text to each B/C row."""
    persona_by_id: dict[str, str] = {}
    action_by_id: dict[str, str] = {}
    for section, end, pattern in (
        ("### 附录 B", "### 附录 C", re.compile(r"\| (B-\d{3}) / (P-\d{2}) \| ([^|]+) \|")),
        ("### 附录 C", "### 附录 D", re.compile(r"\| (C\d+\.\d+) \| ([^|]+) \| ([^|]+) \|")),
    ):
        try:
            content = requirement.split(section, 1)[1].split(end, 1)[0]
        except IndexError as exc:
            raise ValueError(f"requirement section missing: {section}") from exc
        for line in content.splitlines():
            match = pattern.match(line)
            if not match:
                continue
            if section == "### 附录 B":
                item_id, page_id, persona = match.groups()
                action_match = re.search(r"\| ([^|]+) \|[^|]*\|[^|]*\|[^|]*\|[^|]*\|$", line)
                if action_match:
                    action_by_id[item_id] = action_match.group(1).strip()
            else:
                item_id, persona, action = match.groups()
                action_by_id[item_id] = action.strip()
            persona_by_id[item_id] = persona.strip()

    for row in rows:
        kind = row["denominator"]
        if kind == "I":
            row["identity"] = "admin"
            continue
        item_id = str(row["id"])
        if item_id not in persona_by_id:
            raise ValueError(f"approved identity persona missing: {item_id}")
        row["identity"] = identity_name(persona_by_id[item_id])
        if item_id in action_by_id:
            row["approved_action"] = action_by_id[item_id]


def partition_batches(
    rows: list[dict[str, object]], prefix: str, *, max_ids: int = 5,
) -> list[dict[str, object]]:
    """Partition rows by denominator and owner without exceeding the task cap."""
    if not 1 <= max_ids <= 5:
        raise ValueError("T02 batches must contain between one and five IDs")
    groups: dict[tuple[str, str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        try:
            kind = str(row["denominator"])
            owner = str(row["owner"])
            use_case = str(row["use_case_file"])
            identity = str(row.get("identity", "synthetic"))
            item_id = str(row["id"])
        except KeyError as exc:
            raise ValueError(f"batch assignment missing field: {exc.args[0]}") from exc
        if kind not in {"I", "B", "C"} or not owner or not use_case or not item_id:
            raise ValueError("batch assignment has an empty or invalid field")
        groups[(kind, owner, use_case, identity)].append(row)

    batches: list[dict[str, object]] = []
    number = 0
    for (kind, owner, use_case, identity), group in groups.items():
        for offset in range(0, len(group), max_ids):
            chunk = group[offset:offset + max_ids]
            batch_id = f"{prefix}-{kind}-{number:03d}"
            number += 1
            batches.append({
                "batch_id": batch_id,
                "denominator": kind,
                "owner": owner,
                "use_case_file": use_case,
                "ids": [str(row["id"]) for row in chunk],
                "identity": identity,
                "resource_prefix": batch_id,
                "browser_profile": batch_id,
                "prerequisite_i": sorted({
                    prerequisite
                    for row in chunk
                    for prerequisite in row.get("prerequisite_i", [])
                }),
                "command": "NOT_RUN: live collection required",
                "exit_code": 0,
                "output_index": [],
                "status": "NOT_RUN",
            })
    return batches


def operation_differences(
    expected: set[str], live: set[str],
) -> tuple[set[str], set[str]]:
    """Return approved operations missing at runtime and unapproved additions."""
    return expected - live, live - expected


def verify_public_matrix() -> tuple[list[dict[str, object]], list[str]]:
    text = DENOMINATOR.read_text(encoding="utf-8")
    rows = parse_denominator_rows(text)
    expected = checker.t02_expected_ids()
    issues: list[str] = []
    if not expected:
        issues.append("approved requirement ID sets could not be parsed")
        return rows, issues
    for kind in ("I", "B", "C"):
        actual = {str(row["id"]) for row in rows if row["denominator"] == kind}
        if actual != expected[kind]:
            issues.append(
                f"{kind} matrix mismatch: expected={len(expected[kind])}, actual={len(actual)}"
            )
    return rows, issues


def verify_evidence() -> int:
    rows, issues = verify_public_matrix()
    if issues:
        for issue in issues:
            print(f"T02 matrix: {issue}", file=sys.stderr)
        return 1
    batches = RAW / "batches.json"
    if not batches.is_file() or batches.is_symlink():
        print(f"T02 evidence missing: {batches.relative_to(ROOT)}", file=sys.stderr)
        return 1
    failures = checker.validate_t02_batches(RAW, DENOMINATOR)
    if failures:
        print(f"T02 collector verification blocked: {failures} evidence issue(s)")
        return 1
    print(f"T02 denominator rows: {len(rows)}; persistent batch manifest verified")
    return 0


def verify_first_batch() -> int:
    """Verify the persisted, same-SHA first B/C business-action checkpoint."""
    manifest_path = RAW / "batches.json"
    if RAW.is_symlink() or not RAW.is_dir() or not checker.check_permissions(RAW, True):
        print("T02 first-batch raw directory missing, unsafe, or not mode 0700", file=sys.stderr)
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        checkpoint = manifest["first_batch"]
        entries = checkpoint["items"]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        print("T02 first-batch checkpoint missing or unreadable", file=sys.stderr)
        return 1
    if not isinstance(checkpoint, dict) or not isinstance(entries, list) or not 1 <= len(entries) <= 5:
        print("T02 first-batch checkpoint must contain one to five ID items", file=sys.stderr)
        return 1
    private_files: set[str] = {"batches.json", "originals.manifest.json"}
    for path in RAW.rglob("*"):
        if path.is_symlink():
            print("T02 first-batch raw evidence must not contain symlinks", file=sys.stderr)
            return 1
        if path.is_dir():
            if not checker.check_permissions(path, True):
                return 1
        elif path.is_file():
            if not checker.check_permissions(path, False):
                return 1
            private_files.add(path.relative_to(RAW).as_posix())
    if not checker.scan_text(manifest_path):
        print("T02 first-batch batch manifest failed sensitive-data scanning", file=sys.stderr)
        return 1
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    seen: set[str] = set()
    successful_business_action = False
    failures: list[str] = []
    artifact_records: dict[str, dict[str, object]] = {}
    approved_rows = parse_denominator_rows(DENOMINATOR.read_text(encoding="utf-8"))
    approved_i = {str(row["id"]) for row in approved_rows if row["denominator"] == "I"}
    indexed_files = {"batches.json", "originals.manifest.json"}
    for item in entries:
        if not isinstance(item, dict):
            failures.append("item_invalid")
            continue
        item_id = item.get("id")
        if not isinstance(item_id, str) or item_id in seen:
            failures.append("id_missing_or_duplicate")
            continue
        seen.add(item_id)
        row = next((row for row in approved_rows if row["id"] == item_id), None)
        if not row or row["denominator"] not in {"B", "C"}:
            failures.append(f"{item_id}:not_approved_B_or_C")
            continue
        if item.get("denominator") != row["denominator"] or item.get("owner") != row["owner"]:
            failures.append(f"{item_id}:denominator_or_owner_mismatch")
        if item.get("identity") not in {"admin", "guest", "owner", "participant", "operator"}:
            failures.append(f"{item_id}:identity_missing")
        if item.get("resource_prefix") != checkpoint.get("resource_prefix") or not item.get("resource_prefix"):
            failures.append(f"{item_id}:resource_prefix_mismatch")
        if item.get("service_sha") != sha or item.get("api_sha") != sha or item.get("frontend_sha") != sha or item.get("schema_sha") != sha:
            failures.append(f"{item_id}:same_SHA_binding_missing")
        if item.get("status") not in {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}:
            failures.append(f"{item_id}:status_invalid")
        if item.get("status") == "PASS" and item.get("exit_code") == 0 and item.get("action_performed") is True:
            successful_business_action = True
        elif item.get("status") == "PASS":
            failures.append(f"{item_id}:PASS_without_successful_action")
        if not isinstance(item.get("command"), str) or not item["command"].strip() or not isinstance(item.get("exit_code"), int):
            failures.append(f"{item_id}:command_or_exit_code_missing")
        prerequisites = item.get("prerequisite_i")
        expected_prerequisites = row.get("prerequisite_i", [])
        if (not isinstance(prerequisites, list)
                or any(not isinstance(value, str) or value not in approved_i for value in prerequisites)
                or set(prerequisites) != set(expected_prerequisites)):
            failures.append(f"{item_id}:I_prerequisite_missing")
        prerequisite_results = item.get("prerequisite_results")
        if not isinstance(prerequisite_results, list):
            failures.append(f"{item_id}:I_prerequisite_results_missing")
        else:
            result_ids = {
                entry.get("id") for entry in prerequisite_results
                if isinstance(entry, dict) and isinstance(entry.get("id"), str)
            }
            if set(prerequisites or []) != result_ids or any(
                not isinstance(entry, dict) or entry.get("status") != "PASS"
                or entry.get("exit_code") != 0 or not entry.get("command")
                or entry.get("service_sha") != sha
                or entry.get("completed_before_action") is not True
                for entry in prerequisite_results
            ):
                failures.append(f"{item_id}:I_prerequisite_not_verified_before_action")
        artifacts = item.get("artifacts")
        if not isinstance(artifacts, list) or not artifacts:
            failures.append(f"{item_id}:raw_artifacts_missing")
            continue
        artifact_kinds: set[str] = set()
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                failures.append(f"{item_id}:artifact_record_invalid")
                continue
            relative = Path(str(artifact.get("path", "")))
            kind = str(artifact.get("kind", ""))
            artifact_kinds.add(kind)
            if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                failures.append(f"{item_id}:artifact_path_invalid")
                continue
            if kind == "screenshot" and relative.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                failures.append(f"{item_id}:screenshot_must_be_OCR_scannable_image")
                continue
            if kind == "network_har" and relative.suffix.lower() not in {".har", ".json"}:
                failures.append(f"{item_id}:network_HAR_format_invalid")
                continue
            path = RAW / relative
            try:
                if path.is_symlink():
                    failures.append(f"{item_id}:artifact_symlink_forbidden")
                    continue
                path.resolve(strict=True).relative_to(RAW.resolve(strict=True))
                data = path.read_bytes()
                mode = stat.S_IMODE(path.stat().st_mode)
            except (OSError, ValueError):
                failures.append(f"{item_id}:artifact_missing")
                continue
            digest = hashlib.sha256(data).hexdigest()
            indexed_files.add(relative.as_posix())
            if relative.as_posix() in artifact_records:
                failures.append(f"{item_id}:duplicate_artifact_path")
            artifact_records[relative.as_posix()] = {
                "path": relative.as_posix(), "bytes": len(data), "sha256": digest,
            }
            if len(data) != artifact.get("bytes") or digest != artifact.get("sha256") or mode != 0o600:
                failures.append(f"{item_id}:artifact_integrity_or_permissions_invalid")
            if kind == "network_har":
                clean = checker.scan_har(path)
            elif path.suffix.lower() in {".txt", ".jsonl", ".log", ".md"}:
                clean = checker.scan_text(path)
            elif path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                clean = checker.scan_image(path)
            else:
                clean = False
            if not clean:
                failures.append(f"{item_id}:artifact_scan_failed")
        if not {"network_har", "screenshot", "response", "request_log"}.issubset(artifact_kinds):
            failures.append(f"{item_id}:required_raw_evidence_layer_missing")
    if checkpoint.get("execution_sha") != sha or checkpoint.get("exit_code") != 0:
        failures.append("checkpoint_execution_SHA_or_exit_code_invalid")
    try:
        originals_path = RAW / "originals.manifest.json"
        originals_document = json.loads(originals_path.read_text(encoding="utf-8"))
        originals = originals_document.get("originals") if isinstance(originals_document, dict) else None
        declared_originals = {
            entry.get("path"): entry for entry in originals
            if isinstance(entry, dict) and isinstance(entry.get("path"), str)
        } if isinstance(originals, list) else {}
        if (not checker.scan_text(originals_path)
                or originals_document.get("batch_id") != checkpoint.get("batch_id")
                or originals_document.get("execution_sha") != sha
                or declared_originals != artifact_records):
            failures.append("first_batch_independent_original_manifest_invalid")
    except (OSError, UnicodeError, json.JSONDecodeError, AttributeError):
        failures.append("first_batch_independent_original_manifest_missing_or_unreadable")
    if private_files != indexed_files:
        failures.append("first_batch_private_files_not_fully_indexed")
    if not successful_business_action:
        failures.append("no_accessible_B_or_C_business_action_succeeded")
    if failures:
        print("T02 first-batch verification blocked: " + ", ".join(failures), file=sys.stderr)
        return 1
    print(f"T02 first-batch checkpoint: {len(entries)} IDs verified; same SHA; successful B/C business action")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="verify the persisted T02 evidence")
    parser.add_argument("--verify-first-batch", action="store_true", help="verify the persisted first B/C checkpoint")
    args = parser.parse_args()
    if args.verify == args.verify_first_batch:
        parser.error("choose exactly one of --verify or --verify-first-batch")
    try:
        return verify_evidence() if args.verify else verify_first_batch()
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"T02 collector verification blocked: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
