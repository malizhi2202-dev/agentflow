"""Bounded private group uploads; opaque storage, current ACL, durable cleanup."""
import codecs
import datetime
import hashlib
import os
import re
import stat
import uuid
from pathlib import Path
from urllib.parse import quote
from fastapi import HTTPException
from sqlalchemy import case,func
import config
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from models.conversation_media import ConversationAttachment,ConversationAttachmentCleanup
from models.workspace import WorkspaceMember
from services.conversation_access import require_group_member
from services.task_attachments import sanitize_filename,new_attachment_id
from time_utils import utcnow

CHUNK_BYTES=64*1024


def attachment_path(workspace_id,conversation_id,attachment_id,*,create=False):
    if str(uuid.UUID(attachment_id))!=attachment_id:
        raise ValueError('invalid attachment identity')
    root=os.path.realpath(config.GROUP_ATTACHMENT_UPLOAD_ROOT)
    folder=os.path.join(root,str(int(workspace_id)),str(int(conversation_id)))
    for part in (os.path.dirname(folder),folder):
        if os.path.islink(part):raise ValueError('invalid attachment directory')
    if create:os.makedirs(folder,mode=0o700,exist_ok=True)
    if os.path.commonpath((root,os.path.realpath(folder)))!=root:
        raise ValueError('attachment directory outside root')
    return os.path.join(folder,attachment_id+'.upload')


def metadata(row,workspace_id):
    return {'id':row.id,'conversation_id':row.conversation_id,'message_id':row.message_id,
        'filename':row.filename,'content_type':row.content_type,'size_bytes':row.size_bytes,
        'sha256':row.sha256,'status':row.status,
        'download_url':f'/api/chat/groups/{row.conversation_id}/attachments/{row.id}?workspace_id={workspace_id}'}


def normalize_attachment_ids(value):
    if not isinstance(value,list) or len(value)>10 or any(not isinstance(item,str) for item in value):
        raise HTTPException(400,'attachment_ids必须为最多10个附件ID的数组')
    try:
        if len(set(value))!=len(value) or any(str(uuid.UUID(item))!=item for item in value):
            raise ValueError()
    except (ValueError,AttributeError):
        raise HTTPException(400,'附件ID必须为不重复的规范UUID')
    return sorted(value)


def attachments_for_binding(db,conversation_id,uploader_id,attachment_ids):
    """Caller holds the conversation lock; validate the full set before binding."""
    if not attachment_ids:return []
    rows=db.query(ConversationAttachment).filter(ConversationAttachment.conversation_id==conversation_id,
        ConversationAttachment.uploader_id==uploader_id,ConversationAttachment.id.in_(attachment_ids)
        ).order_by(ConversationAttachment.id).populate_existing().with_for_update().all()
    now=utcnow()
    if len(rows)!=len(attachment_ids) or any(row.status!='uploaded' or
            (row.message_id is None and row.expires_at<=now) for row in rows):
        raise HTTPException(404,'附件不存在或当前不可发送')
    if any(row.message_id is not None for row in rows):
        raise HTTPException(409,'附件已经绑定到其他消息')
    return rows


def message_attachments(db,message_ids,workspace_id):
    result={message_id:[] for message_id in message_ids}
    if result:
        rows=db.query(ConversationAttachment).filter(ConversationAttachment.message_id.in_(result)
            ).order_by(ConversationAttachment.id).populate_existing().with_for_update().all()
        for row in rows:result[row.message_id].append(metadata(row,workspace_id))
    return result


def _member_snapshot(db,conversation,member,actor):
    workspace_member=db.query(WorkspaceMember).filter_by(workspace_id=conversation.workspace_id,user_id=actor['id']
        ).populate_existing().with_for_update().one()
    return (member.id,member.membership_version,workspace_member.id)


