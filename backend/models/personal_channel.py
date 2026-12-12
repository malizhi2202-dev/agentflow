"""Personal assistant bindings are never Agent channel credentials."""
from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, BigInteger
from sqlalchemy.orm import Mapped, mapped_column
from models import Base


class PersonalChannel(Base):
    __tablename__ = "personal_channels"
    __table_args__ = (UniqueConstraint("user_id", "provider"),
                      UniqueConstraint("provider", "sender_hash"))
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(16))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sender_hash: Mapped[str | None] = mapped_column(String(64))
    pair_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    expires: Mapped[int] = mapped_column(BigInteger, default=0)
    credentials: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    generation: Mapped[str] = mapped_column(String(32))


class PersonalBot(Base):
    __tablename__ = "personal_bots"
    provider: Mapped[str] = mapped_column(String(16), primary_key=True)
    credentials: Mapped[str] = mapped_column(Text)


class PersonalEvent(Base):
    __tablename__ = "personal_channel_events"
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    created: Mapped[int] = mapped_column(BigInteger, index=True)
