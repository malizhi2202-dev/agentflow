"""处理 Agent 在任务运行中提出的结构化团队协作动作。"""
from __future__ import annotations

import json
import re
import hashlib

from sqlalchemy import or_
from sqlalchemy.orm import Session
from time_utils import utcnow

from models.agent import Agent
from models.collab import WorkItem, WorkItemActionReceipt, WorkItemRun
from models.knowledge_source import KnowledgeSource
from models.agent_memory import AgentMemory
from models.teams import Team, TeamAgentMember, TeamMember
from services import collab_service, team_service
from services.attribution import resolve_attribution

ACTION_BLOCK = re.compile(r"<team_actions>\s*(\{.*?\})\s*</team_actions>", re.DOTALL)
MAX_ACTIONS = 10
MAX_DEPTH = 8


class ActionRejected(ValueError):
    pass


def parse_actions(reply: str) -> list[dict]:
    match = ACTION_BLOCK.search(reply or "")
    if not match:
        return []
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise ActionRejected("团队动作 JSON 无效") from exc
    actions = data.get("actions")
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS or not all(isinstance(a, dict) for a in actions):
        raise ActionRejected(f"团队动作必须是最多 {MAX_ACTIONS} 项的数组")
    normalized = []
    for action in actions:
        row = dict(action)
        # Some CLI runtimes serialize the discriminator as `action`; accept it
        # as an alias while keeping `type` as the canonical internal shape.
        if not row.get("type") and row.get("action"):
            row["type"] = row.pop("action")
        normalized.append(row)
    return normalized


