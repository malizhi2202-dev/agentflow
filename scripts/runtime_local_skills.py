"""Safe discovery/import of user-level local skills on an AgentFlow runtime host."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path, PurePosixPath

MAX_FILE_BYTES = 262_144
MAX_TOTAL_BYTES = 1_000_000
MAX_FILES = 100
MAX_DEPTH = 4
_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---(?:\s*\n|\Z)", re.DOTALL)


def _roots(provider: str, home: Path, *, use_environment: bool = True) -> list[tuple[str, Path]]:
    if provider == "codex":
        codex_home = Path((os.environ.get("CODEX_HOME") if use_environment else None) or home / ".codex").expanduser()
        specific = codex_home / "skills"
    elif provider == "dsh":
        dsh_home = Path((os.environ.get("DSH_HOME") if use_environment else None) or home / ".dsh").expanduser()
        specific = dsh_home / "skills"
    elif provider == "hermes":
        hermes_home = Path((os.environ.get("HERMES_HOME") if use_environment else None) or home / ".hermes").expanduser()
        specific = hermes_home / "skills"
    elif provider in {"claude", "claude_code"}:
        specific = home / ".claude" / "skills"
    else:
        return []
    return [("provider", specific), ("universal", home / ".agents" / "skills")]


def _metadata(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    match = _FRONTMATTER.match(text)
    values: dict[str, str] = {}
    if match:
        lines = match.group(1).splitlines()
        index = 0
        while index < len(lines):
            line = lines[index]
            index += 1
            # Only top-level metadata; nested mappings must not overwrite it.
            if line[:1].isspace():
                continue
            key, sep, value = line.partition(":")
            if not sep or key.strip() not in {"name", "description"}:
                continue
            value = value.strip()
            marker = value.split("#", 1)[0].strip()
            if marker in {">", ">-", "|", "|-"}:
                block = []
                while index < len(lines):
                    candidate = lines[index]
                    if candidate.strip() and not candidate[:1].isspace():
                        break
                    block.append(candidate)
                    index += 1
                indent = min((len(row) - len(row.lstrip(" "))
                              for row in block if row.strip()), default=0)
                block = [row[indent:] if row.strip() else "" for row in block]
                if marker.startswith("|"):
                    value = "\n".join(block)
                else:
                    pieces = []
                    for offset, row in enumerate(block):
                        if offset:
                            previous = block[offset - 1]
                            if not row or previous.startswith(" ") or row.startswith(" "):
                                pieces.append("\n")
                            elif previous:
                                pieces.append(" ")
                        pieces.append(row)
                    value = "".join(pieces)
                value = value.rstrip("\n")
                if value and not marker.endswith("-"):
                    value += "\n"
            elif len(value) >= 2 and value[0] == value[-1] == "'":
                value = value[1:-1].replace("''", "'")
            elif len(value) >= 2 and value[0] == value[-1] == '"':
                try:
                    value = json.loads(value)
                except (ValueError, TypeError):
                    value = value[1:-1]
            values[key.strip()] = value
    return values.get("name", path.parent.name)[:128], values.get("description", "")[:1000]


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _iter_skill_dirs(root: Path):
    if not root.exists() or not root.is_dir() or root.is_symlink():
        return
    root_real = root.resolve()
    for current, dirs, files in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        depth = len(current_path.relative_to(root).parts)
        dirs[:] = [name for name in dirs
                   if not name.startswith(".")
                   and name.lower() not in {"license", "licenses"}
                   and not (current_path / name).is_symlink()
                   and depth < MAX_DEPTH]
        if "SKILL.md" not in files:
            continue
        main = current_path / "SKILL.md"
        if main.is_symlink() or not _inside(main.resolve(), root_real):
            continue
        yield current_path
        dirs[:] = []


def _key(provider: str, root_kind: str, root: Path, skill_dir: Path) -> str:
    rel = skill_dir.relative_to(root).as_posix()
    return f"{provider}:{root_kind}:{rel}"


def list_local_skills(provider: str, *, home: Path | None = None) -> tuple[list[dict], bool]:
    use_environment = home is None
    home = (home or Path.home()).resolve()
    roots = _roots(provider, home, use_environment=use_environment)
    if not roots:
        return [], False
    rows, seen = [], set()
    for root_kind, root in roots:
        root = root.expanduser()
        if not root.exists():
            continue
        for skill_dir in _iter_skill_dirs(root):
            key = _key(provider, root_kind, root, skill_dir)
            if key in seen:
                continue
            seen.add(key)
            main = skill_dir / "SKILL.md"
            if main.stat().st_size > MAX_FILE_BYTES:
                continue
            try:
                name, description = _metadata(main)
            except (OSError, UnicodeError):
                continue
            count = _safe_file_count(skill_dir)
            if count is None:
                continue
            try:
                source_path = "~" + "/" + skill_dir.relative_to(home).as_posix()
            except ValueError:
                source_path = "[configured skills root]/" + skill_dir.relative_to(root).as_posix()
            rows.append({"key": key, "name": name, "description": description,
                         "source_path": source_path, "provider": provider,
                         "file_count": count})
    rows.sort(key=lambda row: row["key"])
    return rows, True


def _safe_files(skill_dir: Path) -> list[dict]:
    files: list[dict] = []
    total = 0
    for current, dirs, names in os.walk(skill_dir, topdown=True, followlinks=False):
        current_path = Path(current)
        dirs[:] = [name for name in dirs if not name.startswith(".")
                   and not (current_path / name).is_symlink()]
        for name in sorted(names):
            if name.startswith(".") or name.lower() in {"license", "license.md", "license.txt"}:
                continue
            path = current_path / name
            if path.is_symlink() or not path.is_file():
                continue
            try:
                rel = path.relative_to(skill_dir).as_posix()
                size = path.stat().st_size
                if size > MAX_FILE_BYTES:
                    raise ValueError("技能单个文件超过 256 KiB")
                data = path.read_bytes()
                text = data.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                # Binary assets are not silently corrupted into replacement
                # characters; the import only contains losslessly portable text.
                continue
            except OSError as exc:
                raise ValueError("无法读取技能文件") from exc
            if "\x00" in text:
                continue
            total += len(data)
            if total > MAX_TOTAL_BYTES:
                raise ValueError("技能包超过 1 MiB")
            files.append({"path": rel, "content": text})
            if len(files) > MAX_FILES:
                raise ValueError("技能文件超过 100 个")
    if not any(item["path"].lower() == "skill.md" for item in files):
        raise ValueError("技能缺少 SKILL.md")
    return files


def _safe_file_count(skill_dir: Path) -> int | None:
    try:
        return len(_safe_files(skill_dir))
    except (OSError, ValueError):
        return None


def load_local_skill_bundle(provider: str, key: str, *, home: Path | None = None) -> tuple[dict | None, bool]:
    use_environment = home is None
    home = (home or Path.home()).resolve()
    roots = _roots(provider, home, use_environment=use_environment)
    if not roots:
        return None, False
    parts = key.split(":", 2) if isinstance(key, str) else []
    if len(parts) != 3 or parts[0] != provider or parts[1] not in {"provider", "universal"}:
        raise ValueError("技能 key 无效")
    rel = PurePosixPath(parts[2])
    if rel.is_absolute() or not rel.parts or any(part in {"", ".", ".."} for part in rel.parts):
        raise ValueError("技能 key 路径越界")
    for root_kind, root in roots:
        if root_kind != parts[1]:
            continue
        root = root.expanduser()
        root_real = root.resolve(strict=True)
        candidate = root / Path(*rel.parts)
        # Do not follow a symlinked skill directory or any symlinked ancestor.
        cursor = root
        for part in rel.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError("技能路径不能经过符号链接")
        candidate_real = candidate.resolve(strict=True)
        if not _inside(candidate_real, root_real) or not candidate_real.is_dir():
            raise ValueError("技能路径越界")
        main = candidate_real / "SKILL.md"
        if not main.is_file() or main.is_symlink():
            raise ValueError("技能源已不存在")
        files = _safe_files(candidate_real)
        content = next(item["content"] for item in files if item["path"].lower() == "skill.md")
        name, description = _metadata(main)
        return ({"name": name, "description": description, "content_md": content,
                 "files": files}, True)
    raise ValueError("技能来源不属于当前运行时")
