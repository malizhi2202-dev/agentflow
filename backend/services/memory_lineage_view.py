"""Lineage disclosure follows ownership and live source access for every endpoint."""
from fastapi import HTTPException
from models.rsi import Memory
from models.memory_pipeline import MemoryLineage
from services.memory_source_access import source_is_readable


def visible_lineage(db, memory_id, user_id):
    def readable(row):
        return row is not None and (row.owner_id == user_id or row.visibility == 'public') and source_is_readable(db, user_id, conversation_id=row.source_conversation_id, run_id=row.source_run_id, source_ref=row.source_ref)
    subject = db.query(Memory).filter_by(id=memory_id).first()
    if not readable(subject):
        raise HTTPException(status_code=404, detail='记忆不存在或不可访问')
    # Public knowledge does not grant disclosure of its owner's provenance.
    if subject.owner_id != user_id:
        return {'upstream': [], 'downstream': []}
    def summary(row):
        return {'id': row.id, 'layer': row.layer, 'cue': row.cue,
            'status':row.status,'source_ref':row.source_ref,
            'source_run_id':row.source_run_id,'source_conversation_id':row.source_conversation_id}
    parents = db.query(Memory).join(MemoryLineage, MemoryLineage.parent_id == Memory.id).filter(MemoryLineage.child_id == memory_id).all()
    children = db.query(Memory).join(MemoryLineage, MemoryLineage.child_id == Memory.id).filter(MemoryLineage.parent_id == memory_id).all()
    return {'upstream': [summary(row) for row in parents if readable(row) and row.owner_id == user_id], 'downstream': [summary(row) for row in children if readable(row) and row.owner_id == user_id]}
