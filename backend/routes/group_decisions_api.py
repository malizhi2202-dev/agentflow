"""Group decisions are explicit, group-scoped records, never private Agent memory."""
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from services.workspaces import user_in_workspace
from services import group_decisions

router = APIRouter(prefix='/api/chat/groups', tags=['group-decisions'])


def actor(request: Request, db: Session = Depends(get_db)):
    requested = request.headers.get('X-Workspace-ID', request.query_params.get('workspace_id'))
    return user_in_workspace(db, get_current_user(request), requested)


@router.post('/{conversation_id}/decisions', status_code=201)
def create(conversation_id: int, payload: dict, response: Response,
           user=Depends(actor), db: Session = Depends(get_db)):
    result, created = group_decisions.create_decision(db, conversation_id, user, payload)
    response.status_code = 201 if created else 200
    return result


@router.get('/{conversation_id}/decisions')
def list_group_decisions(conversation_id: int, before_id: int | None = Query(None, ge=1),
                         limit: int = Query(50, ge=1, le=100), include_inactive: bool = False,
                         user=Depends(actor), db: Session = Depends(get_db)):
    return group_decisions.list_decisions(db, conversation_id, user,
        before_id=before_id, limit=limit, include_inactive=include_inactive)


@router.get('/{conversation_id}/decisions/{decision_id}')
def get(conversation_id: int, decision_id: int,
        user=Depends(actor), db: Session = Depends(get_db)):
    return group_decisions.get_decision(db, conversation_id, decision_id, user)


@router.patch('/{conversation_id}/decisions/{decision_id}')
def modify(conversation_id: int, decision_id: int, payload: dict,
           user=Depends(actor), db: Session = Depends(get_db)):
    return group_decisions.change_decision(db, conversation_id, decision_id, user, payload)


@router.delete('/{conversation_id}/decisions/{decision_id}')
def revoke(conversation_id: int, decision_id: int, payload: dict,
           user=Depends(actor), db: Session = Depends(get_db)):
    return group_decisions.change_decision(db, conversation_id, decision_id, user, payload, revoke=True)
