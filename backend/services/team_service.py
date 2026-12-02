"""统一团队服务：成员权限、Agent 编组、Leader 派发与资产归属。

历史 Squad API 通过对应 Team 检查可见性和管理权限。
"""
from __future__ import annotations
from time_utils import utcnow

import datetime
import re

from sqlalchemy import func
from sqlalchemy.orm import Session

from models.agent import Agent
from models.collab import WorkItem
from models.domain import Domain
from models.knowledge_source import KnowledgeSource
from models.metrics import SessionMetric
from models.teams import (
    MEMBER_ROLES,
    OWNER_KINDS,
    TEAM_ASSET_KINDS,
    TEAM_STATUSES,
    Squad,
    Team,
    TeamAgentMember,
    TeamMember,
)
from models.tool import Tool
from models.workflow import Workflow

SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")

# 团队 token 配额窗口：近 30 天（软=告警不拦 / 硬=拒绝新增指派）
TOKEN_WINDOW_DAYS = 30

# 五类资产 → ORM 类（首批；编排实例与模板次批）
ASSET_MODELS = {
    "agents": Agent,
    "workflows": Workflow,
    "tools": Tool,
    "knowledge_sources": KnowledgeSource,
    "domains": Domain,
}


class TeamError(ValueError):
    """业务非法（路由映射 400/409）。"""


class TeamConflict(TeamError):
    """与现有状态冲突（路由映射 409）：slug 占用、leader 已归档、已归档不可再动。"""


class NotFound(LookupError):
    """不存在或无权（路由统一 404）。"""


class SquadForbidden(Exception):
    """小队写操作被拒（creator/管理员之外）——路由映射 403。

    故意**不**继承 TeamError：TeamError 统一映射 400（参数/状态错误），
    授权失败是另一类语义，混在一起会让客户端分不清"我参数错了"和"你没权限"。
    """


def team_for_squad(db: Session, squad: Squad | Team) -> Team | None:
    """Resolve a legacy squad only through its persisted, unique identity link."""
    if isinstance(squad, Team):
        return squad
    return db.query(Team).filter(Team.legacy_squad_id == squad.id).first()


def team_for_legacy_squad_id(db: Session, legacy_squad_id: int) -> Team | None:
    return db.query(Team).filter(Team.legacy_squad_id == int(legacy_squad_id)).first()


def assert_can_manage_squad(db: Session, squad: Squad | Team, user: dict) -> None:
    """Compatibility writes use the exact Team owner/admin gate."""
    team = team_for_squad(db, squad)
    if team is None:
        raise NotFound("旧小队尚未安全映射到团队")
    _require = _is_admin(user) or member_role(db, team, user["id"]) == "owner"
    if not _require:
        raise SquadForbidden("需要团队拥有者权限")


def assert_can_read_squad(db: Session, squad: Squad | Team, user: dict) -> None:
    team = team_for_squad(db, squad)
    if team is None:
        raise NotFound("旧小队尚未安全映射到团队")
    if not _is_admin(user) and member_role(db, team, user["id"]) is None and team.visibility != "public":
        raise NotFound("团队不存在")


class Rejection(TeamError):
    """带拒因码的拒绝（路由映射 status_code + {"code","message"}，拒因原样回给界面）。"""

    def __init__(self, code: str, message: str, status_code: int = 403):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _now() -> datetime.datetime:
    return utcnow()


def _is_admin(user: dict) -> bool:
    return user.get("role") == "admin"


def can_invoke(db: Session, user: dict, agent: Agent) -> bool:
    """§2.11「可见 ≠ 可运行」：可调用 = 未归档/停用 且（公开 或 我是 owner）。

    **管理员不旁路**（canInvokeAgent 拒绝 admin 旁路）——可见性走 is_admin，可调用性不走。
    精确 ACL 待 P1-13 归因落地；当前按 owner_id + visibility 两列判定。
    """
    if agent is None:
        return False
    if agent.status in ("archived", "disabled"):
        return False
    return agent.visibility == "public" or agent.owner_id == user["id"]


# ── 团队读取与成员校验 ────────────────────────────────────

