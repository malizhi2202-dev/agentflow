"""Agent 资料源 + 跨渠道记忆 API."""
from time_utils import utcnow
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, UploadFile, File, Form
from sqlalchemy import func
from sqlalchemy.orm import Session
from database import get_db
from models.knowledge_source import KnowledgeSource, SOURCE_TYPES
from models.agent_memory import AgentMemory, CHANNELS, MEMORY_TYPES
from models.memory_space import AgentMemorySpaceMount, MemorySpace
from models.project import Project
from models.rsi import AgentRsiMemoryMount, Memory
import datetime
import os
import threading

def _workspace_context(request: Request, db: Session = Depends(get_db)) -> None:
    user = _user(request)
    from services.workspaces import user_in_workspace
    request.state.workspace_user = user_in_workspace(
        db, user, request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    )


router = APIRouter(prefix="/api/agents", tags=["agent-knowledge"], dependencies=[Depends(_workspace_context)])
MEMORY_EXPIRY_CLEANUP_BATCH_SIZE = 500
MEMORY_API_MAX_LIMIT = 200


def _validated_memory_limit(value, default: int) -> int:
    """Bound user-facing memory reads so callers cannot request unbounded rows."""
    if value is None:
        return default
    if type(value) is not int or not 1 <= value <= MEMORY_API_MAX_LIMIT:
        raise HTTPException(
            status_code=422,
            detail=f"limit 必须是 1 到 {MEMORY_API_MAX_LIMIT} 之间的整数",
        )
    return value


def _cleanup_expired_memory_batch(db: Session, agent_id: int, owner_id: str,
                                  now: datetime.datetime) -> int:
    """Delete a bounded batch of this caller's expired memories for one Agent."""
    expired_ids = [row[0] for row in db.query(AgentMemory.id).filter(
        AgentMemory.agent_id == agent_id,
        AgentMemory.owner_id == owner_id,
        AgentMemory.expires_at.isnot(None),
        AgentMemory.expires_at < now,
    ).order_by(AgentMemory.id.asc()).limit(MEMORY_EXPIRY_CLEANUP_BATCH_SIZE).all()]
    if not expired_ids:
        return 0
    return db.query(AgentMemory).filter(
        AgentMemory.id.in_(expired_ids),
        AgentMemory.agent_id == agent_id,
        AgentMemory.owner_id == owner_id,
        AgentMemory.expires_at.isnot(None),
        AgentMemory.expires_at < now,
    ).delete(synchronize_session=False)


def _user(request: Request) -> dict:
    # P0-1：身份只由中间件注入（cookie > Bearer > debug 三重 opt-in）；缺省即 401
    user = getattr(request.state, "workspace_user", None) or getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _uid(request: Request) -> str:
    return _user(request).get("id", "admin")


def _source_owner(agent_id: int, request: Request, db: Session) -> str:
    """调用公开Agent不授予修改其资料源或读取连接配置的权限。"""
    from models.agent import Agent
    owner_id = _uid(request)
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.owner_id == owner_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    return owner_id


def _can_use_memory_space(db: Session, space: MemorySpace | None, user: dict) -> bool:
    """Keep Agent mounts aligned with project-memory read permissions."""
    if space is None:
        return False
    project_query = db.query(Project).filter(Project.id == space.project_id)
    if user.get("workspace_id") is not None:
        project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
    project = project_query.first()
    if project is None or project.owner_id != space.owner_id:
        return False
    if space.visibility == "public":
        return True
    from services.project_access import can_use_project
    return can_use_project(db, project, user)


def _memory_space_dict_for_user(db: Session, space: MemorySpace, user: dict) -> dict:
    """Serialize a readable space without exposing an unreadable parent Project."""
    result = space.to_dict()
    project_query = db.query(Project).filter(Project.id == space.project_id)
    if user.get("workspace_id") is not None:
        project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
    project = project_query.first()
    if project is None or project.owner_id != space.owner_id:
        result.pop("project_id", None)
        result.pop("owner_id", None)
        return result

    from auth import is_admin
    from services.project_access import can_read_project, is_project_member
    if not can_read_project(db, project, user):
        result.pop("project_id", None)
        result.pop("owner_id", None)
        return result

    user_id = str(user.get("id") or "")
    public_outsider = (
        project.visibility == "public"
        and not is_admin(user)
        and project.owner_id != user_id
        and not is_project_member(db, project.id, user_id)
    )
    if public_outsider:
        result.pop("owner_id", None)
    return result


def _get_agent_domain_id(agent_id: int, db: Session) -> int | None:
    """获取 agent 的 domain_id，用于记忆隔离."""
    from models.agent import Agent
    ag = db.query(Agent).filter(Agent.id == agent_id).first()
    return ag.domain_id if ag else None


def _memory_domain_for_agent(agent_id: int, requested_domain_id, db: Session) -> int | None:
    """Use the Agent's assigned memory domain; callers cannot override it."""
    actual_domain_id = _get_agent_domain_id(agent_id, db)
    if requested_domain_id is None:
        return actual_domain_id
    if type(requested_domain_id) is not int or requested_domain_id != actual_domain_id:
        raise HTTPException(status_code=400, detail="domain_id 必须与 Agent 当前记忆域一致")
    return actual_domain_id


def _visibility(value) -> str:
    if value not in ("private", "public"):
        raise HTTPException(status_code=400, detail="公开范围只能是 private 或 public")
    return value


