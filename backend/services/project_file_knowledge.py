"""Read-only indexing of bounded project-owned sources; no execution or recursive walks."""
import hashlib
import json
import re
from pathlib import Path
from models.project import Project
from models.memory_space import MemorySpace, MemorySpaceDocument, MemorySpaceDocumentChunk
from services.document_ingestion import chunk_text
from services.project_knowledge_pipeline import PREFIX, owner_authorized

FILES = ('README.md', 'REQUIREMENTS.md', 'REQUIREMENT.md', 'API_CONTRACT.md', 'ACCEPTANCE.md',
         'TASK.md', 'DESIGN.md', 'UI-DESIGN.md', 'API.md', 'STATE.md',
         'TEST.md', 'TESTING.md', 'backend/main.py', 'src/App.tsx', 'src/App.jsx',
         'src/api.ts', 'package.json', 'backend/requirements.txt',
         'src/main.jsx', 'src/main.tsx', 'src/main.js', 'src/main.ts', 'src/App.js', 'src/App.ts',
         'index.html', 'vite.config.js', 'vite.config.ts', 'vite.config.mjs',
         'frontend/package.json', 'frontend/index.html', 'frontend/vite.config.js',
         'frontend/vite.config.ts', 'frontend/vite.config.mjs', 'frontend/src/main.jsx',
         'frontend/src/main.tsx', 'frontend/src/main.js', 'frontend/src/main.ts',
         'frontend/src/App.jsx', 'frontend/src/App.tsx', 'frontend/src/App.js',
         'frontend/src/App.ts', 'frontend/src/api.ts')
MAX_BYTES = 256 * 1024
SPEC_PATH = re.compile(r'^(?:(?:\.specs|docs)/[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.md|tests/[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.(?:md|py|tsx?|jsx?))$')


def candidate_files(db, project):
    """Include Agent-authored handoffs, without traversing arbitrary folders."""
    from itertools import islice
    paths = list(FILES)
    try:
        info = workspace_info(db, dict(id=project.owner_id, workspace_id=project.workspace_id), project.id)
        for name in ('.specs','docs','tests'):
            folder = Path(info['directory']) / name
            if folder.is_symlink() or not folder.is_dir():
                continue
            for entry in islice(folder.iterdir(), 64):
                relative = name + '/' + entry.name
                if SPEC_PATH.fullmatch(relative) and entry.is_file() and not entry.is_symlink():
                    paths.append(relative)
    except (OSError, ValueError, KeyError):
        pass
    return paths

def workspace_info(db, user, project_id):
    import os
    from models.project_resource import ProjectResource
    from services.local_project_runtime import _root
    project = db.get(Project, project_id)
    if (not project or project.owner_id != user.get('id') or
            project.workspace_id != user.get('workspace_id') or not owner_authorized(db, project)):
        raise ValueError('Project owner is not authorized')
    executor_id = os.environ.get('AF_LOCAL_PROJECT_EXECUTOR_ID')
    if not executor_id:
        raise ValueError('Local project executor is not configured')
    resource = db.query(ProjectResource).filter_by(project_id=project_id, type='local_directory',
        executor_id=executor_id).first()
    if not resource:
        raise ValueError('Project has no bound local executor directory')
    directory = Path(resource.url).resolve(strict=True)
    root = _root().resolve(strict=True)
    if directory == root or not directory.is_relative_to(root):
        raise ValueError('Directory escapes configured project root')
    return dict(directory=str(directory), project_id=project_id)

def read_source(db, project, relative):
    if (relative not in FILES and not SPEC_PATH.fullmatch(relative)) or not owner_authorized(db, project):
        return None
    try:
        info = workspace_info(db, dict(id=project.owner_id, workspace_id=project.workspace_id), project.id)
        root = Path(info['directory']).resolve(strict=True)
        lexical = root / relative
        resolved = lexical.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file():
            return None
        # Reject symlinks on every component, even links whose destination stays inside root.
        node = lexical
        while node != root:
            if node.is_symlink():
                return None
            node = node.parent
        if resolved.stat().st_size > MAX_BYTES:
            return None
        with resolved.open('rb') as stream:
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return None
        text = data.decode('utf-8')
        if '\x00' in text:
            return None
        return dict(text=text, sha256=hashlib.sha256(data).hexdigest(), path=relative)
    except (OSError, ValueError, KeyError, UnicodeError):
        return None

def file_is_current(db, document, project, caller_id):
    from services.project_access import can_use_project
    if not can_use_project(db, project, dict(id=caller_id, workspace_id=project.workspace_id, role='member')):
        return False
    try:
        meta = json.loads(document.description)
        relative = meta['path']
        if meta['kind'] != 'file' or document.file_path != f'{PREFIX}{project.id}/file/{relative}':
            return False
        source = read_source(db, project, relative)
        return bool(source and source['sha256'] == meta['sha256'] and document.owner_id == project.owner_id)
    except (ValueError, KeyError, TypeError):
        return False


