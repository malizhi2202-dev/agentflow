"""`/api/watch` SSE（P2-5 ④）— 应用层 cursor，不跟 MCP 已撤的 Last-Event-ID 路线。

协议：
- `GET /api/watch?since=<change_log.id>`：从该游标之后推送事件；`id:` 行就是游标，客户端断线后
  带回来即可续传。
- **游标过期**（早于账本最早一行）→ 先发 `event: resync`，客户端应重新 GET 全量；
  这是 410 等价语义，不用 HTTP 状态码表达（SSE 一旦开始就只能用事件）。
- Workflow 推送形状 = `change_log` 行；项目创建/更新/删除分别发送 ID-only `project:created`、
  `project:updated`、`project:deleted`，接收方需重新 GET 并通过当前 Projects ACL——纪律⑧「推送只是降延迟，DB 才是最终态」。
"""
import asyncio
import json

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

import auth
from database import SessionLocal
from models.declarative import ChangeLog
from sqlalchemy import func
from services import declarative

router = APIRouter(prefix="/api", tags=["watch"])

POLL_SECONDS = 1.0


async def _poll_sleep():
    await asyncio.sleep(POLL_SECONDS)


def _sse(event: str | None, data: dict, event_id: int | None = None) -> str:
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    if event:
        lines.append(f"event: {event}")
    lines.append("data: " + json.dumps(data, ensure_ascii=False))
    return "\n".join(lines) + "\n\n"


@router.get("/watch/cursor")
def watch_cursor(request: Request):
    """Return the authenticated stream high-water mark before a client snapshot read."""
    auth.get_current_user(request)
    db = SessionLocal()
    try:
        cursor = db.query(func.max(ChangeLog.id)).scalar() or 0
        return {"cursor": int(cursor)}
    finally:
        db.close()


@router.get("/watch")
async def watch(
    request: Request,
    since: int = Query(default=0, ge=0, description="上次收到的事件 id；0 = 从头"),
    limit: int = Query(default=200, le=500),
    max_polls: int = Query(default=30, le=600, description="最多轮询次数（测试/短连接用）"),
):
    """SSE 流：先补历史事件，再轮询新事件（有界，避免挂死连接）。"""
    initial_user = auth.get_current_user(request)
    user_id = initial_user["id"]

    async def gen():
        cursor = since
        polls = 0
        while True:
            # Authentication middleware runs only at the SSE handshake. Resolve
            # the account again for every batch so disable/delete/role changes
            # take effect on already-open streams.
            user = auth.get_user(user_id)
            if not user or not user.get("active", True):
                return
            fresh = SessionLocal()
            try:
                events, resync = declarative.list_visible_changes(
                    fresh, user, since=cursor, limit=limit
                )
            finally:
                fresh.close()
            if resync:
                current = auth.get_user(user_id)
                if not current or not current.get("active", True):
                    return
                yield _sse("resync", {"reason": "cursor_expired", "since": cursor})
                return
            for event in events:
                # Avoid continuing a batch after account revocation while the
                # client is consuming earlier events.
                current = auth.get_user(user_id)
                if not current or not current.get("active", True):
                    return
                cursor = max(cursor, event["id"])
                permission_db = SessionLocal()
                try:
                    if not declarative.can_view_change(permission_db, event, current):
                        continue
                finally:
                    permission_db.close()
                if event.get("resource_type") == "project" and event.get("action") == "delete":
                    yield _sse("project:deleted", {"project_id": int(event["resource_id"])},
                               event_id=event["id"])
                elif event.get("resource_type") == "project" and event.get("action") == "create":
                    yield _sse("project:created", event.get("payload") or {}, event_id=event["id"])
                elif event.get("resource_type") == "project" and event.get("action") == "update":
                    yield _sse("project:updated", event.get("payload") or {}, event_id=event["id"])
                elif event.get("resource_type") == "task" and event.get("action") == "delete":
                    yield _sse("task:updated", {"id": int(event["resource_id"])}, event_id=event["id"])
                elif event.get("resource_type") in ("task", "run", "runtime", "executor", "approval", "inbox"):
                    topic = "runtime" if event["resource_type"] == "executor" else event["resource_type"]
                    yield _sse(f"{topic}:updated", event.get("payload") or {"id": event.get("resource_id")}, event_id=event["id"])
                else:
                    yield _sse("change", event, event_id=event["id"])
            if polls >= max_polls:
                return
            if await request.is_disconnected():
                return
            polls += 1
            await _poll_sleep()

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
