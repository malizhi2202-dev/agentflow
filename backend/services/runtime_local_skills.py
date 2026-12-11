"""Owner-scoped, durable runtime-local skill discovery and import requests."""
from __future__ import annotations

import datetime
import json
import re
import uuid

from models.runtime_local_skill import RuntimeLocalSkillRequest
from models.runtime_registry import RuntimeRegistry
from models.tool import Tool
from services import runtime_registry, runtime_model_discovery
from time_utils import utcnow

PENDING_TIMEOUT_SECONDS = 180
RUNNING_TIMEOUT_SECONDS = 60
REQUEST_RETENTION_SECONDS = 300
MAX_REPORT_BYTES = 1_100_000
MAX_FILES = 100
MAX_FILE_BYTES = 262_144
MAX_TOTAL_FILE_BYTES = 1_000_000
TERMINAL = {"completed", "failed", "timeout", "conflict"}
_SAFE_NAME = re.compile(r"[^\w .()\-]", re.UNICODE)


class NotFound(LookupError):
    pass


class Offline(RuntimeError):
    pass


class InvalidRequest(ValueError):
    pass


def _runtime(db, runtime_id: int, *, owner_id: str | None = None,
             executor_id: str | None = None, require_online: bool = True) -> RuntimeRegistry:
    query = db.query(RuntimeRegistry).filter_by(id=runtime_id)
    if executor_id is not None:
        query = query.filter_by(executor_id=executor_id)
    row = query.populate_existing().with_for_update().first()
    if row is None or (owner_id is not None and row.owner_id != owner_id):
        raise NotFound("运行时不存在")
    if not row.executor_id or not runtime_model_discovery._profile_current(db, row):
        raise Offline("运行时没有有效的本机执行器")
    if require_online and runtime_registry._runtime_status(db, row) != "online":
        raise Offline("运行时离线")
    return row


def _payload(row: RuntimeLocalSkillRequest) -> dict:
    result = json.loads(row.result_json or "{}")
    return {
        "id": row.id, "runtime_id": row.runtime_id, "kind": row.kind,
        "status": row.status, "skill_key": row.skill_key or "",
        "requested_name": row.requested_name or "",
        "action": row.action or "create", "target_tool_id": row.target_tool_id,
        "skills": result.get("skills", []) if row.kind == "discover" else [],
        "supported": result.get("supported", False) if row.kind == "discover" else False,
        "error": row.error or "", "tool_id": row.tool_id,
        "existing_tool_id": result.get("existing_tool_id"),
        "created_at": row.created_at.isoformat() + "Z",
        "updated_at": row.updated_at.isoformat() + "Z",
    }


def _new(db, runtime_id: int, requester_id: str, kind: str, skill_key: str = "",
         requested_name: str = "", action: str = "create", target_tool_id: int | None = None):
    now = utcnow()
    row = RuntimeLocalSkillRequest(
        id=str(uuid.uuid4()), runtime_id=runtime_id, requester_id=requester_id,
        kind=kind, status="pending", skill_key=skill_key, requested_name=requested_name,
        action=action, target_tool_id=target_tool_id, result_json="{}",
        created_at=now, updated_at=now,
    )
    db.add(row)
    db.flush()
    return row


def _expire(row: RuntimeLocalSkillRequest, now: datetime.datetime) -> None:
    if row.status == "pending" and (now - row.created_at).total_seconds() > PENDING_TIMEOUT_SECONDS:
        row.status, row.error, row.updated_at = "timeout", "daemon did not respond within 3 minutes", now
    elif (row.status == "running" and row.run_started_at
          and (now - row.run_started_at).total_seconds() > RUNNING_TIMEOUT_SECONDS):
        row.status, row.error, row.updated_at = "timeout", "daemon did not finish within 60 seconds", now


def _retained(row: RuntimeLocalSkillRequest, now: datetime.datetime) -> bool:
    return (now - row.created_at).total_seconds() <= REQUEST_RETENTION_SECONDS


