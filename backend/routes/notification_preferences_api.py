"""Workspace scoped notification preference API (Mutica contract)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from services import notification_preferences
from services.workspaces import user_in_workspace


router = APIRouter(prefix="/api/notification-preferences",
                   tags=["notification-preferences"])


def _context(request: Request, db: Session):
    user = get_current_user(request)
    requested = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    try:
        return user_in_workspace(db, user, requested)
    except HTTPException as error:
        raise error


@router.get("")
def get_preferences(request: Request, db: Session = Depends(get_db)):
    context = _context(request, db)
    return {"workspace_id": context["workspace_id"], "preferences":
            notification_preferences.read(db, context["workspace_id"], context["id"])}


def _write(request: Request, db: Session, payload: dict, merge: bool):
    context = _context(request, db)
    if not isinstance(payload, dict) or "preferences" not in payload:
        raise HTTPException(status_code=400, detail="preferences field is required")
    operation = notification_preferences.patch if merge else notification_preferences.replace
    try:
        value = operation(db, context["workspace_id"], context["id"], payload["preferences"])
    except notification_preferences.PreferenceError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"workspace_id": context["workspace_id"], "preferences": value}


@router.put("")
def replace_preferences(request: Request, payload: dict, db: Session = Depends(get_db)):
    return _write(request, db, payload, merge=False)


@router.patch("")
def patch_preferences(request: Request, payload: dict, db: Session = Depends(get_db)):
    return _write(request, db, payload, merge=True)
