"""Validation and authorization helpers for task labels and custom properties."""
from __future__ import annotations

import datetime
import json
import math
import re
import uuid
from urllib.parse import urlparse

from sqlalchemy import Integer, and_, case, cast, exists, func, not_, or_, select, false
from sqlalchemy.dialects.mysql import DOUBLE, JSON
from sqlalchemy.orm import Session

from auth import is_admin
from models.agent import Agent
from models.collab import WorkItem
from models.project import Project, ProjectMember
from models.teams import Team, TeamMember
from models.task_metadata import TaskLabel, TaskPropertyDefinition, WorkItemPropertyValue


PROPERTY_TYPES = frozenset({
    "text", "number", "select", "multi_select", "date", "checkbox", "url",
    "actor", "multi_actor",
})
RESERVED_PROPERTY_NAMES = frozenset({
    "status", "priority", "assignee", "project", "parent", "stage", "label", "labels",
    "start_date", "due_date", "title", "description", "creator", "created_at", "updated_at",
    "metadata", "properties",
})
MAX_ACTIVE_PROPERTIES = 20
MAX_OPTIONS = 50
MAX_TEXT_VALUE = 2000
MAX_ACTORS = 20
MAX_PROPERTY_FILTER_DEFINITIONS = 20
MAX_PROPERTY_FILTER_VALUES = 50
MAX_PROPERTY_FILTER_ALTERNATIVES = 256
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
PROPERTY_FILTER_OPS = frozenset({"contains", "gt", "gte", "lt", "lte", "before", "after"})
PROPERTY_SORT_TYPES = frozenset({"number", "select", "date", "text", "url"})


class MetadataInvalid(ValueError):
    pass


def parse_property_filters(raw: object) -> dict[int, list[object]]:
    """Parse the list API and saved-view property filter map with shared bounds."""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, str):
        try:
            filters = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise MetadataInvalid("properties 必须是 JSON 对象") from exc
    else:
        filters = raw
    if not isinstance(filters, dict):
        raise MetadataInvalid("properties 必须是 JSON 对象")
    if len(filters) > MAX_PROPERTY_FILTER_DEFINITIONS:
        raise MetadataInvalid(f"properties 最多包含 {MAX_PROPERTY_FILTER_DEFINITIONS} 个属性")

    result: dict[int, list[object]] = {}
    total = 0
    for raw_id, raw_values in filters.items():
        key = str(raw_id)
        if not re.fullmatch(r"[1-9][0-9]{0,15}", key):
            raise MetadataInvalid("properties 的键必须是正整数属性 ID")
        property_id = int(key)
        if property_id in result:
            raise MetadataInvalid("properties 中的属性 ID 重复")
        if not isinstance(raw_values, list):
            raise MetadataInvalid("每个 propertyFilters 值必须是数组")
        if len(raw_values) > MAX_PROPERTY_FILTER_VALUES:
            raise MetadataInvalid(f"每个属性最多包含 {MAX_PROPERTY_FILTER_VALUES} 个筛选值")
        for value in raw_values:
            if isinstance(value, str):
                if not value:
                    raise MetadataInvalid("属性筛选值不能为空")
            elif isinstance(value, dict):
                if not isinstance(value.get("op"), str) or not isinstance(value.get("value"), str):
                    raise MetadataInvalid("属性操作筛选必须包含字符串 op 和 value")
                if value["op"] not in PROPERTY_FILTER_OPS:
                    raise MetadataInvalid(f"不支持的属性筛选操作：{value['op']}")
                if not value["value"]:
                    raise MetadataInvalid("属性操作筛选值不能为空")
            else:
                raise MetadataInvalid("属性筛选值必须是字符串或 {op, value} 对象")
            total += 1
        result[property_id] = list(raw_values)
    if total > MAX_PROPERTY_FILTER_ALTERNATIVES:
        raise MetadataInvalid("属性筛选条件过多")
    return result


