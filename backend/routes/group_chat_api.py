"""Group routes never pass through owner-only private chat services."""
import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from auth import get_current_user
from database import get_db
from services.workspaces import user_in_workspace
from services import group_conversations as groups
from services import group_dispatch
from services import group_auto_routing

router = APIRouter(prefix='/api/chat/groups', tags=['group-chat'])


def actor(request: Request, db: Session = Depends(get_db)):
    requested = request.headers.get('X-Workspace-ID', request.query_params.get('workspace_id'))
    return user_in_workspace(db, get_current_user(request), requested)


@router.post('', status_code=201)
def create_group(payload: dict, user=Depends(actor), db: Session = Depends(get_db)):
    return groups.create_group(db, user, payload.get('title'))


@router.get('')
def list_groups(user=Depends(actor), db: Session = Depends(get_db)):
    return groups.list_groups(db, user)


@router.delete('/{conversation_id}', status_code=204)
def delete_group(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    groups.delete_group(db, conversation_id, user)
    return Response(status_code=204)


@router.get('/{conversation_id}/members')
def list_members(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return groups.list_members(db, conversation_id, user)


@router.post('/{conversation_id}/members', status_code=201)
def add_member(conversation_id: int, payload: dict, user=Depends(actor), db: Session = Depends(get_db)):
    return groups.add_member(db, conversation_id, user, payload)


@router.delete('/{conversation_id}/members/{member_id}', status_code=204)
def remove_member(conversation_id: int, member_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    groups.remove_member(db, conversation_id, user, member_id)
    return Response(status_code=204)


@router.post('/{conversation_id}/leave', status_code=204)
def leave(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    groups.remove_member(db, conversation_id, user, leave=True)
    return Response(status_code=204)


@router.put('/{conversation_id}/owner')
def transfer_owner(conversation_id: int, payload: dict, user=Depends(actor), db: Session = Depends(get_db)):
    return groups.transfer_owner(db, conversation_id, user, payload.get('member_id'))


@router.put('/{conversation_id}/agent-grants/{agent_id}')
def grant_agent(conversation_id: int, agent_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return groups.set_agent_grant(db, conversation_id, agent_id, user)


@router.get('/{conversation_id}/agent-grants')
def list_agent_grants(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return groups.list_agent_grants(db, conversation_id, user)


@router.delete('/{conversation_id}/agent-grants/{agent_id}', status_code=204)
def revoke_agent(conversation_id: int, agent_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    groups.set_agent_grant(db, conversation_id, agent_id, user, revoke=True)
    return Response(status_code=204)


@router.get('/{conversation_id}/policy')
def get_group_policy(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return group_dispatch.get_policy(db, conversation_id, user)


@router.put('/{conversation_id}/policy')
def set_group_policy(conversation_id: int, payload: dict,
                     user=Depends(actor), db: Session = Depends(get_db)):
    return group_dispatch.set_policy(db, conversation_id, user, payload)


@router.get('/{conversation_id}/routing-config')
def get_group_routing_config(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return group_auto_routing.get_routing_config(db, conversation_id, user)


@router.put('/{conversation_id}/routing-config')
def set_group_routing_config(conversation_id: int, payload: dict,
                             user=Depends(actor), db: Session = Depends(get_db)):
    return group_auto_routing.set_routing_config(db, conversation_id, user, payload)


@router.get('/{conversation_id}/routing-jobs/{job_id}')
def get_group_routing_job(conversation_id: int, job_id: int,
                          user=Depends(actor), db: Session = Depends(get_db)):
    return group_auto_routing.get_route_job(db, conversation_id, job_id, user)


@router.get('/{conversation_id}/routing-jobs')
def list_group_routing_jobs(conversation_id: int, before_id: int | None = Query(None, ge=1),
                            limit: int = Query(50, ge=1, le=100), status: str | None = None,
                            user=Depends(actor), db: Session = Depends(get_db)):
    return group_auto_routing.list_route_jobs(db, conversation_id, user,
        before_id=before_id, limit=limit, status=status)


@router.post('/{conversation_id}/routing-jobs/{job_id}/confirm')
def confirm_group_routing_job(conversation_id: int, job_id: int, payload: dict,
                              user=Depends(actor), db: Session = Depends(get_db)):
    return group_auto_routing.confirm_route_job(db, conversation_id, job_id, user, payload)


@router.get('/{conversation_id}/routing-rules')
def list_group_routing_rules(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return group_dispatch.list_rules(db, conversation_id, user)


@router.post('/{conversation_id}/routing-rules', status_code=201)
def create_group_routing_rule(conversation_id: int, payload: dict,
                              user=Depends(actor), db: Session = Depends(get_db)):
    return group_dispatch.create_rule(db, conversation_id, user, payload)


@router.patch('/{conversation_id}/routing-rules/{rule_id}')
def change_group_routing_rule(conversation_id: int, rule_id: int, payload: dict,
                              user=Depends(actor), db: Session = Depends(get_db)):
    return group_dispatch.change_rule(db, conversation_id, rule_id, user, payload)


@router.delete('/{conversation_id}/routing-rules/{rule_id}', status_code=204)
def revoke_group_routing_rule(conversation_id: int, rule_id: int,
                              version: int = Query(..., ge=1),
                              policy_revision: int = Query(..., ge=0),
                              user=Depends(actor), db: Session = Depends(get_db)):
    group_dispatch.change_rule(db, conversation_id, rule_id, user,
        {'version': version, 'policy_revision': policy_revision}, revoke=True)
    return Response(status_code=204)


@router.post('/{conversation_id}/messages', status_code=201)
def send_message(conversation_id: int, payload: dict, response: Response,
                 user=Depends(actor), db: Session = Depends(get_db)):
    result, created = groups.send_group_message(db, conversation_id, user, payload)
    response.status_code = 201 if created else 200
    return result


@router.get('/{conversation_id}/messages')
def list_messages(conversation_id: int, before_id: int | None = Query(None, ge=1),
                  after_id: int | None = Query(None, ge=1), limit: int = Query(50, ge=1, le=100),
                  user=Depends(actor), db: Session = Depends(get_db)):
    return groups.list_group_messages(db, conversation_id, user,
        before_id=before_id, after_id=after_id, limit=limit)


@router.get('/{conversation_id}/unread')
def unread(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return groups.group_unread(db, conversation_id, user)


@router.put('/{conversation_id}/read')
def mark_read(conversation_id: int, payload: dict, user=Depends(actor), db: Session = Depends(get_db)):
    return groups.mark_group_read(db, conversation_id, user, payload.get('last_read_message_id'))


async def _group_event_poll_sleep():
    await asyncio.sleep(.5)


@router.get('/{conversation_id}/events')
async def group_events(conversation_id: int, request: Request,
                       since_id: int | None = Query(None, ge=0, le=2**63 - 1),
                       max_polls: int = Query(120, ge=0, le=600)):
    # No request-scoped DB dependency: all connections/locks are released
    # before yielding bytes or waiting for the next batch.
    from database import SessionLocal
    from services import chat_events
    user = get_current_user(request)
    requested = request.headers.get('X-Workspace-ID', request.query_params.get('workspace_id'))
    def handshake():
        with SessionLocal() as db:
            current_actor = user_in_workspace(db, user, requested)
            tail, membership = chat_events.group_event_tail(db, conversation_id, current_actor)
            return tail, {**current_actor, **membership}

    # MySQL can wait for a REST transaction whose dependency finalizer needs
    # this event loop. Keep the entire Session lifecycle inside the worker.
    tail, current_actor = await asyncio.to_thread(handshake)

    def read_next(cursor):
        with SessionLocal() as db:
            return chat_events.read_next_group_event(db, conversation_id, current_actor, cursor)
    header_cursor = request.headers.get('Last-Event-ID')
    try:
        cursor_start = since_id if since_id is not None else (int(header_cursor) if header_cursor is not None else tail)
        if not 0 <= cursor_start <= 2**63 - 1:
            raise ValueError()
    except ValueError:
        raise HTTPException(400, 'Last-Event-ID必须为非负整数')

    async def generate():
        cursor, polls = cursor_start, 0
        from services import group_cache
        opened = await group_cache.open_async_subscription(current_actor['workspace_id'], conversation_id)
        try:
            while True:
                if await request.is_disconnected():
                    return
                event = await asyncio.to_thread(read_next, cursor)
                if event is None:
                    return
                if event is not False:
                    cursor = event['id']
                    if event['visible']:
                        yield (f'id: {event["id"]}\nevent: {event["event"]}\ndata: '
                               f'{json.dumps(event["data"], ensure_ascii=False)}\n\n')
                    # Drain the durable backlog before sleeping.
                    continue
                if polls >= max_polls:
                    return
                polls += 1
                notified = (await group_cache.wait_async_subscription(opened[1], .5)
                            if opened else None)
                if notified is None:
                    if opened:
                        await opened[1].aclose()
                        await opened[0].aclose()
                        opened = None
                    await _group_event_poll_sleep()
        finally:
            if opened:
                await opened[1].aclose()
                await opened[0].aclose()

    return StreamingResponse(generate(), media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@router.post('/{conversation_id}/requests', status_code=201)
def admit_request(conversation_id: int, payload: dict, response: Response,
                  user=Depends(actor), db: Session = Depends(get_db)):
    from services.group_requests import admit_group_request
    result,created=admit_group_request(db,conversation_id,user,payload)
    response.status_code=201 if created else 200
    return result


@router.get('/{conversation_id}/requests')
def list_requests(conversation_id: int, before_id: int | None = Query(None, ge=1),
                  limit: int = Query(50, ge=1, le=100), user=Depends(actor), db: Session = Depends(get_db)):
    from services.group_requests import list_group_requests
    return list_group_requests(db,conversation_id,user,before_id=before_id,limit=limit)


@router.post('/{conversation_id}/requests/{request_id}/confirm')
def confirm_request(conversation_id: int, request_id: int, payload: dict,
                    user=Depends(actor), db: Session = Depends(get_db)):
    from services.group_requests import control_group_request
    return control_group_request(db, conversation_id, request_id, user, payload, action='confirm')


@router.post('/{conversation_id}/requests/{request_id}/cancel')
def cancel_request(conversation_id: int, request_id: int, payload: dict,
                   user=Depends(actor), db: Session = Depends(get_db)):
    from services.group_requests import control_group_request
    return control_group_request(db, conversation_id, request_id, user, payload, action='cancel')


@router.get('/{conversation_id}/my-actions')
def list_my_group_actions(conversation_id: int, limit: int = Query(30, ge=1, le=100),
                          user=Depends(actor), db: Session = Depends(get_db)):
    """聚合当前群内与当前登录成员相关的 @提及、全员通知与待确认群请求（供「待我处理」Tab 展示）."""
    from models.conversation_member import ConversationMember, ConversationMemberState
    from models.group_request import GroupRequest
    from models.message import Message
    from models.message_mention import MessageMention

    # 先通过既有 list_members 完成群存在性与当前用户成员权限校验
    groups.list_members(db, conversation_id, user)

    my_member = db.query(ConversationMember).filter(
        ConversationMember.conversation_id == conversation_id,
        ConversationMember.user_id == user['id'],
        ConversationMember.left_at.is_(None),
    ).first()
    if my_member is None:
        return {'items': [], 'counts': {'mentions': 0, 'requests': 0, 'total': 0}}

    state = db.query(ConversationMemberState).filter_by(
        conversation_id=conversation_id, user_id=user['id'],
    ).first()
    last_read_id = int(getattr(state, 'last_read_message_id', 0) or 0)

    mention_msg_ids = [
        row.message_id
        for row in db.query(MessageMention.message_id).filter(
            MessageMention.conversation_id == conversation_id,
            MessageMention.target_member_id == my_member.id,
        ).order_by(MessageMention.message_id.desc()).limit(limit).all()
    ]
    mention_all_ids = [
        row.id
        for row in db.query(Message.id).filter(
            Message.conversation_id == conversation_id,
            Message.mention_all == True,
            Message.sender_user_id != user['id'],
        ).order_by(Message.id.desc()).limit(limit).all()
    ]
    merged_msg_ids = sorted(set(mention_msg_ids) | set(mention_all_ids), reverse=True)[:limit]
    mention_messages = (
        db.query(Message).filter(Message.id.in_(merged_msg_ids)).order_by(Message.id.desc()).all()
        if merged_msg_ids else []
    )

    pending_requests = db.query(GroupRequest).filter(
        GroupRequest.conversation_id == conversation_id,
        GroupRequest.status.in_(('pending', 'awaiting_confirmation', 'needs_human')),
        (GroupRequest.assignee_member_id == my_member.id) | (GroupRequest.requester_user_id == user['id']),
    ).order_by(GroupRequest.id.desc()).limit(limit).all()

    items: list[dict] = []
    for req in pending_requests:
        items.append({
            'id': f'request:{req.id}',
            'kind': 'request',
            'request_id': req.id,
            'message_id': req.source_message_id,
            'status': req.status,
            'work_item_id': req.work_item_id,
            'unread': True,
            'title': f'待确认群协作请求 #{req.id}',
            'excerpt': f'状态：{req.status} · 来源消息 #{req.source_message_id}',
            'created_at': req.created_at.isoformat() if req.created_at else None,
        })

    for msg in mention_messages:
        if msg.sender_user_id == user['id']:
            continue
        items.append({
            'id': f'mention:{msg.id}',
            'kind': 'mention_all' if msg.mention_all and msg.id not in mention_msg_ids else 'mention',
            'message_id': msg.id,
            'sender_user_id': msg.sender_user_id,
            'agent_id': msg.agent_id,
            'unread': msg.id > last_read_id,
            'title': '@全员 通知' if (msg.mention_all and msg.id not in mention_msg_ids) else '@提及我的消息',
            'excerpt': (msg.content or '')[:140],
            'created_at': msg.created_at.isoformat() if msg.created_at else None,
        })

    return {
        'items': items[:limit],
        'counts': {
            'mentions': sum(1 for item in items if item['kind'] in ('mention', 'mention_all')),
            'requests': len(pending_requests),
            'unread_mentions': sum(1 for item in items if item['kind'] in ('mention', 'mention_all') and item['unread']),
            'total': len(items[:limit]),
        },
    }


@router.post('/{conversation_id}/attachments',status_code=201)
async def upload_attachment(conversation_id: int,request: Request):
    from starlette.formparsers import MultiPartParser,MultiPartException
    from starlette.datastructures import UploadFile
    from starlette.concurrency import run_in_threadpool
    from services import conversation_media as media
    import config
    from database import SessionLocal
    authenticated=get_current_user(request)
    requested=request.headers.get('X-Workspace-ID',request.query_params.get('workspace_id'))
    def reserve():
        with SessionLocal() as db:
            user=user_in_workspace(db,authenticated,requested)
            return user,media.reserve_upload(db,conversation_id,user)
    user,(attachment_id,workspace_id,snapshot)=await asyncio.to_thread(reserve)
    def finalize(filename,stored):
        with SessionLocal() as db:
            return media.finalize_upload(db,conversation_id,user,attachment_id,snapshot,filename,stored)
    def abandon():
        with SessionLocal() as db:
            media.abandon_upload(db,workspace_id,conversation_id,attachment_id)
    form=None
    try:
        if not request.headers.get('content-type','').lower().startswith('multipart/form-data'):
            raise HTTPException(400,'需要multipart文件上传')
        class BoundedParser(MultiPartParser):
            def on_part_begin(self):
                self.header_bytes=0
                super().on_part_begin()
            def on_header_field(self,data,start,end):
                self.header_bytes+=end-start
                if self.header_bytes>16384:raise MultiPartException('header-limit')
                super().on_header_field(data,start,end)
            def on_header_value(self,data,start,end):
                self.header_bytes+=end-start
                if self.header_bytes>16384:raise MultiPartException('header-limit')
                super().on_header_value(data,start,end)
        async def bounded_body():
            received=0
            async for chunk in request.stream():
                received+=len(chunk)
                if received>config.GROUP_ATTACHMENT_MAX_BYTES+65536:raise MultiPartException('upload-limit')
                yield chunk
        parser=BoundedParser(request.headers,bounded_body(),max_files=1,max_fields=0,max_part_size=1024)
        try:
            form=await parser.parse()
        except MultiPartException as exc:
            raise HTTPException(413 if str(exc) in ('header-limit','upload-limit') else 400,'上传内容无效或超限') from exc
        except BaseException:
            for partial in parser._files_to_close_on_error:partial.close()
            raise
        file=form.get('file')
        if len(form)!=1 or not isinstance(file,UploadFile):raise HTTPException(400,'只接受一个file附件')
        stored=await run_in_threadpool(media.store_upload_stream,workspace_id,conversation_id,attachment_id,
                                      file.file,file.content_type)
        return await asyncio.to_thread(finalize,file.filename,stored)
    except BaseException:
        await asyncio.to_thread(abandon)
        raise
    finally:
        if form is not None:await form.close()


@router.get('/{conversation_id}/attachments')
def list_attachments(conversation_id: int,user=Depends(actor),db: Session=Depends(get_db)):
    from services.conversation_media import list_attachments
    return list_attachments(db,conversation_id,user)


@router.api_route('/{conversation_id}/attachments/{attachment_id}',methods=['GET','HEAD'])
def download_attachment(conversation_id: int,attachment_id: str,request: Request):
    from database import SessionLocal
    from services import conversation_media as media
    import os
    requested=request.headers.get('X-Workspace-ID',request.query_params.get('workspace_id'))
    with SessionLocal() as db:
        user=user_in_workspace(db,get_current_user(request),requested)
        fd,start,end,headers,mime,snapshot=media.open_download(db,conversation_id,attachment_id,user,request.headers.get('range'))
    status=206 if request.headers.get('range') else 200
    if request.method=='HEAD':
        os.close(fd)
        return Response(headers=headers,media_type=mime,status_code=status)
    return StreamingResponse(media.iter_download(SessionLocal,fd,start,end,conversation_id,attachment_id,user,snapshot),
                             headers=headers,media_type=mime,status_code=status)


@router.delete('/{conversation_id}/attachments/{attachment_id}',status_code=204)
def delete_attachment(conversation_id: int,attachment_id: str,user=Depends(actor),db: Session=Depends(get_db)):
    from services.conversation_media import delete_attachment
    delete_attachment(db,conversation_id,attachment_id,user)
    return Response(status_code=204)
