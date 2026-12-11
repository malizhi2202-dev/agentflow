"""协作层 ORM 模型（P1-4）— 任务 / 运行连接 / 订阅 / 收件箱。

设计口径（PRODUCT-DESIGN v20 §1.6.2 P1-4 · §6.0 ⑫）：
- **任务 = 上下文容器**：七个独立 `status` 与 `triage_state` 是正交两维；
  离开 backlog 的状态要同时满足已受理、已指派给 Agent/小队才会自动派发。
- **负责人三轨**：`assignee_kind ∈ {member, agent, team}` + `assignee_id`；`squad` 仅历史兼容读取。
- **任务 ↔ 运行**：`work_item_runs` 连接表，一次运行一条；失败/成功都可回放。
- **收件箱通知 = 事件指针**：逐条保留触发者与状态；任务正文仍在任务上，页面按任务显示最新事件。
"""
from time_utils import utcnow

import datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base

TASK_STATUSES: tuple[str, ...] = (
    "backlog", "todo", "in_progress", "in_review", "blocked", "done", "cancelled",
)

# 「交还给人」的状态：任务进入这些状态后，其历史运行失败通知自愈归档（blocked 显式例外）
HANDED_BACK_TO_HUMAN: frozenset[str] = frozenset({"in_review", "done", "cancelled"})

ASSIGNEE_KINDS: frozenset[str] = frozenset({"member", "agent", "team", "squad"})
TRIAGE_STATES: frozenset[str] = frozenset({"needs_triage", "triaged"})


