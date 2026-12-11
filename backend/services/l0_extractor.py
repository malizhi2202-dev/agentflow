"""L0 → L1 抽取（记忆四层管道的入口，默认 **dry_run**）。

口径（RULINGS R6-1 · 主档 §2.8）：
- L0 = 对话原文（会话/消息表），本模块只负责「从原文抽候选原子记忆」；
- 抽取器**可注入**（真实 LLM 适配器以后接）；默认不调模型、不写库，返回 `dry_run=True`；
- 写入必须走 `rsi_service.propose_memory`：三字段缺一 → `no_entry`，拿不准默认 `confounded`。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from models.conversation import Conversation
from models.message import Message
from services import rsi_service

DEFAULT_LIMIT = 50


class ExtractorError(ValueError):
    """抽取入参非法（路由 400）。"""


class SourceAccessError(ExtractorError):
    """Caller no longer has access to this source."""

class InputBudgetError(ExtractorError):
    """A complete message cannot fit the extraction budget."""


def load_messages(db: Session, conversation_id: int, limit: int = DEFAULT_LIMIT) -> list[str]:
    rows = db.query(Message).filter(
        Message.conversation_id == conversation_id
    ).order_by(Message.id.desc()).limit(max(1, min(int(limit), 200))).all()
    rows.reverse()  # 时间正序
    return [m.content for m in rows if m.content]


def extract(db: Session, conversation: Conversation, *, extractor=None,
            limit: int = DEFAULT_LIMIT, messages: list[str] | None = None,
            commit: bool = True) -> dict:
    """返回 {'dry_run', 'candidates', 'created', 'messages'}。

    extractor: `(messages: list[str]) -> list[dict]`，每条 `{cue, lesson, evidence}`（可带 kind）。
    """
    if conversation.kind not in ("direct", "group"):
        raise ExtractorError("不支持的对话类型")
    from services.memory_source_access import source_is_readable
    if not source_is_readable(db, conversation.owner_id, conversation_id=conversation.id):
        raise SourceAccessError("来源会话不存在或拥有者当前无权读取")
    contents = load_messages(db, conversation.id, limit) if messages is None else messages
    if not contents:
        return {"dry_run": extractor is None, "messages": 0, "candidates": 0, "created": [], "note": ""}
    if extractor is None:
        # 默认 dry_run：不调模型、不写库。要真抽取必须先显式接适配器。
        return {"dry_run": True, "messages": len(contents), "candidates": 0,
                "created": [], "note": "未配置抽取器：dry_run 只回候选规模，不写记忆"}

    rsi_service.assert_category_running(db, 'memory')
    try:
        candidates = extractor(contents) or []
    except Exception as e:  # noqa: BLE001 — 抽取器异常要响亮失败，不吞
        raise ExtractorError(f"抽取器失败: {e}") from e

    created = []
    for c in candidates:
        if not isinstance(c, dict):
            raise ExtractorError("抽取器返回项必须是对象")
        result = rsi_service.propose_memory(
            db, layer="L1", commit=commit, kind=c.get("kind", "positive"),
            cue=c.get("cue", ""), lesson=c.get("lesson", ""),
            evidence=c.get("evidence") or [],
            owner_id=conversation.owner_id,
            source_ref=f"conversation:{conversation.id}",
            source_conversation_id=conversation.id,
            confounded=True,            # 机器抽取默认拿不准
            evidence_is_strong=bool(c.get("evidence")),
        )
        if result['memory'].get('id'):
            from models.rsi import Memory
            memory = db.get(Memory, result['memory']['id'])
            memory.workspace_id = conversation.workspace_id
            memory.project_id = conversation.project_id
            memory.agent_id = conversation.agent_id
            memory.scope = 'project' if conversation.project_id else ('group' if conversation.kind == 'group' else 'agent')
            if commit:
                db.commit()
        created.append({"stored": result["stored"], "status": result["status"],
                        "memory_id": result["memory"]["id"]})
    return {"dry_run": False, "messages": len(contents), "candidates": len(candidates),
            "created": created, "note": ""}
