"""Resolve explicitly referenced tasks for a group, with every reader's ACL."""
import json
import re
from fastapi import HTTPException
from sqlalchemy import func
from models.collab import WorkItem
from models.conversation_member import ConversationMember
from models.project import Project


def task_context(db, conversation, content):
    from auth import get_user
    from routes.tasks_api import _visible
    from services.project_access import can_use_project
    refs = list(dict.fromkeys(re.findall(r'(?<![A-Za-z0-9])([A-Za-z0-9]{1,10})-(\d+)(?![A-Za-z0-9])', content)))[:5]
    readers = db.query(ConversationMember).filter_by(conversation_id=conversation.id,
        member_kind='user', left_at=None).all()
    actors = [{**(get_user(row.user_id) or {}), 'workspace_id': conversation.workspace_id} for row in readers]
    result = []
    for prefix, number in refs:
        rows = db.query(WorkItem).filter(WorkItem.workspace_id == conversation.workspace_id,
            func.upper(WorkItem.identifier_prefix) == prefix.upper(),
            WorkItem.number == int(number), WorkItem.archived_at.is_(None)).limit(2).all()
        if len(rows) != 1:
            continue
        task = rows[0]
        try:
            for actor in actors:
                if not actor.get('id') or not actor.get('active', True):
                    raise HTTPException(404)
                _visible(db, actor, task.id)
        except HTTPException:
            continue
        entry = {'identifier': f'{prefix.upper()}-{number}', 'id': task.id,
                 'title': task.title, 'description': (task.description or '')[:10000],
                 'status': task.status, 'project_id': task.project_id}
        from services.task_group_bindings import active_binding
        binding = active_binding(db, task)
        if binding and binding.conversation_id == conversation.id:
            entry['participants'] = binding.members_json
        if task.project_id:
            project = db.query(Project).filter_by(id=task.project_id,
                workspace_id=conversation.workspace_id).first()
            if project and all(can_use_project(db, project, actor) for actor in actors):
                entry['project'] = {'id': project.id, 'name': project.name,
                    'description': (project.requirement_raw or '')[:6000]}
        result.append(entry)
    return json.dumps(result, ensure_ascii=False) if result else ''
