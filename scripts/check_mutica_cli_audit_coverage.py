#!/usr/bin/env python3
"""Check action-level T09 CLI audit rows against the generated command index."""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PARITY = ROOT / ".specs/mutica-functional-parity"
INDEX = PARITY / "CLI-SEMANTICS.md"
AUDITS = (
    PARITY / "evidence/T09-CLI-TASK-FAMILY-2026-11-29.md",
    PARITY / "evidence/T09-CLI-WORKSPACE-FAMILY-2026-11-29.md",
    PARITY / "evidence/T09-CLI-PROJECT-FAMILY-2026-11-29.md",
    PARITY / "evidence/T09-CLI-MISC-FAMILY-2026-11-29.md",
)
ESCAPED_PIPE = "\u0000"


def _cells(line: str) -> list[str]:
    return [part.strip().replace(ESCAPED_PIPE, "|")
            for part in line.replace("\\|", ESCAPED_PIPE).split("|")]


def _indexed_actions() -> set[str]:
    actions: set[str] = set()
    for line in INDEX.read_text().splitlines():
        if not line.startswith("| `multica "):
            continue
        cells = _cells(line)
        if len(cells) < 6:
            raise ValueError(f"Malformed CLI index row: {line}")
        command, handler, status = cells[1], cells[3], cells[5]
        if "parent/container" in handler or "Structural group" in status:
            continue
        actions.add(command.strip("`").replace("`", ""))
    return actions


def _audited_actions() -> list[str]:
    commands: list[str] = []
    for path in AUDITS:
        if not path.is_file():
            raise FileNotFoundError(path)
        for line in path.read_text().splitlines():
            if not line.startswith("| `multica "):
                continue
            first_cell = _cells(line)[1]
            match = re.match(r"`(multica [^`]+)`", first_cell)
            if not match:
                raise ValueError(f"Cannot parse action row in {path.name}: {first_cell}")
            commands.append(match.group(1))
    return commands


def main() -> int:
    expected = _indexed_actions()
    actual = _audited_actions()
    actual_set = set(actual)
    duplicates = sorted(command for command, count in Counter(actual).items() if count > 1)
    missing = sorted(expected - actual_set)
    extra = sorted(actual_set - expected)
    if missing or extra or duplicates:
        print("Mutica CLI action audit coverage: FAIL")
        for label, values in (("missing", missing), ("extra", extra), ("duplicate", duplicates)):
            for value in values:
                print(f"{label}: {value}")
        return 1
    print(f"Mutica CLI action audit coverage: PASS ({len(expected)}/{len(actual)} actions, no gaps or duplicates)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
