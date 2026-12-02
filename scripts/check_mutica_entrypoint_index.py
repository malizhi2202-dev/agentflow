#!/usr/bin/env python3
"""Mechanically validate the Mutica parity entrypoint index and leaf references."""

from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PARITY = ROOT / ".specs" / "mutica-functional-parity"
ENTRYPOINTS = PARITY / "ENTRYPOINTS.md"
INVENTORY = PARITY / "INVENTORY.md"
CANDIDATES = PARITY / "CANDIDATE-LEAVES.md"

ID_PATTERN = re.compile(r"(?<![A-Z0-9])([A-Z][A-Z0-9]+(?:-[A-Z0-9]+)+)(?![A-Z0-9])")


def table_rows(lines: list[str], heading: str) -> list[tuple[int, list[str]]]:
    """Return pipe-table rows under a heading, stopping at the next heading."""
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == heading) + 1
    except StopIteration as exc:
        raise ValueError(f"missing section: {heading}") from exc
    rows: list[tuple[int, list[str]]] = []
    for line_no, line in enumerate(lines[start:], start + 1):
        if line.startswith("## ") or line.startswith("### "):
            break
        if not line.startswith("|") or line.startswith("|---"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append((line_no, cells))
    return rows


def known_leaf_ids() -> set[str]:
    ids: set[str] = set()
    for line in INVENTORY.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\| `([^`]+)` \|", line)
        if match:
            ids.add(match.group(1))
        # AG-03 is intentionally deferred and stays in the legacy inventory.
        match = re.match(r"\| \[(AG-03)\]", line)
        if match:
            ids.add(match.group(1))
    for line in CANDIDATES.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\| ([A-Z][A-Z0-9-]+) \|", line)
        if match:
            ids.add(match.group(1))
    return ids


def validate() -> list[str]:
    lines = ENTRYPOINTS.read_text(encoding="utf-8").splitlines()
    known = known_leaf_ids()
    errors: list[str] = []

    http = [
        (number, cells)
        for number, cells in table_rows(lines, "## HTTP 注册")
        if len(cells) == 5
        and cells[1] in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}
        and cells[2].startswith(("/", "`/"))
    ]
    web = [
        (number, cells)
        for number, cells in table_rows(lines, "## Web 页面和路由")
        if len(cells) == 2 and cells[0].startswith("`")
    ]
    cli = [
        (number, cells)
        for number, cells in table_rows(lines, "## Mutica CLI 命令入口")
        if len(cells) == 5 and cells[0] in {"Core", "Runtime", "Additional"}
    ]
    backend_all = [
        (number, cells)
        for number, cells in table_rows(lines, "## 后台与部署入口")
        if len(cells) == 4
    ]
    backend = [
        (number, cells)
        for number, cells in backend_all
        if cells[0].split("–", 1)[0].strip().isdigit()
    ]

    expected = {"HTTP methods/routes": 460, "Web route files": 50, "CLI roots": 21, "backend startup groups": 23}
    actual = {
        "HTTP methods/routes": len(http),
        "Web route files": sum("packages/core/" not in cells[0] for _, cells in web),
        "CLI roots": len(cli),
        "backend startup groups": len(backend),
    }
    for name, count in actual.items():
        if count != expected[name]:
            errors.append(f"{name}: expected {expected[name]}, found {count}")

    # The web index includes one additional non-route analytics module row.
    if len(web) != 51:
        errors.append(f"Web index rows: expected 51 (50 route files + 1 module entry), found {len(web)}")

    for label, rows, mapping_column in (
        ("HTTP", http, 4),
        ("Web", web, 1),
        ("CLI", cli, 4),
        ("backend", backend_all, 3),
    ):
        for line_no, cells in rows:
            mapping = cells[mapping_column]
            if not mapping:
                errors.append(f"{label} line {line_no}: empty leaf/scope mapping")
                continue
            for item_id in ID_PATTERN.findall(mapping):
                if item_id not in known:
                    errors.append(f"{label} line {line_no}: unknown ID {item_id}")

    if errors:
        return errors
    print("Mutica entrypoint index: PASS")
    print(
        "HTTP 460/460 mapped; Web 50 route files + 1 module row; "
        "CLI 21/21 roots; backend 23/23 startup groups; no unknown leaf IDs."
    )
    print("This validates index structure only; it does not prove source completeness or behavior parity.")
    return []


if __name__ == "__main__":
    failures = validate()
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    raise SystemExit(bool(failures))
