"""结构化提及；消息及目标成员必须属于同一会话。"""
from sqlalchemy import ForeignKeyConstraint, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class MessageMention(Base):
    __tablename__ = "message_mentions"
    __table_args__ = (
        UniqueConstraint("message_id", "target_member_id", name="ux_message_mentions_target"),
        ForeignKeyConstraint(
            ["conversation_id", "message_id"], ["messages.conversation_id", "messages.id"],
            name="fk_message_mentions_message", ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["conversation_id", "target_member_id"],
            ["conversation_members.conversation_id", "conversation_members.id"],
            name="fk_message_mentions_member", ondelete="RESTRICT"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, nullable=False)
    message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    target_member_id: Mapped[int] = mapped_column(Integer, nullable=False)

    def to_dict(self) -> dict:
        return {"message_id": self.message_id, "target_member_id": self.target_member_id}
