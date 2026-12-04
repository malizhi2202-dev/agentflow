#!/usr/bin/env python3
"""Run one deterministic slice of the backend suite in its own disposable MySQL DB."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "backend" / "tests"


def modules_for_shard(index: int, count: int) -> list[str]:
    if count < 1 or not 0 <= index < count:
        raise ValueError("shard index must be within shard count")
    modules = [f"tests.{path.stem}" for path in sorted(TESTS.glob("test_*.py"))]
    return modules[index::count]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shard", type=int, required=True)
    parser.add_argument("--shards", type=int, required=True)
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    modules = modules_for_shard(args.shard, args.shards)
    if not modules:
        parser.error("shard contains no tests")
    print(f"Backend shard {args.shard + 1}/{args.shards}: {len(modules)} modules", flush=True)
    if args.list:
        print("\n".join(modules))
        return 0
    return subprocess.call([
        sys.executable, str(ROOT / "scripts" / "run_backend_mysql_tests.py"),
        "-m", "unittest", *modules,
    ], cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