def visible_context(db: Session, item: WorkItem, agent: Agent, *,
                    caller_id: str | None = None,
                    defer_evaluation_to_final_response: bool = False) -> str:
    """仅给执行 Agent 提供当前运行发起人有权访问的团队成员与资料目录。"""
    if not item.team_id or not str(item.team_id).isdigit():
        return ""
    team = db.query(Team).filter(Team.id == int(item.team_id), Team.status == "active").first()
    if not team or not db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent.id).first():
        return ""
    if caller_id is not None:
        human = str(caller_id).strip()
        if not human:
            return ""
    else:
        # Preserve compatibility for direct callers that have no persisted run
        # context. Execution paths must pass WorkItemRun.originator_id instead.
        try:
            human = resolve_attribution(db, actor_id=str(agent.id), actor_kind="agent",
                                        task_id=item.id)["originator_id"]
        except ValueError:
            return ""
    if not db.query(TeamMember).filter_by(team_id=team.id, user_id=human).first():
        return ""
    members = db.query(TeamAgentMember, Agent).join(Agent, Agent.id == TeamAgentMember.agent_id).filter(
        TeamAgentMember.team_id == team.id, Agent.status.notin_(("archived", "disabled"))
    ).all()
    members = [(row, candidate) for row, candidate in members
               if candidate.owner_id == human or candidate.owner_id == team.owner_user_id
               or candidate.visibility == "public"]
    from services.task_group_bindings import participant_agent_ids
    participants = participant_agent_ids(db, item)
    if participants is not None:
        members = [(row, candidate) for row, candidate in members if candidate.id in participants]
        from types import SimpleNamespace
        known = {candidate.id for _, candidate in members}
        for candidate in db.query(Agent).filter(Agent.id.in_(participants),
                Agent.status.notin_(('disabled', 'archived'))).all():
            if candidate.id not in known and team_service.can_invoke(db, {'id':human}, candidate):
                members.append((SimpleNamespace(role='task_member'), candidate))
    sources = db.query(KnowledgeSource).filter(KnowledgeSource.agent_id == agent.id,
        KnowledgeSource.enabled.is_(True), KnowledgeSource.status == "indexed").all()
    catalog = [{"id": a.id, "name": a.name, "role": row.role} for row, a in members]
    allowed_sources = {source.id: source for source in sources
                       if source.owner_id == human or source.team_id == team.id}
    materials = [{"id": source.id, "name": source.name, "description": source.description[:300]}
                 for source in allowed_sources.values()]
    snippets = []
    allowed_ids = set(allowed_sources)
    if allowed_ids:
        allowed_owners = {source.owner_id for source in allowed_sources.values()}
        domain_filter = ((AgentMemory.domain_id == agent.domain_id) | AgentMemory.domain_id.is_(None)
                         if agent.domain_id is not None else AgentMemory.domain_id.is_(None))
        now = utcnow()
        chunks = db.query(AgentMemory).filter(
            AgentMemory.agent_id == agent.id,
            AgentMemory.owner_id.in_(allowed_owners),
            AgentMemory.memory_type == "document",
            domain_filter,
            or_(AgentMemory.expires_at.is_(None), AgentMemory.expires_at > now),
        ).order_by(AgentMemory.id.desc()).limit(100).all()
        for memory in chunks:
            try:
                value = json.loads(memory.value or "{}")
                source_id = int(value.get("source_id") or 0)
                if memory.owner_id != allowed_sources[source_id].owner_id:
                    continue
                if source_id in allowed_ids and value.get("text"):
                    snippets.append({"source_id": source_id, "text": str(value["text"])[:2000]})
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
            if len(snippets) >= 3:
                break
    leader_guidance = (
        '如果当前是领导者任务，必须在最终回复输出有效JSON，例如 <team_actions>{"actions":[{"type":"evaluate","outcome":"action","reason":"已执行实际协作动作"}]}</team_actions>；不要输出函数调用语法。'
        "outcome 只能是 action/no_action/failed；远程 CLI 回合不能调用 record_team_evaluation 工具。"
        if defer_evaluation_to_final_response else
        "如果当前是领导者任务，每次运行必须调用 record_team_evaluation(outcome,reason) 记录 action/no_action/failed；"
        "CLI 也可在 team_actions 中输出 evaluate(outcome,reason)。无需动作时记录 no_action，不能用评论代替，"
        "不应更改任务状态或同时执行其他写操作。评估调用失败时，留简短评论说明原因。"
    )
    leader_guidance += ('只要本轮已经写评论、派任务、修改状态或产物，就不能选择no_action；'
        'no_action仅用于整轮没有写操作。尚有可执行的验收或修复时，应自主派发并执行，而非仅列出阻断。')
    role_guidance = (
        "你是本团队领导者，负责理解团队目标、协调成员、拆解并派发任务、跟踪执行、汇总结果；"
        "收到成员进展后，判断是否需要追加子任务或指派协作，再向任务发起人汇报。" + leader_guidance
        if team.leader_agent_id == agent.id else
        "你是团队执行成员，负责承接任务、同步进展、补充评论和引用有权访问的资料；"
        "需要协作时可提出或派发团队任务，并在完成后向领导者说明结果。"
    )
    return (f"\n\n{role_guidance}\n团队协作：你可以在回复末尾输出结构化动作，格式示例："
            "<team_actions>{\"actions\":[{\"type\":\"comment\",\"body\":\"进展说明\"}]}</team_actions>。"
            "允许的动作：comment(body)、create_subtask(title,description,assignee_id 可选)、"
            "assign(task_id,assignee_id)、set_status(task_id,status)、cite_source(source_id,note)。"
            "服务端会校验权限与幂等；普通文字不会触发动作。每次最多 10 项。"
            f"\n团队规约：{team.instructions[:2000]}"
            f"\n可协作 Agent：{json.dumps(catalog, ensure_ascii=False)}"
            f"\n可引用资料目录：{json.dumps(materials, ensure_ascii=False)}"
            f"\n已授权文档摘录：{json.dumps(snippets, ensure_ascii=False)}")


def _depth(db: Session, item: WorkItem) -> int:
    depth, seen = 0, set()
    while item.parent_id:
        if item.id in seen or depth >= MAX_DEPTH:
            raise ActionRejected("任务链过深或形成循环")
        seen.add(item.id)
        item = db.query(WorkItem).filter(WorkItem.id == item.parent_id).first()
        if not item:
            raise ActionRejected("父任务不存在")
        depth += 1
    return depth


def _dispatch_applied_action(db: Session, kind: str, ref: str, agent: Agent, key: str) -> None:
    if kind in ("create_subtask", "assign"):
        target = db.get(WorkItem, int(ref))
        if target:
            collab_service.queue_auto_dispatch(db, target, f"agent:{agent.id}", dispatch_key=key)


