"""Explicit group model connections; never read or reuse Codex CLI auth."""
import base64
import hashlib
import os
import re
import time

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException

from models.agent import Agent
from models.agent_grant import ConversationAgentGrant
from models.group_model_connection import GroupAgentModelGrant, GroupModelConnection
from services.conversation_access import can_invoke_group_agent, require_group_member, require_workspace_member
from time_utils import utcnow

MODEL = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$')
MODEL_API = 'https://api.openai.com/v1'
MAX_CATALOG_BYTES = 1024 * 1024
MAX_CATALOG_MODELS = 1000


def _master_key():
    raw = os.environ.get('ENCRYPTION_KEY', '').encode()
    if len(raw) < 32:
        raise HTTPException(503, '模型连接加密服务未配置')
    return hashlib.sha256(raw).digest()


def _aad(row):
    return f'group-model:v1:{row.id}:{row.owner_id}:{row.workspace_id}:{row.version}'.encode()


def _encrypt(row, credential):
    nonce = os.urandom(12)
    return base64.b64encode(nonce + AESGCM(_master_key()).encrypt(nonce, credential.encode(), _aad(row))).decode()


def _decrypt(row):
    try:
        raw = base64.b64decode(row.credential_ciphertext, validate=True)
        return AESGCM(_master_key()).decrypt(raw[:12], raw[12:], _aad(row)).decode()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, '模型连接凭据不可用') from exc


def _connection_dict(row):
    return {'id': row.id, 'workspace_id': row.workspace_id, 'provider': row.provider,
        'auth_kind': row.auth_kind, 'status': row.status, 'version': row.version,
        'has_credential': bool(row.credential_ciphertext), 'executable': False,
        'verified_at': row.verified_at.isoformat() if row.verified_at else None,
        'revoked_at': row.revoked_at.isoformat() if row.revoked_at else None}


def _owned(db, connection_id, actor, *, lock=False):
    require_workspace_member(db, actor, lock=lock)
    query = db.query(GroupModelConnection).filter_by(id=connection_id, owner_id=actor['id'],
        workspace_id=actor['workspace_id'])
    if lock:
        query = query.populate_existing().with_for_update()
    row = query.first()
    if row is None:
        raise HTTPException(404, '模型连接不存在')
    return row


def create_connection(db, actor, payload):
    require_workspace_member(db, actor, lock=True)
    if not isinstance(payload, dict) or set(payload) != {'provider', 'api_key'} or payload.get('provider') != 'openai':
        raise HTTPException(400, '只支持显式 OpenAI API 连接')
    credential = payload.get('api_key')
    if not isinstance(credential, str) or not 8 <= len(credential) <= 512 or credential.strip() != credential:
        raise HTTPException(400, 'API 凭据格式无效')
    _master_key()
    row = GroupModelConnection(owner_id=actor['id'], workspace_id=actor['workspace_id'],
        credential_ciphertext='', status='unverified')
    db.add(row)
    db.flush()
    row.credential_ciphertext = _encrypt(row, credential)
    db.commit()
    return _connection_dict(row)


def list_connections(db, actor):
    require_workspace_member(db, actor, lock=True)
    rows = db.query(GroupModelConnection).filter_by(owner_id=actor['id'], workspace_id=actor['workspace_id'],
        revoked_at=None).order_by(GroupModelConnection.id.desc()).populate_existing().with_for_update().all()
    return {'items': [_connection_dict(row) for row in rows]}


def get_connection(db, connection_id, actor):
    row = _owned(db, connection_id, actor, lock=True)
    return _connection_dict(row)


def rotate_connection(db, connection_id, actor, payload):
    row = _owned(db, connection_id, actor, lock=True)
    if row.revoked_at is not None:
        raise HTTPException(409, '模型连接已撤销')
    if not isinstance(payload, dict) or set(payload) != {'api_key'}:
        raise HTTPException(400, '只接受新 API 凭据')
    credential = payload['api_key']
    if not isinstance(credential, str) or not 8 <= len(credential) <= 512 or credential.strip() != credential:
        raise HTTPException(400, 'API 凭据格式无效')
    _master_key()
    row.version += 1
    row.credential_ciphertext = _encrypt(row, credential)
    row.status, row.verified_at, row.updated_at = 'unverified', None, utcnow()
    db.commit()
    return _connection_dict(row)