def _find_team(db: Session, ref: str) -> Team | None:
    if ref.isdigit():
        return db.query(Team).filter(Team.id == int(ref)).first()
    return db.query(Team).filter(Team.slug == ref).first()


def member_role(db: Session, team: Team, user_id: str) -> str | None:
    row = db.query(TeamMember).filter(
        TeamMember.team_id == team.id, TeamMember.user_id == user_id,
    ).first()
    return row.role if row else None


def get_for_member(db: Session, user: dict, ref: str) -> Team:
    """按 slug/id 取团队；非成员（且非平台管理员）→ NotFound（路由 404）。"""
    team = _find_team(db, ref)
    if team is None:
        raise NotFound("团队不存在")
    if _is_admin(user):
        return team
    if member_role(db, team, user["id"]) is None:
        raise NotFound("团队不存在")
    return team


def list_for_user(db: Session, user: dict) -> list[dict]:
    if _is_admin(user):
        teams = db.query(Team).order_by(Team.id.asc()).all()
    else:
        ids = [r.team_id for r in db.query(TeamMember).filter(
            TeamMember.user_id == user["id"]
        ).all()]
        teams = db.query(Team).filter(
            (Team.id.in_(ids)) | (Team.visibility == "public")
        ).order_by(Team.id.asc()).all()
    return [_team_dict(db, t, viewer=user) for t in teams]


def _team_dict(db: Session, team: Team, viewer: dict | None = None) -> dict:
    data = team.to_dict()
    data["member_count"] = db.query(TeamMember).filter(TeamMember.team_id == team.id).count()
    data["agent_count"] = db.query(TeamAgentMember).filter(TeamAgentMember.team_id == team.id).count()
    leader = db.query(Agent).filter(Agent.id == team.leader_agent_id).first() if team.leader_agent_id else None
    can_see_leader = bool(leader and (viewer is None or _is_admin(viewer)
        or leader.owner_id == viewer.get("id")
        or (leader.owner_id == team.owner_user_id and leader.team_id == team.id)
        or leader.visibility == "public"))
    data["leader_agent_id"] = leader.id if can_see_leader else None
    data["leader_name"] = leader.name if can_see_leader else None
    data["leader_status"] = leader.status if can_see_leader else None
    data["asset_counts"] = asset_counts(db, team)
    data["can_assign_tasks"] = bool(viewer and (
        _is_admin(viewer) or team.owner_user_id == viewer.get("id")
        or member_role(db, team, viewer.get("id", "")) in ("owner", "member")
    ))
    if (viewer is not None and team.visibility == "public" and not _is_admin(viewer)
            and team.owner_user_id != viewer.get("id")
            and member_role(db, team, viewer.get("id", "")) is None):
        for field in ("owner_user_id", "leader_agent_id", "leader_name", "leader_status",
                      "instructions", "quota", "member_count", "agent_count", "asset_counts"):
            data.pop(field, None)
    return data


def asset_counts(db: Session, team: Team) -> dict:
    return {
        kind: db.query(model).filter(model.team_id == team.id).count()
        for kind, model in ASSET_MODELS.items()
    }


# ── 团队写操作 ────────────────────────────────────────────

def create_team(db: Session, user: dict, slug: str, name: str,
                owner_user_id: str | None = None, description: str = "",
                quotas: dict | None = None) -> Team:
    if not SLUG_RE.match(slug or ""):
        raise TeamError("slug 必须匹配 ^[a-z][a-z0-9-]{1,31}$")
    if not (name or "").strip():
        raise TeamError("name 不能为空")
    if db.query(Team).filter(Team.slug == slug).first() is not None:
        raise TeamConflict("slug 已被占用")
    owner = owner_user_id or user["id"]
    team = Team(slug=slug, name=name.strip(), description=description or "",
                owner_user_id=owner, status="active")
    for key, value in (quotas or {}).items():
        if hasattr(team, key):
            setattr(team, key, int(value))
    db.add(team)
    db.commit()
    db.refresh(team)
    # 创建只建 Team 行 + Owner 成员行，不动任何资产表
    db.add(TeamMember(team_id=team.id, user_id=owner, role="owner"))
    if owner != user["id"]:
        db.add(TeamMember(team_id=team.id, user_id=user["id"], role="member"))
    db.commit()
    return team