def _existing_action_receipt(action_key: str) -> dict | None:
    """Read idempotency receipts from a fresh transaction after acquiring the run fence."""
    from database import SessionLocal
    check_db = SessionLocal()
    try:
        row = check_db.query(WorkItemActionReceipt).filter_by(action_key=action_key).first()
        if row is None:
            return None
        return {"action_key": row.action_key, "action_type": row.action_type,
                "result_ref": row.result_ref}
    finally:
        check_db.close()


def _persist_action_attempt(db: Session, action_key: str, item: WorkItem,
                            agent: Agent, kind: str) -> None:
    """Durably mark an action before invoking a helper that may commit its effect."""
    db.add(WorkItemActionReceipt(action_key=action_key, work_item_id=item.id,
        agent_id=agent.id, action_type="tool_attempt", result_ref=kind))
    db.commit()


def post_run_completion_comment(db: Session, run_id: str, item: WorkItem, agent: Agent,
                                body: str, originator_id: str) -> dict | None:
    """Persist the natural-language task reply under the same no_action fence."""
    body = str(body or "").strip()
    if not body:
        return None
    from database import SessionLocal
    from services.team_activity import has_no_action_evaluation, serialize_run_actions

    action_key = f"{run_id}:completion-comment"
    with serialize_run_actions(run_id):
        run = db.query(WorkItemRun).filter_by(run_id=run_id).first()
        if not run or run.work_item_id != item.id or run.agent_id != agent.id:
            raise ActionRejected("任务完成评论缺少有效的运行上下文")
        if has_no_action_evaluation(db, run):
            return None
        already_commented = db.query(WorkItemActionReceipt.id).filter(
            WorkItemActionReceipt.work_item_id == item.id,
            WorkItemActionReceipt.agent_id == agent.id,
            WorkItemActionReceipt.action_key.startswith(f"{run_id}:", autoescape=True),
            WorkItemActionReceipt.action_type.in_(("comment_task", "comment")),
            WorkItemActionReceipt.result_ref != "",
        ).first()
        if already_commented:
            # comment_task has already published this run's result and woken
            # the Team leader. Do not publish the same answer a second time.
            return None

        check_db = SessionLocal()
        try:
            existing_id = check_db.query(WorkItemActionReceipt.id).filter_by(
                action_key=action_key, work_item_id=item.id, agent_id=agent.id).scalar()
        finally:
            check_db.close()
        receipt = (db.query(WorkItemActionReceipt).filter_by(id=existing_id).with_for_update().first()
                   if existing_id is not None else None)
        if receipt is None:
            receipt = WorkItemActionReceipt(action_key=action_key, work_item_id=item.id,
                agent_id=agent.id, action_type="tool_attempt", result_ref="completion_comment")
            db.add(receipt)
            # Save the attempt before add_comment, which commits its own side effect.
            db.commit()
            db.refresh(receipt)

        result = collab_service.add_comment(db, item, str(agent.id), body,
            author_kind="agent", originator_id=originator_id, source_run_id=run_id)
        collab_service.queue_team_leader_after_agent_comment(
            db, item, agent.id, result["comment"], originator_id)
        receipt.action_type = "completion_comment"
        receipt.result_ref = str(result["comment"]["id"])
        db.commit()
        return result


