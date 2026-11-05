#!/usr/bin/env python3
"""Fail-closed checks for the evidence ledger of each acceptance task."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / ".specs/web-delivery-acceptance/evidence"
SECRET_PATTERNS = (
    re.compile(r"(?i)(password|passwd|token|secret|api[_-]?key)\s*[:=]\s*[^\s,;]+"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)mysql(?:\+\w+)?://[^\s/@:]+:[^\s/@]+@"),
)


def fail(message: str) -> int:
    print(f"BLOCKED: {message}")
    return 2


def check_t01() -> int:
    ledger = EVIDENCE / "01-env.md"
    if not ledger.is_file():
        return fail("缺少 T01 环境证据账本")

    content = ledger.read_text(encoding="utf-8")
    required = (
        "实际数据库入口", "业务日志", "guest", "admin", "owner",
        "participant", "operator", "OCR", "阻塞", "批次",
    )
    missing = [item for item in required if item not in content]
    if missing:
        return fail("T01 账本缺少必需证据字段")

    # Do not print the matching content: diagnostics may identify a sensitive value.
    if any(pattern.search(content) for pattern in SECRET_PATTERNS):
        return fail("T01 账本包含疑似凭据字段")

    probe_log = ROOT / "logs/t01-service-probe.jsonl"
    if not probe_log.is_file():
        return fail("缺少项目根 logs 下的实际服务探针记录")
    try:
        rows = [json.loads(line) for line in probe_log.read_text(encoding="utf-8").splitlines() if line]
    except (OSError, json.JSONDecodeError):
        return fail("项目根服务探针记录无法读取或格式无效")
    if not rows or any(not isinstance(row, dict) or not row.get("command") or "exit_code" not in row for row in rows):
        return fail("项目根服务探针记录缺少命令或退出码")
    if any(any(pattern.search(json.dumps(row)) for pattern in SECRET_PATTERNS) for row in rows):
        return fail("项目根服务探针记录包含疑似凭据字段")

    # Actual screenshots/HAR/responses/logs must be scanned before they can be accepted.
    raw_dir = EVIDENCE / "raw"
    if raw_dir.exists() and any(path.is_file() for path in raw_dir.rglob("*")):
        return fail("发现原始证据；当前版本不具备经验证的 OCR/PII 扫描能力")

    if "T01_RESULT=PASS" not in content:
        return fail("环境隔离、数据库入口、业务日志权限、五类身份实权或 OCR 能力仍有未解除阻塞")
    print("PASS: T01 evidence fields and sanitized probe log validated")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    args = parser.parse_args()
    if args.task != "T01":
        print(f"BLOCKED: {args.task} evidence validation is not implemented yet")
        return 2
    return check_t01()


if __name__ == "__main__":
    sys.exit(main())
