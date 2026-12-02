"""收件箱 API（P1-4）— 指针不是副本；三规则的服务层实现见 collab_service。

规则②（读失败宁多发不漏发）在路由层体现为：**不 catch**——数据库读失败一律 500，
绝不返回空列表让人误以为「没有待办」。
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from services import collab_service


def _workspace_context(request: Request, db: Session = Depends(get_db)) -> None:
    user = get_current_user(request)
    requested = request.headers.get("X-Workspace-ID")
    if requested is None:
        requested = request.query_params.get("workspace_id")
    from services.workspaces import user_in_workspace
    request.state.workspace_user = user_in_workspace(db, user, requested)


router = APIRouter(prefix="/api/inbox", tags=["inbox"],
                   dependencies=[Depends(_workspace_context)])


def _uid(request: Request) -> str:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user["id"]


def _workspace_id(request: Request) -> int:
    workspace_user = getattr(request.state, "workspace_user", None)
    if not workspace_user:
        raise HTTPException(status_code=404, detail="工作区不存在")
    return int(workspace_user["workspace_id"])


def _principal(request: Request) -> dict:
    workspace_user = getattr(request.state, "workspace_user", None)
    if workspace_user:
        return workspace_user
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _archived_filters(request: Request) -> dict:
    values: dict[str, list[str]] = {}
    for name in ("statuses", "priorities", "actors"):
        raw = request.query_params.get(name, "")
        if len(raw) > 8192:
            raise HTTPException(status_code=400, detail=f"{name} filter is too long")
        items = raw.split(",") if raw else []
        if len(items) > 100 or any(not item or len(item) > 128 for item in items):
            raise HTTPException(status_code=400, detail=f"invalid {name} filter")
        values[name] = list(dict.fromkeys(items))
    for value in values["actors"]:
        if value not in {"system", "unknown"}:
            kind, separator, actor_id = value.partition(":")
            if not separator or kind not in {"member", "agent"} or not actor_id:
                raise HTTPException(status_code=400, detail="invalid actor filter")
    raw_unread = request.query_params.get("unread_only", "false")
    if raw_unread not in {"true", "false"}:
        raise HTTPException(status_code=400, detail="invalid unread_only")
    return {**values, "unread_only": raw_unread == "true"}


@router.get("")
def list_inbox(
    request: Request,
    include_archived: bool = Query(default=False),
    include_read: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """分两组：需我处理（action_required 且未读）与已读/自动推进。"""
    result = collab_service.inbox_for(
        db, _uid(request),
        include_archived=include_archived,
        include_read=include_read,
        limit=limit,
        offset=offset,
        workspace_id=_workspace_id(request),
        principal=_principal(request),
    )
    result.pop("items", None)
    return result


@router.get("/archived/page")
def list_archived_inbox_page(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """List only archived notifications with stable server-side pagination."""
    result = collab_service.archived_inbox_page(
        db, _uid(request), _workspace_id(request), _principal(request),
        limit=limit, offset=offset, **_archived_filters(request),
    )
    return result


@router.get("/archived/facets")
def archived_inbox_facets(request: Request, db: Session = Depends(get_db)):
    return collab_service.archived_inbox_facets(
        db, _uid(request), _workspace_id(request), _principal(request),
        **_archived_filters(request),
    )


@router.get("/count")
def inbox_count(request: Request, db: Session = Depends(get_db)):
    return collab_service.inbox_count(
        db, _uid(request), workspace_id=_workspace_id(request),
        principal=_principal(request),
    )


@router.get("/unread-summary")
def inbox_unread_summary(request: Request, db: Session = Depends(get_db)):
    """Account-level unread counts, limited to the caller's visible resources."""
    return collab_service.inbox_unread_summary(db, _principal(request))


@router.post("/{inbox_id}/read")
def read_item(inbox_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        row = collab_service.mark_read(db, _uid(request), inbox_id,
                                       workspace_id=_workspace_id(request),
                                       principal=_principal(request))
    except collab_service.InboxError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True, "item": row.to_dict()}


@router.post("/{inbox_id}/unread")
def unread_item(inbox_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        row = collab_service.mark_unread(db, _uid(request), inbox_id,
                                         workspace_id=_workspace_id(request),
                                         principal=_principal(request))
    except collab_service.InboxError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True, "item": row.to_dict()}


@router.post("/read-all")
def read_all(request: Request, db: Session = Depends(get_db)):
    return {"ok": True, "count": collab_service.mark_all_read(
        db, _uid(request), workspace_id=_workspace_id(request),
        principal=_principal(request))}


@router.post("/{inbox_id}/archive")
def archive_item(inbox_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        row = collab_service.archive(db, _uid(request), inbox_id,
                                     workspace_id=_workspace_id(request),
                                     principal=_principal(request))
    except collab_service.InboxError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True, "item": row.to_dict()}


@router.post("/{inbox_id}/unarchive")
def unarchive_item(inbox_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        row = collab_service.unarchive(db, _uid(request), inbox_id,
                                       workspace_id=_workspace_id(request),
                                       principal=_principal(request))
    except collab_service.InboxError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True, "item": row.to_dict()}


@router.post("/archive-read")
def archive_read(
    request: Request,
    only_closed_tasks: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return {
        "ok": True,
        "count": collab_service.archive_read(
            db, _uid(request), only_closed_tasks=only_closed_tasks,
            workspace_id=_workspace_id(request), principal=_principal(request),
        ),
    }