class WorkItem(Base):
    __tablename__ = "work_items"
    __table_args__ = (
        UniqueConstraint("workspace_id", "number", name="ux_work_items_workspace_number"),
        Index("ix_work_items_status_position", "status", "position"),
        Index("ix_work_items_priority_level", "priority_level"),
        Index("ix_work_items_updated_at_id", "updated_at", "id"),
        Index("ix_work_items_project_updated_at_id", "project_id", "updated_at", "id"),
        Index("ux_work_items_id_workspace_id", "id", "workspace_id", unique=True),
        ForeignKeyConstraint(
            ["project_id", "workspace_id"], ["projects.id", "projects.workspace_id"],
            name="fk_work_items_project_workspace", ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False, default=1, server_default="1", index=True,
    )
    number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    identifier_prefix: Mapped[str] = mapped_column(String(10), default="TASK", server_default="TASK", nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    # 任务归属（波 4 建 Team 后回填；现在可空 = 未归属）
    team_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    automation_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True, index=True)
    creator_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="backlog", index=True)
    triage_state: Mapped[str] = mapped_column(String(16), default="needs_triage", index=True)
    assignee_kind: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    assignee_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=50)
    priority_level: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    start_date: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    position: Mapped[float | None] = mapped_column(Float(precision=53), nullable=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    stage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 指派给小队 = 给 leader 入队一条 leader 任务（同 (任务, Agent) 活跃去重）
    squad_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    is_leader_task: Mapped[int] = mapped_column(Integer, default=0, index=True)
    # done 证据（[{label, ref}]）；缺失不阻断（R0-2：硬门不拦，留建议层），但会记 warned
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    evidence_warned: Mapped[int] = mapped_column(Integer, default=0)
    # R8-2 归因双列：originator 只鉴权 / accountable 只审计与成本（不许一列兼两职）
    originator_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    accountable_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    archived_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, index=True
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    # Task writes use SQLAlchemy's optimistic version check. This gives every
    # ORM writer a compare-and-swap predicate even when the caller is a worker
    # rather than an HTTP route carrying expected_revision.
    __mapper_args__ = {"version_id_col": revision}


    def to_dict(self) -> dict:
        import json

        return {
            "id": self.id,
            "number": self.number if self.number is not None else self.id,
            "identifier": f"{(self.identifier_prefix or 'TASK').upper()}-{self.number if self.number is not None else self.id}",
            "title": self.title,
            "description": self.description,
            "team_id": self.team_id,
            "project_id": self.project_id,
            "automation_run_id": self.automation_run_id,
            "creator_id": self.creator_id,
            "status": self.status,
            "triage_state": self.triage_state,
            "assignee_kind": self.assignee_kind,
            "assignee_id": self.assignee_id,
            "priority": self.priority,
            "priority_level": self.priority_level or "none",
            "revision": int(self.revision or 1),
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "due_date": self.due_date,
            "position": float(self.position) if self.position is not None else None,
            "parent_id": self.parent_id,
            "stage": self.stage,
            "squad_id": self.squad_id,
            "is_leader_task": bool(self.is_leader_task),
            "evidence": json.loads(self.evidence_json or "[]"),
            "evidence_warned": bool(self.evidence_warned),
            "originator_id": self.originator_id or "",
            "accountable_id": self.accountable_id or "",
            "archived_at": self.archived_at.isoformat() if self.archived_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class WorkItemReaction(Base):
    """Emoji reaction on a task itself; distinct from comment reactions."""

    __tablename__ = "work_item_reactions"
    __table_args__ = (
        UniqueConstraint("work_item_id", "actor_type", "actor_id", "emoji",
                         name="ux_work_item_reaction_actor_emoji"),
        Index("ix_work_item_reactions_work_item_id", "work_item_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("work_items.id", ondelete="CASCADE"), nullable=False,
    )
    actor_type: Mapped[str] = mapped_column(String(16), default="member", nullable=False)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    emoji: Mapped[str] = mapped_column(String(32, collation="utf8mb4_bin"), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {"id": self.id, "work_item_id": self.work_item_id,
                "actor_type": self.actor_type, "actor_id": self.actor_id,
                "emoji": self.emoji,
                "created_at": self.created_at.isoformat() if self.created_at else None}


class WorkItemRun(Base):
    """任务 ↔ 运行连接（一次 Agent/人运行一条）."""

    __tablename__ = "work_item_runs"
    trace_context_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        UniqueConstraint("run_id", name="ux_work_item_runs_run_id"),
        Index("ix_work_item_runs_started_at", "started_at"),
        Index("ix_work_item_runs_status_finished_at", "status", "finished_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    # Stable idempotency scope shared by explicit retries of this execution.
    # NULL means this run is the root and its own run_id is the scope.
    action_scope_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    agent_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # Snapshot the project when this run first links its task transcript.
    # NULL plus recorded=False is a legacy run; recorded=True distinguishes a
    # current projectless run from a legacy row whose project is unknown.
    project_id_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    project_snapshot_recorded: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False,
    )
    # 入队时角色快照；后续改派/移队不能把普通运行升级为领导者运行。
    leader_team_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_leader_run: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    # queued | running | succeeded | failed | cancelled
    requested_task_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    # Only source identities and fingerprints are retained. Prompt text may
    # contain private project, skill, and memory content and is never stored.
    prompt_sources_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    # Comment ids whose user input is carried by this run. Multiple comments
    # may coalesce while a run is still queued; ids stay durable for prompts,
    # edit/delete reconciliation, and audit display.
    trigger_comment_ids_json: Mapped[str] = mapped_column(String(512), default="[]", nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    # R8-2：运行侧同样双列（谁鉴权 / 谁记账分开）
    originator_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    accountable_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    started_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    cancel_requested_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    heartbeat_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    executor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Frozen at remote claim: one executor may advertise several CLI/profile runtimes.
    runtime_registry_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # Final daemon-reported usage. NULL input means no usage report, not a free run.
    usage_input_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    usage_output_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    usage_cache_read_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    usage_cache_write_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    usage_cost_usd_ticks: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    usage_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    usage_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    usage_model_source: Mapped[str | None] = mapped_column(String(16), nullable=True)
    lease_generation: Mapped[int] = mapped_column(Integer, default=0)
    executor_token_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    def to_dict(self) -> dict:
        import json

        return {
            "id": self.id,
            "work_item_id": self.work_item_id,
            "run_id": self.run_id,
            "agent_id": self.agent_id,
            "conversation_id": self.conversation_id,
            "leader_team_id": self.leader_team_id,
            "is_leader_run": bool(self.is_leader_run),
            "status": self.status,
            "summary": self.summary,
            "trigger_comment_ids": json.loads(self.trigger_comment_ids_json or "[]"),
            "evidence": json.loads(self.evidence_json or "[]"),
            "originator_id": self.originator_id or "",
            "accountable_id": self.accountable_id or "",
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "cancel_requested_at": self.cancel_requested_at.isoformat() if self.cancel_requested_at else None,
            "pause_reason": self.cancel_reason if self.cancel_reason=='budget_checkpoint' else None,
            "heartbeat_at": self.heartbeat_at.isoformat() if self.heartbeat_at else None,
            "executor_id": self.executor_id,
            "runtime_registry_id": self.runtime_registry_id,
            "usage_input_tokens": int(self.usage_input_tokens) if self.usage_input_tokens is not None else None,
            "usage_output_tokens": int(self.usage_output_tokens) if self.usage_output_tokens is not None else None,
            "usage_cache_read_tokens": int(self.usage_cache_read_tokens) if self.usage_cache_read_tokens is not None else None,
            "usage_cache_write_tokens": int(self.usage_cache_write_tokens) if self.usage_cache_write_tokens is not None else None,
            "usage_cost_usd_ticks": int(self.usage_cost_usd_ticks) if self.usage_cost_usd_ticks is not None else None,
            "usage_provider": self.usage_provider,
            "usage_model": self.usage_model,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class WorkItemRunLease(Base):
    """Per-task/Agent execution lock; remote leases add expiry and fencing data."""

    __tablename__ = "work_item_run_leases"
    __table_args__ = (
        UniqueConstraint("work_item_id", "agent_id", name="ux_work_item_run_lease_task_agent"),
        UniqueConstraint("run_id", name="ux_work_item_run_lease_run_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    agent_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False)
    worker_id: Mapped[str] = mapped_column(String(64), nullable=False)
    executor_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    lease_expires_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    run_token_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    acquired_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class WorkItemStatusEvent(Base):
    """任务状态变更的追加式记录，避免收件箱合并后丢失历史。"""

    __tablename__ = "work_item_status_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    from_status: Mapped[str] = mapped_column(String(24), nullable=False)
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self) -> dict:
        return {"id": self.id, "work_item_id": self.work_item_id, "actor_id": self.actor_id,
                "from_status": self.from_status, "to_status": self.to_status,
                "created_at": self.created_at.isoformat() if self.created_at else None}


class WorkItemComment(Base):
    """任务讨论正文；作者类型分开记录，Agent 不伪装成人。"""

    __tablename__ = "work_item_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    author_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    author_id: Mapped[str] = mapped_column(String(64), nullable=False)
    originator_id: Mapped[str] = mapped_column(String(64), default="")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    source_run_id: Mapped[str | None] = mapped_column(String(80), nullable=True, unique=True)
    quick_action_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    agent_mentions_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    deleted_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    def to_dict(self) -> dict:
        import json

        try:
            agent_mentions = json.loads(self.agent_mentions_json) if self.agent_mentions_json else None
        except (TypeError, ValueError):
            agent_mentions = None

        return {
            "id": self.id, "work_item_id": self.work_item_id,
            "author_kind": self.author_kind, "author_id": self.author_id,
            "originator_id": self.originator_id, "body": self.body,
            "parent_id": self.parent_id,
            "source_run_id": self.source_run_id,
            "quick_action_id": self.quick_action_id,
            "revision": self.revision or 1,
            "agent_mentions": agent_mentions,
            "resolved": self.resolved_at is not None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "resolved_by": self.resolved_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "deleted_at": self.deleted_at.isoformat() if self.deleted_at else None,
        }


class WorkItemPin(Base):
    """用户级任务置顶（按工作区 × 用户独立维护）."""

    __tablename__ = "work_item_pins"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", "work_item_id", name="ux_work_item_pins_user_item"),
        Index("ix_work_item_pins_user_created", "workspace_id", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    work_item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("work_items.id", ondelete="CASCADE"), nullable=False,
    )
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workspace_id": self.workspace_id,
            "user_id": self.user_id,
            "work_item_id": self.work_item_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class WorkItemPullRequest(Base):
    """任务关联的代码合并请求（PR / MR）记录."""

    __tablename__ = "work_item_pull_requests"
    __table_args__ = (
        Index("ix_work_item_prs_work_item_id", "work_item_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(Integer, nullable=False, default=1, index=True)
    work_item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("work_items.id", ondelete="CASCADE"), nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="github")
    repo: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(512), nullable=False)
    branch: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    author: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workspace_id": self.workspace_id,
            "work_item_id": self.work_item_id,
            "provider": self.provider,
            "repo": self.repo,
            "pr_number": self.pr_number,
            "title": self.title,
            "url": self.url,
            "branch": self.branch,
            "state": self.state,
            "author": self.author,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class WorkItemCommentReaction(Base):
    """A member's emoji response to a live task comment."""

    __tablename__ = "work_item_comment_reactions"
    __table_args__ = (
        UniqueConstraint("comment_id", "actor_id", "emoji",
                         name="ux_work_item_comment_reaction_actor_emoji"),
        Index("ix_work_item_comment_reactions_comment_id", "comment_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("work_item_comments.id", ondelete="CASCADE"), nullable=False,
    )
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    emoji: Mapped[str] = mapped_column(String(32, collation="utf8mb4_bin"), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {"id": self.id, "comment_id": self.comment_id, "actor_id": self.actor_id,
                "emoji": self.emoji,
                "created_at": self.created_at.isoformat() if self.created_at else None}


class WorkItemActionReceipt(Base):
    """Agent 运行内动作的幂等账本。"""

    __tablename__ = "work_item_action_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action_key: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    work_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    agent_id: Mapped[int] = mapped_column(Integer, nullable=False)
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    result_ref: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class WorkItemSubscription(Base):
    """订阅只增不减；退订只挡普通动静，@ 永远穿透。"""

    __tablename__ = "work_item_subscriptions"
    __table_args__ = (UniqueConstraint("work_item_id", "user_id", name="ux_work_item_sub"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_item_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # creator | assignee | commenter | mentioned | automation
    # （v25 注：主档词表为 mentioned_in_description / automation_preset——名差保留在案，
    # 服务侧词表两值同义放行，不做数据 rename；R25-11 结案注记）
    source: Mapped[str] = mapped_column(String(16), default="creator")
    unsubscribed: Mapped[int] = mapped_column(Integer, default=0)
    # R25-11（v25 · 迁移 036）：主档 subscriptions 的泛化维度（html:1313）。
    # 现状仅任务一种被订阅对象，默认值即现状语义；旧 UNIQUE(work_item_id,user_id)
    # 仍生效——「按来源多行」需表重建，**如实挂残项**（本批不 contract，expand-only）。
    subject_type: Mapped[str] = mapped_column(String(16), default="task")     # task | project | automation
    subscriber_type: Mapped[str] = mapped_column(String(16), default="member")  # member | agent
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )


# ── 提及收据（R25-11 · 主档 html:1313「谁被叫醒」收据面）──────
MENTIONED_TYPES: frozenset[str] = frozenset({"member", "agent", "squad"})
MENTION_ROUTE_KINDS: frozenset[str] = frozenset(
    {"explicit", "fallback_top", "fallback_thread", "note_skipped", "all_skipped"}
)


class MentionTarget(Base):
    """触发预览与「谁被叫醒」的收据面：**计划 vs 收据分账**（§6.0 ⑪）。

    引文里的 @ 与 /note、@all 全部落 *_skipped 并写拒因；「仅跳过这一次」的反选
    也记在此表而非权限表。

    `comment_id` 为**普通列**（非外键）：代码现状**无评论表**（评论全文留在调用方，
    见 collab_service.add_comment 注）——评论表未在主档 §3.3 清单内，属设计缺口，
    如实挂残项（RULINGS R26），不凭空造引用目标。
    """

    __tablename__ = "mention_targets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comment_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    mentioned_type: Mapped[str] = mapped_column(String(16), default="member", index=True)
    mentioned_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    route_kind: Mapped[str] = mapped_column(String(32), default="explicit")
    will_wake: Mapped[int] = mapped_column(Integer, default=0)
    skip_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "comment_id": self.comment_id,
            "mentioned_type": self.mentioned_type,
            "mentioned_id": self.mentioned_id,
            "route_kind": self.route_kind,
            "will_wake": bool(self.will_wake),
            "skip_reason": self.skip_reason,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class InboxItem(Base):
    """One notification event for a recipient; UI groups events by task."""

    __tablename__ = "inbox_items"
    __table_args__ = (
        Index("ix_inbox_user_archived_group_created",
              "user_id", "archived_at", "work_item_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    work_item_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    automation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # assigned | unassigned | mentioned | comment | status | priority | date |
    # reactions | task_failed | quick_create | automation
    event_type: Mapped[str] = mapped_column(String(24), default="status", index=True)
    # Snapshot of the actor that last updated this merged notification. Legacy
    # rows stay NULL and are surfaced as "unknown" rather than guessed.
    actor_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # mentioned | subscribed | responsible —— 进箱必须命中其一
    relation: Mapped[str] = mapped_column(String(16), default="responsible", index=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    action_required: Mapped[int] = mapped_column(Integer, default=0, index=True)
    # 合并键=任务会把多条动静折成一行；失败这件事必须单独记，
    # 否则后续普通状态变化覆盖 event_type 后，规则③就再也归档不到它了。
    has_failure: Mapped[int] = mapped_column(Integer, default=0, index=True)
    merged_count: Mapped[int] = mapped_column(Integer, default=1)
    read_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    archived_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, index=True
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "work_item_id": self.work_item_id,
            "automation_id": self.automation_id,
            "event_type": self.event_type,
            "actor_type": self.actor_type,
            "actor_id": self.actor_id,
            "relation": self.relation,
            "title": self.title,
            "body": self.body,
            "action_required": bool(self.action_required),
            "has_failure": bool(self.has_failure),
            "merged_count": self.merged_count,
            "read": self.read_at is not None,
            "archived": self.archived_at is not None,
            "read_at": self.read_at.isoformat() if self.read_at else None,
            "archived_at": self.archived_at.isoformat() if self.archived_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
