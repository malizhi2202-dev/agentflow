"""Private, append-only fingerprints for memory context used by Agent runs."""
from __future__ import annotations

from time_utils import utcnow
import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy.orm import Session

from models.rsi import RSIMemoryRunSnapshot

_team_context_publish_fence_depth: ContextVar[int] = ContextVar(
    "team_context_publish_fence_depth", default=0,
)


def team_context_publish_fence_active() -> bool:
    """Whether this execution already holds its Team row publish fence."""
    return _team_context_publish_fence_depth.get() > 0


def _sha256_fragment(rendered: dict) -> str:
    return hashlib.sha256(json.dumps(rendered, ensure_ascii=False).encode("utf-8")).hexdigest()


def _current_actor(caller_id: str, db_bind=None) -> dict | None:
    """Read current account state through a fresh transaction, not a request snapshot."""
    from models.user import AppUser
    if db_bind is None:
        from database import SessionLocal
        db = SessionLocal()
    else:
        from sqlalchemy.orm import sessionmaker
        db = sessionmaker(bind=db_bind, expire_on_commit=False)()
    try:
        # Keep authorization reads on this execution's database bind. In particular,
        # do not use user_store.available(): it deliberately swallows SQL errors for
        # ordinary migration reads, which would turn a failed authority check into a
        # users.json lookup (possibly from a different database/configuration).
        row = db.query(AppUser).filter(AppUser.id == str(caller_id)).first()
        if row is not None:
            return row.to_dict()
        if db.query(AppUser.id).first() is not None:
            return None
    finally:
        db.close()

    # The established migration contract treats a successfully queried, empty table
    # as the legacy file-backed mode. Read that file directly; never route through
    # auth.get_user(), which would open the global database rather than db_bind.
    from auth import _locked_read, _users_file
    raw = _locked_read(_users_file())
    if not raw:
        return None
    data = json.loads(raw)
    users = data.get("users", []) if isinstance(data, dict) else []
    return next((user for user in users
                 if isinstance(user, dict) and str(user.get("id") or "") == str(caller_id)), None)


