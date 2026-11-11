"""统一团队服务：成员权限、Agent 编组、Leader 派发与资产归属。

历史 Squad API 通过对应 Team 检查可见性和管理权限。
"""
from __future__ import annotations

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
    SQUAD_STATUSES,
    TEAM_ASSET_KINDS,
    TEAM_STATUSES,
    Squad,
    SquadMember,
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


def assert_can_manage_squad(db: Session, squad: Squad, user: dict) -> None:
    """小队写操作的唯一判定（§2.11「小队不是授权单位」：授权只看 creator/admin）。

    - creator：自己建的队，自己管；
    - 平台管理员：处理离职/误建/事故；
    - 其余一律拒绝（403）。`created_by` 为空的历史小队 → 只有平台管理员可写（从严）。
    """
    team = team_for_squad(db, squad)
    if team is not None:
        if _is_admin(user) or member_role(db, team, user["id"]) in ("owner", "admin"):
            return
        raise SquadForbidden("需要对应团队的 owner/admin 权限")
    if _is_admin(user):
        return
    if squad.created_by and squad.created_by == user.get("id"):
        return
    raise SquadForbidden("只有小队创建者或平台管理员可以修改该小队")


def team_for_squad(db: Session, squad: Squad) -> Team | None:
    """旧小队 API 映射到迁移后的团队，避免继续使用另一套授权。"""
    return (db.query(Team).filter(Team.name == squad.name,
                                  Team.leader_agent_id == squad.leader_agent_id)
            .order_by(Team.id.desc()).first()
            or db.query(Team).filter(Team.slug == squad.slug).first())


def assert_can_read_squad(db: Session, squad: Squad, user: dict) -> None:
    team = team_for_squad(db, squad)
    if team is not None:
        get_for_member(db, user, str(team.id))
    elif not _is_admin(user) and squad.created_by != user["id"]:
        raise NotFound("小队不存在")


class Rejection(TeamError):
    """带拒因码的拒绝（路由映射 status_code + {"code","message"}，拒因原样回给界面）。"""

    def __init__(self, code: str, message: str, status_code: int = 403):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _now() -> datetime.datetime:
    return datetime.datetime.utcnow()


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
        if not ids:
            return []
        teams = db.query(Team).filter(Team.id.in_(ids)).order_by(Team.id.asc()).all()
    return [_team_dict(db, t) for t in teams]


def _team_dict(db: Session, team: Team) -> dict:
    data = team.to_dict()
    data["member_count"] = db.query(TeamMember).filter(TeamMember.team_id == team.id).count()
    data["agent_count"] = db.query(TeamAgentMember).filter(TeamAgentMember.team_id == team.id).count()
    leader = db.query(Agent).filter(Agent.id == team.leader_agent_id).first() if team.leader_agent_id else None
    data["leader_name"] = leader.name if leader else None
    data["leader_status"] = leader.status if leader else None
    data["asset_counts"] = asset_counts(db, team)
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
        db.add(TeamMember(team_id=team.id, user_id=user["id"], role="admin"))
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
                              and leader.team_id != team.id and already_joined is None):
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
    db.commit()
    db.refresh(team)
    return team


def list_agent_members(db: Session, team: Team) -> list[dict]:
    rows = db.query(TeamAgentMember, Agent).join(
        Agent, Agent.id == TeamAgentMember.agent_id,
    ).filter(TeamAgentMember.team_id == team.id).order_by(TeamAgentMember.id.asc()).all()
    return [{**row.to_dict(), "name": agent.name, "status": agent.status,
             "runtime": agent.runtime, "model_name": agent.model_name} for row, agent in rows]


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
    if role not in MEMBER_ROLES:
        raise TeamError(f"role 必须是 {sorted(MEMBER_ROLES)} 之一")
    if role == "owner":
        raise TeamError("owner 只能通过转让产生")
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
        old.role = "admin"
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
    db.commit()
    db.refresh(team)
    return team