def initiate(db, runtime_id: int, requester_id: str, kind: str, skill_key: str = "",
             requested_name: str = "", action: str = "create", target_tool_id: int | None = None) -> dict:
    _runtime(db, runtime_id, owner_id=requester_id)
    if kind not in {"discover", "import"}:
        raise InvalidRequest("请求类型无效")
    if kind == "import":
        skill_key = str(skill_key or "").strip()
        if not skill_key or len(skill_key) > 255 or ".." in skill_key or "\\" in skill_key:
            raise InvalidRequest("skill_key 无效")
        requested_name = str(requested_name or "").strip()
        if len(requested_name) > 128:
            raise InvalidRequest("技能名称不能超过 128 个字符")
        if action not in {"create", "overwrite"}:
            raise InvalidRequest("导入动作无效")
        if action == "overwrite":
            if isinstance(target_tool_id, bool) or not isinstance(target_tool_id, int) or target_tool_id <= 0:
                raise InvalidRequest("覆盖操作必须指定目标技能")
            target = db.query(Tool).filter_by(id=target_tool_id, owner_id=requester_id,
                                              type="skill").with_for_update().first()
            if target is None:
                raise NotFound("目标技能不存在")
        elif target_tool_id is not None:
            raise InvalidRequest("新建操作不能指定目标技能")
    # Requests for the same key coalesce while active, preventing repeated UI
    # clicks from scheduling duplicate filesystem reads.
    now = utcnow()
    db.query(RuntimeLocalSkillRequest).filter(
        RuntimeLocalSkillRequest.runtime_id == runtime_id,
        RuntimeLocalSkillRequest.kind != "discover",
        RuntimeLocalSkillRequest.created_at < now - datetime.timedelta(seconds=REQUEST_RETENTION_SECONDS),
    ).delete(synchronize_session=False)
    active = db.query(RuntimeLocalSkillRequest).filter(
        RuntimeLocalSkillRequest.runtime_id == runtime_id,
        RuntimeLocalSkillRequest.requester_id == requester_id,
        RuntimeLocalSkillRequest.kind == kind,
        RuntimeLocalSkillRequest.status.in_(["pending", "running"]),
        RuntimeLocalSkillRequest.skill_key == skill_key,
        RuntimeLocalSkillRequest.requested_name == requested_name,
        RuntimeLocalSkillRequest.action == action,
        RuntimeLocalSkillRequest.target_tool_id == target_tool_id,
    ).with_for_update().order_by(RuntimeLocalSkillRequest.created_at.desc()).first()
    if active:
        _expire(active, utcnow())
        if active.status in {"pending", "running"}:
            result = _payload(active)
            db.commit()
            return result
    row = _new(db, runtime_id, requester_id, kind, skill_key, requested_name, action, target_tool_id)
    result = _payload(row)
    db.commit()
    return result


def get_request(db, runtime_id: int, requester_id: str, request_id: str) -> dict:
    _runtime(db, runtime_id, owner_id=requester_id, require_online=False)
    row = db.query(RuntimeLocalSkillRequest).filter_by(
        id=request_id, runtime_id=runtime_id, requester_id=requester_id).with_for_update().first()
    now = utcnow()
    if row is None or not _retained(row, now):
        raise NotFound("请求不存在")
    _expire(row, now)
    result = _payload(row)
    db.commit()
    return result


def _latest_discovery(db, runtime_id: int):
    return db.query(RuntimeLocalSkillRequest).filter_by(
        runtime_id=runtime_id, kind="discover").order_by(
            RuntimeLocalSkillRequest.created_at.desc(), RuntimeLocalSkillRequest.id.desc()).first()


def _discovery_due(row, now) -> bool:
    if row is None:
        return True
    if row.status in {"pending", "running"}:
        return False
    interval = 900
    if row.status != "completed":
        interval = 120
    elif not json.loads(row.result_json or "{}").get("supported", False):
        interval = 3600
    return (now - row.updated_at).total_seconds() >= interval


def snapshot(db, runtime_id: int, requester_id: str) -> dict:
    _runtime(db, runtime_id, owner_id=requester_id, require_online=False)
    row = _latest_discovery(db, runtime_id)
    if row is None:
        db.commit()
        return {"runtime_id": runtime_id, "status": "never_scanned", "supported": None,
                "skills": [], "updated_at": None, "error": ""}
    _expire(row, utcnow())
    result = _payload(row)
    db.commit()
    return result


def claim(db, runtime_id: int, executor_id: str) -> dict | None:
    runtime = _runtime(db, runtime_id, executor_id=executor_id)
    now = utcnow()
    rows = db.query(RuntimeLocalSkillRequest).filter_by(
        runtime_id=runtime_id, status="pending").order_by(
            RuntimeLocalSkillRequest.created_at, RuntimeLocalSkillRequest.id
        ).with_for_update().limit(10).all()
    for row in rows:
        _expire(row, now)
        if row.status != "pending":
            continue
        row.status, row.run_started_at, row.updated_at = "running", now, now
        result = _payload(row)
        db.commit()
        return result
    # _runtime holds this runtime row lock through commit: concurrent daemon
    # polls and manual discovery cannot create duplicate active requests.
    latest = _latest_discovery(db, runtime_id)
    if latest is not None:
        _expire(latest, now)
    if _discovery_due(latest, now):
        row = _new(db, runtime_id, runtime.owner_id, "discover")
        row.status, row.run_started_at, row.updated_at = "running", now, now
        result = _payload(row)
        db.commit()
        return result
    db.commit()
    return None


def _normalize_skills(value) -> list[dict]:
    if not isinstance(value, list) or len(value) > 500:
        raise InvalidRequest("技能列表必须是至多 500 项的数组")
    output, seen = [], set()
    for item in value:
        if not isinstance(item, dict):
            raise InvalidRequest("技能条目无效")
        key, name, provider = item.get("key"), item.get("name"), item.get("provider")
        if not all(isinstance(v, str) and v.strip() for v in (key, name, provider)):
            raise InvalidRequest("技能条目缺少 key/name/provider")
        key = key.strip()
        if len(key) > 255 or key in seen:
            raise InvalidRequest("技能 key 重复或过长")
        seen.add(key)
        source = item.get("source_path", "")
        if not isinstance(source, str) or len(source) > 1024:
            raise InvalidRequest("技能来源路径无效")
        file_count = item.get("file_count", 0)
        if not isinstance(file_count, int) or not 0 <= file_count <= MAX_FILES:
            raise InvalidRequest("技能文件数无效")
        output.append({"key": key, "name": item["name"].strip()[:128],
                       "description": str(item.get("description") or "")[:1000],
                       "source_path": source, "provider": provider.strip()[:32],
                       "file_count": file_count})
    return output