def update_execution_profile(db: Session, team: Team, leader_agent_id: int | None,
                             instructions: str = "") -> Team:
    """更新团队执行入口；Leader 加入协作成员池，不改变 Agent 资产归属。"""
    if team.status != "active":
        raise TeamError("团队已暂停或归档，不能修改执行配置")
    if leader_agent_id is not None:
        leader = db.query(Agent).filter(Agent.id == leader_agent_id).first()
        already_joined = db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=leader_agent_id).first()
        if leader is None or (leader.owner_id != team.owner_user_id and leader.visibility != "public"
                              and leader.team_id != team.id):
            raise TeamError("Leader 必须先加入团队，或属于团队 Owner 的工作区")
        if leader.status in ("archived", "disabled"):
            raise TeamConflict("Leader Agent 已归档/停用")
        leader_membership = db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=leader_agent_id).first()
        if leader_membership is None:
            db.add(TeamAgentMember(team_id=team.id, agent_id=leader_agent_id, role="leader"))
        else:
            leader_membership.role = "leader"
        db.query(TeamAgentMember).filter(
            TeamAgentMember.team_id == team.id, TeamAgentMember.role == "leader",
            TeamAgentMember.agent_id != leader_agent_id,
        ).update({TeamAgentMember.role: "member"}, synchronize_session=False)
    else:
        db.query(TeamAgentMember).filter(
            TeamAgentMember.team_id == team.id, TeamAgentMember.role == "leader",
        ).update({TeamAgentMember.role: "member"}, synchronize_session=False)
    team.leader_agent_id = leader_agent_id
    team.instructions = (instructions or "").strip()
    team.updated_at = _now()
    # Retained Squad rows are compatibility aliases and some deployed schemas
    # keep an RESTRICT FK on their leader column. Mirror the canonical execution
    # profile so an old FK cannot keep a removed leader alive indefinitely.
    if team.legacy_squad_id is not None:
        alias = db.query(Squad).filter(Squad.id == team.legacy_squad_id).first()
        if alias is not None and leader_agent_id is not None:
            alias.leader_agent_id = leader_agent_id
            alias.instructions = team.instructions
    db.commit()
    db.refresh(team)
    return team


def list_agent_members(db: Session, team: Team, viewer: dict | None = None) -> list[dict]:
    rows = db.query(TeamAgentMember, Agent).join(
        Agent, Agent.id == TeamAgentMember.agent_id,
    ).filter(TeamAgentMember.team_id == team.id).order_by(TeamAgentMember.id.asc()).all()
    result = []
    for row, agent in rows:
        visible = bool(viewer is None or _is_admin(viewer) or agent.owner_id == viewer.get("id")
                       or (agent.owner_id == team.owner_user_id and agent.team_id == team.id)
                       or agent.visibility == "public")
        result.append({**row.to_dict(), "agent_id": agent.id,
            "name": agent.name if visible else "已撤回公开权限的 Agent",
            "status": agent.status if visible else "unavailable",
            "runtime": agent.runtime if visible else "",
            "model_name": agent.model_name if visible else "",
            "visibility_revoked": not visible})
    return result


