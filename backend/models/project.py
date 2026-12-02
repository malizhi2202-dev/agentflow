"""项目 ORM 模型."""
from time_utils import utcnow
import datetime
from sqlalchemy import String, Integer, DateTime, Date, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from models import Base


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="ux_projects_id_workspace"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="RESTRICT", name="fk_projects_workspace"),
        nullable=False, default=1, server_default="1", index=True,
    )
    # 协作负责人不参与数据所有权/鉴权；owner_id 仍是权限边界。
    lead_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    lead_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    requirement_raw: Mapped[str] = mapped_column(Text, default="")
    requirement_type: Mapped[str] = mapped_column(String(16), default="text")  # text | api_doc | markdown | legacy
    parsed_summary: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon: Mapped[str | None] = mapped_column(String(64), nullable=True)
    priority: Mapped[str] = mapped_column(String(16), default="none")
    planning_status: Mapped[str] = mapped_column(String(16), default="planned")
    start_date: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    agent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("agents.id"), nullable=True)
    workflow_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("workflows.id"), nullable=True)
    orchestration_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("orchestration_instances.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|running|completed|error|stopped|cancelled
    visibility: Mapped[str] = mapped_column(String(16), default="private")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "owner_id": self.owner_id, "workspace_id": self.workspace_id, "lead_kind": self.lead_kind,
            "lead_id": self.lead_id, "name": self.name,
            "requirement_raw": self.requirement_raw, "requirement_type": self.requirement_type,
            "parsed_summary": self.parsed_summary,
            "description": self.description, "icon": self.icon,
            "priority": self.priority, "planning_status": self.planning_status,
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "agent_id": self.agent_id, "workflow_id": self.workflow_id,
            "orchestration_id": self.orchestration_id,
            "status": self.status, "visibility": self.visibility,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ProjectMember(Base):
    """Explicit user access to a project; membership never transfers ownership."""
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="ux_project_members_project_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    added_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self, user: dict | None = None) -> dict:
        return {
            "id": self.id, "project_id": self.project_id, "user_id": self.user_id,
            "name": (user or {}).get("name") or self.user_id,
            "active": bool((user or {}).get("active", False)),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
