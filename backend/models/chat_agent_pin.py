"""Per-user, per-workspace Agent shortcuts shown in the conversation center."""
import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from models import Base
from time_utils import utcnow


class ChatAgentPin(Base):
    __tablename__ = "chat_agent_workspace_pins"
    __table_args__ = (
        UniqueConstraint("workspace_id", "owner_id", "agent_id",
                         name="ux_chat_agent_workspace_pins_scope_agent"),
        Index("ix_chat_agent_workspace_pins_scope_position",
              "workspace_id", "owner_id", "position", "agent_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False,
    )
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
