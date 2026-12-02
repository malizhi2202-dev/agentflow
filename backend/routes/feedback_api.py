"""Authenticated product feedback submission endpoint."""
from datetime import timedelta
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models.feedback import Feedback
from services.workspaces import user_in_workspace
from time_utils import utcnow


router = APIRouter(prefix="/api/feedback", tags=["feedback"])
_KINDS = {"bug", "feature", "general", "praise", "other"}
_CONTEXT_KIND = "desktop_route_error"
_IMAGE_PATTERN = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_BODY_LIMIT = 64 * 1024


def _validate_context(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {"kind", "trigger", "error"}:
        raise HTTPException(status_code=400, detail="invalid feedback context")
    error = value.get("error")
    if (value.get("kind") != _CONTEXT_KIND or not isinstance(value.get("trigger"), str)
            or not value["trigger"].strip() or len(value["trigger"]) > 200
            or not isinstance(error, dict) or set(error) - {"name", "message", "stack"}
            or not isinstance(error.get("name"), str) or not error["name"].strip()
            or len(error["name"]) > 256 or not isinstance(error.get("message"), str)
            or not error["message"].strip() or len(error["message"]) > 4000
            or ("stack" in error and (not isinstance(error["stack"], str) or len(error["stack"]) > 12000))):
        raise HTTPException(status_code=400, detail="invalid feedback context")
    return {
        "kind": _CONTEXT_KIND,
        "trigger": value["trigger"].strip(),
        "error": {key: item for key, item in error.items() if key in {"name", "message", "stack"}},
    }


@router.post("", status_code=201)
async def create_feedback(request: Request, db: Session = Depends(get_db)):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    raw = await request.body()
    if len(raw) > _BODY_LIMIT:
        raise HTTPException(status_code=413, detail="request body too large")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="invalid request body") from None
    if not isinstance(payload, dict) or set(payload) - {"message", "kind", "url", "workspace_id", "context"}:
        raise HTTPException(status_code=400, detail="invalid request body")
    message = payload.get("message")
    if not isinstance(message, str) or not message.strip():
        raise HTTPException(status_code=400, detail="message is required")
    message = message.strip()
    if len(message) > 10000:
        raise HTTPException(status_code=400, detail="message too long")
    kind = payload.get("kind", "general")
    if not isinstance(kind, str):
        raise HTTPException(status_code=400, detail="invalid feedback kind")
    kind = kind.strip().lower() or "general"
    if kind not in _KINDS:
        kind = "other"

    url = payload.get("url", "")
    if not isinstance(url, str) or len(url) > 2048:
        raise HTTPException(status_code=400, detail="invalid feedback URL")
    context = _validate_context(payload.get("context"))

    workspace_id = None
    if payload.get("workspace_id") not in (None, ""):
        requested = payload["workspace_id"]
        if isinstance(requested, bool) or not str(requested).isdigit():
            raise HTTPException(status_code=400, detail="invalid workspace_id")
        membership = user_in_workspace(db, user, str(requested))
        workspace_id = membership["workspace_id"]

    cutoff = utcnow() - timedelta(hours=1)
    recent = db.query(func.count(Feedback.id)).filter(
        Feedback.user_id == user["id"], Feedback.created_at >= cutoff,
    ).scalar()
    if recent >= 10:
        raise HTTPException(status_code=429, detail="too many feedback submissions, please try again later")

    metadata = {
        "url": url,
        "platform": request.headers.get("x-client-platform", "")[:64],
        "version": request.headers.get("x-client-version", "")[:128],
        "os": request.headers.get("x-client-os", "")[:128],
        "user_agent": request.headers.get("user-agent", "")[:512],
    }
    if context is not None:
        metadata["context"] = context
    row = Feedback(user_id=user["id"], workspace_id=workspace_id, message=message,
                   kind=kind, metadata_json=metadata)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "created_at": row.created_at.isoformat()}