def add_agent_member(db: Session, team: Team, agent_id: int, actor: str) -> TeamAgentMember:
    if team.status != "active":
        raise TeamError("团队已暂停或归档，不能添加 Agent")
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if agent is None:
        raise NotFound("Agent 不存在")
    if agent.status in ("archived", "disabled"):
        raise TeamError("已归档或停用的 Agent 不能加入团队")
    if agent.owner_id != actor and agent.visibility != "public":
        raise Rejection("agent_not_accessible", "只能添加自己的或公开的 Agent")
    if db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent_id).first():
        raise TeamError("Agent 已在团队中")
    if db.query(TeamAgentMember).filter_by(team_id=team.id).count() >= team.max_agents:
        raise TeamError(f"Agent 成员数已达上限 {team.max_agents}")
    row = TeamAgentMember(team_id=team.id, agent_id=agent_id, role="member")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def remove_agent_member(db: Session, team: Team, agent_id: int) -> bool:
    if team.leader_agent_id == agent_id:
        raise TeamError("请先更换或清除 Leader")
    row = db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent_id).first()
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def add_member(db: Session, team: Team, user_id: str, role: str = "member") -> TeamMember:
    if role == "owner":
        raise TeamError("owner 只能通过转让产生")
    if role != "member":
        raise TeamError("添加人类成员时角色只能是 member")
    if member_role(db, team, user_id) is not None:
        raise TeamError("成员已存在")
    # 暂停 = 停配额新增；归档 = 冻结。两者都不允许再加成员
    if team.status != "active":
        raise TeamError(f"团队状态为 {team.status}，不能再加成员")
    count = db.query(TeamMember).filter(TeamMember.team_id == team.id).count()
    if count >= team.max_members:
        raise TeamError(f"成员数已达上限 {team.max_members}")
    row = TeamMember(team_id=team.id, user_id=user_id, role=role)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def remove_member(db: Session, team: Team, user_id: str) -> bool:
    row = db.query(TeamMember).filter(
        TeamMember.team_id == team.id, TeamMember.user_id == user_id,
    ).first()
    if row is None:
        return False
    if row.role == "owner":
        raise TeamError("不能移除 owner（要走转让）")
    db.delete(row)
    db.commit()
    return True


def transfer_owner(db: Session, team: Team, new_owner: str, confirm: bool) -> Team:
    """转让 owner = 双人确认动作；不接受「离职自动顺延」。"""
    if not confirm:
        raise TeamError("转让 owner 需要 confirm=true（双人确认）")
    if member_role(db, team, new_owner) is None:
        raise TeamError("新 owner 必须是团队在职成员")
    old = db.query(TeamMember).filter(
        TeamMember.team_id == team.id, TeamMember.user_id == team.owner_user_id,
    ).first()
    if old is not None:
        old.role = "member"
    new = db.query(TeamMember).filter(
        TeamMember.team_id == team.id, TeamMember.user_id == new_owner,
    ).first()
    new.role = "owner"
    team.owner_user_id = new_owner
    team.updated_at = _now()
    db.commit()
    db.refresh(team)
    return team


def _set_assets_owner_kind(db: Session, team: Team, owner_kind: str) -> int:
    """归档/恢复时切换资产托管方；team_id 保留，恢复时可原路认回。"""
    touched = 0
    for model in ASSET_MODELS.values():
        touched += db.query(model).filter(model.team_id == team.id).update(
            {model.owner_kind: owner_kind}, synchronize_session=False,
        )
    return int(touched or 0)


def set_status(db: Session, team: Team, status: str) -> Team:
    """三态：active / paused / archived。

    - paused：停配额新增与新增指派（加成员、挂资产都被拒）；
    - archived：资产转 platform 托管；**可恢复**（团队有地方可托管，与小队相反）。
    """
    if status not in TEAM_STATUSES:
        raise TeamError(f"status 必须是 {sorted(TEAM_STATUSES)} 之一")
    if status == team.status:
        return team
    if status == "archived":
        _set_assets_owner_kind(db, team, "platform")
    elif team.status == "archived" and status == "active":
        _set_assets_owner_kind(db, team, "team")
    team.status = status
    team.updated_at = _now()
    if status in ("paused", "archived"):
        from services.automation_service import disable_for_team
        label = "归档" if status == "archived" else "暂停"
        disable_for_team(db, team.id, reason=f"自动停用：团队已{label}")
    db.commit()
    db.refresh(team)
    return team


