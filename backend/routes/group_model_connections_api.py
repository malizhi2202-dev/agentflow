"""Application-owned model connections for group Agents, independent of CLI auth."""
import json
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from auth import get_current_user
from database import get_db
from services.workspaces import user_in_workspace
from services import group_model_connections as connections

router = APIRouter(tags=['group-model-connections'])
MAX_CREDENTIAL_BODY_BYTES = 16 * 1024


async def _secret_payload(request: Request):
    """Parse secret bodies without FastAPI's validation echo of raw input."""
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_CREDENTIAL_BODY_BYTES:
            raise HTTPException(413, '凭据请求过大')
        chunks.append(chunk)
    try:
        value = json.loads(b''.join(chunks))
    except (ValueError, UnicodeError):
        raise HTTPException(400, '凭据请求格式无效')
    if not isinstance(value, dict):
        raise HTTPException(400, '凭据请求须为对象')
    return value


def actor(request: Request, db: Session = Depends(get_db)):
    requested = request.headers.get('X-Workspace-ID', request.query_params.get('workspace_id'))
    return user_in_workspace(db, get_current_user(request), requested)


@router.post('/api/group-model-connections', status_code=201)
def create(payload: dict = Depends(_secret_payload), user=Depends(actor), db: Session = Depends(get_db)):
    return connections.create_connection(db, user, payload)


@router.get('/api/group-model-connections')
def list_owned(user=Depends(actor), db: Session = Depends(get_db)):
    return connections.list_connections(db, user)


@router.get('/api/group-model-connections/{connection_id}')
def detail(connection_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return connections.get_connection(db, connection_id, user)


@router.get('/api/group-model-connections/{connection_id}/models')
def models(connection_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return connections.list_connection_models(db, connection_id, user)


@router.put('/api/group-model-connections/{connection_id}/credential')
def rotate(connection_id: int, payload: dict = Depends(_secret_payload),
           user=Depends(actor), db: Session = Depends(get_db)):
    return connections.rotate_connection(db, connection_id, user, payload)


@router.delete('/api/group-model-connections/{connection_id}', status_code=204)
def revoke(connection_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    connections.revoke_connection(db, connection_id, user)
    return Response(status_code=204)


@router.get('/api/chat/groups/{conversation_id}/agent-model-grants')
def list_grants(conversation_id: int, user=Depends(actor), db: Session = Depends(get_db)):
    return connections.list_model_grants(db, conversation_id, user)


@router.put('/api/chat/groups/{conversation_id}/agent-model-grants/{agent_id}')
def grant(conversation_id: int, agent_id: int, payload: dict,
          user=Depends(actor), db: Session = Depends(get_db)):
    return connections.grant_model(db, conversation_id, agent_id, user, payload)


@router.delete('/api/chat/groups/{conversation_id}/agent-model-grants/{agent_id}', status_code=204)
def revoke_grant(conversation_id: int, agent_id: int,
                 user=Depends(actor), db: Session = Depends(get_db)):
    connections.revoke_model_grant(db, conversation_id, agent_id, user)
    return Response(status_code=204)
