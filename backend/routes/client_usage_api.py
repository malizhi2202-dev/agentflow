"""Privacy-minimal daily activity registration for authenticated web clients."""
import json
import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from models.client_usage import ClientUsageDaily
from time_utils import utcnow

router = APIRouter(prefix="/api/client-usage", tags=["client-usage"])
_INSTALL_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)
_RETENTION_DAYS = 90


@router.post("", status_code=204)
async def upsert_client_usage(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    raw = await request.body()
    if len(raw) > 4096:
        raise HTTPException(status_code=413, detail="request body too large")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="invalid request body") from None
    if not isinstance(payload, dict) or set(payload) != {"install_id"}:
        raise HTTPException(status_code=400, detail="invalid request body")
    install_id = payload.get("install_id")
    if not isinstance(install_id, str) or not _INSTALL_ID.fullmatch(install_id):
        raise HTTPException(status_code=400, detail="invalid install_id")

    now = utcnow()
    day = now.date()
    row = db.query(ClientUsageDaily).filter_by(
        user_id=user["id"], client_type="web", install_id=install_id.lower(), activity_date=day,
    ).one_or_none()
    if row:
        row.last_active_at = now
    else:
        db.add(ClientUsageDaily(user_id=user["id"], client_type="web", install_id=install_id.lower(),
                                activity_date=day, first_active_at=now, last_active_at=now))
    # Keep only the last 90 UTC days. This runs locally in the same transaction;
    # no workspace identifier, runtime inventory, or network payload is retained.
    db.query(ClientUsageDaily).filter(ClientUsageDaily.activity_date < day - timedelta(days=_RETENTION_DAYS)).delete(
        synchronize_session=False,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Concurrent focus/startup reports are idempotent; refresh the winner.
        row = db.query(ClientUsageDaily).filter_by(
            user_id=user["id"], client_type="web", install_id=install_id.lower(), activity_date=day,
        ).one_or_none()
        if row is None:
            raise
        row.last_active_at = now
        db.commit()
    return Response(status_code=204)


@router.delete("", status_code=204)
def delete_own_client_usage(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    db.query(ClientUsageDaily).filter(ClientUsageDaily.user_id == user["id"]).delete(
        synchronize_session=False,
    )
    db.commit()
    return Response(status_code=204)