def validate_property_filter_values(definition: TaskPropertyDefinition,
                                    values: list[object]) -> list[object]:
    """Validate operator/type compatibility; equality keeps Mutica's string form."""
    validated: list[object] = []
    for raw in values:
        if isinstance(raw, str):
            if raw == "__none__":
                validated.append(raw)
                continue
            if definition.type == "checkbox" and raw not in ("true", "false"):
                raise MetadataInvalid("复选框属性只接受 true 或 false")
            validated.append(raw)
            continue

        op = raw["op"]
        value = raw["value"]
        if op == "contains":
            if definition.type not in {"text", "url"}:
                raise MetadataInvalid("contains 只适用于文本和 URL 属性")
            if len(value) > MAX_TEXT_VALUE:
                raise MetadataInvalid(f"contains 值不能超过 {MAX_TEXT_VALUE} 个字符")
        elif op in {"gt", "gte", "lt", "lte"}:
            if definition.type != "number":
                raise MetadataInvalid(f"{op} 只适用于数字属性")
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise MetadataInvalid(f"{op} 需要有限数值") from exc
            if not math.isfinite(number):
                raise MetadataInvalid(f"{op} 需要有限数值")
            value = repr(number)
        elif op in {"before", "after"}:
            if definition.type != "date":
                raise MetadataInvalid(f"{op} 只适用于日期属性")
            try:
                parsed = datetime.date.fromisoformat(value)
            except ValueError as exc:
                raise MetadataInvalid(f"{op} 需要 YYYY-MM-DD 日期") from exc
            if parsed.isoformat() != value:
                raise MetadataInvalid(f"{op} 需要 YYYY-MM-DD 日期")
        validated.append({**raw, "value": value})
    return validated


def _numeric_json_type(json_type):
    return json_type.in_(("INTEGER", "DOUBLE", "DECIMAL"))


def property_value_filter_predicate(definition: TaskPropertyDefinition, value: object):
    """Build a typed predicate for one value/operator alternative."""
    json_value = cast(WorkItemPropertyValue.value_json, JSON)
    json_type = func.JSON_TYPE(json_value)
    scalar = func.JSON_UNQUOTE(func.JSON_EXTRACT(json_value, "$"))

    if isinstance(value, dict):
        op, operand = value["op"], value["value"]
        if op == "contains":
            needle = operand.replace("!", "!!").replace("%", "!%").replace("_", "!_")
            return and_(json_type == "STRING", func.lower(scalar).like(
                f"%{needle.lower()}%", escape="!",
            ))
        if op in {"gt", "gte", "lt", "lte"}:
            number = float(operand)
            number_expr = case(
                (_numeric_json_type(json_type), cast(scalar, DOUBLE)),
                else_=None,
            )
            return {
                "gt": number_expr > number,
                "gte": number_expr >= number,
                "lt": number_expr < number,
                "lte": number_expr <= number,
            }[op]
        operator = {"before": "<", "after": ">"}[op]
        return and_(json_type == "STRING", {
            "<": scalar < operand,
            ">": scalar > operand,
        }[operator])

    if definition.type == "number":
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return false()
        if not math.isfinite(number):
            return false()
        number_expr = case(
            (_numeric_json_type(json_type), cast(scalar, DOUBLE)),
            else_=None,
        )
        return number_expr == number
    if definition.type == "checkbox":
        return and_(json_type == "BOOLEAN", scalar == value)
    if definition.type in {"multi_select", "multi_actor"}:
        return and_(json_type == "ARRAY", func.JSON_CONTAINS(json_value, func.JSON_QUOTE(value)) == 1)
    return and_(json_type == "STRING", scalar == value)