def delete_empty_team(db: Session, team: Team) -> None:
    """仅删除未被资源或任务引用的团队；用于清理误建的测试团队。"""
    from models.project import Project
    if any(asset_counts(db, team).values()):
        raise TeamConflict("团队仍有资产，请先处理资产归属")
    if db.query(WorkItem).filter(
        (WorkItem.team_id == str(team.id)) |
        ((WorkItem.assignee_kind == "team") & (WorkItem.assignee_id == str(team.id)))
    ).first():
        raise TeamConflict("团队仍被任务引用，不能删除")
    if db.query(Project).filter(Project.lead_kind == "team", Project.lead_id == str(team.id)).first():
        raise TeamConflict("团队仍是项目负责人，不能删除")
    if team.leader_agent_id or db.query(TeamAgentMember).filter_by(team_id=team.id).first():
        raise TeamConflict("团队仍有执行成员，不能删除")
    db.query(TeamMember).filter_by(team_id=team.id).delete(synchronize_session=False)
    db.delete(team)
    db.commit()


def team_token_usage(db: Session, team: Team) -> int:
    """团队近 30 天 token = 归属该团队的 Agent 的 session_metrics 汇总（成本记在资产上）。"""
    agent_ids = [
        i for (i,) in db.query(Agent.id).filter(Agent.team_id == team.id).all()
    ]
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

def _squad(db: Session, ref: str) -> Squad:
    if ref.isdigit():
        squad = db.query(Squad).filter(Squad.id == int(ref)).first()
    else:
        squad = db.query(Squad).filter(Squad.slug == ref).first()
    if squad is None:
        raise NotFound("小队不存在")
    return squad


def list_squads(db: Session, user: dict | None = None) -> list[dict]:
    squads = db.query(Squad).order_by(Squad.id.asc()).all()
    if user is not None:
        visible = []
        for squad in squads:
            try:
                assert_can_read_squad(db, squad, user)
                visible.append(squad)
            except NotFound:
                pass
        squads = visible
    return [_squad_dict(db, s) for s in squads]


def _squad_dict(db: Session, squad: Squad) -> dict:
    data = squad.to_dict()
    leader = db.query(Agent).filter(Agent.id == squad.leader_agent_id).first()
    data["leader_name"] = leader.name if leader else None
    data["leader_archived"] = bool(leader and leader.status in ("archived", "disabled"))
    data["members"] = [
        m.to_dict() for m in db.query(SquadMember).filter(
            SquadMember.squad_id == squad.id
        ).order_by(SquadMember.id.asc()).all()
    ]
    return data


def create_squad(db: Session, slug: str, name: str, leader_agent_id: int,
                 instructions: str = "", created_by: str = "") -> Squad:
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
    # created_by 是 `assert_can_manage_squad` 的唯一授权来源——必须在这里落，
    # 否则每个小队都会是"没人建的"（只有平台管理员能动）。
    squad = Squad(slug=slug, name=name.strip(), leader_agent_id=leader_agent_id,
                  instructions=instructions or "", status="active",
                  created_by=created_by or "")
    db.add(squad)
    db.commit()
    db.refresh(squad)
    return squad


def add_squad_member(db: Session, squad: Squad, member_kind: str, member_id: str,
                     role: str = "") -> SquadMember:
    if member_kind not in ("agent", "member"):
        raise TeamError("member_kind 只能是 agent | member")
    if squad.status == "archived":
        raise TeamError("小队已归档，不能再加成员")
    exists = db.query(SquadMember).filter(
        SquadMember.squad_id == squad.id,
        SquadMember.member_kind == member_kind,
        SquadMember.member_id == member_id,
    ).first()
    if exists is not None:
        raise TeamError("成员已在池中")
    row = SquadMember(squad_id=squad.id, member_kind=member_kind, member_id=member_id,
                      role=(role or "")[:32])
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def remove_squad_member(db: Session, squad: Squad, member_kind: str, member_id: str) -> bool:
    row = db.query(SquadMember).filter(
        SquadMember.squad_id == squad.id,
        SquadMember.member_kind == member_kind,
        SquadMember.member_id == member_id,
    ).first()
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def archive_squad(db: Session, squad: Squad) -> Squad:
    """归档 = 停未来指派；**在跑 run 不自动取消**（要停走显式停运行动作）。"""
    leader = db.query(Agent).filter(Agent.id == squad.leader_agent_id).first()
    if leader is not None and leader.status in ("archived", "disabled"):
        raise TeamConflict("leader Agent 已归档：归档该小队会让它失去执行者（leader_bound）")
    squad.status = "archived"
    squad.updated_at = _now()
    db.commit()
    db.refresh(squad)
    # D7（v24-doc-refresh）：指向它的自动化自动转 disabled（不静默删行；恢复=人重新指派后手动启用）。
    # 级联在服务层（状态转换层），不靠提示词——同 CLAUDE.md「必须人批的动作加在状态转换层」的纪律。
    from services.automation_service import disable_for_squad
    disable_for_squad(db, squad.id)
    db.refresh(squad)
    return squad


