"""Platform task tools for groups; never exposes runtime host tools."""
import json
import re
from fastapi import HTTPException
from models.agent import Agent
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from models.message import Message
from services.agent_chat_tools import capabilities, execute, ToolDenied
from services.group_execution_scope import validate_group_execution_scope, freeze_group_execution_scope, scope_hash

SUPPORTED = {'start_task', 'get_task', 'get_project', 'list_projects', 'list_agents', 'list_teams',
             'create_task', 'assign_task', 'set_task_status', 'comment_task'}
WRITES = {'start_task', 'create_task', 'assign_task', 'set_task_status', 'comment_task'}


def action_requested(content):
    if re.search(r'只是询问|仅询问|不要执行|不要启动|不执行|先别|如何|怎么|能否|可不可以|是否', content):
        return False
    return bool(re.search(r'交给|安排.*执行|启动|开始执行|执行任务|运行任务|创建|新建|指派|分配|修改|更新|设置|追加|添加.*评论', content))


def _context(db, run):
    from time_utils import utcnow
    if (run is None or run.status not in ('running', 'queued')
            or run.cancel_requested_at is not None
            or (run.lease_expires_at is not None and run.lease_expires_at <= utcnow())):
        raise HTTPException(409, '群运行已停止或租约已失效')
    from auth import get_user
    from services.workspaces import user_in_workspace
    scope = validate_group_execution_scope(db, run)
    conversation = db.get(Conversation, run.conversation_id)
    actor = user_in_workspace(db, get_user(run.caller_user_id), conversation.workspace_id)
    agent = db.query(Agent).filter_by(id=run.agent_id).populate_existing().with_for_update().one()
    source = db.get(Message, run.trigger_message_id)
    people = db.query(ConversationMember).filter_by(conversation_id=run.conversation_id,
        member_kind='user', left_at=None).all()
    return scope, actor, agent, source, people


def _catalog(db, run, actor, agent, source, people):
    if agent.owner_id != actor['id']:
        return []
    allowed = (agent.model_config_json or {}).get('group_tool_allowlist')
    if allowed is not None and (not isinstance(allowed, list) or any(not isinstance(x, str) for x in allowed)):
        return []
    names = SUPPORTED if allowed is None else SUPPORTED.intersection(allowed)
    # Multiple recipients must not independently mutate the same task.
    nodes = db.query(ChatRun.id).filter_by(group_request_id=run.group_request_id).count()
    explicit = action_requested(source.content)
    if not explicit or nodes != 1:
        names = names - WRITES
    # For shared transcripts, only tasks already verified readable by every
    # human member may be accessed. Broad catalogs/new private tasks stay private.
    if len(people) > 1:
        names = names - {'list_projects', 'list_agents', 'create_task'}
    return [row for row in capabilities(actor) if row['name'] in names]


def catalog_for_run(db, run_id):
    run = db.get(ChatRun, run_id)
    scope, actor, agent, source, people = _context(db, run)
    return _catalog(db, run, actor, agent, source, people)


def execute_for_run(session_factory, run_id, name, arguments):
    from services.chat_events import record_chat_event
    with session_factory() as db:
        run = db.get(ChatRun, run_id)
        scope, actor, agent, source, people = _context(db, run)
        catalog = _catalog(db, run, actor, agent, source, people)
        if name not in {row['name'] for row in catalog}:
            return {'error': '当前用户、Agent配置或本条群指令不允许此动作'}
        if len(people) > 1:
            tasks = json.loads(scope['resources'].get('task_context') or '[]')
            task_ids = {item['id'] for item in tasks}
            project_ids = {item['project']['id'] for item in tasks if item.get('project')}
            try:
                if 'task_id' in arguments and int(arguments['task_id']) not in task_ids:
                    raise ToolDenied('任务未获得全体群成员读取权限，未执行')
                if 'project_id' in arguments and int(arguments['project_id']) not in project_ids:
                    raise ToolDenied('项目未获得全体群成员读取权限，未执行')
            except (ValueError, TypeError) as exc:
                return {'error': str(exc)}
        if name in ('start_task', 'assign_task') and arguments.get('assignee_kind') == 'team':
            from models.collab import WorkItem
            from models.teams import Team
            from services.task_group_bindings import participant_agent_ids
            try:
                task = db.get(WorkItem, int(arguments.get('task_id')))
                team = db.get(Team, int(arguments.get('assignee_id')))
            except (ValueError, TypeError):
                return {'error':'任务或团队编号无效'}
            participants = participant_agent_ids(db, task) if task else None
            if participants is not None:
                if not team or team.leader_agent_id not in participants:
                    return {'error':'任务限定为本群成员，但团队负责人不在本群；未执行，请先将负责人加入群'}
        event = record_chat_event(db, run.conversation_id, 'tool.started',
            {'run_id': run.id, 'agent_id': agent.id, 'tool': name})
        db.flush(); event_id = event.id
        db.commit()  # Durable attempt before a tool which may commit internally.
        # Recheck after releasing admission locks; never replay a started action.
        scope, actor, agent, source, people = _context(db, run)
        if name not in {row['name'] for row in _catalog(db, run, actor, agent, source, people)}:
            raise HTTPException(409, '动作权限已撤回')
        try:
            result = execute(name, arguments, user=actor, agent=agent, db=db)
            if name == 'list_teams' and len(people) > 1:
                def normalized(value):
                    return value.replace('小队', '团队')
                result = {'teams': [row for row in result.get('teams', [])
                    if normalized(row['name']) in normalized(source.content)]}
        except ToolDenied as exc:
            result = {'error': str(exc)}
        # Task status/assignment is expected to change after a successful write.
        # Refresh only after this authorized tool, with the original expiry.
        from services.conversation_access import can_invoke_group_agent
        if not can_invoke_group_agent(db, run.conversation_id, agent.id, actor, lock=True):
            raise HTTPException(409, '群调用权限已撤回')
        current = freeze_group_execution_scope(db, run, expires_at=scope['expires_at'])
        previous_ids = {item['id'] for item in json.loads(scope['resources'].get('task_context') or '[]')}
        current_ids = {item['id'] for item in json.loads(current['resources'].get('task_context') or '[]')}
        if previous_ids != current_ids:
            raise HTTPException(409, '任务共享权限已变化，结果未发送到群')
        old_acl = {k: v for k, v in scope.items() if k != 'resources'}
        if old_acl != {k: v for k, v in current.items() if k != 'resources'}:
            raise HTTPException(409, '动作执行期间权限已变化')
        run.execution_scope_json = current
        run.scope_hash = scope_hash(current)
        db.flush()
        record_chat_event(db, run.conversation_id, 'tool.completed',
            {'run_id': run.id, 'agent_id': agent.id, 'tool': name,
             'attempt_event_id': event_id, 'status': 'error' if result.get('error') else 'succeeded'})
        db.commit()
        return result