@router.get("/{agent_id}/memory-spaces")
def list_agent_memory_spaces(agent_id: int, request: Request, db: Session = Depends(get_db)):
    """List explicit Agent mounts; revoked public access remains visible as unavailable."""
    owner_id = _source_owner(agent_id, request, db)
    actor = _user(request)
    mounts = db.query(AgentMemorySpaceMount).filter(
        AgentMemorySpaceMount.agent_id == agent_id
    ).order_by(AgentMemorySpaceMount.id.asc()).all()
    result = []
    for mount in mounts:
        space = db.query(MemorySpace).filter(MemorySpace.id == mount.memory_space_id).first()
        available = _can_use_memory_space(db, space, actor)
        result.append({
            "id": mount.id, "agent_id": agent_id, "memory_space_id": mount.memory_space_id,
            "available": available,
            "memory_space": _memory_space_dict_for_user(db, space, actor) if available else None,
            "created_at": mount.created_at.isoformat() if mount.created_at else None,
        })
    return result


@router.post("/{agent_id}/memory-spaces")
def mount_agent_memory_space(agent_id: int, payload: dict, request: Request,
                             db: Session = Depends(get_db)):
    owner_id = _source_owner(agent_id, request, db)
    try:
        space_id = int(payload.get("memory_space_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="memory_space_id 无效")
    space = db.query(MemorySpace).filter(MemorySpace.id == space_id).first()
    if not space or not _can_use_memory_space(db, space, _user(request)):
        raise HTTPException(status_code=404, detail="记忆空间不存在或无权挂载")
    mount = db.query(AgentMemorySpaceMount).filter(
        AgentMemorySpaceMount.agent_id == agent_id,
        AgentMemorySpaceMount.memory_space_id == space.id,
    ).first()
    if not mount:
        mount = AgentMemorySpaceMount(
            agent_id=agent_id, memory_space_id=space.id, mounted_by=owner_id
        )
        db.add(mount)
        db.commit()
        db.refresh(mount)
    return {"id": mount.id, "agent_id": agent_id, "memory_space_id": space.id,
            "available": True, "memory_space": _memory_space_dict_for_user(db, space, _user(request)),
            "created_at": mount.created_at.isoformat() if mount.created_at else None}


@router.delete("/{agent_id}/memory-spaces/{space_id}")
def unmount_agent_memory_space(agent_id: int, space_id: int, request: Request,
                               db: Session = Depends(get_db)):
    _source_owner(agent_id, request, db)
    mount = db.query(AgentMemorySpaceMount).filter(
        AgentMemorySpaceMount.agent_id == agent_id,
        AgentMemorySpaceMount.memory_space_id == space_id,
    ).first()
    if not mount:
        raise HTTPException(status_code=404, detail="挂载不存在")
    db.delete(mount)
    db.commit()
    return {"ok": True}


@router.get("/{agent_id}/mounted-memories")
def list_agent_mounted_memories(agent_id: int, request: Request,
                                db: Session = Depends(get_db)):
    """List an owner's live RSI Memory references; unavailable edges remain visible."""
    owner_id = _source_owner(agent_id, request, db)
    from services.rsi_service import memory_dict_for_user, memory_is_usable_by

    mounts = db.query(AgentRsiMemoryMount).filter_by(agent_id=agent_id).order_by(
        AgentRsiMemoryMount.id.asc()).all()
    result = []
    for mount in mounts:
        memory = db.query(Memory).filter(Memory.id == mount.memory_id).first()
        available = bool(memory and memory_is_usable_by(
            memory, owner_id, agent_owner_id=owner_id, db=db))
        result.append({
            "id": mount.id, "agent_id": agent_id, "memory_id": mount.memory_id,
            "available": available,
            "memory": memory_dict_for_user(memory, owner_id, db=db) if available else None,
            "created_at": mount.created_at.isoformat() if mount.created_at else None,
        })
    return result


@router.post("/{agent_id}/mounted-memories")
def mount_agent_rsi_memory(agent_id: int, payload: dict, request: Request,
                           db: Session = Depends(get_db)):
    """Mount one owned/public promoted RSI Memory as a live reference."""
    owner_id = _source_owner(agent_id, request, db)
    try:
        memory_id = int(payload.get("memory_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="memory_id 无效")
    memory = db.query(Memory).filter(Memory.id == memory_id).first()
    from services.rsi_service import memory_dict_for_user, memory_is_usable_by
    if not memory or not memory_is_usable_by(
            memory, owner_id, agent_owner_id=owner_id, db=db):
        raise HTTPException(status_code=404, detail="记忆不存在或当前不可挂载")
    mount = db.query(AgentRsiMemoryMount).filter_by(
        agent_id=agent_id, memory_id=memory.id,
    ).first()
    if mount is None:
        mount = AgentRsiMemoryMount(agent_id=agent_id, memory_id=memory.id,
                                    mounted_by=owner_id)
        db.add(mount)
        db.commit()
        db.refresh(mount)
    return {
        "id": mount.id, "agent_id": agent_id, "memory_id": memory.id,
        "available": True, "memory": memory_dict_for_user(memory, owner_id, db=db),
        "created_at": mount.created_at.isoformat() if mount.created_at else None,
    }


@router.delete("/{agent_id}/mounted-memories/{memory_id}")
def unmount_agent_rsi_memory(agent_id: int, memory_id: int, request: Request,
                             db: Session = Depends(get_db)):
    """Remove a mount even after its public source has been revoked."""
    _source_owner(agent_id, request, db)
    mount = db.query(AgentRsiMemoryMount).filter_by(
        agent_id=agent_id, memory_id=memory_id,
    ).first()
    if mount is None:
        raise HTTPException(status_code=404, detail="挂载不存在")
    db.delete(mount)
    db.commit()
    return {"ok": True}


# ═══════════════════════════════════════════
# 资料源 CRUD
# ═══════════════════════════════════════════

@router.get("/{agent_id}/knowledge-sources")
def list_sources(agent_id: int, request: Request, tag: str | None = None, db: Session = Depends(get_db)):
    """获取 Agent 的所有资料源，支持按标签过滤."""
    owner_id = _source_owner(agent_id, request, db)
    q = db.query(KnowledgeSource).filter(
        KnowledgeSource.agent_id == agent_id,
        KnowledgeSource.owner_id == owner_id,
    )
    # 标签过滤
    if tag:
        from models.knowledge_tag import KnowledgeTag, KnowledgeSourceTag
        # 查找匹配 tag name 的 source_id 列表
        tag_obj = db.query(KnowledgeTag).filter(
            KnowledgeTag.name == tag,
            KnowledgeTag.owner_id == owner_id,
        ).first()
        if tag_obj:
            source_ids = db.query(KnowledgeSourceTag.source_id).filter(
                KnowledgeSourceTag.tag_id == tag_obj.id
            ).all()
            sid_list = [row[0] for row in source_ids]
            q = q.filter(KnowledgeSource.id.in_(sid_list))
        else:
            # tag 不存在，返回空结果
            return []
    sources = q.order_by(KnowledgeSource.created_at.desc()).all()
    # 附加标签信息
    result = []
    for s in sources:
        d = _source_dict(s, agent_id)
        # 查询标签
        from models.knowledge_tag import KnowledgeTag, KnowledgeSourceTag
        tag_rows = db.query(KnowledgeTag).join(
            KnowledgeSourceTag, KnowledgeSourceTag.tag_id == KnowledgeTag.id
        ).filter(KnowledgeSourceTag.source_id == s.id).all()
        d["tags"] = [t.to_dict() for t in tag_rows]
        result.append(d)
    return result


@router.post("/{agent_id}/knowledge-sources")
def create_source(agent_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """为 Agent 添加资料源."""
    owner_id = _source_owner(agent_id, request, db)
    stype = payload.get("source_type", "http_api")
    if stype not in SOURCE_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的类型: {stype}，支持: {SOURCE_TYPES}")
    visibility = _visibility(payload.get("visibility", "private"))

    ks = KnowledgeSource(
        agent_id=agent_id,
        owner_id=owner_id,
        name=payload.get("name", ""),
        source_type=stype,
        url=payload.get("url", ""),
        config_json=payload.get("config_json", {}),
        enabled=payload.get("enabled", True),
        description=payload.get("description", ""),
        visibility=visibility,
    )
    db.add(ks)
    db.commit()
    db.refresh(ks)
    return {"ok": True, "source": _source_dict(ks, agent_id)}


@router.put("/{agent_id}/knowledge-sources/{source_id}")
def update_source(agent_id: int, source_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """更新资料源配置."""
    owner_id = _source_owner(agent_id, request, db)
    ks = db.query(KnowledgeSource).filter(
        KnowledgeSource.id == source_id,
        KnowledgeSource.agent_id == agent_id,
        KnowledgeSource.owner_id == owner_id,
    ).with_for_update().first()
    if not ks:
        raise HTTPException(status_code=404, detail="资料源不存在")

    index_inputs_changed = any(
        field in payload and getattr(ks, field) != payload[field]
        for field in ("source_type", "url", "config_json")
    )
    visibility_changed = "visibility" in payload and ks.visibility != payload["visibility"]
    if "visibility" in payload:
        payload["visibility"] = _visibility(payload["visibility"])
        visibility_changed = ks.visibility != payload["visibility"]
    enabled_changed = "enabled" in payload and ks.enabled != payload["enabled"]
    for field in ["name", "source_type", "url", "config_json", "enabled", "description", "visibility"]:
        if field in payload:
            setattr(ks, field, payload[field])
    # A source's cached AgentMemory chunks are only valid for the source
    # configuration that produced them. There is no in-place refresh endpoint
    # for connection edits; stop exposing that old snapshot until re-indexed.
    if index_inputs_changed:
        ks.status = "stale"
    if index_inputs_changed or enabled_changed or visibility_changed:
        ks.index_generation += 1
        if enabled_changed and ks.status in ("uploading", "processing", "indexing"):
            ks.status = "stale"
    ks.updated_at = utcnow()
    db.commit()
    db.refresh(ks)
    return {"ok": True, "source": _source_dict(ks, agent_id)}


@router.delete("/{agent_id}/knowledge-sources/{source_id}")
def delete_source(agent_id: int, source_id: int, request: Request, db: Session = Depends(get_db)):
    """删除资料源."""
    import json

    owner_id = _source_owner(agent_id, request, db)
    ks = db.query(KnowledgeSource).filter(
        KnowledgeSource.id == source_id,
        KnowledgeSource.agent_id == agent_id,
        KnowledgeSource.owner_id == owner_id,
    ).with_for_update().first()
    if not ks:
        raise HTTPException(status_code=404, detail="资料源不存在")
    retained_path = _retained_upload_path(ks, agent_id)
    cleanup_id = None
    if retained_path:
        from services.agent_upload_cleanup import enqueue_cleanup
        cleanup_id = enqueue_cleanup(db, agent_id, retained_path)
    from models.agent_memory import AgentMemory
    chunks = db.query(AgentMemory).filter(
        AgentMemory.agent_id == agent_id,
        AgentMemory.owner_id == owner_id,
        AgentMemory.memory_type == "document",
    ).all()
    for chunk in chunks:
        try:
            belongs_to_source = int(json.loads(chunk.value or "{}").get("source_id") or 0) == source_id
        except (TypeError, ValueError, json.JSONDecodeError, AttributeError):
            belongs_to_source = False
        if belongs_to_source:
            db.delete(chunk)
    db.delete(ks)
    db.commit()
    if cleanup_id is not None:
        try:
            from services.agent_upload_cleanup import process_pending_cleanup
            process_pending_cleanup(db, limit=1, cleanup_ids=[cleanup_id])
        except Exception as exc:
            db.rollback()
            print(f"[knowledge-source] 上传文件清理已持久排队，稍后重试: {exc}")
    return {"ok": True}


@router.post("/{agent_id}/knowledge-sources/{source_id}/test")
def test_source(agent_id: int, source_id: int, request: Request, db: Session = Depends(get_db)):
    """测试资料源连接."""
    import urllib.request
    import json as _json

    owner_id = _source_owner(agent_id, request, db)
    ks = db.query(KnowledgeSource).filter(
        KnowledgeSource.id == source_id,
        KnowledgeSource.agent_id == agent_id,
        KnowledgeSource.owner_id == owner_id,
    ).first()
    if not ks:
        raise HTTPException(status_code=404, detail="资料源不存在")

    try:
        if ks.source_type in ("http_api", "rag_api", "url_crawl"):
            req = urllib.request.Request(ks.url, method="HEAD")
            cfg = ks.config_json or {}
            if cfg.get("api_key"):
                req.add_header("Authorization", f"Bearer {cfg['api_key']}")
            resp = urllib.request.urlopen(req, timeout=10)
            ok = resp.status < 400
            detail = f"HTTP {resp.status}"
        elif ks.source_type == "redis":
            import redis
            cfg = ks.config_json or {}
            r = redis.Redis.from_url(ks.url, socket_connect_timeout=5)
            r.ping()
            ok = True
            detail = "Redis PONG"
        elif ks.source_type in ("mysql", "postgres"):
            # 只测试 URL 可达性，不实际连接数据库
            from urllib.parse import urlparse
            parsed = urlparse(ks.url)
            ok = bool(parsed.scheme and parsed.hostname)
            detail = f"URL 格式校验通过: {parsed.scheme}://{parsed.hostname}"
        else:
            ok = True
            detail = "URL 格式校验通过"

    except Exception as e:
        ok = False
        detail = str(e)[:200]

    ks.last_test_at = utcnow()
    ks.last_test_ok = ok
    db.commit()
    return {"ok": ok, "detail": detail}


# ═══════════════════════════════════════════
# 文件上传
# ═══════════════════════════════════════════

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".py", ".js", ".json"}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10MB
UPLOAD_BASE_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")


def _retained_upload_path(source: KnowledgeSource, agent_id: int) -> str | None:
    """Return only an existing upload owned by this Agent and unchanged URL."""
    raw_path = source.file_path
    if (source.source_type != "local_file" or not raw_path
            or source.url != f"file://{raw_path}" or os.path.islink(raw_path)):
        return None
    upload_root = os.path.realpath(os.path.join(UPLOAD_BASE_DIR, str(agent_id)))
    real_path = os.path.realpath(raw_path)
    try:
        if os.path.commonpath((upload_root, real_path)) != upload_root:
            return None
    except ValueError:
        return None
    if not os.path.isfile(real_path):
        return None
    if os.path.getsize(real_path) > MAX_UPLOAD_SIZE:
        return None
    if os.path.splitext(real_path)[1].lower() not in ALLOWED_EXTENSIONS:
        return None
    return real_path


def _source_dict(source: KnowledgeSource, agent_id: int) -> dict:
    result = source.to_dict()
    result["refreshable"] = _retained_upload_path(source, agent_id) is not None
    return result


@router.post("/{agent_id}/knowledge-sources/{source_id}/refresh")
def refresh_source(agent_id: int, source_id: int, request: Request,
                   background: BackgroundTasks, db: Session = Depends(get_db)):
    """Rebuild an uploaded local document from its retained, Agent-scoped file."""
    owner_id = _source_owner(agent_id, request, db)
    source = db.query(KnowledgeSource).filter(
        KnowledgeSource.id == source_id,
        KnowledgeSource.agent_id == agent_id,
        KnowledgeSource.owner_id == owner_id,
    ).with_for_update().first()
    if not source:
        raise HTTPException(status_code=404, detail="资料源不存在")
    if source.status in ("uploading", "processing", "indexing"):
        raise HTTPException(status_code=409, detail="资料源正在处理，请稍后刷新状态")
    file_path = _retained_upload_path(source, agent_id)
    if not file_path:
        raise HTTPException(status_code=409,
                            detail="原文件无法安全重建索引，请上传替换文件")
    source.index_generation += 1
    source.status = "uploading"
    source.updated_at = utcnow()
    db.commit()
    db.refresh(source)
    background.add_task(_process_document_async, source.id, agent_id, file_path,
                        source.index_generation)
    return {"ok": True, "source": _source_dict(source, agent_id)}


from services.document_ingestion import sanitize_filename as _shared_sanitize_filename
from services.document_ingestion import extract_text as _shared_extract_text
from services.document_ingestion import chunk_text as _shared_chunk_text


def _sanitize_filename(filename: str) -> str:
    return _shared_sanitize_filename(filename)


def _extract_text(file_path: str, ext: str) -> str:
    return _shared_extract_text(file_path, ext)


def _chunk_text(text: str, filename: str, max_chars: int = 2000) -> list[tuple[str, str]]:
    return [(f"{filename}_chunk_{index}", chunk)
            for index, chunk in enumerate(_shared_chunk_text(text, max_chars))]


def _process_document_async(ks_id: int, agent_id: int, file_path: str,
                            generation: int | None = None):
    """后台处理文档：提取文本 → 分块 → 存储到 agent_memories."""
    from database import SessionLocal
    db = SessionLocal()
    try:
        ks = db.query(KnowledgeSource).filter(KnowledgeSource.id == ks_id).with_for_update().first()
        if not ks or ks.status == "stale" or not ks.enabled:
            return
        if generation is None:
            generation = ks.index_generation
        if ks.index_generation != generation:
            return
        cfg = dict(ks.config_json or {})
        
        # ── 阶段 1: 文本提取 ──
        ks.status = "processing"
        ks.updated_at = utcnow()
        db.commit()
        
        ext = os.path.splitext(file_path)[1].lower()
        text = _extract_text(file_path, ext)
        if not text or not text.strip():
            raise RuntimeError("提取的文本内容为空")
        
        # A concurrent source edit, disable, or replacement invalidates this job.
        db.refresh(ks, with_for_update=True)
        if ks.status == "stale" or not ks.enabled or ks.index_generation != generation:
            return

        # ── 阶段 2: 分块 + 索引存储 ──
        ks.status = "indexing"
        ks.updated_at = utcnow()
        db.commit()
        
        original_filename = cfg.get("filename", os.path.basename(file_path))
        chunks = _chunk_text(text, original_filename)
        import json as _json
        
        # 获取 domain_id
        from models.agent import Agent
        ag = db.query(Agent).filter(Agent.id == agent_id).first()
        dom_id = ag.domain_id if ag else None
        
        # Publish chunks and the indexed status in the same source-row-fenced
        # transaction. A stale worker must never write after a newer generation
        # has become active or interleave its chunks with the replacement.
        db.refresh(ks, with_for_update=True)
        if (ks.status != "indexing" or not ks.enabled
                or ks.index_generation != generation):
            return

        # Replace only this source's chunks. Filenames are not unique within an
        # Agent, so deleting by key prefix can erase another source's index.
        old_chunks = db.query(AgentMemory).filter(
            AgentMemory.agent_id == agent_id,
            AgentMemory.owner_id == ks.owner_id,
            AgentMemory.memory_type == "document",
        ).all()
        for oc in old_chunks:
            try:
                payload = _json.loads(oc.value or "{}")
                belongs_to_source = int(payload.get("source_id") or 0) == ks_id
            except (TypeError, ValueError, AttributeError):
                belongs_to_source = False
            if belongs_to_source:
                db.delete(oc)
        
        # 存入新 chunks
        for key, chunk_text in chunks:
            mem = AgentMemory(
                agent_id=agent_id,
                owner_id=ks.owner_id,
                domain_id=dom_id,
                channel="web",
                key=key,
                value=_json.dumps({"text": chunk_text, "source_id": ks_id}, ensure_ascii=False),
                memory_type="document",
                priority=5,
            )
            db.add(mem)

        # ── 阶段 3: 完成 ──
        ks.status = "indexed"
        ks.config_json = {
            **cfg,
            "chunks": len(chunks),
            "total_chars": len(text),
        }
        ks.updated_at = utcnow()
        db.commit()
        print(f"[upload] 文件处理完成: {file_path}, 分块数: {len(chunks)}, 总字符: {len(text)}")
        
    except Exception as e:
        print(f"[upload] 文件处理失败: {e}")
        try:
            ks = db.query(KnowledgeSource).filter(KnowledgeSource.id == ks_id).first()
            if (ks and ks.index_generation == generation
                    and ks.status in ("processing", "indexing")):
                ks.status = "failed"
                ks.description = f"处理失败: {str(e)[:200]}"
                ks.updated_at = utcnow()
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


def recover_interrupted_document_indexes() -> int:
    """Requeue durable local-file index state left by a process restart.

    The source row and ``index_generation`` fence concurrent app replicas: each
    recovery increments the generation under a row lock, so only the newest
    scheduled worker can publish chunks. Unsafe or missing retained uploads are
    made visibly failed instead of leaving a source stuck forever.
    """
    from database import SessionLocal

    db = SessionLocal()
    jobs: list[tuple[int, int, str, int]] = []
    try:
        source_ids = [row[0] for row in db.query(KnowledgeSource.id).filter(
            KnowledgeSource.source_type == "local_file",
            KnowledgeSource.enabled.is_(True),
            KnowledgeSource.status.in_(("uploading", "processing", "indexing")),
        ).order_by(KnowledgeSource.id.asc()).all()]
        for source_id in source_ids:
            source = db.query(KnowledgeSource).filter(
                KnowledgeSource.id == source_id,
            ).with_for_update().first()
            if (not source or source.source_type != "local_file" or not source.enabled
                    or source.status not in ("uploading", "processing", "indexing")):
                db.rollback()
                continue
            file_path = _retained_upload_path(source, source.agent_id)
            if not file_path:
                source.status = "failed"
                source.description = "处理失败: 重启恢复时原文件不存在或路径不安全"
                source.updated_at = utcnow()
                db.commit()
                continue
            source.index_generation = int(source.index_generation or 0) + 1
            source.status = "uploading"
            source.updated_at = utcnow()
            jobs.append((source.id, source.agent_id, file_path, source.index_generation))
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    for source_id, agent_id, file_path, generation in jobs:
        threading.Thread(
            target=_process_document_async,
            args=(source_id, agent_id, file_path, generation),
            daemon=True,
            name=f"knowledge-index-recovery-{source_id}-{generation}",
        ).start()
    return len(jobs)


@router.post("/{agent_id}/knowledge-sources/upload")
def upload_file(
    agent_id: int,
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(default=""),
    description: str = Form(default=""),
    replace_source_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
):
    """上传本地文件作为知识源（PDF/DOCX/TXT/MD/PY/JS/JSON），最大 10MB."""
    owner_id = _source_owner(agent_id, request, db)

    # 验证文件扩展名
    if not file.filename:
        raise HTTPException(status_code=400, detail="文件名不能为空")
    _, ext = os.path.splitext(file.filename)
    ext = ext.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型: {ext}，支持: {sorted(ALLOWED_EXTENSIONS)}"
        )

    # 读取文件内容（检查大小）
    contents = file.file.read()
    if len(contents) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"文件过大: {len(contents)} bytes，最大允许 {MAX_UPLOAD_SIZE} bytes (10MB)"
        )
    if len(contents) == 0:
        raise HTTPException(status_code=400, detail="文件内容为空")

    replacement = None
    if replace_source_id is not None:
        replacement = db.query(KnowledgeSource).filter(
            KnowledgeSource.id == replace_source_id,
            KnowledgeSource.agent_id == agent_id,
            KnowledgeSource.owner_id == owner_id,
        ).with_for_update().first()
        if not replacement:
            raise HTTPException(status_code=404, detail="待替换资料源不存在")
        if replacement.status != "stale":
            raise HTTPException(status_code=409, detail="仅索引已过期的资料源可以就地替换")

    # 安全文件名（防止路径遍历）
    safe_filename = _sanitize_filename(file.filename)
    timestamp = int(utcnow().timestamp())
    stored_filename = f"{timestamp}_{safe_filename}"

    # 确保上传目录存在
    upload_dir = os.path.join(UPLOAD_BASE_DIR, str(agent_id))
    os.makedirs(upload_dir, exist_ok=True)

    file_path = os.path.join(upload_dir, stored_filename)
    # 最终安全检查：确保 file_path 在 upload_dir 内
    real_upload_dir = os.path.realpath(upload_dir)
    real_file_path = os.path.realpath(file_path)
    if not real_file_path.startswith(real_upload_dir + os.sep) and real_file_path != real_upload_dir:
        raise HTTPException(status_code=400, detail="非法文件路径")

    try:
        with open(file_path, "wb") as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"文件保存失败: {str(e)}")

    if replacement:
        ks = replacement
        ks.index_generation += 1
        ks.name = name or safe_filename
        ks.source_type = "local_file"
        ks.url = f"file://{file_path}"
        ks.config_json = {"filename": safe_filename, "size_bytes": len(contents), "extension": ext}
        ks.description = description
        ks.status = "uploading"
        ks.file_path = file_path
        ks.updated_at = utcnow()
    else:
        ks = KnowledgeSource(
            agent_id=agent_id,
            owner_id=owner_id,
            name=name or safe_filename,
            source_type="local_file",
            url=f"file://{file_path}",
            config_json={"filename": safe_filename, "size_bytes": len(contents), "extension": ext},
            enabled=True,
            description=description,
            status="uploading",
            file_path=file_path,
        )
        db.add(ks)
    db.commit()
    db.refresh(ks)

    # 启动后台处理
    t = threading.Thread(target=_process_document_async,
                         args=(ks.id, agent_id, file_path, ks.index_generation), daemon=True)
    t.start()

    return {"ok": True, "source": _source_dict(ks, agent_id)}


@router.get("/{agent_id}/knowledge-sources/{source_id}/status")
def get_source_status(agent_id: int, source_id: int, request: Request, db: Session = Depends(get_db)):
    """查询资料源的索引/处理状态."""
    owner_id = _source_owner(agent_id, request, db)
    ks = db.query(KnowledgeSource).filter(
        KnowledgeSource.id == source_id,
        KnowledgeSource.agent_id == agent_id,
        KnowledgeSource.owner_id == owner_id,
    ).first()
    if not ks:
        raise HTTPException(status_code=404, detail="资料源不存在")
    
    # 统计 chunks 数量
    cfg = ks.config_json or {}
    chunks_count = cfg.get("chunks", 0)
    
    return {
        "id": ks.id,
        "name": ks.name,
        "source_type": ks.source_type,
        "status": ks.status or "unknown",
        "chunks": chunks_count,
        "filename": cfg.get("filename", ks.name),
        "file_path": ks.file_path,
        "refreshable": _retained_upload_path(ks, agent_id) is not None,
        "created_at": ks.created_at.isoformat() if ks.created_at else None,
        "updated_at": ks.updated_at.isoformat() if ks.updated_at else None,
    }


# ═══════════════════════════════════════════
# 跨渠道记忆 CRUD
# ═══════════════════════════════════════════

def _memory_page(query, agent_id, owner_id, request):
    from services.context_cache import versioned_rows
    fields = tuple(getattr(AgentMemory, c.key) for c in AgentMemory.__table__.columns
                   if c.key not in ('id', 'value'))
    rows = versioned_rows(query, AgentMemory.value, fields,
                          (_user(request).get('workspace_id'), agent_id, owner_id))
    return [AgentMemory.to_dict(row) for row in rows]


@router.get("/{agent_id}/memory")
def list_memories(
    agent_id: int,
    request: Request,
    db: Session = Depends(get_db),
    channel: str | None = None,
    session_id: str | None = None,
    memory_type: str | None = None,
    key: str | None = None,
    domain_id: int | None = None,
    limit: int = 50,
):
    """获取 Agent 的记忆列表，支持按渠道/会话/类型/key/域过滤."""
    owner_id = _uid(request)
    limit = _validated_memory_limit(limit, 50)
    now = utcnow()
    q = db.query(AgentMemory).filter(
        AgentMemory.agent_id == agent_id,
        AgentMemory.owner_id == owner_id,
        (AgentMemory.expires_at.is_(None) | (AgentMemory.expires_at > now)),
    )
    # Even an explicit query parameter must match the Agent's configured domain.
    ag_domain = _memory_domain_for_agent(agent_id, domain_id, db)
    if ag_domain is not None:
        q = q.filter(AgentMemory.domain_id == ag_domain)
    else:
        q = q.filter(AgentMemory.domain_id.is_(None))
    if channel:
        q = q.filter(AgentMemory.channel == channel)
    if session_id:
        q = q.filter(AgentMemory.session_id == session_id)
    if memory_type:
        q = q.filter(AgentMemory.memory_type == memory_type)
    if key:
        q = q.filter(AgentMemory.key == key)

    # 清理已过期记忆
    cleaned = _cleanup_expired_memory_batch(db, agent_id, owner_id, now)
    if cleaned:
        db.commit()

    return _memory_page(
        q.order_by(AgentMemory.priority.desc(), AgentMemory.updated_at.desc()).limit(limit),
        agent_id, owner_id, request)


@router.post("/{agent_id}/memory")
def upsert_memory(agent_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """写入或更新 Agent 记忆（按 agent_id + key 去重，upsert 模式）."""
    import json as _json

    owner_id = _uid(request)
    channel = payload.get("channel", "web")
    if channel not in CHANNELS:
        raise HTTPException(status_code=400, detail=f"不支持的渠道: {channel}，支持: {CHANNELS}")

    mtype = payload.get("memory_type", "fact")
    if mtype not in MEMORY_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的类型: {mtype}，支持: {MEMORY_TYPES}")

    key = payload.get("key", "")
    if not key:
        raise HTTPException(status_code=400, detail="key 不能为空")

    value = payload["value"] if isinstance(payload["value"], str) else _json.dumps(payload["value"], ensure_ascii=False)
    ttl = payload.get("ttl_seconds")

    # Memory rows stay inside the Agent's configured domain; don't trust caller scope.
    dom_id = _memory_domain_for_agent(agent_id, payload.get("domain_id"), db)

    # upsert: 同 agent + key 去重
    existing = db.query(AgentMemory).filter(
        AgentMemory.agent_id == agent_id,
        AgentMemory.owner_id == owner_id,
        AgentMemory.key == key,
    ).first()

    if existing:
        existing.value = value
        existing.channel = channel
        existing.memory_type = mtype
        existing.domain_id = dom_id
        existing.priority = payload.get("priority", existing.priority)
        existing.ttl_seconds = ttl
        existing.expires_at = (utcnow() + datetime.timedelta(seconds=ttl)) if ttl else None
        existing.session_id = payload.get("session_id", existing.session_id)
        # A repeated permanent value must not churn the version or retrieval order.
        # Explicit TTL writes still renew their expiry.
        if ttl or db.is_modified(existing, include_collections=False):
            existing.updated_at = utcnow()
        mem = existing
    else:
        mem = AgentMemory(
            agent_id=agent_id,
            owner_id=owner_id,
            domain_id=dom_id,
            channel=channel,
            session_id=payload.get("session_id"),
            key=key,
            value=value,
            memory_type=mtype,
            priority=payload.get("priority", 5),
            ttl_seconds=ttl,
            expires_at=(utcnow() + datetime.timedelta(seconds=ttl)) if ttl else None,
        )
        db.add(mem)

    db.commit()
    db.refresh(mem)
    return {"ok": True, "memory": mem.to_dict()}


@router.delete("/{agent_id}/memory/{memory_id}")
def delete_memory(agent_id: int, memory_id: int, request: Request, db: Session = Depends(get_db)):
    """删除指定记忆."""
    owner_id = _uid(request)
    mem = db.query(AgentMemory).filter(
        AgentMemory.id == memory_id,
        AgentMemory.agent_id == agent_id,
        AgentMemory.owner_id == owner_id,
    ).first()
    if not mem:
        raise HTTPException(status_code=404, detail="记忆不存在")
    db.delete(mem)
    db.commit()
    return {"ok": True}


@router.get("/{agent_id}/memory/channels")
def memory_channels(agent_id: int, request: Request, db: Session = Depends(get_db)):
    """获取该 Agent 的跨渠道记忆统计（按域隔离）."""
    owner_id = _uid(request)
    now = utcnow()
    q = db.query(
        AgentMemory.channel, AgentMemory.memory_type, func.count(AgentMemory.id),
    ).filter(
        AgentMemory.agent_id == agent_id,
        AgentMemory.owner_id == owner_id,
        (AgentMemory.expires_at.is_(None) | (AgentMemory.expires_at > now)),
    )
    ag_domain = _get_agent_domain_id(agent_id, db)
    if ag_domain is not None:
        q = q.filter(AgentMemory.domain_id == ag_domain)
    else:
        q = q.filter(AgentMemory.domain_id.is_(None))
    grouped_counts = q.group_by(AgentMemory.channel, AgentMemory.memory_type).all()
    stats = {}
    total = 0
    for channel, memory_type, count in grouped_counts:
        ch = channel
        if ch not in stats:
            stats[ch] = {"total": 0, "types": {}}
        count = int(count)
        stats[ch]["total"] += count
        stats[ch]["types"][memory_type] = count
        total += count
    return {"agent_id": agent_id, "channels": stats, "total": total}


@router.post("/{agent_id}/memory/search")
def search_memory(agent_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """跨渠道语义搜索记忆（简易版：key/type 匹配 + 全文 LIKE）."""
    import json as _json

    owner_id = _uid(request)
    now = utcnow()
    q_text = payload.get("query", "")
    channel = payload.get("channel")
    mtype = payload.get("memory_type")
    limit = _validated_memory_limit(payload.get("limit"), 10)

    q = db.query(AgentMemory).filter(
        AgentMemory.agent_id == agent_id,
        AgentMemory.owner_id == owner_id,
        (AgentMemory.expires_at.is_(None) | (AgentMemory.expires_at > now)),
    )
    # Domain cannot be selected per request; it is an Agent-level boundary.
    ag_domain = _memory_domain_for_agent(agent_id, payload.get("domain_id"), db)
    if ag_domain is not None:
        q = q.filter(AgentMemory.domain_id == ag_domain)
    else:
        q = q.filter(AgentMemory.domain_id.is_(None))
    if channel:
        q = q.filter(AgentMemory.channel == channel)
    if mtype:
        q = q.filter(AgentMemory.memory_type == mtype)
    if q_text:
        q = q.filter(
            (AgentMemory.key.contains(q_text)) | (AgentMemory.value.contains(q_text))
        )

    # 清理过期
    cleaned = _cleanup_expired_memory_batch(db, agent_id, owner_id, now)
    if cleaned:
        db.commit()

    results = _memory_page(q.order_by(AgentMemory.priority.desc()).limit(limit),
                           agent_id, owner_id, request)
    return {
        "query": q_text,
        "results": results,
        "total": len(results),
    }


# ═══════════════════════════════════════════
# A1: 加载记忆 — 为 Agent 的能力组加载最近记忆
# ═══════════════════════════════════════════

@router.post("/{agent_id}/load-memory")
def load_recent_memories(agent_id: int, payload: dict | None = None, request: Request = None, db: Session = Depends(get_db)):
    """加载 Agent 能力组的最近记忆（同 domain_id + 重叠 capabilities）."""
    import json as _json
    from models.agent import Agent
    from datetime import datetime, timedelta

    owner_id = _uid(request)
    limit = (payload or {}).get("limit", 20)
    days = (payload or {}).get("days", 7)

    ag = db.query(Agent).filter(Agent.id == agent_id, Agent.owner_id == owner_id).first()
    if not ag:
        raise HTTPException(status_code=404, detail="Agent 不存在")

    recent_since = utcnow() - timedelta(days=days)
    capabilities = (ag.model_config_json or {}).get("capabilities", [])

    from services.recent_memory_query import recent_capability_memories
    loaded_memories = recent_capability_memories(
        db, owner_id=owner_id, domain_id=ag.domain_id,
        capabilities=capabilities, recent_since=recent_since, limit=limit,
    )

    results = [m.to_dict() for m in loaded_memories]
    return {
        "agent_id": agent_id,
        "domain_id": ag.domain_id,
        "capabilities": capabilities,
        "memories": results,
        "loaded_count": len(results),
    }


# ═══════════════════════════════════════════
# 知识库标签 CRUD
# ═══════════════════════════════════════════

@router.get("/knowledge/tags")
def list_tags(request: Request, db: Session = Depends(get_db)):
    """获取当前用户的所有标签."""
    from models.knowledge_tag import KnowledgeTag
    owner_id = _uid(request)
    tags = db.query(KnowledgeTag).filter(
        KnowledgeTag.owner_id == owner_id,
    ).order_by(KnowledgeTag.created_at.desc()).all()
    return [t.to_dict() for t in tags]


@router.post("/knowledge/tags")
def create_tag(payload: dict, request: Request, db: Session = Depends(get_db)):
    """创建标签."""
    from models.knowledge_tag import KnowledgeTag
    owner_id = _uid(request)
    tag = KnowledgeTag(
        name=payload.get("name", "").strip(),
        color=payload.get("color", "#3b82f6"),
        owner_id=owner_id,
    )
    if not tag.name:
        raise HTTPException(status_code=400, detail="标签名称不能为空")
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return {"ok": True, "tag": tag.to_dict()}


@router.put("/knowledge/tags/{tag_id}")
def update_tag(tag_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """更新标签."""
    from models.knowledge_tag import KnowledgeTag
    owner_id = _uid(request)
    tag = db.query(KnowledgeTag).filter(
        KnowledgeTag.id == tag_id,
        KnowledgeTag.owner_id == owner_id,
    ).first()
    if not tag:
        raise HTTPException(status_code=404, detail="标签不存在")
    if "name" in payload:
        tag.name = payload["name"].strip()
    if "color" in payload:
        tag.color = payload["color"]
    db.commit()
    db.refresh(tag)
    return {"ok": True, "tag": tag.to_dict()}


@router.delete("/knowledge/tags/{tag_id}")
def delete_tag(tag_id: int, request: Request, db: Session = Depends(get_db)):
    """删除标签（级联删除关联）."""
    from models.knowledge_tag import KnowledgeTag, KnowledgeSourceTag
    owner_id = _uid(request)
    tag = db.query(KnowledgeTag).filter(
        KnowledgeTag.id == tag_id,
        KnowledgeTag.owner_id == owner_id,
    ).first()
    if not tag:
        raise HTTPException(status_code=404, detail="标签不存在")
    # 删除关联
    db.query(KnowledgeSourceTag).filter(KnowledgeSourceTag.tag_id == tag_id).delete()
    db.delete(tag)
    db.commit()
    return {"ok": True}


# ═══════════════════════════════════════════
# 资料源—标签关联
# ═══════════════════════════════════════════

@router.post("/knowledge-sources/{source_id}/tags")
def add_source_tag(source_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """为资料源添加标签."""
    from models.knowledge_tag import KnowledgeTag, KnowledgeSourceTag
    owner_id = _uid(request)
    tag_id = payload.get("tag_id")
    if not tag_id:
        raise HTTPException(status_code=400, detail="缺少 tag_id")

    # 验证 tag 归属
    tag = db.query(KnowledgeTag).filter(
        KnowledgeTag.id == tag_id,
        KnowledgeTag.owner_id == owner_id,
    ).first()
    if not tag:
        raise HTTPException(status_code=404, detail="标签不存在")

    # 检查是否已关联
    existing = db.query(KnowledgeSourceTag).filter(
        KnowledgeSourceTag.source_id == source_id,
        KnowledgeSourceTag.tag_id == tag_id,
    ).first()
    if existing:
        return {"ok": True, "source_tag": existing.to_dict(), "tag": tag.to_dict()}

    st = KnowledgeSourceTag(source_id=source_id, tag_id=tag_id)
    db.add(st)
    db.commit()
    db.refresh(st)
    return {"ok": True, "source_tag": st.to_dict(), "tag": tag.to_dict()}


@router.delete("/knowledge-sources/{source_id}/tags/{tag_id}")
def remove_source_tag(source_id: int, tag_id: int, request: Request, db: Session = Depends(get_db)):
    """从资料源移除标签."""
    from models.knowledge_tag import KnowledgeSourceTag
    owner_id = _uid(request)
    st = db.query(KnowledgeSourceTag).filter(
        KnowledgeSourceTag.source_id == source_id,
        KnowledgeSourceTag.tag_id == tag_id,
    ).first()
    if not st:
        raise HTTPException(status_code=404, detail="关联不存在")
    db.delete(st)
    db.commit()
    return {"ok": True}