def assign_task_to_squad(db: Session, squad: Squad, actor: str, task_id: int) -> dict:
    """指派小队 = 给 leader 入队一条 leader 任务（成员不抢单）。

    同 (任务, Agent) 的活跃 leader 任务合并去重——重复指派不会产生两条。
    """
    if squad.status == "archived":
        raise TeamError("小队已归档：只停未来指派，如需继续请先恢复")
    item = db.query(WorkItem).filter(WorkItem.id == task_id).first()
    if item is None:
        raise NotFound("任务不存在")
    existing = db.query(WorkItem).filter(
        WorkItem.parent_id == item.id,
        WorkItem.squad_id == squad.id,
        WorkItem.is_leader_task == 1,
        WorkItem.status.notin_(("done", "cancelled")),
    ).first()
    if existing is not None:
        return {"ok": True, "deduped": True, "leader_task": existing.to_dict()}

    item.assignee_kind = "squad"
    item.assignee_id = str(squad.id)
    item.updated_at = _now()
    leader_task = WorkItem(
        title=f"[leader] {item.title}",
        description=f"由小队 {squad.name} 承接的任务 #{item.id}；成员不抢单，委派只在 leader 评论流里。",
        creator_id=actor,
        status="todo",
        triage_state="triaged",
        assignee_kind="agent",
        assignee_id=str(squad.leader_agent_id),
        priority=item.priority,
        parent_id=item.id,
        squad_id=squad.id,
        is_leader_task=1,
        team_id=item.team_id,
        project_id=item.project_id,
    )
    db.add(leader_task)
    db.commit()
    db.refresh(leader_task)
    return {"ok": True, "deduped": False, "leader_task": leader_task.to_dict()}


def assign_task_to_team(db: Session, team: Team, actor: str, task_id: int) -> dict:
    """团队接任务时交给其 Leader 执行，Agent 子任务仍归原任务树。"""
    if team.status != "active":
        raise TeamError("团队已暂停或归档：停止未来指派")
    if not team.leader_agent_id:
        raise TeamError("团队尚未设置执行 Leader")
    leader = db.query(Agent).filter(Agent.id == team.leader_agent_id).first()
    if leader is None or leader.status in ("archived", "disabled"):
        raise TeamConflict("团队 Leader 不可运行，请先更换 Leader")
    item = db.query(WorkItem).filter(WorkItem.id == task_id).first()
    if item is None:
        raise NotFound("任务不存在")
    marker = f"[team:{team.id}]"
    existing = db.query(WorkItem).filter(
        WorkItem.parent_id == item.id,
        WorkItem.is_leader_task == 1,
        WorkItem.assignee_id == str(leader.id),
        WorkItem.description.contains(marker),
        WorkItem.status.notin_(("done", "cancelled")),
    ).first()
    if existing:
        item.assignee_kind = "team"
        item.assignee_id = str(team.id)
        db.commit()
        return {"ok": True, "deduped": True, "leader_task": existing.to_dict()}

    item.assignee_kind = "team"
    item.assignee_id = str(team.id)
    item.updated_at = _now()
    leader_task = WorkItem(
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
    db.commit()
    db.refresh(leader_task)
    return {"ok": True, "deduped": False, "leader_task": leader_task.to_dict()}