def task_scope_predicate(scope_type: str, scope_id: str):
    """SQL form of task_scope(), used to prevent cross-catalog value reads."""
    from models.collab import WorkItem

    if scope_type == "project" and str(scope_id).isdigit():
        return WorkItem.project_id == int(scope_id)
    if scope_type not in {"team", "user"}:
        return false()
    if scope_type == "team" and not str(scope_id).isdigit():
        return false()

    def digits(column):
        return column.op("REGEXP")(r"^[0-9]+$")

    def has_team(column):
        return exists(select(1).select_from(Team).where(
            Team.id == cast(column, Integer),
        ).correlate(WorkItem))

    def has_legacy_team(column):
        return exists(select(1).select_from(Team).where(
            Team.legacy_squad_id == cast(column, Integer),
        ).correlate(WorkItem))

    direct_valid = and_(digits(WorkItem.team_id), has_team(WorkItem.team_id))
    no_direct_team = or_(
        WorkItem.team_id.is_(None),
        not_(digits(WorkItem.team_id)),
        not_(has_team(WorkItem.team_id)),
    )
    assigned_team = and_(
        WorkItem.assignee_kind == "team", digits(WorkItem.assignee_id),
        has_team(WorkItem.assignee_id),
    )
    assigned_squad = and_(
        WorkItem.assignee_kind == "squad", digits(WorkItem.assignee_id),
        has_legacy_team(WorkItem.assignee_id),
    )
    has_assigned_team = or_(assigned_team, assigned_squad)

    if scope_type == "team":
        team_id = int(scope_id)
        target_team_exists = exists(select(1).select_from(Team).where(Team.id == team_id))
        team_assignee_matches = or_(
            and_(WorkItem.assignee_kind == "team", digits(WorkItem.assignee_id),
                 cast(WorkItem.assignee_id, Integer) == team_id),
            and_(WorkItem.assignee_kind == "squad", digits(WorkItem.assignee_id),
                 exists(select(1).select_from(Team).where(
                     Team.id == team_id,
                     Team.legacy_squad_id == cast(WorkItem.assignee_id, Integer),
                 ).correlate(WorkItem))),
        )
        direct_matches = and_(direct_valid, cast(WorkItem.team_id, Integer) == team_id)
        return and_(target_team_exists, WorkItem.project_id.is_(None), or_(
            direct_matches,
            and_(no_direct_team, team_assignee_matches),
        ))

    return and_(
        WorkItem.project_id.is_(None),
        no_direct_team,
        not_(has_assigned_team),
        WorkItem.creator_id == scope_id,
    )


def property_sort_expression(definition: TaskPropertyDefinition):
    """Build typed SQL ordering for a property; callers place NULL values last."""
    from models.collab import WorkItem

    value_json = select(WorkItemPropertyValue.value_json).where(
        WorkItemPropertyValue.work_item_id == WorkItem.id,
        WorkItemPropertyValue.property_id == definition.id,
        task_scope_predicate(definition.scope_type, definition.scope_id),
    ).limit(1).correlate(WorkItem).scalar_subquery()
    json_value = cast(value_json, JSON)
    json_type = func.JSON_TYPE(json_value)
    scalar = func.JSON_UNQUOTE(func.JSON_EXTRACT(json_value, "$"))
    if definition.type == "number":
        return case(
            (_numeric_json_type(json_type), cast(scalar, DOUBLE)),
            else_=None,
        )
    if definition.type == "select":
        try:
            options = json.loads(definition.config_json or "{}").get("options", [])
        except (TypeError, ValueError):
            options = []
        choices = []
        for index, option in enumerate(options):
            option_id = option.get("id") if isinstance(option, dict) else None
            if isinstance(option_id, str):
                choices.append((and_(json_type == "STRING", scalar == option_id), index))
        return case(*choices, else_=None)
    if definition.type in {"date", "text", "url"}:
        return case((json_type == "STRING", scalar), else_=None)
    return None


def task_scope(db: Session, item: WorkItem) -> tuple[str, str]:
    """Use the task's sharing boundary as the metadata catalog boundary."""
    if item.project_id is not None:
        return "project", str(item.project_id)
    if item.team_id and str(item.team_id).isdigit():
        team = db.query(Team).filter(Team.id == int(item.team_id)).first()
        if team:
            return "team", str(team.id)
    if item.assignee_kind in ("team", "squad") and str(item.assignee_id or "").isdigit():
        if item.assignee_kind == "team":
            team = db.query(Team).filter(Team.id == int(item.assignee_id)).first()
        else:
            from services.team_service import team_for_legacy_squad_id
            team = team_for_legacy_squad_id(db, int(item.assignee_id))
        if team:
            return "team", str(team.id)
    return "user", item.creator_id


