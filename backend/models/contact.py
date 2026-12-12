"""Private address book annotations and workspace member messages."""
import datetime
from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from models import Base
from time_utils import utcnow


class ContactPreference(Base):
    __tablename__ = "contact_preferences"
    __table_args__ = (UniqueConstraint("owner_member_id", "alias_key"),)
    owner_member_id: Mapped[int] = mapped_column(ForeignKey("workspace_members.id", ondelete="CASCADE"), primary_key=True)
    target: Mapped[str] = mapped_column(String(96), primary_key=True)
    favorite: Mapped[bool] = mapped_column(default=False)
    remark: Mapped[str] = mapped_column(String(48), default="")
    alias: Mapped[str] = mapped_column(String(24), default="")
    alias_key: Mapped[str | None] = mapped_column(String(64), nullable=True)


class PeerMessage(Base):
    __tablename__ = "peer_messages"
    __table_args__ = (Index("ix_peer_pair", "low_id", "high_id", "id"),
                      UniqueConstraint("sender_id", "client_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    low_id: Mapped[int] = mapped_column(ForeignKey("workspace_members.id", ondelete="CASCADE"))
    high_id: Mapped[int] = mapped_column(ForeignKey("workspace_members.id", ondelete="CASCADE"))
    sender_id: Mapped[int] = mapped_column(index=True)
    client_id: Mapped[str] = mapped_column(String(64))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
