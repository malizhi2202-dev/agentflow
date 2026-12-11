"""Publish genuine task replies back to their originating authorized group."""
import json
from models.collab import WorkItem, WorkItemRun, WorkItemActionReceipt
from models.conversation_member import ConversationMember
from models.message import Message


def publish(db, run_id, *, progress=False):
    run = db.query(WorkItemRun).filter_by(run_id=run_id).first()
    permitted = ('queued','running') if progress else ('succeeded','failed')
    if not run or run.status not in permitted or (not progress and not run.summary):
        return None
    from services.team_activity import has_no_action_evaluation
    if has_no_action_evaluation(db, run):
        return None
    try:
        context = json.loads(run.trace_context_json or '{}')
        group_id = context.get('group_id')
        if type(group_id) is not int or group_id <= 0:
            return None
    except (TypeError, ValueError):
        return None
    task = db.get(WorkItem, run.work_item_id)
    caller_id = run.originator_id or task.originator_id or task.creator_id if task else None
    if not task or not caller_id:
        return None
    actor = dict(id=caller_id, workspace_id=task.workspace_id)
    from services.conversation_access import require_group_member, can_invoke_group_agent
    from fastapi import HTTPException
    try:
        conversation, _ = require_group_member(db, group_id, actor, lock=True)
    except HTTPException:
        return None
    if not can_invoke_group_agent(db, group_id, run.agent_id, actor, lock=True):
        return None
    # Trace inheritance is provenance, never a new grant to other recipients.
    from auth import get_user
    from routes.tasks_api import _visible
    from services.project_access import can_use_project
    from models.project import Project
    for member in db.query(ConversationMember).filter_by(conversation_id=group_id,
            member_kind='user', left_at=None):
        user = get_user(member.user_id)
        if not user or not user.get('active', True):
            return None
        user = {**user, 'workspace_id': task.workspace_id}
        try:
            _visible(db, user, task.id)
        except HTTPException:
            return None
        if task.project_id:
            project = db.get(Project, task.project_id)
            if not project or not can_use_project(db, project, user):
                return None
    state, detail = run.status, ''
    if progress:
        for line in (run.summary or '').splitlines():
            if line.startswith(('[dependency_wait]', '[resource_effect_wait]', '[write_scope_wait]', '[hierarchical_budget_wait]')):
                state, detail = line.split(']',1)[0][1:], line.split(']',1)[1].strip()
                break
    key = f'{run.run_id}:group-progress' + (':'+state if progress else '')
    existing = (db.query(WorkItemActionReceipt).filter_by(action_key=key)
                .populate_existing().with_for_update().first())
    if existing:
        return int(existing.result_ref) if existing.result_ref.isdigit() else None
    content = (f'平台执行状态 · 任务 #{task.id}「{task.title[:120]}」\n'+
        (detail if detail else '已启动独立执行。' if state=='running' else '已持久派发，正在申请执行资源。')
        if progress else f'任务 #{task.id} · 本轮运行返回（{run.status}）\n\n{run.summary[:6000]}')
    message = Message(conversation_id=group_id, role='agent', agent_id=run.agent_id,
        status='done', content=content,
        decision_json={'source_task_id': task.id, 'source_run_id': run.run_id,
                       **({'platform_execution_state':state} if progress else {})})
    db.add(message); db.flush()
    db.add(WorkItemActionReceipt(action_key=key, work_item_id=task.id, agent_id=run.agent_id,
        action_type='group_progress', result_ref=str(message.id)))
    from time_utils import utcnow
    conversation.updated_at = utcnow()
    from services.chat_events import record_chat_event
    record_chat_event(db, group_id, 'message.created',
        {'message_id': message.id, 'agent_id': run.agent_id, 'source_run_id': run.run_id})
    db.commit()
    return message.id