def reserve_upload(db,conversation_id,actor):
    conversation,member=require_group_member(db,conversation_id,actor,lock=True)
    occupied=db.query(func.sum(case((ConversationAttachment.status=='uploading',config.GROUP_ATTACHMENT_MAX_BYTES),
        else_=ConversationAttachment.size_bytes))).filter(ConversationAttachment.conversation_id==conversation.id,
        ConversationAttachment.status!='deleted').with_for_update().scalar() or 0
    pending=db.query(func.count(ConversationAttachment.id)).filter_by(conversation_id=conversation.id,uploader_id=actor['id'],
        message_id=None).filter(ConversationAttachment.status!='deleted').with_for_update().scalar() or 0
    if occupied+config.GROUP_ATTACHMENT_MAX_BYTES>config.GROUP_ATTACHMENT_QUOTA_BYTES or pending>=20:
        raise HTTPException(413,'群附件配额或未发送附件数量已达上限')
    attachment_id=new_attachment_id()
    snapshot=_member_snapshot(db,conversation,member,actor)
    workspace_id=conversation.workspace_id
    db.add(ConversationAttachment(id=attachment_id,conversation_id=conversation.id,uploader_id=actor['id'],
        expires_at=utcnow()+datetime.timedelta(hours=1)))
    db.commit()
    return attachment_id,workspace_id,snapshot


def detect_content_type(head,claimed):
    claimed=str(claimed or 'application/octet-stream').split(';')[0].strip().lower()
    detected=None
    for prefix,mime in ((b'\x89PNG\r\n\x1a\n','image/png'),(b'\xff\xd8\xff','image/jpeg'),
        (b'GIF87a','image/gif'),(b'GIF89a','image/gif'),(b'%PDF-','application/pdf'),(b'ID3','audio/mpeg')):
        if head.startswith(prefix):detected=mime;break
    if head.startswith(b'RIFF') and head[8:12]==b'WEBP':detected='image/webp'
    if head.startswith(b'RIFF') and head[8:12]==b'WAVE':detected='audio/wav'
    if head.startswith(b'OggS'):detected=claimed if claimed in ('audio/ogg','video/ogg') else 'audio/ogg'
    if head.startswith(b'\x1a\x45\xdf\xa3'):detected=claimed if claimed in ('audio/webm','video/webm') else 'video/webm'
    if head[4:8]==b'ftyp':detected=claimed if claimed in ('audio/mp4','video/mp4') else 'video/mp4'
    if head[:2] and len(head)>1 and head[0]==255 and head[1]&224==224 and detected is None:detected='audio/mpeg'
    generic=claimed in ('application/octet-stream','binary/octet-stream','')
    if detected:
        aliases={'image/jpg':'image/jpeg','audio/x-wav':'audio/wav'}
        if not generic and aliases.get(claimed,claimed)!=detected:
            raise HTTPException(415,'文件签名与声明类型不匹配')
        return detected
    if claimed.startswith(('image/','audio/','video/')) or claimed=='application/pdf':
        raise HTTPException(415,'文件签名与声明类型不匹配')
    if claimed.startswith('text/'):
        try:
            codecs.getincrementaldecoder('utf-8')().decode(head,final=False)
            if b'\0' in head:raise ValueError()
        except (UnicodeDecodeError,ValueError):raise HTTPException(415,'文本编码无效')
        return 'text/markdown' if claimed=='text/markdown' else 'text/plain'
    return 'application/octet-stream'


def store_upload_stream(workspace_id,conversation_id,attachment_id,source,content_type):
    path=attachment_path(workspace_id,conversation_id,attachment_id,create=True)
    temporary=path+'.part'
    if os.path.islink(temporary):raise ValueError('invalid temporary attachment path')
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0)
    size=0;digest=hashlib.sha256();detected=None
    try:
        with os.fdopen(os.open(temporary,flags,0o600),'wb') as output:
            while True:
                chunk=source.read(CHUNK_BYTES)
                if not chunk:break
                if detected is None:detected=detect_content_type(chunk[:4096],content_type)
                size+=len(chunk)
                if size>config.GROUP_ATTACHMENT_MAX_BYTES:
                    raise HTTPException(413,'附件超过单文件100MiB限额')
                if detected.startswith('image/') and size>20*1024*1024:
                    raise HTTPException(413,'图片超过20MiB限额')
                digest.update(chunk);output.write(chunk)
            if size==0:raise HTTPException(400,'不能上传空文件')
            output.flush();os.fsync(output.fileno())
        os.replace(temporary,path)
        return size,digest.hexdigest(),detected
    except BaseException:
        try:os.unlink(temporary)
        except FileNotFoundError:pass
        raise


def enqueue_cleanup(db,workspace_id,rows):
    for row in rows:
        if db.get(ConversationAttachmentCleanup,row.id) is None:
            db.add(ConversationAttachmentCleanup(id=row.id,workspace_id=workspace_id,conversation_id=row.conversation_id))
    db.flush()


