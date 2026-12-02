#!/usr/bin/env python3
"""Check the frozen T09 leaf ledger without rerunning product tests."""
from collections import Counter
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / ".specs/mutica-functional-parity/evidence/T09-LEAF-ACCEPTANCE-LEDGER-SEED-2026-11-29.md"
TASK = ROOT / ".specs/mutica-functional-parity/TASK.md"
STATUSES = {"partial evidence", "unassessed", "verified aligned", "verified intentional difference", "blocked", "excluded"}


def main() -> int:
    source = LEDGER.read_text()
    rows = []
    for line in source.splitlines():
        if not re.match(r"^\| `[A-Z][A-Z0-9-]+` \|", line):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 6:
            raise ValueError(f"ledger row has {len(cells)} columns: {line[:100]}")
        leaf_id = cells[0].strip("`")
        status = cells[-1].strip("`")
        if status not in STATUSES:
            raise ValueError(f"unknown status for {leaf_id}: {status}")
        rows.append((leaf_id, status))
    ids = [leaf_id for leaf_id, _ in rows]
    if len(ids) != 80 or len(set(ids)) != 80:
        raise ValueError(f"expected 80 unique leaves, found {len(ids)} rows / {len(set(ids))} IDs")
    counts = Counter(status for _, status in rows)
    summary = (f"{counts['partial evidence']} partial evidence / "
               f"{counts['unassessed']} unassessed / "
               f"{counts['verified aligned']} verified aligned / "
               f"{counts['verified intentional difference']} verified intentional difference")
    if (f"**{counts['partial evidence']} partial evidence**" not in source or
            f"**{counts['unassessed']} unassessed**" not in source or
            f"**{counts['verified aligned']} verified aligned**" not in source or
            f"**{counts['verified intentional difference']} verified intentional difference**" not in source):
        raise ValueError("ledger header counts disagree with rows")
    task = TASK.read_text()
    current = task.split("## T09 当前卡点", 1)[-1].split("## ", 1)[0]
    if (f"**{counts['partial evidence']} 项 `partial evidence`、"
            f"{counts['unassessed']} 项 `unassessed`、"
            f"{counts['verified aligned']} 项 `verified aligned`、"
            f"{counts['verified intentional difference']} 项 `verified intentional difference`**") not in current:
        raise ValueError("current T09 task summary disagrees with ledger")
    print(f"80 unique leaves: {summary}; task summary matches")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
