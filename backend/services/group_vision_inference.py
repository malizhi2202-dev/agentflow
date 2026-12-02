"""Tool-free vision HTTP adapter for already authorized/preprocessed JPEGs.

No CLI credential, arbitrary URL, file lookup, queue claim or message publication.
Callers must authorize the source attachments and recheck them before publishing.
The connection object injects a database factory, never a raw API credential.
"""
from dataclasses import dataclass
import base64
import hashlib
import hmac
import json
import math
import time
import uuid

import httpx
from fastapi import HTTPException

RESPONSES_URL = 'https://api.openai.com/v1/responses'
MAX_IMAGES = 8
MAX_IMAGE_BYTES = 2 * 1024**2
MAX_TOTAL_IMAGE_BYTES = 8 * 1024**2
MAX_TOTAL_PIXELS = 12_000_000
MAX_RESPONSE_BYTES = 1024**2


@dataclass(frozen=True)
class VisionImage:
    jpeg: bytes
    source_id: str
    page: int | None = None


@dataclass(frozen=True)
class GroupVisionConnection:
    session_factory: object
    user_id: str
    workspace_id: int
    conversation_id: int
    agent_id: int


def _authorization(db, connection, *, credential=False):
    from models.agent import Agent
    from models.agent_grant import ConversationAgentGrant
    from models.conversation_member import ConversationMember
    from models.group_model_connection import GroupAgentModelGrant, GroupModelConnection
    from models.workspace import WorkspaceMember
    from services.conversation_access import require_group_member, can_invoke_group_agent
    from services.group_model_connections import _decrypt, MODEL
    actor = {'id': connection.user_id, 'workspace_id': connection.workspace_id}
    group, member = require_group_member(db, connection.conversation_id, actor, lock=True)
    if not can_invoke_group_agent(db, group.id, connection.agent_id, actor, lock=True):
        raise HTTPException(404, '群Agent不可调用')
    agent = db.query(Agent).filter_by(id=connection.agent_id).populate_existing().with_for_update().one()
    chat = db.query(ConversationAgentGrant).filter_by(conversation_id=group.id, agent_id=agent.id,
        revoked_at=None).populate_existing().with_for_update().one()
    grant = db.query(GroupAgentModelGrant).filter_by(conversation_id=group.id, agent_id=agent.id,
        revoked_at=None).populate_existing().with_for_update().first()
    if grant is None:
        raise HTTPException(409, '群Agent尚无应用模型授权')
    model = db.query(GroupModelConnection).filter_by(id=grant.connection_id, owner_id=agent.owner_id,
        workspace_id=group.workspace_id, provider='openai', auth_kind='api_key', status='catalog_verified',
        revoked_at=None).populate_existing().with_for_update().first()
    if (not model or grant.grantor_id != agent.owner_id or grant.connection_version != model.version
            or grant.chat_grant_version != chat.version or agent.status not in ('standby', 'running')
            or not MODEL.fullmatch(grant.model_slug) or not 1 <= grant.budget_tokens <= 1_000_000):
        raise HTTPException(409, '群模型授权已变化')
    target = db.query(ConversationMember).filter_by(conversation_id=group.id, agent_id=agent.id,
        left_at=None).populate_existing().with_for_update().one()
    workspace_member = db.query(WorkspaceMember).filter_by(workspace_id=group.workspace_id,
        user_id=connection.user_id).populate_existing().with_for_update().one()
    fence = {'group': group.id, 'workspace': group.workspace_id, 'user': connection.user_id,
        'membership': [workspace_member.id, member.id, member.membership_version],
        'agent': [agent.id, agent.owner_id, agent.runtime, target.id, target.membership_version],
        'chat': [chat.id, chat.version], 'grant': [grant.id, grant.version],
        'connection': [model.id, model.version], 'model_slug': grant.model_slug, 'budget_tokens': grant.budget_tokens}
    fingerprint = hashlib.sha256(json.dumps(fence, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return fence, fingerprint, _decrypt(model) if credential else None


def revalidate_vision_authorization(db, connection, expected_fingerprint):
    """Use inside publication transaction, together with current source ACL checks."""
    _, current, _ = _authorization(db, connection)
    if not isinstance(expected_fingerprint, str) or not hmac.compare_digest(current, expected_fingerprint):
        raise HTTPException(409, '视觉调用授权已变化')
    return current


def _jpeg_size(data):
    # Full decode belongs to the isolated preprocessor. Verify its bounded JPEG
    # header again without loading native image libraries in the web process.
    if not isinstance(data, bytes) or not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9'):
        raise HTTPException(400, '只接受已预处理的JPEG字节')
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, '图像超过单张限制')
    at = 2
    while at + 4 <= min(len(data), 65536):
        if data[at] != 255:
            break
        while at < len(data) and data[at] == 255:
            at += 1
        if at >= len(data):
            break
        marker = data[at];at += 1
        if marker in (0xDA, 0xD9):
            break
        length = int.from_bytes(data[at:at + 2], 'big')
        if length < 2 or at + length > len(data):
            break
        if marker in (0xC0, 0xC2):
            if length < 8 or data[at + 2] != 8:
                break
            height = int.from_bytes(data[at + 3:at + 5], 'big')
            width = int.from_bytes(data[at + 5:at + 7], 'big')
            if not 0 < width <= 1536 or not 0 < height <= 1536:
                raise HTTPException(413, '图像超过像素限制')
            return width, height
        at += length
    raise HTTPException(400, 'JPEG格式无效')


def _materials(prompt, images):
    try:
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode('utf-8')) > 32768:
            raise HTTPException(413, '视觉提示超过限制或为空')
    except UnicodeError:
        raise HTTPException(400, '视觉提示格式无效') from None
    if not isinstance(images, (list, tuple)) or not 0 < len(images) <= MAX_IMAGES:
        raise HTTPException(413, '每次视觉请求需要1至8张图像')
    content = [{'type': 'input_text', 'text': prompt}]
    manifest, seen, byte_count, pixels = [], set(), 0, 0
    for image in images:
        if not isinstance(image, VisionImage):
            raise HTTPException(400, '视觉材料格式无效')
        try:
            if str(uuid.UUID(image.source_id)) != image.source_id:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(400, '材料来源标识无效') from None
        if image.page is not None and (type(image.page) is not int or not 1 <= image.page <= 200):
            raise HTTPException(400, '材料页码无效')
        identity = (image.source_id, image.page)
        if identity in seen:
            raise HTTPException(400, '材料页重复')
        seen.add(identity)
        width, height = _jpeg_size(image.jpeg)
        byte_count += len(image.jpeg);pixels += width * height
        if byte_count > MAX_TOTAL_IMAGE_BYTES or pixels > MAX_TOTAL_PIXELS:
            raise HTTPException(413, '视觉材料总量超过限制')
        item = {'source_id': image.source_id, 'page': image.page, 'sha256': hashlib.sha256(image.jpeg).hexdigest(),
                'width': width, 'height': height}
        manifest.append(item)
        content.extend([{'type': 'input_text', 'text': json.dumps({'source_id': image.source_id, 'page': image.page})},
            {'type': 'input_image', 'detail': 'high', 'image_url': 'data:image/jpeg;base64,' + base64.b64encode(image.jpeg).decode('ascii')}])
    return content, manifest


