"""Explicit live references from Projects/Agents to indexed knowledge sources."""
from time_utils import utcnow
import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class ProjectKnowledgeSourceMount(Base):
    __tablename__ = "project_knowledge_source_mounts"
    __table_args__ = (UniqueConstraint(
        "project_id", "knowledge_source_id", name="ux_project_knowledge_source_mount"
    ),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    knowledge_source_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mounted_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class AgentKnowledgeSourceMount(Base):
    __tablename__ = "agent_knowledge_source_mounts"
    __table_args__ = (UniqueConstraint(
        "agent_id", "knowledge_source_id", name="ux_agent_knowledge_source_mount"
    ),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    knowledge_source_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mounted_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