def revoke_connection(db, connection_id, actor):
    row = _owned(db, connection_id, actor, lock=True)
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        row.version += 1
        row.updated_at = row.revoked_at
        db.commit()


def model_available(api_key, model_slug):
    """Catalog eligibility only; a successful model execution is a separate gate."""
    try:
        with httpx.Client(timeout=5.0, follow_redirects=False, trust_env=False) as client:
            response = client.get(f'{MODEL_API}/models/{model_slug}',
                headers={'Authorization': f'Bearer {api_key}', 'Accept': 'application/json'})
        if response.status_code in (400, 401, 403, 404):
            return False
        response.raise_for_status()
        payload = response.json()
        return isinstance(payload, dict) and payload.get('id') == model_slug
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, '模型目录暂不可用') from exc


def _fetch_model_ids(api_key):
    """Only official model IDs leave this transport; never expose upstream JSON."""
    try:
        deadline = time.monotonic() + 15
        with httpx.Client(timeout=httpx.Timeout(10.0, connect=5.0),
                          follow_redirects=False, trust_env=False) as client:
            with client.stream('GET', f'{MODEL_API}/models',
                    headers={'Authorization': f'Bearer {api_key}', 'Accept': 'application/json'}) as response:
                response.raise_for_status()
                chunks, size = [], 0
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise HTTPException(502, '模型目录获取超时')
                    size += len(chunk)
                    if size > MAX_CATALOG_BYTES:
                        raise HTTPException(502, '模型目录超过大小限制')
                    chunks.append(chunk)
        import json
        payload = json.loads(b''.join(chunks))
        if (not isinstance(payload, dict) or payload.get('object') != 'list'
                or not isinstance(payload.get('data'), list)
                or len(payload['data']) > MAX_CATALOG_MODELS
                or payload.get('has_more') is True):
            raise ValueError('invalid model catalog')
        return sorted({row['id'] for row in payload['data'] if isinstance(row, dict)
            and isinstance(row.get('id'), str) and MODEL.fullmatch(row['id'])})
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, UnicodeError) as exc:
        raise HTTPException(502, '模型目录暂不可用') from exc


def list_connection_models(db, connection_id, actor):
    """Owner-only live catalog, fenced against credential rotation/revocation."""
    row = _owned(db, connection_id, actor)
    if row.revoked_at is not None:
        raise HTTPException(409, '模型连接已撤销')
    version = row.version
    credential = _decrypt(row)
    db.rollback()  # no workspace/connection locks during external HTTP
    model_ids = _fetch_model_ids(credential)
    current = _owned(db, connection_id, actor, lock=True)
    if current.revoked_at is not None or current.version != version:
        raise HTTPException(409, '模型连接已变更，请重新获取目录')
    return {'connection_id': current.id, 'connection_version': current.version,
            'models': model_ids, 'executable': False}


def _grant_dict(row, connection, chat_grant, db, actor):
    available = bool(row.revoked_at is None and connection and connection.revoked_at is None
        and connection.status == 'catalog_verified' and connection.version == row.connection_version
        and chat_grant and chat_grant.revoked_at is None and chat_grant.version == row.chat_grant_version
        and can_invoke_group_agent(db, row.conversation_id, row.agent_id, actor, lock=True))
    return {'id': row.id, 'conversation_id': row.conversation_id, 'agent_id': row.agent_id,
        'connection_id': row.connection_id, 'model_slug': row.model_slug,
        'budget_tokens': row.budget_tokens, 'version': row.version,
        'target_available': available, 'executable': False}


def list_model_grants(db, conversation_id, actor):
    require_group_member(db, conversation_id, actor, lock=True)
    rows = db.query(GroupAgentModelGrant).filter_by(conversation_id=conversation_id,
        revoked_at=None).order_by(GroupAgentModelGrant.agent_id).populate_existing().with_for_update().all()
    items = []
    for row in rows:
        connection = db.query(GroupModelConnection).filter_by(id=row.connection_id).populate_existing().with_for_update().first()
        chat_grant = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation_id,
            agent_id=row.agent_id).populate_existing().with_for_update().first()
        items.append(_grant_dict(row, connection, chat_grant, db, actor))
    # Shared CLI routing uses the existing group chat grant, never an API key.
    from models.conversation_member import ConversationMember
    from services.group_execution_scope import group_runtime_available
    if group_runtime_available('codex'):
        configured = {item['agent_id'] for item in items}
        members = db.query(ConversationMember).filter_by(conversation_id=conversation_id,
            member_kind='agent', left_at=None).all()
        for member in members:
            agent = db.get(Agent, member.agent_id)
            if (agent and agent.runtime == 'codex' and agent.id not in configured
                    and can_invoke_group_agent(db, conversation_id, agent.id, actor, lock=True)):
                items.append({'agent_id': agent.id, 'connection_id': None,
                    'model_slug': agent.model_name or '', 'budget_tokens': 1024,
                    'target_available': True, 'executable': False,
                    'runtime': 'server_shared_codex'})
    return {'items': items}


