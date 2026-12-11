"""需求拆解规格持久化与一键派发任务 API（Wave 2 · 替换工作台旧文件系统浏览）."""
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from auth import get_current_user, is_admin
from database import get_db
from models.project import Project
from models.requirement_spec import RequirementSpec
from services import collab_service, declarative
from services.task_metadata import scope_visible_current as scope_visible
from services.workspaces import user_in_workspace
from time_utils import utcnow

router = APIRouter(prefix="/api/requirement-specs", tags=["requirement-specs"])


def _actor(request: Request, db: Session = Depends(get_db)) -> dict:
    requested = request.headers.get("X-Workspace-ID") or request.query_params.get("workspace_id")
    return user_in_workspace(db, get_current_user(request), requested)


def _parse_requirement_text(raw_input: str, explicit_title: str | None = None) -> tuple[str, str, list[dict]]:
    lines = [line.strip() for line in raw_input.splitlines() if line.strip()]
    if not lines:
        raise HTTPException(status_code=400, detail="需求描述不能为空")

    first_line = re.sub(r"^[#*\-\d.)\s]+", "", lines[0]).strip()
    title = (explicit_title or "").strip() or (first_line[:80] if first_line else "需求拆解规格")

    bullet_candidates: list[str] = []
    for line in lines[1:] if len(lines) > 1 else lines:
        cleaned = re.sub(r"^(?:[-*•]|\d+[.)、])\s*", "", line).strip()
        if cleaned and len(cleaned) >= 3:
            bullet_candidates.append(cleaned[:140])

    if not bullet_candidates:
        clauses = [
            seg.strip()
            for seg in re.split(r"[；;。\n]+", raw_input)
            if seg and len(seg.strip()) >= 4
        ]
        bullet_candidates = clauses[:6]

    if len(bullet_candidates) < 2:
        bullet_candidates = [
            f"方案设计与接口契约：{title[:48]}",
            f"核心实现与前端联调：{title[:48]}",
            f"自动化测试与回归验收：{title[:48]}",
        ]

    subtasks = [
        {
            "title": item[:120],
            "stage": idx + 1,
            "priority_level": "high" if idx == 0 else "medium",
        }
        for idx, item in enumerate(bullet_candidates[:8])
    ]
    summary = f"围绕「{title}」拆解为 {len(subtasks)} 个阶段可执行子任务，支持一键创建父子任务树并进入看板跟进。"
    return title, summary, subtasks


@router.get("")
def list_requirement_specs(
    project_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: dict = Depends(_actor),
    db: Session = Depends(get_db),
):
    workspace_id = int(user["workspace_id"])
    q = db.query(RequirementSpec).filter(RequirementSpec.workspace_id == workspace_id)
    if project_id is not None:
        q = q.filter(RequirementSpec.project_id == project_id)
    if not is_admin(user):
        q = q.filter(RequirementSpec.creator_id == user["id"])
    rows = q.order_by(RequirementSpec.id.desc()).limit(limit).all()
    return {"specs": [row.to_dict() for row in rows]}


@router.post("", status_code=201)
def create_requirement_spec(
    payload: dict,
    user: dict = Depends(_actor),
    db: Session = Depends(get_db),
):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体格式无效")
    raw_input = str(payload.get("raw_input") or payload.get("description") or "").strip()
    if not raw_input:
        raise HTTPException(status_code=400, detail="请输入需求内容")

    workspace_id = int(user["workspace_id"])
    project_id = payload.get("project_id")
    project_obj = None
    if project_id is not None:
        if isinstance(project_id, bool) or not isinstance(project_id, int) or project_id < 1:
            raise HTTPException(status_code=400, detail="project_id 必须是正整数")
        project_obj = db.query(Project).filter_by(id=project_id, workspace_id=workspace_id).first()
        if project_obj is None or not scope_visible(db, user, "project", str(project_id)):
            raise HTTPException(status_code=404, detail="项目不存在")

    title, auto_summary, auto_subtasks = _parse_requirement_text(raw_input, payload.get("title"))
    custom_subtasks = payload.get("subtasks")
    if isinstance(custom_subtasks, list) and custom_subtasks:
        normalized = []
        for idx, entry in enumerate(custom_subtasks[:12]):
            if isinstance(entry, dict) and str(entry.get("title") or "").strip():
                normalized.append({
                    "title": str(entry["title"]).strip()[:120],
                    "stage": int(entry.get("stage") or (idx + 1)),
                    "priority_level": str(entry.get("priority_level") or "medium"),
                })
        if normalized:
            auto_subtasks = normalized

    summary = str(payload.get("summary") or "").strip() or auto_summary
    team_id = str(payload.get("team_id") or "").strip() or None

    now = utcnow()
    spec = RequirementSpec(
        workspace_id=workspace_id,
        project_id=project_id,
        team_id=team_id,
        creator_id=user["id"],
        title=title[:255],
        raw_input=raw_input,
        summary=summary,
        subtasks_json=json.dumps(auto_subtasks, ensure_ascii=False),
        status="draft",
        created_at=now,
        updated_at=now,
    )
    if project_obj is not None:
        project_obj.parsed_summary = summary
    db.add(spec)
    db.commit()
    db.refresh(spec)
    return {"ok": True, "spec": spec.to_dict()}


