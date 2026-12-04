"""独立同步服务端状态与多端握手接口（v1.1 · DESIGN-SYSTEM §11）."""
from fastapi import APIRouter, Request
from sqlalchemy import func

import config
import auth
from database import SessionLocal
from models.declarative import ChangeLog
from services import runtime_registry

router = APIRouter(prefix="/api/sync", tags=["sync"])


def _client_platform(request: Request) -> str:
    raw = (request.headers.get("x-client-platform") or "").strip().lower()
    if raw in ("web", "desktop", "mobile"):
        return raw
    return "web"


@router.get("/status")
def sync_status(request: Request):
    """返回同步服务端实时状态、游标高水位与服务端共享运行时统计。"""
    viewer = auth.get_current_user(request)
    viewer_id = str(viewer["id"])
    platform = _client_platform(request)
    db = SessionLocal()
    try:
        cursor = int(db.query(func.max(ChangeLog.id)).scalar() or 0)
        runtimes = runtime_registry.list_runtimes(db, viewer_id) if viewer_id else []
        server_shared = [r for r in runtimes if r.get("host_kind") == "server_shared" and r.get("status") == "online"]
        online_local = [r for r in runtimes if r.get("host_kind") != "server_shared" and r.get("status") == "online"]
        return {
            "ok": True,
            "instance_id": config.INSTANCE_ID,
            "version": "1.1.0",
            "deploy_mode": config.DEPLOY_MODE,
            "watch_cursor": cursor,
            "server_shared_enabled": bool(config.SERVER_SHARED_RUNTIMES_ENABLED),
            "server_shared_runtimes": len(server_shared),
            "online_executors": len(online_local),
            "client_platform": platform,
            "mobile_cli_blocked": platform == "mobile",
        }
    finally:
        db.close()