def file_snapshot_readable(db, document, project, caller_id):
    """Keep an already-consumed version while an authorized task edits its file."""
    from services.project_access import can_use_project
    if not can_use_project(db, project, dict(id=caller_id, workspace_id=project.workspace_id, role='member')):
        return False
    try:
        meta = json.loads(document.description)
        relative = meta['path']
        return bool(meta['kind'] == 'file' and document.owner_id == project.owner_id
            and document.file_path == f'{PREFIX}{project.id}/file/{relative}'
            and read_source(db, project, relative))
    except (ValueError, KeyError, TypeError):
        return False


def snapshot_in_use(db, project_id, document):
    from models.collab import WorkItem, WorkItemRun
    runs = db.query(WorkItemRun.prompt_sources_json).join(WorkItem,
        WorkItem.id == WorkItemRun.work_item_id).filter(WorkItem.project_id == project_id,
        WorkItemRun.status.in_(('queued', 'running'))).limit(101).all()
    if len(runs) > 100:
        return True
    chunks = {row[0] for row in db.query(MemorySpaceDocumentChunk.id).filter_by(document_id=document.id)}
    for (encoded,) in runs:
        try:
            for source in json.loads(encoded or '[]'):
                if source.get('document_id') == document.id or chunks.intersection(source.get('document_chunk_ids', [])):
                    return True
        except (ValueError, TypeError, AttributeError):
            return True
    return False

def indexed_text(relative, text):
    if relative.endswith(('.py', '.ts', '.tsx', '.jsx', '.js', '.mjs')):
        symbols = re.findall(r'^\s*(?:async\s+)?(?:def|class|function)\s+([A-Za-z_$][\w$]*)', text, re.M)
        routes = re.findall(r'@(?:app|router)\.(?:get|post|put|patch|delete)\([^\n]+', text)
        return ('Static declaration/API index (not an LLM summary):\n' +
                '\n'.join(symbols + routes) + '\n\nOriginal source:\n' + text)
    return text

def index_task_documents(db, project, actor_id, request):
    """Close the gap before periodic indexing, without granting any new file access."""
    if not project or project.owner_id != actor_id:
        return
    names = set(re.findall(r'(?<![\w./\\-])[A-Za-z0-9_.-]+\.md(?![A-Za-z0-9_./\\-])', request))
    requested = names.intersection(FILES)
    if requested:
        run_once(db, project.id, max_files=3, only_paths=requested)


def run_once(db, project_id, max_files=2, *, only_paths=None):
    counts = dict(indexed=0, unchanged=0, rejected=0, failed=0, deferred=0)
    project = db.get(Project, project_id)
    if not project or not owner_authorized(db, project):
        return counts
    space = db.query(MemorySpace).filter_by(project_id=project.id).with_for_update().first()
    if not space or space.owner_id != project.owner_id:
        return counts
    paths = (candidate_files(db, project) if only_paths is None else
             [path for path in FILES if path in only_paths])
    for relative in paths:
        source = read_source(db, project, relative)
        if not source:
            counts['rejected'] += 1
            continue
        uri = f'{PREFIX}{project.id}/file/{relative}'
        doc = db.query(MemorySpaceDocument).filter_by(memory_space_id=space.id, file_path=uri).first()
        if doc and file_is_current(db, doc, project, project.owner_id):
            counts['unchanged'] += 1
            continue
        if doc and snapshot_in_use(db, project.id, doc):
            counts['deferred'] += 1
            continue
        if counts['indexed'] + counts['failed'] >= max(0, min(int(max_files), len(paths))):
            continue
        try:
            with db.begin_nested():
                chunks = chunk_text(indexed_text(relative, source['text']))
                if not chunks:
                    continue
                if not doc:
                    doc = MemorySpaceDocument(memory_space_id=space.id, owner_id=project.owner_id,
                        name=relative, filename=relative, extension=Path(relative).suffix,
                        file_path=uri, size_bytes=len(source['text'].encode('utf-8')))
                    db.add(doc)
                    db.flush()
                db.query(MemorySpaceDocumentChunk).filter_by(document_id=doc.id).delete()
                doc.description = json.dumps(dict(kind='file', path=relative, sha256=source['sha256']))
                doc.size_bytes = len(source['text'].encode('utf-8'))
                doc.total_chars = len(source['text'])
                doc.chunk_count = len(chunks)
                doc.status = 'indexed'
                from time_utils import utcnow
                doc.updated_at = utcnow()
                db.add_all([MemorySpaceDocumentChunk(document_id=doc.id, memory_space_id=space.id,
                    chunk_index=i, content=chunk) for i, chunk in enumerate(chunks)])
            counts['indexed'] += 1
        except Exception:
            counts['failed'] += 1
    db.flush()
    return counts



