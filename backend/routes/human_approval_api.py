"""人机协同审批 API."""
from time_utils import utcnow
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session
from auth import get_current_user, is_admin
from database import get_db
from models.agent import Agent
from models.collab import WorkItemRun
from models.human_approval import HumanApproval
from services import declarative

def _workspace_context(request: Request, db: Session = Depends(get_db)) -> None:
    user = get_current_user(request)
    requested = request.headers.get("X-Workspace-ID")
    if requested is None:
        requested = request.query_params.get("workspace_id")
    from services.workspaces import user_in_workspace
    request.state.workspace_user = user_in_workspace(db, user, requested)


router = APIRouter(prefix="/api", tags=["human-approval"],
                   dependencies=[Depends(_workspace_context)])


def _user(request: Request) -> dict:
    # P0-1：身份只由中间件注入（cookie > Bearer > debug 三重 opt-in）；缺省即 401
    user = getattr(request.state, "workspace_user", None) or getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _uid(request: Request) -> str:
    return _user(request).get("id", "admin")


def _approval_task_id(db: Session, user: dict, agent_id: int, value: object) -> str | None:
    """Resolve an optional task only when it is visible and linked to this Agent."""
    if value is None or value == "":
        return None
    if type(value) is int:
        task_id = value
    elif isinstance(value, str) and value.isascii() and value.isdecimal():
        normalized = value.lstrip("0") or "0"
        if len(normalized) > 10 or (len(normalized) == 10 and normalized > "2147483647"):
            raise HTTPException(status_code=400, detail="task_id 必须是正整数")
        task_id = int(normalized)
    else:
        raise HTTPException(status_code=400, detail="task_id 必须是正整数")
    if task_id <= 0 or task_id > 2147483647:
        raise HTTPException(status_code=400, detail="task_id 必须是正整数")

    # Reuse the task API's caller ACL, including project and team visibility.
    from routes.tasks_api import _visible

    task = _visible(db, user, task_id)
    linked_run = db.query(WorkItemRun.id).filter(
        WorkItemRun.work_item_id == task.id,
        WorkItemRun.agent_id == agent_id,
    ).first()
    if linked_run is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return str(task.id)


@router.post("/agents/{agent_id}/approval-request")
def create_approval_request(agent_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Agent 暂停并请求人工审批."""
    user = _user(request)
    owner_id = user.get("id", "admin")

    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if (agent is None or (not is_admin(user) and agent.owner_id != owner_id
                          and agent.visibility != "public")):
        raise HTTPException(status_code=404, detail="Agent 不存在")
    task_id = _approval_task_id(db, user, agent.id, payload.get("task_id"))
    if isinstance(payload.get('form_data'),dict) and 'delivery_run' in payload['form_data']:
        raise HTTPException(422,'交付授权只能由监督器创建')

    approval = HumanApproval(
        agent_id=agent_id,
        owner_id=owner_id,
        workspace_id=user["workspace_id"],
        task_id=task_id,
        status="pending",
        form_data=payload.get("form_data", {}),
    )
    db.add(approval)
    db.flush()
    declarative.append_change(db, "approval", str(approval.id), owner_id, "create",
                              payload={"id": approval.id})
    db.commit()
    db.refresh(approval)
    return {"ok": True, "approval": approval.to_dict()}


@router.get("/approvals")
def list_approvals(
    request: Request,
    db: Session = Depends(get_db),
    agent_id: int | None = None,
    status: str | None = Query(default=None, pattern="^(pending|approved|rejected|all)$"),
    search: str | None = Query(default=None, alias="q", max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """列出当前用户可见的审批请求，并在 ACL 过滤后分页。"""
    owner_id = _uid(request)
    user = _user(request)
    q = db.query(HumanApproval).filter(
        HumanApproval.owner_id == owner_id,
        HumanApproval.workspace_id == user["workspace_id"],
    )
    if agent_id is not None:
        q = q.filter(HumanApproval.agent_id == agent_id)
    if status == "all":
        pass
    elif status:
        q = q.filter(HumanApproval.status == status)
    else:
        # 默认只返回 pending
        q = q.filter(HumanApproval.status == "pending")
    search = (search or "").strip()
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        search_conditions = [
            HumanApproval.owner_id.ilike(pattern, escape="\\"),
            cast(HumanApproval.agent_id, String).ilike(pattern, escape="\\"),
            cast(HumanApproval.id, String).ilike(pattern, escape="\\"),
            HumanApproval.task_id.ilike(pattern, escape="\\"),
        ]
        q = q.filter(or_(*search_conditions))
    # Apply task visibility before pagination, so hidden rows cannot create short
    # pages or inflate totals. Approval volumes are small and scoped to one user.
    candidates = q.order_by(HumanApproval.created_at.desc(), HumanApproval.id.desc()).all()
    from routes.tasks_api import _visible
    visible_approvals = []
    for approval in candidates:
        if approval.task_id:
            try:
                _visible(db, _user(request), int(approval.task_id))
            except (HTTPException, ValueError):
                continue
        visible_approvals.append(approval)
    total = len(visible_approvals)
    approvals = visible_approvals[offset:offset + limit]
    return {"approvals": [a.to_dict() for a in approvals], "total": total,
            "limit": limit, "offset": offset}


@router.post("/approvals/{approval_id}/respond")
def respond_approval(approval_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """人工提交审批响应，Agent 恢复执行."""
    owner_id = _uid(request)
    from services.workspaces import lock_workspace_for_admission
    lock_workspace_for_admission(db,_user(request)['workspace_id'])

    approval = db.query(HumanApproval).filter(
        HumanApproval.id == approval_id,
        HumanApproval.owner_id == owner_id,
        HumanApproval.workspace_id == _user(request)["workspace_id"],
    ).with_for_update().populate_existing().first()
    if not approval:
        raise HTTPException(status_code=404, detail="审批请求不存在")
    if approval.task_id:
        from routes.tasks_api import _visible
        try:
            _visible(db, _user(request), int(approval.task_id))
        except (HTTPException, ValueError):
            raise HTTPException(status_code=404, detail="审批请求不存在") from None

    if approval.status != "pending":
        raise HTTPException(status_code=400, detail=f"审批已{approval.status}，无法重复操作")

    response_status = payload.get("status", "approved")
    if response_status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="status 必须为 approved 或 rejected")

    resumed = None
    if (isinstance(approval.form_data,dict) and 'delivery_run' in approval.form_data
            and response_status == 'approved'):
        from services.delivery_access import resume
        if not isinstance(payload.get('response_data',{}),dict):
            raise HTTPException(422,'审批备注格式无效')
        resumed = resume(db,approval,_user(request),payload,request)
    approval.status = response_status
    approval.response_data = payload.get("response_data", {})
    if resumed:
        approval.response_data = {'run_id':resumed,'comment':str((payload.get('response_data') or {}).get('comment',''))[:500]}
    approval.resolved_at = utcnow()
    declarative.append_change(db, "approval", str(approval.id), owner_id, "update",
                              payload={"id": approval.id})
    db.commit()
    db.refresh(approval)

    return {"ok": True, "approval": approval.to_dict()}
