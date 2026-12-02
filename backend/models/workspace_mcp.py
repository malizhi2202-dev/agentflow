"""Workspace-owned MCP servers and per-workspace Agent assignments."""
from time_utils import utcnow

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class WorkspaceMcpServer(Base):
    __tablename__ = "workspace_mcp_servers"
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="ux_workspace_mcp_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[object] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class AgentWorkspaceMcp(Base):
    __tablename__ = "agent_workspace_mcp"
    __table_args__ = (
        UniqueConstraint("workspace_id", "agent_id", "server_id", name="ux_agent_workspace_mcp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    server_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspace_mcp_servers.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow, nullable=False)
