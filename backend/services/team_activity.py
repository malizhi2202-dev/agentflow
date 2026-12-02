"""团队成员活动与领导者评估；身份始终来自服务端运行上下文。"""
from __future__ import annotations

import datetime
import hashlib
import json
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar

from sqlalchemy import and_, or_, text
from sqlalchemy.orm import Session

from models.agent import Agent
from models.collab import WorkItem, WorkItemRun, WorkItemActionReceipt, WorkItemComment
from models.execution_event import ExecutionEvent
from models.runtime_registry import RuntimeRegistry
from models.teams import Team, TeamAgentMember, TeamMember
from services import team_service
from time_utils import utcnow

EVALUATION_EVENT = "team_leader_evaluated"
_serialized_runs: ContextVar[frozenset[str]] = ContextVar("serialized_team_runs", default=frozenset())


@contextmanager
def serialize_run_actions(run_id: str | None):
    """Serialize a run's workspace writes against its leader evaluation.

    A MySQL named lock is connection-scoped, so it remains held while the
    request session commits, without blocking updates to the WorkItemRun row.
    The name includes the active database and a run hash, and the context is
    reentrant for nested tool/evaluation calls.
    """
    run_id = str(run_id or "")
    active = _serialized_runs.get()
    if not run_id or run_id in active:
        yield
        return

    from database import SessionLocal

    lock_db = SessionLocal()
    token = _serialized_runs.set(active | {run_id})
    lock_connection = None
    lock_name = None
    acquired = False
    try:
        lock_connection = lock_db.connection()
        database_name = lock_connection.execute(text("SELECT DATABASE()")).scalar() or ""
        lock_name = "af-run-" + hashlib.sha256(
            f"{database_name}\0{run_id}".encode("utf-8")).hexdigest()[:56]
        acquired = lock_connection.execute(
            text("SELECT GET_LOCK(:lock_name, 30)"), {"lock_name": lock_name}).scalar() == 1
        if not acquired:
            raise TimeoutError("等待任务运行动作锁超时")
        exists = lock_db.query(WorkItemRun.run_id).filter_by(run_id=run_id).first()
        if exists is None:
            raise ValueError("当前任务运行不存在，拒绝执行运行内动作")
        yield
    finally:
        if acquired and lock_connection is not None and not lock_connection.closed:
            try:
                released = lock_connection.execute(text("SELECT RELEASE_LOCK(:lock_name)"),
                                                   {"lock_name": lock_name}).scalar()
                if released != 1 and not lock_connection.closed:
                    lock_connection.invalidate()
            except Exception:
                if not lock_connection.closed:
                    lock_connection.invalidate()
        lock_db.rollback()
        _serialized_runs.reset(token)
        lock_db.close()


@contextmanager
def serialize_active_work_item_runs(db: Session, work_item_ids):
    """Serialize task-level cancellation writers against each active run's output."""
    ids = sorted({int(value) for value in (work_item_ids or ()) if value is not None})
    if not ids:
        yield
        return
    from sqlalchemy.orm import sessionmaker

    read_db = sessionmaker(bind=db.get_bind(), expire_on_commit=False)()
    try:
        run_ids = [row[0] for row in read_db.query(WorkItemRun.run_id).filter(
            WorkItemRun.work_item_id.in_(ids),
            WorkItemRun.status == "running",
        ).order_by(WorkItemRun.run_id.asc()).all()]
    finally:
        read_db.close()
    with ExitStack() as stack:
        for run_id in run_ids:
            stack.enter_context(serialize_run_actions(run_id))
        yield


def team_task_predicate(team: Team):
    predicates = [WorkItem.team_id == str(team.id),
        and_(WorkItem.assignee_kind == "team", WorkItem.assignee_id == str(team.id))]
    if team.legacy_squad_id:
        predicates.extend([WorkItem.squad_id == team.legacy_squad_id,
            and_(WorkItem.assignee_kind == "squad", WorkItem.assignee_id == str(team.legacy_squad_id))])
    return or_(*predicates)