def task_scopes(db: Session, items: list[WorkItem]) -> dict[int, tuple[str, str]]:
    """Resolve a page of task metadata scopes with at most one Team lookup."""
    team_ids: set[int] = set()
    legacy_squad_ids: set[int] = set()
    for item in items:
        if item.project_id is not None:
            continue
        if item.team_id and str(item.team_id).isdigit():
            team_ids.add(int(item.team_id))
        if item.assignee_kind == "team" and str(item.assignee_id or "").isdigit():
            team_ids.add(int(item.assignee_id))
        elif item.assignee_kind == "squad" and str(item.assignee_id or "").isdigit():
            legacy_squad_ids.add(int(item.assignee_id))

    teams_by_id: dict[int, Team] = {}
    teams_by_legacy_squad_id: dict[int, Team] = {}
    if team_ids or legacy_squad_ids:
        conditions = []
        if team_ids:
            conditions.append(Team.id.in_(team_ids))
        if legacy_squad_ids:
            conditions.append(Team.legacy_squad_id.in_(legacy_squad_ids))
        for team in db.query(Team).filter(or_(*conditions)).all():
            teams_by_id[team.id] = team
            if team.legacy_squad_id is not None:
                teams_by_legacy_squad_id[team.legacy_squad_id] = team

    scopes: dict[int, tuple[str, str]] = {}
    for item in items:
        if item.project_id is not None:
            scopes[item.id] = ("project", str(item.project_id))
            continue
        team = None
        if item.team_id and str(item.team_id).isdigit():
            team = teams_by_id.get(int(item.team_id))
        if team is None and item.assignee_kind == "team" and str(item.assignee_id or "").isdigit():
            team = teams_by_id.get(int(item.assignee_id))
        if team is None and item.assignee_kind == "squad" and str(item.assignee_id or "").isdigit():
            team = teams_by_legacy_squad_id.get(int(item.assignee_id))
        scopes[item.id] = ("team", str(team.id)) if team else ("user", item.creator_id)
    return scopes


def scope_visible(db: Session, user: dict, scope_type: str, scope_id: str) -> bool:
    if is_admin(user):
        return True
    user_id = str(user.get("id") or "")
    if scope_type == "user":
        return bool(user_id and scope_id == user_id)
    if scope_type == "project" and scope_id.isdigit():
        project_query = db.query(Project).filter(Project.id == int(scope_id))
        if user.get("workspace_id") is not None:
            project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
        project = project_query.first()
        if not project:
            return False
        from services.project_access import can_use_project
        return can_use_project(db, project, user)
    if scope_type == "team" and scope_id.isdigit():
        team = db.query(Team).filter(Team.id == int(scope_id)).first()
        return bool(team and user_id and (
            team.owner_user_id == user_id or db.query(TeamMember.id).filter_by(
                team_id=team.id, user_id=user_id,
            ).first() is not None
        ))
    return False


def scope_visible_current(db: Session, user: dict, scope_type: str, scope_id: str) -> bool:
    """Check ACL in a new transaction so MySQL REPEATABLE READ cannot reuse an old grant."""
    with Session(bind=db.get_bind(), autoflush=False) as current_db:
        return scope_visible(current_db, user, scope_type, scope_id)


def scope_manageable(db: Session, user: dict, scope_type: str, scope_id: str) -> bool:
    if is_admin(user):
        return True
    user_id = str(user.get("id") or "")
    if scope_type == "user":
        return bool(user_id and scope_id == user_id)
    if scope_type == "project" and scope_id.isdigit():
        project_query = db.query(Project).filter(Project.id == int(scope_id))
        if user.get("workspace_id") is not None:
            project_query = project_query.filter(Project.workspace_id == user["workspace_id"])
        project = project_query.first()
        return bool(project and project.owner_id == user_id)
    if scope_type == "team" and scope_id.isdigit():
        team = db.query(Team).filter(Team.id == int(scope_id)).first()
        return bool(team and team.owner_user_id == user_id)
    return False


def available_scopes(db: Session, user: dict) -> list[tuple[str, str]]:
    user_id = str(user.get("id") or "")
    workspace_id = user.get("workspace_id")
    if workspace_id is None and user_id:
        from models.workspace import WorkspaceMember
        memberships = [row[0] for row in db.query(WorkspaceMember.workspace_id).filter_by(
            user_id=user_id,
        ).order_by(WorkspaceMember.workspace_id).limit(2).all()]
        if len(memberships) == 1:
            workspace_id = memberships[0]
    scopes = {("user", user_id)} if user_id else set()
    if is_admin(user):
        project_ids = db.query(Project.id).filter(
            Project.workspace_id == workspace_id,
        ).all() if workspace_id is not None else []
        team_ids = db.query(Team.id).all()
    elif user_id:
        project_members = select(ProjectMember.project_id).where(
            ProjectMember.user_id == user_id,
        )
        team_members = select(TeamMember.team_id).where(TeamMember.user_id == user_id)
        project_query = db.query(Project.id).filter(
            or_(Project.owner_id == user_id, Project.id.in_(project_members)),
        )
        if workspace_id is not None:
            project_query = project_query.filter(Project.workspace_id == workspace_id)
        else:
            project_query = project_query.filter(Project.id == -1)
        project_ids = project_query.all()
        team_ids = db.query(Team.id).filter(
            or_(Team.owner_user_id == user_id, Team.id.in_(team_members)),
        ).all()
    else:
        project_ids = []
        team_ids = []
    scopes.update(("project", str(row[0])) for row in project_ids)
    scopes.update(("team", str(row[0])) for row in team_ids)
    return sorted(scopes)