@router.post("/{spec_id}/dispatch")
def dispatch_requirement_spec(
    spec_id: int,
    payload: dict | None = None,
    user: dict = Depends(_actor),
    db: Session = Depends(get_db),
):
    payload = payload or {}
    workspace_id = int(user["workspace_id"])
    spec = db.query(RequirementSpec).filter_by(id=spec_id, workspace_id=workspace_id).first()
    if spec is None or (not is_admin(user) and spec.creator_id != user["id"]):
        raise HTTPException(status_code=404, detail="需求规格不存在")
    if spec.status == "dispatched" and spec.root_work_item_id:
        raise HTTPException(status_code=409, detail="该需求规格已派发为任务，请勿重复派发")

    project_id = payload.get("project_id", spec.project_id)
    if project_id is not None:
        project = db.query(Project).filter_by(id=int(project_id), workspace_id=workspace_id).first()
        if project is None or not scope_visible(db, user, "project", str(project_id)):
            raise HTTPException(status_code=404, detail="关联项目不存在")
        project_id = int(project_id)

    assignee_kind = payload.get("assignee_kind")
    assignee_id = payload.get("assignee_id")
    if assignee_kind not in (None, "member", "agent", "team"):
        raise HTTPException(status_code=400, detail="assignee_kind 无效")
    if not assignee_id:
        assignee_kind = None
        assignee_id = None
    else:
        assignee_id = str(assignee_id)

    subtasks = spec.to_dict().get("subtasks") or []
    root_item = collab_service.create_item(
        db,
        creator=user["id"],
        title=spec.title,
        description=f"{spec.summary}\n\n---\n原始需求：\n{spec.raw_input}",
        assignee_kind=assignee_kind,
        assignee_id=assignee_id,
        team_id=spec.team_id,
        project_id=project_id,
        status="todo",
        triage_state="triaged",
        priority_level="high",
        workspace_id=workspace_id,
        commit=False,
    )
    db.flush()

    child_items = []
    for idx, sub in enumerate(subtasks):
        sub_title = str(sub.get("title") or "").strip()
        if not sub_title:
            continue
        p_level = str(sub.get("priority_level") or "medium")
        if p_level not in ("urgent", "high", "medium", "low", "none"):
            p_level = "medium"
        child = collab_service.create_item(
            db,
            creator=user["id"],
            title=sub_title,
            description=f"衍生自需求规格 #{spec.id}《{spec.title}》阶段 {idx + 1}",
            parent_id=root_item.id,
            stage=int(sub.get("stage") or (idx + 1)),
            team_id=spec.team_id,
            project_id=project_id,
            status="todo",
            triage_state="triaged",
            priority_level=p_level,
            workspace_id=workspace_id,
            commit=False,
        )
        child_items.append(child)

    now = utcnow()
    spec.status = "dispatched"
    spec.project_id = project_id
    spec.root_work_item_id = root_item.id
    spec.dispatched_at = now
    spec.updated_at = now
    declarative.append_change(db, "task", str(root_item.id), user["id"], "create", payload={"id": root_item.id})
    db.commit()
    db.refresh(spec)
    db.refresh(root_item)
    for child in child_items:
        db.refresh(child)

    return {
        "ok": True,
        "spec": spec.to_dict(),
        "root_task": root_item.to_dict(),
        "child_tasks": [c.to_dict() for c in child_items],
    }