def member_status(db: Session, team: Team, user: dict, limit: int = 20, offset: int = 0) -> dict:
    """仅聚合当前团队、当前用户可见任务；排队任务可见但不视为 working。"""
    from fastapi import HTTPException
    from routes.tasks_api import _visible
    from services import runtime_registry
    humans = db.query(TeamMember).filter_by(team_id=team.id).order_by(TeamMember.id).all()
    agents = db.query(TeamAgentMember, Agent).join(Agent, Agent.id == TeamAgentMember.agent_id).filter(
        TeamAgentMember.team_id == team.id).order_by(TeamAgentMember.id).all()
    agents = [(membership, agent) for membership, agent in agents
              if team_service._is_admin(user) or agent.owner_id == user.get("id")
              or (agent.owner_id == team.owner_user_id and agent.team_id == team.id)
              or agent.visibility == "public"]
    roster = [("member", row, None) for row in humans] + [("agent", row, agent) for row, agent in agents]
    roster.sort(key=lambda entry: (entry[1].created_at or datetime.datetime.min, entry[0], entry[1].id))
    result = []
    now = utcnow()
    for kind, membership, agent in roster[offset:offset + limit]:
        row = {"member_type": kind, "member_id": str(agent.id if agent else membership.user_id),
               "status": None, "active_issues": [], "last_active_at": None}
        if agent is not None:
            runs = db.query(WorkItemRun, WorkItem).join(WorkItem, WorkItem.id == WorkItemRun.work_item_id).filter(
                WorkItemRun.agent_id == agent.id, WorkItemRun.status.in_(("queued", "running")),
                WorkItem.archived_at.is_(None), team_task_predicate(team),
            ).order_by(WorkItemRun.started_at.desc(), WorkItemRun.created_at.desc()).all()
            working, latest, seen = False, None, set()
            for run, item in runs:
                try:
                    _visible(db, user, item.id)
                except HTTPException:
                    continue
                working = working or run.status == "running"
                timestamp = run.started_at
                if timestamp and (latest is None or timestamp > latest):
                    latest = timestamp
                if item.id not in seen:
                    seen.add(item.id)
                    row["active_issues"].append({"issue_id": item.id,
                                                 "identifier": item.to_dict()["identifier"],
                        "title": item.title, "issue_status": item.status})
            runtime = db.get(RuntimeRegistry, agent.runtime_registry_id) if agent.runtime_registry_id else None
            if runtime and (runtime.owner_id != agent.owner_id and runtime.visibility != "public"):
                runtime = None
            heartbeat = runtime.last_seen if runtime else None
            if agent.status == "archived":
                status = "archived"
            elif agent.status == "disabled":
                status = "disabled"
            elif working:
                status = "working"
            elif runtime and runtime_registry._runtime_status(db, runtime) == "online":
                status = "idle"
            elif heartbeat and now - heartbeat < datetime.timedelta(minutes=5):
                status = "unstable"
            else:
                status = "offline"
            row["status"] = status
            latest = max((value for value in (latest, heartbeat) if value is not None), default=None)
            row["last_active_at"] = latest.isoformat() + "Z" if latest else None
        result.append(row)
    return {"members": result, "total": len(roster), "limit": limit, "offset": offset}


def leader_run_snapshot(db: Session, item: WorkItem, agent_id: int | None) -> dict:
    """只有创建运行时可获取；任务后续变更不得修改已有运行的角色。"""
    team = None
    if item.team_id and str(item.team_id).isdigit():
        team = db.get(Team, int(item.team_id))
    elif item.squad_id:
        team = team_service.team_for_legacy_squad_id(db, item.squad_id)
    elif item.assignee_kind == "team" and str(item.assignee_id or "").isdigit():
        team = db.get(Team, int(item.assignee_id))
    elif item.assignee_kind == "squad" and str(item.assignee_id or "").isdigit():
        team = team_service.team_for_legacy_squad_id(db, int(item.assignee_id))
    leader = bool(team and team.status == "active" and team.leader_agent_id == agent_id
                  and (item.is_leader_task or item.assignee_kind in ("team", "squad")))
    return {"leader_team_id": team.id if leader else None, "is_leader_run": int(leader)}


