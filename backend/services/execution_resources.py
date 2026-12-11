"""Conservative admission for CLIs whose sandbox grants a whole directory."""
import ntpath
import posixpath


def bounded_write_directory(effects):
    """A real directory sandbox can enforce one explicit child write root."""
    roots = set()
    for effect in effects or []:
        if effect.get('access') == 'read':
            continue
        if effect.get('kind') not in ('file','symbol'):
            continue
        values = effect.get('scope') or []
        if not values or not isinstance(values[0],str):
            return None
        path = values[0].replace('\\','/')
        parts = path.rstrip('/').split('/')
        if (path.startswith('/') or ':' in path or any(p in ('','.','..') for p in parts)
                or (len(parts)<2 and not path.endswith('/'))):
            return None
        roots.add(parts[0])
    return next(iter(roots)) if len(roots)==1 else None


def scoped_resources(resources, subdirectory):
    if not subdirectory:
        return resources
    result=[]
    for row in resources:
        row=dict(row)
        if row.get('type')=='local_directory' and row.get('execution_mode')!='worktree':
            path=ntpath if ntpath.splitdrive(row['url'])[0] or '\\' in row['url'] else posixpath
            row['url']=path.join(row['url'],subdirectory)
        result.append(row)
    return result


def effects_conflict(first, second):
    """Compare concrete effects, never title similarity or a model verdict.

    Symbols promote to their containing file because edits rewrite that file.
    Database/cache parent scopes include children (drop table/flush namespace).
    Unknown or malformed effects fail closed at the caller's project boundary.
    """
    def normalize(effect):
        if not isinstance(effect, dict) or effect.get('kind') not in ('file','symbol','database','cache'):
            return None
        scope = effect.get('scope')
        if (not isinstance(scope, list) or not scope or len(scope)>8
                or any(not isinstance(value,str) or not value or len(value)>1024 for value in scope)
                or effect.get('access') not in ('read','write','delete')):
            return None
        kind = effect['kind']
        if kind == 'symbol':
            kind, scope = 'file', scope[:1]
        if kind == 'database':
            scope = [value.casefold() for value in scope]
        return kind, scope, effect['access']
    left, right = normalize(first), normalize(second)
    if left is None or right is None:
        return True
    kind, scope, access = left
    other_kind, other_scope, other_access = right
    if access == other_access == 'read' or kind != other_kind:
        return False
    if kind == 'file':
        return paths_overlap(scope[0], other_scope[0])
    length = min(len(scope), len(other_scope))
    return scope[:length] == other_scope[:length]


def paths_overlap(first, second):
    windows = bool(ntpath.splitdrive(first)[0] or ntpath.splitdrive(second)[0] or '\\' in first or '\\' in second)
    path = ntpath if windows else posixpath
    first, second = path.normcase(path.normpath(first)), path.normcase(path.normpath(second))
    try:
        return path.commonpath([first, second]) in (first, second)
    except ValueError:
        return False


def shared_write_conflict(resources, other_resources):
    def shared(rows):
        return [row['url'] for row in rows if row.get('type') == 'local_directory'
                and row.get('execution_mode', 'in_place') != 'worktree' and row.get('url')]
    return any(effects_conflict({'kind':'file','scope':[a],'access':'write'},
                               {'kind':'file','scope':[b],'access':'write'})
               for a in shared(resources) for b in shared(other_resources))


def conflicting_run(db, executor_id, current_run_id, resources):
    from models.collab import WorkItemRun, WorkItem
    from models.project_resource import ProjectResource
    if not any(row.get('type') == 'local_directory' and row.get('execution_mode') != 'worktree'
               for row in resources):
        return None
    rows = (db.query(WorkItemRun.run_id, WorkItem.id, ProjectResource)
            .join(WorkItem, WorkItem.id == WorkItemRun.work_item_id)
            .join(ProjectResource, ProjectResource.project_id == WorkItem.project_id)
            .filter(WorkItemRun.status == 'running', WorkItemRun.run_id != current_run_id,
                    WorkItemRun.executor_id == executor_id,
                    ProjectResource.executor_id == executor_id)
            # Claim discovery may have opened a REPEATABLE READ snapshot.
            # Admission holds the workspace parent lock; use a current read.
            .with_for_update().all())
    for run_id, task_id, resource in rows:
        from models.run_write_scope import RunWriteScope
        scope = db.get(RunWriteScope, run_id)
        other_resources = scoped_resources([{'type':resource.type, 'url':resource.url,
                                             'execution_mode':resource.execution_mode}],scope.subdirectory if scope else None)
        if shared_write_conflict(resources, other_resources):
            return task_id, run_id
    return None
