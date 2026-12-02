"""Private conversation attachment metadata and deletion intents that outlive it."""
import datetime
from sqlalchemy import CheckConstraint,ForeignKey,ForeignKeyConstraint,Integer,String,text
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped,mapped_column
from models import Base
from time_utils import utcnow


class ConversationAttachment(Base):
    __tablename__='conversation_attachments'
    __table_args__=(
        ForeignKeyConstraint(['conversation_id','message_id'],['messages.conversation_id','messages.id'],
            name='fk_conversation_attachments_message',ondelete='RESTRICT'),
        CheckConstraint('size_bytes>=0',name='ck_conversation_attachments_size'),
    )
    id: Mapped[str]=mapped_column(String(36),primary_key=True)
    conversation_id: Mapped[int]=mapped_column(Integer,ForeignKey('conversations.id',ondelete='RESTRICT'),nullable=False,index=True)
    message_id: Mapped[int | None]=mapped_column(Integer,nullable=True)
    uploader_id: Mapped[str]=mapped_column(String(64),nullable=False,index=True)
    filename: Mapped[str]=mapped_column(String(255),nullable=False,default='upload',server_default='upload')
    content_type: Mapped[str]=mapped_column(String(128),nullable=False,default='application/octet-stream',server_default='application/octet-stream')
    size_bytes: Mapped[int]=mapped_column(Integer,nullable=False,default=0,server_default='0')
    sha256: Mapped[str]=mapped_column(String(64),nullable=False,default='',server_default='')
    status: Mapped[str]=mapped_column(String(16),nullable=False,default='uploading',server_default='uploading',index=True)
    created_at: Mapped[datetime.datetime]=mapped_column(DATETIME(fsp=6),nullable=False,default=utcnow,server_default=text('CURRENT_TIMESTAMP(6)'))
    expires_at: Mapped[datetime.datetime]=mapped_column(DATETIME(fsp=6),nullable=False,index=True)


class ConversationAttachmentCleanup(Base):
    __tablename__='conversation_attachment_cleanups'
    id: Mapped[str]=mapped_column(String(36),primary_key=True)
    workspace_id: Mapped[int]=mapped_column(Integer,nullable=False)
    conversation_id: Mapped[int]=mapped_column(Integer,nullable=False)
    attempts: Mapped[int]=mapped_column(Integer,nullable=False,default=0,server_default='0')
    last_error: Mapped[str]=mapped_column(String(128),nullable=False,default='',server_default='')
    created_at: Mapped[datetime.datetime]=mapped_column(DATETIME(fsp=6),nullable=False,default=utcnow,server_default=text('CURRENT_TIMESTAMP(6)'))