def _evaluation_key(run_id: str) -> str:
    return f"{run_id}:leader-evaluation"


def _run_has_workspace_writes(run_id: str, item_id: int, conversation_id: int | None) -> bool:
    """Read the write ledger from a fresh transaction after acquiring the run fence.

    The caller's request session may have opened a REPEATABLE READ snapshot
    before it waited for the fence. A new session observes the committed write
    receipt that released that fence.
    """
    from database import SessionLocal
    from services.agent_chat_tools import WRITE_TOOLS

    check_db = SessionLocal()
    try:
        mutating = {*WRITE_TOOLS, "call_mcp_tool", "invoke_scene"} - {"record_team_evaluation"}
        already_wrote = check_db.query(WorkItemActionReceipt).filter(
            WorkItemActionReceipt.work_item_id == item_id,
            WorkItemActionReceipt.action_key.startswith(f"{run_id}:", autoescape=True),
            WorkItemActionReceipt.action_type.notin_((EVALUATION_EVENT, "approval_pending")),
        ).first() is not None
        if not already_wrote:
            already_wrote = check_db.query(WorkItemComment.id).filter_by(
                work_item_id=item_id, source_run_id=run_id, author_kind="agent").first() is not None
        if not already_wrote:
            for entry in check_db.query(ExecutionEvent).filter_by(
                    run_id=run_id, event_type="tool_result").all():
                # The public serializer hashes private MCP output, so internal
                # approval-state checks must parse the stored payload directly.
                # Keep this value local: it is never returned or logged.
                try:
                    data = json.loads(entry.payload_json or "{}")
                except (TypeError, ValueError):
                    data = {}
                if not isinstance(data, dict):
                    continue
                if data.get("name") in mutating and data.get("is_error") is not True:
                    if data.get("name") == "call_mcp_tool":
                        try:
                            result = json.loads(data.get("output") or "")
                        except (TypeError, ValueError):
                            result = None
                        if isinstance(result, dict) and (
                                result.get("approval_required") is True
                                or result.get("approval_pending") is True
                                or result.get("status") == "approval_pending"):
                            continue
                    already_wrote = True
                    break
        if not already_wrote:
            workspace_events = check_db.query(ExecutionEvent).filter(
                ExecutionEvent.run_id == run_id,
                ExecutionEvent.event_type.in_(("workspace", "workspace_diff")),
            ).all()
            for entry in workspace_events:
                data = entry.to_dict()["data"]
                if entry.event_type == "workspace":
                    changed_files = data.get("changed_files")
                    if isinstance(changed_files, list) and any(
                            isinstance(path, str) and path.strip() for path in changed_files):
                        already_wrote = True
                        break
                elif entry.event_type == "workspace_diff":
                    diff_text = data.get("text")
                    if isinstance(diff_text, str) and diff_text.strip():
                        already_wrote = True
                        break
        if not already_wrote and conversation_id:
            from models.message import Message
            for message in check_db.query(Message).filter_by(
                    conversation_id=conversation_id, role="agent").all():
                if any(call.get("name") in mutating and call.get("status") == "succeeded"
                       for call in message.tool_calls_json or []):
                    already_wrote = True
                    break
        return already_wrote
    finally:
        check_db.close()


def _existing_evaluation(run_id: str) -> dict | None:
    """Return a previously committed evaluation despite a stale caller snapshot."""
    from database import SessionLocal
    check_db = SessionLocal()
    try:
        receipt = check_db.query(WorkItemActionReceipt).filter_by(
            action_key=_evaluation_key(run_id), action_type=EVALUATION_EVENT).first()
        event = check_db.get(ExecutionEvent, int(receipt.result_ref)) if receipt else None
        return event.to_dict() if event else None
    finally:
        check_db.close()


