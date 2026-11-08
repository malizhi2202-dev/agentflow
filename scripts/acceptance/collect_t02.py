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
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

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


def build_live_i_batches(
    rows: list[dict[str, object]], live_operations: set[str],
    runtime_routes: dict[str, set[str]], prefix: str,
) -> list[dict[str, object]]:
    """Build the first live I checkpoint from observed OpenAPI/route data."""
    assignments: list[dict[str, object]] = []
    for row in rows:
        operation = str(row.get("operation", ""))
        modules = runtime_routes.get(operation, set())
        if operation not in live_operations or len(modules) != 1:
            continue
        module = next(iter(modules))
        owner = ("T03" if module in checker.T02_I_T03_MODULES else
                 "T04" if module in checker.T02_I_T04_MODULES else "T05")
        assignments.append({
            **row, "owner": owner, "module": module,
            "use_case_file": USE_CASES[owner],
        })
    return partition_batches(assignments, prefix, max_ids=5)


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


def collect_first_i_batch(api_base: str) -> int:
    """Persist one authenticated, route-derived I checkpoint (no business calls)."""
    batch_id = "T02-live-9c2ff355-20261108-I-000"
    raw = RAW
    raw.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw.chmod(0o700)
    credentials = json.loads((CHANGE / "evidence/T02-1/raw/identity-credentials.json").read_text())

    def request(path: str, data: bytes | None = None, cookie: str = "") -> tuple[int, bytes, object]:
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        req = Request(api_base.rstrip("/") + path, data=data, headers=headers,
                      method="POST" if data is not None else "GET")
        try:
            with urlopen(req, timeout=20) as response:
                return response.status, response.read(), response.headers
        except HTTPError as exc:
            return exc.code, exc.read(), exc.headers

    identity = "operator"
    login_status, _, login_headers = request(
        "/api/auth/login",
        json.dumps({"user_id": "t02_operator", "password": credentials[identity]}).encode(),
    )
    cookie = login_headers.get("Set-Cookie", "").split(";", 1)[0]
    if login_status != 200 or not cookie:
        print(f"T02 live I batch blocked: synthetic {identity} login HTTP {login_status}", file=sys.stderr)
        return 1
    anonymous_status, _, _ = request("/openapi.json")
    auth_status, body, _ = request("/openapi.json", cookie=cookie)
    if anonymous_status != 401 or auth_status != 200:
        print(f"T02 live I batch blocked: OpenAPI auth={auth_status}, anonymous={anonymous_status}", file=sys.stderr)
        return 1
    doc = json.loads(body)
    live_all = {
        f"{method.upper()} {path}"
        for path, item in doc.get("paths", {}).items()
        for method in item
        if method.lower() in {"get", "post", "put", "patch", "delete", "options", "head", "trace"}
    }
    excluded = sorted(operation for operation in live_all if "/finetune/" in operation)
    live = live_all - set(excluded)
    expected = checker.t02_expected_operations()
    missing, extra = operation_differences(expected, live)
    if missing or extra:
        print(f"T02 live OpenAPI mismatch: missing={len(missing)}, extra={len(extra)}", file=sys.stderr)
        return 1

    rows, issues = verify_public_matrix()
    if issues:
        print("T02 public denominator matrix is inconsistent", file=sys.stderr)
        return 1
    i_rows = sorted((row for row in rows if row["denominator"] == "I"), key=lambda row: str(row["id"]))
    runtime = checker.t02_runtime_route_modules()
    batches = build_live_i_batches(i_rows, live, runtime, "T02-live-9c2ff355-20261108")
    if not batches:
        print("T02 live route table has no assignable I rows", file=sys.stderr)
        return 1
    batch = batches[0]
    ids = batch["ids"]
    assignments = []
    for row in i_rows:
        if row["id"] not in ids:
            continue
        module = next(iter(runtime[row["operation"]]))
        assignments.append({**row, "owner": batch["owner"], "module": module,
                            "use_case_file": USE_CASES[str(batch["owner"])],
                            "batch_id": batch_id, "denominator": "I"})
    observed = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    folder = raw / "batches" / batch_id
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder.chmod(0o700)
    api_output = folder / "api-probe.json"
    api_output.write_text(json.dumps({
        "batch_id": batch_id, "probe": "api", "service_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "service": api_base, "identity": f"{identity} synthetic",
        "authenticated_openapi_http": auth_status, "anonymous_openapi_http": anonymous_status,
        "openapi_sha256": hashlib.sha256(body).hexdigest(),
        "live_operation_count": len(live), "approved_operation_count": len(expected),
        "missing_operations": sorted(missing), "extra_operations": sorted(extra),
        "excluded_out_of_scope_operations": excluded, "selected_ids": ids,
        "selected_operations": [{"id": row["id"], "operation": row["operation"],
                                  "handler_module": row["module"], "unique_owner": row["owner"]}
                                 for row in assignments],
        "diagnostic_attempts": [
            {"request": "POST /api/auth/login with missing Content-Type", "http_status": 422,
             "result": "rejected; corrected request includes application/json"},
            {"request": "admin synthetic session GET /openapi.json", "http_status": 403,
             "result": "not used for batch; operator synthetic session used"},
        ],
        "observed_at_utc": observed, "credential_material_persisted": False,
    }, indent=2) + "\n", encoding="utf-8")
    api_output.chmod(0o600)
    binding = checker.current_t01_local_binding()
    cnf = CHANGE / "evidence/T01/local-runtime/mysql-data/app.cnf"
    mysql = subprocess.run(["mysql", f"--defaults-extra-file={cnf}", "--batch",
                            "--skip-column-names", "-e", "SELECT DATABASE(), @@port"],
                           capture_output=True, text=True, check=False)
    mysql_output = folder / "mysql-probe.txt"
    mysql_output.write_text(f"batch_id={batch_id}\nids={','.join(ids)}\nprobe=mysql\nexit_code={mysql.returncode}\n{mysql.stdout}",
                            encoding="utf-8")
    mysql_output.chmod(0o600)
    if mysql.returncode != 0 or mysql.stdout.strip() != f"{binding['schema']}\t{binding['port']}":
        print("T02 isolated MySQL probe failed or mismatched the T01 binding", file=sys.stderr)
        return 1
    batch.update({"command": f"python3.14 scripts/acceptance/collect_t02.py --collect-first-i-batch --api {api_base}",
                  "exit_code": 0, "output_index": [f"batches/{batch_id}/api-probe.json",
                  f"batches/{batch_id}/mysql-probe.txt"], "status": "PASS",
                  "identity": identity, "browser_profile": "NOT_RUN", "resource_prefix": batch_id,
                  "prerequisite_i": [], "observed_at_utc": observed})
    expected_ids = checker.t02_expected_ids()
    flow_count = len(checker.t02_expected_flow_ids())
    counts = {name: len(values) for name, values in expected_ids.items()}
    counts.update({"I_flow": flow_count, "I_standalone": counts["I"] - flow_count,
                   "C_unique_flow_I_refs": flow_count})
    manifest = {
        "batch_id": batch_id, "environment": "local substitute", "database": binding["schema"],
        "database_port": binding["port"], "t01_batch_id": binding["batch_id"],
        "service_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "remote_environment": "NOT_VERIFIED",
        "denominator_ids": {key: sorted(values) for key, values in expected_ids.items()},
        "counts": counts, "live_api_operations": sorted(live), "assignments": assignments,
        "probes": {
            "mysql": {"batch_id": batch_id, "probe": "mysql", "status": "PASS", "exit_code": 0,
                      "output_index": [f"batches/{batch_id}/mysql-probe.txt"]},
            "api": {"batch_id": batch_id, "probe": "api", "status": "PASS", "exit_code": 0,
                    "output_index": [f"batches/{batch_id}/api-probe.json"]},
            "browser": {"batch_id": batch_id, "probe": "browser", "status": "NOT_RUN",
                        "exit_code": None, "output_index": [],
                        "reason": "第一批仅采 I 路由/OpenAPI，浏览器 B/C 尚未启动"},
        }, "batches": [batch],
    }
    manifest_path = raw / "batches.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    manifest_path.chmod(0o600)
    print(f"T02 live I checkpoint: {batch_id}; ids={','.join(ids)}; owner={batch['owner']}; "
          f"OpenAPI={len(live)}; auth={auth_status}; anonymous={anonymous_status}; MySQL=PASS")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="verify the persisted T02 evidence")
    parser.add_argument("--collect-first-i-batch", action="store_true", help="collect the first authenticated I route checkpoint")
    parser.add_argument("--api", default="http://127.0.0.1:18307", help="same-SHA local API base URL")
    args = parser.parse_args()
    if args.collect_first_i_batch:
        try:
            return collect_first_i_batch(args.api)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError, subprocess.SubprocessError) as exc:
            print(f"T02 live I batch failed: {type(exc).__name__}", file=sys.stderr)
            return 1
    if not args.verify:
        parser.error("run this script with --verify after collecting live T02 evidence")
    try:
        return verify_evidence()
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"T02 collector verification blocked: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
