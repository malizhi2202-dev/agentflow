"""任务 API（P1-4）— 任务 CRUD / 状态机 / 负责人三轨 / 运行连接 / 订阅。

约定：
- 身份只来自中间件（`request.state.user`）；缺省 401。
- 非本人（非创建者 / 非 member 负责人 / 非管理员）一律 404——不泄露资源存在性。
- 状态转移只走 `collab_service.change_status`（白名单在服务层，不在提示词里）。
"""
import datetime
import hashlib
import json
import math
import mimetypes
import os
import re

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from auth import get_current_user, get_user as get_account, is_admin
from database import get_db
from models.collab import (ASSIGNEE_KINDS, TASK_STATUSES, TRIAGE_STATES,
                           InboxItem, MentionTarget, WorkItem, WorkItemActionReceipt,
                           WorkItemComment, WorkItemCommentReaction, WorkItemPin,
                           WorkItemPullRequest, WorkItemReaction,
                           WorkItemRun, WorkItemRunLease,
                           WorkItemStatusEvent, WorkItemSubscription)
from models.task_attachment import TaskAttachment
from models.comment_attachment import WorkItemCommentAttachment
from models.task_source_context import WorkItemSourceContext
from models.automation import AutomationRun
from models.project import Project, ProjectMember
from models.agent import Agent
from models.conversation import Conversation
from models.message import Message
from models.execution_event import ExecutionEvent
from models.task_saved_view import TaskSavedView
from models.task_view_preference import TaskViewPreference
from models.quick_action import QuickAction
from models.task_metadata import TaskLabel, WorkItemLabelLink, TaskPropertyDefinition, WorkItemPropertyValue
from services.task_metadata import (
    MetadataInvalid,
    PROPERTY_TYPES,
    PROPERTY_SORT_TYPES,
    MAX_ACTIVE_PROPERTIES,
    available_scopes,
    current_available_scopes,
    label_response,
    normalize_color,
    normalize_label_name,
    normalize_property_name,
    parse_property_filters,
    property_config,
    property_sort_expression,
    property_value_filter_predicate,
    property_response,
    scope_manageable,
    scope_visible_current as scope_visible,
    task_scope_predicate,
    task_scope,
    task_scopes,
    validate_property_filter_values,
    validate_property_value,
)
from models.teams import Team, TeamMember, TeamAgentMember
from models.user import AppUser
from models.session import PatToken, SessionToken
from models.workspace import WorkspaceMember
from services import collab_service
from time_utils import utcnow
from services.task_priority import (
    PRIORITY_DISPLAY_ORDER,
    PRIORITY_LEVELS,
    priority_level_from_score,
    priority_score_for_level,
    validate_priority_level,
    validate_priority_score,
)

def _workspace_context(request: Request, db: Session = Depends(get_db)) -> None:
    """Apply workspace membership before any task route reads or mutates rows."""
    user = get_current_user(request)
    requested = request.headers.get("X-Workspace-ID")
    if requested is None:
        requested = request.query_params.get("workspace_id")
    from services.workspaces import user_in_workspace
    request.state.workspace_user = user_in_workspace(db, user, requested)


router = APIRouter(prefix="/api/tasks", tags=["tasks"],
                   dependencies=[Depends(_workspace_context)])


def _validated_task_date(value: object, field: str) -> datetime.date | None:
    """Parse an optional calendar date in the API's exact YYYY-MM-DD format."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise HTTPException(status_code=400, detail=f"{field} 必须是 YYYY-MM-DD 日期")
    try:
        return datetime.date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{field} 必须是有效日期") from exc


def _validated_task_datetime(value: object, field: str) -> datetime.datetime:
    """Parse an RFC3339 timestamp and normalize it to the naive UTC DB convention."""
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})", value,
    ):
        raise HTTPException(status_code=400, detail=f"{field} 必须是带时区的 RFC3339 时间")
    try:
        parsed = datetime.datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{field} 必须是有效时间") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise HTTPException(status_code=400, detail=f"{field} 必须包含时区")
    return parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def _validated_task_position(value: object) -> float:
    """Parse a finite manual-order value; bools and numeric strings are not numbers here."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HTTPException(status_code=400, detail="position 必须是有限数字")
    try:
        position = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise HTTPException(status_code=400, detail="position 必须是有限数字") from exc
    if not math.isfinite(position):
        raise HTTPException(status_code=400, detail="position 必须是有限数字")
    return position


def _move_anchor_id(value: object, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise HTTPException(status_code=400, detail=f"{field} 必须是正整数或 null")
    return value


def _move_position(before: float | None, after: float | None) -> float | None:
    if before is not None and after is not None:
        if before >= after:
            return None
        position = before + (after - before) / 2
        return position if before < position < after and math.isfinite(position) else None
    if before is not None:
        position = before + 1.0
        return position if math.isfinite(position) and position > before else None
    if after is not None:
        position = after - 1.0
        return position if math.isfinite(position) and position < after else None
    return None


def _validate_expected_task_revision(payload: object, item: WorkItem) -> int:
    """Validate an optional client snapshot before any task side effect."""
    if not isinstance(payload, dict) or "expected_revision" not in payload:
        return int(item.revision or 1)
    value = payload.get("expected_revision")
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise HTTPException(status_code=400, detail="expected_revision 必须是正整数")
    current = int(item.revision or 1)
    if value != current:
        raise HTTPException(status_code=409, detail="任务已被其他操作更新，请重新加载后重试")
    return current


def _bump_task_revision(db: Session, item: WorkItem, current_revision: int) -> int:
    """Advance a task aggregate changed through related metadata tables.

    The compare-and-swap is in the same transaction as the metadata write. The
    mapped task object is expired after the direct UPDATE so it cannot later
    write its old snapshot back over the new revision.
    """
    from sqlalchemy import update

    result = db.execute(update(WorkItem).where(
        WorkItem.id == item.id,
        WorkItem.revision == current_revision,
    ).values(revision=current_revision + 1))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="任务已被其他操作更新，请重新加载后重试")
    db.expire(item, ["revision"])
    return current_revision + 1