def _record_leader_evaluation_locked(db: Session, user: dict, agent: Agent, outcome: str, reason: str) -> dict:
    """一次 leader run 只允许一个结论；重试同一结论返回原事件。"""
    from services.execution_control import current_task_run, check_cancelled
    check_cancelled()
    if outcome not in ("action", "no_action", "failed"):
        raise ValueError("评估结果只能是 action、no_action 或 failed")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
        raise ValueError("评估原因不能为空且不能超过 2000 字符")
    reason = reason.strip()
    from auth import get_user
    current_user = get_user(user.get("id", ""))
    if not current_user or not current_user.get("active", False):
        raise ValueError("任务发起用户已停用或不存在")
    user = current_user
    run_id = current_task_run()
    if not run_id:
        raise ValueError("只有当前领导者任务运行可以记录评估")
    run = db.query(WorkItemRun).filter_by(run_id=run_id).populate_existing().first()
    if (not run or run.agent_id != agent.id or run.status != "running" or run.cancel_requested_at
            or run.originator_id != user.get("id")):
        raise ValueError("当前运行不可记录领导者评估")
    item = db.get(WorkItem, run.work_item_id)
    if not item or not run.is_leader_run or not run.leader_team_id:
        raise ValueError("当前运行不是团队领导者任务")
    from fastapi import HTTPException
    from services.workspaces import user_in_workspace
    try:
        user = user_in_workspace(db, current_user, item.workspace_id)
    except HTTPException as exc:
        raise ValueError("任务工作区不可访问") from exc
    # A leader-comment continuation is authorized by the team membership
    # checks performed when it is queued, even when the parent task is
    # assigned to a worker Agent instead of to the Team itself. Its task must
    # remain attached to that exact team; ordinary leader runs still require
    # their original assigned-leader snapshot.
    if run.run_id.startswith("leader-comment-"):
        current_team_id = int(item.team_id) if str(item.team_id or "").isdigit() else None
        if current_team_id != run.leader_team_id:
            raise ValueError("任务的领导者团队已变更")
    else:
        snapshot = leader_run_snapshot(db, item, agent.id)
        if snapshot["leader_team_id"] != run.leader_team_id:
            raise ValueError("任务的领导者团队已变更")
    team_query = db.query(Team).filter_by(id=run.leader_team_id).populate_existing()
    from services.memory_run_snapshots import team_context_publish_fence_active
    if not team_context_publish_fence_active():
        team_query = team_query.with_for_update()
    # During final task publication the Team row is already locked by the
    # publish-fence session. Re-locking it through this second Session would
    # self-deadlock; its read can rely on the held lock and source fingerprint.
    team = team_query.first()
    db.refresh(agent)
    if (not team or team.status != "active" or team.leader_agent_id != agent.id
            or agent.status in ("archived", "disabled")
            or not team_service.member_role(db, team, user.get("id", ""))
            or not db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent.id).first()
            or not team_service.can_invoke(db, user, agent)):
        raise ValueError("领导者或团队授权已变更")
    from routes.tasks_api import _visible
    try:
        _visible(db, user, item.id)
    except HTTPException as exc:
        raise ValueError("任务不可访问") from exc
    key = _evaluation_key(run_id)
    previous = _existing_evaluation(run_id)
    if previous:
        data = previous["data"]
        if data.get("outcome") != outcome or data.get("reason") != reason:
            raise ValueError("本次运行已记录其他评估结论")
        return previous
    if outcome == "no_action":
        already_wrote = _run_has_workspace_writes(run_id, item.id, run.conversation_id)
        if already_wrote:
            raise ValueError("本次运行已执行写操作，不能记录无需行动")
    latest = db.query(ExecutionEvent.sequence).filter_by(run_id=run_id).order_by(ExecutionEvent.sequence.desc()).first()
    event = ExecutionEvent(run_id=run_id, sequence=(latest[0] if latest else 0) + 1,
        event_type=EVALUATION_EVENT, payload_json=json.dumps({"team_id": team.id,
        "task_id": item.id, "agent_id": agent.id, "outcome": outcome, "reason": reason}, ensure_ascii=False))
    db.add(event); db.flush()
    db.add(WorkItemActionReceipt(action_key=key, work_item_id=item.id, agent_id=agent.id,
        action_type=EVALUATION_EVENT, result_ref=str(event.id)))
    db.commit()
    return event.to_dict()


