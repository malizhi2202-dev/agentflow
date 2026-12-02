#!/usr/bin/env python3
"""Verify indexed Mutica HTTP rows against the pinned router source."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / ".specs" / "mutica-functional-parity" / "ENTRYPOINTS.md"
PINNED_SHA = "757732a205239357e8893ffbf20b8cb465bc1a83"
MULTICA = Path(os.environ.get("MULTICA_SOURCE", str(Path.home() / "ai" / "multica")))
ROUTER = MULTICA / "server" / "cmd" / "server" / "router.go"
PUBLIC_ROUTES = MULTICA / "server" / "pkg" / "publicapi" / "v1" / "routes.go"
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}


def table_rows() -> list[list[str]]:
    lines = INDEX.read_text(encoding="utf-8").splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == "## HTTP 注册") + 1
    except StopIteration as exc:
        raise ValueError("missing HTTP registration table") from exc
    rows: list[list[str]] = []
    for line in lines[start:]:
        if line.startswith("## ") or line.startswith("### "):
            break
        if not line.startswith("|") or line.startswith("|---"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[1] in METHODS and cells[2].startswith(("/", "`/")):
            rows.append(cells)
    return rows


def matching_braces(source: str) -> dict[int, int]:
    """Pair Go braces while ignoring comments and string/rune literals."""
    pairs: dict[int, int] = {}
    stack: list[int] = []
    state = "code"
    index = 0
    while index < len(source):
        char = source[index]
        following = source[index + 1] if index + 1 < len(source) else ""
        if state == "code":
            if char == "/" and following == "/":
                state = "line-comment"
                index += 2
                continue
            if char == "/" and following == "*":
                state = "block-comment"
                index += 2
                continue
            if char == "`":
                state = "raw-string"
            elif char == '"':
                state = "string"
            elif char == "'":
                state = "rune"
            elif char == "{":
                stack.append(index)
            elif char == "}" and stack:
                pairs[stack.pop()] = index
        elif state == "line-comment":
            if char == "\n":
                state = "code"
        elif state == "block-comment":
            if char == "*" and following == "/":
                state = "code"
                index += 2
                continue
        elif state in {"string", "rune"}:
            if char == "\\":
                index += 2
                continue
            if (state == "string" and char == '"') or (state == "rune" and char == "'"):
                state = "code"
        elif state == "raw-string" and char == "`":
            state = "code"
        index += 1
    return pairs


def route_prefix_scopes(router: str, pairs: dict[int, int]) -> list[tuple[int, int, str]]:
    constants = {
        "pluginBridgePrefix": '/api/plugin-bridge/v1',
        "publicapiv1.BasePath": "/v1",
    }
    pattern = re.compile(r'\b\w+\.Route\(\s*([^,\n]+)\s*,\s*func\s*\([^)]*\)\s*\{')
    scopes = []
    for match in pattern.finditer(router):
        expression = match.group(1).strip()
        if expression.startswith('"') and expression.endswith('"'):
            prefix = expression[1:-1]
        else:
            prefix = constants.get(expression, "")
        opening_brace = match.end() - 1
        closing_brace = pairs.get(opening_brace)
        if prefix and closing_brace is not None:
            scopes.append((opening_brace, closing_brace, prefix))
    return scopes


def route_prefix(offset: int, scopes: list[tuple[int, int, str]]) -> str:
    parents = sorted((scope for scope in scopes if scope[0] < offset < scope[1]), key=lambda item: item[0])
    return "".join(scope[2].rstrip("/") for scope in parents)


def fixed_source_check() -> list[str]:
    failures: list[str] = []
    if not ROUTER.is_file() or not PUBLIC_ROUTES.is_file():
        return [f"Mutica source not found at {MULTICA}; set MULTICA_SOURCE to the pinned checkout"]
    head = subprocess.run(
        ["git", "-C", str(MULTICA), "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    )
    if head.returncode or head.stdout.strip() != PINNED_SHA:
        return [f"Mutica HEAD must be {PINNED_SHA}; found {head.stdout.strip() or 'unavailable'}"]
    status = subprocess.run(
        ["git", "-C", str(MULTICA), "status", "--porcelain"], capture_output=True, text=True, check=False
    )
    if status.returncode or status.stdout.strip():
        return ["Mutica checkout must be clean so the pinned source is unchanged"]

    router = ROUTER.read_text(encoding="utf-8")
    router_lines = router.splitlines()
    offsets: list[int] = []
    offset = 0
    for line in router_lines:
        offsets.append(offset)
        offset += len(line) + 1

    route_constants = {
        name: value
        for name, value in re.findall(
            r"^\s*(Path[A-Za-z0-9]+)\s*=\s*\"([^\"]+)\"", PUBLIC_ROUTES.read_text(encoding="utf-8"), re.MULTILINE
        )
    }
    route_constants["publicapiv1.BasePath"] = "/v1"
    route_constants["pluginBridgePrefix"] = "/api/plugin-bridge/v1"
    pairs = matching_braces(router)
    scopes = route_prefix_scopes(router, pairs)
    rows = table_rows()
    direct_count = 0
    helper_count = 0
    indexed_direct_lines: set[int] = set()
    indexed_helper_lines: set[int] = set()
    indexed_helper_callsites: set[int] = set()

    for cells in rows:
        source_ref, expected_method, raw_path, raw_handler, _mapping = cells
        expected_path = raw_path.strip("`")
        source_numbers = [int(value) for value in re.findall(r"\d+", source_ref)]
        if not source_numbers:
            failures.append(f"HTTP {expected_method} {expected_path}: missing source line")
            continue
        callsite_line = source_numbers[0]
        if callsite_line > len(router_lines):
            failures.append(f"HTTP {expected_method} {expected_path}: source line {callsite_line} is out of range")
            continue
        callsite = router_lines[callsite_line - 1]

        if "registerPluginActionRoutes" in callsite:
            helper_count += 1
            indexed_helper_callsites.add(callsite_line)
            if len(source_numbers) < 2 or source_numbers[1] > len(router_lines):
                failures.append(f"HTTP {expected_method} {expected_path}: helper source line is missing")
                continue
            indexed_helper_lines.add(source_numbers[1])
            helper_line = router_lines[source_numbers[1] - 1]
            registration = re.search(r"\.(Get|Post|Put|Patch|Delete|Options|Head)\(\s*([^,]+),\s*(.+)\)", helper_line)
            if not registration:
                failures.append(f"HTTP {expected_method} {expected_path}: cannot parse helper registration at {source_numbers[1]}")
                continue
            method = registration.group(1).upper()
            path_expr = registration.group(2).strip()
            local_path = (
                path_expr.strip('"')
                if path_expr.startswith('"')
                else route_constants.get(path_expr, route_constants.get(path_expr.rsplit(".", 1)[-1]))
            )
            handler = registration.group(3).strip()
            handler_source = helper_line
            prefix = route_prefix(offsets[callsite_line - 1], scopes)
            actual_path = prefix + (local_path or "")
        else:
            direct_count += 1
            indexed_direct_lines.add(callsite_line)
            registration = re.search(r"\.(Get|Post|Put|Patch|Delete|Options|Head)\(\s*\"([^\"]+)\"\s*,\s*(.+)\)", callsite)
            if not registration:
                failures.append(f"HTTP {expected_method} {expected_path}: cannot parse direct route at {callsite_line}")
                continue
            method = registration.group(1).upper()
            local_path = registration.group(2)
            handler = registration.group(3).strip()
            handler_source = callsite
            prefix = route_prefix(offsets[callsite_line - 1], scopes)
            actual_path = prefix + local_path

        expected_handler = raw_handler.strip("`")
        if local_path is None:
            failures.append(f"HTTP {expected_method} {expected_path}: unresolved route path expression")
        elif method != expected_method or actual_path != expected_path or expected_handler not in handler_source:
            failures.append(
                f"HTTP {expected_method} {expected_path} ({expected_handler}): source is "
                f"{method} {actual_path} ({handler})"
            )

    source_direct_lines = {
        line_number
        for line_number, line in enumerate(router_lines, start=1)
        if re.search(r"\.(Get|Post|Put|Patch|Delete|Options|Head)\(\s*\"", line)
    }
    if indexed_direct_lines != source_direct_lines:
        failures.append(
            "direct route source coverage differs: "
            f"unindexed={sorted(source_direct_lines - indexed_direct_lines)}, "
            f"stale={sorted(indexed_direct_lines - source_direct_lines)}"
        )

    helper_function = re.search(r"func registerPluginActionRoutes\([^)]*\)\s*\{", router)
    if helper_function:
        helper_open = helper_function.end() - 1
        helper_close = pairs.get(helper_open)
        helper_source_lines = {
            line_number
            for line_number, line in enumerate(router_lines, start=1)
            if helper_open < offsets[line_number - 1] < (helper_close or 0)
            and re.search(r"\.(Get|Post|Put|Patch|Delete|Options|Head)\(\s*[^\"]", line)
        }
        if indexed_helper_lines != helper_source_lines:
            failures.append(
                "helper route source coverage differs: "
                f"unindexed={sorted(helper_source_lines - indexed_helper_lines)}, "
                f"stale={sorted(indexed_helper_lines - helper_source_lines)}"
            )
    else:
        failures.append("registerPluginActionRoutes definition was not found")

    helper_callsites = {
        line_number
        for line_number, line in enumerate(router_lines, start=1)
        if "registerPluginActionRoutes(r, h)" in line
    }
    if indexed_helper_callsites != helper_callsites:
        failures.append(
            "helper callsite source coverage differs: "
            f"unindexed={sorted(helper_callsites - indexed_helper_callsites)}, "
            f"stale={sorted(indexed_helper_callsites - helper_callsites)}"
        )

    if not failures and (direct_count != 442 or helper_count != 18 or len(rows) != 460):
        failures.append(
            f"HTTP source row counts changed: direct={direct_count}, helper={helper_count}, rows={len(rows)}"
        )
    if not failures:
        print(
            f"Pinned Mutica HTTP source: PASS ({len(rows)}/{len(rows)} exact method/path/handler rows; "
            f"{direct_count} direct routes + {helper_count} helper expansions; router registrations fully indexed)"
        )
    return failures


if __name__ == "__main__":
    failures = fixed_source_check()
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    raise SystemExit(bool(failures))