def infer_group_images(connection, prompt, images, *, timeout=30):
    if not isinstance(connection, GroupVisionConnection):
        raise HTTPException(400, '需要应用授权连接')
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 30:
        raise HTTPException(400, '视觉调用超时配置无效')
    content, manifest = _materials(prompt, images)
    with connection.session_factory() as db:
        fence, fingerprint, credential = _authorization(db, connection, credential=True)
        db.rollback()  # release current membership/grant locks before HTTP
    body = {'model': fence['model_slug'], 'store': False, 'tools': [], 'tool_choice': 'none',
        'max_output_tokens': min(2048, fence['budget_tokens']), 'input': [{'role': 'user', 'content': content}]}
    try:
        deadline = time.monotonic() + timeout
        with httpx.Client(timeout=httpx.Timeout(min(5.0, timeout)), follow_redirects=False, trust_env=False) as client:
            with client.stream('POST', RESPONSES_URL, json=body, headers={
                    'Authorization': f'Bearer {credential}', 'Accept': 'application/json', 'Accept-Encoding': 'identity'}) as response:
                response.raise_for_status()
                if response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                    raise HTTPException(502, '视觉响应编码不可用')
                chunks, size = [], 0
                # Check each received transport chunk. A fixed-size iterator
                # can buffer a slow trickle indefinitely before yielding.
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise HTTPException(502, '视觉调用超时')
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise HTTPException(502, '视觉响应超过大小限制')
                    chunks.append(chunk)
        from services.group_openai_responses import _parse_response
        answer = _parse_response(b''.join(chunks))
    except httpx.HTTPError:
        raise HTTPException(502, '视觉模型调用暂不可用') from None
    with connection.session_factory() as db:
        revalidate_vision_authorization(db, connection, fingerprint)
        db.rollback()
    return {'answer': answer, 'materials': manifest, 'authorization_fingerprint': fingerprint,
            'capability_qualified': False}