def abandon_upload(db,workspace_id,conversation_id,attachment_id):
    db.rollback()
    row=db.query(ConversationAttachment).filter_by(id=attachment_id,conversation_id=conversation_id).with_for_update().first()
    if row:row.status='deleted'
    if db.get(ConversationAttachmentCleanup,attachment_id) is None:
        db.add(ConversationAttachmentCleanup(id=attachment_id,workspace_id=workspace_id,conversation_id=conversation_id))
    db.commit()


def finalize_upload(db,conversation_id,actor,attachment_id,snapshot,filename,stored):
    conversation,member=require_group_member(db,conversation_id,actor,lock=True)
    if snapshot!=_member_snapshot(db,conversation,member,actor):raise HTTPException(404,'上传成员关系已失效')
    row=db.query(ConversationAttachment).filter_by(id=attachment_id,conversation_id=conversation.id,uploader_id=actor['id'],
        status='uploading').populate_existing().with_for_update().first()
    if row is None or row.expires_at<=utcnow():raise HTTPException(409,'上传已过期')
    row.filename=sanitize_filename(filename)
    if not row.filename:raise HTTPException(400,'文件名不能为空')
    row.size_bytes,row.sha256,row.content_type=stored
    row.status='uploaded';row.expires_at=utcnow()+datetime.timedelta(hours=24)
    result=metadata(row,conversation.workspace_id)
    db.commit()
    return result


def require_attachment(db,conversation_id,attachment_id,actor):
    conversation,member=require_group_member(db,conversation_id,actor,lock=True)
    row=db.query(ConversationAttachment).filter_by(id=attachment_id,conversation_id=conversation.id
        ).populate_existing().with_for_update().first()
    if (row is None or row.status in ('deleted','uploading') or
        (row.message_id is None and (row.uploader_id!=actor['id'] or row.expires_at<=utcnow()))):
        raise HTTPException(404,'附件不存在')
    return conversation,member,row


def list_attachments(db,conversation_id,actor):
    conversation,_=require_group_member(db,conversation_id,actor,lock=True)
    rows=db.query(ConversationAttachment).filter(ConversationAttachment.conversation_id==conversation.id,
        ConversationAttachment.status=='uploaded',
        (ConversationAttachment.message_id.isnot(None))|((ConversationAttachment.uploader_id==actor['id'])&
        (ConversationAttachment.expires_at>utcnow()))).order_by(ConversationAttachment.created_at.desc()).limit(100
        ).populate_existing().with_for_update().all()
    return {'attachments':[metadata(row,conversation.workspace_id) for row in rows]}


def delete_attachment(db,conversation_id,attachment_id,actor):
    conversation,member,row=require_attachment(db,conversation_id,attachment_id,actor)
    if row.uploader_id!=actor['id'] and member.role not in ('owner','admin'):raise HTTPException(403,'无权删除附件')
    row.status='deleted';enqueue_cleanup(db,conversation.workspace_id,[row])
    event=None
    if row.message_id is not None:
        from services.chat_events import record_chat_event
        event=record_chat_event(db,conversation.id,'attachment.deleted',{'attachment_id':row.id,'message_id':row.message_id})
        db.flush()
    workspace_id,event_id=conversation.workspace_id,event.id if event else None
    db.commit()
    if event_id:
        from services.group_cache import notify_committed
        notify_committed(workspace_id,conversation_id,event_id)


def open_download(db,conversation_id,attachment_id,actor,range_header=None):
    conversation,member,row=require_attachment(db,conversation_id,attachment_id,actor)
    fd=None
    try:
        path=attachment_path(conversation.workspace_id,conversation.id,row.id)
        if os.path.islink(path):raise OSError('symlink not allowed')
        fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0))
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size!=row.size_bytes:raise OSError()
    except (OSError,ValueError):
        if fd is not None:os.close(fd)
        raise HTTPException(404,'附件文件不存在')
    size=row.size_bytes;start,end=0,size-1
    try:
        if range_header:
            match=re.fullmatch(r'bytes=(\d*)-(\d*)',range_header)
            if not match or not any(match.groups()):raise ValueError()
            left,right=match.groups()
            if left:start=int(left);end=min(int(right),size-1) if right else size-1
            else:
                suffix=int(right)
                if suffix<=0:raise ValueError()
                start=max(0,size-suffix)
            if start>=size or start>end:raise ValueError()
    except ValueError:
        os.close(fd);raise HTTPException(416,'范围无效',headers={'Content-Range':f'bytes */{size}'})
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Accept-Ranges':'bytes',
        'Content-Length':str(end-start+1),'Content-Disposition':"attachment; filename*=UTF-8''"+quote(row.filename,safe='')}
    if range_header:headers['Content-Range']=f'bytes {start}-{end}/{size}'
    snapshot=_member_snapshot(db,conversation,member,actor)
    return fd,start,end,headers,row.content_type,snapshot