def _task_priority_level(value: object) -> str:
    try:
        return validate_priority_level(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _task_priority_score(value: object) -> int:
    try:
        return validate_priority_score(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _visible_task_property(db: Session, user: dict, property_id: int) -> TaskPropertyDefinition:
    definition = db.query(TaskPropertyDefinition).filter_by(id=property_id).first()
    if (definition is None or definition.archived_at is not None
            or not scope_visible(db, user, definition.scope_type, definition.scope_id)):
        raise HTTPException(status_code=404, detail="属性不存在")
    return definition


def _validated_task_property_filters_with_definitions(
    db: Session, user: dict, raw: object,
) -> tuple[dict[int, list[object]], dict[int, TaskPropertyDefinition]]:
    try:
        filters = parse_property_filters(raw)
        if not filters:
            return {}, {}
        definitions = db.query(TaskPropertyDefinition).filter(
            TaskPropertyDefinition.id.in_(list(filters)),
        ).all()
        definitions_by_id = {definition.id: definition for definition in definitions}
        visible_scopes = None if is_admin(user) else set(current_available_scopes(db, user))
        validated = {}
        for property_id, values in filters.items():
            definition = definitions_by_id.get(property_id)
            if (definition is None or definition.archived_at is not None
                    or (visible_scopes is not None
                        and (definition.scope_type, definition.scope_id) not in visible_scopes)):
                raise HTTPException(status_code=404, detail="属性不存在")
            validated[property_id] = validate_property_filter_values(definition, values)
        return validated, definitions_by_id
    except MetadataInvalid as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _validated_task_property_filters(db: Session, user: dict, raw: object) -> dict[int, list[object]]:
    return _validated_task_property_filters_with_definitions(db, user, raw)[0]


def _property_sort_definition(db: Session, user: dict, sort: str) -> TaskPropertyDefinition | None:
    prefix = "property:"
    if not sort.startswith(prefix):
        return None
    raw_id = sort[len(prefix):]
    if not re.fullmatch(r"[1-9][0-9]{0,15}", raw_id):
        raise HTTPException(status_code=400, detail="排序字段无效")
    definition = _visible_task_property(db, user, int(raw_id))
    if definition.type not in PROPERTY_SORT_TYPES:
        raise HTTPException(status_code=400, detail="该属性不支持排序")
    return definition


def _revalidate_task_request_credential(db: Session, user: dict,
                                        request: Request | None) -> None:
    """Lock the cookie session or PAT used by this request through response assembly."""
    if request is None:
        return
    source = getattr(request.state, "auth_source", None)
    credential = getattr(request.state, "session", None) or {}
    now = utcnow()
    if source == "session":
        live = db.query(SessionToken.id).filter(
            SessionToken.id == credential.get("id"),
            SessionToken.user_id == user["id"],
            SessionToken.revoked_at.is_(None),
            SessionToken.expires_at > now,
            SessionToken.absolute_expires_at > now,
        ).with_for_update().populate_existing().one_or_none()
        if live is None:
            raise HTTPException(status_code=401, detail="会话已失效")
    elif source == "pat":
        live = db.query(PatToken.id).filter(
            PatToken.id == credential.get("id"),
            PatToken.user_id == user["id"],
            PatToken.revoked_at.is_(None),
            PatToken.expires_at > now,
        ).with_for_update().populate_existing().one_or_none()
        if live is None:
            raise HTTPException(status_code=401, detail="访问令牌已失效")


def _revalidate_task_query_scopes(
    db: Session, user: dict, *, properties: str | None = None, sort: str | None = None,
    group_by: str | None = None, label_id: int | None = None, project_id: int | None = None,
    label_ids: list[int] | None = None, project_ids: list[int] | None = None,
    access_scope_snapshot: set[tuple[str, str]] | None = None,
    request: Request | None = None,
) -> None:
    """Fence scope-bound query inputs again just before their response is returned."""
    _revalidate_task_caller(db, user)
    workspace_id = user.get("workspace_id")
    from services.workspaces import lock_workspace_for_admission
    try:
        lock_workspace_for_admission(db, workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail='工作区不存在') from exc
    if workspace_id is None or db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id=user["id"]
    ).with_for_update().populate_existing().one_or_none() is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    _revalidate_task_request_credential(db, user, request)
    if access_scope_snapshot is not None:
        revoked = access_scope_snapshot - _locked_task_access_scopes(db, user, access_scope_snapshot)
        if _revoked_scopes_contain_indirect_tasks(db, user, revoked):
            raise HTTPException(status_code=404, detail="任务访问范围已变化，请刷新")
    if properties:
        _validated_task_property_filters(db, user, properties)
    if sort and sort.startswith("property:"):
        _property_sort_definition(db, user, sort)
    if group_by:
        match = re.fullmatch(r"property:([1-9][0-9]{0,15})", group_by)
        if match:
            _visible_task_property(db, user, int(match.group(1)))
    if label_id is not None:
        label = db.query(TaskLabel).filter_by(id=label_id).first()
        if label is None or not scope_visible(db, user, label.scope_type, label.scope_id):
            raise HTTPException(status_code=404, detail="标签不存在")
    for selected_label_id in label_ids or []:
        label = db.query(TaskLabel).filter_by(id=selected_label_id).first()
        if label is None or not scope_visible(db, user, label.scope_type, label.scope_id):
            raise HTTPException(status_code=404, detail="标签不存在")
    if project_id is not None:
        project_query = db.query(Project).filter(Project.id == project_id)
        if user.get("workspace_id") is not None:
            project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
        project = project_query.first()
        if project is None or not scope_visible(db, user, "project", str(project_id)):
            raise HTTPException(status_code=404, detail="项目不存在")
    for selected_project_id in project_ids or []:
        project_query = db.query(Project).filter(Project.id == selected_project_id)
        if workspace_id is not None:
            project_query = project_query.filter(Project.workspace_id == workspace_id)
        project = project_query.first()
        if project is None or not scope_visible(db, user, "project", str(selected_project_id)):
            raise HTTPException(status_code=404, detail="项目不存在")


def _revalidate_task_caller(db: Session, user: dict) -> None:
    """Reject a disabled or downgraded account at the final task read boundary."""
    row = db.query(AppUser.active, AppUser.role).filter(
        AppUser.id == user["id"],
    ).with_for_update().one_or_none()
    if row is not None:
        active, role = row
    else:
        # Before the one-time user-table import, the JSON file is authoritative.
        account = get_account(user["id"])
        active = bool(account and account.get("active"))
        role = account.get("role") if account else None
    if not active or (not user.get("_pat_scoped") and role != user.get("role")):
        raise HTTPException(status_code=401, detail="账号状态已变化，请重新登录")


def _locked_task_access_scopes(
    db: Session, user: dict, snapshot: set[tuple[str, str]],
) -> set[tuple[str, str]]:
    """Read current task grants and hold their rows through the response transaction."""
    project_ids = sorted(int(ref) for kind, ref in snapshot if kind == "project" and ref.isdigit())
    team_ids = sorted(int(ref) for kind, ref in snapshot if kind == "team" and ref.isdigit())
    scopes = {("user", str(user["id"]))}
    if project_ids:
        projects = db.query(Project.id, Project.owner_id).filter(
            Project.id.in_(project_ids), Project.workspace_id == user.get("workspace_id"),
        ).order_by(Project.id).with_for_update().all()
        member_ids = {row[0] for row in db.query(ProjectMember.project_id).filter(
            ProjectMember.project_id.in_(project_ids), ProjectMember.user_id == user["id"],
        ).order_by(ProjectMember.project_id).with_for_update().all()}
        scopes.update(("project", str(project_id)) for project_id, owner_id in projects
                      if owner_id == user["id"] or project_id in member_ids)
    if team_ids:
        teams = db.query(Team.id, Team.owner_user_id).filter(
            Team.id.in_(team_ids),
        ).order_by(Team.id).with_for_update().all()
        member_ids = {row[0] for row in db.query(TeamMember.team_id).filter(
            TeamMember.team_id.in_(team_ids), TeamMember.user_id == user["id"],
        ).order_by(TeamMember.team_id).with_for_update().all()}
        scopes.update(("team", str(team_id)) for team_id, owner_id in teams
                      if owner_id == user["id"] or team_id in member_ids)
    return scopes


def _revoked_scopes_contain_indirect_tasks(
    db: Session, user: dict, revoked: set[tuple[str, str]],
) -> bool:
    """Fail only when a lost grant could have contributed private task rows."""
    from sqlalchemy import and_, or_

    project_ids = [int(ref) for kind, ref in revoked if kind == "project" and ref.isdigit()]
    team_ids = [int(ref) for kind, ref in revoked if kind == "team" and ref.isdigit()]
    scope_filters = []
    if project_ids:
        scope_filters.append(WorkItem.project_id.in_(project_ids))
    if team_ids:
        team_refs = [str(value) for value in team_ids]
        legacy_refs = [str(row[0]) for row in db.query(Team.legacy_squad_id).filter(
            Team.id.in_(team_ids), Team.legacy_squad_id.is_not(None),
        ).all()]
        scope_filters.append(and_(
            WorkItem.project_id.is_(None),
            or_(
                WorkItem.team_id.in_(team_refs),
                and_(WorkItem.assignee_kind == "team", WorkItem.assignee_id.in_(team_refs)),
                and_(WorkItem.assignee_kind == "squad", WorkItem.assignee_id.in_(legacy_refs))
                if legacy_refs else False,
            ),
        ))
    if not scope_filters:
        return False
    return db.query(WorkItem.id).filter(
        WorkItem.workspace_id == user.get("workspace_id"),
        WorkItem.creator_id != user["id"],
        or_(WorkItem.assignee_kind.is_(None), WorkItem.assignee_kind != "member",
            WorkItem.assignee_id.is_(None), WorkItem.assignee_id != user["id"]),
        or_(*scope_filters),
    ).limit(1).first() is not None


def _saved_view_fields(payload: dict, *, db: Session, user: dict, partial: bool = False) -> dict:
    fields: dict = {}
    if not partial or "name" in payload:
        name = payload.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
            raise HTTPException(status_code=400, detail="视图名称不能为空且不能超过 128 个字符")
        fields["name"] = name.strip()
    if not partial or "filters" in payload:
        filters = payload.get("filters")
        if not isinstance(filters, dict):
            raise HTTPException(status_code=400, detail="filters 必须是对象")
        allowed = {
            "urgent", "agentAssignee", "search", "status", "triage", "priority", "due", "scheduled",
            "priorityLevel",
            "assigneeKind", "assigneeId", "creatorId", "projectId", "includeArchived", "sort", "direction",
            "labelId", "propertyFilters", "groupBy", "boardGroupBy", "tableGroupBy", "tableColumns",
            "tableColumnWidths", "statuses", "priorities", "assignees", "creators", "projects",
            "labels", "includeNoAssignee", "includeNoProject", "runningOnly", "dateFilter",
        }
        unknown = set(filters) - allowed
        if unknown:
            raise HTTPException(status_code=400, detail=f"不支持的筛选字段: {', '.join(sorted(unknown))}")
        enum_values = {
            "status": {"", *_task_status_keys(db, user)},
            "triage": {"", *TRIAGE_STATES},
            "priority": {"", "high", "normal", "low"},
            "priorityLevel": {"", *PRIORITY_LEVELS},
            "due": {"", "none", "overdue", "upcoming"},
            "assigneeKind": {"", "member", "agent", "team", "squad"},
            "sort": {"title", "status", "priority", "priority_level", "start_date", "due_date", "created_at", "updated_at", "position"},
            "direction": {"asc", "desc"},
        }
        boolean_fields = {"urgent", "agentAssignee", "includeArchived", "scheduled",
                          "includeNoAssignee", "includeNoProject", "runningOnly"}
        text_limits = {"search": 200, "assigneeId": 64, "creatorId": 64, "projectId": 16, "labelId": 16}
        for key, value in filters.items():
            if key in {"statuses", "priorities", "assignees", "creators", "projects", "labels"}:
                if not isinstance(value, list) or len(value) > 100 or len(value) != len(set(map(str, value))):
                    raise HTTPException(status_code=400, detail=f"筛选字段 {key} 的值无效")
                if key == "statuses" and any(not isinstance(item, str) or item not in _task_status_keys(db, user) for item in value):
                    raise HTTPException(status_code=400, detail="筛选字段 statuses 的值无效")
                if key == "priorities" and any(not isinstance(item, str) or item not in PRIORITY_LEVELS for item in value):
                    raise HTTPException(status_code=400, detail="筛选字段 priorities 的值无效")
                if key in {"assignees", "creators", "projects"} and any(
                        not isinstance(item, str) or len(item) > 80 for item in value):
                    raise HTTPException(status_code=400, detail=f"筛选字段 {key} 的值无效")
                if key == "labels" and any(not isinstance(item, int) or isinstance(item, bool) or item <= 0 for item in value):
                    raise HTTPException(status_code=400, detail="筛选字段 labels 的值无效")
                continue
            if key == "dateFilter":
                if value is not None and (not isinstance(value, dict) or set(value) != {"field", "from", "to"}
                        or value.get("field") not in {"created_at", "updated_at"}
                        or any(not isinstance(value.get(part), str) or
                               (value[part] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value[part]))
                               for part in ("from", "to"))):
                    raise HTTPException(status_code=400, detail="筛选字段 dateFilter 的值无效")
                continue
            if key == "tableColumns":
                allowed_columns = {"title", "identifier", "status", "triage", "priority", "assignee", "project",
                                   "start_date", "due_date", "labels"}
                if (not isinstance(value, list) or not value or value[0] != "title" or
                        any(not isinstance(column, str) or column not in allowed_columns for column in value) or
                        len(value) != len(set(value))):
                    raise HTTPException(status_code=400, detail="筛选字段 tableColumns 的值无效")
                continue
            if key == "tableColumnWidths":
                allowed_columns = {"title", "identifier", "status", "triage", "priority", "assignee", "project",
                                   "start_date", "due_date", "labels"}
                if (not isinstance(value, dict) or
                        any(column not in allowed_columns or not isinstance(width, int) or isinstance(width, bool)
                            or width < 100 or width > 800 for column, width in value.items())):
                    raise HTTPException(status_code=400, detail="筛选字段 tableColumnWidths 的值无效")
                continue
            if key in {"groupBy", "boardGroupBy", "tableGroupBy"}:
                literals = {"status", "priority", "priority_level", "project", "assignee", "label"}
                if key == "tableGroupBy":
                    literals.add("none")
                if isinstance(value, str) and value in literals:
                    continue
                match = re.fullmatch(r"property:([1-9][0-9]{0,15})", value) if isinstance(value, str) else None
                if not match:
                    raise HTTPException(status_code=400, detail="筛选字段 groupBy 的值无效")
                definition = _visible_task_property(db, user, int(match.group(1)))
                if definition.type != "select":
                    raise HTTPException(status_code=400, detail="只有单选属性可用于看板分组")
                continue
            if key in boolean_fields and not isinstance(value, bool):
                raise HTTPException(status_code=400, detail=f"筛选字段 {key} 必须是布尔值")
            if key == "sort" and isinstance(value, str) and value.startswith("property:"):
                if not re.fullmatch(r"property:[1-9][0-9]{0,15}", value):
                    raise HTTPException(status_code=400, detail="筛选字段 sort 的值无效")
            elif key in enum_values and (not isinstance(value, str) or value not in enum_values[key]):
                raise HTTPException(status_code=400, detail=f"筛选字段 {key} 的值无效")
            if key in text_limits and (not isinstance(value, str) or len(value) > text_limits[key]):
                raise HTTPException(status_code=400, detail=f"筛选字段 {key} 的值无效")
            if key == "labelId" and value and not re.fullmatch(r"[1-9][0-9]{0,15}", value):
                raise HTTPException(status_code=400, detail="筛选字段 labelId 的值无效")
        if "sort" in filters and filters["sort"].startswith("property:"):
            _property_sort_definition(db, user, filters["sort"])
        if "propertyFilters" in filters:
            property_filters = _validated_task_property_filters(db, user, filters["propertyFilters"])
            filters["propertyFilters"] = {
                str(property_id): values for property_id, values in property_filters.items()
            }
        encoded = json.dumps(filters, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > 16_384:
            raise HTTPException(status_code=400, detail="筛选条件不能超过 16 KB")
        fields["filters_json"] = encoded
    return fields


@router.get("/views")
def list_saved_task_views(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    rows = db.query(TaskSavedView).filter(
        TaskSavedView.owner_id == user["id"],
    ).order_by(TaskSavedView.name.asc(), TaskSavedView.id.asc()).all()
    return {"views": [row.to_dict() for row in rows]}


def _view_preference_scope(db: Session, user: dict, scope_type: str,
                           scope_id: str | None) -> str:
    if scope_type == "workspace":
        return str(user["workspace_id"])
    if scope_type == "my":
        return str(user["id"])
    if scope_type != "project":
        raise HTTPException(status_code=400, detail="invalid scope_type")
    if not scope_id or not scope_id.isdecimal() or int(scope_id) <= 0:
        raise HTTPException(status_code=400, detail="scope_id is required for project scope")
    project = db.query(Project).filter_by(id=int(scope_id), workspace_id=user["workspace_id"]).first()
    if project is None or not scope_visible(db, user, "project", str(project.id)):
        raise HTTPException(status_code=404, detail="项目不存在")
    return str(project.id)


@router.get("/view-preference")
def get_task_view_preference(request: Request, scope_type: str = Query(...),
                             scope_id: str | None = None, db: Session = Depends(get_db)):
    user = _user(request)
    resolved = _view_preference_scope(db, user, scope_type, scope_id)
    row = db.get(TaskViewPreference, (user["workspace_id"], user["id"], scope_type, resolved))
    return row.to_dict() if row else {
        "scope_type": scope_type, "scope_id": resolved, "prefs": {}, "updated_at": "",
    }


@router.put("/view-preference")
def put_task_view_preference(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="invalid request body")
    scope_type = payload.get("scope_type")
    scope_id = payload.get("scope_id")
    resolved = _view_preference_scope(db, user, scope_type, str(scope_id) if scope_id is not None else None)
    prefs = payload.get("prefs", {})
    if not isinstance(prefs, dict):
        raise HTTPException(status_code=400, detail="prefs must be a JSON object")
    encoded = json.dumps(prefs, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > 16_384:
        raise HTTPException(status_code=400, detail="prefs exceeds 16 KB")
    key = (user["workspace_id"], user["id"], scope_type, resolved)
    statement = mysql_insert(TaskViewPreference).values(
        workspace_id=key[0], user_id=key[1], scope_type=key[2], scope_id=key[3],
        prefs_json=encoded, updated_at=collab_service._now(),
    )
    db.execute(statement.on_duplicate_key_update(
        prefs_json=statement.inserted.prefs_json,
        updated_at=statement.inserted.updated_at,
    ))
    db.commit()
    row = db.get(TaskViewPreference, key)
    return row.to_dict()


@router.post("/views", status_code=201)
def create_saved_task_view(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    fields = _saved_view_fields(payload if isinstance(payload, dict) else {}, db=db, user=user)
    row = TaskSavedView(owner_id=user["id"], **fields)
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="你已有同名保存视图") from exc
    db.refresh(row)
    return {"view": row.to_dict()}


@router.get("/views/{view_id}")
def get_saved_task_view(view_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    row = db.query(TaskSavedView).filter_by(id=view_id, owner_id=user["id"]).first()
    if row is None:
        raise HTTPException(status_code=404, detail="保存视图不存在")
    return {"view": row.to_dict()}


@router.put("/views/{view_id}")
def update_saved_task_view(view_id: int, payload: dict, request: Request,
                           db: Session = Depends(get_db)):
    user = _user(request)
    row = db.query(TaskSavedView).filter_by(id=view_id, owner_id=user["id"]).first()
    if row is None:
        raise HTTPException(status_code=404, detail="保存视图不存在")
    fields = _saved_view_fields(payload if isinstance(payload, dict) else {}, db=db, user=user, partial=True)
    if not fields:
        raise HTTPException(status_code=400, detail="没有可更新的视图字段")
    for key, value in fields.items():
        setattr(row, key, value)
    row.updated_at = collab_service._now()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="你已有同名保存视图") from exc
    db.refresh(row)
    return {"view": row.to_dict()}


@router.delete("/views/{view_id}")
def delete_saved_task_view(view_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    row = db.query(TaskSavedView).filter_by(id=view_id, owner_id=user["id"]).first()
    if row is None:
        raise HTTPException(status_code=404, detail="保存视图不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}


def _task_metadata(db: Session, user: dict, item: WorkItem) -> dict:
    scope_type, scope_id = task_scope(db, item)
    if not scope_visible(db, user, scope_type, scope_id):
        return {"metadata_scope_manageable": False, "labels": [], "properties": []}
    labels = db.query(TaskLabel).join(
        WorkItemLabelLink, WorkItemLabelLink.label_id == TaskLabel.id,
    ).filter(
        WorkItemLabelLink.work_item_id == item.id,
        TaskLabel.scope_type == scope_type,
        TaskLabel.scope_id == scope_id,
    ).order_by(TaskLabel.name.asc(), TaskLabel.id.asc()).all()
    definitions = db.query(TaskPropertyDefinition).filter(
        TaskPropertyDefinition.scope_type == scope_type,
        TaskPropertyDefinition.scope_id == scope_id,
    ).order_by(TaskPropertyDefinition.position.asc(), TaskPropertyDefinition.id.asc()).all()
    values = {row.property_id: row.value_json for row in db.query(WorkItemPropertyValue).filter(
        WorkItemPropertyValue.work_item_id == item.id,
    ).all()}
    # Recheck after reading the scoped rows. A membership can be revoked between
    # the task ACL check and metadata serialization in this same HTTP request.
    if not scope_visible(db, user, scope_type, scope_id):
        return {"metadata_scope_manageable": False, "labels": [], "properties": []}
    return {
        "metadata_scope_manageable": scope_manageable(db, user, scope_type, scope_id),
        "labels": [label.to_dict() for label in labels],
        "properties": [{
            "definition": definition.to_dict(),
            "value": json.loads(values[definition.id]) if definition.id in values else None,
        } for definition in definitions],
    }


def _task_dict_with_labels(db: Session, item: WorkItem) -> dict:
    result = item.to_dict()
    scope_type, scope_id = task_scope(db, item)
    result["labels"] = [label.to_dict() for label in db.query(TaskLabel).join(
        WorkItemLabelLink, WorkItemLabelLink.label_id == TaskLabel.id,
    ).filter(
        WorkItemLabelLink.work_item_id == item.id,
        TaskLabel.scope_type == scope_type,
        TaskLabel.scope_id == scope_id,
    ).order_by(TaskLabel.name.asc(), TaskLabel.id.asc()).all()]
    return result


def _task_dicts_with_labels(db: Session, items: list[WorkItem], user: dict) -> list[dict]:
    """Serialize one task page with a single scoped label lookup."""
    if not items:
        return []

    scopes = task_scopes(db, items)
    visible_scopes = set(current_available_scopes(db, user))
    item_ids = [item_id for item_id, scope in scopes.items() if scope in visible_scopes]
    label_rows = db.query(WorkItemLabelLink.work_item_id, TaskLabel).join(
        TaskLabel, WorkItemLabelLink.label_id == TaskLabel.id,
    ).filter(
        WorkItemLabelLink.work_item_id.in_(item_ids),
    ).order_by(
        TaskLabel.name.asc(), TaskLabel.id.asc(),
    ).all()

    labels_by_task: dict[int, list[dict]] = {item_id: [] for item_id in item_ids}
    for item_id, label in label_rows:
        if (label.scope_type, label.scope_id) == scopes[item_id]:
            labels_by_task[item_id].append(label.to_dict())

    # If access changed while the page was being assembled, strip labels from
    # every scope that is no longer visible before returning the response.
    visible_scopes = set(current_available_scopes(db, user))
    for item_id, scope in scopes.items():
        if scope not in visible_scopes:
            labels_by_task[item_id] = []

    results = []
    for item in items:
        result = item.to_dict()
        result["labels"] = labels_by_task[item.id]
        results.append(result)
    return results


def _metadata_scope_from_task(db: Session, user: dict, task_id: int) -> tuple[str, str, WorkItem]:
    item = _visible(db, user, task_id)
    scope_type, scope_id = task_scope(db, item)
    if not scope_visible(db, user, scope_type, scope_id):
        raise HTTPException(status_code=404, detail="任务元数据范围不存在")
    return scope_type, scope_id, item


def _parse_task_metadata_id(value: object, field: str) -> int:
    if isinstance(value, bool):
        raise HTTPException(status_code=400, detail=f"{field} 无效")
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{field} 无效")
    if parsed < 1:
        raise HTTPException(status_code=400, detail=f"{field} 无效")
    return parsed


@router.get("/labels")
def list_task_labels(request: Request, task_id: int | None = Query(default=None, ge=1),
                     db: Session = Depends(get_db)):
    user = _user(request)
    if task_id is not None:
        scope_type, scope_id, _item = _metadata_scope_from_task(db, user, task_id)
        scopes = [(scope_type, scope_id)]
    else:
        scopes = available_scopes(db, user)
    from sqlalchemy import or_, and_
    scope_filter = or_(*(and_(TaskLabel.scope_type == kind, TaskLabel.scope_id == ref)
                         for kind, ref in scopes)) if scopes else False
    rows = db.query(TaskLabel).filter(scope_filter).order_by(
        TaskLabel.scope_type.asc(), TaskLabel.scope_id.asc(), TaskLabel.name.asc(), TaskLabel.id.asc(),
    ).all()
    response_labels = [label_response(db, row) for row in rows]
    if task_id is not None and not scope_visible(db, user, scopes[0][0], scopes[0][1]):
        raise HTTPException(status_code=404, detail="任务元数据范围不存在")
    if task_id is None and not set(scopes).issubset(current_available_scopes(db, user)):
        raise HTTPException(status_code=404, detail="元数据范围已变化，请刷新")
    return {"labels": response_labels, "total": len(rows)}


@router.post("/labels", status_code=201)
def create_task_label(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    body = payload if isinstance(payload, dict) else {}
    task_id = _parse_task_metadata_id(body.get("task_id"), "task_id")
    scope_type, scope_id, _item = _metadata_scope_from_task(db, user, task_id)
    if not scope_manageable(db, user, scope_type, scope_id):
        raise HTTPException(status_code=403, detail="只有范围拥有者可以管理标签目录")
    _finalize_task_metadata_catalog_scope(
        db, user, scope_type, scope_id, request, task_id=task_id,
    )
    try:
        name = normalize_label_name(body.get("name"))
        color = normalize_color(body.get("color"))
    except MetadataInvalid as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    description = body.get("description", "")
    if not isinstance(description, str) or len(description) > 500:
        raise HTTPException(status_code=400, detail="标签说明不能超过 500 个字符")
    row = TaskLabel(scope_type=scope_type, scope_id=scope_id, owner_id=user["id"],
                    name=name, normalized_name=name.casefold(), description=description.strip(), color=color)
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="此范围已有同名标签") from exc
    db.refresh(row)
    return {"label": label_response(db, row)}


@router.patch("/labels/{label_id}")
def update_task_label(label_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    row = db.query(TaskLabel).filter_by(id=label_id).first()
    if row is None or not scope_visible(db, user, row.scope_type, row.scope_id):
        raise HTTPException(status_code=404, detail="标签不存在")
    if not scope_manageable(db, user, row.scope_type, row.scope_id):
        raise HTTPException(status_code=403, detail="只有范围拥有者可以管理标签目录")
    scope_type, scope_id = row.scope_type, row.scope_id
    _finalize_task_metadata_catalog_scope(db, user, scope_type, scope_id, request)
    row = db.query(TaskLabel).filter_by(
        id=label_id, scope_type=scope_type, scope_id=scope_id,
    ).with_for_update().populate_existing().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="标签不存在")
    body = payload if isinstance(payload, dict) else {}
    changed = False
    if "name" in body:
        try:
            row.name = normalize_label_name(body["name"])
        except MetadataInvalid as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        row.normalized_name = row.name.casefold()
        changed = True
    if "color" in body:
        try:
            row.color = normalize_color(body["color"])
        except MetadataInvalid as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        changed = True
    if "description" in body:
        if not isinstance(body["description"], str) or len(body["description"]) > 500:
            raise HTTPException(status_code=400, detail="标签说明不能超过 500 个字符")
        row.description = body["description"].strip()
        changed = True
    if not changed:
        raise HTTPException(status_code=400, detail="没有可更新的标签字段")
    row.updated_at = collab_service._now()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="此范围已有同名标签") from exc
    db.refresh(row)
    return {"label": label_response(db, row)}


@router.delete("/labels/{label_id}")
def delete_task_label(label_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    row = db.query(TaskLabel).filter_by(id=label_id).first()
    if row is None or not scope_visible(db, user, row.scope_type, row.scope_id):
        raise HTTPException(status_code=404, detail="标签不存在")
    if not scope_manageable(db, user, row.scope_type, row.scope_id):
        raise HTTPException(status_code=403, detail="只有范围拥有者可以管理标签目录")
    scope_type, scope_id = row.scope_type, row.scope_id
    affected_task_ids = [linked[0] for linked in db.query(WorkItemLabelLink.work_item_id)
                         .filter_by(label_id=label_id).all()]
    locked_items = _finalize_task_metadata_catalog_scope(
        db, user, scope_type, scope_id, request, related_task_ids=affected_task_ids,
    )
    row = db.query(TaskLabel).filter_by(
        id=label_id, scope_type=scope_type, scope_id=scope_id,
    ).with_for_update().populate_existing().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="标签不存在")
    current_links = {link[0] for link in db.query(WorkItemLabelLink.work_item_id).filter_by(
        label_id=label_id,
    ).with_for_update().all()}
    for task_id in sorted(current_links):
        item = locked_items.get(task_id)
        if item is not None:
            _bump_task_revision(db, item, int(item.revision or 1))
    db.query(WorkItemLabelLink).filter_by(label_id=label_id).delete(synchronize_session=False)
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.put("/{task_id}/labels")
def set_task_labels(task_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    raw_ids = (payload if isinstance(payload, dict) else {}).get("label_ids")
    if not isinstance(raw_ids, list) or len(raw_ids) > 50:
        raise HTTPException(status_code=400, detail="label_ids 必须是最多 50 个标签编号的数组")
    try:
        label_ids = [_parse_task_metadata_id(value, "label_id") for value in raw_ids]
    except HTTPException:
        raise
    if len(label_ids) != len(set(label_ids)):
        raise HTTPException(status_code=400, detail="label_ids 不能重复")
    item = _finalize_task_mutation(db, user, task_id, request)
    current_revision = _validate_expected_task_revision(payload, item)
    scope_type, scope_id = task_scope(db, item)
    if not scope_visible(db, user, scope_type, scope_id):
        raise HTTPException(status_code=404, detail="任务元数据范围不存在")
    labels = db.query(TaskLabel).filter(
        TaskLabel.id.in_(label_ids) if label_ids else False,
        TaskLabel.scope_type == scope_type,
        TaskLabel.scope_id == scope_id,
    ).with_for_update().populate_existing().all()
    if len(labels) != len(label_ids):
        raise HTTPException(status_code=404, detail="标签不存在或不属于此任务范围")
    current_ids = [row[0] for row in db.query(WorkItemLabelLink.label_id)
                   .filter_by(work_item_id=task_id).order_by(WorkItemLabelLink.label_id.asc()).all()]
    if current_ids == sorted(label_ids):
        return {"labels": [row.to_dict() for row in labels], "revision": current_revision}
    db.query(WorkItemLabelLink).filter_by(work_item_id=task_id).delete(synchronize_session=False)
    db.add_all(WorkItemLabelLink(work_item_id=task_id, label_id=label_id, created_by=user["id"])
               for label_id in label_ids)
    revision = _bump_task_revision(db, item, current_revision)
    db.commit()
    return {"labels": [row.to_dict() for row in labels], "revision": revision}


def _property_scopes(db: Session, user: dict, task_id: int | None) -> tuple[list[tuple[str, str]], WorkItem | None]:
    if task_id is None:
        return available_scopes(db, user), None
    scope_type, scope_id, item = _metadata_scope_from_task(db, user, task_id)
    return [(scope_type, scope_id)], item


@router.get("/properties")
def list_task_properties(request: Request, task_id: int | None = Query(default=None, ge=1),
                         include_archived: bool = Query(default=False), db: Session = Depends(get_db)):
    user = _user(request)
    scopes, _item = _property_scopes(db, user, task_id)
    from sqlalchemy import and_, or_
    scope_filter = or_(*(and_(TaskPropertyDefinition.scope_type == kind,
                              TaskPropertyDefinition.scope_id == ref) for kind, ref in scopes)) if scopes else False
    query = db.query(TaskPropertyDefinition).filter(scope_filter)
    if not include_archived:
        query = query.filter(TaskPropertyDefinition.archived_at.is_(None))
    rows = query.order_by(TaskPropertyDefinition.position.asc(), TaskPropertyDefinition.id.asc()).all()
    response_properties = [property_response(db, row) for row in rows]
    if task_id is not None:
        scope_type, scope_id = scopes[0]
        if not scope_visible(db, user, scope_type, scope_id):
            raise HTTPException(status_code=404, detail="任务元数据范围不存在")
    elif not set(scopes).issubset(current_available_scopes(db, user)):
        raise HTTPException(status_code=404, detail="元数据范围已变化，请刷新")
    return {"properties": response_properties, "total": len(rows)}


@router.post("/properties", status_code=201)
def create_task_property(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    body = payload if isinstance(payload, dict) else {}
    task_id = _parse_task_metadata_id(body.get("task_id"), "task_id")
    scope_type, scope_id, _item = _metadata_scope_from_task(db, user, task_id)
    if not scope_manageable(db, user, scope_type, scope_id):
        raise HTTPException(status_code=403, detail="只有范围拥有者可以管理自定义属性")
    _finalize_task_metadata_catalog_scope(
        db, user, scope_type, scope_id, request, task_id=task_id,
    )
    try:
        name, normalized = normalize_property_name(body.get("name"))
        prop_type = body.get("type")
        if prop_type not in PROPERTY_TYPES:
            raise MetadataInvalid(f"属性类型无效，可选：{', '.join(sorted(PROPERTY_TYPES))}")
        config = property_config(prop_type, body.get("config"))
    except MetadataInvalid as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    description, icon = body.get("description", ""), body.get("icon", "")
    if not isinstance(description, str) or len(description) > 500:
        raise HTTPException(status_code=400, detail="属性说明不能超过 500 个字符")
    if not isinstance(icon, str) or len(icon) > 32:
        raise HTTPException(status_code=400, detail="属性图标名称不能超过 32 个字符")
    active_count = db.query(TaskPropertyDefinition.id).filter_by(
        scope_type=scope_type, scope_id=scope_id,
    ).filter(TaskPropertyDefinition.archived_at.is_(None)).count()
    if active_count >= MAX_ACTIVE_PROPERTIES:
        raise HTTPException(status_code=409, detail=f"每个范围最多有 {MAX_ACTIVE_PROPERTIES} 个活动自定义属性")
    position = body.get("position", float(active_count))
    if isinstance(position, bool) or not isinstance(position, (int, float)) or not math.isfinite(position):
        raise HTTPException(status_code=400, detail="属性排序位置必须是有限数字")
    row = TaskPropertyDefinition(
        scope_type=scope_type, scope_id=scope_id, owner_id=user["id"], name=name,
        normalized_name=normalized, type=prop_type, description=description.strip(), icon=icon.strip(),
        config_json=json.dumps(config, ensure_ascii=False, separators=(",", ":")), position=float(position),
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="此范围已有同名属性") from exc
    db.refresh(row)
    return {"property": property_response(db, row)}


@router.get("/properties/{property_id}")
def get_task_property(property_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    row = db.query(TaskPropertyDefinition).filter_by(id=property_id).first()
    if row is None or not scope_visible(db, user, row.scope_type, row.scope_id):
        raise HTTPException(status_code=404, detail="自定义属性不存在")
    result = property_response(db, row)
    if not scope_visible(db, user, row.scope_type, row.scope_id):
        raise HTTPException(status_code=404, detail="自定义属性不存在")
    return {"property": result}


@router.patch("/properties/{property_id}")
def update_task_property(property_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    row = db.query(TaskPropertyDefinition).filter_by(id=property_id).first()
    if row is None or not scope_visible(db, user, row.scope_type, row.scope_id):
        raise HTTPException(status_code=404, detail="自定义属性不存在")
    if not scope_manageable(db, user, row.scope_type, row.scope_id):
        raise HTTPException(status_code=403, detail="只有范围拥有者可以管理自定义属性")
    scope_type, scope_id = row.scope_type, row.scope_id
    _finalize_task_metadata_catalog_scope(db, user, scope_type, scope_id, request)
    row = db.query(TaskPropertyDefinition).filter_by(
        id=property_id, scope_type=scope_type, scope_id=scope_id,
    ).with_for_update().populate_existing().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="自定义属性不存在")
    body = payload if isinstance(payload, dict) else {}
    changed = False
    if "name" in body:
        try:
            row.name, row.normalized_name = normalize_property_name(body["name"])
        except MetadataInvalid as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        changed = True
    if "description" in body:
        if not isinstance(body["description"], str) or len(body["description"]) > 500:
            raise HTTPException(status_code=400, detail="属性说明不能超过 500 个字符")
        row.description = body["description"].strip()
        changed = True
    if "icon" in body:
        if not isinstance(body["icon"], str) or len(body["icon"]) > 32:
            raise HTTPException(status_code=400, detail="属性图标名称不能超过 32 个字符")
        row.icon = body["icon"].strip()
        changed = True
    if "position" in body:
        value = body["position"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise HTTPException(status_code=400, detail="属性排序位置必须是有限数字")
        row.position = float(value)
        changed = True
    if "config" in body:
        try:
            config = property_config(row.type, body["config"])
        except MetadataInvalid as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        new_ids = {option["id"] for option in config.get("options", [])}
        old_ids = {option["id"] for option in json.loads(row.config_json or "{}").get("options", [])}
        removed = old_ids - new_ids
        if removed:
            values = db.query(WorkItemPropertyValue.value_json).filter_by(property_id=row.id).all()
            for (stored,) in values:
                value = json.loads(stored)
                referenced = set(value) if isinstance(value, list) else {value}
                if referenced & removed:
                    raise HTTPException(status_code=409, detail="已有任务正在使用将被移除的选项")
        row.config_json = json.dumps(config, ensure_ascii=False, separators=(",", ":"))
        changed = True
    if "archived" in body:
        archived = body["archived"]
        if not isinstance(archived, bool):
            raise HTTPException(status_code=400, detail="archived 必须是布尔值")
        if not archived and row.archived_at is not None:
            active_count = db.query(TaskPropertyDefinition.id).filter_by(
                scope_type=row.scope_type, scope_id=row.scope_id,
            ).filter(TaskPropertyDefinition.archived_at.is_(None)).count()
            if active_count >= MAX_ACTIVE_PROPERTIES:
                raise HTTPException(status_code=409, detail=f"每个范围最多有 {MAX_ACTIVE_PROPERTIES} 个活动自定义属性")
        row.archived_at = collab_service._now() if archived else None
        changed = True
    if not changed:
        raise HTTPException(status_code=400, detail="没有可更新的属性字段")
    row.updated_at = collab_service._now()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="此范围已有同名属性") from exc
    db.refresh(row)
    return {"property": property_response(db, row)}


@router.put("/{task_id}/properties/{property_id}")
def set_task_property_value(task_id: int, property_id: int, payload: dict,
                            request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    current_revision = _validate_expected_task_revision(payload, item)
    scope_type, scope_id = task_scope(db, item)
    if not scope_visible(db, user, scope_type, scope_id):
        raise HTTPException(status_code=404, detail="任务元数据范围不存在")
    definition = db.query(TaskPropertyDefinition).filter_by(
        id=property_id, scope_type=scope_type, scope_id=scope_id,
    ).with_for_update().populate_existing().first()
    if definition is None:
        raise HTTPException(status_code=404, detail="自定义属性不存在")
    if definition.archived_at is not None:
        raise HTTPException(status_code=409, detail="自定义属性已归档，不能写入新值")
    try:
        value = validate_property_value(db, definition, (payload or {}).get("value"))
    except MetadataInvalid as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    from sqlalchemy.dialects.mysql import insert as mysql_insert
    from time_utils import utcnow
    now = utcnow()
    value_json = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    existing = db.query(WorkItemPropertyValue).filter_by(
        work_item_id=task_id, property_id=property_id,
    ).first()
    if existing is not None:
        try:
            unchanged = json.loads(existing.value_json) == value
        except (TypeError, ValueError):
            unchanged = False
        if unchanged:
            return {"property": definition.to_dict(), "value": value, "revision": current_revision}
    statement = mysql_insert(WorkItemPropertyValue).values(
        work_item_id=task_id, property_id=property_id,
        value_json=value_json,
        updated_by=user["id"], created_at=now, updated_at=now,
    )
    db.execute(statement.on_duplicate_key_update(
        value_json=statement.inserted.value_json,
        updated_by=statement.inserted.updated_by,
        updated_at=statement.inserted.updated_at,
    ))
    revision = _bump_task_revision(db, item, current_revision)
    db.commit()
    return {"property": definition.to_dict(), "value": value, "revision": revision}


@router.delete("/{task_id}/properties/{property_id}")
def delete_task_property_value(task_id: int, property_id: int, request: Request,
                               payload: dict | None = None,
                               db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    current_revision = _validate_expected_task_revision(payload or {}, item)
    scope_type, scope_id = task_scope(db, item)
    if not scope_visible(db, user, scope_type, scope_id):
        raise HTTPException(status_code=404, detail="任务元数据范围不存在")
    definition = db.query(TaskPropertyDefinition).filter_by(
        id=property_id, scope_type=scope_type, scope_id=scope_id,
    ).with_for_update().populate_existing().first()
    if definition is None:
        raise HTTPException(status_code=404, detail="自定义属性不存在")
    deleted = db.query(WorkItemPropertyValue).filter_by(work_item_id=task_id, property_id=property_id).delete(
        synchronize_session=False,
    )
    revision = (_bump_task_revision(db, item, current_revision) if deleted else current_revision)
    db.commit()
    return {"ok": True, "revision": revision}


def _validated_stage(payload: dict, parent_id: int | None) -> int | None:
    if "stage" not in payload:
        return None
    value = payload["stage"]
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 2147483647:
        raise HTTPException(status_code=400, detail="stage 必须是 1 到 2147483647 的整数")
    if parent_id is None:
        raise HTTPException(status_code=400, detail="只有子任务可以设置 stage")
    return value


def _stage_summary(db: Session, workspace_id: int, rows: list[WorkItem]) -> dict:
    from services.task_status_catalog import effective_status_map

    effective = effective_status_map(db, workspace_id, (row.status for row in rows))

    def counts(group: list[WorkItem]) -> dict:
        done = sum(effective.get(row.status, row.status) == "done" for row in group)
        cancelled = sum(effective.get(row.status, row.status) == "cancelled" for row in group)
        return {"total": len(group), "done": done, "cancelled": cancelled,
                "open": len(group) - done - cancelled}

    by_stage: dict[int, list[WorkItem]] = {}
    ungrouped = []
    for row in rows:
        if row.stage is None:
            ungrouped.append(row)
        else:
            by_stage.setdefault(row.stage, []).append(row)
    explicit = sorted(by_stage)
    return {
        "mode": "explicit" if explicit else "implicit",
        "items": [{"stage": number, **counts(by_stage[number])}
                  for number in explicit],
        "ungrouped": counts(ungrouped),
        "total_visible": len(rows),
    }


def _delete_work_items(db: Session, items: list[WorkItem], actor: str = "system") -> int:
    from services.team_activity import serialize_active_work_item_runs

    with serialize_active_work_item_runs(db, [item.id for item in items]):
        return _delete_work_items_locked(db, items, actor)


def _delete_work_items_locked(db: Session, items: list[WorkItem], actor: str) -> int:
    """Delete task context atomically, request cancellation, and detach surviving children."""
    ids = [item.id for item in items]
    if not ids:
        return 0
    attachments = db.query(TaskAttachment).filter(TaskAttachment.work_item_id.in_(ids)).all()
    comment_attachments = db.query(WorkItemCommentAttachment).filter(
        WorkItemCommentAttachment.work_item_id.in_(ids),
    ).all()
    if attachments or comment_attachments:
        from services.task_attachments import enqueue_cleanup
        enqueue_cleanup(db, [
            (row.workspace_id, row.work_item_id, row.file_path)
            for row in [*attachments, *comment_attachments]
        ])
    now = collab_service._now()
    from services import declarative
    detached_child_ids = [row[0] for row in db.query(WorkItem.id).filter(
        WorkItem.parent_id.in_(ids), WorkItem.id.notin_(ids),
    ).all()]
    for item in items:
        readers = []
        member_ids = db.query(WorkspaceMember.user_id).filter_by(
            workspace_id=item.workspace_id,
        ).all()
        for (user_id,) in member_ids:
            account = db.get(AppUser, user_id)
            if account is None:
                legacy = get_account(user_id)
                role = legacy.get("role", "member") if legacy and legacy.get("active", True) else None
            else:
                role = account.role if account.active else None
            if role is None:
                continue
            try:
                _visible(db, {"id": user_id, "role": role,
                              "workspace_id": item.workspace_id}, item.id)
            except HTTPException:
                continue
            readers.append(str(user_id))
        declarative.append_change(db, "task", str(item.id), actor, "delete",
                                  payload={"id": item.id, "_acl": {
                                      "workspace_id": item.workspace_id,
                                      "reader_ids": sorted(set(readers)),
                                  }})
    # preserves children when their parent issue is removed. If a child
    # is itself selected for deletion, it is removed in this same transaction.
    db.query(WorkItem).filter(WorkItem.parent_id.in_(ids), WorkItem.id.notin_(ids)).update(
        {WorkItem.parent_id: None, WorkItem.stage: None, WorkItem.updated_at: now,
         WorkItem.revision: WorkItem.revision + 1}, synchronize_session=False,
    )
    for child_id in detached_child_ids:
        declarative.append_change(db, "task", str(child_id), actor, "update",
                                  payload={"id": child_id})
    for item in items:
        runs = db.query(WorkItemRun).filter(
            WorkItemRun.work_item_id == item.id,
        ).with_for_update().populate_existing().all()
        for run in runs:
            if run.status == "queued":
                run.status = "cancelled"
                run.cancel_requested_at = run.cancel_requested_at or now
                run.cancel_reason = run.cancel_reason or "task_deleted"
                run.finished_at = now
            elif run.status == "running":
                run.cancel_requested_at = run.cancel_requested_at or now
                run.cancel_reason = run.cancel_reason or "task_deleted"
        comment_ids = [row[0] for row in db.query(WorkItemComment.id).filter(
            WorkItemComment.work_item_id == item.id).all()]
        if comment_ids:
            db.query(MentionTarget).filter(MentionTarget.comment_id.in_(comment_ids)).delete(synchronize_session=False)
        db.query(WorkItemCommentAttachment).filter_by(work_item_id=item.id).delete(synchronize_session=False)
        db.query(WorkItemComment).filter(WorkItemComment.work_item_id == item.id).delete(synchronize_session=False)
        db.query(WorkItemStatusEvent).filter(WorkItemStatusEvent.work_item_id == item.id).delete(synchronize_session=False)
        db.query(WorkItemActionReceipt).filter(WorkItemActionReceipt.work_item_id == item.id).delete(synchronize_session=False)
        db.query(WorkItemSubscription).filter(WorkItemSubscription.work_item_id == item.id).delete(synchronize_session=False)
        db.query(InboxItem).filter(InboxItem.work_item_id == item.id).delete(synchronize_session=False)
        running_run_ids = [run.run_id for run in runs if run.status == "running"]
        lease_query = db.query(WorkItemRunLease).filter(WorkItemRunLease.work_item_id == item.id)
        if running_run_ids:
            # Keep a live executor's fencing lease until it receives the
            # cancellation request and acknowledges termination.
            lease_query = lease_query.filter(WorkItemRunLease.run_id.notin_(running_run_ids))
        lease_query.delete(synchronize_session=False)
        db.delete(item)
    automation_run_ids = [item.automation_run_id for item in items if item.automation_run_id]
    linked_run_filter = AutomationRun.task_id.in_(ids)
    if automation_run_ids:
        linked_run_filter = linked_run_filter | AutomationRun.id.in_(automation_run_ids)
    linked_runs = db.query(AutomationRun).filter(linked_run_filter).all()
    for automation_run in linked_runs:
        automation_run.task_id = None
        if automation_run.status in ("queued", "running"):
            automation_run.status = "cancelled"
            automation_run.error = "关联任务已删除，自动化运行已取消"
            automation_run.error_kind = "gate"
            automation_run.finished_at = now
    db.commit()
    return len(items)


def _user(request: Request) -> dict:
    scoped_user = getattr(request.state, "workspace_user", None)
    if scoped_user:
        return scoped_user
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _task_status_keys(db: Session, user: dict) -> list[str]:
    from services.task_status_catalog import active_keys
    workspace_id = user.get("workspace_id")
    return active_keys(db, int(workspace_id)) if workspace_id else list(TASK_STATUSES)


def _validate_task_status(db: Session, user: dict, status: object) -> str:
    from services.task_status_catalog import TaskStatusError, require_active_status
    try:
        require_active_status(db, int(user.get("workspace_id") or 0), status)
    except (TaskStatusError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="任务状态无效") from exc
    return str(status).strip()


def _visible(db: Session, user: dict, task_id: int) -> WorkItem:
    item = db.query(WorkItem).filter(
        WorkItem.id == task_id,
        WorkItem.workspace_id == user.get("workspace_id"),
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if is_admin(user):
        return item
    mine = item.creator_id == user["id"] or (
        item.assignee_kind == "member" and item.assignee_id == user["id"]
    )
    # Team participation does not grant access to a project's private task context.
    if not item.project_id:
        team = None
        if item.assignee_kind == "team" and str(item.assignee_id or "").isdigit():
            team = db.query(Team).filter(Team.id == int(item.assignee_id)).first()
        elif item.assignee_kind == "squad" and str(item.assignee_id or "").isdigit():
            from services.team_service import team_for_legacy_squad_id
            team = team_for_legacy_squad_id(db, int(item.assignee_id))
        if team:
            mine = mine or team.owner_user_id == user["id"] or db.query(TeamMember.id).filter_by(
                team_id=team.id, user_id=user["id"],
            ).first() is not None
        if item.team_id and str(item.team_id).isdigit():
            team = db.query(Team).filter(Team.id == int(item.team_id)).first()
            mine = mine or bool(team and (team.owner_user_id == user["id"] or db.query(
                TeamMember.id,
            ).filter_by(team_id=team.id, user_id=user["id"]).first() is not None))
    if item.project_id:
        project_query = db.query(Project).filter(Project.id == item.project_id)
        if user.get("workspace_id") is not None:
            project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
        project = project_query.first()
        from services.project_access import can_use_project
        mine = mine or bool(project and can_use_project(db, project, user))
    if not mine:
        from services.task_group_bindings import can_read_shared_task
        mine = can_read_shared_task(db, item, user)
    if not mine:
        raise HTTPException(status_code=404, detail="任务不存在")
    return item


def _visible_current(db: Session, user: dict, task_id: int) -> WorkItem:
    """Lock current task and grant rows before returning a private task response."""
    item = (db.query(WorkItem).filter(
        WorkItem.id == task_id,
        WorkItem.workspace_id == user.get("workspace_id"),
    ).with_for_update().populate_existing().one_or_none())
    if item is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if is_admin(user):
        return item
    user_id = user["id"]
    if item.creator_id == user_id or (
            item.assignee_kind == "member" and item.assignee_id == user_id):
        return item
    if item.project_id:
        project = (db.query(Project).filter(
            Project.id == item.project_id,
            Project.workspace_id == user.get("workspace_id"),
        ).with_for_update().populate_existing().one_or_none())
        if project is not None and (project.owner_id == user_id or db.query(ProjectMember.id).filter_by(
                project_id=project.id, user_id=user_id,
        ).with_for_update().first() is not None):
            return item
    else:
        team_ids: set[int] = set()
        if item.assignee_kind == "team" and str(item.assignee_id or "").isdigit():
            team_ids.add(int(item.assignee_id))
        elif item.assignee_kind == "squad" and str(item.assignee_id or "").isdigit():
            from services.team_service import team_for_legacy_squad_id
            team = team_for_legacy_squad_id(db, int(item.assignee_id))
            if team is not None:
                team_ids.add(team.id)
        if item.team_id and str(item.team_id).isdigit():
            team_ids.add(int(item.team_id))
        for team_id in sorted(team_ids):
            team = (db.query(Team).filter_by(id=team_id)
                    .with_for_update().populate_existing().one_or_none())
            if team is not None and (team.owner_user_id == user_id or db.query(TeamMember.id).filter_by(
                    team_id=team_id, user_id=user_id,
            ).with_for_update().first() is not None):
                return item
    from services.task_group_bindings import can_read_shared_task
    if can_read_shared_task(db, item, user):
        return item
    raise HTTPException(status_code=404, detail="任务不存在")


def _finalize_task_read(db: Session, user: dict, task_id: int,
                        request: Request | None = None) -> None:
    """Fence the caller and current task grant after response data is assembled."""
    _revalidate_task_query_scopes(db, user, request=request)
    _visible_current(db, user, task_id)


def _finalize_task_mutations(db: Session, user: dict, task_ids: list[int],
                             request: Request) -> dict[int, WorkItem]:
    """Lock current caller/grants and all task rows before one or many writes."""
    _revalidate_task_query_scopes(db, user, request=request)
    items: dict[int, WorkItem] = {}
    for task_id in sorted(set(task_ids)):
        item = _visible_current(db, user, task_id)
        _require_task_manager(db, user, item)
        items[task_id] = item
    return items


def _finalize_task_mutation(db: Session, user: dict, task_id: int,
                            request: Request) -> WorkItem:
    """Lock current identity/grants and recheck manager rights before a write."""
    return _finalize_task_mutations(db, user, [task_id], request)[task_id]


def _finalize_task_retry_mutation(db: Session, user: dict, task_id: int,
                                  request: Request) -> WorkItem:
    """Fence run retries; source-context retries belong only to their requester."""
    _revalidate_task_query_scopes(db, user, request=request)
    item = _visible_current(db, user, task_id)
    context = (db.query(WorkItemSourceContext).filter_by(
        child_work_item_id=item.id, workspace_id=item.workspace_id,
    ).with_for_update().populate_existing().one_or_none())
    if context is not None:
        if context.requester_id != user["id"]:
            raise HTTPException(status_code=403, detail="只有来源上下文的原请求者可以重试运行")
    else:
        _require_task_manager(db, user, item)
    return item


def _finalize_task_metadata_catalog_scope(
    db: Session, user: dict, scope_type: str, scope_id: str, request: Request, *,
    task_id: int | None = None, related_task_ids: list[int] | None = None,
) -> dict[int, WorkItem]:
    """Hold current identity and scope-owner grants through a metadata catalog write."""
    _revalidate_task_query_scopes(db, user, request=request)
    workspace_id = user.get("workspace_id")
    locked_items: dict[int, WorkItem] = {}
    task_ids = set(related_task_ids or ())
    if task_id is not None:
        task_ids.add(task_id)
    if task_ids:
        rows = db.query(WorkItem).filter(
            WorkItem.id.in_(sorted(task_ids)),
            WorkItem.workspace_id == workspace_id,
        ).order_by(WorkItem.id.asc()).with_for_update().populate_existing().all()
        locked_items = {item.id: item for item in rows}
        if task_id is not None:
            item = locked_items.get(task_id)
            if item is None:
                raise HTTPException(status_code=404, detail="任务不存在")
            current_scope = task_scope(db, item)
            if current_scope != (scope_type, scope_id):
                raise HTTPException(status_code=404, detail="任务元数据范围已变化，请刷新")

    if scope_type == "project" and scope_id.isdigit():
        query = db.query(Project).filter(Project.id == int(scope_id))
        if workspace_id is not None:
            query = query.filter(Project.workspace_id == workspace_id)
        scope_row = query.with_for_update().populate_existing().one_or_none()
        if scope_row is None:
            raise HTTPException(status_code=404, detail="项目元数据范围不存在")
    elif scope_type == "team" and scope_id.isdigit():
        scope_row = db.query(Team).filter_by(id=int(scope_id)).with_for_update().populate_existing().one_or_none()
        if scope_row is None:
            raise HTTPException(status_code=404, detail="团队元数据范围不存在")
    elif scope_type != "user":
        raise HTTPException(status_code=404, detail="任务元数据范围不存在")

    if not scope_manageable(db, user, scope_type, scope_id):
        raise HTTPException(status_code=403, detail="只有范围拥有者可以管理元数据目录")

    # A label delete may have raced with a task move. Only keep locked rows that
    # still belong to this catalog scope when revisions are advanced.
    if related_task_ids:
        locked_items = {
            item_id: item for item_id, item in locked_items.items()
            if task_scope(db, item) == (scope_type, scope_id)
        }
    return locked_items


def _finalize_task_creation(db: Session, user: dict, request: Request, *,
                            project_id: int | None, team_id: str | None,
                            parent_id: int | None, assignee_kind: str | None,
                            assignee_id: str | None) -> None:
    """Hold current caller and creation-resource grants through task insertion."""
    _revalidate_task_query_scopes(db, user, request=request)
    if parent_id is not None:
        parent = _visible_current(db, user, parent_id)
        if parent.project_id != project_id or parent.team_id != team_id:
            raise HTTPException(status_code=400, detail="父任务归属已变化，请刷新后重试")
    if project_id is not None:
        project = (db.query(Project).filter(
            Project.id == project_id,
            Project.workspace_id == user.get("workspace_id"),
        ).with_for_update().populate_existing().one_or_none())
        member = db.query(ProjectMember.id).filter_by(
            project_id=project_id, user_id=user["id"],
        ).with_for_update().populate_existing().first()
        if project is None or not (
                is_admin(user) or project.owner_id == user["id"] or member is not None):
            raise HTTPException(status_code=404, detail="项目不存在")
    if team_id:
        team = (db.query(Team).filter(
            Team.id == int(team_id),
        ).with_for_update().populate_existing().one_or_none())
        if team is None or team.status != "active" or (
                team.owner_user_id != user["id"] and not is_admin(user)):
            raise HTTPException(status_code=403, detail="只有活跃团队的拥有者可以创建团队任务")
    if assignee_kind == "agent" and assignee_id and assignee_id.isdigit():
        db.query(Agent).filter(
            Agent.id == int(assignee_id),
        ).with_for_update().populate_existing().one_or_none()
    elif assignee_kind == "team" and assignee_id and assignee_id.isdigit():
        db.query(Team).filter(
            Team.id == int(assignee_id),
        ).with_for_update().populate_existing().one_or_none()
        db.query(TeamMember.id).filter(
            TeamMember.team_id == int(assignee_id),
            TeamMember.user_id == user["id"],
            TeamMember.role.in_(("owner", "member")),
        ).with_for_update().populate_existing().first()
    if assignee_kind and assignee_id:
        _validate_assignee(db, user, assignee_kind, assignee_id, team_id)


def _require_task_manager(db: Session, user: dict, item: WorkItem) -> None:
    """团队普通人类成员可以评论，但不能改派或管理状态。"""
    if item.team_id and str(item.team_id).isdigit():
        team = db.query(Team).filter(Team.id == int(item.team_id)).first()
        if team and team.status != "active":
            raise HTTPException(status_code=409, detail="团队不可运行，任务历史仍可查看")
        if is_admin(user):
            return
        if team and team.owner_user_id == user["id"]:
            return
        raise HTTPException(status_code=403, detail="只有团队拥有者可以手动管理任务")
    if item.assignee_kind in ("team", "squad") and str(item.assignee_id or "").isdigit():
        if item.assignee_kind == "team":
            team = db.query(Team).filter(Team.id == int(item.assignee_id)).first()
        else:
            from services.team_service import team_for_legacy_squad_id
            team = team_for_legacy_squad_id(db, int(item.assignee_id))
        if team is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        if team.status != "active":
            raise HTTPException(status_code=409, detail="团队不可运行，任务历史仍可查看")
        if is_admin(user) or team.owner_user_id == user["id"]:
            return
        raise HTTPException(status_code=403, detail="只有团队拥有者可以手动管理任务")
    if is_admin(user):
        return
    if item.project_id:
        project_query = db.query(Project).filter(Project.id == item.project_id)
        if user.get("workspace_id") is not None:
            project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
        project = project_query.first()
        if project and project.owner_id == user["id"]:
            return
    if item.creator_id == user["id"] or (
        item.assignee_kind == "member" and item.assignee_id == user["id"]
    ):
        return
    raise HTTPException(status_code=403, detail="只有创建者或负责人可以管理任务")


def _validate_assignee(db: Session, user: dict, kind: str | None, ref: str | None,
                       team_id: str | None = None) -> None:
    if not kind or not ref:
        return
    if kind == "member":
        from auth import load_users
        valid = any(u.get("id") == ref and u.get("active", True) for u in load_users().get("users", []))
    elif kind == "agent":
        try:
            query = db.query(Agent).filter(Agent.id == int(ref))
        except ValueError:
            query = db.query(Agent).filter(Agent.id == -1)
        agent = query.first()
        valid = agent is not None and (is_admin(user) or agent.owner_id == user["id"] or agent.visibility == "public")
        if team_id and str(team_id).isdigit():
            valid = valid and db.query(TeamAgentMember).filter_by(
                team_id=int(team_id), agent_id=agent.id if agent else -1).first() is not None
    elif kind == "squad":
        from services import team_service as ts
        try:
            squad = ts._squad(db, ref)
        except ts.NotFound:
            raise HTTPException(status_code=404, detail="小队不存在")
        # Resolve and authorize only against the canonical Team record.
        if not is_admin(user) and squad.owner_user_id != user["id"] and ts.member_role(db, squad, user["id"]) is None:
            raise HTTPException(status_code=404, detail="小队不存在")
        if squad.status != "active":
            raise HTTPException(status_code=400, detail="小队已归档：请先恢复再指派")
        valid = True
    elif kind == "team":
        try:
            query = db.query(Team).filter(Team.id == int(ref), Team.status == "active", Team.leader_agent_id.isnot(None))
        except ValueError:
            query = db.query(Team).filter(Team.id == -1)
        team = query.first()
        if team and not is_admin(user):
            valid = team.owner_user_id == user["id"] or db.query(TeamMember).filter(
                TeamMember.team_id == team.id, TeamMember.user_id == user["id"], TeamMember.role.in_(("owner", "member"))
            ).first() is not None
        else:
            valid = team is not None
    else:
        raise HTTPException(status_code=400, detail="负责人类型无效")
    if not valid:
        raise HTTPException(status_code=400, detail="所选负责人不存在或当前用户无权指派")


def _resolve_comment_agent_triggers(db: Session, user: dict, item: WorkItem,
                                   agent_mentions: list, parent_comment: WorkItemComment | None,
                                   body: str = "",
                                   blocked: list[dict] | None = None,
                                   ) -> list[tuple[Agent, str]]:
    """Resolve the exact Agent targets the comment write will queue."""
    if len(agent_mentions) > 5:
        raise HTTPException(status_code=400, detail="一次最多 @ 5 个 Agent")
    agents: dict[int, tuple[Agent, str]] = {}
    if agent_mentions:
        if not item.team_id or not str(item.team_id).isdigit():
            raise HTTPException(status_code=400, detail="团队外任务暂不支持 @团队 Agent")
        team = db.query(Team).filter(Team.id == int(item.team_id), Team.status == "active").first()
        if team is None:
            raise HTTPException(status_code=409, detail="团队不可运行")
        from services.team_service import can_invoke
        if any(isinstance(raw_id, bool) or not isinstance(raw_id, (str, int))
               for raw_id in agent_mentions):
            raise HTTPException(status_code=400, detail="Agent 编号无效")
        for raw_id in set(agent_mentions):
            try:
                agent_id = int(raw_id)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="Agent 编号无效")
            agent = db.query(Agent).filter(Agent.id == agent_id).first()
            joined = db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent_id).first()
            if not agent or not joined or not can_invoke(db, user, agent):
                if blocked is not None:
                    blocked.append({"agent_id": agent_id, "status": "blocked",
                                    "reason": "not_invocable_or_not_in_team"})
                    continue
                raise HTTPException(status_code=403, detail="所选 Agent 不在团队或不可调用")
            agents[agent.id] = (agent, "mention")
        return list(agents.values())

    # Match structured @all marker. It is a routing directive, not a
    # broadcast: explicit Agent IDs above still win, while implicit reply and
    # thread continuation are suppressed.
    if re.search(r"\[[^\]]+\]\(mention://all/all\)", body):
        return []
    # treats a direct member mention as an explicit human handoff, so
    # it suppresses the implicit issue-assignee wake just like @all does.
    if re.search(r"\[[^\]]+\]\(mention://member/[^)]+\)", body):
        return []

    # A reply to the durable owner-notification is a continuation of the
    # specific Agent wait that produced it. Resolve the Agent from the linked
    # wait comment, not from the task assignee, so human replies do not wake a
    # different Agent or become a general-purpose side-effect approval.
    if (parent_comment and parent_comment.author_kind == "system"
            and not parent_comment.deleted_at):
        owner_asked = re.search(r"<!-- owner-asked:(\d+) -->", parent_comment.body or "")
        if owner_asked:
            parked_id = int(owner_asked.group(1))
            parked = db.query(WorkItemComment).filter(
                WorkItemComment.id == parked_id,
                WorkItemComment.work_item_id == item.id,
                WorkItemComment.author_kind == "agent",
                WorkItemComment.deleted_at.is_(None),
            ).first()
            if parked and parked.body.lstrip().startswith(collab_service.HUMAN_WAIT_MARKERS):
                latest_agent = db.query(WorkItemComment).filter(
                    WorkItemComment.work_item_id == item.id,
                    WorkItemComment.author_kind == "agent",
                    WorkItemComment.deleted_at.is_(None),
                    or_(
                        func.ltrim(WorkItemComment.body).like("⏳%"),
                        func.ltrim(WorkItemComment.body).like("⛔%"),
                    ),
                ).order_by(WorkItemComment.created_at.desc(), WorkItemComment.id.desc()).first()
                prior_member_reply = db.query(WorkItemComment.id).filter(
                    WorkItemComment.work_item_id == item.id,
                    WorkItemComment.author_kind == "member",
                    WorkItemComment.deleted_at.is_(None),
                    or_(
                        WorkItemComment.created_at > parked.created_at,
                        (WorkItemComment.created_at == parked.created_at)
                        & (WorkItemComment.id > parked.id),
                    ),
                ).first()
                try:
                    agent_id = int(parked.author_id)
                except (TypeError, ValueError):
                    agent_id = 0
                agent = db.query(Agent).filter(Agent.id == agent_id).first()
                from services.team_service import can_invoke
                if (latest_agent and latest_agent.id == parked.id and not prior_member_reply
                        and agent and can_invoke(db, user, agent)):
                    if item.team_id and str(item.team_id).isdigit():
                        team = db.query(Team).filter(
                            Team.id == int(item.team_id), Team.status == "active",
                        ).first()
                        joined = db.query(TeamAgentMember).filter_by(
                            team_id=int(item.team_id), agent_id=agent.id,
                        ).first()
                        if team and joined:
                            agents[agent.id] = (agent, "reply_to_agent")
                    else:
                        agents[agent.id] = (agent, "reply_to_agent")
                    return list(agents.values())
            # A system notification is never treated as an implicit assignee
            # trigger unless its current, unanswered wait can be resolved.
            return []

    if (parent_comment and parent_comment.author_kind == "agent"
            and not parent_comment.deleted_at):
        try:
            agent_id = int(parent_comment.author_id)
        except (TypeError, ValueError):
            agent_id = 0
        agent = db.query(Agent).filter(Agent.id == agent_id).first()
        from services.team_service import can_invoke
        if agent and can_invoke(db, user, agent):
            if item.team_id and str(item.team_id).isdigit():
                team = db.query(Team).filter(
                    Team.id == int(item.team_id), Team.status == "active",
                ).first()
                joined = db.query(TeamAgentMember).filter_by(
                    team_id=int(item.team_id), agent_id=agent.id,
                ).first()
                if team and joined:
                    agents[agent.id] = (agent, "reply_to_agent")
            else:
                agents[agent.id] = (agent, "reply_to_agent")
    elif parent_comment and parent_comment.author_kind == "member":
        thread_root = parent_comment
        seen_comment_ids = {thread_root.id}
        for _ in range(256):
            if not thread_root.parent_id:
                break
            ancestor = db.query(WorkItemComment).filter_by(
                id=thread_root.parent_id, work_item_id=item.id,
            ).first()
            if ancestor is None or ancestor.id in seen_comment_ids:
                thread_root = None
                break
            seen_comment_ids.add(ancestor.id)
            thread_root = ancestor
        else:
            thread_root = None
        if thread_root and thread_root.author_kind == "member" and not thread_root.deleted_at:
            membership_required = bool(item.team_id and str(item.team_id).isdigit())
            team = db.query(Team).filter(
                Team.id == int(item.team_id), Team.status == "active",
            ).first() if membership_required else None
            if thread_root.agent_mentions_json is not None:
                try:
                    root_agent_ids = json.loads(thread_root.agent_mentions_json)
                except (TypeError, ValueError):
                    root_agent_ids = []
                for raw_agent_id in root_agent_ids if isinstance(root_agent_ids, list) else []:
                    try:
                        root_agent_id = int(raw_agent_id)
                    except (TypeError, ValueError):
                        continue
                    agent = db.query(Agent).filter(Agent.id == root_agent_id).first()
                    from services.team_service import can_invoke
                    if not agent or not can_invoke(db, user, agent):
                        continue
                    if membership_required:
                        joined = team and db.query(TeamAgentMember).filter_by(
                            team_id=team.id, agent_id=agent.id,
                        ).first()
                        if not joined:
                            continue
                    agents[agent.id] = (agent, "thread_owner")
                return list(agents.values())
            root_runs = db.query(WorkItemRun).filter(
                WorkItemRun.work_item_id == item.id,
                WorkItemRun.run_id.like(f"mention-{thread_root.id}-%"),
                WorkItemRun.agent_id.is_not(None),
            ).order_by(WorkItemRun.id.asc()).all()
            from services.team_service import can_invoke
            for root_run in root_runs:
                agent = db.query(Agent).filter(Agent.id == root_run.agent_id).first()
                if not agent or not can_invoke(db, user, agent):
                    continue
                if membership_required:
                    joined = team and db.query(TeamAgentMember).filter_by(
                        team_id=team.id, agent_id=agent.id,
                    ).first()
                    if not joined:
                        continue
                agents[agent.id] = (agent, "thread_owner")
    # final implicit route: a new top-level human comment on an
    # accepted task wakes its assigned Agent (or the assigned team's leader).
    # Replies remain owned by their thread and never escalate to the assignee.
    # permits a follow-up comment to wake the assigned Agent in every
    # task status, including after completion. The durable comment run keeps
    # its own execution allowance; ordinary dispatch still respects task status.
    if parent_comment is None and item.triage_state == "triaged":
        agent_id = None
        if item.assignee_kind == "agent":
            try:
                agent_id = int(item.assignee_id or "")
            except (TypeError, ValueError):
                agent_id = None
        elif item.assignee_kind in ("team", "squad"):
            try:
                assignee_ref = int(item.assignee_id or "")
                if item.assignee_kind == "team":
                    assigned_group = db.query(Team).filter(
                        Team.id == assignee_ref, Team.status == "active",
                    ).first()
                else:
                    assigned_group = db.query(Team).filter(
                        Team.legacy_squad_id == assignee_ref, Team.status == "active",
                    ).first()
            except (TypeError, ValueError):
                assigned_group = None
            agent_id = (assigned_group.leader_agent_id
                        if assigned_group and assigned_group.leader_agent_id else None)
        if agent_id:
            agent = db.query(Agent).filter(Agent.id == agent_id).first()
            from services.team_service import can_invoke
            if agent and can_invoke(db, user, agent):
                agents[agent.id] = (agent, "assignee_fallback")
    return list(agents.values())


def _task_search_query(query: str) -> tuple[str, list[str], str, list[str]]:
    """Return escaped phrase and word patterns shared by search and ranking."""
    phrase = query.strip()
    terms = [term for term in phrase.split() if term]

    def escaped(value: str) -> str:
        return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    return phrase, terms, f"%{escaped(phrase)}%", [f"%{escaped(term)}%" for term in terms]


def _task_search_snippet(content: str, phrase: str, terms: list[str]) -> str:
    """Return a bounded Unicode-safe excerpt around the query or earliest term."""
    lowered = content.lower()
    index = lowered.find(phrase.lower())
    match_len = len(phrase)
    if index < 0:
        matches = [(lowered.find(term.lower()), len(term)) for term in terms]
        matches = [(position, length) for position, length in matches if position >= 0]
        if matches:
            index, match_len = min(matches)
    if index < 0:
        return content[:120] + ("..." if len(content) > 120 else "")
    start = max(0, index - 40)
    end = min(len(content), index + match_len + 80)
    excerpt = content[start:end]
    return ("..." if start else "") + excerpt + ("..." if end < len(content) else "")


def _task_search_rank(q_text: str):
    """relevance rank; comment eligibility is separate from snippets."""
    from sqlalchemy import and_, case, exists, or_

    phrase, terms, phrase_pattern, term_patterns = _task_search_query(q_text)
    title_phrase = WorkItem.title.ilike(phrase_pattern, escape="\\")
    description_phrase = WorkItem.description.ilike(phrase_pattern, escape="\\")
    exact_title_pattern = phrase_pattern[1:-1]
    title_prefix = WorkItem.title.ilike(f"{phrase_pattern[1:-1]}%", escape="\\")
    title_terms = and_(*(WorkItem.title.ilike(pattern, escape="\\") for pattern in term_patterns))
    description_terms = and_(*(WorkItem.description.ilike(pattern, escape="\\") for pattern in term_patterns))
    comment_phrase = exists().where(
        WorkItemComment.work_item_id == WorkItem.id,
        WorkItemComment.deleted_at.is_(None),
        WorkItemComment.body.ilike(phrase_pattern, escape="\\"),
    )
    comment_terms = exists().where(
        WorkItemComment.work_item_id == WorkItem.id,
        WorkItemComment.deleted_at.is_(None),
        and_(*(WorkItemComment.body.ilike(pattern, escape="\\") for pattern in term_patterns)),
    )
    rank_cases = [
        (WorkItem.title.ilike(exact_title_pattern, escape="\\"), 0),
        (title_prefix, 1),
        (title_phrase, 2),
    ]
    if len(terms) > 1:
        rank_cases.append((title_terms, 3))
    rank_cases.append((description_phrase, 4))
    if len(terms) > 1:
        rank_cases.append((description_terms, 5))
    rank_cases.append((comment_phrase, 6))
    if len(terms) > 1:
        rank_cases.append((comment_terms, 7))
    relevance = case(*rank_cases, else_=8)
    cancelled_rank = case(
        ((WorkItem.status == "cancelled") & ~WorkItem.title.ilike(exact_title_pattern, escape="\\"), 1),
        else_=0,
    )
    status_rank = case(
        (WorkItem.status == "in_progress", 0),
        (WorkItem.status == "in_review", 1),
        (WorkItem.status == "todo", 2),
        (WorkItem.status == "blocked", 3),
        (WorkItem.status == "backlog", 4),
        (WorkItem.status == "done", 5),
        (WorkItem.status == "cancelled", 6),
        else_=7,
    )
    return cancelled_rank, relevance, status_rank


def _task_search_metadata(db: Session, items: list[WorkItem], tasks: list[dict], q_text: str) -> None:
    """Attach ranked-search provenance and bounded excerpts for one visible page."""
    if not items:
        return
    from sqlalchemy import and_, func, or_

    phrase, terms, phrase_pattern, term_patterns = _task_search_query(q_text)
    phrase_lower = phrase.lower()
    comment_matches = [WorkItemComment.body.ilike(phrase_pattern, escape="\\")]
    if len(terms) > 1:
        comment_matches.append(and_(
            *(WorkItemComment.body.ilike(pattern, escape="\\") for pattern in term_patterns)
        ))
    ranked_comments = db.query(
        WorkItemComment.work_item_id.label("work_item_id"),
        WorkItemComment.body.label("body"),
        func.row_number().over(
            partition_by=WorkItemComment.work_item_id,
            order_by=(WorkItemComment.created_at.desc(), WorkItemComment.id.desc()),
        ).label("match_order"),
    ).filter(
        WorkItemComment.work_item_id.in_([item.id for item in items]),
        WorkItemComment.deleted_at.is_(None),
        or_(*comment_matches),
    ).subquery()
    snippets = {
        item_id: body for item_id, body in db.query(
            ranked_comments.c.work_item_id, ranked_comments.c.body,
        ).filter(ranked_comments.c.match_order == 1).all()
    }

    def contains_all(value: str | None) -> bool:
        lowered = (value or "").lower()
        return all(term.lower() in lowered for term in terms)

    def matches(value: str | None) -> bool:
        lowered = (value or "").lower()
        return phrase_lower in lowered or (len(terms) > 1 and contains_all(value))

    for item, result in zip(items, tasks):
        title_match = matches(item.title)
        description_match = matches(item.description)
        if title_match:
            source, source_text = "title", item.title or ""
        elif description_match:
            source, source_text = "description", item.description or ""
        elif phrase_lower in (item.creator_id or "").lower():
            source, source_text = "creator", item.creator_id or ""
        elif phrase_lower in (item.assignee_id or "").lower():
            source, source_text = "assignee", item.assignee_id or ""
        else:
            source, source_text = "comment", snippets.get(item.id, "")
        result["match_source"] = source
        result["matched_snippet"] = _task_search_snippet(source_text, phrase, terms) if source_text else None
        result["matched_description_snippet"] = (
            _task_search_snippet(item.description or "", phrase, terms) if description_match else None
        )
        result["matched_comment_snippet"] = (
            _task_search_snippet(snippets[item.id], phrase, terms) if item.id in snippets else None
        )


def _filtered_task_query(
    db: Session, user: dict, *, status: str | None, triage_state: str | None,
    assignee_kind: str | None, assignee_id: str | None, creator_id: str | None = None,
    q_text: str | None,
    priority: str | None, priority_level: str | None, due: str | None,
    scheduled: bool,
    properties: str | None, mine: bool,
    project_id: int | None, label_id: int | None, include_archived: bool,
    statuses: list[str] | None = None, priorities: list[str] | None = None,
    assignees: list[str] | None = None, creators: list[str] | None = None,
    projects: list[str] | None = None, labels: list[int] | None = None,
    include_no_assignee: bool = False, include_no_project: bool = False,
    date_field: str | None = None, date_start: str | None = None, date_end: str | None = None,
    running_only: bool = False,
    omit_facet: str | None = None,
    property_filter_validation: tuple[
        dict[int, list[object]], dict[int, TaskPropertyDefinition],
    ] | None = None,
):
    from sqlalchemy import and_, exists, not_, or_, select

    q = db.query(WorkItem).filter(WorkItem.workspace_id == user.get("workspace_id"))
    selected_project_ids = set([] if project_id is None else [project_id])
    include_null_project = include_no_project
    for raw_project_id in projects or []:
        if raw_project_id == "__none__":
            include_null_project = True
            continue
        if not re.fullmatch(r"[1-9][0-9]{0,15}", str(raw_project_id)):
            raise HTTPException(status_code=400, detail="项目筛选值无效")
        selected_project_ids.add(int(raw_project_id))
    selected_project_ids = set(selected_project_ids)
    if len(selected_project_ids) + len(projects or []) > 100:
        raise HTTPException(status_code=400, detail="项目筛选选项过多")
    if selected_project_ids and omit_facet != "project":
        from services.project_access import can_use_project
        for selected_project_id in selected_project_ids:
            project_query = db.query(Project).filter(Project.id == selected_project_id)
            if user.get("workspace_id") is not None:
                project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
            project = project_query.first()
            if not project or not can_use_project(db, project, user):
                raise HTTPException(status_code=404, detail="项目不存在")
        project_alternatives = [WorkItem.project_id.in_(selected_project_ids)]
        if include_null_project:
            project_alternatives.append(WorkItem.project_id.is_(None))
        q = q.filter(or_(*project_alternatives))
    elif include_null_project and omit_facet != "project":
        q = q.filter(WorkItem.project_id.is_(None))

    selected_label_ids = set(labels or [])
    if label_id is not None:
        selected_label_ids.add(label_id)
    if len(selected_label_ids) > 100:
        raise HTTPException(status_code=400, detail="标签筛选选项过多")
    if selected_label_ids and omit_facet != "label":
        for selected_label_id in selected_label_ids:
            label = db.query(TaskLabel).filter_by(id=selected_label_id).first()
            if label is None or not scope_visible(db, user, label.scope_type, label.scope_id):
                raise HTTPException(status_code=404, detail="标签不存在")
        q = q.filter(WorkItem.id.in_(db.query(WorkItemLabelLink.work_item_id).filter(
            WorkItemLabelLink.label_id.in_(selected_label_ids),
        )))
    if not include_archived:
        q = q.filter(WorkItem.archived_at.is_(None))
    if assignee_kind and omit_facet != "assignee":
        if assignee_kind not in ASSIGNEE_KINDS:
            raise HTTPException(status_code=400, detail="负责人类型无效")
        q = q.filter(WorkItem.assignee_kind == assignee_kind)
    if assignee_id and omit_facet != "assignee":
        q = q.filter(WorkItem.assignee_id == assignee_id)
    selected_assignees: list[tuple[str, str]] = []
    for token in assignees or []:
        if len(token) > 140 or ":" not in token:
            raise HTTPException(status_code=400, detail="负责人筛选值无效")
        kind, actor_id = token.split(":", 1)
        if kind not in ASSIGNEE_KINDS or not actor_id or len(actor_id) > 128:
            raise HTTPException(status_code=400, detail="负责人筛选值无效")
        selected_assignees.append((kind, actor_id))
    if len(selected_assignees) > 100:
        raise HTTPException(status_code=400, detail="负责人筛选选项过多")
    if (selected_assignees or include_no_assignee) and omit_facet != "assignee":
        assignee_alternatives = [and_(WorkItem.assignee_kind == kind, WorkItem.assignee_id == actor_id)
                                 for kind, actor_id in selected_assignees]
        if include_no_assignee:
            assignee_alternatives.append(and_(WorkItem.assignee_kind.is_(None), WorkItem.assignee_id.is_(None)))
        q = q.filter(or_(*assignee_alternatives))
    creator_values = list(dict.fromkeys(([creator_id] if creator_id else []) + list(creators or [])))
    if any(not value or len(value) > 64 for value in creator_values):
        raise HTTPException(status_code=400, detail="创建者无效")
    if len(creator_values) > 100:
        raise HTTPException(status_code=400, detail="创建者筛选选项过多")
    if creator_values and omit_facet != "creator":
        q = q.filter(WorkItem.creator_id.in_(creator_values))
    if status and omit_facet != "status":
        _validate_task_status(db, user, status)
        q = q.filter(WorkItem.status == status)
    status_values = list(dict.fromkeys(statuses or []))
    if len(status_values) > 100:
        raise HTTPException(status_code=400, detail="状态筛选选项过多")
    if status_values and omit_facet != "status":
        for selected_status in status_values:
            _validate_task_status(db, user, selected_status)
        q = q.filter(WorkItem.status.in_(status_values))
    if triage_state:
        if triage_state not in TRIAGE_STATES:
            raise HTTPException(status_code=400, detail="受理状态无效")
        q = q.filter(WorkItem.triage_state == triage_state)
    if q_text and q_text.strip():
        _, terms, phrase_pattern, term_patterns = _task_search_query(q_text)
        phrase_matches = [
            WorkItem.title.ilike(phrase_pattern, escape="\\"),
            WorkItem.description.ilike(phrase_pattern, escape="\\"),
            WorkItem.creator_id.ilike(phrase_pattern, escape="\\"),
            WorkItem.assignee_id.ilike(phrase_pattern, escape="\\"),
            exists().where(
                WorkItemComment.work_item_id == WorkItem.id,
                WorkItemComment.deleted_at.is_(None),
                WorkItemComment.body.ilike(phrase_pattern, escape="\\"),
            ),
        ]
        term_matches = []
        for pattern in term_patterns:
            term_matches.append(or_(
                WorkItem.title.ilike(pattern, escape="\\"),
                WorkItem.description.ilike(pattern, escape="\\"),
                WorkItem.creator_id.ilike(pattern, escape="\\"),
                WorkItem.assignee_id.ilike(pattern, escape="\\"),
                exists().where(
                    WorkItemComment.work_item_id == WorkItem.id,
                    WorkItemComment.deleted_at.is_(None),
                    WorkItemComment.body.ilike(pattern, escape="\\"),
                ),
            ))
        q = q.filter(or_(*phrase_matches, *([and_(*term_matches)] if len(terms) > 1 else [])))
    if priority and omit_facet != "priority":
        if priority == "high":
            q = q.filter(WorkItem.priority >= 70)
        elif priority == "normal":
            q = q.filter(WorkItem.priority >= 30, WorkItem.priority < 70)
        elif priority == "low":
            q = q.filter(WorkItem.priority < 30)
        else:
            raise HTTPException(status_code=400, detail="优先级筛选值无效")
    if priority_level and omit_facet != "priority_level":
        if priority_level not in PRIORITY_LEVELS:
            raise HTTPException(status_code=400, detail="priority_level 筛选值无效")
        q = q.filter(WorkItem.priority_level == priority_level)
    priority_values = list(dict.fromkeys(priorities or []))
    if len(priority_values) > 100:
        raise HTTPException(status_code=400, detail="优先级筛选选项过多")
    if priority_values and omit_facet not in {"priority", "priority_level"}:
        if any(level not in PRIORITY_LEVELS for level in priority_values):
            raise HTTPException(status_code=400, detail="优先级筛选值无效")
        q = q.filter(WorkItem.priority_level.in_(priority_values))
    if due:
        today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        if due == "none":
            q = q.filter(WorkItem.due_date.is_(None))
        elif due == "overdue":
            q = q.filter(WorkItem.due_date.is_not(None), WorkItem.due_date < today)
        elif due == "upcoming":
            q = q.filter(WorkItem.due_date.is_not(None), WorkItem.due_date >= today)
        else:
            raise HTTPException(status_code=400, detail="截止日期筛选值无效")
    if scheduled:
        q = q.filter(or_(WorkItem.start_date.is_not(None), WorkItem.due_date.is_not(None)))
    date_values_present = any(value is not None for value in (date_field, date_start, date_end))
    if date_values_present:
        if date_field not in {"created_at", "updated_at"} or date_start is None or date_end is None:
            raise HTTPException(status_code=400, detail="日期筛选需要指定 created_at/updated_at 和完整起止时间")
        start = _validated_task_datetime(date_start, "date_start")
        end = _validated_task_datetime(date_end, "date_end")
        if start >= end:
            raise HTTPException(status_code=400, detail="date_start 必须早于 date_end")
        timestamp_column = WorkItem.created_at if date_field == "created_at" else WorkItem.updated_at
        q = q.filter(timestamp_column >= start, timestamp_column < end)
    if running_only:
        q = q.filter(exists().where(
            WorkItemRun.work_item_id == WorkItem.id,
            WorkItemRun.agent_id.is_not(None),
            WorkItemRun.status == "running",
        ))
    if mine:
        q = q.filter(or_(
            WorkItem.creator_id == user["id"],
            and_(WorkItem.assignee_kind == "member", WorkItem.assignee_id == user["id"]),
        ))
    elif not is_admin(user) and (
        (project_id is None and not selected_project_ids)
        or include_null_project or omit_facet == "project"
    ):
        user_id = user["id"]
        personal_access = or_(
            WorkItem.creator_id == user_id,
            and_(WorkItem.assignee_kind == "member", WorkItem.assignee_id == user_id),
        )
        visible_project_ids = select(Project.id).outerjoin(
            ProjectMember,
            and_(ProjectMember.project_id == Project.id, ProjectMember.user_id == user_id),
        ).where(or_(Project.owner_id == user_id, ProjectMember.id.is_not(None)))
        project_access = WorkItem.project_id.in_(visible_project_ids)
        visible_teams = select(
            Team.id.label("id"), Team.legacy_squad_id.label("legacy_squad_id"),
        ).outerjoin(
            TeamMember,
            and_(TeamMember.team_id == Team.id, TeamMember.user_id == user_id),
        ).where(or_(Team.owner_user_id == user_id, TeamMember.id.is_not(None))).subquery()
        team_reference = or_(
            WorkItem.team_id.in_(select(visible_teams.c.id)),
            and_(WorkItem.assignee_kind == "team", WorkItem.assignee_id.in_(select(visible_teams.c.id))),
            and_(WorkItem.assignee_kind == "squad",
                 WorkItem.assignee_id.in_(select(visible_teams.c.legacy_squad_id).where(
                     visible_teams.c.legacy_squad_id.is_not(None),
                 ))),
        )
        projectless_team_access = and_(WorkItem.project_id.is_(None), team_reference)
        # Keep collection visibility consistent with _visible(): creator and
        # explicit member assignee retain access; Project owner/member may see
        # project tasks; Team membership only grants projectless Team context.
        q = q.filter(or_(personal_access, project_access, projectless_team_access))

    if property_filter_validation is None:
        property_filters, property_definitions = _validated_task_property_filters_with_definitions(
            db, user, properties,
        )
    else:
        property_filters, property_definitions = property_filter_validation
    for property_id, alternatives in property_filters.items():
        if not alternatives or omit_facet == f"property:{property_id}":
            continue
        definition = property_definitions[property_id]
        in_scope = task_scope_predicate(definition.scope_type, definition.scope_id)
        matches = []
        for alternative in alternatives:
            if alternative == "__none__":
                has_value = exists(select(1).select_from(WorkItemPropertyValue).where(
                    WorkItemPropertyValue.work_item_id == WorkItem.id,
                    WorkItemPropertyValue.property_id == definition.id,
                ).correlate(WorkItem))
                matches.append(and_(in_scope, not_(has_value)))
                continue
            has_value = exists(select(1).select_from(WorkItemPropertyValue).where(
                WorkItemPropertyValue.work_item_id == WorkItem.id,
                WorkItemPropertyValue.property_id == definition.id,
                property_value_filter_predicate(definition, alternative),
            ).correlate(WorkItem))
            matches.append(and_(in_scope, has_value))
        q = q.filter(or_(*matches))
    return q


def _apply_task_group_filter(db: Session, user: dict, query, group_by: str | None,
                             group_key: str | None):
    from sqlalchemy import and_, exists, not_, or_, select

    if group_key is None:
        return query
    if not group_by:
        raise HTTPException(status_code=400, detail="group_key requires group_by")
    if group_by == "status":
        if group_key not in _task_status_keys(db, user):
            raise HTTPException(status_code=400, detail="任务分组无效")
        return query.filter(WorkItem.status == group_key)
    if group_by == "priority":
        if group_key == "high":
            return query.filter(WorkItem.priority >= 70)
        if group_key == "normal":
            return query.filter(WorkItem.priority >= 30, WorkItem.priority < 70)
        if group_key == "low":
            return query.filter(WorkItem.priority < 30)
        raise HTTPException(status_code=400, detail="优先级分组无效")
    if group_by == "priority_level":
        if group_key not in PRIORITY_LEVELS:
            raise HTTPException(status_code=400, detail="priority_level 分组无效")
        return query.filter(WorkItem.priority_level == group_key)
    if group_by == "project":
        if group_key == "__none__":
            return query.filter(WorkItem.project_id.is_(None))
        if not re.fullmatch(r"[1-9][0-9]{0,15}", group_key):
            raise HTTPException(status_code=400, detail="项目分组无效")
        project_query = db.query(Project).filter(Project.id == int(group_key))
        if user.get("workspace_id") is not None:
            project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
        project = project_query.first()
        from services.project_access import can_use_project
        if not project or not can_use_project(db, project, user):
            raise HTTPException(status_code=404, detail="项目不存在")
        return query.filter(WorkItem.project_id == int(group_key))
    if group_by == "assignee":
        if group_key == "__none__":
            return query.filter(WorkItem.assignee_kind.is_(None), WorkItem.assignee_id.is_(None))
        kind, separator, actor_id = group_key.partition(":")
        if not separator or kind not in ASSIGNEE_KINDS or not actor_id or len(actor_id) > 64:
            raise HTTPException(status_code=400, detail="负责人分组无效")
        return query.filter(WorkItem.assignee_kind == kind, WorkItem.assignee_id == actor_id)
    if group_by == "parent":
        if group_key == "__none__":
            return query.filter(WorkItem.parent_id.is_(None))
        if not re.fullmatch(r"[1-9][0-9]{0,15}", group_key):
            raise HTTPException(status_code=400, detail="父任务分组无效")
        return query.filter(WorkItem.parent_id == int(group_key))
    if group_by == "label":
        scopes = available_scopes(db, user)
        visible_label_scope = or_(*(and_(TaskLabel.scope_type == kind, TaskLabel.scope_id == ref)
                                    for kind, ref in scopes)) if scopes else False
        visible_label = exists(select(1).select_from(WorkItemLabelLink).join(
            TaskLabel, TaskLabel.id == WorkItemLabelLink.label_id,
        ).where(
            WorkItemLabelLink.work_item_id == WorkItem.id,
            visible_label_scope,
        )).correlate(WorkItem)
        if group_key == "__none__":
            return query.filter(not_(visible_label))
        if not re.fullmatch(r"[1-9][0-9]{0,15}", group_key):
            raise HTTPException(status_code=400, detail="标签分组无效")
        label = db.query(TaskLabel).filter(TaskLabel.id == int(group_key)).first()
        if label is None or not scope_visible(db, user, label.scope_type, label.scope_id):
            raise HTTPException(status_code=404, detail="标签不存在")
        return query.filter(WorkItem.id.in_(select(WorkItemLabelLink.work_item_id).where(
            WorkItemLabelLink.label_id == label.id,
        )))
    match = re.fullmatch(r"property:([1-9][0-9]{0,15})", group_by)
    if match:
        definition = _visible_task_property(db, user, int(match.group(1)))
        if definition.type != "select":
            raise HTTPException(status_code=400, detail="只有单选属性可用于看板分组")
        option_id = group_key
        if option_id == "__none__":
            from sqlalchemy import exists, not_
            has_value = exists().where(
                WorkItemPropertyValue.work_item_id == WorkItem.id,
                WorkItemPropertyValue.property_id == definition.id,
            )
            return query.filter(task_scope_predicate(definition.scope_type, definition.scope_id), not_(has_value))
        options = definition.to_dict().get("config", {}).get("options", [])
        if option_id not in {option.get("id") for option in options}:
            raise HTTPException(status_code=400, detail="属性分组值无效")
        return query.filter(
            task_scope_predicate(definition.scope_type, definition.scope_id),
            WorkItem.id.in_(db.query(WorkItemPropertyValue.work_item_id).filter_by(
                property_id=definition.id, value_json=json.dumps(option_id, ensure_ascii=False),
            )),
        )
    raise HTTPException(status_code=400, detail="不支持的任务分组")


@router.get("/facets")
def list_task_facets(
    request: Request,
    status: str | None = Query(default=None), triage_state: str | None = Query(default=None),
    assignee_kind: str | None = Query(default=None), assignee_id: str | None = Query(default=None),
    creator_id: str | None = Query(default=None, max_length=64),
    q_text: str | None = Query(default=None, alias="q", max_length=200),
    priority: str | None = Query(default=None),
    priority_level: str | None = Query(default=None), due: str | None = Query(default=None),
    scheduled: bool = Query(default=False),
    properties: str | None = Query(default=None), mine: bool = Query(default=False),
    project_id: int | None = Query(default=None), label_id: int | None = Query(default=None, ge=1),
    statuses: list[str] = Query(default=[]), priorities: list[str] = Query(default=[]),
    assignees: list[str] = Query(default=[]), creators: list[str] = Query(default=[]),
    projects: list[str] = Query(default=[]), labels: list[int] = Query(default=[]),
    include_no_assignee: bool = Query(default=False), include_no_project: bool = Query(default=False),
    date_field: str | None = Query(default=None), date_start: str | None = Query(default=None),
    date_end: str | None = Query(default=None), running_only: bool = Query(default=False),
    include_archived: bool = Query(default=False), db: Session = Depends(get_db),
):
    """Return disjunctive facet counts while reusing task visibility and typed filters."""
    from collections import defaultdict
    from sqlalchemy import and_, case, func, or_, select

    user = _user(request)
    access_scope_snapshot = None if is_admin(user) else set(available_scopes(db, user))
    filters = {
        "status": status, "triage_state": triage_state, "assignee_kind": assignee_kind,
        "assignee_id": assignee_id, "creator_id": creator_id, "q_text": q_text,
        "priority": priority, "priority_level": priority_level,
        "due": due, "scheduled": scheduled, "properties": properties, "mine": mine,
        "project_id": project_id, "label_id": label_id, "include_archived": include_archived,
        "statuses": statuses, "priorities": priorities, "assignees": assignees,
        "creators": creators, "projects": projects, "labels": labels,
        "include_no_assignee": include_no_assignee, "include_no_project": include_no_project,
        "date_field": date_field, "date_start": date_start, "date_end": date_end,
        "running_only": running_only,
    }
    property_filter_validation = _validated_task_property_filters_with_definitions(
        db, user, properties,
    )

    def query_without(facet: str | None = None):
        return _filtered_task_query(
            db, user, **filters, omit_facet=facet,
            property_filter_validation=property_filter_validation,
        )

    current_total = query_without().order_by(None).count()
    facets: dict[str, object] = {}

    status_rows = query_without("status").with_entities(
        WorkItem.status, func.count(WorkItem.id),
    ).group_by(WorkItem.status).all()
    status_counts = {key: count for key, count in status_rows}
    facets["status"] = [{"value": key, "count": status_counts.get(key, 0)}
                         for key in _task_status_keys(db, user)]

    priority_bucket = case(
        (WorkItem.priority >= 70, "high"),
        (WorkItem.priority >= 30, "normal"),
        else_="low",
    )
    priority_rows = query_without("priority").with_entities(
        priority_bucket, func.count(WorkItem.id),
    ).group_by(priority_bucket).all()
    priority_counts = {key: count for key, count in priority_rows}
    facets["priority"] = [{"value": key, "count": priority_counts.get(key, 0)}
                          for key in ("high", "normal", "low")]

    priority_level_rows = query_without("priority_level").with_entities(
        WorkItem.priority_level, func.count(WorkItem.id),
    ).group_by(WorkItem.priority_level).all()
    priority_level_counts = {key: count for key, count in priority_level_rows}
    facets["priority_level"] = [
        {"value": level, "count": priority_level_counts.get(level, 0)}
        for level in PRIORITY_DISPLAY_ORDER
    ]

    assignee_rows = query_without("assignee").with_entities(
        WorkItem.assignee_kind, WorkItem.assignee_id, func.count(WorkItem.id),
    ).group_by(WorkItem.assignee_kind, WorkItem.assignee_id).all()
    facets["assignee"] = [{
        "value": f"{kind}:{actor_id}" if kind is not None and actor_id is not None else "__none__",
        "kind": kind, "id": actor_id, "count": count,
    } for kind, actor_id, count in assignee_rows]

    creator_rows = query_without("creator").with_entities(
        WorkItem.creator_id, func.count(WorkItem.id),
    ).group_by(WorkItem.creator_id).all()
    facets["creator"] = [{"value": creator, "count": count} for creator, count in creator_rows]

    project_rows = query_without("project").with_entities(
        WorkItem.project_id, func.count(WorkItem.id),
    ).group_by(WorkItem.project_id).all()
    facets["project"] = [{"value": str(project) if project is not None else "__none__",
                          "project_id": project, "count": count}
                         for project, count in project_rows]

    label_query = query_without("label")
    label_ids = label_query.order_by(None).with_entities(WorkItem.id).subquery()
    scopes = available_scopes(db, user)
    visible_label_scope = or_(*(and_(TaskLabel.scope_type == kind, TaskLabel.scope_id == ref)
                                for kind, ref in scopes)) if scopes else False
    label_rows = db.query(TaskLabel.id, TaskLabel.name, TaskLabel.color,
                          func.count(func.distinct(WorkItemLabelLink.work_item_id))).join(
        WorkItemLabelLink, WorkItemLabelLink.label_id == TaskLabel.id,
    ).filter(
        WorkItemLabelLink.work_item_id.in_(select(label_ids.c.id)), visible_label_scope,
    ).group_by(TaskLabel.id, TaskLabel.name, TaskLabel.color).all()
    facets["label"] = [{"value": str(label_id), "id": label_id, "name": name,
                         "color": color, "count": count}
                        for label_id, name, color, count in label_rows]

    property_scope = or_(*(and_(TaskPropertyDefinition.scope_type == kind,
                                TaskPropertyDefinition.scope_id == ref) for kind, ref in scopes)) if scopes else False
    definitions = db.query(TaskPropertyDefinition).filter(
        property_scope, TaskPropertyDefinition.archived_at.is_(None),
    ).order_by(TaskPropertyDefinition.position.asc(), TaskPropertyDefinition.id.asc()).all()
    property_facets = []
    for definition in definitions:
        property_query = query_without(f"property:{definition.id}")
        task_ids = property_query.order_by(None).with_entities(WorkItem.id).subquery()
        in_scope = task_scope_predicate(definition.scope_type, definition.scope_id)
        value_rows = db.query(WorkItemPropertyValue.work_item_id,
                              WorkItemPropertyValue.value_json).filter(
            WorkItemPropertyValue.property_id == definition.id,
            WorkItemPropertyValue.work_item_id.in_(select(task_ids.c.id)),
            WorkItemPropertyValue.work_item_id.in_(db.query(WorkItem.id).filter(in_scope)),
        ).all()
        value_tasks: dict[str, set[int]] = defaultdict(set)
        decoded_values: dict[str, object] = {}
        set_task_ids = set()
        multi_value = definition.type in ("multi_select", "multi_actor")
        for task_id, raw_value in value_rows:
            try:
                decoded = json.loads(raw_value)
            except (TypeError, ValueError):
                continue
            set_task_ids.add(task_id)
            candidates = decoded if multi_value and isinstance(decoded, list) else [decoded]
            for candidate in candidates:
                value_key = json.dumps(candidate, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                value_tasks[value_key].add(task_id)
                decoded_values[value_key] = candidate
        property_total = property_query.filter(in_scope).order_by(None).count()
        options = definition.to_dict().get("config", {}).get("options", [])
        if definition.type == "select":
            values = [{"value": option["id"], "label": option["name"],
                       "count": len(value_tasks.get(json.dumps(option["id"]), set()))}
                      for option in options]
        else:
            values = [{"value": decoded_values[key], "count": len(task_ids_for_value)}
                      for key, task_ids_for_value in sorted(value_tasks.items())]
        values.append({"value": None, "value_state": "unset", "label": "未设置",
                       "count": max(0, property_total - len(set_task_ids))})
        property_facets.append({"property_id": definition.id, "name": definition.name,
                                "type": definition.type, "values": values})
    facets["property"] = property_facets

    # Metadata catalogs and counts were read in several SQL statements. If a
    # membership changed during that work, fail closed rather than returning a
    # mixed-scope facet snapshot.
    if not set(scopes).issubset(current_available_scopes(db, user)):
        raise HTTPException(status_code=404, detail="元数据范围已变化，请刷新")
    _revalidate_task_query_scopes(
        db, user, properties=properties, label_id=label_id, project_id=project_id,
        label_ids=labels, project_ids=[int(value) for value in projects if value != "__none__"],
        access_scope_snapshot=access_scope_snapshot, request=request,
    )

    return {"total": current_total, "facets": facets}


@router.get("/groups")
def list_task_groups(
    request: Request,
    group_by: str = Query(min_length=1, max_length=80),
    status: str | None = Query(default=None), triage_state: str | None = Query(default=None),
    assignee_kind: str | None = Query(default=None), assignee_id: str | None = Query(default=None),
    creator_id: str | None = Query(default=None, max_length=64),
    q_text: str | None = Query(default=None, alias="q", max_length=200),
    priority: str | None = Query(default=None),
    priority_level: str | None = Query(default=None), due: str | None = Query(default=None),
    scheduled: bool = Query(default=False),
    properties: str | None = Query(default=None), mine: bool = Query(default=False),
    project_id: int | None = Query(default=None), label_id: int | None = Query(default=None, ge=1),
    statuses: list[str] = Query(default=[]), priorities: list[str] = Query(default=[]),
    assignees: list[str] = Query(default=[]), creators: list[str] = Query(default=[]),
    projects: list[str] = Query(default=[]), labels: list[int] = Query(default=[]),
    include_no_assignee: bool = Query(default=False), include_no_project: bool = Query(default=False),
    date_field: str | None = Query(default=None), date_start: str | None = Query(default=None),
    date_end: str | None = Query(default=None), running_only: bool = Query(default=False),
    include_archived: bool = Query(default=False), limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0), db: Session = Depends(get_db),
):
    from sqlalchemy import and_, case, exists, func, not_, or_, select

    user = _user(request)
    access_scope_snapshot = None if is_admin(user) else set(available_scopes(db, user))
    q = _filtered_task_query(
        db, user, status=status, triage_state=triage_state, assignee_kind=assignee_kind,
        assignee_id=assignee_id, creator_id=creator_id, q_text=q_text,
        priority=priority, priority_level=priority_level, due=due, scheduled=scheduled, properties=properties,
        mine=mine, project_id=project_id, label_id=label_id, include_archived=include_archived,
        statuses=statuses, priorities=priorities, assignees=assignees, creators=creators,
        projects=projects, labels=labels, include_no_assignee=include_no_assignee,
        include_no_project=include_no_project, date_field=date_field, date_start=date_start,
        date_end=date_end, running_only=running_only,
    )
    total = q.order_by(None).count()
    groups: list[dict] = []
    metadata_scope_snapshot: set[tuple[str, str]] | None = None
    if group_by == "status":
        rows = q.with_entities(WorkItem.status, func.count(WorkItem.id)).group_by(WorkItem.status).all()
        counts = {key: count for key, count in rows}
        groups = [{"key": key, "kind": "status", "status": key, "count": counts.get(key, 0)}
                  for key in _task_status_keys(db, user)]
    elif group_by == "project_status":
        from services.task_status_catalog import terminal_status_keys

        rows = q.with_entities(
            WorkItem.project_id, WorkItem.status, func.count(WorkItem.id),
        ).group_by(WorkItem.project_id, WorkItem.status).all()
        terminal = set(terminal_status_keys(db, int(user.get("workspace_id") or 0)))
        groups = [{
            "key": f"{project_id if project_id is not None else '__none__'}:{status}",
            "kind": "project_status", "project_id": project_id, "status": status,
            "done": status in terminal, "count": count,
        } for project_id, status, count in rows]
        groups.sort(key=lambda row: (row["project_id"] is None, row["project_id"] or 0,
                                     row["status"]))
    elif group_by == "priority":
        priority_bucket = case(
            (WorkItem.priority >= 70, "high"),
            (WorkItem.priority >= 30, "normal"),
            else_="low",
        )
        rows = q.with_entities(priority_bucket, func.count(WorkItem.id)).group_by(priority_bucket).all()
        counts = {key: count for key, count in rows}
        groups = [{"key": key, "kind": "priority", "priority": key,
                   "label": {"high": "高", "normal": "普通", "low": "低"}[key],
                   "count": counts.get(key, 0)} for key in ("high", "normal", "low")]
    elif group_by == "priority_level":
        rows = q.with_entities(WorkItem.priority_level, func.count(WorkItem.id)).group_by(
            WorkItem.priority_level,
        ).all()
        counts = {key: count for key, count in rows}
        priority_labels = {"urgent": "紧急", "high": "高", "medium": "中", "low": "低", "none": "无优先级"}
        groups = [{"key": level, "kind": "priority_level", "priority_level": level,
                   "label": priority_labels[level], "count": counts.get(level, 0)}
                  for level in PRIORITY_DISPLAY_ORDER]
    elif group_by == "project":
        rows = q.with_entities(WorkItem.project_id, func.count(WorkItem.id)).group_by(WorkItem.project_id).all()
        groups = [{"key": str(key) if key is not None else "__none__", "kind": "project",
                   "project_id": key, "count": count} for key, count in rows]
        groups.sort(key=lambda row: (row["project_id"] is not None,
                                     row["project_id"] or 0))
    elif group_by == "assignee":
        rows = q.with_entities(WorkItem.assignee_kind, WorkItem.assignee_id,
                               func.count(WorkItem.id)).group_by(
                                   WorkItem.assignee_kind, WorkItem.assignee_id,
                               ).all()
        groups = [{"key": f"{kind}:{actor_id}" if kind is not None and actor_id is not None else "__none__",
                   "kind": "assignee", "assignee_kind": kind, "assignee_id": actor_id, "count": count}
                  for kind, actor_id, count in rows]
        groups.sort(key=lambda row: (row["assignee_kind"] is not None,
                                     row["assignee_kind"] or "", row["assignee_id"] or ""))
    elif group_by == "parent":
        rows = q.with_entities(WorkItem.parent_id, func.count(WorkItem.id)).group_by(
            WorkItem.parent_id,
        ).all()
        counts = {parent_id: count for parent_id, count in rows}
        groups = [{"key": "__none__", "kind": "parent", "parent_id": None,
                   "label": "无父任务", "count": counts.get(None, 0)}]
        parent_ids = sorted(parent_id for parent_id in counts if parent_id is not None)
        parents = {row.id: row for row in db.query(WorkItem).filter(WorkItem.id.in_(parent_ids)).all()} if parent_ids else {}
        for parent_id in parent_ids:
            parent = parents.get(parent_id)
            label = "不可见父任务"
            if parent is not None:
                try:
                    _visible(db, user, parent_id)
                except HTTPException:
                    pass
                else:
                    label = parent.title
            groups.append({"key": str(parent_id), "kind": "parent", "parent_id": parent_id,
                           "label": label, "count": counts[parent_id]})
    elif group_by == "label":
        scopes = available_scopes(db, user)
        metadata_scope_snapshot = set(scopes)
        visible_label_scope = or_(*(and_(TaskLabel.scope_type == kind, TaskLabel.scope_id == ref)
                                    for kind, ref in scopes)) if scopes else False
        visible_labels = db.query(TaskLabel).filter(visible_label_scope).order_by(
            TaskLabel.scope_type.asc(), TaskLabel.scope_id.asc(), TaskLabel.name.asc(), TaskLabel.id.asc(),
        ).all()
        base_ids = q.order_by(None).with_entities(WorkItem.id).subquery()
        label_rows = db.query(
            TaskLabel.id, TaskLabel.name, TaskLabel.color,
            func.count(func.distinct(WorkItemLabelLink.work_item_id)),
        ).join(WorkItemLabelLink, WorkItemLabelLink.label_id == TaskLabel.id).filter(
            visible_label_scope,
            WorkItemLabelLink.work_item_id.in_(select(base_ids.c.id)),
        ).group_by(TaskLabel.id, TaskLabel.name, TaskLabel.color).all()
        counts = {label_id: count for label_id, _name, _color, count in label_rows}
        groups = [{"key": str(label.id), "kind": "label", "label_id": label.id,
                   "label": label.name, "color": label.color,
                   "count": counts.get(label.id, 0)} for label in visible_labels]
        has_visible_label = exists(select(1).select_from(WorkItemLabelLink).join(
            TaskLabel, TaskLabel.id == WorkItemLabelLink.label_id,
        ).where(
            WorkItemLabelLink.work_item_id == WorkItem.id,
            visible_label_scope,
        ).correlate(WorkItem))
        unlabeled_count = q.filter(not_(has_visible_label)).order_by(None).count()
        groups.append({"key": "__none__", "kind": "label", "label_id": None,
                       "label": "无标签", "color": None, "count": unlabeled_count})
    else:
        match = re.fullmatch(r"property:([1-9][0-9]{0,15})", group_by)
        if not match:
            raise HTTPException(status_code=400, detail="不支持的任务分组")
        definition = _visible_task_property(db, user, int(match.group(1)))
        if definition.type != "select":
            raise HTTPException(status_code=400, detail="只有单选属性可用于看板分组")
        base_ids = q.order_by(None).with_entities(WorkItem.id).subquery()
        scope = task_scope_predicate(definition.scope_type, definition.scope_id)
        value_rows = db.query(WorkItemPropertyValue.value_json, func.count(
            func.distinct(WorkItemPropertyValue.work_item_id),
        )).filter(
            WorkItemPropertyValue.property_id == definition.id,
            WorkItemPropertyValue.work_item_id.in_(select(base_ids.c.id)),
            WorkItemPropertyValue.work_item_id.in_(db.query(WorkItem.id).filter(scope)),
        ).group_by(WorkItemPropertyValue.value_json).all()
        counts = {}
        for raw_value, count in value_rows:
            try:
                option_id = json.loads(raw_value)
            except (TypeError, ValueError):
                continue
            if isinstance(option_id, str):
                counts[option_id] = count
        options = definition.to_dict().get("config", {}).get("options", [])
        groups = [{"key": option["id"], "kind": "property", "property_id": definition.id,
                   "value": option["id"], "value_state": "value", "label": option["name"],
                   "count": counts.get(option["id"], 0)} for option in options]
        set_count = sum(counts.values())
        groups.append({"key": "__none__", "kind": "property", "property_id": definition.id,
                       "value": None, "value_state": "unset", "label": "未设置",
                       "count": max(0, total - set_count)})
    group_total = len(groups)
    if metadata_scope_snapshot is not None and not metadata_scope_snapshot.issubset(
            current_available_scopes(db, user)):
        raise HTTPException(status_code=404, detail="元数据范围已变化，请刷新")
    _revalidate_task_query_scopes(
        db, user, properties=properties, group_by=group_by, label_id=label_id,
        project_id=project_id, label_ids=labels,
        project_ids=[int(value) for value in projects if value != "__none__"],
        access_scope_snapshot=access_scope_snapshot, request=request,
    )
    page = groups[offset:offset + limit]
    return {"groups": page, "total": total, "group_total": group_total,
            "limit": limit, "offset": offset,
            "has_more": offset + len(page) < group_total}


@router.get("")
def list_tasks(
    request: Request,
    status: str | None = Query(default=None),
    triage_state: str | None = Query(default=None),
    assignee_kind: str | None = Query(default=None),
    assignee_id: str | None = Query(default=None),
    creator_id: str | None = Query(default=None, max_length=64),
    q_text: str | None = Query(default=None, alias="q", max_length=200),
    priority: str | None = Query(default=None),
    priority_level: str | None = Query(default=None),
    due: str | None = Query(default=None),
    scheduled: bool = Query(default=False),
    sort: str = Query(default="updated_at"),
    direction: str = Query(default="desc"),
    properties: str | None = Query(default=None),
    mine: bool = Query(default=False, description="只看与我有关的（我建的 / 指派给我的）"),
    project_id: int | None = Query(default=None),
    label_id: int | None = Query(default=None, ge=1),
    statuses: list[str] = Query(default=[]), priorities: list[str] = Query(default=[]),
    assignees: list[str] = Query(default=[]), creators: list[str] = Query(default=[]),
    projects: list[str] = Query(default=[]), labels: list[int] = Query(default=[]),
    include_no_assignee: bool = Query(default=False), include_no_project: bool = Query(default=False),
    date_field: str | None = Query(default=None), date_start: str | None = Query(default=None),
    date_end: str | None = Query(default=None), running_only: bool = Query(default=False),
    include_archived: bool = Query(default=False),
    group_by: str | None = Query(default=None, max_length=80),
    group_key: str | None = Query(default=None, max_length=256),
    board_pages: str | None = Query(default=None, max_length=4096),
    limit: int = Query(default=100, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    from sqlalchemy import case

    user = _user(request)
    access_scope_snapshot = None if is_admin(user) else set(available_scopes(db, user))
    q = _filtered_task_query(
        db, user, status=status, triage_state=triage_state, assignee_kind=assignee_kind,
        assignee_id=assignee_id, creator_id=creator_id, q_text=q_text,
        priority=priority, priority_level=priority_level, due=due, scheduled=scheduled, properties=properties,
        mine=mine, project_id=project_id, label_id=label_id, include_archived=include_archived,
        statuses=statuses, priorities=priorities, assignees=assignees, creators=creators,
        projects=projects, labels=labels, include_no_assignee=include_no_assignee,
        include_no_project=include_no_project, date_field=date_field, date_start=date_start,
        date_end=date_end, running_only=running_only,
    )
    q = _apply_task_group_filter(db, user, q, group_by, group_key)

    sort_columns = {
        "title": WorkItem.title,
        "status": WorkItem.status,
        "priority": WorkItem.priority,
        "priority_level": case(
            (WorkItem.priority_level == "urgent", 0),
            (WorkItem.priority_level == "high", 1),
            (WorkItem.priority_level == "medium", 2),
            (WorkItem.priority_level == "low", 3),
            else_=4,
        ),
        "start_date": WorkItem.start_date,
        "due_date": WorkItem.due_date,
        "position": WorkItem.position,
        "created_at": WorkItem.created_at,
        "updated_at": WorkItem.updated_at,
    }
    if direction not in ("asc", "desc"):
        raise HTTPException(status_code=400, detail="排序方向无效")
    property_definition = _property_sort_definition(db, user, sort)
    sort_column = (property_sort_expression(property_definition)
                   if property_definition is not None else sort_columns.get(sort))
    if sort_column is None:
        raise HTTPException(status_code=400, detail="排序字段无效")

    if q_text and q_text.strip() and sort == "updated_at":
        cancelled_rank, relevance_rank, status_rank = _task_search_rank(q_text)
        order = sort_column.asc() if direction == "asc" else sort_column.desc()
        ordering = (cancelled_rank.asc(), relevance_rank.asc(), status_rank.asc(), order,
                          WorkItem.id.desc())
    elif sort == "position" and property_definition is None:
        # Manual position is status-column order: null legacy/internal rows are
        # stable and follow explicitly positioned items. Break equal
        # positions by creation time, then ID. Direction is ignored.
        ordering = (case((sort_column.is_(None), 1), else_=0).asc(),
                          sort_column.asc(), WorkItem.created_at.desc(),
                          WorkItem.id.desc())
    elif property_definition is not None or sort in {"start_date", "due_date"}:
        order = sort_column.asc() if direction == "asc" else sort_column.desc()
        ordering = (case((sort_column.is_(None), 1), else_=0).asc(),
                          order, WorkItem.created_at.desc(), WorkItem.id.desc())
    else:
        order = sort_column.asc() if direction == "asc" else sort_column.desc()
        ordering = (order, WorkItem.created_at.desc(), WorkItem.id.desc())
    if board_pages is None:
        total = q.order_by(None).count()
        rows = q.order_by(*ordering).offset(offset).limit(limit).all()
    else:
        # Page each visible status independently, sharing the same ACL and sort as list view.
        try:
            pages = json.loads(board_pages)
        except (ValueError, RecursionError):
            pages = None
        if (not isinstance(pages, dict) or len(pages) > 64 or not 1 <= limit <= 25
                or any(type(v) is not int or not 0 <= v <= 1_000_000 for v in pages.values())):
            raise HTTPException(status_code=422, detail="看板分页参数无效")
        counts = dict(q.order_by(None).with_entities(WorkItem.status, func.count(WorkItem.id))
                      .group_by(WorkItem.status).all())
        total = sum(counts.values())
        ranked = q.order_by(None).with_entities(
            WorkItem.id.label("task_id"), WorkItem.status.label("stage"),
            func.row_number().over(partition_by=WorkItem.status, order_by=ordering).label("seq"),
        ).subquery()
        start = case({k: v * limit for k, v in pages.items()}, value=ranked.c.stage, else_=0) if pages else 0
        rows = (db.query(WorkItem).join(ranked, WorkItem.id == ranked.c.task_id)
                .filter(ranked.c.seq > start, ranked.c.seq <= start + limit)
                .order_by(ranked.c.stage, ranked.c.seq).all())
    result_tasks = _task_dicts_with_labels(db, rows, user)
    _revalidate_task_query_scopes(
        db, user, properties=properties, sort=sort, group_by=group_by,
        label_id=label_id, project_id=project_id, label_ids=labels,
        project_ids=[int(value) for value in projects if value != "__none__"],
        access_scope_snapshot=access_scope_snapshot, request=request,
    )
    if q_text and q_text.strip():
        _task_search_metadata(db, rows, result_tasks, q_text)
        _revalidate_task_query_scopes(
            db, user, properties=properties, sort=sort, group_by=group_by,
            label_id=label_id, project_id=project_id,
            access_scope_snapshot=access_scope_snapshot, request=request,
        )
    return {"tasks": result_tasks, "total": total,
            **({"status_totals": counts} if board_pages is not None else {}),
            "limit": limit, "offset": offset}


@router.post("/batch")
def batch_update_tasks(payload: dict, request: Request, background_tasks: BackgroundTasks,
                       db: Session = Depends(get_db)):
    """Keep helper commits inside one request-owned database transaction."""
    # Collaboration helpers also serve single-item callers and commit their own
    # history, notifications and queued runs. An externally owned transaction
    # makes those commits release savepoints without publishing a partial batch.
    body = payload if isinstance(payload, dict) else {}
    updates = body.get("updates") if isinstance(body.get("updates"), dict) else {}
    ids = body.get("ids") if isinstance(body.get("ids"), list) else []
    statuses = set()
    from sqlalchemy.orm import sessionmaker
    if "status" in updates or "position" in updates:
        read_db = sessionmaker(bind=db.get_bind(), expire_on_commit=False)()
        try:
            valid_ids = {int(value) for value in ids if str(value).isdigit()}
            if valid_ids:
                statuses.update(row[0] for row in read_db.query(WorkItem.status).filter(
                    WorkItem.id.in_(valid_ids)).all())
        finally:
            read_db.close()
        target = updates.get("status")
        if isinstance(target, str) and target.strip():
            statuses.add(target)
    with collab_service.serialize_task_order(db, statuses):
        if statuses:
            read_db = sessionmaker(bind=db.get_bind(), expire_on_commit=False)()
            try:
                current_statuses = {row[0] for row in read_db.query(WorkItem.status).filter(
                    WorkItem.id.in_({int(value) for value in ids if str(value).isdigit()})).all()}
            finally:
                read_db.close()
            if not current_statuses.issubset(statuses):
                raise HTTPException(status_code=409, detail="任务状态已并发变化，请刷新后重试")
        with db.get_bind().connect() as connection:
            with connection.begin():
                with Session(bind=connection, autoflush=False,
                             join_transaction_mode="create_savepoint") as batch_db:
                    return _batch_update_tasks(payload, request, background_tasks, batch_db)


def _batch_update_tasks(payload: dict, request: Request, background_tasks: BackgroundTasks,
                        db: Session):
    """批量更新任务。先验证整组选中项的权限与目标，再执行同一组更新。"""
    user = _user(request)
    body = payload if isinstance(payload, dict) else {}
    raw_ids = body.get("ids")
    updates = body.get("updates")
    if not isinstance(raw_ids, list) or not raw_ids:
        raise HTTPException(status_code=400, detail="ids 不能为空")
    if len(raw_ids) > 100:
        raise HTTPException(status_code=400, detail="一次最多批量更新 100 个任务")
    try:
        ids = list(dict.fromkeys(int(value) for value in raw_ids))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="任务编号无效")
    if len(ids) != len(raw_ids):
        raise HTTPException(status_code=400, detail="任务编号重复")
    if not isinstance(updates, dict) or not updates:
        raise HTTPException(status_code=400, detail="updates 不能为空")
    expected_revisions = body.get("expected_revisions")
    if expected_revisions is not None and not isinstance(expected_revisions, dict):
        raise HTTPException(status_code=400, detail="expected_revisions 必须是任务编号到 revision 的对象")
    allowed = {"status", "priority", "priority_level", "start_date", "due_date", "position",
               "assignee_kind", "assignee_id", "start", "stage"}
    unknown = set(updates) - allowed
    if unknown:
        raise HTTPException(status_code=400, detail=f"不支持的批量字段: {', '.join(sorted(unknown))}")
    assignment_fields = {"assignee_kind", "assignee_id"} & set(updates)
    if assignment_fields and assignment_fields != {"assignee_kind", "assignee_id"}:
        raise HTTPException(status_code=400, detail="批量指派必须同时提供负责人类型和编号")
    if assignment_fields:
        if updates.get("assignee_kind") not in ASSIGNEE_KINDS or not str(updates.get("assignee_id") or "").strip():
            raise HTTPException(status_code=400, detail="批量指派需要有效的负责人类型和编号")
    if updates.get("start") not in (None, True, False):
        raise HTTPException(status_code=400, detail="start 必须是布尔值")
    date_updates = {
        field: _validated_task_date(updates[field], field)
        for field in ("start_date", "due_date") if field in updates
    }
    position_update = (_validated_task_position(updates["position"])
                       if "position" in updates else None)
    priority_update = (_task_priority_score(updates["priority"])
                       if "priority" in updates else None)
    priority_level_update = (_task_priority_level(updates["priority_level"])
                             if "priority_level" in updates else None)

    # 先完成整组选中项的可见性、管理权限和字段校验，避免有权限的前几项被部分更新。
    items = []
    for task_id in ids:
        item = _visible(db, user, task_id)
        _require_task_manager(db, user, item)
        if expected_revisions is not None:
            raw_revision = expected_revisions.get(str(task_id), expected_revisions.get(task_id))
            _validate_expected_task_revision({"expected_revision": raw_revision}, item)
        if "status" in updates:
            status = str(updates["status"] or "")
            _validate_task_status(db, user, status)
        if "stage" in updates:
            _validated_stage(updates, item.parent_id)
        if assignment_fields:
            kind = str(updates.get("assignee_kind") or "")
            assignee_id = str(updates.get("assignee_id") or "")
            _validate_assignee(db, user, kind, assignee_id, item.team_id)
            if updates.get("start") is True:
                if kind == "member":
                    raise HTTPException(status_code=400, detail="人类负责人不产生自动执行；请只登记指派")
                target_status = str(updates.get("status") or item.status)
                if not collab_service.task_status_allows_dispatch(db, item.workspace_id, target_status) or item.triage_state != "triaged":
                    raise HTTPException(status_code=400, detail="任务需已受理、离开待开始且尚未完成或取消，并指派可运行的负责人")
                from types import SimpleNamespace
                candidate = SimpleNamespace(id=item.id, status=target_status, triage_state=item.triage_state,
                                            assignee_kind=kind, assignee_id=assignee_id,
                                            workspace_id=item.workspace_id)
                decision = collab_service.resolve_auto_dispatch(db, candidate)
                if not decision["ready"]:
                    reason = decision["reason"]
                    detail = ("该 Agent 已归档或停用，未更改负责人" if reason == "agent_unavailable"
                              else "该负责人当前无法产生新的运行，请检查团队领导者或现有运行状态")
                    raise HTTPException(status_code=400, detail=f"任务 #{item.id}: {detail}")
        items.append(item)

    parent_stage_before = {}
    if "stage" in updates:
        for parent_id in {item.parent_id for item in items if item.parent_id is not None}:
            children = db.query(WorkItem).filter(WorkItem.parent_id == parent_id).all()
            parent_stage_before[parent_id] = collab_service.child_stage_frontier(children)

    changed = []
    parent_wake_candidates = set()
    parent_stage_changed = set()
    for item in items:
        # Lock caller credentials and this task's current grants immediately
        # before its mutation. The outer batch transaction retains identity
        # locks to commit; locking later task rows early would hide revision
        # conflicts that should be reported as 409.
        item = _finalize_task_mutation(db, user, item.id, request)
        # Earlier items commit through the collaboration helpers and expire this
        # snapshot. Recheck the client's version after that reload so a later
        # task cannot silently adopt a concurrent writer's newer revision.
        if expected_revisions is not None:
            raw_revision = expected_revisions.get(str(item.id), expected_revisions.get(item.id))
            _validate_expected_task_revision({"expected_revision": raw_revision}, item)
        previous_status = item.status
        status_changed = "status" in updates and updates["status"] != previous_status
        previous_assignee = (item.assignee_kind, item.assignee_id)
        if "position" in updates:
            item.position = position_update
        if "status" in updates:
            try:
                collab_service.change_status(db, item, user["id"], updates["status"],
                                             wake_parent=False,
                                             position=position_update if "position" in updates else None)
            except collab_service.TransitionError as exc:
                raise HTTPException(status_code=409, detail=f"任务 #{item.id}: {exc}")
        if priority_level_update is not None:
            item.priority_level = priority_level_update
            item.priority = priority_score_for_level(priority_level_update)
        elif priority_update is not None:
            item.priority = priority_update
            item.priority_level = priority_level_from_score(priority_update)
        if "start_date" in date_updates:
            item.start_date = date_updates["start_date"]
        if "due_date" in date_updates:
            parsed_due_date = date_updates["due_date"]
            item.due_date = parsed_due_date.isoformat() if parsed_due_date else None
        if "stage" in updates:
            previous_stage = item.stage
            item.stage = _validated_stage(updates, item.parent_id)
            if item.parent_id and previous_stage != item.stage:
                parent_stage_changed.add(item.parent_id)
        if ("priority" in updates or "priority_level" in updates
                or "start_date" in date_updates or "due_date" in date_updates
                or "position" in updates or "stage" in updates):
            if not status_changed:
                from services import declarative
                declarative.append_change(db, "task", str(item.id), user["id"], "update",
                                          payload={"id": item.id})
            db.commit()
            db.refresh(item)
            if ("priority" in updates or "priority_level" in updates
                    or "start_date" in date_updates or "due_date" in date_updates):
                collab_service.notify(db, item, "priority" if "priority" in updates else "date",
                                      actor=user["id"], action_required=False, body="字段变更")
        if assignment_fields:
            kind = str(updates["assignee_kind"])
            assignee_id = str(updates["assignee_id"])
            assignee_changed = previous_assignee != (kind, assignee_id)
            if not assignee_changed and updates.get("start") is not True:
                pass
            elif kind in ("squad", "team"):
                from services import team_service as ts
                try:
                    if kind == "squad":
                        group = ts._squad(db, assignee_id)
                        ts.assign_task_to_squad(db, group, user["id"], item.id,
                                                workspace_id=item.workspace_id)
                        item.squad_id = group.legacy_squad_id
                        db.commit()
                    else:
                        group = db.query(Team).filter(Team.id == int(assignee_id)).first()
                        if group is None:
                            raise ts.NotFound("团队不存在")
                        ts.assign_task_to_team(db, group, user["id"], item.id,
                                               workspace_id=item.workspace_id)
                except (ts.TeamError, ts.NotFound, ValueError) as exc:
                    raise HTTPException(status_code=400, detail=str(exc))
                db.refresh(item)
            else:
                try:
                    collab_service.assign(db, item, user["id"], kind=kind, assignee_id=assignee_id)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc))
        else:
            assignee_changed = False
        from services.task_status_catalog import effective_status
        previous_effective = effective_status(db, item.workspace_id, previous_status)
        current_effective = effective_status(db, item.workspace_id, item.status)
        if (item.parent_id and status_changed and previous_effective not in ("done", "cancelled")
                and current_effective in ("done", "cancelled")):
            parent_wake_candidates.add(item.parent_id)
        # Evaluate dispatch once against the final task shape. If acceptance
        # and reassignment happen in the same batch, the new assignee owns the
        # single run; the previous assignee must not be queued first.
        if status_changed and collab_service.should_attempt_auto_dispatch(
                "status", previous_status=previous_status):
            dispatch_event = "status"
        elif assignment_fields and collab_service.should_attempt_auto_dispatch(
                "assign", assignee_kind=item.assignee_kind, start=updates.get("start"),
                assignee_changed=assignee_changed):
            dispatch_event = "assign"
        else:
            dispatch_event = None
        if dispatch_event:
            run = collab_service.queue_auto_dispatch(db, item, user["id"])
            if run:
                background_tasks.add_task(collab_service.execute_queued_task_run,
                                          run.run_id, run.work_item_id, run.agent_id)
            elif updates.get("start") is True:
                raise HTTPException(status_code=409,
                                    detail=f"任务 #{item.id} 派发条件刚刚变化，请重新预览并确认")
        db.refresh(item)
        changed.append(item.to_dict())
    for parent_id in parent_stage_changed - parent_wake_candidates:
        before = parent_stage_before.get(parent_id)
        children = db.query(WorkItem).filter(WorkItem.parent_id == parent_id).all()
        after = collab_service.child_stage_frontier(children)
        before_stage = before["closed_stage"] if before else None
        after_stage = after["closed_stage"]
        if after_stage is not None and (before_stage is None or after_stage > before_stage):
            parent_wake_candidates.add(parent_id)
    for parent_id in sorted(parent_wake_candidates):
        parent = db.get(WorkItem, parent_id)
        if parent is not None:
            collab_service.queue_child_barrier_wakeup(db, parent)
    return {"ok": True, "updated": len(changed), "tasks": changed}


@router.post("/batch-delete")
def batch_delete_tasks(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    raw_ids = payload.get("ids") if isinstance(payload, dict) else None
    if not isinstance(raw_ids, list) or not raw_ids:
        raise HTTPException(status_code=400, detail="ids 不能为空")
    if len(raw_ids) > 100:
        raise HTTPException(status_code=400, detail="一次最多删除 100 个任务")
    if any(type(value) is not int for value in raw_ids):
        raise HTTPException(status_code=400, detail="任务编号无效")
    ids = raw_ids
    if any(task_id <= 0 for task_id in ids) or len(ids) != len(set(ids)):
        raise HTTPException(status_code=400, detail="任务编号无效或重复")
    items = []
    for task_id in ids:
        item = _visible(db, user, task_id)
        _require_task_manager(db, user, item)
        items.append(item)
    final_items = _finalize_task_mutations(db, user, ids, request)
    items = [final_items[task_id] for task_id in ids]
    return {"ok": True, "deleted": _delete_work_items(db, items, user["id"])}


@router.post("")
def create_task(payload: dict, request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = _user(request)
    start_date = _validated_task_date(payload.get("start_date"), "start_date") if "start_date" in payload else None
    due_date = _validated_task_date(payload.get("due_date"), "due_date") if "due_date" in payload else None
    team_id = str(payload.get("team_id") or "").strip() or None
    if team_id:
        if not team_id.isdigit():
            raise HTTPException(status_code=400, detail="team_id 无效")
        team = db.query(Team).filter(Team.id == int(team_id), Team.status == "active").first()
        if not team or (team.owner_user_id != user["id"] and not is_admin(user)):
            raise HTTPException(status_code=403, detail="只有活跃团队的拥有者可以创建团队任务")
    parent_id = payload.get("parent_id")
    if parent_id is not None:
        parent = db.query(WorkItem).filter(
            WorkItem.id == int(parent_id), WorkItem.workspace_id == user["workspace_id"],
        ).first()
        if not parent or parent.team_id != team_id:
            raise HTTPException(status_code=400, detail="父任务必须属于同一团队")
    stage = _validated_stage(payload, parent_id)
    project_id = payload.get("project_id")
    project = None
    if project_id is not None:
        try:
            project_id = int(project_id)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="project_id 无效")
        project_query = db.query(Project).filter(Project.id == project_id)
        if user.get("workspace_id") is not None:
            project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
        project = project_query.first()
        from services.project_access import can_use_project
        if not project or not can_use_project(db, project, user):
            raise HTTPException(status_code=404, detail="项目不存在")
    if parent_id is not None and parent.project_id != project_id:
        raise HTTPException(status_code=400, detail="父任务必须属于同一项目")
    assignee_kind = payload.get("assignee_kind")
    assignee_id = str(payload.get("assignee_id") or "") or None
    _validate_assignee(db, user, assignee_kind, assignee_id, team_id)
    legacy_squad_id = None
    if assignee_kind == "squad":
        from services import team_service as ts
        try:
            mapped_team = ts._squad(db, assignee_id or "")
        except ts.NotFound as exc:
            raise HTTPException(status_code=404, detail="小队不存在") from exc
        legacy_squad_id = mapped_team.legacy_squad_id
        # All new task writes use the canonical Team identity. Keep only the
        # immutable legacy ID on squad_id for historical/deep-link continuity.
        assignee_kind, assignee_id = "team", str(mapped_team.id)
    initial_status = str(payload.get("status") or "backlog")
    initial_triage = str(payload.get("triage_state") or "needs_triage")
    _validate_task_status(db, user, initial_status)
    if initial_triage not in TRIAGE_STATES:
        raise HTTPException(status_code=400, detail="triage_state 无效")
    accountable_id = payload.get("accountable_id") or None
    # R8-2：accountable 是审计/成本主体，代他人记账需要管理员权限
    if accountable_id and accountable_id != user["id"] and not is_admin(user):
        raise HTTPException(status_code=403, detail="代他人记 accountability 需要管理员权限")
    if "priority_level" in payload:
        priority_level = _task_priority_level(payload["priority_level"])
        priority = priority_score_for_level(priority_level)
    elif "priority" in payload:
        priority = _task_priority_score(payload["priority"])
        priority_level = priority_level_from_score(priority)
    else:
        # New tasks default to an explicit empty priority while
        # preserving the legacy numeric default for older clients.
        priority, priority_level = 50, "none"
    _finalize_task_creation(
        db, user, request, project_id=project_id, team_id=team_id,
        parent_id=parent_id, assignee_kind=assignee_kind, assignee_id=assignee_id,
    )
    try:
        item = collab_service.create_item(
            db, creator=user["id"],
            title=payload.get("title", ""),
            description=payload.get("description", ""),
            assignee_kind=assignee_kind,
            assignee_id=assignee_id,
            priority=priority,
            start_date=start_date,
            due_date=due_date.isoformat() if due_date else None,
            parent_id=parent_id,
            team_id=team_id,
            accountable_id=accountable_id,
            project_id=project_id,
            status=initial_status,
            triage_state=initial_triage,
            stage=stage,
            priority_level=priority_level,
            workspace_id=user["workspace_id"],
            execution_policy=payload.get('execution_policy'),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if legacy_squad_id is not None:
        from services import team_service as ts
        try:
            team = db.query(Team).filter(Team.id == int(item.assignee_id or "")).first()
            if team is None:
                raise ts.NotFound("团队不存在")
            ts.assign_task_to_team(db, team, user["id"], item.id,
                                   workspace_id=item.workspace_id)
            item.squad_id = legacy_squad_id
            db.commit()
        except (ts.TeamError, ts.NotFound) as e:
            raise HTTPException(status_code=400, detail=str(e))
    elif item.assignee_kind == "team":
        from services import team_service as ts
        try:
            team = db.query(Team).filter(Team.id == int(item.assignee_id or "")).first()
            if team is None:
                raise ts.NotFound("团队不存在")
            ts.assign_task_to_team(db, team, user["id"], item.id,
                                   workspace_id=item.workspace_id)
        except (ValueError, ts.TeamError, ts.NotFound) as e:
            raise HTTPException(status_code=400, detail=str(e))
    run = (collab_service.queue_auto_dispatch(db, item, user["id"])
           if collab_service.should_attempt_auto_dispatch("create") else None)
    if run:
        background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(), "run": run.to_dict() if run else None}


@router.get('/{task_id}/execution-policy')
def get_task_execution_policy(task_id: int, request: Request, db: Session = Depends(get_db)):
    item = _visible(db, _user(request), task_id)
    from models.task_execution_policy import TaskExecutionPolicy
    policy = db.get(TaskExecutionPolicy, item.id)
    return {'dependencies':policy.dependencies_json if policy else [],
            'effects':policy.effects_json if policy else [],
            'scope_enforcement':'unknown CLI effects retain the whole writable-directory fence'}


@router.put('/{task_id}/execution-policy')
def update_task_execution_policy(task_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    from services.task_execution_policy import save_policy
    try:
        result = save_policy(db, item, payload)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from None
    return result


@router.post("/dispatch-preview")
def preview_task_dispatch(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Dry-run the same trigger and readiness predicates used by task writes."""
    user = _user(request)
    body = payload if isinstance(payload, dict) else {}
    event = str(body.get("event") or "").strip()
    if event not in ("create", "assign", "status", "triage"):
        raise HTTPException(status_code=400, detail="event 必须是 create / assign / status / triage")

    item = None
    if event == "create":
        team_id = str(body.get("team_id") or "").strip() or None
        if team_id:
            if not team_id.isdigit():
                raise HTTPException(status_code=400, detail="team_id 无效")
            team = db.query(Team).filter(Team.id == int(team_id), Team.status == "active").first()
            if not team or (team.owner_user_id != user["id"] and not is_admin(user)):
                raise HTTPException(status_code=403, detail="只有活跃团队的拥有者可以创建团队任务")
        status = str(body.get("status") or "backlog")
        triage_state = str(body.get("triage_state") or "needs_triage")
        if status not in _task_status_keys(db, user) or triage_state not in TRIAGE_STATES:
            raise HTTPException(status_code=400, detail="任务状态或受理状态无效")
        item = WorkItem(title=str(body.get("title") or "预览"), creator_id=user["id"],
                        status=status, triage_state=triage_state, team_id=team_id,
                        assignee_kind=body.get("assignee_kind"),
                        assignee_id=str(body.get("assignee_id") or "") or None)
        _validate_assignee(db, user, item.assignee_kind, item.assignee_id, team_id)
    else:
        try:
            task_id = int(body.get("task_id"))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="task_id 无效")
        item = _visible(db, user, task_id)
        _require_task_manager(db, user, item)
        from types import SimpleNamespace
        item = SimpleNamespace(
            id=item.id, status=item.status, triage_state=item.triage_state,
            assignee_kind=item.assignee_kind, assignee_id=item.assignee_id,
            team_id=item.team_id, workspace_id=item.workspace_id,
        )

    previous_status = item.status
    previous_assignee = (item.assignee_kind, item.assignee_id)
    previous_triage_state = item.triage_state
    if event == "assign":
        kind = str(body.get("assignee_kind") or "").strip()
        assignee_id = str(body.get("assignee_id") or "").strip()
        _validate_assignee(db, user, kind, assignee_id, str(body.get("team_id") or item.team_id or "") or None)
        item.assignee_kind, item.assignee_id = kind, assignee_id
        assignee_changed = previous_assignee != (kind, assignee_id)
        if body.get("start") is True:
            if kind == "member":
                raise HTTPException(status_code=400, detail="人类负责人不产生自动执行；请只登记指派")
            if not collab_service.task_status_allows_dispatch(db, item.workspace_id, item.status) or item.triage_state != "triaged":
                raise HTTPException(status_code=400, detail="任务需已受理、离开待开始且尚未完成或取消，并指派可运行的负责人")
    elif event == "status":
        status = str(body.get("status") or "")
        _validate_task_status(db, user, status)
        item.status = status
    elif event == "triage":
        state = str(body.get("triage_state") or "")
        if state not in TRIAGE_STATES:
            raise HTTPException(status_code=400, detail="triage_state 无效")
        item.triage_state = state
    else:
        assignee_changed = None

    triggered = collab_service.should_attempt_auto_dispatch(
        event, previous_status=previous_status, assignee_kind=item.assignee_kind,
        start=body.get("start"), triage_state=item.triage_state,
        assignee_changed=assignee_changed,
        previous_triage_state=previous_triage_state,
    )
    if not triggered:
        return {"ok": True, "triggered": False, "would_enqueue": False,
                "reason": "write_event_does_not_start_dispatch"}
    decision = collab_service.resolve_auto_dispatch(db, item)
    return {"ok": True, "triggered": True, "would_enqueue": bool(decision["ready"]),
            "reason": decision["reason"], "agent_id": decision.get("agent_id"),
            "work_item_id": decision.get("work_item_id"),
            "runtime_offline_policy": "queue"}


@router.get("/pinned")
def list_pinned_tasks(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    workspace_id = int(user.get("workspace_id") or 1)
    pins = db.query(WorkItemPin).filter_by(
        workspace_id=workspace_id, user_id=user["id"],
    ).order_by(WorkItemPin.created_at.desc(), WorkItemPin.id.desc()).limit(50).all()
    if not pins:
        return {"tasks": []}
    visible_items = []
    for pin in pins:
        try:
            item = _visible(db, user, pin.work_item_id)
        except HTTPException:
            continue
        visible_items.append({**item.to_dict(), "pinned": True, "pinned_at": pin.created_at.isoformat() if pin.created_at else None})
    return {"tasks": visible_items}


@router.get("/{task_id}")
def get_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    source_context = _comment_source_context_detail(db, user, item, request)
    workspace_id = int(user.get("workspace_id") or item.workspace_id or 1)
    pinned = db.query(WorkItemPin.id).filter_by(
        workspace_id=workspace_id, user_id=user["id"], work_item_id=task_id,
    ).first() is not None
    sub_rows = db.query(WorkItemSubscription).filter_by(work_item_id=task_id).order_by(WorkItemSubscription.id.asc()).all()
    active_subs = [row for row in sub_rows if not row.unsubscribed]
    subscribed = any(row.user_id == user["id"] for row in active_subs)
    subscribers = [
        {
            "user_id": row.user_id,
            "source": row.source,
            "subscriber_type": getattr(row, "subscriber_type", "member") or "member",
        }
        for row in active_subs
    ]
    pr_count = db.query(WorkItemPullRequest.id).filter_by(work_item_id=task_id).count()
    result = {"task": {**item.to_dict(), **_task_metadata(db, user, item),
                       "source_context": source_context,
                       "pinned": pinned,
                       "subscribed": subscribed,
                       "subscribers": subscribers,
                       "pull_requests_count": pr_count}}
    _finalize_task_read(db, user, task_id, request)
    return result


def _task_attachment_can_delete(db: Session, attachment: TaskAttachment, user: dict) -> bool:
    if is_admin(user) or attachment.uploader_id == user.get("id"):
        return True
    return db.query(WorkspaceMember.id).filter(
        WorkspaceMember.workspace_id == attachment.workspace_id,
        WorkspaceMember.user_id == user.get("id"),
        WorkspaceMember.role.in_(("owner", "admin")),
    ).first() is not None


def _task_attachment_response(db: Session, attachment: TaskAttachment, user: dict) -> dict:
    return {
        "id": attachment.id,
        "task_id": attachment.work_item_id,
        "filename": attachment.filename,
        "content_type": attachment.content_type,
        "size_bytes": attachment.size_bytes,
        "uploader_id": attachment.uploader_id,
        "can_delete": _task_attachment_can_delete(db, attachment, user),
        "created_at": attachment.created_at.isoformat() if attachment.created_at else None,
        "download_url": f"/api/tasks/{attachment.work_item_id}/attachments/{attachment.id}/download",
    }


def _comment_attachment_response(attachment: WorkItemCommentAttachment) -> dict:
    return {
        "id": attachment.id,
        "task_id": attachment.work_item_id,
        "comment_id": attachment.comment_id,
        "filename": attachment.filename,
        "content_type": attachment.content_type,
        "size_bytes": attachment.size_bytes,
        "uploader_id": attachment.uploader_id,
        "created_at": attachment.created_at.isoformat() if attachment.created_at else None,
        "download_url": (f"/api/tasks/{attachment.work_item_id}/comment-attachments/"
                         f"{attachment.id}/download"),
    }


@router.post("/{task_id}/comment-attachments", status_code=201)
def upload_comment_attachment(task_id: int, request: Request, file: UploadFile = File(...),
                              db: Session = Depends(get_db)):
    from services.task_attachments import (
        MAX_TASK_ATTACHMENT_BYTES, new_attachment_id, sanitize_filename, store_task_upload,
    )

    user = _user(request)
    item = _visible(db, user, task_id)
    _finalize_task_read(db, user, task_id, request)
    filename = sanitize_filename(file.filename or "")
    if not filename:
        raise HTTPException(status_code=400, detail="文件名无效")
    contents = file.file.read(MAX_TASK_ATTACHMENT_BYTES + 1)
    if len(contents) > MAX_TASK_ATTACHMENT_BYTES:
        raise HTTPException(status_code=413, detail="附件超过 100 MB 限制")
    if not contents:
        raise HTTPException(status_code=400, detail="附件不能为空")
    attachment_id = new_attachment_id()
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    try:
        file_path = store_task_upload(item.workspace_id, item.id, attachment_id, contents)
    except (OSError, ValueError) as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="评论附件保存失败") from exc
    attachment = WorkItemCommentAttachment(
        id=attachment_id, work_item_id=item.id, workspace_id=item.workspace_id,
        comment_id=None, uploader_id=user["id"], filename=filename,
        content_type=content_type, size_bytes=len(contents), file_path=file_path,
    )
    db.add(attachment)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        try:
            os.unlink(file_path)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail="评论附件记录保存失败") from exc
    db.refresh(attachment)
    return _comment_attachment_response(attachment)


@router.get("/{task_id}/comment-attachments/{attachment_id}/download")
def download_comment_attachment(task_id: int, attachment_id: str, request: Request,
                                db: Session = Depends(get_db)):
    from services.task_attachments import read_task_upload

    user = _user(request)
    _visible(db, user, task_id)
    attachment = db.query(WorkItemCommentAttachment).filter_by(
        id=attachment_id, work_item_id=task_id, workspace_id=user.get("workspace_id"),
    ).first()
    if attachment is None:
        raise HTTPException(status_code=404, detail="评论附件不存在")
    _finalize_task_read(db, user, task_id, request)
    try:
        path = read_task_upload(attachment.workspace_id, attachment.work_item_id, attachment.file_path)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="评论附件文件不存在") from exc
    return FileResponse(
        path, media_type=attachment.content_type, filename=attachment.filename,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{task_id}/comment-attachments/{attachment_id}", status_code=204)
def delete_unbound_comment_attachment(task_id: int, attachment_id: str, request: Request,
                                     db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    _finalize_task_read(db, user, task_id, request)
    attachment = db.query(WorkItemCommentAttachment).filter_by(
        id=attachment_id, work_item_id=task_id, workspace_id=user.get("workspace_id"),
        comment_id=None, uploader_id=user["id"],
    ).with_for_update().first()
    if attachment is None:
        raise HTTPException(status_code=404, detail="未绑定的评论附件不存在")
    from services.task_attachments import enqueue_cleanup
    enqueue_cleanup(db, [(attachment.workspace_id, attachment.work_item_id, attachment.file_path)])
    db.delete(attachment)
    db.commit()
    return Response(status_code=204)


@router.get("/{task_id}/attachments")
def list_task_attachments(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    rows = db.query(TaskAttachment).filter(
        TaskAttachment.work_item_id == task_id,
        TaskAttachment.workspace_id == user.get("workspace_id"),
    ).order_by(TaskAttachment.created_at.asc(), TaskAttachment.id.asc()).all()
    result = [_task_attachment_response(db, row, user) for row in rows]
    _finalize_task_read(db, user, task_id, request)
    return {"attachments": result, "total": len(result)}


@router.post("/{task_id}/attachments", status_code=201)
def upload_task_attachment(task_id: int, request: Request, file: UploadFile = File(...),
                           db: Session = Depends(get_db)):
    from services.task_attachments import (
        MAX_TASK_ATTACHMENT_BYTES, new_attachment_id, sanitize_filename, store_task_upload,
    )

    user = _user(request)
    item = _visible(db, user, task_id)
    _finalize_task_read(db, user, task_id, request)
    filename = sanitize_filename(file.filename or "")
    if not filename:
        raise HTTPException(status_code=400, detail="文件名无效")
    contents = file.file.read(MAX_TASK_ATTACHMENT_BYTES + 1)
    if len(contents) > MAX_TASK_ATTACHMENT_BYTES:
        raise HTTPException(status_code=413, detail="附件超过 100 MB 限制")
    if not contents:
        raise HTTPException(status_code=400, detail="附件不能为空")

    attachment_id = new_attachment_id()
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    try:
        file_path = store_task_upload(item.workspace_id, item.id, attachment_id, contents)
    except (OSError, ValueError) as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="附件保存失败") from exc
    attachment = TaskAttachment(
        id=attachment_id, work_item_id=item.id, workspace_id=item.workspace_id,
        uploader_id=user["id"], filename=filename, content_type=content_type,
        size_bytes=len(contents), file_path=file_path,
    )
    db.add(attachment)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        try:
            os.unlink(file_path)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail="附件记录保存失败") from exc
    db.refresh(attachment)
    return _task_attachment_response(db, attachment, user)


@router.get("/{task_id}/attachments/{attachment_id}/download")
def download_task_attachment(task_id: int, attachment_id: str, request: Request,
                            db: Session = Depends(get_db)):
    from services.task_attachments import read_task_upload

    user = _user(request)
    _visible(db, user, task_id)
    attachment = db.query(TaskAttachment).filter(
        TaskAttachment.id == attachment_id,
        TaskAttachment.work_item_id == task_id,
        TaskAttachment.workspace_id == user.get("workspace_id"),
    ).first()
    if attachment is None:
        raise HTTPException(status_code=404, detail="附件不存在")
    _finalize_task_read(db, user, task_id, request)
    try:
        path = read_task_upload(attachment.workspace_id, attachment.work_item_id, attachment.file_path)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="附件文件不存在") from exc
    return FileResponse(
        path, media_type=attachment.content_type, filename=attachment.filename,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{task_id}/attachments/{attachment_id}", status_code=204)
def delete_task_attachment(task_id: int, attachment_id: str, request: Request,
                           db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    _finalize_task_read(db, user, task_id, request)
    attachment = db.query(TaskAttachment).filter(
        TaskAttachment.id == attachment_id,
        TaskAttachment.work_item_id == task_id,
        TaskAttachment.workspace_id == user.get("workspace_id"),
    ).with_for_update().first()
    if attachment is None:
        raise HTTPException(status_code=404, detail="附件不存在")
    workspace_admin = db.query(WorkspaceMember.id).filter(
        WorkspaceMember.workspace_id == attachment.workspace_id,
        WorkspaceMember.user_id == user["id"],
        WorkspaceMember.role.in_(("owner", "admin")),
    ).with_for_update().first() is not None
    if attachment.uploader_id != user["id"] and not (is_admin(user) or workspace_admin):
        raise HTTPException(status_code=404, detail="附件不存在")
    from services.task_attachments import enqueue_cleanup
    enqueue_cleanup(db, [(attachment.workspace_id, attachment.work_item_id, attachment.file_path)])
    db.delete(attachment)
    db.commit()
    return Response(status_code=204)


def _notify_task_move_assignment(db: Session, item: WorkItem, actor: str,
                                 previous: tuple[str | None, str | None],
                                 kind: str | None, assignee_id: str | None) -> None:
    if kind == "member" and assignee_id:
        collab_service.subscribe(db, item, assignee_id, source="assignee")
    if kind and assignee_id:
        collab_service.notify(db, item, "assigned", actor=actor, action_required=True)
    if previous[1] and previous != (kind, assignee_id):
        collab_service.notify(db, item, "unassigned", actor=actor, action_required=False,
                              body=f"负责人已改派给 {assignee_id or '未指派'}")


@router.post("/{task_id}/move")
def move_task(task_id: int, payload: dict, request: Request, background_tasks: BackgroundTasks,
              db: Session = Depends(get_db)):
    """Atomically move a task to a status/lane and position it by neighbors."""
    from sqlalchemy import and_, or_

    user = _user(request)
    # Resolve the source lane with a fresh connection before taking ordered
    # locks; do not establish a REPEATABLE READ snapshot on the request session.
    from sqlalchemy.orm import sessionmaker
    read_db = sessionmaker(bind=db.get_bind(), expire_on_commit=False)()
    try:
        source = read_db.query(WorkItem.status).filter(WorkItem.id == task_id).scalar()
    finally:
        read_db.close()
    target = payload.get("status", source) if isinstance(payload, dict) else source
    # Check task visibility/manager rights before taking a potentially
    # contended lane lock; _move_task_locked repeats all checks under the lock.
    if isinstance(source, str) and source:
        preflight_item = _visible(db, user, task_id)
        _require_task_manager(db, user, preflight_item)
        if preflight_item.status != source:
            source = preflight_item.status
            target = payload.get("status", source) if isinstance(payload, dict) else source
        db.rollback()
    if isinstance(source, str) and source and isinstance(target, str) and target:
        with collab_service.serialize_task_order(db, [source, target]):
            db.expire_all()
            return _move_task_locked(task_id, payload, request, background_tasks, db)
    return _move_task_locked(task_id, payload, request, background_tasks, db)


def _move_task_locked(task_id: int, payload: dict, request: Request,
                      background_tasks: BackgroundTasks, db: Session):
    from sqlalchemy import and_, or_

    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    allowed = {
        "before_id", "after_id", "expected_revision", "status", "project_id",
        "assignee_kind", "assignee_id", "parent_id",
    }
    unknown = set(payload) - allowed
    if unknown:
        raise HTTPException(status_code=400, detail=f"不支持的移动字段: {', '.join(sorted(unknown))}")
    if "before_id" not in payload or "after_id" not in payload:
        raise HTTPException(status_code=400, detail="before_id 和 after_id 均为必填字段")
    before_id = _move_anchor_id(payload["before_id"], "before_id")
    after_id = _move_anchor_id(payload["after_id"], "after_id")
    if before_id == task_id or after_id == task_id:
        raise HTTPException(status_code=400, detail="移动锚点不能是当前任务")
    if before_id is not None and before_id == after_id:
        raise HTTPException(status_code=400, detail="移动锚点必须不同")
    if "expected_revision" not in payload:
        raise HTTPException(status_code=400, detail="expected_revision 必须是正整数")
    expected_revision = _validate_expected_task_revision(
        {"expected_revision": payload["expected_revision"]}, item,
    )
    source_status = item.status
    target_status = source_status
    if "status" in payload:
        target_status = payload["status"]
        if not isinstance(target_status, str):
            raise HTTPException(status_code=400, detail="任务状态无效")
        _validate_task_status(db, user, target_status)

    target_project_id = item.project_id
    if "project_id" in payload:
        raw_project_id = payload["project_id"]
        if raw_project_id in (None, ""):
            target_project_id = None
        elif isinstance(raw_project_id, bool):
            raise HTTPException(status_code=400, detail="project_id 无效")
        else:
            try:
                target_project_id = int(raw_project_id)
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(status_code=400, detail="project_id 无效") from exc
            if target_project_id < 1:
                raise HTTPException(status_code=400, detail="project_id 无效")
            target_query = db.query(Project).filter(Project.id == target_project_id)
            if user.get("workspace_id") is not None:
                target_query = target_query.filter(Project.workspace_id == user["workspace_id"])
            target_project = target_query.first()
            from services.project_access import can_use_project
            if not target_project or not can_use_project(db, target_project, user):
                raise HTTPException(status_code=404, detail="项目不存在")

    target_parent_id = item.parent_id
    if "parent_id" in payload:
        raw_parent_id = payload["parent_id"]
        if raw_parent_id in (None, ""):
            target_parent_id = None
        elif isinstance(raw_parent_id, bool):
            raise HTTPException(status_code=400, detail="parent_id 无效")
        else:
            try:
                target_parent_id = int(raw_parent_id)
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(status_code=400, detail="parent_id 无效") from exc
            if target_parent_id < 1:
                raise HTTPException(status_code=400, detail="parent_id 无效")

    target_assignee_kind = item.assignee_kind
    target_assignee_id = item.assignee_id
    assignee_fields = {"assignee_kind", "assignee_id"} & set(payload)
    if assignee_fields and assignee_fields != {"assignee_kind", "assignee_id"}:
        raise HTTPException(status_code=400, detail="assignee_kind 和 assignee_id 必须同时提供")
    if assignee_fields:
        raw_kind = payload["assignee_kind"]
        raw_id = payload["assignee_id"]
        if raw_kind in (None, "") and raw_id in (None, ""):
            target_assignee_kind = None
            target_assignee_id = None
        elif raw_kind in ASSIGNEE_KINDS and raw_id not in (None, ""):
            target_assignee_kind = str(raw_kind)
            target_assignee_id = str(raw_id)
            _validate_assignee(db, user, target_assignee_kind, target_assignee_id, item.team_id)
        else:
            raise HTTPException(status_code=400, detail="负责人类型与编号必须同时有效或同时清空")

    lane_axes = [axis for axis, present in (
        ("project", "project_id" in payload),
        ("parent", "parent_id" in payload),
        ("assignee", bool(assignee_fields)),
    ) if present]
    if len(lane_axes) > 1:
        raise HTTPException(status_code=400, detail="一次泳道移动只能变更一种分组维度")
    lane_axis = lane_axes[0] if lane_axes else "context"

    target_parent = None
    if target_parent_id is not None:
        target_parent = db.query(WorkItem).filter(WorkItem.id == target_parent_id).with_for_update().first()
        if target_parent is None:
            raise HTTPException(status_code=404, detail="父任务不存在")
        _visible(db, user, target_parent.id)
        _require_task_manager(db, user, target_parent)
        if target_parent.id == task_id:
            raise HTTPException(status_code=400, detail="任务不能设为自己的父任务")
        if target_parent.project_id != target_project_id or target_parent.team_id != item.team_id:
            raise HTTPException(status_code=400, detail="父任务必须属于同一项目和团队")
        ancestor_id = target_parent.parent_id
        visited = {target_parent.id}
        while ancestor_id is not None:
            if ancestor_id == task_id:
                raise HTTPException(status_code=400, detail="不能将任务移动到自己的子任务下")
            if ancestor_id in visited:
                raise HTTPException(status_code=409, detail="父任务关系存在循环，请先修复任务层级")
            visited.add(ancestor_id)
            ancestor = db.query(WorkItem).filter(WorkItem.id == ancestor_id).with_for_update().first()
            if ancestor is None:
                raise HTTPException(status_code=409, detail="父任务链已变化，请重新加载后重试")
            ancestor_id = ancestor.parent_id

    has_children = db.query(WorkItem.id).filter(WorkItem.parent_id == task_id).first() is not None
    if target_project_id != item.project_id and has_children:
        raise HTTPException(status_code=409, detail="请先整理子任务，再调整项目归属")
    target_stage = item.stage
    if target_parent_id is None:
        # A task without a parent cannot retain a staged child position.
        target_stage = None
    elif target_parent_id != item.parent_id and target_stage is not None:
        _validated_stage({"stage": target_stage}, target_parent_id)

    source_lane = ((item.project_id, item.team_id) if lane_axis == "context"
                   else item.project_id if lane_axis == "project"
                   else item.parent_id if lane_axis == "parent"
                   else (item.assignee_kind, item.assignee_id))
    target_lane = ((target_project_id, item.team_id) if lane_axis == "context"
                   else target_project_id if lane_axis == "project"
                   else target_parent_id if lane_axis == "parent"
                   else (target_assignee_kind, target_assignee_id))

    def lane_predicate(lane):
        if lane_axis == "context":
            return and_(WorkItem.project_id == lane[0], WorkItem.team_id == lane[1])
        if lane_axis == "project":
            return WorkItem.project_id == lane
        if lane_axis == "parent":
            return WorkItem.parent_id == lane
        return and_(WorkItem.assignee_kind == lane[0], WorkItem.assignee_id == lane[1])

    # Lock source and destination groups for the selected swimlane axis. Other
    # task fields can vary within a project/parent/assignee lane; the position
    # order must therefore use only that axis plus status, matching the UI.
    query = db.query(WorkItem).filter(or_(
        and_(lane_predicate(source_lane), WorkItem.status == source_status),
        and_(lane_predicate(target_lane), WorkItem.status == target_status),
    )).order_by(WorkItem.project_id.asc(), WorkItem.team_id.asc(), WorkItem.parent_id.asc(),
               WorkItem.assignee_kind.asc(), WorkItem.assignee_id.asc(), WorkItem.status.asc(),
               case((WorkItem.position.is_(None), 1), else_=0).asc(),
               WorkItem.position.asc(), WorkItem.updated_at.desc(), WorkItem.id.desc())
    try:
        siblings = query.with_for_update().populate_existing().all()
    except Exception:
        db.rollback()
        raise
    moving = next((row for row in siblings if row.id == task_id), None)
    if moving is None:
        db.rollback()
        raise HTTPException(status_code=409, detail="任务排序范围已变化，请重新加载后重试")
    _require_task_manager(db, user, moving)
    _validate_expected_task_revision({"expected_revision": expected_revision}, moving)

    for anchor_id in (before_id, after_id):
        if anchor_id is None:
            continue
        anchor = next((row for row in siblings if row.id == anchor_id), None)
        if anchor is not None:
            _visible(db, user, anchor.id)
            _require_task_manager(db, user, anchor)

    # Filter in Python with the same grouping axis used by the UI; anchors and
    # ordering belong to the destination lane/status group.
    def in_lane(row, lane):
        if lane_axis == "context":
            return (row.project_id, row.team_id) == lane
        if lane_axis == "project":
            return row.project_id == lane
        if lane_axis == "parent":
            return row.parent_id == lane
        return (row.assignee_kind, row.assignee_id) == lane

    target_rows = [row for row in siblings if row.id != task_id and row.status == target_status
                   and in_lane(row, target_lane)]
    ordered = target_rows
    index_by_id = {row.id: index for index, row in enumerate(ordered)}
    if before_id is not None and before_id not in index_by_id:
        db.rollback()
        raise HTTPException(status_code=400, detail="before_id 不在当前任务排序范围内")
    if after_id is not None and after_id not in index_by_id:
        db.rollback()
        raise HTTPException(status_code=400, detail="after_id 不在当前任务排序范围内")
    lane_changed = source_lane != target_lane
    if (before_id is None and after_id is None and target_status == source_status
            and not lane_changed):
        return {"ok": True, "task": moving.to_dict()}
    if before_id is None and after_id is None:
        if (target_status == source_status and not lane_changed) or ordered:
            db.rollback()
            raise HTTPException(status_code=409, detail="移动锚点已变化，请重新加载后重试")
        target_index = 0
    elif before_id is None:
        target_index = 0
        if index_by_id[after_id] != target_index:
            db.rollback()
            raise HTTPException(status_code=409, detail="移动锚点已变化，请重新加载后重试")
    elif after_id is None:
        target_index = len(ordered)
        if index_by_id[before_id] != target_index - 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="移动锚点已变化，请重新加载后重试")
    else:
        target_index = index_by_id[before_id] + 1
        if index_by_id[after_id] != target_index:
            db.rollback()
            raise HTTPException(status_code=409, detail="移动锚点已变化，请重新加载后重试")

    before_position = ordered[target_index - 1].position if target_index > 0 else None
    after_position = ordered[target_index].position if target_index < len(ordered) else None
    new_position = _move_position(before_position, after_position)
    occupied = {row.position for row in ordered if row.position is not None}
    if new_position is None or new_position in occupied:
        # A rebalance writes every row in the target group. Only do that when this
        # caller could manage every affected row; otherwise fail closed rather
        # than changing another owner's task as a side effect of a drag.
        for row in ordered:
            try:
                _visible(db, user, row.id)
                _require_task_manager(db, user, row)
            except HTTPException as exc:
                db.rollback()
                raise HTTPException(status_code=409,
                                    detail="排序空间不足且排序范围包含不可管理任务，请重新加载后重试") from exc
        ordered.insert(target_index, moving)
        for index, row in enumerate(ordered):
            row.position = float(index * 1024)
    else:
        moving.position = new_position

    previous_assignee = (moving.assignee_kind, moving.assignee_id)
    assignment_changed = previous_assignee != (target_assignee_kind, target_assignee_id)
    moving.project_id = target_project_id
    moving.parent_id = target_parent_id
    moving.stage = target_stage
    moving.assignee_kind = target_assignee_kind
    moving.assignee_id = target_assignee_id

    team_assignment = None
    if assignment_changed and target_assignee_kind in ("team", "squad"):
        from services import team_service as ts
        try:
            team = (ts._squad(db, target_assignee_id) if target_assignee_kind == "squad"
                    else db.query(Team).filter(Team.id == int(target_assignee_id)).first())
            if team is None:
                raise ts.NotFound("团队不存在")
            team_assignment = (ts.assign_task_to_squad(
                db, team, user["id"], moving.id, commit=False, workspace_id=moving.workspace_id,
            )
                               if target_assignee_kind == "squad"
                               else ts.assign_task_to_team(
                                   db, team, user["id"], moving.id, commit=False,
                                   workspace_id=moving.workspace_id,
                               ))
        except (ts.TeamError, ts.NotFound, ValueError) as exc:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if target_status != source_status:
        try:
            result = collab_service.change_status(
                db, moving, user["id"], target_status, position=moving.position,
            )
        except collab_service.TransitionError as exc:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        dispatch_event = ("status" if collab_service.should_attempt_auto_dispatch(
            "status", previous_status=source_status) else
            "assign" if assignment_changed and collab_service.should_attempt_auto_dispatch(
                "assign", assignee_kind=target_assignee_kind, assignee_changed=True) else None)
        run = collab_service.queue_auto_dispatch(db, moving, user["id"]) if dispatch_event else None
        if run:
            background_tasks.add_task(
                collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id,
            )
        if assignment_changed:
            _notify_task_move_assignment(db, moving, user["id"], previous_assignee,
                                         target_assignee_kind, target_assignee_id)
        return {"ok": True, "task": moving.to_dict(), "run": run.to_dict() if run else None,
                "team_assignment": team_assignment, **result}
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(moving)
    if assignment_changed:
        _notify_task_move_assignment(db, moving, user["id"], previous_assignee,
                                     target_assignee_kind, target_assignee_id)
        if collab_service.should_attempt_auto_dispatch(
                "assign", assignee_kind=target_assignee_kind, assignee_changed=True):
            run = collab_service.queue_auto_dispatch(db, moving, user["id"])
            if run:
                background_tasks.add_task(
                    collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id,
                )
                return {"ok": True, "task": moving.to_dict(), "run": run.to_dict(),
                        "team_assignment": team_assignment}
    return {"ok": True, "task": moving.to_dict(), "team_assignment": team_assignment}


@router.get("/{task_id}/children")
def list_task_children(task_id: int, request: Request, limit: int = Query(default=30, ge=1, le=100),
                       offset: int = Query(default=0, ge=0), db: Session = Depends(get_db)):
    user = _user(request)
    access_scope_snapshot = None if is_admin(user) else set(available_scopes(db, user))
    _visible(db, user, task_id)
    q = db.query(WorkItem).filter(WorkItem.parent_id == task_id)
    visible_rows = []
    for row in q.order_by(WorkItem.id.asc()).all():
        try:
            _visible(db, user, row.id)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
        else:
            visible_rows.append(row)
    total = len(visible_rows)
    rows = visible_rows[offset:offset + limit]
    result = {"tasks": [row.to_dict() for row in rows], "total": total,
            "limit": limit, "offset": offset,
            "stages": _stage_summary(db, int(user["workspace_id"]), visible_rows)}
    _revalidate_task_query_scopes(
        db, user, access_scope_snapshot=access_scope_snapshot, request=request,
    )
    _visible_current(db, user, task_id)
    return result


@router.put("/{task_id}")
def update_task(task_id: int, payload: dict, request: Request,
                background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    if isinstance(payload, dict) and "position" in payload:
        from sqlalchemy.orm import sessionmaker
        read_db = sessionmaker(bind=db.get_bind(), expire_on_commit=False)()
        try:
            status = read_db.query(WorkItem.status).filter(WorkItem.id == task_id).scalar()
        finally:
            read_db.close()
        if isinstance(status, str) and status:
            with collab_service.serialize_task_order(db, [status]):
                db.expire_all()
                current_status = db.query(WorkItem.status).filter(WorkItem.id == task_id).scalar()
                if current_status != status:
                    raise HTTPException(status_code=409, detail="任务状态已并发变化，请刷新后重试")
                return _update_task_locked(task_id, payload, request, background_tasks, db)
    return _update_task_locked(task_id, payload, request, background_tasks, db)


def _update_task_locked(task_id: int, payload: dict, request: Request,
                        background_tasks: BackgroundTasks, db: Session):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    _validate_expected_task_revision(payload, item)
    previous_status = item.status
    target_status = previous_status
    if "status" in payload:
        target_status = str(payload.get("status") or "")
        _validate_task_status(db, user, target_status)
    status_changed = target_status != previous_status
    position_update = (_validated_task_position(payload["position"])
                       if "position" in payload else None)
    priority_update = (_task_priority_score(payload["priority"])
                       if "priority" in payload else None)
    priority_level_update = (_task_priority_level(payload["priority_level"])
                             if "priority_level" in payload else None)
    date_updates = {
        field: _validated_task_date(payload[field], field)
        for field in ("start_date", "due_date") if field in payload
    }
    project_update = item.project_id
    if "project_id" in payload:
        raw_project_id = payload.get("project_id")
        if raw_project_id in (None, ""):
            project_update = None
        else:
            if isinstance(raw_project_id, bool):
                raise HTTPException(status_code=400, detail="project_id 无效")
            try:
                project_update = int(raw_project_id)
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(status_code=400, detail="project_id 无效") from exc
            if project_update < 1:
                raise HTTPException(status_code=400, detail="project_id 无效")
            target_query = db.query(Project).filter(Project.id == project_update)
            if user.get("workspace_id") is not None:
                target_query = target_query.filter(Project.workspace_id == user["workspace_id"])
            target_project = target_query.first()
            from services.project_access import can_use_project
            if not target_project or not can_use_project(db, target_project, user):
                raise HTTPException(status_code=404, detail="项目不存在")
    changed = False
    stage_frontier_before = None
    stage_changed = False
    if project_update != item.project_id:
        has_parent = item.parent_id is not None
        has_children = db.query(WorkItem.id).filter(WorkItem.parent_id == item.id).first() is not None
        if has_parent or has_children:
            raise HTTPException(status_code=409, detail="请先整理父子任务，再调整项目归属")
        item.project_id = project_update
        changed = True
    if "stage" in payload:
        next_stage = _validated_stage(payload, item.parent_id)
        if item.stage != next_stage:
            if item.parent_id:
                siblings = db.query(WorkItem).filter(WorkItem.parent_id == item.parent_id).all()
                stage_frontier_before = collab_service.child_stage_frontier(siblings)
            item.stage = next_stage
            changed = True
            stage_changed = True
    if "position" in payload:
        if item.position != position_update:
            item.position = position_update
            changed = True
    for field in ("title", "description"):
        if field in payload:
            setattr(item, field, payload[field])
            changed = True
    if priority_level_update is not None:
        item.priority_level = priority_level_update
        item.priority = priority_score_for_level(priority_level_update)
        changed = True
    elif priority_update is not None:
        item.priority = priority_update
        item.priority_level = priority_level_from_score(priority_update)
        changed = True
    if "start_date" in date_updates:
        item.start_date = date_updates["start_date"]
        changed = True
    if "due_date" in date_updates:
        parsed_due_date = date_updates["due_date"]
        item.due_date = parsed_due_date.isoformat() if parsed_due_date else None
        changed = True
    status_result = None
    if status_changed:
        try:
            # change_status commits status/history and all other fields updated above
            # together, including the target column position.
            status_result = collab_service.change_status(
                db, item, user["id"], target_status, evidence=payload.get("evidence"),
                position=position_update if "position" in payload else None,
            )
        except collab_service.TransitionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    elif changed:
        from services import declarative
        declarative.append_change(db, "task", str(item.id), user["id"], "update",
                                  payload={"id": item.id})
        db.commit()
    if changed or status_changed:
        db.refresh(item)
        if ("priority" in payload or "priority_level" in payload
                or "start_date" in date_updates or "due_date" in date_updates):
            collab_service.notify(
                db, item, "priority" if "priority" in payload else "date",
                actor=user["id"], action_required=False, body="字段变更",
            )
        if stage_changed and item.parent_id:
            children = db.query(WorkItem).filter(WorkItem.parent_id == item.parent_id).all()
            after = collab_service.child_stage_frontier(children)
            before_stage = stage_frontier_before["closed_stage"] if stage_frontier_before else None
            after_stage = after["closed_stage"]
            if after_stage is not None and (before_stage is None or after_stage > before_stage):
                parent = db.get(WorkItem, item.parent_id)
                if parent:
                    collab_service.queue_child_barrier_wakeup(db, parent)
    run = (collab_service.queue_auto_dispatch(db, item, user["id"])
           if status_changed and collab_service.should_attempt_auto_dispatch(
               "status", previous_status=previous_status) else None)
    if run:
        background_tasks.add_task(collab_service.execute_queued_task_run,
                                  run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(),
            "run": run.to_dict() if run else None,
            **(status_result or {})}


@router.delete("/{task_id}")
def delete_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    _delete_work_items(db, [item], user["id"])
    return Response(status_code=204)


@router.post("/{task_id}/status")
def change_task_status(task_id: int, payload: dict, request: Request, background_tasks: BackgroundTasks,
                       db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    _validate_expected_task_revision(payload, item)
    previous_status = item.status
    target_status = str(payload.get("status") or "")
    _validate_task_status(db, user, target_status)
    status_changed = target_status != previous_status
    position_update = (_validated_task_position(payload["position"])
                       if "position" in payload else None)
    previous_position = item.position
    if "position" in payload:
        item.position = position_update
    try:
        result = collab_service.change_status(
            db, item, user["id"], target_status,
            evidence=payload.get("evidence"),
            position=position_update if "position" in payload else None,
        )
    except collab_service.TransitionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not status_changed and "position" in payload and item.position != previous_position:
        db.commit()
        db.refresh(item)
    run = (collab_service.queue_auto_dispatch(db, item, user["id"])
           if collab_service.should_attempt_auto_dispatch("status", previous_status=previous_status)
           else None)
    if run:
        background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(), "run": run.to_dict() if run else None, **result}


@router.post("/{task_id}/assign")
def assign_task(task_id: int, payload: dict, request: Request, background_tasks: BackgroundTasks,
                db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    _validate_expected_task_revision(payload, item)
    raw_kind = payload.get("assignee_kind")
    raw_assignee_id = payload.get("assignee_id")
    if raw_kind is None and raw_assignee_id is None:
        if payload.get("start") is True:
            raise HTTPException(status_code=400, detail="取消指派不能同时开始运行")
        item = collab_service.unassign(db, item, user["id"])
        return {"ok": True, "task": item.to_dict(), "run": None}
    if not isinstance(raw_kind, str) or not isinstance(raw_assignee_id, (str, int)) or isinstance(raw_assignee_id, bool):
        raise HTTPException(status_code=400, detail="负责人类型和编号必须同时提供，或同时为空以取消指派")
    kind = raw_kind.strip()
    assignee_id = str(raw_assignee_id).strip()
    if not kind or not assignee_id:
        raise HTTPException(status_code=400, detail="负责人类型和编号必须同时提供，或同时为空以取消指派")
    previous_assignee = (item.assignee_kind, item.assignee_id)
    _validate_assignee(db, user, kind, assignee_id, item.team_id)
    legacy_squad_id = None
    if kind == "squad":
        from services import team_service as ts
        try:
            mapped_team = ts._squad(db, assignee_id)
        except ts.NotFound as exc:
            raise HTTPException(status_code=404, detail="小队不存在") from exc
        legacy_squad_id = mapped_team.legacy_squad_id
        kind, assignee_id = "team", str(mapped_team.id)
    # Reject an impossible explicit start before assign() commits history/notifications.
    if payload.get("start") is True:
        if kind == "member":
            raise HTTPException(status_code=400, detail="人类负责人不产生自动执行；请只登记指派")
        if not collab_service.task_status_allows_dispatch(db, item.workspace_id, item.status) or item.triage_state != "triaged":
            raise HTTPException(status_code=400, detail="任务需已受理、离开待开始且尚未完成或取消，并指派可运行的负责人")
        from types import SimpleNamespace
        candidate = SimpleNamespace(
            id=item.id, status=item.status, triage_state=item.triage_state,
            assignee_kind=kind, assignee_id=assignee_id,
            workspace_id=item.workspace_id,
        )
        decision = collab_service.resolve_auto_dispatch(db, candidate)
        if not decision["ready"]:
            reason = decision["reason"]
            detail = ("该 Agent 已归档或停用，未更改负责人" if reason == "agent_unavailable"
                      else "该负责人当前无法产生新的运行，请检查团队领导者或现有运行状态")
            raise HTTPException(status_code=400, detail=detail)
    assignee_changed = previous_assignee != (kind, assignee_id)
    if not assignee_changed and payload.get("start") is not True and kind != "team":
        return {"ok": True, "task": item.to_dict(), "run": None}
    if kind == "team":
        from services import team_service as ts
        try:
            team = db.query(Team).filter(Team.id == int(assignee_id)).first()
            if team is None:
                raise ts.NotFound("团队不存在")
            result = ts.assign_task_to_team(db, team, user["id"], item.id,
                                            workspace_id=item.workspace_id)
            if legacy_squad_id is not None:
                item.squad_id = legacy_squad_id
                db.commit()
        except (ValueError, ts.NotFound) as e:
            raise HTTPException(status_code=400, detail=str(e))
        db.refresh(item)
        run = (collab_service.queue_auto_dispatch(db, item, user["id"])
               if collab_service.should_attempt_auto_dispatch(
                   "assign", assignee_kind=kind, start=payload.get("start"),
                   assignee_changed=assignee_changed) else None)
        if payload.get("start") is True and not run:
            raise HTTPException(status_code=409, detail="派发条件刚刚变化，请重新预览并确认")
        if run:
            background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
        return {"ok": True, "task": item.to_dict(), **result, "run": run.to_dict() if run else None}
    try:
        item = collab_service.assign(
            db, item, user["id"], kind=kind, assignee_id=assignee_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # Accepted runnable assignments dispatch automatically; an explicit false parks the work.
    if not collab_service.should_attempt_auto_dispatch(
            "assign", assignee_kind=kind, start=payload.get("start"),
            assignee_changed=assignee_changed):
        return {"ok": True, "task": item.to_dict()}
    run = collab_service.queue_auto_dispatch(db, item, user["id"])
    if not run and payload.get("start") is True:
        raise HTTPException(status_code=400, detail="派发条件刚刚变化，任务需处于已受理的非终态并指派可运行的负责人")
    if run:
        background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(), "run": run.to_dict() if run else None}


@router.post("/{task_id}/triage")
def triage_task(task_id: int, payload: dict, request: Request, background_tasks: BackgroundTasks,
                db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    _validate_expected_task_revision(payload, item)
    state = payload.get("triage_state", "")
    if state not in TRIAGE_STATES:
        raise HTTPException(status_code=400, detail=f"triage_state 必须是 {sorted(TRIAGE_STATES)}")
    previous_triage_state = item.triage_state
    item.triage_state = state
    db.commit()
    run = (collab_service.queue_auto_dispatch(db, item, user["id"])
           if collab_service.should_attempt_auto_dispatch(
               "triage", triage_state=state,
               previous_triage_state=previous_triage_state) else None)
    if run:
        background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"ok": True, "task": item.to_dict(), "run": run.to_dict() if run else None}


def _quick_action_for_task(db: Session, user: dict, task_id: int,
                           action_id: int, *, require_actionable: bool,
                           lock_for_run: bool = False):
    item = _visible(db, user, task_id)
    action_query = db.query(QuickAction).filter_by(
        id=action_id, workspace_id=item.workspace_id, archived=False,
    )
    if lock_for_run:
        action_query = action_query.populate_existing().with_for_update()
    action = action_query.first()
    if action is None or (action.visibility == "private" and action.created_by != user["id"]):
        raise HTTPException(status_code=404, detail="快捷操作不存在")
    agent_query = db.query(Agent).filter_by(
        id=action.target_agent_id, workspace_id=item.workspace_id,
    )
    if lock_for_run:
        agent_query = agent_query.populate_existing().with_for_update()
    agent = agent_query.first()
    if (agent is None or agent.status in {"archived", "disabled"}
            or (action.visibility == "public" and agent.visibility != "public")):
        raise HTTPException(status_code=409, detail="快捷操作目标 Agent 已不可用")
    from services.team_service import can_invoke
    if not can_invoke(db, user, agent):
        raise HTTPException(status_code=404, detail="快捷操作不存在")
    team = None
    if item.team_id and str(item.team_id).isdigit():
        team = db.query(Team).filter(Team.id == int(item.team_id)).first()
        if (team is None or team.status != "active"
                or db.query(TeamAgentMember.id).filter_by(
                    team_id=team.id, agent_id=agent.id,
                ).first() is None):
            raise HTTPException(status_code=409, detail="快捷操作目标 Agent 不在当前活跃团队")
    if require_actionable:
        if item.archived_at is not None or item.status in {"done", "cancelled"}:
            raise HTTPException(status_code=409, detail="已归档或已结束的任务不能运行快捷操作")
        if item.triage_state != "triaged":
            raise HTTPException(status_code=409, detail="任务尚未完成分诊，不能运行快捷操作")
    return item, action, agent, team


@router.get("/{task_id}/quick-actions")
def list_task_quick_actions(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    rows = db.query(QuickAction).filter(
        QuickAction.workspace_id == item.workspace_id,
        QuickAction.archived.is_(False),
        ((QuickAction.visibility == "public") | (QuickAction.created_by == user["id"])),
    ).order_by(QuickAction.name.asc(), QuickAction.id.asc()).all()
    result = []
    for row in rows:
        try:
            _task, action, agent, _team = _quick_action_for_task(
                db, user, task_id, row.id, require_actionable=False,
            )
        except HTTPException:
            continue
        result.append({**action.to_dict(), "target_agent_name": agent.name})
    _finalize_task_read(db, user, task_id, request)
    return result


@router.post("/{task_id}/quick-actions/{action_id}/render")
def render_task_quick_action(task_id: int, action_id: int, request: Request,
                             db: Session = Depends(get_db)):
    user = _user(request)
    item, action, agent, _team = _quick_action_for_task(
        db, user, task_id, action_id, require_actionable=True,
    )
    # The prompt is intentionally literal: task data is supplied by the normal
    # comment-trigger context builder, never interpolated into user-authored text.
    return {"ok": True, "prompt": action.prompt,
            "action": {"id": action.id, "name": action.name},
            "task": {"id": item.id, "title": item.title},
            "target_agent": {"id": agent.id, "name": agent.name}}


@router.post("/{task_id}/quick-actions/{action_id}/run")
def run_task_quick_action(task_id: int, action_id: int, payload: dict,
                          request: Request, background_tasks: BackgroundTasks,
                          db: Session = Depends(get_db)):
    user = _user(request)
    item, action, agent, _team = _quick_action_for_task(
        db, user, task_id, action_id, require_actionable=True,
    )
    if set(payload) != {"idempotency_key"}:
        raise HTTPException(status_code=400, detail="仅接受 idempotency_key")
    key = payload.get("idempotency_key")
    if not isinstance(key, str) or not key.strip() or len(key) > 80:
        raise HTTPException(status_code=400, detail="idempotency_key 必填且最多 80 个字符")
    # Match the global lock order: caller/workspace/task grants first, then
    # quick-action and Agent rows. The credentials and task grants remain
    # locked through the comment transaction below.
    _finalize_task_read(db, user, task_id, request)
    # Repeat the callability check with row locks immediately before the first
    # durable side effect. A public Agent made private/disabled after the route's
    # initial read must not be able to admit a new quick-action comment/run.
    item, action, agent, _team = _quick_action_for_task(
        db, user, task_id, action_id, require_actionable=True, lock_for_run=True,
    )
    import hashlib
    digest = hashlib.sha256(
        f"{user['id']}:{task_id}:{action.id}:{key}".encode("utf-8"),
    ).hexdigest()
    source_run_id = f"qact-{digest[:64]}"
    try:
        result = collab_service.add_comment(
            db, item, user["id"], action.prompt,
            source_run_id=source_run_id, agent_mentions=[agent.id],
            quick_action_id=action.id,
        )
    except IntegrityError:
        # Concurrent retries race on the comment's unique source_run_id. Read
        # the winner and continue through the deterministic run ID below.
        db.rollback()
        comment = db.query(WorkItemComment).filter_by(source_run_id=source_run_id).first()
        if comment is None:
            raise
        result = {"ok": True, "comment": comment.to_dict(), "deduped": True}
    comment_id = int(result["comment"]["id"])
    # add_comment commits its own transaction. Reauthorize before committing
    # usage/status changes so a revoke that won that boundary cannot continue
    # a stale quick-action request.
    _finalize_task_read(db, user, task_id, request)
    if not result.get("deduped"):
        action.usage_count = int(action.usage_count or 0) + 1
        db.commit()
    if item.status == "in_review":
        _finalize_task_read(db, user, task_id, request)
        collab_service.change_status(db, item, user["id"], "in_progress")
    run_id = f"quick-action-{action.id}-{comment_id}-{agent.id}"
    # add_comment commits its own transaction, releasing the admission locks.
    # Reacquire them before inserting/coalescing the durable run so a revoke
    # that won that commit boundary cannot be followed by a stale run admission.
    _finalize_task_read(db, user, task_id, request)
    _quick_action_for_task(
        db, user, task_id, action_id, require_actionable=True, lock_for_run=True,
    )
    try:
        run, coalesced = collab_service.queue_comment_trigger_run(
            db, item, agent.id, run_id,
            summary=f"任务快捷操作：{action.name}", originator_id=user["id"],
            comment_id=comment_id,
        )
    except IntegrityError:
        # Concurrent retries can both pass the run_id lookup before either
        # inserts. The unique key elects one durable run; the loser returns it.
        db.rollback()
        run = db.query(WorkItemRun).filter_by(run_id=run_id).first()
        if run is None:
            raise
        coalesced = True
    if not coalesced:
        background_tasks.add_task(
            collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id,
        )
    return {"ok": True, "comment": result["comment"], "run": run.to_dict(),
            "deduped": bool(result.get("deduped")), "coalesced": coalesced}


@router.post("/{task_id}/comment-preview")
def preview_task_comment(task_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Read-only preview of comment targets using the same resolver as comment_task."""
    user = _user(request)
    item = _visible(db, user, task_id)
    if item.team_id and str(item.team_id).isdigit():
        team = db.query(Team).filter(Team.id == int(item.team_id)).first()
        if team and team.status == "archived":
            raise HTTPException(status_code=409, detail="团队已归档，历史可读但不能追加评论")
    body = (payload.get("body") or "").strip()
    if not body:
        raise HTTPException(status_code=400, detail="body 不能为空")
    raw_parent_id = payload.get("parent_id")
    parent_comment = None
    if raw_parent_id is not None:
        if isinstance(raw_parent_id, bool) or not str(raw_parent_id).isdigit() or int(raw_parent_id) <= 0:
            raise HTTPException(status_code=400, detail="parent_id 无效")
        parent_comment = db.query(WorkItemComment).filter_by(
            id=int(raw_parent_id), work_item_id=task_id,
        ).first()
        if parent_comment is None:
            raise HTTPException(status_code=404, detail="回复目标不存在")
    agent_mentions = payload.get("agent_mentions") or []
    if not isinstance(agent_mentions, list):
        raise HTTPException(status_code=400, detail="agent_mentions 必须是数组")
    blocked = []
    targets = _resolve_comment_agent_triggers(db, user, item, agent_mentions, parent_comment, body,
                                               blocked=blocked)
    return {
        "ok": True,
        "agents": [{"agent_id": agent.id, "name": agent.name,
                    "trigger": trigger, "would_queue": True,
                    "queue_action": ("coalesce" if collab_service.has_queued_comment_trigger_run(
                        db, item, agent.id) else "queue")}
                   for agent, trigger in targets],
        "reason": ("agent_comment_trigger" if targets else
                   "all_mention_suppresses_implicit_routes" if re.search(r"\[[^\]]+\]\(mention://all/all\)", body) and not agent_mentions else
                   "member_mention_suppresses_implicit_routes" if re.search(r"\[[^\]]+\]\(mention://member/[^)]+\)", body) and not agent_mentions else
                   "plain_top_level_comment_does_not_trigger" if parent_comment is None and not agent_mentions
                   else "no_eligible_agent"),
        "blocked": blocked,
        "reopens_task": bool(targets and item.status == "in_review"),
        "runtime_offline_policy": "queue",
    }


@router.post("/{task_id}/comment")
def comment_task(task_id: int, payload: dict, request: Request, background_tasks: BackgroundTasks,
                 db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    if item.team_id and str(item.team_id).isdigit():
        team = db.query(Team).filter(Team.id == int(item.team_id)).first()
        if team and team.status == "archived":
            raise HTTPException(status_code=409, detail="团队已归档，历史可读但不能追加评论")
    body = (payload.get("body") or "").strip()
    if not body:
        raise HTTPException(status_code=400, detail="body 不能为空")
    raw_parent_id = payload.get("parent_id")
    parent_comment = None
    parent_id = None
    if raw_parent_id is not None:
        if isinstance(raw_parent_id, bool) or not str(raw_parent_id).isdigit() or int(raw_parent_id) <= 0:
            raise HTTPException(status_code=400, detail="parent_id 无效")
        parent_id = int(raw_parent_id)
        parent_comment = db.query(WorkItemComment).filter_by(
            id=parent_id, work_item_id=task_id,
        ).first()
        if parent_comment is None:
            raise HTTPException(status_code=404, detail="回复目标不存在")
    mentions = [m for m in (payload.get("mentions") or []) if isinstance(m, str)]
    agent_mentions = payload.get("agent_mentions") or []
    if not isinstance(agent_mentions, list):
        raise HTTPException(status_code=400, detail="agent_mentions 必须是数组")
    raw_attachment_ids = payload.get("attachment_ids") or []
    if (not isinstance(raw_attachment_ids, list) or len(raw_attachment_ids) > 100
            or any(not isinstance(value, str) or not value.strip() for value in raw_attachment_ids)):
        raise HTTPException(status_code=400, detail="attachment_ids 必须是最多 100 个附件 ID 的数组")
    attachment_ids = list(dict.fromkeys(value.strip() for value in raw_attachment_ids))
    idem = str(payload.get("idempotency_key") or "").strip()
    if len(idem) > 80:
        raise HTTPException(status_code=400, detail="幂等键过长")
    source_key = None
    if idem:
        import hashlib
        source_key = "human-" + hashlib.sha256(f"{user['id']}:{task_id}:{idem}".encode()).hexdigest()
    # A direct reply to an Agent's comment is an explicit continuation request.
    # Top-level comments remain non-triggering to preserve AgentFlow's existing
    # collaboration rule; explicit @Agent mentions continue to take precedence.
    comment_targets = _resolve_comment_agent_triggers(db, user, item, agent_mentions, parent_comment, body)
    agents_to_run = [agent for agent, _trigger in comment_targets]
    reply_agent_ids = {agent.id for agent, trigger in comment_targets
                       if trigger in ("reply_to_agent", "thread_owner")}
    # Resolve targets before this point may take time. Revalidate and lock the
    # current caller, credential, workspace membership, and task grant through
    # add_comment's commit so a concurrent revocation is ordered with the write.
    _finalize_task_read(db, user, task_id, request)
    existing_comment = (db.query(WorkItemComment).filter_by(
        work_item_id=item.id, source_run_id=source_key,
    ).first() if source_key else None)
    attachment_replay_matches = False
    uploaded_attachments = []
    if existing_comment is not None:
        replay_attachment_ids = db.query(WorkItemCommentAttachment.id).filter_by(
            work_item_id=item.id, workspace_id=item.workspace_id,
            comment_id=existing_comment.id,
        ).all()
        attachment_replay_matches = {row[0] for row in replay_attachment_ids} == set(attachment_ids)
        if not attachment_replay_matches:
            raise HTTPException(status_code=409, detail="同一幂等键已用于不同评论附件")
    elif attachment_ids:
        uploaded_attachments = db.query(WorkItemCommentAttachment).filter(
            WorkItemCommentAttachment.id.in_(attachment_ids),
            WorkItemCommentAttachment.work_item_id == item.id,
            WorkItemCommentAttachment.workspace_id == item.workspace_id,
            WorkItemCommentAttachment.comment_id.is_(None),
            WorkItemCommentAttachment.uploader_id == user["id"],
        ).order_by(WorkItemCommentAttachment.id.asc()).with_for_update().all()
        if len(uploaded_attachments) != len(attachment_ids):
            raise HTTPException(status_code=409, detail="部分评论附件已绑定、已删除或不属于当前任务")
    result = collab_service.add_comment(db, item, user["id"], body, mentions,
                                        source_run_id=source_key, parent_id=parent_id,
                                        agent_mentions=[int(value) for value in set(agent_mentions)],
                                        commit=not bool(attachment_ids and not attachment_replay_matches))
    if attachment_ids:
        if result.get("deduped") and not attachment_replay_matches:
            db.rollback()
            raise HTTPException(status_code=409, detail="评论已存在，请重新加载后关联附件")
        if not result.get("deduped"):
            comment_id = int(result["comment"]["id"])
            linked = db.query(WorkItemCommentAttachment).filter(
                WorkItemCommentAttachment.id.in_(attachment_ids),
                WorkItemCommentAttachment.comment_id.is_(None),
            ).update({WorkItemCommentAttachment.comment_id: comment_id}, synchronize_session=False)
            if linked != len(attachment_ids):
                db.rollback()
                raise HTTPException(status_code=409, detail="评论附件绑定发生冲突，请重试")
            db.commit()
    comment_attachments = db.query(WorkItemCommentAttachment).filter_by(
        work_item_id=item.id, workspace_id=item.workspace_id,
        comment_id=int(result["comment"]["id"]),
    ).order_by(WorkItemCommentAttachment.created_at.asc(), WorkItemCommentAttachment.id.asc()).all()
    result["comment"]["attachments"] = [_comment_attachment_response(row) for row in comment_attachments]
    # A reply/mention is an explicit request to continue work. Tasks returned
    # to a human for review must be reopened before the queued worker claims
    # them; the worker intentionally refuses to execute in_review tasks.
    if agents_to_run and item.status == "in_review":
        collab_service.change_status(db, item, user["id"], "in_progress")
    runs = []
    for agent in agents_to_run:
        reply_trigger = agent.id in reply_agent_ids
        trigger = next(trigger for target, trigger in comment_targets if target.id == agent.id)
        run_prefix = ("mention" if trigger == "mention" else
                      "assignee-comment" if trigger == "assignee_fallback" else "reply")
        run_id = f"{run_prefix}-{result['comment']['id']}-{agent.id}"
        run, coalesced = collab_service.queue_comment_trigger_run(
            db, item, agent.id, run_id,
            summary=(f"回复 Agent 评论：{body[:1000]}" if reply_trigger else
                     f"负责人评论触发：{body[:1000]}" if trigger == "assignee_fallback" else
                     f"评论触发：{body[:1000]}"),
            originator_id=user["id"], comment_id=result["comment"]["id"],
        )
        if not coalesced:
            background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
        runs.append(run.to_dict())
    return {**result, "runs": runs}


def _cancel_comment_trigger_runs(db: Session, task_id: int, comment_id: int):
    item = db.query(WorkItem).filter_by(id=task_id).first()
    if item is None:
        return []
    return collab_service.remove_comment_input_from_runs(db, item, comment_id)


def _build_comment_source_context(db: Session, item: WorkItem, anchor: WorkItemComment, *,
                                 lock: bool = False) -> dict:
    """Capture the source task and the anchor's chronological comment boundary."""
    comments_query = db.query(WorkItemComment).filter_by(work_item_id=item.id).order_by(
        WorkItemComment.created_at.asc(), WorkItemComment.id.asc(),
    )
    if lock:
        comments_query = comments_query.with_for_update().populate_existing()
    comments = comments_query.all()
    by_id = {comment.id: comment for comment in comments}
    ancestors = []
    visited = set()
    current = anchor
    while current is not None:
        if current.id in visited or len(ancestors) >= 256:
            raise HTTPException(status_code=409, detail="评论线程结构无效或超过上下文限制")
        visited.add(current.id)
        ancestors.append(current)
        current = by_id.get(current.parent_id) if current.parent_id is not None else None
        if ancestors[-1].parent_id is not None and current is None:
            raise HTTPException(status_code=409, detail="评论线程的父评论不存在")
    root = ancestors[-1]
    boundary = (anchor.created_at, anchor.id)
    children = {}
    for comment in comments:
        if comment.parent_id is not None:
            children.setdefault(comment.parent_id, []).append(comment)
    included_ids = set()
    pending = [root]
    while pending:
        parent = pending.pop()
        if parent.id in included_ids or (parent.created_at, parent.id) > boundary:
            continue
        included_ids.add(parent.id)
        pending.extend(children.get(parent.id, []))
    if anchor.id not in included_ids or root.id not in included_ids:
        raise HTTPException(status_code=409, detail="无法构建评论来源上下文")
    comment_attachment_query = db.query(WorkItemCommentAttachment).filter(
        WorkItemCommentAttachment.work_item_id == item.id,
        WorkItemCommentAttachment.workspace_id == item.workspace_id,
        WorkItemCommentAttachment.comment_id.in_(included_ids),
    ).order_by(WorkItemCommentAttachment.created_at.asc(), WorkItemCommentAttachment.id.asc())
    if lock:
        comment_attachment_query = comment_attachment_query.with_for_update().populate_existing()
    comment_attachments = comment_attachment_query.all()
    attachments_by_comment: dict[int, list[dict]] = {}
    for attachment in comment_attachments:
        attachments_by_comment.setdefault(attachment.comment_id, []).append({
            "id": attachment.id, "filename": attachment.filename,
            "content_type": attachment.content_type, "size_bytes": attachment.size_bytes,
        })
    thread = []
    for comment in comments:
        if comment.id not in included_ids:
            continue
        thread.append({
            "id": comment.id,
            "parent_id": comment.parent_id,
            "author_kind": comment.author_kind,
            "author_id": comment.author_id,
            "body": "" if comment.deleted_at else comment.body,
            "created_at": comment.created_at.isoformat() if comment.created_at else None,
            "deleted": comment.deleted_at is not None,
            "attachments": attachments_by_comment.get(comment.id, []),
        })
    attachments_query = db.query(TaskAttachment).filter_by(
        work_item_id=item.id, workspace_id=item.workspace_id,
    ).order_by(TaskAttachment.created_at.asc(), TaskAttachment.id.asc())
    if lock:
        attachments_query = attachments_query.with_for_update().populate_existing()
    attachments = attachments_query.all()
    source_task = {
        "id": item.id,
        "title": item.title,
        "description": item.description or "",
        "project_id": item.project_id,
        "attachments": [{
            "id": attachment.id, "filename": attachment.filename,
            "content_type": attachment.content_type, "size_bytes": attachment.size_bytes,
        } for attachment in attachments],
    }
    snapshot = {
        "source_task": source_task,
        "comment_thread": thread,
        "anchor_comment_id": anchor.id,
    }
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    attachment_bytes = sum(row.size_bytes for row in attachments)
    comment_attachment_bytes = sum(row.size_bytes for row in comment_attachments)
    if (len(thread) > 256 or len(encoded) > 1 << 20
            or len(attachments) + len(comment_attachments) > 100
            or attachment_bytes + comment_attachment_bytes > 500 << 20):
        raise HTTPException(status_code=413, detail="评论来源上下文超过大小限制")
    digest = hashlib.sha256(encoded).hexdigest()
    return {**snapshot, "capture_token": f"sha256:{digest}:{item.id}"}


@router.post("/{task_id}/comments/{comment_id}/subtask-preview")
def preview_comment_subtask(task_id: int, comment_id: int, request: Request,
                            db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    anchor = db.query(WorkItemComment).filter_by(
        id=comment_id, work_item_id=item.id,
    ).first()
    if anchor is None or anchor.deleted_at is not None:
        raise HTTPException(status_code=404, detail="评论不存在")
    preview = _build_comment_source_context(db, item, anchor)
    _finalize_task_read(db, user, task_id, request)
    return preview


def _comment_source_context_detail(db: Session, user: dict, child: WorkItem,
                                  request: Request | None = None) -> dict | None:
    context = db.query(WorkItemSourceContext).filter_by(
        child_work_item_id=child.id, workspace_id=child.workspace_id,
    ).one_or_none()
    if context is None:
        return None
    try:
        raw_attachment_copies = json.loads(context.attachment_copies_json or "{}")
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="来源附件副本映射无法读取") from exc
    attachment_copies = {
        str(source_id): str(copy_id)
        for source_id, copy_id in raw_attachment_copies.items()
        if isinstance(source_id, str) and isinstance(copy_id, str)
    } if isinstance(raw_attachment_copies, dict) else {}
    can_retry_run = context.requester_id == user["id"]
    try:
        snapshot = json.loads(context.snapshot_json)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="来源快照无法读取") from exc

    source = db.query(WorkItem).filter_by(
        id=context.source_work_item_id, workspace_id=child.workspace_id,
    ).first()
    if source is None:
        return {
            "id": context.id, "state": context.state, "digest": context.digest,
            "snapshot": snapshot, "display_state": "deleted",
            "can_retry": can_retry_run,
            "attachment_copies": attachment_copies,
            "source_task_state": "deleted", "comment_thread_state": "unavailable",
            "change_reasons": ["source_task_deleted"],
            "change_details": {"changed_comment_ids": [], "changed_comments": [], "added_comment_ids": [],
                               "added_comments": [],
                               "removed_comment_ids": []},
            "current_source_task": None, "can_open_source": False,
        }
    try:
        _visible(db, user, source.id)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        return {
            "id": context.id, "state": context.state, "digest": context.digest,
            "snapshot": snapshot, "display_state": "unavailable",
            "can_retry": can_retry_run,
            "attachment_copies": attachment_copies,
            "source_task_state": "unavailable", "comment_thread_state": "unavailable",
            "change_reasons": [],
            "change_details": {"changed_comment_ids": [], "changed_comments": [], "added_comment_ids": [],
                               "added_comments": [],
                               "removed_comment_ids": []},
            "current_source_task": None, "can_open_source": False,
        }

    source_snapshot = snapshot.get("source_task") or {}
    reasons: list[str] = []
    source_task_state = "unchanged"
    if source_snapshot.get("title") != source.title:
        source_task_state = "changed"
        reasons.append("source_task_title")
    if source_snapshot.get("description", "") != (source.description or ""):
        source_task_state = "changed"
        reasons.append("source_task_description")

    current_task_attachments = db.query(TaskAttachment).filter_by(
        work_item_id=source.id, workspace_id=source.workspace_id,
    ).order_by(TaskAttachment.created_at.asc(), TaskAttachment.id.asc()).all()
    captured_task_attachments = source_snapshot.get("attachments") or []
    current_attachment_projection = [{
        "id": row.id, "filename": row.filename, "content_type": row.content_type,
        "size_bytes": row.size_bytes,
    } for row in current_task_attachments]
    captured_attachment_projection = [{
        "id": row.get("id"), "filename": row.get("filename"),
        "content_type": row.get("content_type"), "size_bytes": row.get("size_bytes"),
    } for row in captured_task_attachments]
    if captured_attachment_projection != current_attachment_projection:
        source_task_state = "changed"
        reasons.append("source_task_attachments")

    anchor = db.query(WorkItemComment).filter_by(
        id=context.source_comment_id, work_item_id=source.id,
    ).first()
    comment_thread_state = "unavailable"
    changed_comment_ids: list[int] = []
    changed_comments: list[dict] = []
    added_comment_ids: list[int] = []
    added_comments: list[dict] = []
    removed_comment_ids: list[int] = []
    anchor_deleted = anchor is None or anchor.deleted_at is not None
    if anchor is not None:
        current_snapshot = _build_comment_source_context(db, source, anchor)
        captured_comments = {
            int(row["id"]): row for row in snapshot.get("comment_thread", [])
            if isinstance(row, dict) and str(row.get("id", "")).isdigit()
        }
        current_comments = {
            int(row["id"]): row for row in current_snapshot["comment_thread"]
        }
        for comment_id in captured_comments.keys() | current_comments.keys():
            old = captured_comments.get(comment_id)
            new = current_comments.get(comment_id)
            if old is None:
                added_comment_ids.append(comment_id)
                added_comments.append({"id": comment_id, "body": new.get("body", "")})
            elif new is None:
                removed_comment_ids.append(comment_id)
            elif any(old.get(key) != new.get(key) for key in (
                    "parent_id", "author_kind", "author_id", "body", "deleted", "attachments")):
                changed_comment_ids.append(comment_id)
                changed_comments.append({
                    "id": comment_id,
                    "captured_body": old.get("body", ""),
                    "current_body": new.get("body", ""),
                    "deleted": bool(new.get("deleted")),
                    "captured_attachments": old.get("attachments", []),
                    "current_attachments": new.get("attachments", []),
                })
        if changed_comment_ids or added_comment_ids or removed_comment_ids:
            comment_thread_state = "changed"
            reasons.append("comment_thread")
        else:
            comment_thread_state = "unchanged"
    if anchor_deleted and "anchor_comment_deleted" not in reasons:
        reasons.append("anchor_comment_deleted")
        comment_thread_state = "changed"

    if source_task_state == "deleted":
        display_state = "deleted"
    elif source_task_state == "unavailable" or comment_thread_state == "unavailable":
        display_state = "unavailable"
    elif reasons:
        display_state = "changed"
    else:
        display_state = "unchanged"
    try:
        _finalize_task_read(db, user, source.id, request)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        display_state = "unavailable"
        source_task_state = "unavailable"
        comment_thread_state = "unavailable"
        reasons = []
        changed_comment_ids = []
        changed_comments = []
        added_comment_ids = []
        added_comments = []
        removed_comment_ids = []
        current_source_task = None
        can_open_source = False
    else:
        current_source_task = {
            "id": source.id, "title": source.title,
            "description": source.description or "",
        }
        can_open_source = not anchor_deleted
    return {
        "id": context.id, "state": context.state, "digest": context.digest,
        "snapshot": snapshot, "attachment_copies": attachment_copies,
        "can_retry": can_retry_run,
        "display_state": display_state,
        "source_task_state": source_task_state,
        "comment_thread_state": comment_thread_state,
        "change_reasons": reasons,
        "change_details": {
            "changed_comment_ids": sorted(changed_comment_ids),
            "changed_comments": changed_comments,
            "added_comment_ids": sorted(added_comment_ids),
            "added_comments": added_comments,
            "removed_comment_ids": sorted(removed_comment_ids),
        },
        "current_source_task": current_source_task,
        "can_open_source": can_open_source,
    }


@router.post("/{task_id}/comments/{comment_id}/subtasks", status_code=201)
def create_comment_subtask(task_id: int, comment_id: int, payload: dict, request: Request,
                           db: Session = Depends(get_db)):
    """Create a child task and persist exactly the comment context the caller previewed."""
    user = _user(request)
    parent = _visible_current(db, user, task_id)
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        raise HTTPException(status_code=400, detail="title 不能为空")
    if len(title.strip()) > 255:
        raise HTTPException(status_code=400, detail="title 不能超过 255 个字符")
    description = payload.get("description", "")
    if not isinstance(description, str):
        raise HTTPException(status_code=400, detail="description 必须是字符串")
    capture_token = payload.get("capture_token")
    if not isinstance(capture_token, str):
        raise HTTPException(status_code=400, detail="capture_token 必须是字符串")
    request_key = request.headers.get("Idempotency-Key")
    if request_key is not None and not re.fullmatch(r"[0-9a-f]{64}", request_key):
        raise HTTPException(status_code=400, detail="Idempotency-Key 必须是 64 位小写 SHA-256")
    request_digest = hashlib.sha256(json.dumps({
        "requester_id": user["id"], "workspace_id": parent.workspace_id,
        "source_work_item_id": parent.id, "source_comment_id": comment_id,
        "capture_token": capture_token, "title": title.strip(),
        "description": description,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    if request_key:
        existing = db.query(WorkItemSourceContext).filter_by(request_key=request_key).one_or_none()
        if existing is not None:
            if (existing.requester_id != user["id"]
                    or existing.source_work_item_id != parent.id
                    or existing.source_comment_id != comment_id
                    or existing.workspace_id != parent.workspace_id):
                raise HTTPException(status_code=409, detail="幂等键已用于其他评论来源请求")
            if existing.request_digest != request_digest:
                raise HTTPException(status_code=409, detail="幂等键已用于不同的子任务内容")
            child = _visible_current(db, user, existing.child_work_item_id)
            _finalize_task_read(db, user, child.id, request)
            return {"ok": True, "task": child.to_dict(), "idempotent_replay": True,
                    "source_context": {
                        "source_work_item_id": parent.id,
                        "source_comment_id": comment_id,
                        "digest": existing.digest,
                        "state": existing.state,
                    }}
    anchor = (db.query(WorkItemComment).filter_by(
        id=comment_id, work_item_id=parent.id,
    ).with_for_update().populate_existing().one_or_none())
    if anchor is None or anchor.deleted_at is not None:
        raise HTTPException(status_code=404, detail="评论不存在")

    preview = _build_comment_source_context(db, parent, anchor, lock=True)
    if capture_token != preview["capture_token"]:
        raise HTTPException(status_code=409, detail="评论来源已变化，请重新预览后创建")

    from services.task_attachments import clone_task_upload, new_attachment_id, task_upload_path
    from services.source_context_cleanup import (
        cleanup_clone_after_rollback, consume_clone_intents_for_attach,
        record_clone_intents,
    )
    source_attachments = db.query(TaskAttachment).filter_by(
        work_item_id=parent.id, workspace_id=parent.workspace_id,
    ).order_by(TaskAttachment.created_at.asc(), TaskAttachment.id.asc()).with_for_update().all()
    source_comment_ids = [row["id"] for row in preview["comment_thread"]]
    source_comment_attachments = db.query(WorkItemCommentAttachment).filter(
        WorkItemCommentAttachment.work_item_id == parent.id,
        WorkItemCommentAttachment.workspace_id == parent.workspace_id,
        WorkItemCommentAttachment.comment_id.in_(source_comment_ids),
    ).order_by(WorkItemCommentAttachment.created_at.asc(), WorkItemCommentAttachment.id.asc()).with_for_update().all()
    attachments_to_clone = [
        (row.id, row.workspace_id, row.work_item_id, row.file_path, row.filename, row.content_type)
        for row in [*source_attachments, *source_comment_attachments]
    ]
    clone_intent_ids: dict[str, int] = {}
    attachment_copies: dict[str, str] = {}

    _finalize_task_creation(
        db, user, request, project_id=parent.project_id, team_id=parent.team_id,
        parent_id=parent.id, assignee_kind=None, assignee_id=None,
    )
    snapshot = {key: value for key, value in preview.items() if key != "capture_token"}
    digest = capture_token.split(":", 2)[1]
    try:
        child = collab_service.create_item(
            db, creator=user["id"], title=title.strip(), description=description,
            project_id=parent.project_id, team_id=parent.team_id, parent_id=parent.id,
            workspace_id=parent.workspace_id, commit=False,
        )
        clone_plan = []
        for (source_attachment_id, source_workspace_id, source_task_id, source_path,
             filename, content_type) in attachments_to_clone:
            attachment_id = new_attachment_id()
            target_path = task_upload_path(child.workspace_id, child.id, attachment_id)
            clone_plan.append((source_attachment_id, attachment_id, target_path,
                               filename, content_type, source_workspace_id, source_task_id,
                               source_path))
        clone_intent_ids = record_clone_intents(
            child.workspace_id, child.id,
            [(attachment_id, target_path) for _source_id, attachment_id, target_path,
             _filename, _content_type, _source_workspace_id, _source_task_id,
             _source_path in clone_plan],
        )
        for (source_attachment_id, attachment_id, target_path, filename, content_type,
             source_workspace_id, source_task_id, source_path) in clone_plan:
            file_path, contents = clone_task_upload(
                source_workspace_id, source_task_id, source_path,
                child.workspace_id, child.id, attachment_id,
            )
            if os.path.abspath(file_path) != os.path.abspath(target_path):
                raise ValueError("来源附件克隆目标路径与清理意图不匹配")
            attachment_copies[str(source_attachment_id)] = attachment_id
            db.add(TaskAttachment(
                id=attachment_id, work_item_id=child.id, workspace_id=child.workspace_id,
                uploader_id=user["id"], filename=filename,
                content_type=content_type, size_bytes=len(contents),
                file_path=file_path,
            ))
        db.flush()
        db.add(WorkItemSourceContext(
            workspace_id=parent.workspace_id,
            source_work_item_id=parent.id,
            source_comment_id=anchor.id,
            child_work_item_id=child.id,
            requester_id=user["id"],
            digest=digest,
            snapshot_json=json.dumps(snapshot, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")),
            attachment_copies_json=json.dumps(attachment_copies, sort_keys=True),
            request_key=request_key,
            request_digest=request_digest if request_key else None,
            state="attached",
        ))
        consume_clone_intents_for_attach(
            db, list(clone_intent_ids.values()),
            workspace_id=child.workspace_id, work_item_id=child.id,
        )
        db.commit()
        db.refresh(child)
    except Exception as exc:
        db.rollback()
        for intent_id in clone_intent_ids.values():
            try:
                cleanup_clone_after_rollback(db, intent_id)
            except Exception:
                # The durable pending intent remains available to the sweeper.
                db.rollback()
        if isinstance(exc, IntegrityError) and request_key:
            db.rollback()
            existing = db.query(WorkItemSourceContext).filter_by(request_key=request_key).one_or_none()
            if (existing is not None
                    and existing.requester_id == user["id"]
                    and existing.source_work_item_id == parent.id
                    and existing.source_comment_id == comment_id
                    and existing.workspace_id == parent.workspace_id
                    and existing.request_digest == request_digest):
                child = _visible_current(db, user, existing.child_work_item_id)
                _finalize_task_read(db, user, child.id, request)
                return {"ok": True, "task": child.to_dict(), "idempotent_replay": True,
                        "source_context": {
                            "source_work_item_id": parent.id,
                            "source_comment_id": comment_id,
                            "digest": existing.digest,
                            "state": existing.state,
                        }}
            if existing is not None:
                raise HTTPException(status_code=409, detail="幂等键已用于不同的评论来源请求") from exc
        raise
    return {"ok": True, "task": child.to_dict(), "source_context": {
        "source_work_item_id": parent.id,
        "source_comment_id": anchor.id,
        "digest": digest,
        "state": "attached",
    }}


@router.put("/{task_id}/comments/{comment_id}")
def update_task_comment(task_id: int, comment_id: int, payload: dict, request: Request,
                        background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    comment = db.query(WorkItemComment).filter_by(id=comment_id, work_item_id=task_id).first()
    if comment is None or comment.deleted_at is not None:
        raise HTTPException(status_code=404, detail="评论不存在")
    if not (is_admin(user) or (comment.author_kind == "member" and comment.author_id == user["id"])):
        raise HTTPException(status_code=403, detail="只能编辑自己的评论")
    body = payload.get("body")
    if not isinstance(body, str) or not body.strip():
        raise HTTPException(status_code=400, detail="评论不能为空")
    body = body.strip()
    if len(body) > 4000:
        raise HTTPException(status_code=400, detail="评论长度不能超过 4000 字")
    expected_revision = payload.get("expected_revision")
    if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 1:
        raise HTTPException(status_code=400, detail="expected_revision 必须是正整数")
    if expected_revision != (comment.revision or 1):
        raise HTTPException(status_code=409, detail="评论已被其他操作修改，请刷新后重试")
    agent_mentions = payload.get("agent_mentions") or []
    if not isinstance(agent_mentions, list):
        raise HTTPException(status_code=400, detail="agent_mentions 必须是数组")
    if any(isinstance(value, bool) or not isinstance(value, (str, int)) for value in agent_mentions):
        raise HTTPException(status_code=400, detail="Agent 编号无效")
    # An edit keeps the comment in its original thread but recalculates wakeups.
    parent_comment = None
    if comment.parent_id:
        parent_comment = db.query(WorkItemComment).filter_by(
            id=comment.parent_id, work_item_id=task_id,
        ).first()
    targets = _resolve_comment_agent_triggers(db, user, item, agent_mentions, parent_comment, body)
    old_mentions = None
    if comment.agent_mentions_json is not None:
        try:
            old_mentions = sorted(int(value) for value in json.loads(comment.agent_mentions_json))
        except (TypeError, ValueError):
            old_mentions = []
    new_mentions = sorted({int(value) for value in agent_mentions})
    changed = body != comment.body or (old_mentions is not None and old_mentions != new_mentions)
    if not changed:
        _finalize_task_read(db, user, task_id, request)
        return {"ok": True, "comment": comment.to_dict(), "runs": []}
    if old_mentions is None and body == comment.body:
        # Legacy rows did not persist explicit targets; do not reinterpret an
        # unchanged body as an edit that should cancel and replay old work.
        _finalize_task_read(db, user, task_id, request)
        comment.agent_mentions_json = json.dumps(new_mentions, separators=(",", ":"))
        from services import declarative
        declarative.append_change(db, "task", str(task_id), user["id"], "update",
                                  payload={"id": task_id})
        db.commit()
        db.refresh(comment)
        return {"ok": True, "comment": comment.to_dict(), "runs": []}
    from sqlalchemy import update
    _finalize_task_read(db, user, task_id, request)
    now = collab_service._now()
    next_revision = (comment.revision or 1) + 1
    updated = db.execute(update(WorkItemComment).where(
        WorkItemComment.id == comment.id,
        WorkItemComment.work_item_id == task_id,
        WorkItemComment.revision == (comment.revision or 1),
        WorkItemComment.deleted_at.is_(None),
    ).values(body=body, revision=next_revision, agent_mentions_json=json.dumps(
        new_mentions, separators=(",", ":")), updated_at=now))
    if updated.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="评论已被其他操作修改，请刷新后重试")
    from services import declarative
    declarative.append_change(db, "task", str(task_id), user["id"], "update",
                              payload={"id": task_id})
    replay_runs = _cancel_comment_trigger_runs(db, task_id, comment_id)
    if targets and item.status == "in_review":
        collab_service.change_status(db, item, user["id"], "in_progress")
    db.commit()
    db.refresh(comment)
    runs = []
    for replay in replay_runs:
        background_tasks.add_task(collab_service.execute_queued_task_run,
                                  replay.run_id, replay.work_item_id, replay.agent_id)
    for agent, trigger in targets:
        prefix = ("mention" if trigger == "mention" else
                  "assignee-comment" if trigger == "assignee_fallback" else "reply")
        run, coalesced = collab_service.queue_comment_trigger_run(
            db, item, agent.id, f"{prefix}-{comment.id}-r{next_revision}-{agent.id}",
            summary=f"评论编辑触发：{body[:1000]}", originator_id=user["id"],
            comment_id=comment.id,
        )
        if not coalesced:
            background_tasks.add_task(collab_service.execute_queued_task_run,
                                      run.run_id, run.work_item_id, run.agent_id)
        runs.append(run.to_dict())
    return {"ok": True, "comment": comment.to_dict(), "runs": runs}


@router.get("/{task_id}/reactions")
def list_task_reactions(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    rows = db.query(WorkItemReaction).filter_by(work_item_id=task_id).order_by(
        WorkItemReaction.id.asc(),
    ).all()
    _finalize_task_read(db, user, task_id, request)
    return {"reactions": [row.to_dict() for row in rows]}


@router.post("/{task_id}/reactions", status_code=201)
def add_task_reaction(task_id: int, payload: dict, request: Request,
                      db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    emoji = payload.get("emoji") if isinstance(payload, dict) else None
    if not isinstance(emoji, str) or not emoji.strip() or len(emoji.strip()) > 32:
        raise HTTPException(status_code=400, detail="emoji 必须是 1 到 32 个字符")
    emoji = emoji.strip()
    reaction = db.query(WorkItemReaction).filter_by(
        work_item_id=task_id, actor_type="member", actor_id=user["id"], emoji=emoji,
    ).first()
    _finalize_task_read(db, user, task_id, request)
    if reaction is None:
        reaction = WorkItemReaction(
            work_item_id=task_id, actor_type="member", actor_id=user["id"], emoji=emoji,
        )
        db.add(reaction)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            reaction = db.query(WorkItemReaction).filter_by(
                work_item_id=task_id, actor_type="member", actor_id=user["id"], emoji=emoji,
            ).first()
            if reaction is None:
                raise HTTPException(status_code=409, detail="任务回应状态已变化，请刷新后重试")
    db.refresh(reaction)
    return reaction.to_dict()


@router.delete("/{task_id}/reactions")
def remove_task_reaction(task_id: int, payload: dict, request: Request,
                         db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    emoji = payload.get("emoji") if isinstance(payload, dict) else None
    if not isinstance(emoji, str) or not emoji.strip() or len(emoji.strip()) > 32:
        raise HTTPException(status_code=400, detail="emoji 必须是 1 到 32 个字符")
    reaction = db.query(WorkItemReaction).filter_by(
        work_item_id=task_id, actor_type="member", actor_id=user["id"], emoji=emoji.strip(),
    ).first()
    _finalize_task_read(db, user, task_id, request)
    if reaction is not None:
        db.delete(reaction)
        db.commit()
    return {"ok": True, "removed": reaction is not None}


@router.post("/{task_id}/comments/{comment_id}/reactions", status_code=201)
def add_task_comment_reaction(task_id: int, comment_id: int, payload: dict,
                              request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    comment = db.query(WorkItemComment).filter_by(
        id=comment_id, work_item_id=task_id,
    ).first()
    if comment is None or comment.deleted_at is not None:
        raise HTTPException(status_code=404, detail="评论不存在")
    emoji = payload.get("emoji") if isinstance(payload, dict) else None
    if not isinstance(emoji, str) or not emoji.strip() or len(emoji.strip()) > 32:
        raise HTTPException(status_code=400, detail="emoji 必须是 1 到 32 个字符")
    emoji = emoji.strip()
    reaction = db.query(WorkItemCommentReaction).filter_by(
        comment_id=comment_id, actor_id=user["id"], emoji=emoji,
    ).first()
    _finalize_task_read(db, user, task_id, request)
    if reaction is None:
        reaction = WorkItemCommentReaction(comment_id=comment_id, actor_id=user["id"], emoji=emoji)
        db.add(reaction)
        try:
            db.commit()
        except IntegrityError:
            # Concurrent duplicate requests are equivalent to one successful add.
            db.rollback()
            reaction = db.query(WorkItemCommentReaction).filter_by(
                comment_id=comment_id, actor_id=user["id"], emoji=emoji,
            ).first()
            if reaction is None:
                raise HTTPException(status_code=409, detail="评论回应状态已变化，请刷新后重试")
    db.refresh(reaction)
    return reaction.to_dict()


@router.delete("/{task_id}/comments/{comment_id}/reactions")
def remove_task_comment_reaction(task_id: int, comment_id: int, payload: dict,
                                request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    comment = db.query(WorkItemComment).filter_by(
        id=comment_id, work_item_id=task_id,
    ).first()
    if comment is None or comment.deleted_at is not None:
        raise HTTPException(status_code=404, detail="评论不存在")
    emoji = payload.get("emoji") if isinstance(payload, dict) else None
    if not isinstance(emoji, str) or not emoji.strip() or len(emoji.strip()) > 32:
        raise HTTPException(status_code=400, detail="emoji 必须是 1 到 32 个字符")
    reaction = db.query(WorkItemCommentReaction).filter_by(
        comment_id=comment_id, actor_id=user["id"], emoji=emoji.strip(),
    ).first()
    if reaction is None:
        raise HTTPException(status_code=404, detail="你的回应不存在")
    _finalize_task_read(db, user, task_id, request)
    db.delete(reaction)
    db.commit()
    return {"ok": True}


@router.delete("/{task_id}/comments/{comment_id}")
def delete_task_comment(task_id: int, comment_id: int, request: Request,
                        background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    comment = db.query(WorkItemComment).filter_by(id=comment_id, work_item_id=task_id).first()
    if comment is None or comment.deleted_at is not None:
        raise HTTPException(status_code=404, detail="评论不存在")
    if not (is_admin(user) or (comment.author_kind == "member" and comment.author_id == user["id"])):
        raise HTTPException(status_code=403, detail="只能删除自己的评论")
    _finalize_task_read(db, user, task_id, request)
    now = collab_service._now()
    comment.body = ""
    comment.deleted_at = now
    comment.updated_at = now
    comment.revision = (comment.revision or 1) + 1
    comment.agent_mentions_json = "[]"
    db.query(WorkItemCommentReaction).filter_by(comment_id=comment_id).delete(synchronize_session=False)
    comment_attachments = db.query(WorkItemCommentAttachment).filter_by(
        work_item_id=task_id, comment_id=comment_id,
    ).with_for_update().all()
    if comment_attachments:
        from services.task_attachments import enqueue_cleanup
        enqueue_cleanup(db, [(row.workspace_id, row.work_item_id, row.file_path)
                             for row in comment_attachments])
        for attachment in comment_attachments:
            db.delete(attachment)
    replay_runs = _cancel_comment_trigger_runs(db, task_id, comment_id)
    for replay in replay_runs:
        background_tasks.add_task(collab_service.execute_queued_task_run,
                                  replay.run_id, replay.work_item_id, replay.agent_id)
    from services import declarative
    declarative.append_change(db, "task", str(task_id), user["id"], "update",
                              payload={"id": task_id})
    db.commit()
    db.refresh(comment)
    return {"ok": True, "comment": comment.to_dict()}


@router.get("/{task_id}/comments")
def list_task_comments(task_id: int, request: Request, limit: int = Query(default=30, ge=1, le=100),
                       offset: int = Query(default=0, ge=0), db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    q = db.query(WorkItemComment).filter(WorkItemComment.work_item_id == task_id)
    total = q.count()
    rows = q.order_by(WorkItemComment.id.desc()).offset(offset).limit(limit).all()
    ordered_rows = list(reversed(rows))
    reactions_by_comment: dict[int, dict[str, list[str]]] = {}
    attachments_by_comment: dict[int, list[WorkItemCommentAttachment]] = {}
    if ordered_rows:
        reactions = db.query(WorkItemCommentReaction).filter(
            WorkItemCommentReaction.comment_id.in_([row.id for row in ordered_rows]),
        ).order_by(WorkItemCommentReaction.id.asc()).all()
        for reaction in reactions:
            reactions_by_comment.setdefault(reaction.comment_id, {}).setdefault(reaction.emoji, []).append(reaction.actor_id)
        attachments = db.query(WorkItemCommentAttachment).filter(
            WorkItemCommentAttachment.work_item_id == task_id,
            WorkItemCommentAttachment.workspace_id == user.get("workspace_id"),
            WorkItemCommentAttachment.comment_id.in_([row.id for row in ordered_rows]),
        ).order_by(WorkItemCommentAttachment.created_at.asc(), WorkItemCommentAttachment.id.asc()).all()
        for attachment in attachments:
            attachments_by_comment.setdefault(attachment.comment_id, []).append(attachment)
    comments = []
    for row in ordered_rows:
        data = row.to_dict()
        data["reactions"] = [
            {"emoji": emoji, "count": len(actors), "reacted_by_me": user["id"] in actors,
             "actors": actors}
            for emoji, actors in sorted(reactions_by_comment.get(row.id, {}).items())
        ]
        data["attachments"] = [
            _comment_attachment_response(attachment)
            for attachment in attachments_by_comment.get(row.id, [])
        ]
        comments.append(data)
    _finalize_task_read(db, user, task_id, request)
    return {"comments": comments, "total": total,
            "limit": limit, "offset": offset}


@router.get("/{task_id}/timeline")
def list_task_timeline(task_id: int, request: Request,
                       limit: int = Query(default=50, ge=1, le=100),
                       offset: int = Query(default=0, ge=0), db: Session = Depends(get_db)):
    """Merge persisted task status, comments, runs, and public execution events.

    Assignment changes do not currently have a durable history source, so this
    feed does not synthesize assignment activity from the task's current value.
    """
    user = _user(request)
    _visible(db, user, task_id)
    prefix = offset + limit

    status_query = db.query(WorkItemStatusEvent).filter_by(work_item_id=task_id)
    comment_query = db.query(WorkItemComment).filter_by(work_item_id=task_id)
    run_query = db.query(WorkItemRun).filter_by(work_item_id=task_id)
    execution_query = db.query(ExecutionEvent, WorkItemRun.agent_id).join(
        WorkItemRun, WorkItemRun.run_id == ExecutionEvent.run_id,
    ).filter(
        WorkItemRun.work_item_id == task_id,
        ExecutionEvent.event_type != "workspace_checkpoint",
    )

    total = (status_query.count() + comment_query.count() + run_query.count()
             + execution_query.count())
    events = []

    def actor_kind(actor_id: str | None) -> str | None:
        if not actor_id:
            return None
        if actor_id.startswith("agent:"):
            return "agent"
        if actor_id == "system":
            return "system"
        return "member"

    def append(event_id: str, event_type: str, occurred_at, actor_id: str | None,
               data: dict, actor_type: str | None = None):
        if occurred_at is None:
            return
        events.append({
            "id": event_id,
            "type": event_type,
            "occurred_at": occurred_at.isoformat(),
            "actor": ({"kind": actor_type or actor_kind(actor_id), "id": actor_id}
                      if actor_id else None),
            "data": data,
            "_order": (occurred_at, event_id),
        })

    for row in status_query.order_by(
            WorkItemStatusEvent.created_at.asc(), WorkItemStatusEvent.id.asc()
    ).limit(prefix).all():
        append(f"status:{row.id}", "status", row.created_at, row.actor_id,
               {"from_status": row.from_status, "to_status": row.to_status})

    for row in comment_query.order_by(
            WorkItemComment.created_at.asc(), WorkItemComment.id.asc()
    ).limit(prefix).all():
        append(f"comment:{row.id}", "comment", row.created_at, row.author_id,
               row.to_dict(), row.author_kind)

    run_time = func.coalesce(WorkItemRun.finished_at, WorkItemRun.started_at, WorkItemRun.created_at)
    for row in run_query.order_by(run_time.asc(), WorkItemRun.id.asc()).limit(prefix).all():
        # A run row stores one durable lifecycle snapshot. started_at and
        # finished_at remain in the payload; do not invent missing transitions.
        append(f"run:{row.id}", "run", row.finished_at or row.started_at or row.created_at,
               str(row.agent_id) if row.agent_id is not None else row.originator_id,
               row.to_dict(), "agent" if row.agent_id is not None else None)

    for row, agent_id in execution_query.order_by(
            ExecutionEvent.created_at.asc(), ExecutionEvent.id.asc()
    ).limit(prefix).all():
        payload = row.to_dict().get("data", {})
        execution_data = {
            "run_id": row.run_id,
            "sequence": row.sequence,
            "event_type": row.event_type,
        }
        if isinstance(payload, dict):
            execution_data.update(payload)
        append(f"execution:{row.id}", "execution", row.created_at,
               str(agent_id) if agent_id is not None else None,
               execution_data, "agent" if agent_id is not None else None)

    events.sort(key=lambda event: event["_order"])
    page = events[offset:prefix]
    for event in page:
        event.pop("_order", None)
    _finalize_task_read(db, user, task_id, request)
    return {"events": page, "total": total, "limit": limit, "offset": offset,
            "has_more": offset + len(page) < total}


@router.get("/{task_id}/runs")
def list_runs(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    rows = db.query(WorkItemRun).filter(
        WorkItemRun.work_item_id == task_id
    ).order_by(WorkItemRun.id.desc()).all()
    _finalize_task_read(db, user, task_id, request)
    return {"runs": [r.to_dict() for r in rows], "total": len(rows)}


@router.get("/{task_id}/runs/{run_pk}/messages")
def task_run_messages(task_id: int, run_pk: int, request: Request, db: Session = Depends(get_db)):
    """按任务可见权限读取对应运行的对话；旧运行没有关联时只提供摘要。"""
    user = _user(request)
    item = _visible(db, user, task_id)
    run = db.query(WorkItemRun).filter_by(id=run_pk, work_item_id=task_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="运行不存在")
    if not run.conversation_id:
        _finalize_task_read(db, user, task_id, request)
        return {"messages": [], "available": False}
    conversation = db.query(Conversation).filter_by(
        id=run.conversation_id, channel_type="task", workspace_id=item.workspace_id,
    ).first()
    project_mismatch = bool(
        run.project_snapshot_recorded
        and conversation is not None
        and conversation.project_id != run.project_id_snapshot
    )
    if (conversation is None or conversation.agent_id != run.agent_id or project_mismatch):
        _finalize_task_read(db, user, task_id, request)
        return {"messages": [], "available": False}
    messages = db.query(Message).filter_by(conversation_id=conversation.id).order_by(Message.id.asc()).limit(200).all()
    _finalize_task_read(db, user, task_id, request)
    return {"messages": [message.to_dict() for message in messages], "available": True}


@router.get("/{task_id}/runs/{run_pk}/events")
def task_run_events(task_id: int, run_pk: int, request: Request,
                    after_id: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
                    db: Session = Depends(get_db)):
    """Read ordered remote progress only through the task's existing visibility gate."""
    user = _user(request)
    _visible(db, user, task_id)
    run = db.query(WorkItemRun).filter_by(id=run_pk, work_item_id=task_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="运行不存在")
    query = db.query(ExecutionEvent).filter(
        ExecutionEvent.run_id == run.run_id, ExecutionEvent.id > after_id,
        ExecutionEvent.event_type != "workspace_checkpoint",
    )
    total = db.query(ExecutionEvent.id).filter(
        ExecutionEvent.run_id == run.run_id,
        ExecutionEvent.event_type != "workspace_checkpoint",
    ).count()
    rows = query.order_by(ExecutionEvent.id.asc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    _finalize_task_read(db, user, task_id, request)
    return {"events": [row.to_dict() for row in rows], "total": total,
            "has_more": has_more, "next_after_id": rows[-1].id if rows else after_id}


@router.get("/{task_id}/runs/{run_pk}/diff.patch")
def task_run_diff(task_id: int, run_pk: int, request: Request, db: Session = Depends(get_db)):
    """Download the bounded patch only through the task's existing visibility gate."""
    user = _user(request)
    _visible(db, user, task_id)
    run = db.query(WorkItemRun).filter_by(id=run_pk, work_item_id=task_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="运行不存在")
    chunks = db.query(ExecutionEvent).filter_by(
        run_id=run.run_id, event_type="workspace_diff",
    ).order_by(ExecutionEvent.sequence.asc()).all()
    if not chunks:
        raise HTTPException(status_code=404, detail="该运行没有代码差异")
    import json
    diff = []
    for row in chunks:
        try:
            payload = json.loads(row.payload_json or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(payload.get("text"), str):
            diff.append(payload["text"])
    content = "".join(diff)
    if not content:
        raise HTTPException(status_code=404, detail="该运行没有代码差异")
    _finalize_task_read(db, user, task_id, request)
    return Response(content=content, media_type="text/x-diff",
                     headers={"Content-Disposition": f'attachment; filename="task-{task_id}-run-{run_pk}.patch"',
                              "Cache-Control": "private, no-store"})


@router.post("/{task_id}/runs/{run_pk}/stop")
def stop_task_run(task_id: int, run_pk: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _require_task_manager(db, user, item)
    item = _finalize_task_mutation(db, user, task_id, request)
    run = db.query(WorkItemRun).filter_by(id=run_pk, work_item_id=task_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="运行不存在")
    return {"run": collab_service.cancel_task_run(db, run).to_dict()}


@router.post("/{task_id}/runs/{run_pk}/retry")
def retry_task_run(task_id: int, run_pk: int, request: Request,
                    background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = _user(request)
    item = _finalize_task_retry_mutation(db, user, task_id, request)
    previous = db.query(WorkItemRun).filter_by(id=run_pk, work_item_id=task_id).first()
    if not previous:
        raise HTTPException(status_code=404, detail="运行不存在")
    if not previous.agent_id:
        raise HTTPException(status_code=400, detail="运行未关联 Agent")
    _validate_assignee(db, user, "agent", str(previous.agent_id), item.team_id)
    try:
        run = collab_service.retry_task_run(db, item, previous, user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    background_tasks.add_task(collab_service.execute_queued_task_run, run.run_id, run.work_item_id, run.agent_id)
    return {"run": run.to_dict()}


@router.post("/{task_id}/runs")
def register_run(task_id: int, payload: dict, request: Request,
                 db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    # 运行记录只由服务端调度器创建；外部请求不能伪造执行结果或任意 Agent 运行。
    raise HTTPException(status_code=403, detail="运行记录由服务端调度器创建")


@router.post("/{task_id}/subscribe")
def subscribe_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _finalize_task_read(db, user, task_id, request)
    collab_service.subscribe(db, item, user["id"], source="commenter")
    return {"ok": True}


@router.post("/{task_id}/unsubscribe")
def unsubscribe_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    _finalize_task_read(db, user, task_id, request)
    ok = collab_service.unsubscribe(db, item, user["id"])
    return {"ok": ok}


@router.post("/{task_id}/pin")
def pin_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    workspace_id = int(user.get("workspace_id") or item.workspace_id or 1)
    existing = db.query(WorkItemPin).filter_by(
        workspace_id=workspace_id, user_id=user["id"], work_item_id=task_id,
    ).first()
    if existing is None:
        existing = WorkItemPin(
            workspace_id=workspace_id,
            user_id=user["id"],
            work_item_id=task_id,
            created_at=utcnow(),
        )
        db.add(existing)
        db.commit()
        db.refresh(existing)
    return {"ok": True, "pinned": True, "pin": existing.to_dict()}


@router.delete("/{task_id}/pin")
def unpin_task(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    workspace_id = int(user.get("workspace_id") or item.workspace_id or 1)
    db.query(WorkItemPin).filter_by(
        workspace_id=workspace_id, user_id=user["id"], work_item_id=task_id,
    ).delete(synchronize_session=False)
    db.commit()
    return {"ok": True, "pinned": False}


@router.post("/{task_id}/comments/{comment_id}/resolve")
def resolve_task_comment(task_id: int, comment_id: int, payload: dict | None = None,
                         request: Request = None, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    comment = db.query(WorkItemComment).filter_by(id=comment_id, work_item_id=task_id).first()
    if comment is None or comment.deleted_at is not None:
        raise HTTPException(status_code=404, detail="评论不存在")
    resolved = True if not isinstance(payload, dict) or "resolved" not in payload else bool(payload.get("resolved"))
    if resolved:
        comment.resolved_at = utcnow()
        comment.resolved_by = user["id"]
    else:
        comment.resolved_at = None
        comment.resolved_by = None
    from services import declarative
    declarative.append_change(db, "task", str(task_id), user["id"], "update", payload={"id": task_id})
    db.commit()
    db.refresh(comment)
    return {"ok": True, "comment": comment.to_dict()}


@router.get("/{task_id}/pull-requests")
def list_task_pull_requests(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    rows = db.query(WorkItemPullRequest).filter_by(work_item_id=task_id).order_by(
        WorkItemPullRequest.id.desc(),
    ).all()
    _finalize_task_read(db, user, task_id, request)
    return {"pull_requests": [row.to_dict() for row in rows]}


@router.post("/{task_id}/pull-requests", status_code=201)
def create_task_pull_request(task_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体格式无效")
    url = str(payload.get("url") or "").strip()
    title = str(payload.get("title") or "").strip()
    if not url or not re.match(r"^https?://", url, re.IGNORECASE):
        raise HTTPException(status_code=400, detail="PR 链接必须是有效的 http(s) 地址")
    if not title:
        title = url.rstrip("/").split("/")[-1][:120] or "关联代码变更"
    state = str(payload.get("state") or "open").strip().lower()
    if state not in ("open", "merged", "closed", "draft"):
        state = "open"
    pr_number = payload.get("pr_number")
    if pr_number is not None and pr_number != "":
        try:
            pr_number = int(pr_number)
        except (TypeError, ValueError):
            pr_number = None
    else:
        match = re.search(r"/(?:pull|merge_requests)/(\d+)", url)
        pr_number = int(match.group(1)) if match else None
    now = utcnow()
    row = WorkItemPullRequest(
        workspace_id=int(user.get("workspace_id") or item.workspace_id or 1),
        work_item_id=task_id,
        provider=str(payload.get("provider") or ("gitlab" if "merge_requests" in url else "github"))[:32],
        repo=str(payload.get("repo") or "")[:160],
        pr_number=pr_number,
        title=title[:255],
        url=url[:512],
        branch=str(payload.get("branch") or "")[:160],
        state=state,
        author=str(payload.get("author") or user.get("name") or user["id"])[:80],
        created_by=user["id"],
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    from services import declarative
    declarative.append_change(db, "task", str(task_id), user["id"], "update", payload={"id": task_id})
    db.commit()
    db.refresh(row)
    return {"ok": True, "pull_request": row.to_dict()}


@router.delete("/{task_id}/pull-requests/{pr_id}", status_code=204)
def delete_task_pull_request(task_id: int, pr_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    item = _visible(db, user, task_id)
    row = db.query(WorkItemPullRequest).filter_by(id=pr_id, work_item_id=task_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="关联 PR 不存在")
    if not is_admin(user) and row.created_by != user["id"] and item.creator_id != user["id"]:
        raise HTTPException(status_code=403, detail="无权移除此关联 PR")
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.get("/{task_id}/usage-summary")
def get_task_usage_summary(task_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, task_id)
    runs = db.query(WorkItemRun).filter_by(work_item_id=task_id).order_by(WorkItemRun.id.asc()).all()
    total_input = 0
    total_output = 0
    total_cache_read = 0
    total_cache_write = 0
    total_cost_ticks = 0
    reported_runs = 0
    by_model: dict[str, dict] = {}
    for run in runs:
        has_usage = any(
            getattr(run, col) is not None
            for col in ("usage_input_tokens", "usage_output_tokens", "usage_cache_read_tokens", "usage_cache_write_tokens", "usage_cost_usd_ticks")
        )
        if not has_usage:
            continue
        reported_runs += 1
        inp = int(run.usage_input_tokens or 0)
        out = int(run.usage_output_tokens or 0)
        cr = int(run.usage_cache_read_tokens or 0)
        cw = int(run.usage_cache_write_tokens or 0)
        ticks = int(run.usage_cost_usd_ticks or 0)
        total_input += inp
        total_output += out
        total_cache_read += cr
        total_cache_write += cw
        total_cost_ticks += ticks
        model_key = f"{run.usage_provider or 'unknown'}:{run.usage_model or 'default'}"
        bucket = by_model.setdefault(model_key, {
            "provider": run.usage_provider or "unknown",
            "model": run.usage_model or "default",
            "runs": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "cost_usd_ticks": 0,
        })
        bucket["runs"] += 1
        bucket["input_tokens"] += inp
        bucket["output_tokens"] += out
        bucket["cache_read_tokens"] += cr
        bucket["cache_write_tokens"] += cw
        bucket["cost_usd_ticks"] += ticks
    denom = total_input + total_cache_read
    cache_hit_ratio = round(total_cache_read / denom, 4) if denom > 0 else 0.0
    _finalize_task_read(db, user, task_id, request)
    return {
        "task_id": task_id,
        "total_runs": len(runs),
        "reported_runs": reported_runs,
        "input_tokens": total_input,
        "output_tokens": total_output,
        "cache_read_tokens": total_cache_read,
        "cache_write_tokens": total_cache_write,
        "total_tokens": total_input + total_output + total_cache_read + total_cache_write,
        "cache_hit_ratio": cache_hit_ratio,
        "cost_usd_ticks": total_cost_ticks,
        "cost_usd": round(total_cost_ticks / 1_000_000, 6),
        "by_model": list(by_model.values()),
    }
