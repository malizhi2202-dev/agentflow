#!/usr/bin/env python3
"""Validate T01 evidence states and scan only evidence that actually exists."""

from __future__ import annotations

import argparse
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / ".specs/web-delivery-acceptance/evidence"
RAW = EVIDENCE / "raw"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
SECRET_PATTERNS = (
    ("credential-pattern", re.compile(r"(?i)(password|passwd|token|secret|api[_-]?key)\s*[:=]\s*[^\s,;]+")),
    ("credential-pattern", re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{8,}")),
    ("credential-pattern", re.compile(r"(?i)mysql(?:\+\w+)?://[^\s/@:]+:[^\s/@]+@")),
    ("personal-data-pattern", re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")),
    ("personal-data-pattern", re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)")),
    ("personal-data-pattern", re.compile(r"(?<!\d)(?:\+?1[- .]?)?(?:\(\d{3}\)|\d{3})[- .]\d{3}[- .]\d{4}(?!\d)")),
    ("personal-data-pattern", re.compile(r"(?<!\d)\d{17}[0-9Xx](?!\d)")),
)
STATUS_KEYS = (
    "environment_isolation",
    "service_ownership",
    "database_datasource_schema",
    "business_logs",
    "identity_guest",
    "identity_admin",
    "identity_owner",
    "identity_participant",
    "identity_operator",
    "raw_evidence_inventory",
    "text_evidence_scan",
    "screenshot_ocr",
    "retention_and_access",
)


def blocked(message: str) -> int:
    print(f"BLOCKED: {message}")
    return 2


def scan_text(path: Path) -> bool:
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        print(f"BLOCKED: 原始证据无法按 UTF-8 扫描（位置: {path.relative_to(ROOT)}）")
        return False
    for category, pattern in SECRET_PATTERNS:
        if pattern.search(content):
            print(f"BLOCKED: 原始证据疑似敏感内容（位置: {path.relative_to(ROOT)}; 类别: {category}）")
            return False
    print(f"PASS: 文本原始证据已扫描（位置: {path.relative_to(ROOT)}）")
    return True


def check_t01() -> int:
    ledger = EVIDENCE / "01-env.md"
    if not ledger.is_file():
        return blocked("缺少 T01 环境证据账本")
    content = ledger.read_text(encoding="utf-8")
    if any(pattern.search(content) for _, pattern in SECRET_PATTERNS):
        return blocked("T01 账本包含疑似凭据或个人数据（仅报告位置与类别）")

    statuses: dict[str, str] = {}
    for key, status, rationale in re.findall(
        r"^\s*-\s*([a-z_]+):\s*(PASS|BLOCKED|NOT APPLICABLE)\s*[—-]\s*(.+)$",
        content,
        re.MULTILINE,
    ):
        statuses[key] = status
        print(f"{status}: {key} — {rationale}")
    missing = [key for key in STATUS_KEYS if key not in statuses]
    if missing:
        return blocked("证据账本缺少逐项状态")

    raw_files = sorted(path for path in RAW.rglob("*") if path.is_file()) if RAW.exists() else []
    images = [path for path in raw_files if path.suffix.lower() in IMAGE_SUFFIXES]
    other_files = [path for path in raw_files if path not in images]
    if RAW.exists():
        raw_dirs = [RAW, *(path for path in RAW.rglob("*") if path.is_dir())]
        if any(path.is_symlink() or stat.S_IMODE(path.stat().st_mode) != 0o700 for path in raw_dirs):
            return blocked("原始证据目录存在符号链接或权限不是 0700")
        if any(path.is_symlink() or stat.S_IMODE(path.stat().st_mode) != 0o600 for path in raw_files):
            return blocked("原始证据文件存在符号链接或权限不是 0600")
    if raw_files and statuses["raw_evidence_inventory"] == "NOT APPLICABLE":
        return blocked("存在原始证据但账本标记为 NOT APPLICABLE")
    if not raw_files and statuses["raw_evidence_inventory"] != "NOT APPLICABLE":
        return blocked("无原始证据时 inventory 状态必须为 NOT APPLICABLE")

    text_scan_results = [scan_text(path) for path in other_files]
    scan_ok = all(text_scan_results)
    if other_files and statuses["text_evidence_scan"] != "PASS":
        scan_ok = False
    if not other_files and statuses["text_evidence_scan"] != "NOT APPLICABLE":
        scan_ok = False

    if images:
        ocr = shutil.which("tesseract")
        if not ocr:
            print(f"BLOCKED: 截图原始件需要 OCR，但当前无可用 OCR（{len(images)} 个文件）")
            scan_ok = False
        else:
            for path in images:
                result = subprocess.run([ocr, str(path), "stdout"], capture_output=True, text=True, check=False)
                if result.returncode != 0 or any(pattern.search(result.stdout) for _, pattern in SECRET_PATTERNS):
                    print(f"BLOCKED: 截图 OCR 失败或发现未处置敏感模式（位置: {path.relative_to(ROOT)}; 类别: OCR/credential-pattern）")
                    scan_ok = False
                else:
                    print(f"PASS: 截图 OCR 扫描完成（位置: {path.relative_to(ROOT)}）")
        if statuses["screenshot_ocr"] != "PASS":
            scan_ok = False
    elif statuses["screenshot_ocr"] != "NOT APPLICABLE":
        scan_ok = False

    if any(status != "PASS" and not (key in {"raw_evidence_inventory", "text_evidence_scan", "screenshot_ocr"} and status == "NOT APPLICABLE") for key, status in statuses.items()):
        return blocked("存在 BLOCKED 或不适用条件未正确标记；T01 真实环境/身份前置仍未满足")
    if not scan_ok:
        return blocked("原始证据扫描状态与实际文件不匹配，或扫描失败")
    print("PASS: T01 evidence states and applicable raw-evidence scans validated")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    args = parser.parse_args()
    if args.task != "T01":
        return blocked(f"{args.task} 校验尚未实现")
    return check_t01()


if __name__ == "__main__":
    sys.exit(main())