def iter_download(session_factory,fd,start,end,conversation_id,attachment_id,actor,snapshot):
    try:
        os.lseek(fd,start,os.SEEK_SET);remaining=end-start+1
        while remaining:
            with session_factory() as db:
                try:
                    conversation,member,_=require_attachment(db,conversation_id,attachment_id,actor)
                    if snapshot!=_member_snapshot(db,conversation,member,actor):return
                    data=os.read(fd,min(1024*1024,remaining))
                except HTTPException:return
            if not data:return
            remaining-=len(data);yield data
    finally:os.close(fd)


def parse_group_attachment(session_factory,conversation_id,attachment_id,actor):
    """受控解析入口；调用方放后台线程，不跨子进程持有DB事务。"""
    from services.document_ingestion import extract_document,DocumentParseError
    with session_factory() as db:
        conversation,member,row=require_attachment(db,conversation_id,attachment_id,actor)
        filename,digest=row.filename,row.sha256
        extension=os.path.splitext(filename)[1].lower()
        if row.content_type=='application/pdf':extension='.pdf'
        elif row.content_type=='text/markdown':extension='.md'
        elif row.content_type=='text/plain' and extension not in ('.txt','.md','.py','.js','.json','.csv'):
            extension='.txt'
        fd,_,_,_,_,snapshot=open_download(db,conversation_id,attachment_id,actor)
    failure=None
    try:
        try:
            result=extract_document(None,extension,fd=fd)
        except DocumentParseError as exc:
            failure=exc
    finally:
        os.close(fd)
    # 解析过程中退出再加入、撤销工作区权限或删除文件，均不能拿到旧任务结果。
    with session_factory() as db:
        conversation,member,row=require_attachment(db,conversation_id,attachment_id,actor)
        if snapshot!=_member_snapshot(db,conversation,member,actor) or row.sha256!=digest:
            raise HTTPException(404,'附件不存在或解析授权已失效')
        if failure is not None:
            raise failure
        for segment in result['segments']:
            segment['location']={'attachment_id':attachment_id,**segment['location']}
        for gap in result['gaps']:
            gap['location']={'attachment_id':attachment_id,**gap['location']}
        result['source']={'attachment_id':attachment_id,'filename':filename,'sha256':digest}
        return result


def process_pending_cleanup(db,*,limit=100):
    expired=db.query(ConversationAttachment.id).filter(ConversationAttachment.message_id.is_(None),
        ConversationAttachment.status!='deleted',ConversationAttachment.expires_at<=utcnow()).limit(limit).all()
    for (attachment_id,) in expired:
        row=db.query(ConversationAttachment).filter_by(id=attachment_id).with_for_update().first()
        if row is None or row.message_id is not None or row.status=='deleted' or row.expires_at>utcnow():continue
        conversation=db.get(Conversation,row.conversation_id)
        if conversation:
            row.status='deleted';enqueue_cleanup(db,conversation.workspace_id,[row])
    db.commit()
    pending=db.query(ConversationAttachmentCleanup).order_by(ConversationAttachmentCleanup.created_at).limit(limit
        ).with_for_update(skip_locked=True).all()
    completed=0
    for row in pending:
        row.attempts+=1
        try:
            path=attachment_path(row.workspace_id,row.conversation_id,row.id)
            for candidate in (path,path+'.part'):
                try:os.unlink(candidate)
                except FileNotFoundError:pass
        except (OSError,ValueError) as exc:
            row.last_error=type(exc).__name__
            continue
        attachment=db.get(ConversationAttachment,row.id)
        if attachment and attachment.message_id is None and attachment.status=='deleted':db.delete(attachment)
        db.delete(row);completed+=1
    db.commit()
    return completed