def delete_empty_team(db: Session, team: Team) -> None:
    """删除未留存身份且无历史引用的空团队；映射过旧小队的团队必须归档保留。"""
    from models.project import Project
    from models.automation import Automation
    if any(asset_counts(db, team).values()):
        raise TeamConflict("团队仍有资产，请先处理资产归属")
    if db.query(WorkItem).filter(
        (WorkItem.team_id == str(team.id)) |
        ((WorkItem.assignee_kind == "team") & (WorkItem.assignee_id == str(team.id)))
    ).first():
        raise TeamConflict("团队仍被任务引用，不能删除")
    if db.query(Project).filter(Project.lead_kind == "team", Project.lead_id == str(team.id)).first():
        raise TeamConflict("团队仍是项目负责人，不能删除")
    if db.query(Automation).filter(
        Automation.owner_track == "team", Automation.owner_id_ref == str(team.id),
    ).first():
        raise TeamConflict("团队仍被自动化引用，不能删除")
    if team.legacy_squad_id is not None:
        legacy_id = int(team.legacy_squad_id)
        if db.query(WorkItem).filter(
            ((WorkItem.assignee_kind == "squad") & (WorkItem.assignee_id == str(legacy_id))) |
            (WorkItem.squad_id == legacy_id)
        ).first():
            raise TeamConflict("旧小队任务仍引用该团队，不能删除")
        if db.query(Project).filter(
            Project.lead_kind == "squad", Project.lead_id == str(legacy_id)
        ).first():
            raise TeamConflict("旧小队项目仍引用该团队，不能删除")
        if db.query(Automation).filter(
            Automation.owner_track == "squad", Automation.owner_id_ref == str(legacy_id)
        ).first():
            raise TeamConflict("旧小队自动化仍引用该团队，不能删除")
        raise TeamConflict("团队保留旧小队身份；请归档团队以保留历史引用")
    if team.leader_agent_id or db.query(TeamAgentMember).filter_by(team_id=team.id).first():
        raise TeamConflict("团队仍有执行成员，不能删除")
    db.query(TeamMember).filter_by(team_id=team.id).delete(synchronize_session=False)
    db.delete(team)
    db.commit()


def team_token_usage(db: Session, team: Team) -> int:
    """团队近 30 天 token：资产归属与执行成员的 Agent 去重后汇总。"""
    agent_ids = {i for (i,) in db.query(Agent.id).filter(Agent.team_id == team.id).all()}
    agent_ids.update(i for (i,) in db.query(TeamAgentMember.agent_id).filter(
        TeamAgentMember.team_id == team.id).all())
    if not agent_ids:
        return 0
    since = _now() - datetime.timedelta(days=TOKEN_WINDOW_DAYS)
    total = db.query(func.coalesce(func.sum(SessionMetric.total_tokens), 0)).filter(
        SessionMetric.entity_type == "agent",
        SessionMetric.entity_id.in_(agent_ids),
        SessionMetric.timestamp >= since,
    ).scalar()
    return int(total or 0)


def token_budget(db: Session, team: Team) -> dict:
    used = team_token_usage(db, team)
    level = "ok"
    if used >= team.token_hard_limit:
        level = "hard"
    elif used >= team.token_soft_limit:
        level = "soft"
    return {
        "used": used,
        "soft_limit": team.token_soft_limit,
        "hard_limit": team.token_hard_limit,
        "level": level,
        "window_days": TOKEN_WINDOW_DAYS,
    }


def _enforce_token_budget(db: Session, leader: Agent) -> dict | None:
    """新增指派前查 leader 所属团队配额：软=放行并带告警，硬=拒绝并说明违反哪一条。"""
    if leader.team_id is None:
        return None
    team = db.query(Team).filter(Team.id == leader.team_id).first()
    if team is None:
        return None
    budget = token_budget(db, team)
    if budget["level"] == "hard":
        raise Rejection(
            "quota_token_hard",
            f"团队 {team.slug} 近 {TOKEN_WINDOW_DAYS} 天 token 已达硬上限 "
            f"{team.token_hard_limit}（used={budget['used']}），拒绝新增指派",
        )
    return budget if budget["level"] == "soft" else None


# ── 资产归属（五类）───────────────────────────────────────

def list_assets(db: Session, team: Team) -> dict:
    out: dict[str, list[dict]] = {kind: [] for kind in TEAM_ASSET_KINDS}
    for kind, model in ASSET_MODELS.items():
        rows = db.query(model).filter(model.team_id == team.id).all()
        out[kind] = [
            {
                "id": row.id,
                "name": getattr(row, "name", ""),
                "owner_id": getattr(row, "owner_id", None),
                "owner_kind": getattr(row, "owner_kind", "personal"),
                "team_id": row.team_id,
            }
            for row in rows
        ]
    return out