def record_leader_evaluation(db: Session, user: dict, agent: Agent, outcome: str, reason: str) -> dict:
    """Persist an evaluation while holding the run's workspace-action fence."""
    from services.execution_control import current_task_run
    run_id = current_task_run()
    with serialize_run_actions(run_id):
        return _record_leader_evaluation_locked(db, user, agent, outcome, reason)


def has_no_action_evaluation(db: Session, run: WorkItemRun) -> bool:
    # Caller sessions can predate a concurrent evaluation under MySQL's
    # REPEATABLE READ default. This read must observe the evaluation that
    # released serialize_run_actions before admitting a later tool write.
    from database import SessionLocal
    check_db = SessionLocal()
    try:
        receipt = check_db.query(WorkItemActionReceipt).filter_by(
            action_key=_evaluation_key(run.run_id), work_item_id=run.work_item_id,
            agent_id=run.agent_id, action_type=EVALUATION_EVENT).first()
        event = check_db.get(ExecutionEvent, int(receipt.result_ref)) if receipt else None
        return bool(event and event.to_dict()["data"].get("outcome") == "no_action")
    finally:
        check_db.close()


def list_activity(db: Session, team: Team, user: dict, limit: int, offset: int) -> dict:
    """复用任务执行事件，按现有任务 ACL 再筛选，拒绝混入其他团队事件。"""
    from fastapi import HTTPException
    from routes.tasks_api import _visible
    rows = db.query(ExecutionEvent, WorkItem).join(WorkItemRun,
        WorkItemRun.run_id == ExecutionEvent.run_id).join(WorkItem,
        WorkItem.id == WorkItemRun.work_item_id).filter(
        ExecutionEvent.event_type == EVALUATION_EVENT, team_task_predicate(team)).order_by(
        ExecutionEvent.created_at.desc(), ExecutionEvent.id.desc()).all()
    events = []
    for event, item in rows:
        if event.to_dict()["data"].get("team_id") != team.id:
            continue
        try:
            _visible(db, user, item.id)
        except HTTPException:
            continue
        events.append(event.to_dict())
    return {"events": events[offset:offset + limit], "total": len(events), "limit": limit, "offset": offset}


def record_reply_evaluation(db: Session, user: dict, agent: Agent, reply: str) -> None:
    """CLI 文本协议的评估动作也走同一可信运行门禁。"""
    from services.team_agent_actions import parse_actions
    actions = parse_actions(reply)
    evaluations = [action for action in actions if action.get("type") == "evaluate"]
    if len(evaluations) > 1:
        raise ValueError("一次运行只能记录一个领导者评估")
    from services.execution_control import current_task_run
    run = db.query(WorkItemRun).filter_by(run_id=current_task_run()).first()
    if run and has_no_action_evaluation(db, run) and any(action.get("type") != "evaluate" for action in actions):
        raise ValueError("no_action 之后不能执行协作写操作")
    if evaluations:
        action = evaluations[0]
        if action.get("outcome") == "no_action" and len(actions) != 1:
            raise ValueError("no_action 不能同时包含协作写操作")
        record_leader_evaluation(db, user, agent, action.get("outcome"), action.get("reason"))