def current_available_scopes(db: Session, user: dict) -> list[tuple[str, str]]:
    """Take a fresh scope snapshot for response-time revocation checks."""
    with Session(bind=db.get_bind(), autoflush=False) as current_db:
        return available_scopes(current_db, user)


def normalize_label_name(value: object) -> str:
    if not isinstance(value, str):
        raise MetadataInvalid("标签名称必须是文本")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise MetadataInvalid("标签名称不能包含控制字符")
    name = value.strip()
    if not name:
        raise MetadataInvalid("标签名称不能为空")
    if len(name) > 32:
        raise MetadataInvalid("标签名称不能超过 32 个字符")
    return name


def normalize_color(value: object) -> str:
    if value is None or value == "":
        return "#64748b"
    if not isinstance(value, str):
        raise MetadataInvalid("颜色必须是 #RRGGBB 格式")
    color = value.strip()
    if not color.startswith("#"):
        color = "#" + color
    if not HEX_COLOR.fullmatch(color):
        raise MetadataInvalid("颜色必须是 6 位十六进制色值，例如 #3b82f6")
    return color.lower()


def normalize_property_name(value: object) -> tuple[str, str]:
    if not isinstance(value, str):
        raise MetadataInvalid("属性名称必须是文本")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise MetadataInvalid("属性名称不能包含控制字符")
    name = value.strip()
    if not name:
        raise MetadataInvalid("属性名称不能为空")
    if len(name) > 32:
        raise MetadataInvalid("属性名称不能超过 32 个字符")
    normalized = re.sub(r"\s+", "_", name.lower())
    if normalized in RESERVED_PROPERTY_NAMES:
        raise MetadataInvalid(f"{name!r} 是系统字段名称，不能重复定义")
    return name, normalized


def property_config(prop_type: str, raw: object) -> dict:
    if prop_type not in PROPERTY_TYPES:
        raise MetadataInvalid(f"属性类型无效，可选：{', '.join(sorted(PROPERTY_TYPES))}")
    config = raw if isinstance(raw, dict) else {}
    raw_options = config.get("options", [])
    if prop_type not in ("select", "multi_select"):
        if raw_options:
            raise MetadataInvalid(f"{prop_type} 类型不接受选项")
        return {}
    if not isinstance(raw_options, list) or not raw_options:
        raise MetadataInvalid("单选和多选属性必须至少配置一个选项")
    if len(raw_options) > MAX_OPTIONS:
        raise MetadataInvalid(f"一个属性最多配置 {MAX_OPTIONS} 个选项")
    options = []
    seen_names: set[str] = set()
    seen_ids: set[str] = set()
    for raw_option in raw_options:
        if not isinstance(raw_option, dict):
            raise MetadataInvalid("属性选项必须是对象")
        name = normalize_label_name(raw_option.get("name"))
        normalized = name.casefold()
        if normalized in seen_names:
            raise MetadataInvalid(f"选项名称重复：{name}")
        seen_names.add(normalized)
        option_id = raw_option.get("id") or str(uuid.uuid4())
        try:
            option_id = str(uuid.UUID(str(option_id)))
        except (TypeError, ValueError, AttributeError) as exc:
            raise MetadataInvalid(f"选项 {name!r} 的 id 必须是 UUID") from exc
        if option_id in seen_ids:
            raise MetadataInvalid(f"选项 id 重复：{option_id}")
        seen_ids.add(option_id)
        options.append({"id": option_id, "name": name, "color": normalize_color(raw_option.get("color"))})
    return {"options": options}


