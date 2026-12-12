"""Live source authorization shared by memory admission and every consumer."""


class SourceReadBatch:
    """Short-lived lookups for one list response. Never share across requests."""

    def __init__(self, db, *, memories=(), conversations=(), run_ids=()):
        from models.rsi import Memory
        from models.memory_pipeline import MemoryLineage
        from models.collab import WorkItemRun, WorkItem
        from models.conversation import Conversation

        self.grants = {}
        self.children = {m.derivation_key: m for m in memories if m.derivation_key}
        self.parents = {m.id: [] for m in self.children.values()}
        if self.parents:
            links = db.query(MemoryLineage.child_id, Memory).join(
                Memory, Memory.id == MemoryLineage.parent_id
            ).filter(MemoryLineage.child_id.in_(list(self.parents)))
            for child_id, parent in links:
                self.parents[child_id].append(parent)
        sources = list(memories) + [m for group in self.parents.values() for m in group]
        self.rows = {(Conversation, c.id): c for c in conversations}

        def preload(model, ids):
            if not ids:
                return []
            rows = db.query(model).filter(model.id.in_(ids)).populate_existing().all()
            self.rows.update({(model, row.id): row for row in rows})
            return rows

        preload(Conversation, {m.source_conversation_id for m in sources if m.source_conversation_id})
        runs = preload(WorkItemRun, set(run_ids) | {m.source_run_id for m in sources if m.source_run_id})
        preload(WorkItem, {r.work_item_id for r in runs})


def source_is_readable(db, user_id, *, conversation_id=None, run_id=None, source_ref="", actor=None, _seen=None, _batch=None):
    reference = (source_ref or "").strip()
    if reference.startswith('memory-lineage:'):
        if db is None or not user_id:
            return False
        from models.rsi import Memory
        from models.memory_pipeline import MemoryLineage
        key = reference.removeprefix('memory-lineage:')
        child = _batch.children.get(key) if _batch else None
        if child is None:
            child = db.query(Memory).filter_by(derivation_key=key).first()
        seen = set(_seen or ())
        if child is None or child.id in seen or len(seen) >= 16:
            return False
        if child.owner_id != user_id and child.visibility != 'public':
            return False
        seen.add(child.id)
        parents = _batch.parents.get(child.id) if _batch else None
        if parents is None:
            parents = db.query(Memory).join(MemoryLineage, MemoryLineage.parent_id == Memory.id).filter(
                MemoryLineage.child_id == child.id).all()
        from time_utils import utcnow
        return len(parents) >= 2 and all(parent.life_status == 'active' and parent.status != 'no_entry' and
            not parent.pollution_flagged and (parent.quarantine_until is None or parent.quarantine_until <= utcnow()) and
            (child.layer != 'L3' or (parent.layer == 'L2' and parent.status == 'promoted')) and
            (parent.owner_id == user_id or parent.visibility == 'public') and
            source_is_readable(db, user_id, conversation_id=parent.source_conversation_id,
                run_id=parent.source_run_id, source_ref=parent.source_ref, actor=actor, _seen=seen, _batch=_batch)
            for parent in parents)
    for prefix, source_id in (("conversation:", conversation_id), ("run:", run_id)):
        if reference.startswith(prefix):
            if not source_id or reference != f"{prefix}{source_id}":
                return False
    if reference.startswith("deleted:"):
        return False
    if not conversation_id and not run_id:
        # External evidence references retain legacy owner/public behavior.
        return True
    if db is None or not user_id:
        return False
    from models.conversation import Conversation
    from models.workspace import WorkspaceMember
    from models.project import Project
    from services.project_access import can_use_project

    def lookup(model, identity):
        if _batch and (model, identity) in _batch.rows:
            return _batch.rows[model, identity]
        return db.query(model).filter_by(id=identity).populate_existing().first()

    def cached(key, check):
        if not _batch:
            return check()
        scoped = (user_id, key)
        if scoped not in _batch.grants:
            _batch.grants[scoped] = check()
        return _batch.grants[scoped]

    def principal(workspace_id):
        if actor is not None and (str(actor.get("id")) != str(user_id)
                or actor.get("workspace_id", workspace_id) != workspace_id):
            return None
        membership = cached(('workspace', workspace_id), lambda: db.query(WorkspaceMember.id).filter_by(
            workspace_id=workspace_id, user_id=user_id).first())
        return {"id": user_id, "workspace_id": workspace_id, "role": "member"} if membership else None
    def project_allowed(project_id, user):
        if not project_id:
            return True
        def check():
            project = lookup(Project, project_id)
            return project is not None and can_use_project(db, project, user)
        return cached(('project', user['workspace_id'], project_id), check)
    if conversation_id:
        conversation = lookup(Conversation, conversation_id)
        if conversation is None:
            return False
        user = principal(conversation.workspace_id)
        if user is None or not project_allowed(conversation.project_id, user):
            return False
        if conversation.kind == "direct":
            if conversation.owner_id != user_id:
                return False
        else:
            from models.conversation_member import ConversationMember
            if conversation.archived_at is not None or not cached(
                    ('group', conversation.id), lambda: db.query(ConversationMember.id).filter_by(
                        conversation_id=conversation.id, member_kind="user", user_id=user_id,
                        left_at=None).first()):
                return False
    if run_id:
        from models.collab import WorkItemRun, WorkItem
        from services.collab_service import _human_wait_owner_can_read_task
        run = lookup(WorkItemRun, run_id)
        task = lookup(WorkItem, run.work_item_id) if run else None
        if task is None:
            return False
        if conversation_id and run.conversation_id != conversation_id:
            return False
        user = principal(task.workspace_id)
        if user is None or not project_allowed(task.project_id, user):
            return False
        if run.project_snapshot_recorded and not project_allowed(run.project_id_snapshot, user):
            return False
        # Retrieval may run inside a lease transaction and again in a fresh
        # validation transaction. Taking write locks here makes those sessions
        # wait on each other and stalls every request for the same member.
        # The mutation/publication callers retain the helper's locking default.
        if not cached(('task', task.id), lambda: _human_wait_owner_can_read_task(
                db, task, user_id, lock=False)):
            return False
    return True
