"""统一团队模型：人员权限、Agent 编组、Leader 派发和资产归属。

Squad/SquadMember 仅保留为历史任务与自动化引用的兼容表；新界面使用 Team。
"""
from time_utils import utcnow

import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base

# 人类团队成员只有拥有者与成员；领导者属于 Agent 成员轴。
MEMBER_ROLES: frozenset[str] = frozenset({"owner", "member"})
TEAM_STATUSES: frozenset[str] = frozenset({"active", "paused", "archived"})
SQUAD_STATUSES: frozenset[str] = frozenset({"active", "archived"})
OWNER_KINDS: frozenset[str] = frozenset({"personal", "team", "platform"})

# 首批五类资产（域进首批；编排实例与模板次批）
TEAM_ASSET_KINDS: dict[str, str] = {
    "agents": "Agent",
    "workflows": "工作流",
    "tools": "工具",
    "knowledge_sources": "知识源",
    "domains": "域",
}


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (UniqueConstraint("legacy_squad_id", name="ux_teams_legacy_squad_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    visibility: Mapped[str] = mapped_column(String(16), default="private", server_default="private", index=True)
    # 团队可选拥有执行入口；未设置 leader 的团队仍可只作为协作/资产空间。
    leader_agent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("agents.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    # Stable compatibility identity. Squad rows remain only to preserve historic
    # IDs; this nullable unique key makes every legacy reference resolve to one Team.
    legacy_squad_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    instructions: Mapped[str] = mapped_column(Text, default="")
    # 配额：token 近 30 天（软=告警不拦 / 硬=拦并说明）+ 对象计数上限
    token_soft_limit: Mapped[int] = mapped_column(Integer, default=80000)
    token_hard_limit: Mapped[int] = mapped_column(Integer, default=100000)
    max_agents: Mapped[int] = mapped_column(Integer, default=10)
    max_workflows: Mapped[int] = mapped_column(Integer, default=5)
    max_members: Mapped[int] = mapped_column(Integer, default=20)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "owner_user_id": self.owner_user_id,
            "status": self.status,
            "visibility": self.visibility,
            "leader_agent_id": self.leader_agent_id,
            "instructions": self.instructions or "",
            "quota": {
                "token_soft_limit": self.token_soft_limit,
                "token_hard_limit": self.token_hard_limit,
                "max_agents": self.max_agents,
                "max_workflows": self.max_workflows,
                "max_members": self.max_members,
            },
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class TeamMember(Base):
    __tablename__ = "team_members"
    __table_args__ = (UniqueConstraint("team_id", "user_id", name="ux_team_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    team_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), default="member", index=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "team_id": self.team_id,
            "user_id": self.user_id,
            "role": self.role,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class TeamAgentMember(Base):
    """Agent 的团队协作成员关系，与资产归属独立。"""

    __tablename__ = "team_agent_members"
    __table_args__ = (UniqueConstraint("team_id", "agent_id", name="ux_team_agent_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    team_id: Mapped[int] = mapped_column(Integer, ForeignKey("teams.id"), nullable=False, index=True)
    agent_id: Mapped[int] = mapped_column(Integer, ForeignKey("agents.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), default="member")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self) -> dict:
        return {"id": self.id, "team_id": self.team_id, "agent_id": self.agent_id,
                "role": self.role, "created_at": self.created_at.isoformat() if self.created_at else None}


class Squad(Base):
    __tablename__ = "squads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    # leader 必须是 Agent，且不可归档（归档 leader 会让小队失去执行者）
    # R25-11（v25）：列名 leader_agent_id 保留（行注 v21/v23 已认账，不做破坏性 rename），
    # 但**真外键**补实——新建库由此声明建出；已部署库由迁移 033 在 MySQL 补表级约束
    # 新库和升级后的存量库都由 MySQL 外键约束保护。
    leader_agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    instructions: Mapped[str] = mapped_column(Text, default="")
    # 主档 §3.3 squad 注的 avatar_url（v25 R25-11 补列）
    avatar_url: Mapped[str] = mapped_column(String(256), default="")
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    # 写操作授权：creator 或平台管理员（§2.11「小队不是授权单位」）
    created_by: Mapped[str] = mapped_column(String(64), default="", index=True)
    # 归档不可恢复：archived_at 非空即冻结（原因必填并随快照保留）
    archive_reason: Mapped[str] = mapped_column(Text, default="")
    archived_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    # 最近一次评估（P1-12 预留；当前只记时间，不参与判定）
    last_evaluated_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "slug": self.slug,
            "name": self.name,
            "leader_agent_id": self.leader_agent_id,
            "avatar_url": self.avatar_url,
            "instructions": self.instructions,
            "status": self.status,
            "created_by": self.created_by,
            "archive_reason": self.archive_reason,
            "archived_at": self.archived_at.isoformat() if self.archived_at else None,
            "last_evaluated_at": self.last_evaluated_at.isoformat() if self.last_evaluated_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class SquadMember(Base):
    """成员池：Agent 与人混编；入池不授予调用权（委派仍按链顶人类逐次判定）。"""

    __tablename__ = "squad_members"
    __table_args__ = (
        UniqueConstraint("squad_id", "member_kind", "member_id", name="ux_squad_member"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    squad_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    member_kind: Mapped[str] = mapped_column(String(16), default="agent", index=True)
    # agent | member
    member_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # v23（multica 迁移）：成员角色（member / leader / expert-reviewer）；'' = 未标注
    role: Mapped[str] = mapped_column(String(32), default="")
    # R25-11（v25）：主档 squad_member 注的 created_by（入池动作留痕，'' = 历史行无主）
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "squad_id": self.squad_id,
            "role": self.role or "",
            "member_kind": self.member_kind,
            "member_id": self.member_id,
            "created_by": self.created_by or "",
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