def validate_property_value(db: Session, definition: TaskPropertyDefinition, value: object) -> object:
    if value is None:
        raise MetadataInvalid("属性值不能为 null；使用 DELETE 清除属性")
    config = json.loads(definition.config_json or "{}")
    options = config.get("options", [])
    option_ids = [row["id"] for row in options]
    if definition.type == "text":
        if not isinstance(value, str) or not value.strip():
            raise MetadataInvalid("属性值必须是非空文本")
        if len(value) > MAX_TEXT_VALUE:
            raise MetadataInvalid(f"文本属性不能超过 {MAX_TEXT_VALUE} 个字符")
        return value.replace("\x00", "")
    if definition.type == "url":
        if not isinstance(value, str) or len(value) > 2048:
            raise MetadataInvalid("URL 属性必须是 http(s) 地址")
        parsed = urlparse(value.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise MetadataInvalid("URL 属性必须是 http(s) 地址")
        return value.strip()
    if definition.type == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise MetadataInvalid("数字属性必须是有限数值")
        return value
    if definition.type == "checkbox":
        if not isinstance(value, bool):
            raise MetadataInvalid("复选框属性必须是 true 或 false")
        return value
    if definition.type == "date":
        if not isinstance(value, str):
            raise MetadataInvalid("日期属性必须使用 YYYY-MM-DD")
        try:
            parsed = datetime.date.fromisoformat(value)
        except ValueError as exc:
            raise MetadataInvalid("日期属性必须使用 YYYY-MM-DD") from exc
        if parsed.isoformat() != value:
            raise MetadataInvalid("日期属性必须使用 YYYY-MM-DD")
        return value
    if definition.type == "select":
        if not isinstance(value, str) or value not in option_ids:
            raise MetadataInvalid(f"单选值必须是有效选项 id：{', '.join(option_ids)}")
        return value
    if definition.type == "multi_select":
        if not isinstance(value, list) or not value or any(not isinstance(item, str) for item in value):
            raise MetadataInvalid("多选值必须是非空选项 id 数组")
        unknown = set(value) - set(option_ids)
        if unknown:
            raise MetadataInvalid(f"多选值包含无效选项：{', '.join(sorted(unknown))}")
        selected = set(value)
        return [option_id for option_id in option_ids if option_id in selected]
    if definition.type in ("actor", "multi_actor"):
        values = [value] if definition.type == "actor" else value
        if definition.type == "multi_actor" and (not isinstance(values, list) or not values or len(values) > MAX_ACTORS):
            raise MetadataInvalid(f"多成员属性必须是 1 到 {MAX_ACTORS} 个成员引用")
        if any(not isinstance(ref, str) for ref in values):
            raise MetadataInvalid('成员引用格式为 "member:<id>"、"agent:<id>" 或 "team:<id>"')
        result = []
        for ref in values:
            kind, sep, identity = ref.partition(":")
            if not sep or kind not in {"member", "agent", "team"} or not identity:
                raise MetadataInvalid('成员引用格式为 "member:<id>"、"agent:<id>" 或 "team:<id>"')
            if kind == "member":
                from auth import load_users
                if not any(row.get("id") == identity and row.get("active", True)
                           for row in load_users().get("users", [])):
                    raise MetadataInvalid(f"不存在的成员：{identity}")
            elif kind == "agent":
                if not identity.isdigit() or db.query(Agent.id).filter(Agent.id == int(identity)).first() is None:
                    raise MetadataInvalid(f"不存在的 Agent：{identity}")
            elif not identity.isdigit() or db.query(Team.id).filter(Team.id == int(identity)).first() is None:
                raise MetadataInvalid(f"不存在的团队：{identity}")
            if ref not in result:
                result.append(ref)
        return result[0] if definition.type == "actor" else result
    raise MetadataInvalid("属性类型未实现")


def label_response(db: Session, label: TaskLabel) -> dict:
    from models.task_metadata import WorkItemLabelLink
    count = db.query(WorkItemLabelLink.id).filter(WorkItemLabelLink.label_id == label.id).count()
    return label.to_dict(count)


def property_response(db: Session, definition: TaskPropertyDefinition) -> dict:
    from models.task_metadata import WorkItemPropertyValue
    count = db.query(WorkItemPropertyValue.id).filter(
        WorkItemPropertyValue.property_id == definition.id,
    ).count()
    return definition.to_dict(count)