def _asset(db: Session, kind: str, asset_id: int):
    model = ASSET_MODELS.get(kind)
    if model is None:
        raise TeamError(f"不支持的资产类型: {kind}（首批仅 {sorted(ASSET_MODELS)}）")
    row = db.query(model).filter(model.id == asset_id).first()
    if row is None:
        raise NotFound("资产不存在")
    return row


def claim_asset(db: Session, team: Team, actor: str, kind: str, asset_id: int) -> dict:
    """把个人资产挂到团队（一次转让）：之后原个人不再自动共享。"""
    if team.status != "active":
        raise TeamError(f"团队状态为 {team.status}，不能再挂资产（暂停/归档停配额新增）")
    row = _asset(db, kind, asset_id)
    if row.team_id == team.id:
        return {"id": row.id, "team_id": row.team_id, "owner_kind": row.owner_kind}
    if row.team_id is not None:
        raise TeamError("资产已属于其他团队（一个资产只属于一个 team，不做多归属）")
    if actor != getattr(row, "owner_id", actor):
        raise TeamError("只能转让自己的资产")
    # 对象计数配额
    cap = {"agents": team.max_agents, "workflows": team.max_workflows}.get(kind)
    if cap is not None:
        used = db.query(ASSET_MODELS[kind]).filter(
            ASSET_MODELS[kind].team_id == team.id
        ).count()
        if used >= cap:
            raise TeamError(f"{TEAM_ASSET_KINDS[kind]} 数量已达上限 {cap}")
    row.team_id = team.id
    row.owner_kind = "team"
    if kind == "agents" and db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=asset_id).first() is None:
        db.add(TeamAgentMember(team_id=team.id, agent_id=asset_id, role="member"))
    db.commit()
    return {"id": row.id, "team_id": row.team_id, "owner_kind": row.owner_kind}


def release_asset(db: Session, team: Team, actor: str, kind: str, asset_id: int) -> dict:
    row = _asset(db, kind, asset_id)
    if row.team_id != team.id:
        return {"id": row.id, "team_id": row.team_id, "owner_kind": row.owner_kind}
    if kind == "agents" and team.leader_agent_id == asset_id:
        raise TeamError("该 Agent 是团队 Leader，请先更换或清除 Leader")
    row.team_id = None
    row.owner_kind = "personal"
    db.commit()
    return {"id": row.id, "team_id": row.team_id, "owner_kind": row.owner_kind}


# ── 小队 ──────────────────────────────────────────────────

def _squad(db: Session, ref: str) -> Team:
    """Compatibility resolver; old IDs/slugs must resolve through legacy_squad_id."""
    squad = None
    if str(ref).isdigit():
        squad = db.query(Squad).filter(Squad.id == int(ref)).first()
        team = team_for_legacy_squad_id(db, int(ref))
    else:
        squad = db.query(Squad).filter(Squad.slug == str(ref)).first()
        team = team_for_legacy_squad_id(db, squad.id) if squad else None
    if team is None:
        raise NotFound("旧小队没有可用的唯一团队映射")
    return team


def _squad_dict(db: Session, team: Team, *, include_members: bool = True,
                viewer: dict | None = None) -> dict:
    legacy_id = team.legacy_squad_id
    alias = db.query(Squad).filter(Squad.id == legacy_id).first() if legacy_id is not None else None
    leader = db.query(Agent).filter(Agent.id == team.leader_agent_id).first() if team.leader_agent_id else None
    visible_leader = bool(leader and (viewer is None or _is_admin(viewer)
        or leader.owner_id == viewer.get("id")
        or (leader.owner_id == team.owner_user_id and leader.team_id == team.id)
        or leader.visibility == "public"))
    data = {
        "id": legacy_id, "team_id": team.id,
        "slug": alias.slug if alias else team.slug,
        "name": team.name, "leader_agent_id": leader.id if visible_leader else None,
        "leader_name": leader.name if visible_leader else None,
        "leader_archived": bool(visible_leader and leader.status in ("archived", "disabled")),
        "instructions": team.instructions or "", "status": "archived" if team.status == "archived" else "active",
        "visibility": team.visibility, "created_by": team.owner_user_id,
        "description": team.description or "",
    }
    if include_members:
        members = [{"id": row.id, "member_kind": "member", "member_id": row.user_id,
                    "role": row.role, "team_member_id": row.id}
                   for row in db.query(TeamMember).filter_by(team_id=team.id).order_by(TeamMember.id).all()]
        for row in db.query(TeamAgentMember).filter_by(team_id=team.id).order_by(TeamAgentMember.id).all():
            agent = db.get(Agent, row.agent_id)
            visible = bool(agent and (viewer is None or _is_admin(viewer)
                or agent.owner_id == viewer.get("id")
                or (agent.owner_id == team.owner_user_id and agent.team_id == team.id)
                or agent.visibility == "public"))
            members.append({"id": row.id, "member_kind": "agent",
                "member_id": str(row.agent_id) if visible else "",
                "role": row.role, "team_agent_member_id": row.id,
                "unavailable": not visible})
        data["members"] = members
    else:
        data["members"] = []
    return data


