#!/usr/bin/env python3
"""Check documented Mutica source inventories against the pinned checkout."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path


EXPECTED_SHA = "757732a205239357e8893ffbf20b8cb465bc1a83"
ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINTS = ROOT / ".specs/mutica-functional-parity/ENTRYPOINTS.md"


def section_table(lines: list[str], heading: str) -> list[list[str]]:
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == heading) + 1
    except StopIteration as exc:
        raise ValueError(f"missing section: {heading}") from exc
    rows: list[list[str]] = []
    in_table = False
    for line in lines[start:]:
        if line.startswith("## ") or line.startswith("### "):
            break
        if not line.startswith("|"):
            if in_table:
                break
            continue
        if re.match(r"^\|\s*:?-+", line):
            in_table = True
            continue
        in_table = True
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    if rows and rows[0][0].lower() in {"源码文件", "命令组", "desktop path（`apps/desktop/src/renderer/src/routes.tsx`）", "可执行入口"}:
        rows = rows[1:]
    return rows


def backtick_values(value: str) -> list[str]:
    return re.findall(r"`([^`]+)`", value)


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def validate(source_root: Path) -> list[str]:
    errors: list[str] = []
    if not (source_root / ".git").exists():
        return [f"not a git checkout: {source_root}"]
    try:
        sha = git(source_root, "rev-parse", "HEAD")
        status = git(source_root, "status", "--porcelain=v1")
    except subprocess.CalledProcessError as exc:
        return [f"cannot inspect source checkout: {exc}"]
    if sha != EXPECTED_SHA:
        errors.append(f"Mutica SHA: expected {EXPECTED_SHA}, found {sha}")
    if status:
        errors.append("Mutica checkout is dirty; source crosswalk requires a clean fixed checkout")

    lines = ENTRYPOINTS.read_text(encoding="utf-8").splitlines()

    # Web route files: compare both directions, so stale as well as missing rows fail.
    web_docs = section_table(lines, "## Web 页面和路由")
    documented_web = {
        path
        for row in web_docs
        if row
        for path in backtick_values(row[0])
        if path.startswith("apps/web/app/")
        and Path(path).name in {"page.tsx", "route.ts", "route.tsx"}
    }
    app_root = source_root / "apps/web/app"
    actual_web = {
        p.relative_to(source_root).as_posix()
        for pattern in ("**/page.tsx", "**/route.ts", "**/route.tsx")
        for p in app_root.glob(pattern)
        if p.is_file()
    }
    for path in sorted(actual_web - documented_web):
        errors.append(f"Web route missing from index: {path}")
    for path in sorted(documented_web - actual_web):
        errors.append(f"stale Web route index entry: {path}")

    # Desktop route literals: compare each path, not just the declared count.
    desktop_docs = section_table(lines, "## Desktop 页面、overlay 与 IPC 入口")
    documented_desktop = {
        row[0].strip("`")
        for row in desktop_docs
        if row and not row[0].startswith("Desktop path")
    }
    desktop_file = source_root / "apps/desktop/src/renderer/src/routes.tsx"
    source = desktop_file.read_text(encoding="utf-8")
    actual_desktop = set(re.findall(r'\bpath:\s*"([^"]+)"', source))
    if actual_desktop != documented_desktop:
        for path in sorted(actual_desktop - documented_desktop):
            errors.append(f"Desktop route missing from index: {path}")
        for path in sorted(documented_desktop - actual_desktop):
            errors.append(f"stale Desktop route index entry: {path}")

    # Cobra command declarations: file globs in the table must cover every Use
    # declaration exactly once, with the documented per-root counts.
    cli_rows = section_table(lines, "## Mutica CLI 命令入口")
    cli_root = source_root / "server/cmd/multica"
    accounted_files: set[Path] = set()
    documented_roots: set[str] = set()
    documented_use_total = 0
    for row in cli_rows:
        if len(row) != 5 or row[0] not in {"Core", "Runtime", "Additional"}:
            continue
        command = row[1].strip("`")
        documented_roots.add(command)
        try:
            expected_count = int(row[3])
        except ValueError:
            errors.append(f"invalid CLI Use count for {command}: {row[3]}")
            continue
        patterns = backtick_values(row[2])
        files = {p for pattern in patterns for p in cli_root.glob(pattern) if p.is_file() and not p.name.endswith("_test.go")}
        if not files:
            errors.append(f"CLI source glob for {command} matched no files: {row[2]}")
        overlap = accounted_files & files
        if overlap:
            errors.append(f"CLI source files mapped more than once: {', '.join(sorted(p.name for p in overlap))}")
        accounted_files |= files
        actual_count = sum(
            len(re.findall(r"\bUse\s*:", p.read_text(encoding="utf-8", errors="replace")))
            for p in files
        )
        documented_use_total += expected_count
        if actual_count != expected_count:
            errors.append(f"CLI {command}: expected {expected_count} Use declarations, found {actual_count}")

    all_cli_go = {p for p in cli_root.glob("*.go") if p.is_file() and not p.name.endswith("_test.go")}
    actual_use_files = {
        p for p in all_cli_go if re.search(r"\bUse\s*:", p.read_text(encoding="utf-8", errors="replace"))
    }
    root_file = cli_root / "main.go"
    root_text = root_file.read_text(encoding="utf-8")
    declared_roots = set(re.findall(r"rootCmd\.AddCommand\((\w+)\)", root_text))
    root_commands = dict(
        re.findall(r"var\s+(\w+)\s*=\s*&cobra\.Command\s*\{\s*Use:\s*\"([^\"]+)\"", "\n".join(p.read_text(errors="replace") for p in all_cli_go))
    )
    source_root_names = {root_commands.get(var, "") for var in declared_roots}
    if source_root_names != documented_roots:
        errors.append(
            "CLI root mismatch: "
            f"missing={sorted(source_root_names - documented_roots)}, "
            f"stale={sorted(documented_roots - source_root_names)}"
        )
    unaccounted = actual_use_files - accounted_files - {root_file}
    if unaccounted:
        errors.append(f"CLI Use declarations in unmapped source files: {', '.join(sorted(p.name for p in unaccounted))}")
    actual_use_total = sum(
        len(re.findall(r"\bUse\s*:", p.read_text(encoding="utf-8", errors="replace")))
        for p in actual_use_files
    )
    if actual_use_total != documented_use_total + 1:
        errors.append(
            f"CLI total Use declarations: expected {documented_use_total + 1} including multica root, found {actual_use_total}"
        )

    # Executable main packages are a separate deployment surface from Cobra roots.
    exe_rows = section_table(lines, "### 独立 Go 可执行入口（非 Mutica CLI 根命令）")
    documented_exes = {value.strip("`") for row in exe_rows if row for value in backtick_values(row[0])}
    cmd_root = source_root / "server/cmd"
    actual_exes = {
        p.parent.relative_to(source_root / "server").as_posix()
        for p in cmd_root.glob("**/main.go")
        if p.is_file()
    }
    if actual_exes != documented_exes:
        errors.append(
            f"Go executable mismatch: missing={sorted(actual_exes - documented_exes)}, "
            f"stale={sorted(documented_exes - actual_exes)}"
        )

    # Independent HTTP listeners are easy to miss when only router.go is indexed.
    listener_pattern = re.compile(
        r"\bnet\.Listen\s*\(|\bListenAndServe(?:TLS)?\s*\(|\.Serve\s*\(\s*listener|&http\.Server\s*\{"
    )
    server_tree = source_root / "server"
    actual_listener_files = {
        p.relative_to(source_root).as_posix()
        for p in server_tree.rglob("*.go")
        if not p.name.endswith("_test.go")
        and listener_pattern.search(p.read_text(encoding="utf-8", errors="replace"))
    }
    documented_go_sources = set(
        re.findall(r"`(server/[^` :]+\.go)(?::[^`]*)?`", ENTRYPOINTS.read_text(encoding="utf-8"))
    )
    for path in sorted(actual_listener_files - documented_go_sources):
        errors.append(f"production Go listener source missing from index: {path}")

    if not errors:
        print(f"Mutica source crosswalk: PASS ({sha}, clean)")
        print(f"Web route files: {len(actual_web)}/{len(documented_web)} exact")
        print(f"Desktop route paths: {len(actual_desktop)}/{len(documented_desktop)} exact")
        print(f"CLI roots: {len(documented_roots)} exact; Cobra Use declarations: {actual_use_total} exact")
        print(f"Go executables: {len(actual_exes)} exact")
        print(f"Production Go listener source files: {len(actual_listener_files)} all referenced")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutica-root", type=Path, required=True, help="path to the clean, pinned Mutica checkout")
    args = parser.parse_args()
    failures = validate(args.mutica_root.resolve())
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
