#!/usr/bin/env python3
"""Build an exact command/handler inventory for the pinned Mutica Cobra CLI."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


EXPECTED_SHA = "757732a205239357e8893ffbf20b8cb465bc1a83"
ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINTS = ROOT / ".specs/mutica-functional-parity/ENTRYPOINTS.md"
OUTPUT = ROOT / ".specs/mutica-functional-parity/CLI-SEMANTICS.md"


def command_body(source: str, start: int) -> str:
    depth = 0
    index = start
    state = "normal"
    escaped = False
    while index < len(source):
        char = source[index]
        following = source[index + 1] if index + 1 < len(source) else ""
        if state == "normal":
            if char == "/" and following == "/":
                state, index = "line", index + 2
                continue
            if char == "/" and following == "*":
                state, index = "block", index + 2
                continue
            if char == "`":
                state = "raw"
            elif char == '"':
                state = "string"
            elif char == "'":
                state = "rune"
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return source[start + 1:index]
        elif state == "line":
            if char == "\n":
                state = "normal"
        elif state == "block":
            if char == "*" and following == "/":
                state, index = "normal", index + 2
                continue
        elif state == "raw":
            if char == "`":
                state = "normal"
        elif state in {"string", "rune"}:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif (state == "string" and char == '"') or (state == "rune" and char == "'"):
                state = "normal"
        index += 1
    raise ValueError("unterminated cobra.Command literal")


def go_string(literal: str) -> str:
    if literal.startswith("`"):
        return literal[1:-1]
    return json.loads(literal)


def field_value(body: str, name: str) -> str:
    match = re.search(
        rf"(?m)^\s*{re.escape(name)}\s*:\s*(\"(?:\\.|[^\"\\])*\"|`[^`]*`)",
        body,
    )
    return go_string(match.group(1)) if match else ""


def handler_value(body: str) -> str:
    match = re.search(r"(?m)^\s*(?:RunE|Run)\s*:\s*([^,\n]+)", body)
    return match.group(1).strip() if match else "— (parent/container)"


def markdown(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def git(source_root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(source_root), *args], text=True).strip()


def root_mappings() -> dict[str, str]:
    lines = ENTRYPOINTS.read_text(encoding="utf-8").splitlines()
    start = lines.index("## Mutica CLI 命令入口")
    mappings: dict[str, str] = {}
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        match = re.match(r"\| (?:Core|Runtime|Additional) \| `([^`]+)` \|.*\| ([^|]+) \|$", line)
        if match:
            mappings[match.group(1)] = match.group(2).strip()
    return mappings


def command_leaf_mapping(command_path: str, root: str, family_mapping: str) -> tuple[str, str]:
    """Return a narrow candidate map where source review established one.

    Unreviewed roots deliberately retain an explicitly broad family candidate;
    the command tree must never imply that a root-level list is a handler signoff.
    """
    parts = command_path.split()
    args = parts[2:] if len(parts) > 2 else []
    action = args[0] if args else ""
    nested = args[1] if len(args) > 1 else ""
    mappings: dict[str, str] = {}
    if root == "issue":
        if action in {"list", "get", "children", "pull-requests"}:
            mappings["default"] = "ISS-01"
        elif action in {"create", "update", "assign", "status", "reorder"}:
            mappings["default"] = "ISS-02"
        elif action == "comment":
            mappings["default"] = "ISS-03"
        elif action in {"cancel-task", "rerun", "runs", "run-messages", "usage", "timeline"}:
            mappings["default"] = "ISS-04"
        elif action in {"label", "metadata", "property"}:
            mappings["default"] = "ISS-05"
        elif action == "subscriber":
            mappings["default"] = "ISS-07"
        elif action == "search":
            mappings["default"] = "SEARCH-01"
    elif root == "project":
        mappings["default"] = "PRO-03" if action == "resource" else "PRO-01"
    elif root == "label":
        mappings["default"] = "ISS-05; Agent/SKILL 标签关系为 AG-01/SKL-01 交叉引用"
    elif root == "property":
        mappings["default"] = "ISS-05"
    elif root == "autopilot":
        if action in {"create", "get", "list", "update", "delete"}:
            mappings["default"] = "AUTO-01"
        elif action.startswith("trigger-"):
            mappings["default"] = "AUTO-02"
        elif action == "trigger":
            mappings["default"] = "AUTO-02 + AUTO-03"
        elif action == "runs":
            mappings["default"] = "AUTO-04"
    elif root == "workspace":
        if action in {"create", "get", "list"} or (action == "member" and nested == "list"):
            mappings["default"] = "WSP-01"
        elif action == "update":
            mappings["default"] = "WSP-03"
        elif action == "member" and nested == "invite":
            mappings["default"] = "WSP-05"
        elif action == "mcp":
            mappings["default"] = "AG-04"
        elif action in {"switch"}:
            mappings["default"] = "CLI-local profile setting; WSP-01 cross-reference"
    elif root == "repo":
        if action in {"list", "add", "remove"}:
            mappings["default"] = "WSP-03"
        elif action == "checkout":
            mappings["default"] = "PRO-03 + DMN-02"
    elif root == "agent":
        if action == "tasks":
            mappings["default"] = "ISS-04"
        elif action in {"mcp", "skills"}:
            mappings["default"] = "AG-04"
        else:
            mappings["default"] = "AG-01"
    elif root == "squad":
        if action == "member":
            mappings["default"] = "TEAM-02"
        elif action in {"activity", "delete"}:
            mappings["default"] = "TEAM-04"
        else:
            mappings["default"] = "TEAM-01"
    elif root == "runtime":
        if action == "activity":
            mappings["default"] = "RT-ACTIVITY-01"
        elif action == "usage":
            mappings["default"] = "RT-USAGE-01"
        elif action in {"list", "delete", "rename"}:
            mappings["default"] = "RT-01"
        elif action == "update":
            mappings["default"] = "RT-03"
        elif action == "profile":
            mappings["default"] = "RTP-01 (set-path/unset-path 为本机 override 交叉引用)"
    elif root == "auth":
        mappings["default"] = "USER-02 (CLI 本地凭据状态/移除；不等同服务端 session 撤销)"
    elif root == "attachment":
        mappings["default"] = "FILE-UPLOAD-01 + CHAT-01/ISS-07 按当前附件作用域交叉核验"
    if root in {"issue", "project", "label", "property", "autopilot", "workspace", "repo", "agent", "squad", "runtime", "auth", "attachment"}:
        return mappings.get("default", family_mapping), "Handler-specific candidate map; AgentFlow parity/signoff pending"
    return family_mapping, "Root-family candidate only; exact handler mapping pending"
def inventory(source_root: Path) -> tuple[str, list[dict[str, str]]]:
    sha = git(source_root, "rev-parse", "HEAD")
    dirty = git(source_root, "status", "--porcelain=v1")
    if sha != EXPECTED_SHA:
        raise ValueError(f"Mutica SHA mismatch: expected {EXPECTED_SHA}, found {sha}")
    if dirty:
        raise ValueError("Mutica checkout is dirty; refusing to inventory an unfixed source tree")

    commands: dict[str, dict[str, str]] = {}
    parents: dict[str, str] = {}
    for path in sorted((source_root / "server/cmd/multica").glob("*.go")):
        if path.name.endswith("_test.go"):
            continue
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\bvar\s+(\w+)\s*=\s*&cobra\.Command\s*\{", source):
            body = command_body(source, match.end() - 1)
            name = match.group(1)
            commands[name] = {
                "name": name,
                "use": field_value(body, "Use"),
                "short": field_value(body, "Short"),
                "handler": handler_value(body),
                "file": path.relative_to(source_root).as_posix(),
            }


        for match in re.finditer(r"(\w+)\.AddCommand\s*\(([^)]*)\)", source, re.S):
            for child in re.findall(r"\b(\w+)\b", match.group(2)):
                parents[child] = match.group(1)

    if "rootCmd" not in commands:
        raise ValueError("rootCmd declaration not found")
    paths: dict[str, str] = {}

    def visit(name: str, prefix: str = "", ancestors: tuple[str, ...] = ()) -> None:
        if name in ancestors or name not in commands:
            return
        command = commands[name]
        path = f"{prefix} {command['use']}".strip()
        paths[name] = path
        for child, parent in sorted(parents.items()):
            if parent == name:
                visit(child, path, (*ancestors, name))

    visit("rootCmd")
    if len(paths) != 195 or len(commands) != 195:
        raise ValueError(f"expected 195 reachable Cobra command nodes, got reachable={len(paths)}, declarations={len(commands)}")
    if len(set(paths.values())) != len(paths):
        raise ValueError("duplicate command paths detected")

    mapping = root_mappings()
    rows = []
    for name, path in sorted(paths.items(), key=lambda item: item[1]):
        command = commands[name]
        if name == "rootCmd":
            scope, status = "CLI process root", "Structural root; not a product action"
        elif parents.get(name) == "rootCmd":
            root = command["use"].split()[0]
            scope = mapping.get(root, "Unmapped root; review required")
            status = "Root registered; nested command review tracked below"
        elif command["handler"].startswith("—"):
            root_name = path.split()[1] if path.split()[0] == "multica" else path.split()[0]
            scope = mapping.get(root_name, "Unmapped root; review required")
            status = "Structural group; child actions listed below; no independent handler"
        else:
            root_name = path.split()[1] if path.split()[0] == "multica" else path.split()[0]
            family_mapping = mapping.get(root_name, "Unmapped root; review required")
            scope, status = command_leaf_mapping(path, root_name, family_mapping)
        rows.append({
            "path": path,
            "file": command["file"],
            "handler": command["handler"],
            "intent": command["short"] or "—",
            "scope": scope,
            "status": status,
        })
    return sha, rows


def render(sha: str, rows: list[dict[str, str]]) -> str:
    nested_rows = [row for row in rows if len(row["path"].split()) >= 3]
    nested = len(nested_rows)
    executable_nested = sum(not row["handler"].startswith("—") for row in nested_rows)
    groups = nested - executable_nested
    body = [
        "# Mutica CLI 子命令语义签核索引",
        "",
        f"基准 commit：`{sha}`。本表从固定 checkout 的 Go Cobra 命令声明和 `AddCommand` 父子关系生成，共 {len(rows)} 个可达节点：1 个 CLI process root、21 个产品根命令、{nested} 个嵌套 `Use` 声明。其中 {groups} 个仅为命令组容器，{executable_nested} 个有独立 handler 的嵌套操作。",
        "",
        "本表解决命令结构和 `Use → handler` 源码锚点盘点。部分已审命令族具备 handler 级候选叶项映射；其他命令只显示根命令族范围，不能视作精确归属或行为覆盖。所有 action 仍须从 handler 追到 HTTP/API 或本地副作用，并核对身份来源、角色/资源 ACL、错误/重试行为及 AgentFlow 对应证据。候选映射不表示语义验收。",
        "",
        "| 命令路径 | 源文件 | Handler | 源码 Short 行为 | 功能叶项映射 | 语义状态 |",
        "|---|---|---|---|---|---|",
    ]
    body.extend(
        "| `{path}` | `{file}` | `{handler}` | {intent} | {scope} | {status} |".format(
            **{key: markdown(value) for key, value in row.items()}
        )
        for row in rows
    )
    body.extend([
        "",
        "## 当前签核边界",
        "",
        f"- 结构枚举：**{len(rows)}/195** reachable declarations 与固定源码一致。",
        f"- 嵌套命令结构：**{nested}/173** 已展开；其中 **{groups}** 个 group/container 不作为独立产品动作，**{executable_nested}** 个 handler 操作待做逐项语义签核。",
        "- 本文中的命令树和 broad leaf family 是盘点索引，不等于每条命令已确认其具体叶项、HTTP/local side effect、身份、角色或错误行为；这些签核证据必须逐条补齐。",
        "- Not-a-feature 与客户端配置命令依 `ENTRYPOINTS.md` / `SCOPE.md` 说明处理；根层自更新、版本输出等已被本清单标为工具/配置范围，不会误算作服务端缺失功能。",
        "- 重新生成：`python scripts/build_mutica_cli_semantics_index.py --mutica-root /home/malizhi/ai/multica --write`。",
        "",
    ])
    return "\n".join(body)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutica-root", type=Path, required=True)
    parser.add_argument("--write", action="store_true", help="write the generated inventory into the specs")
    parser.add_argument("--check", action="store_true", help="verify the committed inventory matches source")
    args = parser.parse_args()
    sha, rows = inventory(args.mutica_root.resolve())
    rendered = render(sha, rows)
    if args.write:
        OUTPUT.write_text(rendered, encoding="utf-8")
        print(f"wrote {OUTPUT} ({len(rows)} command nodes; semantic review remains pending)")
    elif args.check:
        actual = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if actual != rendered:
            print(f"CLI semantics index stale: regenerate {OUTPUT}")
            return 1
        nested_rows = [row for row in rows if len(row["path"].split()) >= 3]
        nested = len(nested_rows)
        executable = sum(not row["handler"].startswith("—") for row in nested_rows)
        print(f"Mutica CLI semantic index: PASS ({len(rows)}/195 nodes; {nested}/173 nested Use; {executable} executable handlers pending semantic sign-off)")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