def list_squads(db: Session, user: dict | None = None) -> list[dict]:
    query = db.query(Team).filter(Team.legacy_squad_id.isnot(None)).order_by(Team.id.asc())
    teams = query.all()
    if user is not None:
        teams = [team for team in teams if _is_admin(user) or team.visibility == "public"
                 or member_role(db, team, user["id"]) is not None]
    return [_squad_dict(db, team, include_members=(user is None or _is_admin(user)
            or member_role(db, team, user["id"]) is not None), viewer=user) for team in teams]


def create_squad(db: Session, slug: str, name: str, leader_agent_id: int,
                 instructions: str = "", created_by: str = "") -> Team:
    """Old create endpoint creates a canonical Team plus an immutable legacy ID alias."""
    if not SLUG_RE.match(slug or ""):
        raise TeamError("slug 必须匹配 ^[a-z][a-z0-9-]{1,31}$")
    if not (name or "").strip():
        raise TeamError("name 不能为空")
    if db.query(Squad).filter(Squad.slug == slug).first() is not None:
        raise TeamConflict("slug 已被占用")
    leader = db.query(Agent).filter(Agent.id == leader_agent_id).first()
    if leader is None:
        raise TeamError("leader Agent 不存在")
    if leader.status in ("archived", "disabled"):
        raise TeamConflict("leader Agent 已归档/停用，不能担任 leader（leader_bound）")
    owner_id = created_by or leader.owner_id
    if leader.owner_id != owner_id and leader.visibility != "public":
        raise TeamError("Leader Agent 不属于当前团队拥有者且不是公开 Agent")
    user = {"id": owner_id, "role": "member"}
    team = create_team(db, user, slug, name.strip(), owner_user_id=owner_id)
    update_execution_profile(db, team, leader_agent_id, instructions)
    alias = Squad(slug=slug, name=name.strip(), leader_agent_id=leader_agent_id,
                  instructions=instructions or "", status="active", created_by=owner_id)
    db.add(alias)
    db.flush()
    team.legacy_squad_id = alias.id
    db.commit()
    db.refresh(team)
    return team


def add_squad_member(db: Session, team: Team, member_kind: str, member_id: str,
                     role: str = "", actor: str | None = None):
    if member_kind == "member":
        return add_member(db, team, member_id, "member")
    if member_kind != "agent":
        raise TeamError("member_kind 只能是 agent | member")
    agent_id = int(member_id) if str(member_id).isdigit() else 0
    if role == "leader":
        update_execution_profile(db, team, agent_id, team.instructions or "")
        return db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent_id).one()
    if role not in ("", "member", "expert-reviewer"):
        raise TeamError("Agent 角色只能是 member、leader 或 expert-reviewer")
    row = add_agent_member(db, team, agent_id, actor or team.owner_user_id)
    if role == "expert-reviewer":
        row.role = role
        db.commit()
        db.refresh(row)
    return row


def remove_squad_member(db: Session, team: Team, member_kind: str, member_id: str) -> bool:
    if member_kind == "member":
        return remove_member(db, team, member_id)
    if member_kind == "agent" and str(member_id).isdigit():
        return remove_agent_member(db, team, int(member_id))
    return False