def grant_model(db, conversation_id, agent_id, actor, payload):
    if not isinstance(payload, dict) or set(payload) != {'connection_id', 'model_slug', 'budget_tokens'}:
        raise HTTPException(400, '连接、固定模型和预算均为必填')
    connection_id = payload["connection_id"]
    model_slug = payload["model_slug"]
    budget = payload["budget_tokens"]
    if type(connection_id) is not int or connection_id < 1 or not isinstance(model_slug, str) or not MODEL.fullmatch(model_slug):
        raise HTTPException(400, '模型连接或名称无效')
    if type(budget) is not int or not 1 <= budget <= 1000000:
        raise HTTPException(400, '模型预算无效')
    # Probe outside DB locks. Recheck the credential version after reacquiring
    # workspace/group/grant locks, so a concurrent rotation cannot authorize it.
    candidate = _owned(db, connection_id, actor)
    if candidate.revoked_at is not None:
        raise HTTPException(409, '模型连接已撤销')
    credential, candidate_version = _decrypt(candidate), candidate.version
    db.rollback()
    if not model_available(credential, model_slug):
        raise HTTPException(409, '此连接不可使用所选模型')
    conversation, _ = require_group_member(db, conversation_id, actor, lock=True)
    agent = db.query(Agent).filter_by(id=agent_id, owner_id=actor['id']).populate_existing().with_for_update().first()
    connection = _owned(db, connection_id, actor, lock=True)
    if (agent is None or connection.revoked_at is not None or connection.version != candidate_version
            or connection.workspace_id != conversation.workspace_id
            or not can_invoke_group_agent(db, conversation_id, agent_id, actor, lock=True)):
        raise HTTPException(404, '群 Agent 或连接授权已失效')
    chat_grant = db.query(ConversationAgentGrant).filter_by(conversation_id=conversation_id,
        agent_id=agent_id, revoked_at=None).populate_existing().with_for_update().first()
    if chat_grant is None:
        raise HTTPException(404, '群 Agent 调用授权已失效')
    connection.status, connection.verified_at = 'catalog_verified', utcnow()
    row = db.query(GroupAgentModelGrant).filter_by(conversation_id=conversation_id,
        agent_id=agent_id).populate_existing().with_for_update().first()
    if row is None:
        row = GroupAgentModelGrant(conversation_id=conversation_id, agent_id=agent_id,
            connection_id=connection_id, model_slug=model_slug, budget_tokens=budget,
            chat_grant_version=chat_grant.version, connection_version=connection.version,
            grantor_id=actor['id'])
        db.add(row)
    else:
        if (row.revoked_at is not None or row.connection_id != connection_id or row.model_slug != model_slug
                or row.budget_tokens != budget or row.chat_grant_version != chat_grant.version
                or row.connection_version != connection.version):
            row.connection_id, row.model_slug, row.budget_tokens = connection_id, model_slug, budget
            row.chat_grant_version, row.connection_version = chat_grant.version, connection.version
            row.revoked_at, row.version, row.updated_at = None, row.version + 1, utcnow()
    db.commit()
    return _grant_dict(row, connection, chat_grant, db, actor)


def revoke_model_grant(db, conversation_id, agent_id, actor):
    conversation, member = require_group_member(db, conversation_id, actor, lock=True)
    row = db.query(GroupAgentModelGrant).filter_by(conversation_id=conversation.id,
        agent_id=agent_id).populate_existing().with_for_update().first()
    if row is None:
        raise HTTPException(404, '群模型授权不存在')
    agent = db.query(Agent).filter_by(id=agent_id).populate_existing().with_for_update().first()
    if actor['id'] != agent.owner_id and member.role not in ('owner', 'admin'):
        raise HTTPException(403, '无权撤销群模型授权')
    if row.revoked_at is None:
        row.revoked_at, row.version, row.updated_at = utcnow(), row.version + 1, utcnow()
        db.commit()
