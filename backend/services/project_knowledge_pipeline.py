"""Bounded project materialization. Never reads executor or delivery files."""
import hashlib
import json
from models.project import Project
from models.collab import WorkItem, WorkItemRun
from models.memory_space import MemorySpace, MemorySpaceDocument, MemorySpaceDocumentChunk
from services.document_ingestion import chunk_text

PREFIX = 'project-source://'

def material(db, project, kind, identity):
    if kind == 'project':
        return f'{project.name}\n{project.requirement_raw or ""}\n{project.parsed_summary or ""}'
    run = db.get(WorkItemRun, identity)
    task = db.get(WorkItem, run.work_item_id) if run else None
    if not task or task.project_id != project.id or task.archived_at or run.status != 'succeeded':
        return None
    return f'Task {task.id}: {task.title}\n{task.description or ""}\nRun {run.id}\n{run.summary or ""}'

def version(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def source_is_current(db, document, project, caller_id=None, *, batch=None):
    if not document.file_path.startswith(PREFIX):
        return True
    try:
        meta = json.loads(document.description)
        if not isinstance(meta, dict):
            return False
        if meta.get('kind') == 'file':
            from services.project_file_knowledge import file_is_current
            return file_is_current(db, document, project, caller_id or project.owner_id)
        expected = f"{PREFIX}{project.id}/{meta['kind']}/{int(meta['id'])}"
        if document.file_path != expected or meta['kind'] not in ('project', 'run'):
            return False
        from services.memory_source_access import source_is_readable
        if meta['kind'] == 'run' and not source_is_readable(db, caller_id or project.owner_id, run_id=meta['id'], _batch=batch):
            return False
        text = material(db, project, meta['kind'], meta['id'])
        return bool(text and meta['version'] == version(text) and document.owner_id == project.owner_id)
    except (ValueError, KeyError, TypeError):
        return False

def owner_authorized(db, project):
    from models.workspace import WorkspaceMember
    return db.query(WorkspaceMember).filter_by(workspace_id=project.workspace_id,
        user_id=project.owner_id).first() is not None

def ensure_participant_mounts(db, project, space):
    """Mount only same-owner, compatible-workspace project participants."""
    from sqlalchemy import or_, cast, Integer
    from models.agent import Agent
    from models.memory_space import AgentMemorySpaceMount
    if not owner_authorized(db, project):
        return 0
    assigned = db.query(cast(WorkItem.assignee_id, Integer)).filter(WorkItem.project_id == project.id,
        WorkItem.archived_at.is_(None), WorkItem.assignee_kind == 'agent',
        WorkItem.assignee_id.op('REGEXP')('^[0-9]+$'))
    ran = db.query(WorkItemRun.agent_id).join(WorkItem, WorkItem.id == WorkItemRun.work_item_id).filter(
        WorkItem.project_id == project.id, WorkItem.archived_at.is_(None))
    participants = db.query(Agent).filter(Agent.owner_id == project.owner_id,
        or_(Agent.workspace_id == project.workspace_id, Agent.workspace_id.is_(None)),
        or_(Agent.id == project.agent_id, Agent.id.in_(assigned), Agent.id.in_(ran))).all()
    from models.memory_pipeline import MaterializationCursor
    created = 0
    for agent in participants:
        marker_key = f'project-agent-mount:{space.id}:{agent.id}'
        if db.get(MaterializationCursor, marker_key) is not None:
            continue
        mount = db.query(AgentMemorySpaceMount).filter_by(agent_id=agent.id, memory_space_id=space.id).first()
        if not mount:
            db.add(AgentMemorySpaceMount(agent_id=agent.id, memory_space_id=space.id,
                mounted_by='system:project-task'))
            created += 1
        db.add(MaterializationCursor(name=marker_key, position_json={
            'auto_created': mount is None, 'observed_existing': mount is not None,
            'project_id': project.id, 'memory_space_id': space.id, 'agent_id': agent.id}))
    db.flush()
    return created
def run_once(db, max_sources=5, cursor=None):
    counts = dict(indexed=0, unchanged=0, failed=0, next_cursor=cursor or {})
    budget = max(0, min(int(max_sources), 100))
    if not budget:
        return counts
    position = cursor or {}
    project_id = max(0, int(position.get('project_id', 0)))
    run_id = max(0, int(position.get('run_id', 0)))
    phase = position.get('phase', 'project')
    project = db.query(Project).filter(Project.id >= project_id).order_by(Project.id).limit(1).first()
    if not project:
        counts['next_cursor'] = {}
        return counts
    if project.id != project_id:
        phase, run_id = 'project', 0
    for project in [project]:
        if not owner_authorized(db, project):
            counts['next_cursor'] = dict(project_id=project.id + 1)
            return counts
        space = db.query(MemorySpace).filter_by(project_id=project.id).with_for_update().first()
        if not space:
            if not owner_authorized(db, project):
                counts['next_cursor'] = dict(project_id=project.id + 1)
                return counts
            db.query(Project).filter_by(id=project.id).with_for_update().first()
            space = db.query(MemorySpace).filter_by(project_id=project.id).first()
            if not space:
                space = MemorySpace(project_id=project.id, owner_id=project.owner_id,
                    name=project.name[:160], visibility='private')
                db.add(space)
                db.flush()
        if space.owner_id != project.owner_id:
            counts['next_cursor'] = dict(project_id=project.id + 1)
            return counts
        ensure_participant_mounts(db, project, space)
        sources = [('project', project.id)] if phase == 'project' else []
        runs = db.query(WorkItemRun).join(WorkItem, WorkItem.id == WorkItemRun.work_item_id).filter(
            WorkItem.project_id == project.id, WorkItem.archived_at.is_(None),
            WorkItemRun.status == 'succeeded', WorkItemRun.id > run_id
        ).order_by(WorkItemRun.id).limit(budget - len(sources) + 1).all()
        sources += [('run', r.id) for r in runs[:budget - len(sources)]]
        counts['next_cursor'] = (dict(project_id=project.id, phase='runs',
            run_id=sources[-1][1] if sources and sources[-1][0] == 'run' else run_id)
            if len(runs) > budget - (1 if phase == 'project' else 0)
            else dict(project_id=project.id + 1))
        for kind, identity in sources:
            from services.memory_source_access import source_is_readable
            if kind == 'run' and not source_is_readable(db, project.owner_id, run_id=identity):
                continue
            text = material(db, project, kind, identity)
            uri = f'{PREFIX}{project.id}/{kind}/{identity}'
            doc = db.query(MemorySpaceDocument).filter_by(memory_space_id=space.id, file_path=uri).first()
            if doc and source_is_current(db, doc, project):
                counts['unchanged'] += 1
                continue
            if counts['indexed'] + counts['failed'] >= budget:
                return counts
            try:
                with db.begin_nested():
                    chunks = chunk_text(text)
                    if not chunks:
                        continue
                    if not doc:
                        doc = MemorySpaceDocument(memory_space_id=space.id, owner_id=project.owner_id,
                            name=f'{kind} {identity}', filename=f'{kind}-{identity}.md', extension='.md',
                            file_path=uri, size_bytes=0)
                        db.add(doc)
                        db.flush()
                    db.query(MemorySpaceDocumentChunk).filter_by(document_id=doc.id).delete()
                    doc.description = json.dumps(dict(kind=kind, id=identity, version=version(text)))
                    doc.size_bytes = len(text.encode('utf-8'))
                    doc.total_chars = len(text)
                    doc.chunk_count = len(chunks)
                    doc.status = 'indexed'
                    from time_utils import utcnow
                    doc.updated_at = utcnow()
                    db.add_all([MemorySpaceDocumentChunk(document_id=doc.id, memory_space_id=space.id,
                        chunk_index=i, content=c) for i, c in enumerate(chunks)])
                counts['indexed'] += 1
            except Exception:
                counts['failed'] += 1
                counts['next_cursor'] = position
    db.flush()
    return counts