def archive_squad(db: Session, team: Team) -> Team:
    if team.leader_agent_id is not None:
        leader = db.query(Agent).filter(Agent.id == team.leader_agent_id).first()
        if leader is None or leader.status in ("archived", "disabled"):
            raise TeamConflict("团队 Leader 已归档或停用，不能归档旧小队兼容入口")
    team = set_status(db, team, "archived")
    return team


def assign_task_to_squad(db: Session, team: Team, actor: str, task_id: int, *,
                         commit: bool = True, workspace_id: int | None = None) -> dict:
    """Legacy assignment is stored as canonical Team assignment; keep old ID only as history."""
    result = assign_task_to_team(db, team, actor, task_id, commit=commit,
                                 workspace_id=workspace_id)
    item_query = db.query(WorkItem).filter(WorkItem.id == task_id)
    if workspace_id is not None:
        item_query = item_query.filter(WorkItem.workspace_id == workspace_id)
    item = item_query.first()
    if item is not None and team.legacy_squad_id is not None:
        item.squad_id = team.legacy_squad_id
        if commit:
            db.commit()
    return result


def assign_task_to_team(db: Session, team: Team, actor: str, task_id: int, *,
                         commit: bool = True, workspace_id: int | None = None) -> dict:
    """团队接任务时交给其 Leader 执行，Agent 子任务仍归原任务树。"""
    if team.status != "active":
        raise TeamError("团队已暂停或归档：停止未来指派")
    if not team.leader_agent_id:
        raise TeamError("团队尚未设置执行 Leader")
    leader = db.query(Agent).filter(Agent.id == team.leader_agent_id).first()
    if leader is None or leader.status in ("archived", "disabled"):
        raise TeamConflict("团队 Leader 不可运行，请先更换 Leader")
    if (leader.owner_id != team.owner_user_id and leader.team_id != team.id) and leader.visibility != "public":
        raise TeamConflict("团队 Leader 已撤回公开权限，请先更换 Leader")
    item_query = db.query(WorkItem).filter(WorkItem.id == task_id)
    if workspace_id is not None:
        item_query = item_query.filter(WorkItem.workspace_id == workspace_id)
    item = item_query.first()
    if item is None:
        raise NotFound("任务不存在")
    marker = f"[team:{team.id}]"
    from services.task_status_catalog import terminal_status_keys
    terminal_keys = terminal_status_keys(db, item.workspace_id)
    existing_query = db.query(WorkItem).filter(
        WorkItem.parent_id == item.id,
        WorkItem.is_leader_task == 1,
        WorkItem.assignee_id == str(leader.id),
        WorkItem.description.contains(marker),
        WorkItem.status.notin_(terminal_keys),
    )
    if workspace_id is not None:
        existing_query = existing_query.filter(WorkItem.workspace_id == workspace_id)
    existing = existing_query.first()
    if existing:
        item.assignee_kind = "team"
        item.assignee_id = str(team.id)
        if commit:
            db.commit()
        return {"ok": True, "deduped": True, "leader_task": existing.to_dict()}

    item.assignee_kind = "team"
    item.assignee_id = str(team.id)
    item.updated_at = _now()
    from services.workspaces import allocate_task_identity
    workspace_id, task_number, task_prefix = allocate_task_identity(db, item.workspace_id)
    leader_task = WorkItem(
        workspace_id=workspace_id, number=task_number, identifier_prefix=task_prefix,
        title=f"[leader] {item.title}",
        description=f"{marker} 由团队 {team.name} 承接的任务 #{item.id}。团队成员共享任务上下文，由 Leader 负责执行。",
        creator_id=actor,
        status="todo",
        triage_state="triaged",
        assignee_kind="agent",
        assignee_id=str(leader.id),
        priority=item.priority,
        parent_id=item.id,
        is_leader_task=1,
        team_id=str(team.id),
        project_id=item.project_id,
    )
    db.add(leader_task)
    if commit:
        db.commit()
        db.refresh(leader_task)
    return {"ok": True, "deduped": False, "leader_task": leader_task.to_dict()}