def _normalize_bundle(value: object) -> dict:
    if not isinstance(value, dict):
        raise InvalidRequest("技能包无效")
    name = value.get("name")
    files = value.get("files")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
        raise InvalidRequest("技能名称无效")
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise InvalidRequest("技能文件必须为 1 至 100 个")
    normalized, seen, total = [], set(), 0
    for entry in files:
        if not isinstance(entry, dict):
            raise InvalidRequest("技能文件项无效")
        path, content = entry.get("path"), entry.get("content")
        if not isinstance(path, str) or not path or len(path) > 512 or path.startswith(("/", "\\")):
            raise InvalidRequest("技能文件路径无效")
        path = path.replace("\\", "/")
        parts = path.split("/")
        if any(part in {"", ".", ".."} for part in parts) or ":" in parts[0]:
            raise InvalidRequest("技能文件路径越界")
        if path in seen:
            raise InvalidRequest("技能文件路径重复")
        seen.add(path)
        if not isinstance(content, str):
            raise InvalidRequest("技能文件内容必须为文本")
        size = len(content.encode("utf-8"))
        if size > MAX_FILE_BYTES:
            raise InvalidRequest("单个技能文件超过大小限制")
        total += size
        if total > MAX_TOTAL_FILE_BYTES:
            raise InvalidRequest("技能包超过大小限制")
        normalized.append({"path": path, "content": content})
    main = next((file["content"] for file in normalized if file["path"].lower() == "skill.md"), "")
    content_md = value.get("content_md") or main
    if not isinstance(content_md, str) or len(content_md.encode("utf-8")) > MAX_FILE_BYTES:
        raise InvalidRequest("技能主文件无效或过大")
    return {"name": _SAFE_NAME.sub("", name.strip())[:128],
            "description": str(value.get("description") or "")[:2000],
            "content_md": content_md, "files_json": normalized}


def report(db, runtime_id: int, executor_id: str, request_id: str, body: dict) -> dict:
    _runtime(db, runtime_id, executor_id=executor_id)
    row = db.query(RuntimeLocalSkillRequest).filter_by(
        id=request_id, runtime_id=runtime_id).with_for_update().first()
    now = utcnow()
    if row is None or not _retained(row, now):
        raise NotFound("请求不存在")
    _expire(row, now)
    if row.status in TERMINAL:
        db.commit()
        return {"status": "ok"}
    if row.status != "running" or not isinstance(body, dict) or body.get("status") not in {"completed", "failed"}:
        raise InvalidRequest("技能回报状态无效")
    if len(json.dumps(body, ensure_ascii=False).encode("utf-8")) > MAX_REPORT_BYTES:
        raise InvalidRequest("技能回报超过大小限制")
    if body["status"] == "failed":
        row.status, row.error = "failed", str(body.get("error") or "技能操作失败")[:500]
    elif row.kind == "discover":
        skills = _normalize_skills(body.get("skills", []))
        supported = body.get("supported", True)
        if not isinstance(supported, bool):
            raise InvalidRequest("supported 必须为布尔值")
        row.status, row.result_json = "completed", json.dumps(
            {"skills": skills, "supported": supported}, ensure_ascii=False)
    else:
        bundle = _normalize_bundle(body.get("skill"))
        if row.requested_name:
            bundle["name"] = _SAFE_NAME.sub("", row.requested_name)[:128]
        if not bundle["name"]:
            raise InvalidRequest("技能名称无效")
        if row.action == "overwrite":
            existing = db.query(Tool).filter_by(
                id=row.target_tool_id, owner_id=row.requester_id, type="skill").with_for_update().first()
            if existing is None:
                row.status, row.error = "failed", "目标技能已删除或不再归你所有"
            else:
                existing.name = bundle["name"]
                existing.description = bundle["description"]
                existing.content_md = bundle["content_md"]
                existing.files_json = bundle["files_json"]
                existing.updated_at = now
                row.status, row.tool_id = "completed", existing.id
        else:
            existing = db.query(Tool).filter(
                Tool.type == "skill", Tool.owner_id == row.requester_id,
                Tool.name == bundle["name"], Tool.status == "active").with_for_update().first()
            if existing:
                row.status = "conflict"
                row.result_json = json.dumps({"existing_tool_id": existing.id})
            else:
                tool = Tool(owner_id=row.requester_id, owner_kind="personal", type="skill",
                            name=bundle["name"], description=bundle["description"],
                            content_md=bundle["content_md"], files_json=bundle["files_json"],
                            config_json={}, status="active", visibility="private")
                db.add(tool)
                db.flush()
                row.status, row.tool_id = "completed", tool.id
    row.updated_at = now
    db.commit()
    return {"status": "ok"}