def record_memory_run_snapshot(db: Session, *, agent_message_id: int, agent_id: int,
                               caller_id: str, memory_context: str,
                               rsi_sources: list[dict] | None = None,
                               memory_sources: list[dict] | None = None) -> RSIMemoryRunSnapshot:
    """Persist RSI and other selected source fingerprints before a provider call.

    The source fragment itself is deliberately not duplicated in this ledger. Its hash is
    computed from the exact truncated JSON object inserted into the prompt. Memory content
    is currently immutable through the API, so the source id plus this fingerprint identifies
    the version used without copying private source text into a second long-lived table.
    """
    row = RSIMemoryRunSnapshot(
        agent_message_id=agent_message_id,
        agent_id=agent_id,
        caller_id=str(caller_id),
        memory_context_sha256=hashlib.sha256((memory_context or "").encode("utf-8")).hexdigest(),
        rsi_sources_json=list(rsi_sources or []),
        memory_sources_json=list(memory_sources or []),
        captured_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@contextmanager
def team_context_publish_fence(*, agent_id: int, caller_id: str,
                               source_manifest: list[dict] | None,
                               db_bind=None, task_run_id: str | None = None,
                               message_id: int | None = None,
                               lock_work_items: bool = True,
                               allow_cancelled_reply: bool = False):
    """Hold a run-wide publish fence and, when needed, validate Team context rows.

    Cancellation, terminal task status, deletion, and output publication all take
    the same per-run lock. The run check also applies when there is no Team source
    manifest; ordinary Agent tasks need the same cancellation boundary.
    """
    from services.execution_control import (ExecutionCancelled, current_cancel_event,
                                             current_task_run)

    active_run_id = str(task_run_id or current_task_run() or "")
    if active_run_id:
        from services.team_activity import serialize_run_actions

        with serialize_run_actions(active_run_id):
            if db_bind is None:
                from database import SessionLocal
                run_db = SessionLocal()
            else:
                from sqlalchemy.orm import sessionmaker
                run_db = sessionmaker(bind=db_bind, expire_on_commit=False)()
            try:
                from models.collab import WorkItemRun
                with run_db.no_autoflush:
                    run = run_db.query(WorkItemRun).filter(
                        WorkItemRun.run_id == active_run_id,
                    ).populate_existing().first()
                revoked_or_deleted = bool(run and run.cancel_reason in (
                    "context_revoked", "task_deleted",
                ))
                if (run is None or run.status != "running"
                        or (run.cancel_requested_at is not None
                            and (not allow_cancelled_reply or revoked_or_deleted))):
                    event = current_cancel_event()
                    if event is not None:
                        event.set()
                    raise ExecutionCancelled("任务运行已停止，不能发布执行结果")
            finally:
                run_db.close()
            with _team_context_source_rows_fence(
                    agent_id=agent_id, caller_id=caller_id,
                    source_manifest=source_manifest, db_bind=db_bind,
                    task_run_id=active_run_id, message_id=message_id,
                    lock_work_items=lock_work_items):
                yield
        return

    with _team_context_source_rows_fence(
            agent_id=agent_id, caller_id=caller_id,
            source_manifest=source_manifest, db_bind=db_bind,
            task_run_id=None, message_id=message_id,
            lock_work_items=lock_work_items):
        yield


@contextmanager
def _team_context_source_rows_fence(*, agent_id: int, caller_id: str,
                                    source_manifest: list[dict] | None,
                                    db_bind=None, task_run_id: str | None = None,
                                    message_id: int | None = None,
                                    lock_work_items: bool = True):
    """Serialize Team-context revocations against publishing a task reply.

    The provider call runs without these locks. At the output boundary, a fresh
    MySQL session locks the rows that authorize and render the Team context,
    verifies its fingerprint, and stays open while the caller persists output.
    Concurrent deletes/updates to those rows then take effect either before the
    output (and fail this check) or after it has been committed.
    """
    sources = [dict(source) for source in (source_manifest or ())
               if isinstance(source, dict) and source.get("source_type") == "team_context"]
    if not sources:
        yield
        return

    normalized: list[tuple[int, int, int]] = []
    try:
        for source in sources:
            team_id = int(source.get("team_id") or 0)
            work_item_id = int(source.get("work_item_id") or 0)
            source_agent_id = int(source.get("agent_id") or 0)
            if (team_id <= 0 or work_item_id <= 0 or source_agent_id != int(agent_id)
                    or not source.get("version_sha256")):
                raise ValueError
            normalized.append((team_id, work_item_id, source_agent_id))
    except (TypeError, ValueError) as exc:
        from services.execution_control import ExecutionCancelled
        raise ExecutionCancelled("团队上下文来源清单无效，已停止发布") from exc

    if db_bind is None:
        from database import SessionLocal
        lock_db = SessionLocal()
    else:
        from sqlalchemy.orm import sessionmaker
        lock_db = sessionmaker(bind=db_bind, expire_on_commit=False)()

    def cancel_revoked_run(reason: str) -> None:
        from services.execution_control import current_cancel_event, current_task_run
        from models.collab import WorkItemRun
        from models.message import Message
        from services.execution_control import ExecutionCancelled

        active_task_run_id = task_run_id or current_task_run()
        if active_task_run_id:
            run = lock_db.query(WorkItemRun).filter(
                WorkItemRun.run_id == str(active_task_run_id),
            ).with_for_update().first()
            if run is not None and run.status == "running":
                run.cancel_requested_at = run.cancel_requested_at or utcnow()
                run.cancel_reason = run.cancel_reason or "context_revoked"
            if run is not None and message_id:
                late_message = lock_db.query(Message).filter(
                    Message.id == int(message_id),
                    Message.conversation_id == run.conversation_id,
                    Message.role == "agent",
                ).with_for_update().first()
                if late_message is not None:
                    late_message.content = "已停止"
                    late_message.status = "stopped"
            if run is not None:
                lock_db.commit()
        event = current_cancel_event()
        if event is not None:
            event.set()
        raise ExecutionCancelled(reason)

    try:
        from sqlalchemy import or_
        from models.agent import Agent
        from models.agent_memory import AgentMemory
        from models.collab import WorkItem
        from models.knowledge_source import KnowledgeSource
        from models.teams import Team, TeamAgentMember, TeamMember
        from services.team_agent_actions import visible_context

        team_ids = sorted({team_id for team_id, _item_id, _agent_id in normalized})
        item_ids = sorted({item_id for _team_id, item_id, _agent_id in normalized})

        # Stable lock order avoids a worker-vs-worker lock cycle. The Team lock
        # fences instructions/status; the outer task-output fence deliberately
        # leaves WorkItem unlocked so authorized set_status/assign actions can
        # update it through the action session without self-deadlocking.
        (lock_db.query(Team).filter(Team.id.in_(team_ids))
         .order_by(Team.id.asc()).with_for_update().all())
        item_query = lock_db.query(WorkItem).filter(WorkItem.id.in_(item_ids)).order_by(
            WorkItem.id.asc(),
        )
        if lock_work_items:
            items = item_query.with_for_update().all()
        else:
            # Delay the first consistent read until all permission/content rows
            # are locked, so Team rendering does not reuse an older RR snapshot.
            items = []
        (lock_db.query(TeamMember).filter(
            TeamMember.team_id.in_(team_ids), TeamMember.user_id == str(caller_id),
        ).order_by(TeamMember.team_id.asc(), TeamMember.id.asc())
         .with_for_update().all())
        agent_members = (lock_db.query(TeamAgentMember).filter(
            TeamAgentMember.team_id.in_(team_ids),
        ).order_by(TeamAgentMember.team_id.asc(), TeamAgentMember.id.asc())
         .with_for_update().all())
        agent_ids = sorted({int(agent_id), *(int(row.agent_id) for row in agent_members)})
        (lock_db.query(Agent).filter(Agent.id.in_(agent_ids))
         .order_by(Agent.id.asc()).with_for_update().all())
        (lock_db.query(KnowledgeSource).filter(
            KnowledgeSource.agent_id == int(agent_id),
            or_(KnowledgeSource.owner_id == str(caller_id),
                KnowledgeSource.team_id.in_(team_ids)),
        ).order_by(KnowledgeSource.id.asc()).with_for_update().all())
        (lock_db.query(AgentMemory).filter(
            AgentMemory.agent_id == int(agent_id),
            AgentMemory.memory_type == "document",
        ).order_by(AgentMemory.id.asc()).with_for_update().all())
        if not lock_work_items:
            items = item_query.all()

        for team_id, work_item_id, source_agent_id in normalized:
            item = next((row for row in items if row.id == work_item_id), None)
            current_agent = lock_db.get(Agent, source_agent_id)
            if (item is None or current_agent is None
                    or not str(item.team_id or "").isdigit()
                    or int(item.team_id) != team_id):
                cancel_revoked_run("团队任务、归属或 Agent 已变化，已停止发布")
            context = visible_context(lock_db, item, current_agent, caller_id=str(caller_id))
            fingerprint = hashlib.sha256(context.encode("utf-8")).hexdigest() if context else ""
            expected = next(
                source.get("version_sha256") for source in sources
                if int(source.get("team_id") or 0) == team_id
                and int(source.get("work_item_id") or 0) == work_item_id
                and int(source.get("agent_id") or 0) == source_agent_id
            )
            if not context or fingerprint != expected:
                cancel_revoked_run("团队成员、规约或可用资料已变化，已停止发布")

        token = _team_context_publish_fence_depth.set(
            _team_context_publish_fence_depth.get() + 1,
        )
        try:
            yield
        finally:
            _team_context_publish_fence_depth.reset(token)
    finally:
        if lock_db.in_transaction():
            lock_db.rollback()
        lock_db.close()


def _memory_source_change_reason(db: Session, *, agent_id: int, agent_owner_id: str,
                                caller_id: str, sources: list[dict], query: str,
                                actor: dict | None, pinned=False) -> str:
    if not sources:
        return ""
    from models.agent_memory import AgentMemory
    from models.knowledge_source import KnowledgeSource
    from models.memory_space import (AgentMemorySpaceMount, MemorySpace, MemorySpaceEntry,
                                     MemorySpaceDocument, MemorySpaceDocumentChunk)
    from models.project import Project
    from services.project_access import can_read_project, can_use_project, project_in_workspace

    source_types = {str(source.get("source_type") or "") for source in sources}
    permission_actor = (actor if actor and str(actor.get("id") or "") == str(caller_id)
                        else {"id": caller_id, "role": "member", "active": True})

    space_ids = {int(source["memory_space_id"]) for source in sources
                 if source.get("memory_space_id") is not None}
    spaces: dict[int, tuple[MemorySpace, Project]] = {}
    if space_ids:
        rows = db.query(MemorySpace, Project).join(
            Project, Project.id == MemorySpace.project_id,
        ).join(
            AgentMemorySpaceMount,
            AgentMemorySpaceMount.memory_space_id == MemorySpace.id,
        ).filter(
            AgentMemorySpaceMount.agent_id == agent_id,
            MemorySpace.id.in_(space_ids),
            MemorySpace.owner_id == Project.owner_id,
        ).all()
        spaces = {space.id: (space, project) for space, project in rows}

    space_access: dict[int, bool] = {}
    def space_is_current(space_id: int) -> tuple[MemorySpace, Project] | None:
        pair = spaces.get(space_id)
        if pair is None:
            return None
        if space_id not in space_access:
            space, project = pair
            space_access[space_id] = bool(
                project_in_workspace(db, project, permission_actor)
                and (space.visibility == "public"
                     or can_use_project(db, project, permission_actor))
            )
        if not space_access[space_id]:
            return None
        return pair

    project_read_access: dict[int, bool] = {}
    project_use_access: dict[int, bool] = {}

    def project_is_readable(project: Project) -> bool:
        if project.id not in project_read_access:
            project_read_access[project.id] = can_read_project(db, project, permission_actor)
        return project_read_access[project.id]

    def project_is_usable(project: Project) -> bool:
        if project.id not in project_use_access:
            project_use_access[project.id] = can_use_project(db, project, permission_actor)
        return project_use_access[project.id]

    def mismatch(source: dict, rendered: dict) -> bool:
        # Membership, expiry, deletion, source identity and index generations
        # are checked separately and remain mandatory even during inference.
        if pinned and source.get("source_type") in {
            "agent_memory", "knowledge_chunk", "mounted_knowledge_chunk",
            "memory_space_entry", "memory_space_document_chunk",
        }:
            return False
        return _sha256_fragment(rendered) != source.get("version_sha256")

    try:
        if "mounted_skill" in source_types:
            from services.agent_execution_context import mounted_skills, _skill_source_fingerprint
            current_skills = {
                int(skill.id): skill
                for skill in mounted_skills(db, agent_id, caller_id)
            }
            for source in sources:
                if source.get("source_type") != "mounted_skill":
                    continue
                if int(source.get("agent_id") or 0) != int(agent_id):
                    return "技能来源的 Agent 绑定已变化"
                skill = current_skills.get(int(source["source_id"]))
                if skill is None:
                    return "挂载技能已撤权、停用或当前用户已无权使用"
                if _skill_source_fingerprint(skill) != source.get("version_sha256"):
                    return "挂载技能内容已更新，请重新发起运行"

        if "team_context" in source_types:
            from models.agent import Agent
            from models.collab import WorkItem
            from services.team_agent_actions import visible_context
            current_agent = db.get(Agent, agent_id)
            if current_agent is None or current_agent.owner_id != agent_owner_id:
                return "团队上下文所属 Agent 已变化或不可用"
            for source in sources:
                if source.get("source_type") != "team_context":
                    continue
                if int(source.get("agent_id") or 0) != int(agent_id):
                    return "团队上下文的 Agent 绑定已变化"
                item = db.get(WorkItem, int(source.get("work_item_id") or 0))
                team_id = int(source.get("team_id") or 0)
                if item is None or not str(item.team_id or "").isdigit() \
                        or int(item.team_id) != team_id:
                    return "团队任务或团队归属已变化"
                current_context = visible_context(
                    db, item, current_agent, caller_id=caller_id,
                )
                if not current_context:
                    return "团队成员、Agent 关系或团队状态已撤权"
                current_hash = hashlib.sha256(current_context.encode("utf-8")).hexdigest()
                if current_hash != source.get("version_sha256"):
                    return "团队规约或可用资料已更新，请重新发起运行"

        if "chat_project_context" in source_types:
            from services.chat_service import _project_context
            for source in sources:
                if source.get("source_type") != "chat_project_context":
                    continue
                current_manifest: list[dict] = []
                try:
                    _project_context(db, int(source["project_id"]), caller_id,
                                     source_manifest=current_manifest, actor=permission_actor,
                                     query=query, require_current_files=not pinned,
                                     # Validate only the material supplied to this turn.
                                     # Indexing a new hit must not cancel an active scene.
                                     source_snapshot=source if source.get('project_base_sha256') else None)
                except ValueError:
                    return "当前项目已撤权或不可用"
                if source.get('project_base_sha256') and current_manifest:
                    # Ordinary edits may wait for the next turn. Disappearance
                    # of a previously visible entry/chunk must still revoke.
                    if any(current_manifest[0].get(k) != source.get(k) for k in
                           ('project_base_sha256', 'entry_ids', 'document_chunk_ids')):
                        return "当前项目上下文已更新，请重新发起运行"
                    if pinned:
                        continue
                if (not current_manifest
                        or current_manifest[0].get("version_sha256")
                        != source.get("version_sha256")):
                    return "当前项目上下文已更新，请重新发起运行"

        if "agent_memory" in source_types:
            from time_utils import utcnow as current_time
            from models.agent import Agent
            agent = db.get(Agent, agent_id)
            if agent is None or agent.owner_id != agent_owner_id:
                return "Agent 记忆所属 Agent 已变化或不可用"
            ids = {int(source["source_id"]) for source in sources
                   if source.get("source_type") == "agent_memory"}
            domain_filter = ((AgentMemory.domain_id == agent.domain_id) | AgentMemory.domain_id.is_(None)
                             if agent.domain_id is not None else AgentMemory.domain_id.is_(None))
            rows = db.query(AgentMemory).filter(
                AgentMemory.id.in_(ids), AgentMemory.agent_id == agent_id,
                AgentMemory.owner_id == caller_id, AgentMemory.memory_type != "document",
                domain_filter,
                (AgentMemory.expires_at.is_(None) | (AgentMemory.expires_at > current_time())),
            ).all()
            by_id = {row.id: row for row in rows}
            for source in sources:
                if source.get("source_type") != "agent_memory":
                    continue
                row = by_id.get(int(source["source_id"]))
                if row is None:
                    return "引用的 Agent 记忆已撤权、过期或删除"
                value = row.value or ""
                try:
                    parsed = json.loads(value)
                    value = json.dumps(parsed, ensure_ascii=False) if not isinstance(parsed, str) else parsed
                except (TypeError, ValueError):
                    pass
                if mismatch(source, {"key": row.key, "type": row.memory_type,
                                     "value": str(value)[:1200]}):
                    return "引用的 Agent 记忆已更新，请重新发起运行"

        if "knowledge_chunk" in source_types:
            from time_utils import utcnow as current_time
            from models.agent import Agent
            agent = db.get(Agent, agent_id)
            if agent is None or agent.owner_id != agent_owner_id:
                return "知识资料所属 Agent 已变化或不可用"
            ids = {int(source["source_id"]) for source in sources
                   if source.get("source_type") == "knowledge_chunk"}
            source_ids = {int(source["knowledge_source_id"]) for source in sources
                          if source.get("source_type") == "knowledge_chunk"}
            domain_filter = ((AgentMemory.domain_id == agent.domain_id) | AgentMemory.domain_id.is_(None)
                             if agent.domain_id is not None else AgentMemory.domain_id.is_(None))
            chunk_rows = db.query(AgentMemory).filter(
                AgentMemory.id.in_(ids), AgentMemory.agent_id == agent_id,
                AgentMemory.owner_id == caller_id, AgentMemory.memory_type == "document",
                domain_filter,
                (AgentMemory.expires_at.is_(None) | (AgentMemory.expires_at > current_time())),
            ).all()
            chunks = {row.id: row for row in chunk_rows}
            source_rows = db.query(KnowledgeSource).filter(
                KnowledgeSource.id.in_(source_ids), KnowledgeSource.agent_id == agent_id,
                KnowledgeSource.owner_id == caller_id, KnowledgeSource.enabled.is_(True),
                KnowledgeSource.status == "indexed",
            ).all()
            knowledge = {row.id: row for row in source_rows}
            for source in sources:
                if source.get("source_type") != "knowledge_chunk":
                    continue
                chunk = chunks.get(int(source["source_id"]))
                knowledge_source = knowledge.get(int(source["knowledge_source_id"]))
                if (chunk is None or knowledge_source is None
                        or int(knowledge_source.index_generation or 0)
                        != int(source.get("index_generation") or 0)):
                    return "引用的知识资料已撤权、重建或删除"
                try:
                    payload = json.loads(chunk.value or "{}")
                    source_id = int(payload.get("source_id") or 0)
                    text = payload.get("text")
                except (TypeError, ValueError, AttributeError):
                    return "引用的知识资料索引已变化"
                if source_id != knowledge_source.id or not isinstance(text, str) or not text.strip():
                    return "引用的知识资料索引已变化"
                if mismatch(source, {"source": knowledge_source.name,
                                     "text": text.strip()[:3000]}):
                    return "引用的知识资料已更新，请重新发起运行"

        if "mounted_knowledge_chunk" in source_types:
            from sqlalchemy import or_
            from models.agent import Agent
            from models.knowledge_mount import AgentKnowledgeSourceMount
            target_agent = db.get(Agent, agent_id)
            if target_agent is None or str(target_agent.owner_id) != str(agent_owner_id):
                return "知识挂载目标 Agent 已变化或不可用"
            rows = [source for source in sources
                    if source.get("source_type") == "mounted_knowledge_chunk"]
            chunk_ids = {int(source["source_id"]) for source in rows}
            source_ids = {int(source["knowledge_source_id"]) for source in rows}
            knowledge_by_id = {row.id: row for row in db.query(KnowledgeSource).filter(
                KnowledgeSource.id.in_(source_ids), KnowledgeSource.enabled.is_(True),
                KnowledgeSource.status == "indexed",
                ((KnowledgeSource.owner_id == caller_id)
                 | (KnowledgeSource.visibility == "public")),
            ).all()}
            source_agent_ids = {int(row.agent_id) for row in knowledge_by_id.values()}
            source_agent_domains = dict(db.query(Agent.id, Agent.domain_id).filter(
                Agent.id.in_(source_agent_ids),
            ).all())
            domain_ids = {domain_id for domain_id in source_agent_domains.values()
                          if domain_id is not None}
            chunk_domain_filter = AgentMemory.domain_id.is_(None)
            if domain_ids:
                chunk_domain_filter = or_(chunk_domain_filter, AgentMemory.domain_id.in_(domain_ids))
            now = utcnow()
            chunks_by_id = {row.id: row for row in db.query(AgentMemory).filter(
                AgentMemory.id.in_(chunk_ids), AgentMemory.memory_type == "document",
                AgentMemory.agent_id.in_(source_agent_ids),
                (AgentMemory.expires_at.is_(None) | (AgentMemory.expires_at > now)),
                chunk_domain_filter,
            ).all()}
            mounts = {int(row.knowledge_source_id) for row in db.query(
                AgentKnowledgeSourceMount.knowledge_source_id,
            ).filter(
                AgentKnowledgeSourceMount.agent_id == agent_id,
                AgentKnowledgeSourceMount.knowledge_source_id.in_(source_ids),
            ).all()}
            for source in rows:
                chunk = chunks_by_id.get(int(source["source_id"]))
                knowledge_source = knowledge_by_id.get(int(source["knowledge_source_id"]))
                if (chunk is None or knowledge_source is None
                        or knowledge_source.id not in mounts
                        or int(knowledge_source.index_generation or 0)
                        != int(source.get("index_generation") or 0)
                        or (source.get("source_agent_id") is not None
                            and int(knowledge_source.agent_id) != int(source["source_agent_id"]))
                        or int(chunk.agent_id) != int(knowledge_source.agent_id)
                        or str(chunk.owner_id) != str(knowledge_source.owner_id)):
                    return "挂载的知识资料已撤权、卸载、重建或删除"
                source_domain_id = source_agent_domains.get(int(knowledge_source.agent_id))
                if chunk.domain_id is not None and chunk.domain_id != source_domain_id:
                    return "挂载的知识资料域已变化，请重新发起运行"
                try:
                    payload = json.loads(chunk.value or "{}")
                    chunk_source_id = int(payload.get("source_id") or 0)
                    text = payload.get("text")
                except (TypeError, ValueError, AttributeError):
                    return "挂载的知识资料索引已变化"
                if chunk_source_id != knowledge_source.id or not isinstance(text, str) or not text.strip():
                    return "挂载的知识资料索引已变化"
                if mismatch(source, {"source": knowledge_source.name,
                                     "text": text.strip()[:3000]}):
                    return "挂载的知识资料已更新，请重新发起运行"

        if "memory_space" in source_types or any(
                source_type.startswith("memory_space_") or source_type in (
                    "project_metadata", "project_tasks", "project_task",
                    "project_task_comment") for source_type in source_types):
            from models.collab import WorkItem, WorkItemComment
            entry_ids = {int(source["source_id"]) for source in sources
                         if source.get("source_type") == "memory_space_entry"}
            entries = {row.id: row for row in db.query(MemorySpaceEntry).filter(
                MemorySpaceEntry.id.in_(entry_ids),
            ).all()} if entry_ids else {}
            chunk_ids = {int(source["source_id"]) for source in sources
                         if source.get("source_type") == "memory_space_document_chunk"}
            document_chunks = {}
            if chunk_ids:
                rows = db.query(MemorySpaceDocument, MemorySpaceDocumentChunk).join(
                    MemorySpaceDocumentChunk,
                    MemorySpaceDocumentChunk.document_id == MemorySpaceDocument.id,
                ).filter(
                    MemorySpaceDocumentChunk.id.in_(chunk_ids),
                    MemorySpaceDocument.status == "indexed",
                ).all()
                document_chunks = {chunk.id: (document, chunk) for document, chunk in rows}

            task_ids = {int(source["source_id"]) for source in sources
                        if source.get("source_type") == "project_task"}
            task_ids.update(int(source["task_id"]) for source in sources
                            if source.get("source_type") == "project_task_comment"
                            and source.get("task_id") is not None)
            tasks = {task.id: task for task in db.query(WorkItem).filter(
                WorkItem.id.in_(task_ids), WorkItem.archived_at.is_(None),
            ).all()} if task_ids else {}
            comment_ids = {int(source["source_id"]) for source in sources
                           if source.get("source_type") == "project_task_comment"}
            comments = {comment.id: comment for comment in db.query(WorkItemComment).filter(
                WorkItemComment.id.in_(comment_ids), WorkItemComment.deleted_at.is_(None),
            ).all()} if comment_ids else {}

            def task_is_readable(task, project: Project) -> bool:
                return bool(
                    project_is_usable(project)
                    or task.creator_id == caller_id
                    or (task.assignee_kind == "member" and task.assignee_id == caller_id)
                )

            for source in sources:
                source_type = source.get("source_type")
                if source_type not in ("memory_space", "project_metadata", "project_tasks",
                                       "project_task", "project_task_comment",
                                       "memory_space_entry", "memory_space_document_chunk"):
                    continue
                pair = space_is_current(int(source["memory_space_id"]))
                if pair is None:
                    return "引用的项目记忆空间已撤权或卸载"
                space, project = pair
                if source_type == "memory_space":
                    rendered = {"space": space.name}
                elif source_type == "project_metadata":
                    if not project_is_readable(project):
                        return "项目权限已撤销，不能继续使用项目摘要"
                    rendered = {"project": project.name,
                                "summary": (project.parsed_summary or "")[:1000],
                                "requirement": (project.requirement_raw or "")[:3500]}
                elif source_type == "project_tasks":
                    from services.agent_execution_context import _project_task_context, _query_terms
                    tasks = _project_task_context(
                        db, project, caller_id, permission_actor, _query_terms(query),
                    )
                    rendered = {"tasks": tasks}
                elif source_type == "project_task":
                    task = tasks.get(int(source["source_id"]))
                    if (task is None or task.project_id != project.id
                            or int(source.get("project_id") or 0) != project.id
                            or not task_is_readable(task, project)):
                        return "引用的项目任务已撤权、归档或删除"
                    rendered = {"task": task.title[:300], "status": source.get('observed_status', task.status),
                                "description": (task.description or "")[:800]}
                elif source_type == "project_task_comment":
                    task = tasks.get(int(source.get("task_id") or 0))
                    comment = comments.get(int(source["source_id"]))
                    if (task is None or comment is None or comment.work_item_id != task.id
                            or task.project_id != project.id
                            or int(source.get("project_id") or 0) != project.id
                            or not task_is_readable(task, project)):
                        return "引用的项目任务评论已撤权、撤回或删除"
                    rendered = {"body": comment.body[:600]}
                elif source_type == "memory_space_entry":
                    entry = entries.get(int(source["source_id"]))
                    if entry is None or entry.memory_space_id != space.id:
                        return "引用的项目记忆条目已撤权或删除"
                    rendered = {"title": entry.title[:160], "content": entry.content[:3000]}
                else:
                    pair = document_chunks.get(int(source["source_id"]))
                    if (pair is None or pair[0].memory_space_id != space.id
                            or pair[0].id != int(source.get("document_id") or 0)):
                        return "引用的项目记忆文档已撤权、重建或删除"
                    document, chunk = pair
                    from services.project_knowledge_pipeline import PREFIX
                    if document.file_path.startswith(PREFIX) and '/file/' in document.file_path:
                        from services.project_file_knowledge import file_snapshot_readable
                        if not file_snapshot_readable(db, document, project, caller_id):
                            return "引用的项目源文件已删除、越界或撤权"
                    rendered = {"name": document.name[:160],
                                "filename": document.filename[:255],
                                "content": chunk.content[:2000]}
                if mismatch(source, rendered):
                    return "引用的项目记忆内容已更新，请重新发起运行"
    except Exception as exc:
        raise RuntimeError("无法重新确认记忆来源") from exc
    return ""


def assert_execution_memory_current(*, agent_id: int, agent_owner_id: str,
                                    caller_id: str, rsi_sources: list[dict],
                                    memory_sources: list[dict] | None = None,
                                    query: str = "", actor: dict | None = None,
                                    db_bind=None, check_identity: bool = True,
                                    pin_content: bool = False) -> None:
    """Stop at the next interruptible point if a memory source or run fence changed."""
    from services.execution_control import (ExecutionCancelled, current_cancel_event,
                                            current_scene_node, current_task_run)
    scene_context = current_scene_node()
    task_run_id = current_task_run()
    cancel_event = current_cancel_event()
    memory_sources = list(memory_sources or [])
    check_identity = bool(check_identity or rsi_sources or memory_sources)
    current_actor = actor if actor and str(actor.get("id") or "") == str(caller_id) else {
        "id": caller_id, "role": "member", "active": True,
    }
    if check_identity:
        try:
            current_actor = _current_actor(caller_id, db_bind)
        except Exception as exc:
            if cancel_event is not None:
                cancel_event.set()
            raise ExecutionCancelled("无法确认当前用户状态，已停止本次调用") from exc
        if not current_actor or not current_actor.get("active", True):
            if cancel_event is not None:
                cancel_event.set()
            raise ExecutionCancelled("调用用户已停用或不可用，已停止本次调用")
        # Account snapshots do not include the request's selected workspace. Keep
        # that context from the execution actor and revalidate it below using the
        # same fresh DB bind as the other run authorization checks.
        selected_workspace_id = (actor or {}).get("workspace_id") if str(
            (actor or {}).get("id") or "") == str(caller_id) else None
        if selected_workspace_id is not None:
            current_actor = {**current_actor, "workspace_id": selected_workspace_id}
    if not check_identity and scene_context is None and task_run_id is None:
        return

    if db_bind is None:
        from database import SessionLocal
        db = SessionLocal()
    else:
        from sqlalchemy.orm import sessionmaker
        db = sessionmaker(bind=db_bind, expire_on_commit=False)()
    reason = ""
    source_revoked = False
    try:
        if check_identity:
            if selected_workspace_id is not None:
                from models.workspace import WorkspaceMember
                membership = db.query(WorkspaceMember.id).filter_by(
                    workspace_id=int(selected_workspace_id), user_id=str(caller_id),
                ).first()
                if membership is None:
                    reason = "调用用户已失去工作区成员资格，已停止本次调用"
                    source_revoked = True

        if check_identity and not reason:
            from models.agent import Agent
            from services.chat_agent_access import can_invoke_chat_agent
            current_agent = db.get(Agent, agent_id)
            if (current_agent is None or current_agent.owner_id != agent_owner_id
                    or current_agent.status in ("archived", "disabled")
                    or not can_invoke_chat_agent(
                        db, current_agent, current_actor, current_actor.get("workspace_id"))):
                reason = "Agent 已删除、停用或当前用户已无权调用"
                source_revoked = True

        if not reason and scene_context is not None:
            from models.orchestration import SceneRun
            scene_run = db.query(SceneRun).filter(
                SceneRun.id == int(scene_context["scene_run_id"]),
                SceneRun.caller_id == caller_id,
            ).first()
            if (scene_run is None or scene_run.status != "running"
                    or scene_run.cancel_requested_at is not None
                    or (scene_context.get("lease_owner") is not None and (
                        scene_run.lease_owner != scene_context.get("lease_owner")
                        or scene_run.lease_expires_at is None
                        or scene_run.lease_expires_at <= utcnow()))):
                reason = "场景运行已取消或执行租约已失效"

        if not reason and task_run_id is not None:
            from models.collab import WorkItemRun
            task_run = db.query(WorkItemRun).filter(
                WorkItemRun.run_id == str(task_run_id),
            ).first()
            if (task_run is None or task_run.status != "running"
                    or task_run.cancel_requested_at is not None):
                reason = "任务运行已取消或结束"

        if not reason and rsi_sources:
            from models.rsi import AgentRsiMemoryMount, Memory
            from models.resource_acl import ResourceAclGrant
            from services.rsi_service import memory_is_usable_by
            for source in rsi_sources:
                mem_id = int(source["memory_id"])
                memory = db.query(Memory).join(
                    AgentRsiMemoryMount,
                    AgentRsiMemoryMount.memory_id == Memory.id,
                ).filter(
                    AgentRsiMemoryMount.agent_id == agent_id,
                    Memory.id == mem_id,
                ).first()
                if memory is None:
                    has_acl = db.query(ResourceAclGrant.id).filter(
                        ResourceAclGrant.resource_type == "memory",
                        ResourceAclGrant.resource_id == str(mem_id),
                        ResourceAclGrant.subject_type == "agent",
                        ResourceAclGrant.subject_id == str(agent_id),
                        ResourceAclGrant.permission.in_(("mount", "read", "write")),
                    ).first() is not None
                    if has_acl:
                        memory = db.query(Memory).filter(Memory.id == mem_id).first()
                if memory is None or not memory_is_usable_by(
                        memory, caller_id, agent_owner_id=agent_owner_id, db=db):
                    reason = "引用的治理记忆已撤权或不可用"
                    source_revoked = True
                    break
                fragment = json.dumps({
                    "cue": (memory.cue or "")[:240],
                    "lesson": (memory.lesson or "")[:800],
                    "content": (memory.content or "")[:1600],
                }, ensure_ascii=False)
                fingerprint = hashlib.sha256(fragment.encode("utf-8")).hexdigest()
                if fingerprint != source["version_sha256"]:
                    reason = "引用的治理记忆已更新，请重新发起运行"
                    source_revoked = True
                    break

        if not reason and memory_sources:
            reason = _memory_source_change_reason(
                db, agent_id=agent_id, agent_owner_id=agent_owner_id,
                caller_id=caller_id, sources=memory_sources, query=query, actor=current_actor,
                pinned=pin_content and scene_context is None and task_run_id is None,
            )
            source_revoked = bool(reason)

        if reason:
            if source_revoked and scene_context is not None:
                from models.orchestration import SceneRun
                lease_check_at = utcnow()
                scene_update = db.query(SceneRun).filter(
                    SceneRun.id == int(scene_context["scene_run_id"]),
                    SceneRun.caller_id == caller_id,
                    SceneRun.status == "running",
                    SceneRun.cancel_requested_at.is_(None),
                )
                lease_owner = scene_context.get("lease_owner")
                if lease_owner is None:
                    scene_update = scene_update.filter(SceneRun.lease_owner.is_(None))
                else:
                    scene_update = scene_update.filter(
                        SceneRun.lease_owner == lease_owner,
                        SceneRun.lease_expires_at > lease_check_at,
                    )
                scene_update.update(
                    {SceneRun.cancel_requested_at: lease_check_at}, synchronize_session=False,
                )
            if source_revoked and task_run_id is not None:
                from models.collab import WorkItemRun
                task_run = db.query(WorkItemRun).filter(
                    WorkItemRun.run_id == str(task_run_id),
                    WorkItemRun.status == "running",
                ).with_for_update().first()
                if task_run is not None:
                    task_run.cancel_requested_at = task_run.cancel_requested_at or utcnow()
                    task_run.cancel_reason = task_run.cancel_reason or "context_revoked"
            db.commit()
            if cancel_event is not None:
                cancel_event.set()
            raise ExecutionCancelled(reason)
    except ExecutionCancelled:
        raise
    except Exception as exc:
        if cancel_event is not None:
            cancel_event.set()
        raise ExecutionCancelled("无法重新确认运行授权，已停止本次调用") from exc
    finally:
        db.close()
