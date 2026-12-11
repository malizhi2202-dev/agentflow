"""Explicit owner opt-in and human review before private skill publication."""
from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models.skill_draft import SkillDraft
from routes.tools_api import _user
from services import public_skill_pipeline as service
router = APIRouter(prefix='/api/skill-drafts', tags=['skill-drafts'])

def visible(db, draft_id, user):
    row = db.get(SkillDraft, draft_id)
    if not row or row.owner_id != user['id']:
        raise HTTPException(404, 'Draft unavailable')
    try: service.source(db,row.document_id,row.owner_id)
    except ValueError: raise HTTPException(404,'Source unavailable')
    return row

@router.post('/sources/{document_id}')
def request_generation(document_id: int, request: Request, db: Session = Depends(get_db)):
    try: row = service.request_generation(db,document_id,_user(request)['id'])
    except ValueError: raise HTTPException(404,'Source unavailable')
    db.commit()
    return row.to_dict()

@router.get('')
def list_drafts(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    result = []
    for row in db.query(SkillDraft).filter_by(owner_id=user['id']).order_by(SkillDraft.id.desc()).limit(100):
        try: service.source(db,row.document_id,row.owner_id)
        except ValueError: continue
        result.append(row.to_dict())
    return {'drafts':result}

@router.put('/{draft_id}/confirm')
def confirm(draft_id: int, content: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    row = visible(db,draft_id,user)
    try: service.confirm(db,row,user,content)
    except ValueError as exc: raise HTTPException(400,str(exc))
    db.commit()
    return row.to_dict()

@router.post('/{draft_id}/publish')
def publish(draft_id: int, request: Request, db: Session = Depends(get_db)):
    try: tool = service.publish(db,draft_id,_user(request))
    except ValueError as exc: raise HTTPException(400,str(exc))
    db.commit()
    return tool.to_dict()