def _apply_run_actions_locked(db: Session, run_id: str, item: WorkItem, agent: Agent, reply: str) -> list[dict]:
    """逐项执行；每项有 run 作用域收据，拒绝跨团队和无授权派发。"""
    db.refresh(item)
    from services.task_status_catalog import effective_status
    if effective_status(db, item.workspace_id, item.status) in ("done", "cancelled"):
        return []
    actions = parse_actions(reply)
    if not actions:
        return []
    if not item.team_id or not str(item.team_id).isdigit():
        raise ActionRejected("任务不属于团队")
    team = db.query(Team).filter(Team.id == int(item.team_id), Team.status == "active").first()
    if not team or not db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=agent.id).first():
        raise ActionRejected("Agent 不是活跃团队成员")
    attribution = resolve_attribution(db, actor_id=str(agent.id), actor_kind="agent", task_id=item.id)
    human = attribution["originator_id"]
    if not db.query(TeamMember).filter_by(team_id=team.id, user_id=human).first():
        raise ActionRejected("链顶人类已不在团队")
    if agent.owner_id != human and agent.visibility != "public":
        raise ActionRejected("链顶人类无权调用此 Agent")
    results = []
    for index, action in enumerate(actions):
        from services.execution_control import check_cancelled
        check_cancelled()
        kind = str(action.get("type") or "")
        key = f"{run_id}:{index}"
        comment_key = "action-" + hashlib.sha256(key.encode()).hexdigest()
        old = _existing_action_receipt(key)
        if old:
            if old["action_type"] == "tool_attempt":
                raise ActionRejected(
                    f"此前结构化动作 {old['result_ref'] or kind} 的执行结果不确定，已停止重放")
            _dispatch_applied_action(db, old["action_type"], old["result_ref"], agent, old["action_key"])
            results.append({"type": kind, "result_ref": old["result_ref"], "deduped": True})
            continue
        target = item
        if kind in ("assign", "set_status"):
            target = db.query(WorkItem).filter(WorkItem.id == int(action.get("task_id", item.id) or 0),
                WorkItem.team_id == str(team.id)).first()
            if target is None or (target.id != item.id and target.parent_id != item.id):
                raise ActionRejected("只能操作当前任务或直接子任务")
        ref = ""
        if kind == "evaluate":
            # 已在输出评论之前记录；重放仍经过运行身份和 leader 门禁。
            from services.team_activity import record_leader_evaluation
            from auth import get_user
            caller = get_user(human)
            if caller is None:
                raise ActionRejected("调用者已不存在")
            event = record_leader_evaluation(db, caller, agent, action.get("outcome"), action.get("reason"))
            ref = str(event["id"])
        elif kind == "comment":
            body = str(action.get("body") or "").strip()[:10000]
            if not body:
                raise ActionRejected("评论不能为空")
            _persist_action_attempt(db, key, item, agent, kind)
            result = collab_service.add_comment(db, item, str(agent.id), body,
                author_kind="agent", originator_id=human, source_run_id=comment_key)
            ref = str(result["comment"]["id"])
            collab_service.queue_team_leader_after_agent_comment(
                db, item, agent.id, result["comment"], human,
            )
        elif kind == "create_subtask":
            _depth(db, item)
            title = str(action.get("title") or "").strip()[:255]
            if not title:
                raise ActionRejected("子任务标题不能为空")
            target_id = action.get("assignee_id")
            if target_id is not None:
                from services.task_group_bindings import participant_agent_ids
                participants = participant_agent_ids(db, item)
                if participants is not None and int(target_id) not in participants:
                    raise ActionRejected('目标Agent不在该任务限定的群成员范围')
                target_agent = db.query(Agent).filter(Agent.id == int(target_id)).first()
                if not target_agent or target_agent.id == agent.id or target_agent.status in ("archived", "disabled"):
                    raise ActionRejected("目标 Agent 不可运行或不能派给自己")
                if participants is None and not db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=target_agent.id).first():
                    raise ActionRejected("目标 Agent 不在团队")
                if not team_service.can_invoke(db, {"id": human}, target_agent):
                    raise ActionRejected("链顶人类无权调用目标 Agent")
            existing = db.query(WorkItem).filter(WorkItem.parent_id == item.id,
                WorkItem.description.contains(f"[action:{key}]")).first()
            if existing:
                child = existing
            else:
                _persist_action_attempt(db, key, item, agent, kind)
                child = collab_service.create_item(db, creator=human, title=title,
                    description=f"[action:{key}] " + str(action.get("description") or "")[:10000],
                    team_id=str(team.id), project_id=item.project_id, parent_id=item.id,
                    assignee_kind="agent" if target_id is not None else None,
                    assignee_id=str(target_id) if target_id is not None else None,
                    status="todo", triage_state="triaged")
            ref = str(child.id)
        elif kind == "assign":
            target_id = int(action.get("assignee_id") or 0)
            from services.task_group_bindings import participant_agent_ids
            participants = participant_agent_ids(db, item)
            if participants is not None and target_id not in participants:
                raise ActionRejected('目标Agent不在该任务限定的群成员范围')
            target_agent = db.query(Agent).filter(Agent.id == target_id).first()
            if not target_agent or target_agent.status in ("archived", "disabled"):
                raise ActionRejected("目标 Agent 不可运行")
            if participants is None and not db.query(TeamAgentMember).filter_by(team_id=team.id, agent_id=target_id).first():
                raise ActionRejected("目标 Agent 不在团队")
            if not team_service.can_invoke(db, {"id": human}, target_agent):
                raise ActionRejected("链顶人类无权调用目标 Agent")
            if target.assignee_kind == "agent" and target.assignee_id == str(target_id):
                raise ActionRejected("任务已派给此 Agent，拒绝循环派发")
            if db.query(WorkItemRun).filter(WorkItemRun.work_item_id == target.id).count() >= MAX_DEPTH:
                raise ActionRejected("任务已达到派发次数上限")
            if db.query(WorkItemRun).filter(WorkItemRun.work_item_id == target.id,
                    WorkItemRun.agent_id == target_id).first():
                raise ActionRejected("目标 Agent 已处理此任务，拒绝循环派发")
            _persist_action_attempt(db, key, item, agent, kind)
            collab_service.assign(db, target, f"agent:{agent.id}", "agent", str(target_id))
            ref = str(target.id)
        elif kind == "set_status":
            status = str(action.get("status") or "")
            if target.status != status:
                _persist_action_attempt(db, key, item, agent, kind)
                collab_service.change_status(db, target, f"agent:{agent.id}", status)
            ref = str(target.id)
        elif kind == "cite_source":
            source = db.query(KnowledgeSource).filter(KnowledgeSource.id == int(action.get("source_id") or 0),
                KnowledgeSource.agent_id == agent.id, KnowledgeSource.enabled.is_(True)).first()
            if not source or not (source.owner_id == human or source.team_id == team.id):
                raise ActionRejected("资料未挂载或无权引用")
            note = str(action.get("note") or "").strip()[:1000]
            _persist_action_attempt(db, key, item, agent, kind)
            result = collab_service.add_comment(db, item, str(agent.id),
                f"引用资料：{source.name}（资料 #{source.id}，版本 {source.updated_at.isoformat() if source.updated_at else '未知'}）"
                + (f"\n{note}" if note else ""),
                author_kind="agent", originator_id=human, source_run_id=comment_key)
            ref = str(result["comment"]["id"])
            collab_service.queue_team_leader_after_agent_comment(
                db, item, agent.id, result["comment"], human,
            )
        else:
            raise ActionRejected(f"未知团队动作: {kind}")
        receipt = db.query(WorkItemActionReceipt).filter_by(action_key=key).with_for_update().first()
        if receipt is None:
            # Evaluation has its own durable leader-evaluation receipt and does
            # not create a tool_attempt that would make no_action reject itself.
            receipt = WorkItemActionReceipt(action_key=key, work_item_id=item.id,
                agent_id=agent.id, action_type=kind, result_ref=ref)
            db.add(receipt)
        else:
            receipt.action_type = kind
            receipt.result_ref = ref
        db.commit()
        _dispatch_applied_action(db, kind, ref, agent, key)
        results.append({"type": kind, "result_ref": ref})
    return results


def apply_run_actions(db: Session, run_id: str, item: WorkItem, agent: Agent, reply: str) -> list[dict]:
    """Serialize structured collaboration writes with the leader no_action gate."""
    from services.team_activity import has_no_action_evaluation, serialize_run_actions
    with serialize_run_actions(run_id):
        actions = parse_actions(reply)
        if actions:
            run = db.query(WorkItemRun).filter_by(run_id=run_id).first()
            if (run and has_no_action_evaluation(db, run)
                    and any(action.get("type") != "evaluate" for action in actions)):
                raise ActionRejected("当前运行已记录无需行动，不能再执行协作写操作")
        return _apply_run_actions_locked(db, run_id, item, agent, reply)
