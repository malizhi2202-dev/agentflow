"""版本化 MySQL schema 迁移账本（P0-8）。

为什么要有它：`init_db()` 里原本是 5 段内联 `try/except + PRAGMA table_info` 的临时迁移，
**无版本账本、无回滚、失败静默**（`except Exception: print(跳过)`），且没有可靠的 MySQL 迁移路径。
产品档 P0-8 要求「可参照 Multica 的 schema_migrations + fix-forward 纪律」。

设计（保持 ponytail：不加框架、不加依赖）：
- 账本表 `schema_migrations(version PK, description, applied_at)`，一行一版。
- 每个迁移是**幂等函数** `fn(conn, dialect)`：先查后改，重复执行无副作用。
  因此新库（`create_all` 已建全列）与老库（缺列缺表）走同一条路径，不需要分支。
- 只做 **expand**（加列 / 建表 / 建索引），不做 contract；本仓数据模型只增不减。
- **失败即抛**：迁移异常向上传播并回滚，绝不静默跳过（旧实现的最大病）。
- 迁移只支持 MySQL；测试使用隔离的临时 MySQL schema。

用法（`database.init_db()` 内）：
    applied = apply_migrations(conn, "mysql")   # 返回本次实际应用的版本号列表
"""
from __future__ import annotations
from time_utils import utcnow

import json
import os
import re
from typing import Callable, Iterable

LEDGER = "schema_migrations"

Migration = tuple[str, str, Callable[[object, str], None]]


def _db_datetime(value, dialect: str):
    """MySQL DBAPI accepts native datetimes."""
    _require_mysql(dialect)
    return value


# ── 方言适配与幂等基元 ──────────────────────────────────────

def _require_mysql(dialect: str) -> None:
    if dialect != "mysql":
        raise RuntimeError(f"数据库迁移仅支持 MySQL，收到 dialect={dialect!r}")


def _pk_clause(dialect: str) -> str:
    _require_mysql(dialect)
    return "INT AUTO_INCREMENT PRIMARY KEY"


def _table_exists(conn, dialect: str, table: str) -> bool:
    _require_mysql(dialect)
    cur = conn.cursor()
    cur.execute("SELECT table_name FROM information_schema.tables "
                "WHERE table_schema=DATABASE() AND table_name=%s", (table,))
    return cur.fetchone() is not None


def _columns(conn, dialect: str, table: str) -> list[str]:
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, table):
        return []
    cur = conn.cursor()
    cur.execute("SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=DATABASE() AND table_name=%s", (table,))
    return [row[0] for row in cur.fetchall()]


def _index_exists(conn, dialect: str, index: str, table: str) -> bool:
    _require_mysql(dialect)
    cur = conn.cursor()
    cur.execute("SELECT index_name FROM information_schema.statistics "
                "WHERE table_schema=DATABASE() AND table_name=%s AND index_name=%s", (table, index))
    return cur.fetchone() is not None


def add_column_if_missing(conn, dialect: str, table: str, column: str, ddl_type: str) -> bool:
    """加列（幂等）。表不存在时跳过（由 create_all / 建表迁移负责）。"""
    if column in _columns(conn, dialect, table):
        return False
    if not _table_exists(conn, dialect, table):
        return False
    conn.cursor().execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}")
    return True


def create_table_if_missing(conn, dialect: str, table: str, body: str) -> bool:
    if _table_exists(conn, dialect, table):
        return False
    conn.cursor().execute(f"CREATE TABLE {table} ({body})")
    return True


def create_index_if_missing(conn, dialect: str, index: str, table: str, columns: str,
                            unique: bool = False) -> bool:
    if not _table_exists(conn, dialect, table):
        return False  # 表不在（裸库/尚未建表）→ 跳过，与 add_column_if_missing 一致
    existing = set(_columns(conn, dialect, table))
    if any(c.strip() not in existing for c in columns.split(",")):
        return False  # 列不齐（半截 schema）→ 留给后续迁移，不在此处炸
    if _index_exists(conn, dialect, index, table):
        return False
    kind = "UNIQUE INDEX" if unique else "INDEX"
    conn.cursor().execute(f"CREATE {kind} {index} ON {table}({columns})")
    return True


def m140_project_workspace_scope(conn, dialect: str) -> None:
    """Bind projects to one workspace and enforce same-workspace references."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "projects"):
        return
    columns = set(_columns(conn, dialect, "projects"))
    if "workspace_id" not in columns:
        add_column_if_missing(conn, dialect, "projects", "workspace_id", "INTEGER NULL")

    cursor = conn.cursor()
    cursor.execute("SELECT id, owner_id, workspace_id FROM projects ORDER BY id")
    projects = cursor.fetchall()
    for project_id, owner_id, current_workspace_id in projects:
        references: set[int] = set()
        for table in ("work_items", "conversations"):
            if not _table_exists(conn, dialect, table) or not {"project_id", "workspace_id"}.issubset(
                set(_columns(conn, dialect, table))
            ):
                continue
            cursor.execute(
                f"SELECT DISTINCT workspace_id FROM {table} WHERE project_id=%s AND workspace_id IS NOT NULL",
                (project_id,),
            )
            references.update(int(row[0]) for row in cursor.fetchall())
        if len(references) > 1:
            raise RuntimeError(f"project {project_id} references multiple workspaces {sorted(references)}; map it manually")

        candidate = current_workspace_id
        if candidate is None:
            if references:
                candidate = next(iter(references))
            else:
                cursor.execute("SELECT workspace_id FROM workspace_members WHERE user_id=%s ORDER BY workspace_id",
                               (owner_id,))
                memberships = [int(row[0]) for row in cursor.fetchall()]
                if len(memberships) != 1:
                    raise RuntimeError(
                        f"project {project_id} owner has {len(memberships)} workspace memberships; map it manually"
                    )
                candidate = memberships[0]
        candidate = int(candidate)
        cursor.execute("SELECT 1 FROM workspaces WHERE id=%s", (candidate,))
        if cursor.fetchone() is None:
            raise RuntimeError(f"project {project_id} references missing workspace {candidate}")
        if references and references != {candidate}:
            raise RuntimeError(
                f"project {project_id} workspace {candidate} conflicts with linked workspaces {sorted(references)}"
            )
        cursor.execute("SELECT 1 FROM workspace_members WHERE workspace_id=%s AND user_id=%s LIMIT 1",
                       (candidate, owner_id))
        if cursor.fetchone() is None:
            raise RuntimeError(f"project {project_id} owner is not a member of workspace {candidate}")

        for table, user_column, label in (
            ("project_members", "user_id", "member"),
            ("memory_spaces", "owner_id", "memory"),
        ):
            if not _table_exists(conn, dialect, table):
                continue
            if not {"project_id", user_column}.issubset(set(_columns(conn, dialect, table))):
                continue
            cursor.execute(f"SELECT DISTINCT {user_column} FROM {table} WHERE project_id=%s", (project_id,))
            for (user_id,) in cursor.fetchall():
                cursor.execute("SELECT 1 FROM workspace_members WHERE workspace_id=%s AND user_id=%s LIMIT 1",
                               (candidate, user_id))
                if cursor.fetchone() is None:
                    raise RuntimeError(f"project {project_id} {label} {user_id} is not a member of workspace {candidate}")
        if current_workspace_id is None:
            cursor.execute("UPDATE projects SET workspace_id=%s WHERE id=%s", (candidate, project_id))

    cursor.execute("SELECT COUNT(*) FROM projects WHERE workspace_id IS NULL")
    if int(cursor.fetchone()[0]):
        raise RuntimeError("project workspace migration left projects without a workspace")
    cursor.execute("SELECT is_nullable FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='projects' AND column_name='workspace_id'")
    column = cursor.fetchone()
    if column and str(column[0]).upper() == "YES":
        cursor.execute("ALTER TABLE projects MODIFY COLUMN workspace_id INTEGER NOT NULL")
    create_index_if_missing(conn, dialect, "ix_projects_workspace_id", "projects", "workspace_id")
    create_index_if_missing(conn, dialect, "ux_projects_id_workspace", "projects", "id, workspace_id", unique=True)
    if not _fk_exists(conn, "projects", "fk_projects_workspace"):
        cursor.execute(
            "ALTER TABLE projects ADD CONSTRAINT fk_projects_workspace "
            "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT"
        )

    # Composite foreign keys make project references same-workspace by construction,
    # including worker or maintenance writes that do not pass through HTTP routes.
    for table, constraint in (
        ("work_items", "fk_work_items_project_workspace"),
        ("conversations", "fk_conversations_project_workspace"),
    ):
        if not _table_exists(conn, dialect, table):
            continue
        if not {"project_id", "workspace_id"}.issubset(set(_columns(conn, dialect, table))):
            continue
        cursor.execute(
            f"SELECT p.id, p.workspace_id, r.workspace_id FROM {table} r "
            "JOIN projects p ON p.id=r.project_id "
            "WHERE r.project_id IS NOT NULL AND r.workspace_id <> p.workspace_id LIMIT 1"
        )
        mismatch = cursor.fetchone()
        if mismatch:
            raise RuntimeError(
                f"project {mismatch[0]} workspace {mismatch[1]} conflicts with linked {table} workspace {mismatch[2]}"
            )
        ddl = (
            "FOREIGN KEY (project_id, workspace_id) "
            "REFERENCES projects(id, workspace_id) ON DELETE RESTRICT"
        )
        add_fk_if_missing(conn, table, constraint, ddl)


def m141_workspace_file_cleanup_ledger(conn, dialect: str) -> None:
    """Keep retryable references to private uploads after workspace deletion."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "workspace_file_cleanups",
        "id INT AUTO_INCREMENT PRIMARY KEY, memory_space_id INT NOT NULL, "
        "file_path VARCHAR(1024) NOT NULL, status VARCHAR(16) NOT NULL DEFAULT 'pending', "
        "attempts INT NOT NULL DEFAULT 0, last_error VARCHAR(512) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
        "INDEX ix_workspace_file_cleanups_status_id (status, id), "
        "INDEX ix_workspace_file_cleanups_memory_space_id (memory_space_id)")


def m142_scene_run_workspace_fence(conn, dialect: str) -> None:
    """Fence scene-run admission against concurrent workspace deletion."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "scene_runs") or not _table_exists(conn, dialect, "workspaces"):
        return
    columns = set(_columns(conn, dialect, "scene_runs"))
    if "workspace_id" not in columns:
        return
    cursor = conn.cursor()
    cursor.execute(
        "SELECT sr.id, sr.workspace_id FROM scene_runs sr "
        "LEFT JOIN workspaces w ON w.id=sr.workspace_id "
        "WHERE w.id IS NULL LIMIT 1"
    )
    orphan = cursor.fetchone()
    if orphan:
        raise RuntimeError(
            f"scene_run {orphan[0]} references missing workspace {orphan[1]}; repair it before migration"
        )
    add_fk_if_missing(
        conn, "scene_runs", "fk_scene_runs_workspace",
        "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT",
    )


def m143_inbox_notification_events(conn, dialect: str) -> None:
    """Allow a recipient to keep multiple notification events for one task."""
    _require_mysql(dialect)
    if _table_exists(conn, dialect, "inbox_items"):
        drop_index_if_exists(conn, dialect, "ux_inbox_user_item", "inbox_items")
        create_index_if_missing(
            conn, dialect, "ix_inbox_user_archived_group_created", "inbox_items",
            "user_id, archived_at, work_item_id, created_at, id",
        )


def _down_m143_inbox_notification_events(conn, dialect: str) -> None:
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "inbox_items"):
        return
    drop_index_if_exists(conn, dialect, "ix_inbox_user_archived_group_created", "inbox_items")
    cursor = conn.cursor()
    cursor.execute(
        "DELETE older FROM inbox_items older JOIN inbox_items newer "
        "ON older.user_id=newer.user_id AND older.work_item_id=newer.work_item_id "
        "AND (newer.created_at > older.created_at OR "
        "(newer.created_at = older.created_at AND newer.id > older.id)) "
        "WHERE older.work_item_id IS NOT NULL"
    )
    create_index_if_missing(conn, dialect, "ux_inbox_user_item", "inbox_items",
                            "user_id, work_item_id", unique=True)


def m144_chat_session_pinning(conn, dialect: str) -> None:
    """Persist creator-scoped chat pin state without changing activity timestamps."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "conversations"):
        return
    add_column_if_missing(conn, dialect, "conversations", "pinned_at", "DATETIME NULL")
    create_index_if_missing(
        conn, dialect, "ix_conversations_owner_workspace_pinned_updated", "conversations",
        "owner_id, workspace_id, pinned_at, updated_at",
    )


def _down_m144_chat_session_pinning(conn, dialect: str) -> None:
    _require_mysql(dialect)
    drop_index_if_exists(conn, dialect, "ix_conversations_owner_workspace_pinned_updated",
                         "conversations")
    drop_column_if_exists(conn, dialect, "conversations", "pinned_at")


def m145_chat_unread_cursor(conn, dialect: str) -> None:
    """Add a persisted read cursor; existing transcripts start as already read."""
    _require_mysql(dialect)
    if _table_exists(conn, dialect, "conversations"):
        add_column_if_missing(conn, dialect, "conversations", "last_read_at", "DATETIME(6) NULL")
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE conversations SET last_read_at=UTC_TIMESTAMP(6) WHERE last_read_at IS NULL"
        )
        cursor.execute(
            "ALTER TABLE conversations MODIFY COLUMN last_read_at "
            "DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6))"
        )
        create_index_if_missing(
            conn, dialect, "ix_conversations_owner_workspace_read", "conversations",
            "owner_id, workspace_id, last_read_at",
        )
    create_index_if_missing(
        conn, dialect, "ix_messages_conversation_role_created", "messages",
        "conversation_id, role, created_at",
    )
    if _table_exists(conn, dialect, "messages") and "created_at" in _columns(conn, dialect, "messages"):
        conn.cursor().execute(
            "ALTER TABLE messages MODIFY COLUMN created_at DATETIME(6) NOT NULL"
        )


def _down_m145_chat_unread_cursor(conn, dialect: str) -> None:
    _require_mysql(dialect)
    drop_index_if_exists(conn, dialect, "ix_messages_conversation_role_created", "messages")
    drop_index_if_exists(conn, dialect, "ix_conversations_owner_workspace_read", "conversations")
    drop_column_if_exists(conn, dialect, "conversations", "last_read_at")


def m146_work_item_comment_reactions(conn, dialect: str) -> None:
    """Persist one emoji reaction per member/comment/emoji."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "work_item_comments"):
        return
    conn.cursor().execute(
        "CREATE TABLE IF NOT EXISTS work_item_comment_reactions ("
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, "
        "comment_id INT NOT NULL, actor_id VARCHAR(64) NOT NULL, "
        "emoji VARCHAR(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_work_item_comment_reaction_actor_emoji (comment_id, actor_id, emoji), "
        "KEY ix_work_item_comment_reactions_comment_id (comment_id), "
        "CONSTRAINT fk_work_item_comment_reactions_comment FOREIGN KEY (comment_id) "
        "REFERENCES work_item_comments (id) ON DELETE CASCADE"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
    )


def _down_m146_work_item_comment_reactions(conn, dialect: str) -> None:
    _require_mysql(dialect)
    drop_table_if_exists(conn, dialect, "work_item_comment_reactions")


def m147_work_item_reactions(conn, dialect: str) -> None:
    """Persist issue-level task reactions separately from comment reactions."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "work_items"):
        return
    conn.cursor().execute(
        "CREATE TABLE IF NOT EXISTS work_item_reactions ("
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, "
        "work_item_id INT NOT NULL, actor_type VARCHAR(16) NOT NULL DEFAULT 'member', "
        "actor_id VARCHAR(64) NOT NULL, "
        "emoji VARCHAR(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_work_item_reaction_actor_emoji "
        "(work_item_id, actor_type, actor_id, emoji), "
        "KEY ix_work_item_reactions_work_item_id (work_item_id), "
        "CONSTRAINT fk_work_item_reactions_work_item FOREIGN KEY (work_item_id) "
        "REFERENCES work_items (id) ON DELETE CASCADE"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
    )


def _down_m147_work_item_reactions(conn, dialect: str) -> None:
    _require_mysql(dialect)
    drop_table_if_exists(conn, dialect, "work_item_reactions")


def m148_agent_tool_enabled(conn, dialect: str) -> None:
    """Allow an Agent skill binding to be paused without deleting the relation."""
    add_column_if_missing(conn, dialect, "agent_tools", "enabled", "BOOLEAN NOT NULL DEFAULT 1")


def _down_m148_agent_tool_enabled(conn, dialect: str) -> None:
    drop_column_if_exists(conn, dialect, "agent_tools", "enabled")


def m149_workspace_mcp(conn, dialect: str) -> None:
    """Create a workspace-owned MCP library with separately scoped Agent grants."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "workspace_mcp_servers",
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, "
        "name VARCHAR(128) NOT NULL, config JSON NOT NULL, created_by VARCHAR(64) NOT NULL, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_workspace_mcp_name (workspace_id, name), "
        "KEY ix_workspace_mcp_servers_workspace (workspace_id), "
        "CONSTRAINT fk_workspace_mcp_servers_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces (id) ON DELETE CASCADE"
    )
    create_table_if_missing(conn, dialect, "agent_workspace_mcp",
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, "
        "agent_id INT NOT NULL, server_id INT NOT NULL, enabled BOOLEAN NOT NULL DEFAULT 1, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_agent_workspace_mcp (workspace_id, agent_id, server_id), "
        "KEY ix_agent_workspace_mcp_workspace (workspace_id), "
        "KEY ix_agent_workspace_mcp_agent (agent_id), "
        "KEY ix_agent_workspace_mcp_server (server_id), "
        "CONSTRAINT fk_agent_workspace_mcp_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces (id) ON DELETE CASCADE, "
        "CONSTRAINT fk_agent_workspace_mcp_agent FOREIGN KEY (agent_id) "
        "REFERENCES agents (id) ON DELETE CASCADE, "
        "CONSTRAINT fk_agent_workspace_mcp_server FOREIGN KEY (server_id) "
        "REFERENCES workspace_mcp_servers (id) ON DELETE CASCADE"
    )


def _down_m149_workspace_mcp(conn, dialect: str) -> None:
    drop_table_if_exists(conn, dialect, "agent_workspace_mcp")
    drop_table_if_exists(conn, dialect, "workspace_mcp_servers")


def m150_agent_upload_cleanup_ledger(conn, dialect: str) -> None:
    """Keep Agent upload deletion intents durable across storage failures."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "agent_upload_cleanups",
        "id INT AUTO_INCREMENT PRIMARY KEY, agent_id INT NOT NULL, "
        "file_path VARCHAR(1024) NOT NULL, status VARCHAR(16) NOT NULL DEFAULT 'pending', "
        "attempts INT NOT NULL DEFAULT 0, last_error VARCHAR(512) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
        "INDEX ix_agent_upload_cleanups_status_id (status, id), "
        "INDEX ix_agent_upload_cleanups_agent_id (agent_id)"
    )


def m151_finetune_source_consent(conn, dialect: str) -> None:
    """Record append-only source consent and fence a running job on revocation."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "finetune_source_consents",
        "id INT AUTO_INCREMENT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
        "domain_id INT NOT NULL, source_type VARCHAR(16) NOT NULL, source_id INT NOT NULL, "
        "allowed BOOLEAN NOT NULL, created_at DATETIME NOT NULL, "
        "KEY ix_finetune_source_consents_owner (owner_id), "
        "KEY ix_finetune_source_consents_domain (domain_id), "
        "KEY ix_finetune_source_consent_lookup "
        "(owner_id, domain_id, source_type, source_id, id), "
        "CONSTRAINT fk_finetune_source_consents_domain FOREIGN KEY (domain_id) "
        "REFERENCES domains (id) ON DELETE CASCADE"
    )
    add_column_if_missing(conn, dialect, "finetune_batches", "cancel_requested_at", "DATETIME NULL")


def m152_finetune_artifact_cleanup_ledger(conn, dialect: str) -> None:
    """Keep revoked training-directory deletion intents durable across storage errors."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "finetune_artifact_cleanups",
        "id INT AUTO_INCREMENT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
        "batch_id INT NOT NULL, directory_path VARCHAR(1024) NOT NULL, "
        "status VARCHAR(16) NOT NULL DEFAULT 'pending', attempts INT NOT NULL DEFAULT 0, "
        "last_error VARCHAR(512) NOT NULL DEFAULT '', created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL, INDEX ix_finetune_artifact_cleanups_status_id (status, id), "
        "INDEX ix_finetune_artifact_cleanups_owner_batch (owner_id, batch_id)"
    )


def m153_finetune_training_labels(conn, dialect: str) -> None:
    """Persist human-confirmed, append-only labels for authorized chat samples."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "finetune_training_labels",
        "id INT AUTO_INCREMENT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
        "domain_id INT NOT NULL, source_message_id INT NOT NULL, "
        "intent_label VARCHAR(48) NOT NULL, created_at DATETIME NOT NULL, "
        "INDEX ix_finetune_training_labels_owner (owner_id), "
        "INDEX ix_finetune_training_labels_domain (domain_id), "
        "INDEX ix_finetune_training_labels_message_latest "
        "(owner_id, domain_id, source_message_id, id)"
    )
    # Old snapshots were raw conversation SFT without a human-confirmed decision label.
    # Fence those batches and queue their local files for deletion before they can be reused.
    required = {"finetune_batches", "finetune_artifact_cleanups"}
    if not all(_table_exists(conn, dialect, table) for table in required):
        return
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, owner_id, source_manifest_json, training_artifact_dir, status "
        "FROM finetune_batches WHERE dataset_jsonl IS NOT NULL OR training_artifact_dir IS NOT NULL"
    )
    rows = cursor.fetchall()
    now = utcnow()
    affected_batch_ids = []
    for batch_id, owner_id, manifest, artifact_dir, status in rows:
        try:
            manifest = json.loads(manifest) if isinstance(manifest, str) else manifest
        except (TypeError, ValueError):
            manifest = None
        if isinstance(manifest, dict) and manifest.get("training_label_ids"):
            continue
        batch_id = int(batch_id)
        affected_batch_ids.append(batch_id)
        if artifact_dir:
            job_dir = os.path.dirname(str(artifact_dir))
            cursor.execute(
                "SELECT id FROM finetune_artifact_cleanups WHERE owner_id=%s AND batch_id=%s "
                "AND directory_path=%s AND status='pending' LIMIT 1",
                (owner_id, batch_id, job_dir),
            )
            if not cursor.fetchone():
                cursor.execute(
                    "INSERT INTO finetune_artifact_cleanups "
                    "(owner_id,batch_id,directory_path,status,attempts,last_error,created_at,updated_at) "
                    "VALUES (%s,%s,%s,'pending',0,'旧数据集缺少人工决策标签，排队清理',%s,%s)",
                    (owner_id, batch_id, job_dir, now, now),
                )
        next_status = "failed" if status in ("queued", "trained", "evaluated") else status
        finished = now if next_status == "failed" else None
        cursor.execute(
            "UPDATE finetune_batches SET dataset_jsonl=NULL, source_manifest_json=NULL, "
            "data_sessions=0, data_memories=0, fingerprint='', training_artifact_dir=NULL, "
            "cancel_requested_at=COALESCE(cancel_requested_at,%s), status=%s, "
            "training_finished_at=COALESCE(%s,training_finished_at), "
            "training_error='旧训练数据缺少人工决策标签，已停用；请重新标注并训练', "
            "evaluation_status=CASE WHEN evaluation_status IN ('queued','running') THEN 'failed' "
            "ELSE evaluation_status END, evaluation_report_json=NULL, evaluation_error=NULL, "
            "acc=NULL, ece=NULL, agree=NULL, gate_verdict='blocked', "
            "gate_reason='旧训练数据缺少人工决策标签；请重新标注并训练' WHERE id=%s",
            (now, next_status, finished, batch_id),
        )
    if affected_batch_ids and _table_exists(conn, dialect, "decision_model_versions"):
        placeholders = ",".join(["%s"] * len(affected_batch_ids))
        if _table_exists(conn, dialect, "decision_models"):
            cursor.execute(
                "UPDATE decision_models m JOIN decision_model_versions v "
                "ON v.decision_model_id=m.id SET m.enabled=0 "
                f"WHERE v.state='production' AND v.source_batch_id IN ({placeholders})",
                tuple(affected_batch_ids),
            )
        cursor.execute(
            "UPDATE decision_model_versions SET state='revoked' "
            f"WHERE kind='finetuned' AND source_batch_id IN ({placeholders})",
            tuple(affected_batch_ids),
        )


def m154_chat_agent_pinning(conn, dialect: str) -> None:
    """Persist conversation-center Agent shortcuts per user."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "chat_agent_pins",
        "id INT AUTO_INCREMENT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
        "agent_id INT NOT NULL, created_at DATETIME NOT NULL, "
        "UNIQUE KEY ux_chat_agent_pins_owner_agent (owner_id, agent_id), "
        "KEY ix_chat_agent_pins_owner_created (owner_id, created_at, agent_id), "
        "CONSTRAINT fk_chat_agent_pins_agent FOREIGN KEY (agent_id) "
        "REFERENCES agents (id) ON DELETE CASCADE"
    )


def m155_chat_turn_agent(conn, dialect: str) -> None:
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "messages", "agent_id", "INTEGER NULL")
    add_column_if_missing(conn, dialect, "chat_runs", "agent_id", "INTEGER NULL")
    create_index_if_missing(conn, dialect, "ix_messages_agent_id", "messages", "agent_id")
    create_index_if_missing(conn, dialect, "ix_chat_runs_agent_id", "chat_runs", "agent_id")
    if _table_exists(conn, dialect, "messages") and "agent_id" in _columns(conn, dialect, "messages"):
        conn.cursor().execute(
            "UPDATE messages m JOIN conversations c ON c.id=m.conversation_id "
            "SET m.agent_id=c.agent_id WHERE m.role='agent' AND m.agent_id IS NULL")
    if _table_exists(conn, dialect, "chat_runs") and "agent_id" in _columns(conn, dialect, "chat_runs"):
        conn.cursor().execute(
            "UPDATE chat_runs r JOIN conversations c ON c.id=r.conversation_id "
            "SET r.agent_id=c.agent_id WHERE r.agent_id IS NULL")


def m156_chat_run_priority(conn, dialect: str) -> None:
    """Persist explicit user ordering for queued chat follow-ups."""
    add_column_if_missing(conn, dialect, "chat_runs", "priority", "INTEGER NOT NULL DEFAULT 0")


def m157_chat_run_clear_history(conn, dialect: str) -> None:
    """Permit terminal cleared runs to retain their audit row without message content."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "chat_runs"):
        return
    cursor = conn.cursor()
    for column in ("user_message_id", "agent_message_id"):
        cursor.execute(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='chat_runs' AND column_name=%s",
            (column,),
        )
        row = cursor.fetchone()
        if row is not None and str(row[0]).upper() == "NO":
            cursor.execute(f"ALTER TABLE chat_runs MODIFY COLUMN {column} INTEGER NULL")


def m158_chat_draft_restores(conn, dialect: str) -> None:
    """Persist stopped web prompts until their owner restores them to the editor."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "chat_draft_restores",
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
        "conversation_id INT NOT NULL, chat_run_id INT NOT NULL, content TEXT NOT NULL, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_chat_draft_restore_run (chat_run_id), "
        "KEY ix_chat_draft_restore_owner (owner_id), "
        "KEY ix_chat_draft_restore_owner_conversation_created "
        "(owner_id, conversation_id, created_at, id), "
        "CONSTRAINT fk_chat_draft_restore_conversation FOREIGN KEY (conversation_id) "
        "REFERENCES conversations (id) ON DELETE CASCADE, "
        "CONSTRAINT fk_chat_draft_restore_run FOREIGN KEY (chat_run_id) "
        "REFERENCES chat_runs (id) ON DELETE CASCADE"
    )


def m159_chat_run_draft_restore_reason(conn, dialect: str) -> None:
    """Distinguish user-requested stop from archive/system cancellation."""
    add_column_if_missing(conn, dialect, "chat_runs", "restore_prompt_on_cancel",
                          "BOOLEAN NOT NULL DEFAULT 0")


def m160_workspace_runtime_profiles(conn, dialect: str) -> None:
    """Workspace-scoped runtime launch metadata; no credentials are stored here."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "workspace_runtime_profiles",
        "id VARCHAR(36) NOT NULL PRIMARY KEY, workspace_id INT NOT NULL, "
        "display_name VARCHAR(128) NOT NULL, protocol_family VARCHAR(32) NOT NULL, "
        "runtime_type VARCHAR(32) NOT NULL, command_name VARCHAR(256) NOT NULL, "
        "fixed_args JSON NOT NULL, description TEXT NOT NULL, visibility VARCHAR(16) NOT NULL DEFAULT 'workspace', "
        "created_by VARCHAR(64) NOT NULL, enabled BOOLEAN NOT NULL DEFAULT 1, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_workspace_runtime_profile_name (workspace_id, display_name), "
        "KEY ix_workspace_runtime_profiles_workspace (workspace_id), "
        "CONSTRAINT fk_workspace_runtime_profiles_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces (id) ON DELETE CASCADE"
    )


def m161_agent_workspace_runtime_profile(conn, dialect: str) -> None:
    """Bind an Agent to its authorized workspace and optional launch profile."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "agents", "workspace_id", "INT NULL")
    add_column_if_missing(conn, dialect, "agents", "runtime_profile_id", "VARCHAR(36) NULL")
    create_index_if_missing(conn, dialect, "ix_agents_workspace_id", "agents", "workspace_id")
    create_index_if_missing(conn, dialect, "ix_agents_runtime_profile_id", "agents", "runtime_profile_id")
    add_fk_if_missing(conn, "agents", "fk_agents_runtime_profile_workspace",
                      "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE SET NULL")
    add_fk_if_missing(conn, "agents", "fk_agents_runtime_profile",
                      "FOREIGN KEY (runtime_profile_id) REFERENCES workspace_runtime_profiles(id) ON DELETE RESTRICT")


def _create_unique_index_if_missing(conn, table: str, index: str, columns: tuple[str, ...]) -> None:
    if _index_exists(conn, "mysql", index, table):
        return
    cols = ", ".join(columns)
    conn.cursor().execute(f"CREATE UNIQUE INDEX {index} ON {table} ({cols})")


def _drop_unique_index_for_columns(conn, table: str, columns: tuple[str, ...]) -> None:
    cur = conn.cursor()
    cur.execute(
        "SELECT index_name, seq_in_index, column_name FROM information_schema.statistics "
        "WHERE table_schema=DATABASE() AND table_name=%s AND non_unique=0 "
        "ORDER BY index_name, seq_in_index", (table,),
    )
    grouped: dict[str, list[str]] = {}
    for index_name, _seq, column_name in cur.fetchall():
        if index_name != "PRIMARY":
            grouped.setdefault(index_name, []).append(column_name)
    for index_name, names in grouped.items():
        if tuple(names) == columns:
            safe_name = str(index_name).replace("`", "``")
            conn.cursor().execute(f"ALTER TABLE {table} DROP INDEX `{safe_name}`")


def m162_runtime_registry_profile_identity(conn, dialect: str) -> None:
    """Keep profile-backed runtime instances distinct from built-in CLI rows."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "runtime_registry", "profile_id", "VARCHAR(36) NULL")
    add_column_if_missing(conn, dialect, "runtime_registry", "profile_key",
                          "VARCHAR(36) NOT NULL DEFAULT ''")
    conn.cursor().execute(
        "UPDATE runtime_registry SET profile_key=COALESCE(profile_id, '') "
        "WHERE profile_key='' AND profile_id IS NOT NULL"
    )
    _drop_unique_index_for_columns(conn, "runtime_registry",
                                   ("machine_id", "cli", "protocol_family"))
    _create_unique_index_if_missing(
        conn, "runtime_registry", "ux_runtime_registry_profile_identity",
        ("machine_id", "cli", "protocol_family", "profile_key"),
    )
    create_index_if_missing(conn, dialect, "ix_runtime_registry_profile_id",
                            "runtime_registry", "profile_id")


def m163_workspace_quick_actions(conn, dialect: str) -> None:
    """Persist workspace quick-action definitions and usage metadata."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "quick_actions",
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, "
        "created_by VARCHAR(64) NOT NULL, name VARCHAR(128) NOT NULL, prompt TEXT NOT NULL, "
        "target_agent_id INT NOT NULL, visibility VARCHAR(16) NOT NULL DEFAULT 'private', "
        "archived BOOLEAN NOT NULL DEFAULT 0, usage_count INT NOT NULL DEFAULT 0, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, "
        "KEY ix_quick_actions_workspace (workspace_id), "
        "KEY ix_quick_actions_creator (created_by), "
        "KEY ix_quick_actions_target_agent (target_agent_id), "
        "CONSTRAINT fk_quick_actions_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces (id) ON DELETE CASCADE, "
        "CONSTRAINT fk_quick_actions_target_agent FOREIGN KEY (target_agent_id) "
        "REFERENCES agents (id) ON DELETE RESTRICT"
    )


def m164_comment_quick_action_attribution(conn, dialect: str) -> None:
    """Keep the originating quick-action ID on task comments after action removal."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "work_item_comments", "quick_action_id", "INT NULL")
    create_index_if_missing(conn, dialect, "ix_work_item_comments_quick_action_id",
                            "work_item_comments", "quick_action_id")


def m165_product_feedback(conn, dialect: str) -> None:
    """Persist authenticated product feedback without exposing cross-user rows."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "feedback",
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
        "workspace_id INT NULL, message TEXT NOT NULL, kind VARCHAR(24) NOT NULL DEFAULT 'general', "
        "metadata JSON NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "KEY ix_feedback_user_created (user_id, created_at), "
        "CONSTRAINT fk_feedback_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces (id) ON DELETE SET NULL"
    )


def m166_chat_decision_model_opt_in(conn, dialect: str) -> None:
    """Persist the conversation default and freeze the opt-in choice per turn."""
    add_column_if_missing(conn, dialect, "conversations", "decision_model_enabled",
                          "TINYINT(1) NOT NULL DEFAULT 0")
    add_column_if_missing(conn, dialect, "chat_runs", "decision_model_enabled",
                          "TINYINT(1) NOT NULL DEFAULT 0")


def m167_decision_probe_latency(conn, dialect: str) -> None:
    """Store a single health-probe duration separately from a measured P95."""
    added = add_column_if_missing(conn, dialect, "decision_models", "probe_latency_ms", "INTEGER NULL")
    if added:
        conn.cursor().execute(
            "UPDATE decision_models SET probe_latency_ms = latency_p95_ms, latency_p95_ms = NULL "
            "WHERE latency_p95_ms IS NOT NULL"
        )


def m168_work_item_run_runtime_identity(conn, dialect: str) -> None:
    """Keep the exact remote runtime chosen at claim for activity and usage attribution."""
    add_column_if_missing(conn, dialect, "work_item_runs", "runtime_registry_id", "INTEGER NULL")
    create_index_if_missing(conn, dialect, "ix_work_item_runs_runtime_registry_id",
                           "work_item_runs", "runtime_registry_id")


def m169_cli_login_grants(conn, dialect: str) -> None:
    """Persist one-use browser-to-CLI grants without storing plaintext codes."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "cli_login_grants",
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
        "code_hash VARCHAR(64) NOT NULL UNIQUE, state_hash VARCHAR(64) NOT NULL, "
        "callback_url VARCHAR(512) NOT NULL, created_at DATETIME NOT NULL, "
        "expires_at DATETIME NOT NULL, redeemed_at DATETIME NULL, "
        "KEY ix_cli_login_grants_user_id (user_id)"
    )


def m170_task_view_preferences(conn, dialect: str) -> None:
    """Persist per-user view-bar visibility and order within a workspace/scope."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "task_view_preferences",
        "workspace_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, "
        "scope_type VARCHAR(16) NOT NULL, scope_id VARCHAR(64) NOT NULL, "
        "prefs_json TEXT NOT NULL, updated_at DATETIME NOT NULL, "
        "PRIMARY KEY (workspace_id, user_id, scope_type, scope_id)"
    )


def m171_remote_runtime_usage(conn, dialect: str) -> None:
    """Keep the final daemon usage on its exact task run for runtime reports."""
    for name, ddl in (
        ("usage_input_tokens", "BIGINT NULL"),
        ("usage_output_tokens", "BIGINT NULL"),
        ("usage_cache_read_tokens", "BIGINT NULL"),
        ("usage_cache_write_tokens", "BIGINT NULL"),
        ("usage_cost_usd_ticks", "BIGINT NULL"),
        ("usage_provider", "VARCHAR(64) NULL"),
        ("usage_model", "VARCHAR(128) NULL"),
    ):
        add_column_if_missing(conn, dialect, "work_item_runs", name, ddl)


def m172_runtime_custom_name(conn, dialect: str) -> None:
    """Persist user overrides separately from daemon-proposed machine names."""
    add_column_if_missing(conn, dialect, "runtime_registry", "custom_name",
                          "VARCHAR(100) NOT NULL DEFAULT ''")


def m173_conversation_swarms(conn, dialect: str) -> None:
    """Persist chat swarm parent/member snapshots for resumable execution."""
    create_table_if_missing(conn, dialect, "conversation_swarms",
        f"id {_pk_clause(dialect)}, conversation_id INTEGER NOT NULL, "
        "source_user_message_id INTEGER NOT NULL, owner_id VARCHAR(64) NOT NULL, "
        "workspace_id INTEGER NOT NULL, coordinator_agent_id INTEGER, status VARCHAR(16) NOT NULL DEFAULT 'queued', "
        "snapshot_json JSON NOT NULL, decision_model_enabled BOOLEAN NOT NULL DEFAULT FALSE, "
        "max_parallel INTEGER NOT NULL DEFAULT 3, max_steps INTEGER NOT NULL DEFAULT 4, "
        "deadline_at DATETIME NULL, budget_cost_usd_micros BIGINT NULL, lease_owner VARCHAR(128) NULL, "
        "lease_expires_at DATETIME NULL, fencing_token INTEGER NOT NULL DEFAULT 0, "
        "cancel_requested_at DATETIME NULL, attempts INTEGER NOT NULL DEFAULT 0, summary_text TEXT NULL, "
        "error TEXT NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "started_at DATETIME NULL, finished_at DATETIME NULL, "
        "FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE, "
        "FOREIGN KEY (source_user_message_id) REFERENCES messages(id) ON DELETE CASCADE, "
        "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT, "
        "FOREIGN KEY (coordinator_agent_id) REFERENCES agents(id) ON DELETE SET NULL")
    create_index_if_missing(conn, dialect, "ux_conversation_swarms_source_message",
                            "conversation_swarms", "source_user_message_id", unique=True)
    for column, name in (("conversation_id", "ix_conversation_swarms_conversation_id"),
                         ("owner_id", "ix_conversation_swarms_owner_id"),
                         ("workspace_id", "ix_conversation_swarms_workspace_id"),
                         ("status", "ix_conversation_swarms_status")):
        create_index_if_missing(conn, dialect, name, "conversation_swarms", column)
    create_table_if_missing(conn, dialect, "conversation_swarm_members",
        f"id {_pk_clause(dialect)}, swarm_id INTEGER NOT NULL, agent_id INTEGER NOT NULL, "
        "ordinal INTEGER NOT NULL, role VARCHAR(32) NOT NULL DEFAULT 'analyst', "
        "status VARCHAR(16) NOT NULL DEFAULT 'pending', chat_run_id INTEGER NULL, "
        "response_message_id INTEGER NULL, requested_runtime VARCHAR(32) NOT NULL DEFAULT '', "
        "actual_runtime VARCHAR(32) NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0, "
        "output_text TEXT NULL, error TEXT NOT NULL, usage_input_tokens BIGINT NULL, "
        "usage_output_tokens BIGINT NULL, cost_usd_micros BIGINT NULL, started_at DATETIME NULL, "
        "finished_at DATETIME NULL, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "FOREIGN KEY (swarm_id) REFERENCES conversation_swarms(id) ON DELETE CASCADE, "
        "FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE RESTRICT, "
        "FOREIGN KEY (chat_run_id) REFERENCES chat_runs(id) ON DELETE SET NULL, "
        "FOREIGN KEY (response_message_id) REFERENCES messages(id) ON DELETE SET NULL")
    create_index_if_missing(conn, dialect, "ux_conversation_swarm_members_agent",
                            "conversation_swarm_members", "swarm_id,agent_id", unique=True)
    create_index_if_missing(conn, dialect, "ux_conversation_swarm_members_ordinal",
                            "conversation_swarm_members", "swarm_id,ordinal", unique=True)
    create_index_if_missing(conn, dialect, "ix_conversation_swarm_members_status",
                            "conversation_swarm_members", "status")


def m174_client_usage_daily(conn, dialect: str) -> None:
    """Store minimal authenticated Web activity, one installation per UTC day."""
    create_table_if_missing(conn, dialect, "client_usage_daily",
        f"id {_pk_clause(dialect)}, user_id VARCHAR(64) NOT NULL, client_type VARCHAR(16) NOT NULL, "
        "install_id VARCHAR(36) NOT NULL, activity_date DATE NOT NULL, "
        "first_active_at DATETIME NOT NULL, last_active_at DATETIME NOT NULL, "
        "UNIQUE KEY uq_client_usage_user_client_install_day "
        "(user_id,client_type,install_id,activity_date), "
        "INDEX ix_client_usage_user_id (user_id), INDEX ix_client_usage_activity_date (activity_date)")


def m175_instance_telemetry_state(conn, dialect: str) -> None:
    """Persist one deployment identity and its retryable daily aggregate snapshot."""
    create_table_if_missing(conn, dialect, "instance_telemetry_state",
        f"singleton {_pk_clause(dialect)}, instance_id CHAR(36) NOT NULL, "
        "last_successful_day DATE NULL, pending_day DATE NULL, pending_body VARBINARY(16384) NULL, "
        "next_attempt_at DATETIME NULL, attempt_count INT NOT NULL DEFAULT 0, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")


def m176_instance_telemetry_run_indexes(conn, dialect: str) -> None:
    """Keep the bounded 24-hour telemetry aggregates index-backed."""
    create_index_if_missing(conn, dialect, "ix_work_item_runs_started_at",
                            "work_item_runs", "started_at")
    create_index_if_missing(conn, dialect, "ix_work_item_runs_status_finished_at",
                            "work_item_runs", "status,finished_at")


def m177_runtime_model_discovery(conn, dialect: str) -> None:
    """Persist runtime-scoped discovery requests and last known good catalogs."""
    create_table_if_missing(conn, dialect, "runtime_model_requests",
        "id VARCHAR(36) PRIMARY KEY, runtime_id INT NOT NULL, status VARCHAR(16) NOT NULL, "
        "models_json TEXT NOT NULL, unavailable_models_json TEXT NOT NULL, "
        "supported BOOLEAN NOT NULL DEFAULT TRUE, error VARCHAR(500) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, run_started_at DATETIME NULL, "
        "INDEX ix_runtime_model_requests_runtime_id (runtime_id), "
        "INDEX ix_runtime_model_requests_status (status), "
        "CONSTRAINT fk_runtime_model_requests_runtime FOREIGN KEY (runtime_id) "
        "REFERENCES runtime_registry(id) ON DELETE CASCADE")
    create_table_if_missing(conn, dialect, "runtime_model_catalogs",
        "runtime_id INT PRIMARY KEY, models_json TEXT NOT NULL, "
        "unavailable_models_json TEXT NOT NULL, supported BOOLEAN NOT NULL DEFAULT TRUE, "
        "stored_at DATETIME NOT NULL, "
        "CONSTRAINT fk_runtime_model_catalogs_runtime FOREIGN KEY (runtime_id) "
        "REFERENCES runtime_registry(id) ON DELETE CASCADE")


def m178_task_attachments(conn, dialect: str) -> None:
    """Persist task upload metadata and retryable file deletion intents."""
    _require_mysql(dialect)
    create_index_if_missing(conn, dialect, "ux_work_items_id_workspace_id",
                            "work_items", "id,workspace_id", unique=True)
    create_table_if_missing(conn, dialect, "task_attachments",
        "id VARCHAR(36) PRIMARY KEY, work_item_id INT NOT NULL, workspace_id INT NOT NULL, "
        "uploader_id VARCHAR(64) NOT NULL, filename VARCHAR(255) NOT NULL, "
        "content_type VARCHAR(255) NOT NULL DEFAULT 'application/octet-stream', size_bytes INT NOT NULL, "
        "file_path VARCHAR(1024) NOT NULL, created_at DATETIME NOT NULL, "
        "INDEX ix_task_attachments_work_item_id (work_item_id), "
        "INDEX ix_task_attachments_workspace_id (workspace_id), "
        "INDEX ix_task_attachments_uploader_id (uploader_id), "
        "INDEX ix_task_attachments_task_created (work_item_id, created_at, id), "
        "CONSTRAINT fk_task_attachments_work_item_workspace FOREIGN KEY (work_item_id, workspace_id) "
        "REFERENCES work_items(id, workspace_id) ON DELETE CASCADE, "
        "CONSTRAINT fk_task_attachments_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces(id) ON DELETE CASCADE")
    create_table_if_missing(conn, dialect, "task_attachment_cleanups",
        "id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, work_item_id INT NOT NULL, "
        "file_path VARCHAR(1024) NOT NULL, status VARCHAR(16) NOT NULL DEFAULT 'pending', "
        "attempts INT NOT NULL DEFAULT 0, last_error VARCHAR(512) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
        "INDEX ix_task_attachment_cleanups_status_id (status, id), "
        "INDEX ix_task_attachment_cleanups_workspace_id (workspace_id), "
        "INDEX ix_task_attachment_cleanups_work_item_id (work_item_id)"
    )


def m179_project_resource_labels_positions(conn, dialect: str) -> None:
    """Add Mutica-compatible resource display labels and stable manual ordering."""
    add_column_if_missing(conn, dialect, "project_resources", "label", "TEXT")
    position_added = add_column_if_missing(
        conn, dialect, "project_resources", "position", "INTEGER NOT NULL DEFAULT 0",
    )
    create_index_if_missing(conn, dialect, "ix_project_resources_project_position",
                            "project_resources", "project_id, position, id")
    if position_added:
        cur = conn.cursor()
        cur.execute("SELECT id, project_id FROM project_resources ORDER BY project_id, id")
        next_position: dict[int, int] = {}
        for resource_id, project_id in cur.fetchall():
            position = next_position.get(project_id, 0)
            cur.execute("UPDATE project_resources SET position = %s WHERE id = %s",
                        (position, resource_id))
            next_position[project_id] = position + 1


def ensure_work_item_source_context_parent_index(conn, dialect: str) -> bool:
    """Prepare existing work_items before ORM create_all builds its child FK table."""
    _require_mysql(dialect)
    return create_index_if_missing(conn, dialect, "ux_work_items_id_workspace_id",
                                   "work_items", "id,workspace_id", unique=True)


def m180_work_item_source_contexts(conn, dialect: str) -> None:
    """Persist immutable comment-origin context on the created child task."""
    _require_mysql(dialect)
    ensure_work_item_source_context_parent_index(conn, dialect)
    create_table_if_missing(conn, dialect, "work_item_source_contexts",
        "id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, "
        "source_work_item_id INT NOT NULL, source_comment_id INT NOT NULL, "
        "child_work_item_id INT NOT NULL, requester_id VARCHAR(64) NOT NULL, "
        "digest VARCHAR(64) NOT NULL, snapshot_json LONGTEXT NOT NULL, "
        "state VARCHAR(16) NOT NULL DEFAULT 'attached', created_at DATETIME NOT NULL, "
        "UNIQUE KEY ux_work_item_source_context_child (child_work_item_id), "
        "INDEX ix_work_item_source_context_source (workspace_id, source_work_item_id), "
        "INDEX ix_work_item_source_context_requester (workspace_id, requester_id), "
        "CONSTRAINT fk_work_item_source_context_child_workspace "
        "FOREIGN KEY (child_work_item_id, workspace_id) "
        "REFERENCES work_items(id, workspace_id) ON DELETE CASCADE, "
        "CONSTRAINT fk_work_item_source_context_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces(id) ON DELETE CASCADE")


def m181_work_item_comment_attachments(conn, dialect: str) -> None:
    """Persist unbound and comment-linked uploaded files under a task scope."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "work_item_comment_attachments",
        "id VARCHAR(36) PRIMARY KEY, work_item_id INT NOT NULL, workspace_id INT NOT NULL, "
        "comment_id INT NULL, uploader_id VARCHAR(64) NOT NULL, filename VARCHAR(255) NOT NULL, "
        "content_type VARCHAR(255) NOT NULL DEFAULT 'application/octet-stream', size_bytes INT NOT NULL, "
        "file_path VARCHAR(1024) NOT NULL, created_at DATETIME NOT NULL, "
        "INDEX ix_work_item_comment_attachments_work_item_id (work_item_id), "
        "INDEX ix_work_item_comment_attachments_workspace_id (workspace_id), "
        "INDEX ix_work_item_comment_attachments_comment_id (comment_id), "
        "INDEX ix_work_item_comment_attachments_uploader_id (uploader_id), "
        "INDEX ix_comment_attachments_task_created (work_item_id, created_at, id), "
        "INDEX ix_comment_attachments_comment (comment_id, created_at, id), "
        "CONSTRAINT fk_comment_attachments_work_item_workspace "
        "FOREIGN KEY (work_item_id, workspace_id) REFERENCES work_items(id, workspace_id) ON DELETE CASCADE, "
        "CONSTRAINT fk_work_item_comment_attachments_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces(id) ON DELETE CASCADE, "
        "CONSTRAINT fk_work_item_comment_attachments_comment FOREIGN KEY (comment_id) "
        "REFERENCES work_item_comments(id) ON DELETE SET NULL")


def m182_work_item_source_attachment_copies(conn, dialect: str) -> None:
    """Keep cloned file IDs separate from the immutable source-content digest."""
    _require_mysql(dialect)
    add_column_if_missing(
        conn, dialect, "work_item_source_contexts", "attachment_copies_json", "LONGTEXT NULL",
    )


def m183_work_item_source_context_request_keys(conn, dialect: str) -> None:
    """Deduplicate Agent tool retries that create the same comment-source subtask."""
    _require_mysql(dialect)
    add_column_if_missing(
        conn, dialect, "work_item_source_contexts", "request_key", "VARCHAR(64) NULL",
    )
    add_column_if_missing(
        conn, dialect, "work_item_source_contexts", "request_digest", "VARCHAR(64) NULL",
    )
    create_index_if_missing(
        conn, dialect, "ux_work_item_source_context_request_key",
        "work_item_source_contexts", "request_key", unique=True,
    )


def m184_work_item_run_action_scope(conn, dialect: str) -> None:
    """Keep Agent tool idempotency stable across explicit task-run retries."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "work_item_runs", "action_scope_id", "VARCHAR(80) NULL")


def m185_work_item_source_context_object_intents(conn, dialect: str) -> None:
    """Durably reclaim clone files when source-context DB commit fails."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "work_item_source_context_object_intents",
        "id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, work_item_id INT NOT NULL, "
        "attachment_id VARCHAR(36) NOT NULL, file_path VARCHAR(1024) NOT NULL, "
        "status VARCHAR(16) NOT NULL DEFAULT 'pending', not_before DATETIME NOT NULL, "
        "lease_token VARCHAR(36) NULL, lease_expires_at DATETIME NULL, "
        "attempts INT NOT NULL DEFAULT 0, last_error VARCHAR(512) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
        "UNIQUE KEY ux_source_context_object_intent_attachment (workspace_id, attachment_id), "
        "INDEX ix_source_context_object_intents_due (status, not_before, id), "
        "INDEX ix_source_context_object_intents_lease (status, lease_expires_at), "
        "INDEX ix_source_context_object_intents_workspace (workspace_id), "
        "INDEX ix_source_context_object_intents_work_item (work_item_id)")


def m186_runtime_update_requests(conn, dialect: str) -> None:
    """Persist owner-requested runtime updates and daemon results."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "runtime_update_requests",
        "id VARCHAR(36) PRIMARY KEY, runtime_id INT NOT NULL, initiator_id VARCHAR(64) NOT NULL, "
        "target_version VARCHAR(64) NOT NULL, status VARCHAR(16) NOT NULL, "
        "output VARCHAR(4000) NOT NULL DEFAULT '', error VARCHAR(1000) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, run_started_at DATETIME NULL, "
        "INDEX ix_runtime_update_requests_runtime_id (runtime_id), "
        "INDEX ix_runtime_update_requests_initiator_id (initiator_id), "
        "INDEX ix_runtime_update_requests_status (status), "
        "CONSTRAINT fk_runtime_update_requests_runtime FOREIGN KEY (runtime_id) "
        "REFERENCES runtime_registry(id) ON DELETE CASCADE")


def m187_runtime_local_skill_requests(conn, dialect: str) -> None:
    """Persist runtime-hosted skill discovery/import jobs and results."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "runtime_local_skill_requests",
        "id VARCHAR(36) PRIMARY KEY, runtime_id INT NOT NULL, requester_id VARCHAR(64) NOT NULL, "
        "kind VARCHAR(16) NOT NULL, status VARCHAR(16) NOT NULL, skill_key VARCHAR(255) NOT NULL DEFAULT '', "
        "requested_name VARCHAR(128) NOT NULL DEFAULT '', "
        "result_json LONGTEXT NOT NULL, error VARCHAR(500) NOT NULL DEFAULT '', tool_id INT NULL, "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, run_started_at DATETIME NULL, "
        "INDEX ix_runtime_local_skill_requests_runtime_id (runtime_id), "
        "INDEX ix_runtime_local_skill_requests_requester_id (requester_id), "
        "INDEX ix_runtime_local_skill_requests_status (status), "
        "INDEX ix_runtime_local_skill_runtime_status (runtime_id, status), "
        "CONSTRAINT fk_runtime_local_skill_requests_runtime FOREIGN KEY (runtime_id) "
        "REFERENCES runtime_registry(id) ON DELETE CASCADE")


def m188_runtime_local_skill_import_actions(conn, dialect: str) -> None:
    """Allow explicit, owner-checked overwrite after a local skill conflict."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "runtime_local_skill_requests", "action",
                          "VARCHAR(16) NOT NULL DEFAULT 'create'")
    add_column_if_missing(conn, dialect, "runtime_local_skill_requests", "target_tool_id", "INT NULL")


def m189_user_onboarding(conn, dialect: str) -> None:
    """Existing accounts skip first-run onboarding; new accounts start unfinished."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "app_users"):
        return
    legacy_table = "onboarded_at" not in _columns(conn, dialect, "app_users")
    add_column_if_missing(conn, dialect, "app_users", "onboarding_questionnaire", "JSON NULL")
    add_column_if_missing(conn, dialect, "app_users", "onboarded_at", "DATETIME NULL")
    if legacy_table:
        conn.cursor().execute("UPDATE app_users SET onboarded_at = UTC_TIMESTAMP() WHERE onboarded_at IS NULL")


def m190_workspace_system_agent_identity(conn, dialect: str) -> None:
    """A built-in Agent keeps one immutable identity per workspace, independent of its name."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "agents"):
        return
    add_column_if_missing(conn, dialect, "agents", "system_key", "VARCHAR(32) NULL")
    create_index_if_missing(conn, dialect, "ux_agents_workspace_system_key", "agents",
                            "workspace_id, system_key", unique=True)


def m191_workspace_plugin_packages(conn, dialect: str) -> None:
    """Persist immutable plugin package versions and installation references."""
    _require_mysql(dialect)
    statements = (
        """CREATE TABLE IF NOT EXISTS plugin_packages (
            id VARCHAR(36) NOT NULL PRIMARY KEY,
            workspace_id INT NOT NULL,
            plugin_key VARCHAR(255) NOT NULL,
            name VARCHAR(160) NOT NULL,
            created_by VARCHAR(64) NOT NULL,
            created_at DATETIME(6) NOT NULL,
            updated_at DATETIME(6) NOT NULL,
            CONSTRAINT ux_plugin_package_workspace_key UNIQUE (workspace_id, plugin_key),
            INDEX ix_plugin_packages_workspace_id (workspace_id),
            CONSTRAINT fk_plugin_packages_workspace FOREIGN KEY (workspace_id)
                REFERENCES workspaces(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS plugin_package_versions (
            id VARCHAR(36) NOT NULL PRIMARY KEY,
            package_id VARCHAR(36) NOT NULL,
            workspace_id INT NOT NULL,
            version VARCHAR(64) NOT NULL,
            manifest JSON NOT NULL,
            digest VARCHAR(64) NOT NULL,
            size_bytes BIGINT NOT NULL,
            published_by VARCHAR(64) NOT NULL,
            created_at DATETIME(6) NOT NULL,
            CONSTRAINT ux_plugin_package_version UNIQUE (package_id, version),
            INDEX ix_plugin_package_versions_package_id (package_id),
            INDEX ix_plugin_package_versions_workspace_id (workspace_id),
            CONSTRAINT fk_plugin_package_versions_package FOREIGN KEY (package_id)
                REFERENCES plugin_packages(id) ON DELETE CASCADE,
            CONSTRAINT fk_plugin_package_versions_workspace FOREIGN KEY (workspace_id)
                REFERENCES workspaces(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS plugin_package_files (
            id VARCHAR(36) NOT NULL PRIMARY KEY,
            version_id VARCHAR(36) NOT NULL,
            path VARCHAR(1024) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
            content MEDIUMBLOB NOT NULL,
            size_bytes BIGINT NOT NULL,
            sha256 VARCHAR(64) NOT NULL,
            created_at DATETIME(6) NOT NULL,
            CONSTRAINT ux_plugin_package_file_path UNIQUE (version_id, path),
            INDEX ix_plugin_package_files_version_id (version_id),
            CONSTRAINT fk_plugin_package_files_version FOREIGN KEY (version_id)
                REFERENCES plugin_package_versions(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS plugin_installations (
            id VARCHAR(36) NOT NULL PRIMARY KEY,
            workspace_id INT NOT NULL,
            package_id VARCHAR(36) NOT NULL,
            package_version_id VARCHAR(36) NOT NULL,
            installed_by VARCHAR(64) NOT NULL,
            manifest_snapshot JSON NOT NULL,
            config_values JSON NOT NULL,
            enabled TINYINT(1) NOT NULL DEFAULT 1,
            created_at DATETIME(6) NOT NULL,
            updated_at DATETIME(6) NOT NULL,
            CONSTRAINT ux_plugin_installation_workspace_package UNIQUE (workspace_id, package_id),
            INDEX ix_plugin_installations_workspace_id (workspace_id),
            INDEX ix_plugin_installations_package_id (package_id),
            INDEX ix_plugin_installations_package_version_id (package_version_id),
            CONSTRAINT fk_plugin_installations_workspace FOREIGN KEY (workspace_id)
                REFERENCES workspaces(id) ON DELETE CASCADE,
            CONSTRAINT fk_plugin_installations_package FOREIGN KEY (package_id)
                REFERENCES plugin_packages(id) ON DELETE CASCADE,
            CONSTRAINT fk_plugin_installations_version FOREIGN KEY (package_version_id)
                REFERENCES plugin_package_versions(id) ON DELETE RESTRICT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    )
    cursor = conn.cursor()
    try:
        for statement in statements:
            cursor.execute(statement)
    finally:
        cursor.close()


def m192_chat_run_runtime_attribution(conn, dialect: str) -> None:
    """Persist actual runtime and safe fallback attribution for chat turns."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "chat_runs", "actual_runtime_name", "VARCHAR(32) NULL")
    add_column_if_missing(conn, dialect, "chat_runs", "runtime_fallback_from", "VARCHAR(32) NULL")
    add_column_if_missing(conn, dialect, "chat_runs", "runtime_fallback_reason", "VARCHAR(32) NULL")


def m193_group_conversation_members(conn, dialect: str) -> None:
    """扩展群成员结构；旧会话始终默认 direct，群入口另行接入。"""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "conversations", "kind", "VARCHAR(16) NOT NULL DEFAULT 'direct'")
    if not (_table_exists(conn, dialect, "conversations") and _table_exists(conn, dialect, "agents")):
        return
    create_table_if_missing(conn, dialect, "conversation_members",
        "id INT AUTO_INCREMENT PRIMARY KEY, conversation_id INT NOT NULL, "
        "member_kind VARCHAR(16) NOT NULL, user_id VARCHAR(64) NULL, agent_id INT NULL, "
        "role VARCHAR(16) NOT NULL DEFAULT 'member', membership_version INT NOT NULL DEFAULT 1, "
        "joined_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), left_at DATETIME(6) NULL, "
        "CONSTRAINT ux_conversation_members_user UNIQUE (conversation_id, user_id), "
        "CONSTRAINT ux_conversation_members_agent UNIQUE (conversation_id, agent_id), "
        "CONSTRAINT ck_conversation_members_identity CHECK ("
        "(member_kind = 'user' AND user_id IS NOT NULL AND agent_id IS NULL) OR "
        "(member_kind = 'agent' AND agent_id IS NOT NULL AND user_id IS NULL)), "
        "FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT, "
        "FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE RESTRICT")
    create_table_if_missing(conn, dialect, "conversation_member_states",
        "id INT AUTO_INCREMENT PRIMARY KEY, conversation_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, "
        "last_read_message_id INT NOT NULL DEFAULT 0, pinned_at DATETIME(6) NULL, "
        "muted BOOLEAN NOT NULL DEFAULT 0, archived_at DATETIME(6) NULL, "
        "CONSTRAINT ux_conversation_member_states_user UNIQUE (conversation_id, user_id), "
        "CONSTRAINT fk_conversation_member_states_member FOREIGN KEY (conversation_id, user_id) "
        "REFERENCES conversation_members(conversation_id, user_id) ON DELETE RESTRICT")


def m194_chat_message_quick_actions(conn, dialect: str) -> None:
    """Persist follow-up suggestions on their assistant message."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "messages", "quick_actions_json", "JSON NULL")


def m195_chat_agent_workspace_pinning(conn, dialect: str) -> None:
    """Scope Agent shortcut pins by workspace and preserve the legacy source rows."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "chat_agent_workspace_pins",
        "id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, owner_id VARCHAR(64) NOT NULL, "
        "agent_id INT NOT NULL, position INT NOT NULL, created_at DATETIME NOT NULL, "
        "UNIQUE KEY ux_chat_agent_workspace_pins_scope_agent (workspace_id, owner_id, agent_id), "
        "KEY ix_chat_agent_workspace_pins_scope_position (workspace_id, owner_id, position, agent_id), "
        "CONSTRAINT fk_chat_agent_workspace_pins_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces (id) ON DELETE CASCADE, "
        "CONSTRAINT fk_chat_agent_workspace_pins_agent FOREIGN KEY (agent_id) "
        "REFERENCES agents (id) ON DELETE CASCADE"
    )

    required = {
        "chat_agent_pins": {"owner_id", "agent_id", "created_at"},
        "workspace_members": {"workspace_id", "user_id"},
        "agents": {"id", "workspace_id", "system_key"},
    }
    if any(not _table_exists(conn, dialect, table)
           or not columns.issubset(set(_columns(conn, dialect, table)))
           for table, columns in required.items()):
        return

    cursor = conn.cursor()
    cursor.execute(
        "SELECT p.owner_id, p.agent_id, p.created_at, wm.workspace_id, a.system_key, a.workspace_id "
        "FROM chat_agent_pins p "
        "JOIN workspace_members wm ON wm.user_id=p.owner_id "
        "JOIN agents a ON a.id=p.agent_id "
        "WHERE a.system_key IS NULL OR (a.system_key='mika' AND a.workspace_id=wm.workspace_id) "
        "ORDER BY wm.workspace_id, p.owner_id, p.created_at DESC, p.agent_id DESC"
    )
    grouped = {}
    for owner_id, agent_id, created_at, workspace_id, _system_key, _agent_workspace_id in cursor.fetchall():
        key = (int(workspace_id), str(owner_id))
        grouped.setdefault(key, []).append((int(agent_id), created_at))

    rows = []
    for (workspace_id, owner_id), pins in grouped.items():
        # Keep each workspace's five most recently touched legacy pins. The
        # selected subset retains its original chronological order.
        selected = pins[:5]
        selected.sort(key=lambda pin: (pin[1], pin[0]))
        rows.extend((workspace_id, owner_id, agent_id, position, created_at)
                    for position, (agent_id, created_at) in enumerate(selected, start=1))
    if rows:
        cursor.executemany(
            "INSERT IGNORE INTO chat_agent_workspace_pins "
            "(workspace_id, owner_id, agent_id, position, created_at) VALUES (%s, %s, %s, %s, %s)",
            rows,
        )


def m196_plugin_installation_lifecycle(conn, dialect: str) -> None:
    """Persist explicit plugin scope consent and encrypted installation secrets."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "plugin_installations"):
        return
    add_column_if_missing(conn, dialect, "plugin_installations", "granted_scopes", "JSON NULL")
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE plugin_installations SET granted_scopes=JSON_ARRAY() "
            "WHERE granted_scopes IS NULL"
        )
    finally:
        cursor.close()
    if not _table_exists(conn, dialect, "plugin_installation_secrets"):
        cursor = conn.cursor()
        try:
            cursor.execute(
                "CREATE TABLE plugin_installation_secrets ("
                "id VARCHAR(36) NOT NULL PRIMARY KEY, installation_id VARCHAR(36) NOT NULL, "
                "key_name VARCHAR(64) NOT NULL, value_encrypted TEXT NOT NULL, "
                "created_at DATETIME(6) NOT NULL, updated_at DATETIME(6) NOT NULL, "
                "CONSTRAINT ux_plugin_installation_secret_key UNIQUE (installation_id, key_name), "
                "INDEX ix_plugin_installation_secrets_installation_id (installation_id), "
                "CONSTRAINT fk_plugin_installation_secrets_installation FOREIGN KEY (installation_id) "
                "REFERENCES plugin_installations(id) ON DELETE CASCADE"
                ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
            )
        finally:
            cursor.close()


def _down_m196_plugin_installation_lifecycle(conn, dialect: str) -> None:
    _require_mysql(dialect)
    if _table_exists(conn, dialect, "plugin_installation_secrets"):
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT 1 FROM plugin_installation_secrets LIMIT 1")
            if cursor.fetchone() is not None:
                raise RollbackNotSupported("插件安装密钥已有数据，拒绝回滚196以免数据丢失")
        finally:
            cursor.close()
    if (_table_exists(conn, dialect, "plugin_installations")
            and "granted_scopes" in _columns(conn, dialect, "plugin_installations")):
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT 1 FROM plugin_installations "
                "WHERE JSON_LENGTH(COALESCE(granted_scopes, JSON_ARRAY())) > 0 LIMIT 1"
            )
            if cursor.fetchone() is not None:
                raise RollbackNotSupported("插件安装已记录授权范围，拒绝回滚196以免丢失授权审计")
        finally:
            cursor.close()
    drop_table_if_exists(conn, dialect, "plugin_installation_secrets")
    drop_column_if_exists(conn, dialect, "plugin_installations", "granted_scopes")


def m202_conversation_attachments(conn,dialect: str) -> None:
    _require_mysql(dialect)
    create_table_if_missing(conn,dialect,"conversation_attachments","""
        id VARCHAR(36) PRIMARY KEY, conversation_id INT NOT NULL, message_id INT NULL,
        uploader_id VARCHAR(64) NOT NULL, filename VARCHAR(255) NOT NULL DEFAULT 'upload',
        content_type VARCHAR(128) NOT NULL DEFAULT 'application/octet-stream',
        size_bytes INT NOT NULL DEFAULT 0, sha256 VARCHAR(64) NOT NULL DEFAULT '',
        status VARCHAR(16) NOT NULL DEFAULT 'uploading',
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), expires_at DATETIME(6) NOT NULL,
        INDEX ix_conversation_attachments_conversation_id (conversation_id),
        INDEX ix_conversation_attachments_uploader_id (uploader_id),
        INDEX ix_conversation_attachments_status (status),
        INDEX ix_conversation_attachments_expires_at (expires_at),
        FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
        CONSTRAINT fk_conversation_attachments_message FOREIGN KEY (conversation_id,message_id)
            REFERENCES messages(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT ck_conversation_attachments_size CHECK (size_bytes>=0)
    """)
    create_table_if_missing(conn,dialect,"conversation_attachment_cleanups","""
        id VARCHAR(36) PRIMARY KEY, workspace_id INT NOT NULL, conversation_id INT NOT NULL,
        attempts INT NOT NULL DEFAULT 0, last_error VARCHAR(128) NOT NULL DEFAULT '',
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
    """)


def m203_group_routing(conn, dialect: str) -> None:
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, 'messages', 'group_policy_mode', 'VARCHAR(16) NULL')
    add_column_if_missing(conn, dialect, 'messages', 'group_policy_revision', 'INT NULL')
    create_table_if_missing(conn, dialect, 'group_policies', """
        conversation_id INT PRIMARY KEY, mode VARCHAR(16) NOT NULL DEFAULT 'mention_only',
        revision INT NOT NULL DEFAULT 1, updated_by VARCHAR(64) NOT NULL,
        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        CONSTRAINT fk_group_policies_conversation FOREIGN KEY (conversation_id)
            REFERENCES conversations(id) ON DELETE RESTRICT,
        CONSTRAINT ck_group_policies_mode CHECK (mode IN ('mention_only','auto','suggest')),
        CONSTRAINT ck_group_policies_revision CHECK (revision >= 1)
    """)
    create_table_if_missing(conn, dialect, 'group_routing_rules', """
        id INT AUTO_INCREMENT PRIMARY KEY, conversation_id INT NOT NULL,
        intent VARCHAR(64) NOT NULL, mime_type VARCHAR(128) NULL,
        target_agent_id INT NOT NULL, priority INT NOT NULL DEFAULT 50,
        version INT NOT NULL DEFAULT 1, created_by VARCHAR(64) NOT NULL,
        updated_by VARCHAR(64) NOT NULL, hit_count INT NOT NULL DEFAULT 0,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        revoked_at DATETIME(6) NULL,
        UNIQUE KEY ux_group_routing_rules_group_id (conversation_id,id),
        KEY ix_group_routing_rules_target (conversation_id,target_agent_id,revoked_at),
        KEY ix_group_routing_rules_match (conversation_id,intent,mime_type,revoked_at,priority),
        CONSTRAINT fk_group_routing_rules_conversation FOREIGN KEY (conversation_id)
            REFERENCES conversations(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_routing_rules_agent FOREIGN KEY (target_agent_id)
            REFERENCES agents(id) ON DELETE RESTRICT,
        CONSTRAINT ck_group_routing_rules_priority CHECK (priority BETWEEN 0 AND 100),
        CONSTRAINT ck_group_routing_rules_version CHECK (version >= 1)
    """)


def _down_203_group_routing(conn, dialect: str) -> None:
    if _table_exists(conn, dialect, 'messages') and 'group_policy_revision' in _columns(conn, dialect, 'messages'):
        cursor = conn.cursor()
        try:
            cursor.execute('SELECT 1 FROM messages WHERE group_policy_revision IS NOT NULL LIMIT 1')
            if cursor.fetchone() is not None:
                raise RollbackNotSupported('群消息已冻结策略版本，拒绝回滚203以免丢失派发依据')
        finally:
            cursor.close()
    for table in ('group_routing_rules', 'group_policies'):
        if _table_exists(conn, dialect, table):
            cursor = conn.cursor()
            try:
                cursor.execute(f'SELECT 1 FROM {table} LIMIT 1')
                if cursor.fetchone() is not None:
                    raise RollbackNotSupported('群策略或规则仍存在，拒绝回滚203以免丢失配置')
            finally:
                cursor.close()
    drop_table_if_exists(conn, dialect, 'group_routing_rules')
    drop_table_if_exists(conn, dialect, 'group_policies')
    drop_column_if_exists(conn, dialect, 'messages', 'group_policy_revision')
    drop_column_if_exists(conn, dialect, 'messages', 'group_policy_mode')


def m204_group_model_connections(conn, dialect: str) -> None:
    """Application-owned API credentials; no local CLI credential migration."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, 'group_model_connections', """
        id INT AUTO_INCREMENT PRIMARY KEY,
        owner_id VARCHAR(64) NOT NULL, workspace_id INT NOT NULL,
        provider VARCHAR(32) NOT NULL DEFAULT 'openai',
        auth_kind VARCHAR(32) NOT NULL DEFAULT 'api_key',
        credential_ciphertext TEXT NOT NULL, version INT NOT NULL DEFAULT 1,
        status VARCHAR(24) NOT NULL DEFAULT 'unverified',
        verified_at DATETIME(6) NULL, revoked_at DATETIME(6) NULL,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        KEY ix_group_model_connections_owner_id (owner_id),
        KEY ix_group_model_connections_workspace_id (workspace_id),
        CONSTRAINT fk_group_model_connections_workspace FOREIGN KEY (workspace_id)
            REFERENCES workspaces(id) ON DELETE RESTRICT,
        CONSTRAINT ck_group_model_connection_channel CHECK (provider='openai' AND auth_kind='api_key'),
        CONSTRAINT ck_group_model_connection_version CHECK (version>=1)
    """)
    create_table_if_missing(conn, dialect, 'group_agent_model_grants', """
        id INT AUTO_INCREMENT PRIMARY KEY,
        conversation_id INT NOT NULL, agent_id INT NOT NULL, connection_id INT NOT NULL,
        model_slug VARCHAR(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
        budget_tokens INT NOT NULL, chat_grant_version INT NOT NULL,
        connection_version INT NOT NULL, grantor_id VARCHAR(64) NOT NULL,
        version INT NOT NULL DEFAULT 1, revoked_at DATETIME(6) NULL,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        UNIQUE KEY ux_group_agent_model_grants_target (conversation_id,agent_id),
        KEY ix_group_agent_model_grants_agent_id (agent_id),
        KEY ix_group_agent_model_grants_connection_id (connection_id),
        CONSTRAINT fk_group_agent_model_grants_conversation FOREIGN KEY (conversation_id)
            REFERENCES conversations(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_agent_model_grants_agent FOREIGN KEY (agent_id)
            REFERENCES agents(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_agent_model_grants_connection FOREIGN KEY (connection_id)
            REFERENCES group_model_connections(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_agent_model_grants_chat FOREIGN KEY (conversation_id,agent_id)
            REFERENCES conversation_agent_grants(conversation_id,agent_id) ON DELETE RESTRICT,
        CONSTRAINT ck_group_agent_model_grants_versions CHECK
            (version>=1 AND chat_grant_version>=1 AND connection_version>=1),
        CONSTRAINT ck_group_agent_model_grants_budget CHECK (budget_tokens BETWEEN 1 AND 1000000)
    """)


def _down_204_group_model_connections(conn, dialect: str) -> None:
    _require_mysql(dialect)
    for table in ('group_agent_model_grants', 'group_model_connections'):
        if not _table_exists(conn, dialect, table):
            continue
        cursor = conn.cursor()
        try:
            cursor.execute(f'SELECT 1 FROM {table} LIMIT 1')
            if cursor.fetchone() is not None:
                raise RollbackNotSupported('已有群模型连接或授权，拒绝回滚204以免丢失凭据')
        finally:
            cursor.close()
    drop_table_if_exists(conn, dialect, 'group_agent_model_grants')
    drop_table_if_exists(conn, dialect, 'group_model_connections')


def m206_group_auto_routing(conn, dialect: str) -> None:
    """Persist explicit router configuration and one job per unmentioned message."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, 'group_policies', 'routing_agent_id', 'INT NULL')
    add_column_if_missing(conn, dialect, 'group_policies', 'max_route_tokens', 'INT NOT NULL DEFAULT 0')
    if _table_exists(conn, dialect, 'group_policies') and not _fk_exists(conn, 'group_policies', 'ck_group_policies_route_budget'):
        conn.cursor().execute('ALTER TABLE group_policies ADD CONSTRAINT ck_group_policies_route_budget '
                              'CHECK (max_route_tokens BETWEEN 0 AND 1024)')
    create_table_if_missing(conn, dialect, 'group_route_jobs', """
        id INT AUTO_INCREMENT PRIMARY KEY,
        conversation_id INT NOT NULL, source_message_id INT NOT NULL,
        requester_user_id VARCHAR(64) NOT NULL,
        source_role VARCHAR(16) NOT NULL DEFAULT 'user', source_content_hash VARCHAR(64) NOT NULL,
        policy_revision INT NOT NULL, routing_agent_id INT NULL,
        max_route_tokens INT NOT NULL, status VARCHAR(32) NOT NULL DEFAULT 'queued',
        decision_json JSON NULL, lease_owner VARCHAR(64) NULL,
        lease_expires_at DATETIME(6) NULL, attempts INT NOT NULL DEFAULT 0,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        UNIQUE KEY ux_group_route_jobs_source (conversation_id,source_message_id),
        KEY ix_group_route_jobs_claim (status,id),
        CONSTRAINT fk_group_route_jobs_conversation FOREIGN KEY (conversation_id)
            REFERENCES conversations(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_route_jobs_source_author FOREIGN KEY
            (conversation_id,source_message_id,requester_user_id,source_role)
            REFERENCES messages(conversation_id,id,sender_user_id,role) ON DELETE RESTRICT,
        CONSTRAINT ck_group_route_jobs_identity CHECK
            (source_role='user' AND max_route_tokens BETWEEN 0 AND 1024 AND attempts>=0 AND
             ((routing_agent_id IS NULL AND max_route_tokens=0) OR
              (routing_agent_id IS NOT NULL AND max_route_tokens>=1)))
    """)


def _down_206_group_auto_routing(conn, dialect: str) -> None:
    _require_mysql(dialect)
    if _table_exists(conn, dialect, 'group_route_jobs'):
        cursor = conn.cursor()
        try:
            cursor.execute('SELECT 1 FROM group_route_jobs LIMIT 1')
            if cursor.fetchone() is not None:
                raise RollbackNotSupported('已有群自动路由任务，拒绝回滚206以免丢失判定记录')
        finally:
            cursor.close()
    if _table_exists(conn, dialect, 'group_policies') and 'routing_agent_id' in _columns(conn, dialect, 'group_policies'):
        cursor = conn.cursor()
        try:
            cursor.execute('SELECT 1 FROM group_policies WHERE routing_agent_id IS NOT NULL OR max_route_tokens<>0 LIMIT 1')
            if cursor.fetchone() is not None:
                raise RollbackNotSupported('已有群路由配置，拒绝回滚206以免丢失配置')
        finally:
            cursor.close()
    drop_table_if_exists(conn, dialect, 'group_route_jobs')
    if _fk_exists(conn, 'group_policies', 'ck_group_policies_route_budget'):
        conn.cursor().execute('ALTER TABLE group_policies DROP CHECK ck_group_policies_route_budget')
    drop_column_if_exists(conn, dialect, 'group_policies', 'max_route_tokens')
    drop_column_if_exists(conn, dialect, 'group_policies', 'routing_agent_id')


def m207_group_decisions(conn, dialect: str) -> None:
    """Keep confirmed decisions in the group graph, independent of private memory."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, 'group_decisions', """
        id INT AUTO_INCREMENT PRIMARY KEY,
        conversation_id INT NOT NULL, source_message_id INT NOT NULL,
        source_member_id INT NOT NULL, source_member_version INT NOT NULL,
        source_workspace_member_id INT NULL,
        source_grant_id INT NULL, source_grant_version INT NULL,
        source_content_hash VARCHAR(64) NOT NULL,
        source_attachment_id VARCHAR(36) NULL, source_attachment_sha256 VARCHAR(64) NULL,
        created_by_user_id VARCHAR(64) NOT NULL, confirmed_by_user_id VARCHAR(64) NOT NULL,
        confirmer_member_id INT NOT NULL, confirmer_member_version INT NOT NULL,
        confirmer_workspace_member_id INT NOT NULL,
        client_decision_id VARCHAR(64) COLLATE utf8mb4_bin NOT NULL,
        content TEXT NOT NULL, status VARCHAR(16) NOT NULL DEFAULT 'active',
        revision INT NOT NULL DEFAULT 1,
        last_operation_id VARCHAR(64) COLLATE utf8mb4_bin NULL,
        last_operation_revision INT NULL, last_operation_type VARCHAR(16) NULL,
        last_operation_by_user_id VARCHAR(64) NULL,
        revoked_by_user_id VARCHAR(64) NULL,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        UNIQUE KEY ux_group_decisions_client (conversation_id,created_by_user_id,client_decision_id),
        CONSTRAINT fk_group_decisions_conversation FOREIGN KEY (conversation_id)
            REFERENCES conversations(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_decisions_source FOREIGN KEY (conversation_id,source_message_id)
            REFERENCES messages(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT ck_group_decisions_identity CHECK
            (revision>0 AND status IN ('active','revoked') AND LENGTH(content)>0 AND
             LENGTH(source_content_hash)=64 AND source_member_version>0 AND
             confirmer_member_version>0 AND confirmer_workspace_member_id>0 AND
             ((source_grant_id IS NULL AND source_grant_version IS NULL) OR
              (source_grant_id IS NOT NULL AND source_grant_version>0)))
    """)


def _down_207_group_decisions(conn, dialect: str) -> None:
    _require_mysql(dialect)
    if _table_exists(conn, dialect, 'group_decisions'):
        cursor = conn.cursor()
        try:
            cursor.execute('SELECT 1 FROM group_decisions LIMIT 1')
            if cursor.fetchone() is not None:
                raise RollbackNotSupported('已有群决定，拒绝回滚207以免丢失确认记录')
        finally:
            cursor.close()
    drop_table_if_exists(conn, dialect, 'group_decisions')


def m208_group_run_handoffs(conn, dialect: str) -> None:
    """Explicit Agent help/member questions with bounded, durable reply identity."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, 'group_run_handoffs', """
        id INT AUTO_INCREMENT PRIMARY KEY,
        conversation_id INT NOT NULL, group_request_id INT NOT NULL,
        parent_run_id INT NOT NULL, child_run_id INT NULL,
        action_id VARCHAR(64) COLLATE utf8mb4_bin NOT NULL,
        kind VARCHAR(16) NOT NULL, status VARCHAR(24) NOT NULL,
        depth INT NOT NULL, target_member_id INT NOT NULL,
        target_member_version INT NOT NULL,
        target_workspace_member_id INT NULL,
        target_grant_id INT NULL, target_grant_version INT NULL,
        question_message_id INT NOT NULL, question_hash VARCHAR(64) NOT NULL,
        answer_message_id INT NULL, answer_hash VARCHAR(64) NULL,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), answered_at DATETIME(6) NULL,
        UNIQUE KEY ux_group_run_handoffs_action (parent_run_id,action_id),
        UNIQUE KEY ux_group_run_handoffs_question (question_message_id),
        UNIQUE KEY ux_group_run_handoffs_answer (answer_message_id),
        UNIQUE KEY ux_group_run_handoffs_child (child_run_id),
        CONSTRAINT fk_group_run_handoffs_conversation FOREIGN KEY (conversation_id)
            REFERENCES conversations(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_run_handoffs_request FOREIGN KEY (group_request_id)
            REFERENCES group_requests(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_run_handoffs_parent FOREIGN KEY (parent_run_id)
            REFERENCES chat_runs(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_run_handoffs_child FOREIGN KEY (child_run_id)
            REFERENCES chat_runs(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_run_handoffs_target FOREIGN KEY (conversation_id,target_member_id)
            REFERENCES conversation_members(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_run_handoffs_question FOREIGN KEY (conversation_id,question_message_id)
            REFERENCES messages(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_run_handoffs_answer FOREIGN KEY (conversation_id,answer_message_id)
            REFERENCES messages(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT ck_group_run_handoffs_identity CHECK
            (kind IN ('agent_help','member_ask') AND
             status IN ('waiting_help','waiting_member','answered','failed','cancelled') AND
             depth BETWEEN 1 AND 2 AND target_member_version>0 AND LENGTH(question_hash)=64 AND
             ((kind='agent_help' AND target_grant_id IS NOT NULL AND
               target_grant_version IS NOT NULL AND target_grant_version>0) OR
              (kind='member_ask' AND target_workspace_member_id IS NOT NULL)) AND
             ((answer_message_id IS NULL AND answer_hash IS NULL) OR
              (answer_message_id IS NOT NULL AND answer_hash IS NOT NULL AND LENGTH(answer_hash)=64)))
    """)


def _down_208_group_run_handoffs(conn, dialect: str) -> None:
    _require_mysql(dialect)
    if _table_exists(conn, dialect, 'group_run_handoffs'):
        cursor = conn.cursor()
        try:
            cursor.execute('SELECT 1 FROM group_run_handoffs LIMIT 1')
            if cursor.fetchone() is not None:
                raise RollbackNotSupported('已有群协作交接，拒绝回滚208以免丢失恢复关系')
        finally:
            cursor.close()
    drop_table_if_exists(conn, dialect, 'group_run_handoffs')


def m205_automation_project_binding(conn, dialect: str) -> None:
    """Bind an Automation to one optional Project in the same workspace."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "automations"):
        return
    add_column_if_missing(conn, dialect, "automations", "project_id", "INT NULL")
    create_index_if_missing(conn, dialect, "ix_automations_project_id",
                            "automations", "project_id")
    if _table_exists(conn, dialect, "projects"):
        add_fk_if_missing(
            conn, "automations", "fk_automations_project",
            "FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE RESTRICT",
        )


def _down_m205_automation_project_binding(conn, dialect: str) -> None:
    _require_mysql(dialect)
    _drop_fk_if_exists(conn, dialect, "automations", "fk_automations_project")
    drop_index_if_exists(conn, dialect, "ix_automations_project_id", "automations")
    drop_column_if_exists(conn, dialect, "automations", "project_id")


def _down_202_conversation_attachments(conn,dialect: str) -> None:
    for table in ("conversation_attachments","conversation_attachment_cleanups"):
        if _table_exists(conn,dialect,table):
            cursor=conn.cursor()
            try:
                cursor.execute(f"SELECT 1 FROM {table} LIMIT 1")
                if cursor.fetchone() is not None:
                    raise RollbackNotSupported("已有群附件或清理账本，拒绝回滚202以免丢失文件归属")
            finally:
                cursor.close()
    drop_table_if_exists(conn,dialect,"conversation_attachment_cleanups")
    drop_table_if_exists(conn,dialect,"conversation_attachments")


def m201_group_execution_scope(conn, dialect: str) -> None:
    _require_mysql(dialect)
    if not _table_exists(conn,dialect,"chat_runs"):
        return
    add_column_if_missing(conn,dialect,"chat_runs","execution_scope_json","JSON NULL")
    add_column_if_missing(conn,dialect,"chat_runs","scope_hash","VARCHAR(64) NULL")
    if not _fk_exists(conn,"chat_runs","ck_chat_runs_scope_pair"):
        conn.cursor().execute("ALTER TABLE chat_runs ADD CONSTRAINT ck_chat_runs_scope_pair CHECK "
            "((execution_scope_json IS NULL AND scope_hash IS NULL) OR "
            "(execution_scope_json IS NOT NULL AND scope_hash IS NOT NULL AND LENGTH(scope_hash)=64 "
            "AND group_request_id IS NOT NULL))")


def _down_201_group_execution_scope(conn, dialect: str) -> None:
    """Maintenance-only rollback never silently discards an admitted scope."""
    columns=_columns(conn,dialect,"chat_runs")
    checks=[f"{col} IS NOT NULL" for col in ("execution_scope_json","scope_hash") if col in columns]
    if checks:
        cursor=conn.cursor()
        try:
            cursor.execute("SELECT 1 FROM chat_runs WHERE "+" OR ".join(checks)+" LIMIT 1")
            if cursor.fetchone() is not None:
                raise RollbackNotSupported("已有执行范围，拒绝回滚201以免丢失授权身份")
        finally:
            cursor.close()
    if _fk_exists(conn,"chat_runs","ck_chat_runs_scope_pair"):
        conn.cursor().execute("ALTER TABLE chat_runs DROP CHECK ck_chat_runs_scope_pair")
    drop_column_if_exists(conn,dialect,"chat_runs","scope_hash")
    drop_column_if_exists(conn,dialect,"chat_runs","execution_scope_json")


def m200_group_request_nodes(conn, dialect: str) -> None:
    """Expand group admission without changing private user-message uniqueness."""
    _require_mysql(dialect)
    create_index_if_missing(conn, dialect, "ux_messages_group_source_author", "messages",
                            "conversation_id,id,sender_user_id,role", unique=True)
    create_table_if_missing(conn, dialect, "group_requests", """
        id INT AUTO_INCREMENT PRIMARY KEY,
        conversation_id INT NOT NULL,
        source_message_id INT NOT NULL,
        requester_user_id VARCHAR(64) NOT NULL,
        source_role VARCHAR(16) NOT NULL DEFAULT 'user',
        status VARCHAR(24) NOT NULL DEFAULT 'pending',
        revision INT NOT NULL DEFAULT 1,
        context_cutoff_message_id INT NULL,
        assignee_member_id INT NULL,
        parent_request_id INT NULL,
        root_request_id INT NULL,
        work_item_id INT NULL UNIQUE,
        route_json JSON NULL,
        deadline DATETIME(6) NULL,
        call_budget INT NOT NULL DEFAULT 8,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        UNIQUE KEY ux_group_requests_source (conversation_id,source_message_id),
        UNIQUE KEY ux_group_requests_conversation_id (conversation_id,id),
        UNIQUE KEY ux_group_requests_caller (conversation_id,id,requester_user_id),
        FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
        FOREIGN KEY (work_item_id) REFERENCES work_items(id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_requests_source_author FOREIGN KEY
            (conversation_id,source_message_id,requester_user_id,source_role)
            REFERENCES messages(conversation_id,id,sender_user_id,role) ON DELETE RESTRICT,
        CONSTRAINT fk_group_requests_cutoff FOREIGN KEY (conversation_id,context_cutoff_message_id)
            REFERENCES messages(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_requests_assignee FOREIGN KEY (conversation_id,assignee_member_id)
            REFERENCES conversation_members(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_requests_parent FOREIGN KEY (conversation_id,parent_request_id)
            REFERENCES group_requests(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT fk_group_requests_root FOREIGN KEY (conversation_id,root_request_id)
            REFERENCES group_requests(conversation_id,id) ON DELETE RESTRICT,
        CONSTRAINT ck_group_requests_identity CHECK
            (source_role='user' AND LENGTH(requester_user_id)>0 AND revision>0 AND call_budget>=0)
    """)
    for column, ddl in (
        ("group_request_id", "INT NULL"), ("trigger_message_id", "INT NULL"),
        ("caller_user_id", "VARCHAR(64) NULL"),
        ("node_key", "VARCHAR(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL"),
        ("generation", "INT NOT NULL DEFAULT 0"),
    ):
        add_column_if_missing(conn, dialect, "chat_runs", column, ddl)
    create_index_if_missing(conn, dialect, "ux_chat_runs_group_node", "chat_runs",
                            "group_request_id,node_key", unique=True)
    add_fk_if_missing(conn, "chat_runs", "fk_chat_runs_group_caller",
        "FOREIGN KEY (conversation_id,group_request_id,caller_user_id) "
        "REFERENCES group_requests(conversation_id,id,requester_user_id) ON DELETE RESTRICT")
    add_fk_if_missing(conn, "chat_runs", "fk_chat_runs_group_trigger",
        "FOREIGN KEY (conversation_id,trigger_message_id) REFERENCES messages(conversation_id,id) ON DELETE RESTRICT")
    for name, expr in (
        ("ck_chat_runs_group_identity", "(group_request_id IS NULL AND trigger_message_id IS NULL AND caller_user_id IS NULL AND node_key IS NULL) OR "
            "(group_request_id IS NOT NULL AND trigger_message_id IS NOT NULL AND caller_user_id IS NOT NULL "
            "AND node_key IS NOT NULL AND LENGTH(node_key)>0 AND user_message_id IS NULL)"),
        ("ck_chat_runs_generation", "generation>=0"),
    ):
        if not _fk_exists(conn, "chat_runs", name):
            conn.cursor().execute(f"ALTER TABLE chat_runs ADD CONSTRAINT {name} CHECK ({expr})")


def _down_200_group_request_nodes(conn, dialect: str) -> None:
    """Maintenance-only: reject every populated expansion before destructive DDL."""
    _require_mysql(dialect)
    checks = []
    if _table_exists(conn, dialect, "group_requests"):
        checks.append("SELECT 1 FROM group_requests LIMIT 1")
    columns = _columns(conn, dialect, "chat_runs")
    conditions = [f"{col} IS NOT NULL" for col in
                  ("group_request_id", "trigger_message_id", "caller_user_id", "node_key") if col in columns]
    if "generation" in columns:
        conditions.append("generation<>0")
    if conditions:
        checks.append("SELECT 1 FROM chat_runs WHERE " + " OR ".join(conditions) + " LIMIT 1")
    for sql in checks:
        cursor = conn.cursor()
        try:
            cursor.execute(sql)
            if cursor.fetchone() is not None:
                raise RollbackNotSupported("已有群请求/运行节点数据，拒绝回滚200以免数据丢失")
        finally:
            cursor.close()
    for name in ("ck_chat_runs_group_identity", "ck_chat_runs_generation"):
        if _fk_exists(conn, "chat_runs", name):
            conn.cursor().execute(f"ALTER TABLE chat_runs DROP CHECK {name}")
    for name in ("fk_chat_runs_group_caller", "fk_chat_runs_group_trigger"):
        if _fk_exists(conn, "chat_runs", name):
            conn.cursor().execute(f"ALTER TABLE chat_runs DROP FOREIGN KEY {name}")
    drop_index_if_exists(conn, dialect, "ux_chat_runs_group_node", "chat_runs")
    for column in ("group_request_id", "trigger_message_id", "caller_user_id", "node_key", "generation"):
        drop_column_if_exists(conn, dialect, "chat_runs", column)
    drop_table_if_exists(conn, dialect, "group_requests")
    drop_index_if_exists(conn, dialect, "ux_messages_group_source_author", "messages")


def m199_group_message_mention_all(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "messages", "mention_all", "BOOLEAN NOT NULL DEFAULT 0")


def m198_group_access_grants(conn, dialect: str) -> None:
    """Allow groups without a default Agent and persist bounded delegation."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "conversations"):
        return
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT is_nullable FROM information_schema.columns "
                       "WHERE table_schema=DATABASE() AND table_name='conversations' AND column_name='agent_id'")
        column = cursor.fetchone()
        if column is not None and column[0] == 'NO':
            cursor.execute("ALTER TABLE conversations MODIFY COLUMN agent_id INT NULL")
    finally:
        cursor.close()
    if not _fk_exists(conn, "conversations", "ck_conversations_kind_agent"):
        conn.cursor().execute("ALTER TABLE conversations ADD CONSTRAINT ck_conversations_kind_agent "
                              "CHECK (kind='group' OR (kind='direct' AND agent_id IS NOT NULL))")
    create_table_if_missing(conn, dialect, "conversation_agent_grants", """
        id INT AUTO_INCREMENT PRIMARY KEY,
        conversation_id INT NOT NULL,
        agent_id INT NOT NULL,
        grantor_id VARCHAR(64) NOT NULL,
        agent_owner_id VARCHAR(64) NOT NULL,
        member_version INT NOT NULL,
        version INT NOT NULL DEFAULT 1,
        capabilities JSON NULL,
        resource_scope JSON NULL,
        granted_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        revoked_at DATETIME(6) NULL,
        UNIQUE KEY ux_conversation_agent_grants_agent (conversation_id,agent_id),
        CONSTRAINT fk_conversation_agent_grants_member FOREIGN KEY (conversation_id,agent_id)
            REFERENCES conversation_members(conversation_id,agent_id) ON DELETE RESTRICT
    """)


def m197_group_message_identity(conn, dialect: str) -> None:
    """消息作者、同会话引用、幂等键及结构化提及的增量合同。"""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "messages"):
        return
    add_column_if_missing(conn, dialect, "messages", "sender_user_id", "VARCHAR(64) NULL")
    add_column_if_missing(conn, dialect, "messages", "reply_to_message_id", "INT NULL")
    add_column_if_missing(conn, dialect, "messages", "client_message_id",
                          "VARCHAR(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL")
    create_index_if_missing(conn, dialect, "ux_messages_conversation_id", "messages",
                            "conversation_id,id", unique=True)
    create_index_if_missing(conn, dialect, "ux_messages_client_identity", "messages",
                            "conversation_id,sender_user_id,client_message_id", unique=True)
    create_index_if_missing(conn, dialect, "ix_messages_conversation_reply", "messages",
                            "conversation_id,reply_to_message_id")
    add_fk_if_missing(conn, "messages", "fk_messages_reply_same_conversation",
                      "FOREIGN KEY (conversation_id,reply_to_message_id) "
                      "REFERENCES messages(conversation_id,id) ON DELETE RESTRICT")
    if not _fk_exists(conn, "messages", "ck_messages_client_sender"):
        conn.cursor().execute("ALTER TABLE messages ADD CONSTRAINT ck_messages_client_sender CHECK "
                              "(client_message_id IS NULL OR (sender_user_id IS NOT NULL "
                              "AND LENGTH(sender_user_id)>0 AND role='user' AND LENGTH(client_message_id)>0))")
    if {"owner_id", "kind", "channel_type"}.issubset(_columns(conn, dialect, "conversations")):
        conn.cursor().execute(
            "UPDATE messages m JOIN conversations c ON c.id=m.conversation_id "
            "SET m.sender_user_id=c.owner_id WHERE m.sender_user_id IS NULL AND m.role='user' "
            "AND c.kind='direct' AND c.channel_type='web' AND c.owner_id IS NOT NULL AND c.owner_id<>''")
    if not _table_exists(conn, dialect, "conversation_members"):
        return
    create_index_if_missing(conn, dialect, "ux_conversation_members_conversation_id",
                            "conversation_members", "conversation_id,id", unique=True)
    create_table_if_missing(conn, dialect, "message_mentions",
        "id INT AUTO_INCREMENT PRIMARY KEY, conversation_id INT NOT NULL, "
        "message_id INT NOT NULL, target_member_id INT NOT NULL, "
        "CONSTRAINT ux_message_mentions_target UNIQUE (message_id,target_member_id), "
        "CONSTRAINT fk_message_mentions_message FOREIGN KEY (conversation_id,message_id) "
        "REFERENCES messages(conversation_id,id) ON DELETE CASCADE, "
        "CONSTRAINT fk_message_mentions_member FOREIGN KEY (conversation_id,target_member_id) "
        "REFERENCES conversation_members(conversation_id,id) ON DELETE RESTRICT")


def _down_m151_finetune_source_consent(conn, dialect: str) -> None:
    drop_column_if_exists(conn, dialect, "finetune_batches", "cancel_requested_at")
    drop_table_if_exists(conn, dialect, "finetune_source_consents")


def _down_m152_finetune_artifact_cleanup_ledger(conn, dialect: str) -> None:
    drop_table_if_exists(conn, dialect, "finetune_artifact_cleanups")


def _down_m153_finetune_training_labels(conn, dialect: str) -> None:
    drop_table_if_exists(conn, dialect, "finetune_training_labels")


def _down_m150_agent_upload_cleanup_ledger(conn, dialect: str) -> None:
    drop_table_if_exists(conn, dialect, "agent_upload_cleanups")



# ── 迁移清单（只增不改：历史版本永不改写）──────────────────

def m001_agent_memories_domain_id(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "agent_memories", "domain_id", "INTEGER")


def m002_knowledge_sources_status_file_path(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "knowledge_sources", "status", "VARCHAR(32)")
    add_column_if_missing(conn, dialect, "knowledge_sources", "file_path", "VARCHAR(1024)")


def m003_knowledge_tags(conn, dialect: str) -> None:
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "knowledge_tags",
        f"id {pk}, name VARCHAR(64) NOT NULL, color VARCHAR(7) NOT NULL DEFAULT '#3b82f6', "
        "owner_id VARCHAR(64) NOT NULL, created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_knowledge_tags_owner_id", "knowledge_tags", "owner_id")


def m004_knowledge_source_tags(conn, dialect: str) -> None:
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "knowledge_source_tags",
        f"id {pk}, source_id INTEGER NOT NULL, tag_id INTEGER NOT NULL, created_at DATETIME, "
        "UNIQUE(source_id, tag_id)")
    create_index_if_missing(conn, dialect, "ix_knowledge_source_tags_source_id", "knowledge_source_tags", "source_id")
    create_index_if_missing(conn, dialect, "ix_knowledge_source_tags_tag_id", "knowledge_source_tags", "tag_id")


def m005_scheduled_tasks(conn, dialect: str) -> None:
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "scheduled_tasks",
        f"id {pk}, agent_id INTEGER NOT NULL, cron_expr VARCHAR(64) NOT NULL, "
        "capability VARCHAR(128) NOT NULL, enabled BOOLEAN DEFAULT 1, last_run DATETIME, "
        "owner_id VARCHAR(64) NOT NULL, name VARCHAR(128) DEFAULT '', "
        "created_at DATETIME, updated_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_scheduled_tasks_agent_id", "scheduled_tasks", "agent_id")
    create_index_if_missing(conn, dialect, "ix_scheduled_tasks_owner_id", "scheduled_tasks", "owner_id")


def m006_auth_sessions(conn, dialect: str) -> None:
    """P0-1：服务端会话 + PAT 令牌（只存哈希）。"""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "sessions",
        f"id {pk}, token_hash VARCHAR(64) NOT NULL, user_id VARCHAR(64) NOT NULL, "
        "created_at DATETIME, last_seen DATETIME, expires_at DATETIME NOT NULL, "
        "absolute_expires_at DATETIME NOT NULL, ip VARCHAR(64), ua VARCHAR(255), revoked_at DATETIME")
    create_index_if_missing(conn, dialect, "ux_sessions_token_hash", "sessions", "token_hash", unique=True)
    create_index_if_missing(conn, dialect, "ix_sessions_user_id", "sessions", "user_id")

    create_table_if_missing(conn, dialect, "pat_tokens",
        f"id {pk}, name VARCHAR(128) NOT NULL, user_id VARCHAR(64) NOT NULL, "
        "token_hash VARCHAR(64) NOT NULL, scopes_json TEXT, created_at DATETIME, "
        "expires_at DATETIME NOT NULL, last_used_at DATETIME, revoked_at DATETIME")
    create_index_if_missing(conn, dialect, "ux_pat_tokens_token_hash", "pat_tokens", "token_hash", unique=True)
    create_index_if_missing(conn, dialect, "ix_pat_tokens_user_id", "pat_tokens", "user_id")


def _rebuild_scheduler_queue(conn, dialect: str) -> None:
    """把旧 scheduler_queue（agent_id 必填、无租约列）整表重建为新形态。

    旧表在生产路径从未写入过（队列此前只在进程内存里），因此这里只需保住
    可能存在的历史行：老列原样搬过去，新列给默认值。
    """
    cols = _columns(conn, dialect, "scheduler_queue")
    new = "scheduler_queue__p1_7"
    has_created_at = "created_at" in cols
    ph = "%s"
    pk = _pk_clause(dialect)
    cur = conn.cursor()
    cur.execute(f"DROP TABLE IF EXISTS {new}")
    cur.execute(
        f"CREATE TABLE {new} (id {pk}, task_id VARCHAR(128) NOT NULL, label VARCHAR(64), "
        "domain_id INTEGER, agent_id INTEGER, priority INTEGER DEFAULT 50, score FLOAT DEFAULT 0, "
        "status VARCHAR(16) DEFAULT 'queued', enqueued_at DATETIME, started_at DATETIME, "
        "attempts INTEGER DEFAULT 0, lease_owner VARCHAR(128), lease_expires_at DATETIME, "
        "heartbeat_at DATETIME, finished_at DATETIME)"
    )
    cur.execute(
        "SELECT id, task_id, agent_id, priority, score, status, "
        + ("created_at" if has_created_at else "NULL")
        + ", started_at FROM scheduler_queue"
    )
    rows = cur.fetchall()
    for row in rows:
        cur.execute(
            f"INSERT INTO {new} (id, task_id, agent_id, priority, score, status, "
            f"enqueued_at, started_at, attempts) VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, 0)",
            row,
        )
    cur.execute("DROP TABLE scheduler_queue")
    cur.execute(f"ALTER TABLE {new} RENAME TO scheduler_queue")
    for index, column in (
        ("ix_scheduler_queue_task_id", "task_id"),
        ("ix_scheduler_queue_label", "label"),
        ("ix_scheduler_queue_domain_id", "domain_id"),
        ("ix_scheduler_queue_agent_id", "agent_id"),
        ("ix_scheduler_queue_status", "status"),
        ("ix_scheduler_queue_enqueued_at", "enqueued_at"),
    ):
        create_index_if_missing(conn, dialect, index, "scheduler_queue", column)


def m007_cluster_state(conn, dialect: str) -> None:
    """P1-7：队列落库（含租约/心跳）+ 限流/退避/租约/监控偏移四表。"""
    # 1) 队列：老库整表重建（agent_id 必填 → 可空 + 租约列）；新库已由 create_all 建好
    cols = _columns(conn, dialect, "scheduler_queue")
    if cols and "label" not in cols:
        _rebuild_scheduler_queue(conn, dialect)

    # 2) 固定窗口限流
    create_table_if_missing(conn, dialect, "rate_limit_windows",
        "scope VARCHAR(160) PRIMARY KEY, window_start INTEGER NOT NULL DEFAULT 0, "
        "count INTEGER NOT NULL DEFAULT 0, updated_at DATETIME")

    # 3) 调和退避（原进程内 _backoff_state）
    create_table_if_missing(conn, dialect, "reconcile_states",
        "instance_id INTEGER PRIMARY KEY, failures INTEGER NOT NULL DEFAULT 0, "
        "next_retry_at DATETIME, paused INTEGER NOT NULL DEFAULT 0, updated_at DATETIME")

    # 4) 单例循环租约（cron / reconcile / runtime watcher 谁在跑）
    create_table_if_missing(conn, dialect, "cluster_leases",
        "name VARCHAR(64) PRIMARY KEY, owner VARCHAR(128) NOT NULL, "
        "expires_at DATETIME NOT NULL, heartbeat_at DATETIME")

    # 5) runtime.jsonl 已读行数（原进程内 _watched，副本切换不重放）
    create_table_if_missing(conn, dialect, "runtime_watcher_offsets",
        "file_path VARCHAR(512) PRIMARY KEY, line_count INTEGER NOT NULL DEFAULT 0, "
        "updated_at DATETIME")



def m008_alerts_and_queue_merge(conn, dialect: str) -> None:
    """P1-16：告警落表 + 双队列并表。

    - `alerts`：告警从进程内环形 500 条改为落库（重启不丢、可审计、多副本同源）。
    - 并表：`scheduling_queue`（编排实例队列）的存量行搬进 `scheduler_queue`，
      用 `kind='orchestration_instance'` 区分，然后删掉旧表——只保留一张队列。
      旧表在函数里先判存在，重复执行无副作用。
    """
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "alerts",
        f"id VARCHAR(80) PRIMARY KEY, alert_type VARCHAR(32) NOT NULL, "
        "severity VARCHAR(16) NOT NULL, title VARCHAR(255) NOT NULL, message TEXT NOT NULL, "
        "entity_type VARCHAR(32) DEFAULT '', entity_id INTEGER DEFAULT 0, metadata_json TEXT, "
        "timestamp DATETIME, acknowledged INTEGER DEFAULT 0, acknowledged_at DATETIME, "
        "acknowledged_by VARCHAR(64)")
    create_index_if_missing(conn, dialect, "ix_alerts_alert_type", "alerts", "alert_type")
    create_index_if_missing(conn, dialect, "ix_alerts_severity", "alerts", "severity")
    create_index_if_missing(conn, dialect, "ix_alerts_timestamp", "alerts", "timestamp")
    create_index_if_missing(conn, dialect, "ix_alerts_acknowledged", "alerts", "acknowledged")
    create_index_if_missing(conn, dialect, "ix_alerts_entity", "alerts", "entity_type, entity_id")

    # 并表：目标表可能还没建（极老库/裸库先建出来），再补列
    create_table_if_missing(conn, dialect, "scheduler_queue",
        f"id {pk}, task_id VARCHAR(128) NOT NULL, label VARCHAR(64), domain_id INTEGER, "
        "agent_id INTEGER, kind VARCHAR(24) DEFAULT 'agent_task', instance_id INTEGER, "
        "priority INTEGER DEFAULT 50, score FLOAT DEFAULT 0, "
        "status VARCHAR(16) DEFAULT 'queued', enqueued_at DATETIME, started_at DATETIME, "
        "attempts INTEGER DEFAULT 0, lease_owner VARCHAR(128), lease_expires_at DATETIME, "
        "heartbeat_at DATETIME, finished_at DATETIME")
    add_column_if_missing(conn, dialect, "scheduler_queue", "kind", "VARCHAR(24) DEFAULT 'agent_task'")
    add_column_if_missing(conn, dialect, "scheduler_queue", "instance_id", "INTEGER")

    if not _table_exists(conn, dialect, "scheduling_queue"):
        return

    ph = "%s"
    status_map = {
        "queued": "queued",
        "scheduled": "queued",
        "executing": "leased",
        "evicted": "failed",
        "completed": "done",
        "failed": "failed",
    }
    cur = conn.cursor()
    queue_columns = set(_columns(conn, dialect, "scheduler_queue"))
    cur.execute(
        "SELECT id, instance_id, priority, status, enqueued_at FROM scheduling_queue"
    )
    rows = cur.fetchall()
    for row in rows:
        _id, instance_id, priority, status, enqueued_at = row
        columns = ["task_id", "kind", "instance_id", "priority", "status", "enqueued_at"]
        values = [f"instance-{instance_id}-{_id}", "orchestration_instance",
                  instance_id, priority, status_map.get(status, "queued"), enqueued_at]
        # These columns may already exist because init_db runs create_all first,
        # but older scheduler_queue tables receive them in later migrations.
        # Populate present NOT NULL columns without making 008 depend on future schema.
        for column, value in (("score", 0), ("attempts", 0), ("is_leader_task", 0)):
            if column in queue_columns:
                columns.append(column)
                values.append(value)
        placeholders = ", ".join(["%s"] * len(columns))
        cur.execute(
            f"INSERT INTO scheduler_queue ({', '.join(columns)}) VALUES ({placeholders})",
            tuple(values),
        )
    cur.execute("DROP TABLE scheduling_queue")



def m009_collab_layer(conn, dialect: str) -> None:
    """P1-4：任务 / 运行连接 / 订阅 / 收件箱四表（协作层最小集）。"""
    pk = _pk_clause(dialect)

    create_table_if_missing(conn, dialect, "work_items",
        f"id {pk}, title VARCHAR(255) NOT NULL, description TEXT, team_id VARCHAR(64), "
        "creator_id VARCHAR(64) NOT NULL, status VARCHAR(24) DEFAULT 'backlog', "
        "triage_state VARCHAR(16) DEFAULT 'needs_triage', assignee_kind VARCHAR(16), "
        "assignee_id VARCHAR(64), priority INTEGER DEFAULT 50, due_date VARCHAR(32), "
        "parent_id INTEGER, evidence_json TEXT, evidence_warned INTEGER DEFAULT 0, "
        "archived_at DATETIME, created_at DATETIME, updated_at DATETIME")
    for index, cols in (
        ("ix_work_items_creator_id", "creator_id"),
        ("ix_work_items_team_id", "team_id"),
        ("ix_work_items_status", "status"),
        ("ix_work_items_triage_state", "triage_state"),
        ("ix_work_items_assignee_kind", "assignee_kind"),
        ("ix_work_items_assignee_id", "assignee_id"),
        ("ix_work_items_parent_id", "parent_id"),
        ("ix_work_items_created_at", "created_at"),
    ):
        create_index_if_missing(conn, dialect, index, "work_items", cols)

    create_table_if_missing(conn, dialect, "work_item_runs",
        f"id {pk}, work_item_id INTEGER NOT NULL, run_id VARCHAR(80) NOT NULL, "
        "agent_id INTEGER, status VARCHAR(16) DEFAULT 'queued', summary TEXT, "
        "evidence_json TEXT, started_at DATETIME, finished_at DATETIME, created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_work_item_runs_work_item_id", "work_item_runs", "work_item_id")
    create_index_if_missing(conn, dialect, "ix_work_item_runs_run_id", "work_item_runs", "run_id")
    create_index_if_missing(conn, dialect, "ix_work_item_runs_agent_id", "work_item_runs", "agent_id")
    create_index_if_missing(conn, dialect, "ix_work_item_runs_status", "work_item_runs", "status")

    create_table_if_missing(conn, dialect, "work_item_subscriptions",
        f"id {pk}, work_item_id INTEGER NOT NULL, user_id VARCHAR(64) NOT NULL, "
        "source VARCHAR(16) DEFAULT 'creator', unsubscribed INTEGER DEFAULT 0, "
        "created_at DATETIME, UNIQUE(work_item_id, user_id)")
    create_index_if_missing(conn, dialect, "ix_work_item_subscriptions_work_item_id",
                            "work_item_subscriptions", "work_item_id")
    create_index_if_missing(conn, dialect, "ix_work_item_subscriptions_user_id",
                            "work_item_subscriptions", "user_id")

    create_table_if_missing(conn, dialect, "inbox_items",
        f"id {pk}, user_id VARCHAR(64) NOT NULL, work_item_id INTEGER, "
        "event_type VARCHAR(24) DEFAULT 'status', relation VARCHAR(16) DEFAULT 'responsible', "
        "title VARCHAR(255) DEFAULT '', body TEXT, action_required INTEGER DEFAULT 0, "
        "has_failure INTEGER DEFAULT 0, merged_count INTEGER DEFAULT 1, "
        "read_at DATETIME, archived_at DATETIME, "
        "created_at DATETIME, updated_at DATETIME, UNIQUE(user_id, work_item_id)")
    for index, cols in (
        ("ix_inbox_items_user_id", "user_id"),
        ("ix_inbox_items_work_item_id", "work_item_id"),
        ("ix_inbox_items_event_type", "event_type"),
        ("ix_inbox_items_relation", "relation"),
        ("ix_inbox_items_action_required", "action_required"),
        ("ix_inbox_items_has_failure", "has_failure"),
        ("ix_inbox_items_created_at", "created_at"),
    ):
        create_index_if_missing(conn, dialect, index, "inbox_items", cols)



def m010_teams_and_squads(conn, dialect: str) -> None:
    """R5-3/R5-4：Team 与 Squad 两实体 + 五类资产归属列 + leader 任务列。"""
    pk = _pk_clause(dialect)

    create_table_if_missing(conn, dialect, "teams",
        f"id {pk}, slug VARCHAR(32) NOT NULL, name VARCHAR(64) NOT NULL, description TEXT, "
        "owner_user_id VARCHAR(64) NOT NULL, status VARCHAR(16) DEFAULT 'active', "
        "token_soft_limit INTEGER DEFAULT 80000, token_hard_limit INTEGER DEFAULT 100000, "
        "max_agents INTEGER DEFAULT 10, max_workflows INTEGER DEFAULT 5, "
        "max_members INTEGER DEFAULT 20, created_at DATETIME, updated_at DATETIME, "
        "UNIQUE(slug)")
    create_index_if_missing(conn, dialect, "ix_teams_owner_user_id", "teams", "owner_user_id")
    create_index_if_missing(conn, dialect, "ix_teams_status", "teams", "status")

    create_table_if_missing(conn, dialect, "team_members",
        f"id {pk}, team_id INTEGER NOT NULL, user_id VARCHAR(64) NOT NULL, "
        "role VARCHAR(16) DEFAULT 'member', created_at DATETIME, "
        "UNIQUE(team_id, user_id)")
    create_index_if_missing(conn, dialect, "ix_team_members_team_id", "team_members", "team_id")
    create_index_if_missing(conn, dialect, "ix_team_members_user_id", "team_members", "user_id")
    create_index_if_missing(conn, dialect, "ix_team_members_role", "team_members", "role")

    create_table_if_missing(conn, dialect, "squads",
        f"id {pk}, slug VARCHAR(32) NOT NULL, name VARCHAR(64) NOT NULL, "
        "leader_agent_id INTEGER NOT NULL, instructions TEXT, "
        "status VARCHAR(16) DEFAULT 'active', last_evaluated_at DATETIME, "
        "created_at DATETIME, updated_at DATETIME, UNIQUE(slug)")
    create_index_if_missing(conn, dialect, "ix_squads_leader_agent_id", "squads", "leader_agent_id")
    create_index_if_missing(conn, dialect, "ix_squads_status", "squads", "status")

    create_table_if_missing(conn, dialect, "squad_members",
        f"id {pk}, squad_id INTEGER NOT NULL, member_kind VARCHAR(16) DEFAULT 'agent', "
        "member_id VARCHAR(64) NOT NULL, created_at DATETIME, "
        "UNIQUE(squad_id, member_kind, member_id)")
    create_index_if_missing(conn, dialect, "ix_squad_members_squad_id", "squad_members", "squad_id")
    create_index_if_missing(conn, dialect, "ix_squad_members_member_id", "squad_members", "member_id")

    # 首批五类资产：加归属两列（存量默认 personal、team_id 为空 → 零回填）
    for table in ("agents", "workflows", "tools", "knowledge_sources", "domains"):
        add_column_if_missing(conn, dialect, table, "team_id", "INTEGER")
        add_column_if_missing(conn, dialect, table, "owner_kind", "VARCHAR(16) DEFAULT 'personal'")
        create_index_if_missing(conn, dialect, f"ix_{table}_team_id", table, "team_id")

    # 指派小队 → leader 任务标记
    add_column_if_missing(conn, dialect, "work_items", "squad_id", "INTEGER")
    add_column_if_missing(conn, dialect, "work_items", "is_leader_task", "INTEGER DEFAULT 0")
    create_index_if_missing(conn, dialect, "ix_work_items_squad_id", "work_items", "squad_id")
    create_index_if_missing(conn, dialect, "ix_work_items_is_leader_task", "work_items", "is_leader_task")



def m011_trace_spans_observability(conn, dialect: str) -> None:
    """P2-4 前置：trace_spans 补父子链与产端字段（expand-only）。

    旧表把 `instance_id` / `to_agent_id` 设为 NOT NULL，只能装编排实例内的调用；
    绝大多数模型调用（chat / tool）没有实例，于是这张表长期零行。MySQL 不能直接改
    相关列定义，因此整表重建（旧行按列搬，缺失列给默认值）。表此前实测零写入，
    但迁移仍按「保数据」写。
    """
    cols = _columns(conn, dialect, "trace_spans")
    if not cols or "trace_id" in cols:
        return

    new = "trace_spans__p2_4"
    cur = conn.cursor()
    cur.execute(f"DROP TABLE IF EXISTS {new}")
    cur.execute(
        f"CREATE TABLE {new} (id {_pk_clause(dialect)}, trace_id VARCHAR(32), "
        "parent_span_id INTEGER, instance_id INTEGER, from_agent_id INTEGER, "
        "to_agent_id INTEGER, owner_id VARCHAR(64), name VARCHAR(128), "
        "span_kind VARCHAR(16), status VARCHAR(16), duration_ms INTEGER DEFAULT 0, "
        "tokens INTEGER DEFAULT 0, input_hash VARCHAR(64), output_hash VARCHAR(64), "
        "span_type VARCHAR(16), timestamp DATETIME)"
    )
    ph = "%s"
    cur.execute(
        "SELECT id, instance_id, from_agent_id, to_agent_id, duration_ms, tokens, "
        "input_hash, output_hash, span_type, timestamp FROM trace_spans"
    )
    rows = cur.fetchall()
    for row in rows:
        cur.execute(
            f"INSERT INTO {new} (id, instance_id, from_agent_id, to_agent_id, duration_ms, "
            f"tokens, input_hash, output_hash, span_type, timestamp, trace_id, span_kind, status) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, '', 'internal', 'ok')",
            row,
        )
    cur.execute("DROP TABLE trace_spans")
    cur.execute(f"ALTER TABLE {new} RENAME TO trace_spans")
    for index, column in (
        ("ix_trace_spans_trace_id", "trace_id"),
        ("ix_trace_spans_parent_span_id", "parent_span_id"),
        ("ix_trace_spans_instance_id", "instance_id"),
        ("ix_trace_spans_to_agent_id", "to_agent_id"),
        ("ix_trace_spans_owner_id", "owner_id"),
        ("ix_trace_spans_status", "status"),
        ("ix_trace_spans_timestamp", "timestamp"),
    ):
        create_index_if_missing(conn, dialect, index, "trace_spans", column)



def m012_declarative_api(conn, dialect: str) -> None:
    """P2-5：change_log 单账本 + resource_conditions（generation/observedGeneration）。"""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "change_log",
        f"id {pk}, resource_type VARCHAR(32) NOT NULL, resource_id VARCHAR(64), "
        "generation INTEGER DEFAULT 1, actor VARCHAR(64), action VARCHAR(32), "
        "before_hash VARCHAR(64), after_hash VARCHAR(64), payload_json TEXT, created_at DATETIME")
    for index, cols in (
        ("ix_change_log_resource", "resource_type, resource_id"),
        ("ix_change_log_generation", "generation"),
        ("ix_change_log_created_at", "created_at"),
    ):
        create_index_if_missing(conn, dialect, index, "change_log", cols)

    create_table_if_missing(conn, dialect, "resource_conditions",
        f"id {pk}, resource_type VARCHAR(32) NOT NULL, resource_id VARCHAR(64), "
        "condition_type VARCHAR(32) DEFAULT 'Ready', status VARCHAR(8) DEFAULT 'True', "
        "reason VARCHAR(64), message TEXT, generation INTEGER DEFAULT 1, "
        "observed_generation INTEGER DEFAULT 0, last_transition_at DATETIME, "
        "UNIQUE(resource_type, resource_id, condition_type)")
    create_index_if_missing(conn, dialect, "ix_resource_conditions_resource",
                            "resource_conditions", "resource_type, resource_id")



def m017_agent_prompt_fields(conn, dialect: str) -> None:
    """T-05：Agent 人设三件落库（system_prompt / role_def / sop）。"""
    for column in ("system_prompt", "role_def", "sop"):
        add_column_if_missing(conn, dialect, "agents", column, "TEXT")


def m016_domain_attribution_policy(conn, dialect: str) -> None:
    """R8-2 剩余面：域级 accountable 策略表（一域一条；无行 = 现状）。"""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "domain_attribution_policies",
        f"id {pk}, domain_id INTEGER NOT NULL, accountable_kind VARCHAR(16) DEFAULT 'originator', "
        "accountable_ref VARCHAR(64), updated_by VARCHAR(64), updated_at DATETIME, "
        "UNIQUE(domain_id)")
    create_index_if_missing(conn, dialect, "ix_domain_attr_policy_domain",
                            "domain_attribution_policies", "domain_id")


def m015_attribution_columns(conn, dialect: str) -> None:
    """R8-2：任务与运行各加归因双列（originator 只鉴权 / accountable 只审计成本）。

    存量**零回填**：老行两列为空串，表示「历史数据未归因」——不猜、不拿 creator 顶替。
    """
    for table in ("work_items", "work_item_runs"):
        add_column_if_missing(conn, dialect, table, "originator_id", "VARCHAR(64) DEFAULT ''")
        add_column_if_missing(conn, dialect, table, "accountable_id", "VARCHAR(64) DEFAULT ''")
        create_index_if_missing(conn, dialect, f"ix_{table}_originator_id",
                                table, "originator_id")
        create_index_if_missing(conn, dialect, f"ix_{table}_accountable_id",
                                table, "accountable_id")


def m014_rsi_review_and_switches(conn, dialect: str) -> None:
    """R7-4/R7-5/R6-4：记忆补四列（因果前缀 + 防污染）+ 晋升评审账 + 类目开关。"""
    pk = _pk_clause(dialect)
    for column, ddl in (
        ("source_seq", "INTEGER DEFAULT 0"),
        ("cites_seq", "INTEGER DEFAULT 0"),
        ("pollution_flagged", "INTEGER DEFAULT 0"),
        ("post_ingest_scan", "INTEGER DEFAULT 0"),
    ):
        add_column_if_missing(conn, dialect, "memories", column, ddl)

    create_table_if_missing(conn, dialect, "promotion_reviews",
        f"id {pk}, memory_id INTEGER NOT NULL, verdict VARCHAR(16) DEFAULT 'no_entry', "
        "fields_complete INTEGER DEFAULT 0, causal_check INTEGER DEFAULT 1, "
        "pollution_scan INTEGER DEFAULT 0, reviewer VARCHAR(64), note TEXT, "
        "created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_promotion_reviews_memory_id",
                            "promotion_reviews", "memory_id")
    create_index_if_missing(conn, dialect, "ix_promotion_reviews_verdict",
                            "promotion_reviews", "verdict")

    create_table_if_missing(conn, dialect, "rsi_switches",
        "category VARCHAR(16) PRIMARY KEY, enabled INTEGER DEFAULT 1, "
        "updated_by VARCHAR(64), updated_at DATETIME")


def m013_rsi_governance(conn, dialect: str) -> None:
    """R6/R7：记忆四层 / 提案 / 可改面 / 熔断四表。"""
    pk = _pk_clause(dialect)

    create_table_if_missing(conn, dialect, "memories",
        f"id {pk}, layer VARCHAR(4) DEFAULT 'L1', kind VARCHAR(8) DEFAULT 'positive', "
        "scope VARCHAR(16) DEFAULT 'agent', owner_id VARCHAR(64), cue TEXT, lesson TEXT, "
        "evidence_json TEXT, source_ref VARCHAR(256), status VARCHAR(16) DEFAULT 'no_entry', "
        "confounded INTEGER DEFAULT 0, decay_score INTEGER DEFAULT 100, "
        "last_used_at DATETIME, created_at DATETIME")
    for index, col in (
        ("ix_memories_layer", "layer"),
        ("ix_memories_kind", "kind"),
        ("ix_memories_scope", "scope"),
        ("ix_memories_owner_id", "owner_id"),
        ("ix_memories_source_ref", "source_ref"),
        ("ix_memories_status", "status"),
    ):
        create_index_if_missing(conn, dialect, index, "memories", col)

    create_table_if_missing(conn, dialect, "orchestration_proposals",
        f"id {pk}, title VARCHAR(255), dimension VARCHAR(16) DEFAULT 'invariant', "
        "surface_name VARCHAR(64), target VARCHAR(256), status VARCHAR(24) DEFAULT 'generated', "
        "budget_steps INTEGER DEFAULT 10, used_steps INTEGER DEFAULT 0, "
        "budget_tokens INTEGER DEFAULT 20000, used_tokens INTEGER DEFAULT 0, "
        "probe_json TEXT, shadow_json TEXT, judge_model VARCHAR(128), "
        "domain_signoff_json TEXT, approved_by VARCHAR(64), approved_at DATETIME, "
        "created_at DATETIME, updated_at DATETIME")
    for index, col in (
        ("ix_orchestration_proposals_dimension", "dimension"),
        ("ix_orchestration_proposals_surface_name", "surface_name"),
        ("ix_orchestration_proposals_status", "status"),
    ):
        create_index_if_missing(conn, dialect, index, "orchestration_proposals", col)

    create_table_if_missing(conn, dialect, "surface_manifests",
        f"id {pk}, name VARCHAR(64) NOT NULL, allow_edit_json TEXT, owner_id VARCHAR(64), "
        "created_at DATETIME, UNIQUE(name)")
    create_index_if_missing(conn, dialect, "ix_surface_manifests_name",
                            "surface_manifests", "name")

    create_table_if_missing(conn, dialect, "breaker_states",
        "name VARCHAR(32) PRIMARY KEY, status VARCHAR(16) DEFAULT 'closed', "
        "reason VARCHAR(255), counter INTEGER DEFAULT 0, opened_at DATETIME, updated_at DATETIME")



def m018_users_and_audit_tables(conn, dialect: str) -> None:
    """用户档案与审计日志表化（裁定⑦：MySQL 为权威档，文件态退化为导入源/兜底）。

    口令只存哈希；`project_ids`/`custom_permissions` 用 TEXT 存 JSON 数组，读侧自行解析。
    """
    create_table_if_missing(conn, dialect, "app_users",
        "id VARCHAR(64) PRIMARY KEY, name VARCHAR(128), role VARCHAR(16) DEFAULT 'member', "
        "password_hash VARCHAR(512), must_change_password BOOLEAN DEFAULT 0, "
        "project_ids TEXT, custom_permissions TEXT, active BOOLEAN DEFAULT 1, "
        "created_at VARCHAR(32), updated_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_app_users_role", "app_users", "role")

    create_table_if_missing(conn, dialect, "audit_log",
        f"id {_pk_clause(dialect)}, timestamp VARCHAR(32), user_id VARCHAR(64), "
        "user_name VARCHAR(128), action VARCHAR(64), target TEXT, target_type VARCHAR(64), "
        "detail TEXT, ip VARCHAR(64), result VARCHAR(16) DEFAULT 'success'")
    create_index_if_missing(conn, dialect, "ix_audit_log_timestamp", "audit_log", "timestamp")
    create_index_if_missing(conn, dialect, "ix_audit_log_user", "audit_log", "user_id")
    create_index_if_missing(conn, dialect, "ix_audit_log_action", "audit_log", "action")



def m019_runtime_registry(conn, dialect: str) -> None:
    """运行时发现注册表（v22 · §6.28）：daemon 上报的「机器 × CLI × 协议族」。

    - 唯一键 `(machine_id, cli, protocol_family)` → daemon 重启只更新不新建（AC-1）
    - `models` / `capabilities` 用 TEXT 存 JSON 数组：不依赖方言 JSON 类型，读侧自解析（D6/D7）
    - **不落 status 列**：online/offline 由 `last_seen` 在读侧现算（D5）
    - 不存任何凭据字段：账号 / OAuth / Key 留成员本机（AC-7）
    """
    create_table_if_missing(conn, dialect, "runtime_registry",
        f"id {_pk_clause(dialect)}, machine_id VARCHAR(64) NOT NULL, machine_name VARCHAR(128), "
        "cli VARCHAR(32) NOT NULL, protocol_family VARCHAR(16) NOT NULL DEFAULT 'exec', "
        "binary_path VARCHAR(512), source_file VARCHAR(64), version VARCHAR(64), "
        "models TEXT, models_error VARCHAR(200), capabilities TEXT, "
        "owner_id VARCHAR(64) NOT NULL, visibility VARCHAR(16) DEFAULT 'private', "
        "last_seen DATETIME, created_at DATETIME, updated_at DATETIME, "
        "UNIQUE(machine_id, cli, protocol_family)")
    create_index_if_missing(conn, dialect, "ix_runtime_registry_owner",
                            "runtime_registry", "owner_id")
    create_index_if_missing(conn, dialect, "ix_runtime_registry_last_seen",
                            "runtime_registry", "last_seen")


def m020_tool_skill_files(conn, dialect: str) -> None:
    """工具库的**多文件技能包**（v23 · multica 迁移）：`files_json` = [{path, content}] 的 JSON 文本。

    为什么用 TEXT 存 JSON：`m019` 已定「读侧自解析」，技能包不依赖 MySQL JSON 类型。
    只给 `tools` 加列，不新建表：技能 = `tools.type='skill'` 的一种，文件是它的附属内容。
    """
    add_column_if_missing(conn, dialect, "tools", "files_json", "TEXT")


def m021_tool_skill_files_longtext(conn, dialect: str) -> None:
    """把 `tools.files_json` 从 TEXT(64KB) 拓宽到 MEDIUMTEXT(16MB)（MySQL）。

    为什么需要：多文件技能包会超过 64KB——multica 现网实测有技能「正文 + 12 个文件」序列化后
    >86KB，TEXT 列直接 `Data too long for column 'files_json'`（真库撞到过）。
    已是 mediumtext/longtext 时幂等跳过。
    """
    if "files_json" not in _columns(conn, dialect, "tools"):
        return
    cur = conn.cursor()
    cur.execute("SELECT data_type FROM information_schema.columns "
                "WHERE table_schema=DATABASE() AND table_name='tools' AND column_name='files_json'")
    row = cur.fetchone()
    if not row or (row[0] or "").lower() in ("mediumtext", "longtext"):
        return
    cur.execute("ALTER TABLE tools MODIFY COLUMN files_json MEDIUMTEXT")


def m022_tool_config_and_squad_role(conn, dialect: str) -> None:
    """工具通用 config（multica `skill.config`）+ 小队成员角色（multica `squad_member.role`）。

    - `tools.config_json`：TEXT 存 JSON（与 019/020 同口径，方言无关）；
    - `squad_members.role`：'' = 未标注（multica 有 member / leader / expert-reviewer 三种）。
    """
    add_column_if_missing(conn, dialect, "tools", "config_json", "TEXT")
    add_column_if_missing(conn, dialect, "squad_members", "role", "VARCHAR(32) DEFAULT ''")


def m023_agent_extra_fields(conn, dialect: str) -> None:
    """Agent 的迁移补齐字段（multica `agent` 表里有、agentflow 原来没有的列）。

    `avatar_url` 是 multica 的 `emoji:🧠` 形态（本机 38 个 Agent 全部有值）；
    其余是 opaque 配置块，用 TEXT 存 JSON 文本（不依赖方言 JSON 类型）。
    """
    for column, ddl in (
        ("avatar_url", "VARCHAR(512)"),
        ("custom_env", "TEXT"),
        ("custom_args", "TEXT"),
        ("mcp_config", "TEXT"),
        ("thinking_level", "VARCHAR(16)"),
        ("service_tier", "VARCHAR(16)"),
        ("composio_toolkit_allowlist", "TEXT"),
    ):
        add_column_if_missing(conn, dialect, "agents", column, ddl)


def m024_agent_tools(conn, dialect: str) -> None:
    """Agent ↔ 工具/技能 关联表（multica `agent_skill` 的落点）。

    agentflow 此前没有这层关系：技能只能躺在工具库里，挂不到具体 Agent 上。
    唯一键 `(agent_id, tool_id)`：重复绑定幂等，不产生重复行。
    """
    create_table_if_missing(conn, dialect, "agent_tools",
        f"id {_pk_clause(dialect)}, agent_id INT NOT NULL, tool_id INT NOT NULL, "
        "created_at DATETIME, UNIQUE(agent_id, tool_id)")
    create_index_if_missing(conn, dialect, "ix_agent_tools_agent", "agent_tools", "agent_id")
    create_index_if_missing(conn, dialect, "ix_agent_tools_tool", "agent_tools", "tool_id")


def m019_decision_and_finetune(conn, dialect: str) -> None:
    """决策模型登记 + 微调批次表（P4：小模型决策面）。

    只加不删；bindings 用 TEXT 存 JSON 数组（方言无关）；健康态默认 `unprobed`——没探测过不写 healthy。
    """
    create_table_if_missing(conn, dialect, "decision_models",
        f"id {_pk_clause(dialect)}, owner_id VARCHAR(64) NOT NULL, name VARCHAR(128) NOT NULL, "
        "track VARCHAR(16) DEFAULT 'local', kind VARCHAR(64), health VARCHAR(16) DEFAULT 'unprobed', "
        "latency_p95_ms INTEGER, threshold FLOAT DEFAULT 0.6, escalated INTEGER DEFAULT 0, "
        "fallback INTEGER DEFAULT 0, bindings TEXT, enabled BOOLEAN DEFAULT 1, "
        "created_at DATETIME, updated_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_decision_models_owner", "decision_models", "owner_id")

    create_table_if_missing(conn, dialect, "finetune_batches",
        f"id {_pk_clause(dialect)}, owner_id VARCHAR(64) NOT NULL, task_name VARCHAR(128) NOT NULL, "
        "base_model VARCHAR(128), data_sessions INTEGER DEFAULT 0, data_memories INTEGER DEFAULT 0, "
        "fingerprint VARCHAR(64), engine VARCHAR(128), hw_ok BOOLEAN DEFAULT 0, "
        "status VARCHAR(24) DEFAULT 'draft', acc FLOAT, ece FLOAT, agree FLOAT, "
        "gate_verdict VARCHAR(16) DEFAULT 'blocked', gate_reason TEXT, created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_finetune_batches_owner", "finetune_batches", "owner_id")


def m025_automations_center(conn, dialect: str) -> None:
    """自动化中心四表（P3-1，原型 automations.html 九节）。

    为什么是 025 而不是 020：020/021…024 已被 v23 multica 迁移占用，账本按 version 字符串
    判重，重号会静默顶掉已有迁移（pending 判的是集合成员），所以取下一个空号。

    为什么拆四张表：⑨ 的「一个自动化 = 三段构成」要求 Runbook / 负责人 / 触发器分开存
    （改一段不覆盖另两段），⑥ 的「两级账本」要求运行史与投递记录分开记
    （跑了什么 ⟂ 外面投了什么），混一张表就没法分账。
    `runbook` / `event_filter` 用 TEXT 存 JSON：读侧自行解析，不依赖 MySQL JSON 类型。
    """
    create_table_if_missing(conn, dialect, "automations",
        f"id {_pk_clause(dialect)}, owner_id VARCHAR(64) NOT NULL, name VARCHAR(128) NOT NULL, "
        "runbook TEXT, owner_track VARCHAR(16) DEFAULT 'agent', owner_id_ref VARCHAR(64) DEFAULT '', "
        "exec_mode VARCHAR(16) DEFAULT 'run_only', status VARCHAR(16) DEFAULT 'enabled', "
        "enabled BOOLEAN DEFAULT 1, breaker_open BOOLEAN DEFAULT 0, breaker_reason TEXT, "
        "paused_reason TEXT, spec_version INTEGER DEFAULT 1, "
        "created_at DATETIME, updated_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_automations_owner", "automations", "owner_id")

    create_table_if_missing(conn, dialect, "automation_triggers",
        f"id {_pk_clause(dialect)}, automation_id INT NOT NULL, kind VARCHAR(16) DEFAULT 'schedule', "
        "cron VARCHAR(64), timezone VARCHAR(64) DEFAULT 'Asia/Shanghai', "
        "secret VARCHAR(128), secret_preview VARCHAR(64), event_filter TEXT, "
        "payload_limit INTEGER DEFAULT 65536, enabled BOOLEAN DEFAULT 1, created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_automation_triggers_auto",
                            "automation_triggers", "automation_id")
    # webhook 投递要按 token 反查触发器：唯一索引把「一个 token 两行」挡在建表这层
    create_index_if_missing(conn, dialect, "ix_automation_triggers_secret",
                            "automation_triggers", "secret", unique=True)

    create_table_if_missing(conn, dialect, "automation_runs",
        f"id {_pk_clause(dialect)}, automation_id INT NOT NULL, trigger_id INT, "
        "status VARCHAR(16) DEFAULT 'queued', summary TEXT, error TEXT, error_kind VARCHAR(16), "
        "spec_version INTEGER DEFAULT 1, started_at DATETIME, finished_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_automation_runs_auto",
                            "automation_runs", "automation_id")

    create_table_if_missing(conn, dialect, "automation_deliveries",
        f"id {_pk_clause(dialect)}, automation_id INT NOT NULL, trigger_id INT, "
        "external_id VARCHAR(128), event VARCHAR(128), payload_bytes INTEGER DEFAULT 0, "
        "status VARCHAR(16) DEFAULT 'accepted', response_code INTEGER DEFAULT 200, "
        "dedup_key VARCHAR(128), error TEXT, replayed_from INT, received_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_automation_deliveries_auto",
                            "automation_deliveries", "automation_id")


def m026_memory_dimensions_and_manifests(conn, dialect: str) -> None:
    """D1/D2/D3：记忆表的两个正交维度补齐 + 可改面声明对象补结构字段。

    D1（记忆表三处枚举）：设计 §3.3 要求「层级 + **内容域**（与层级正交）+ **生命周期**」三件事，
    代码只落了层级，且把**晋升状态**占用了 `status` 列。裁定（v24-doc-refresh RULINGS）：
    两个维度都要有，**列名以不破坏既有 API/UI 契约为约束**——
    - `status` **保持晋升状态**语义（`GET /api/rsi/memories?status=` 与前端 `MEMORY_STATUSES` 是已发布契约）
    - 新增 `life_status` 承载**生命周期**（active / revoked / stale-flagged）
    - 新增 `domain` 承载**内容域**（semantic / procedural / preference / instruction / rule），与层级正交
    D2：补 `content` / `confidence` / `quarantine_until`（静置期时间列）/ 来源链**真外键**两列。
    D3：`surface_manifests` 补设计要求的四个结构字段（本档称「非表」，代码已建表 → 补字段而非拆表）。
    """
    # ── memories ──
    add_column_if_missing(conn, dialect, "memories", "domain", "VARCHAR(32) NOT NULL DEFAULT 'semantic'")
    add_column_if_missing(conn, dialect, "memories", "life_status", "VARCHAR(16) NOT NULL DEFAULT 'active'")
    add_column_if_missing(conn, dialect, "memories", "content", "TEXT")
    add_column_if_missing(conn, dialect, "memories", "confidence", "FLOAT")
    add_column_if_missing(conn, dialect, "memories", "quarantine_until", "DATETIME")
    # 来源链真外键：设计要求「来源 run / 会话 id」。旧列 source_ref 保留兼容（外部引用/历史行）。
    add_column_if_missing(conn, dialect, "memories", "source_run_id", "INTEGER")
    add_column_if_missing(conn, dialect, "memories", "source_conversation_id", "INTEGER")
    # MySQL 静默忽略 inline REFERENCES，必须显式补表级约束。
    add_fk_if_missing(conn, "memories", "fk_memories_source_run",
                      "FOREIGN KEY (source_run_id) REFERENCES work_item_runs(id)")
    add_fk_if_missing(conn, "memories", "fk_memories_source_conversation",
                      "FOREIGN KEY (source_conversation_id) REFERENCES conversations(id)")
    for index, col in (
        ("ix_memories_domain", "domain"),
        ("ix_memories_life_status", "life_status"),
        ("ix_memories_source_run_id", "source_run_id"),
        ("ix_memories_source_conversation_id", "source_conversation_id"),
    ):
        create_index_if_missing(conn, dialect, index, "memories", col)

    # ── surface_manifests（可改面声明对象的四个结构字段）──
    add_column_if_missing(conn, dialect, "surface_manifests", "path_pattern", "VARCHAR(512)")
    add_column_if_missing(conn, dialect, "surface_manifests", "cap_bytes", "INTEGER")
    add_column_if_missing(conn, dialect, "surface_manifests", "structure_rules", "TEXT")
    add_column_if_missing(conn, dialect, "surface_manifests", "exclusions", "TEXT")


def _fk_exists(conn, table: str, name: str) -> bool:
    """查 MySQL 表级外键约束是否存在。"""
    cur = conn.cursor()
    cur.execute("SELECT constraint_name FROM information_schema.table_constraints "
                "WHERE constraint_schema=DATABASE() AND table_name=%s AND constraint_name=%s",
                (table, name))
    return cur.fetchone() is not None


def _fk_names_for_columns(conn, table: str, columns: Iterable[str]) -> list[str]:
    wanted = set(columns)
    cur = conn.cursor()
    cur.execute("SELECT constraint_name, column_name, ordinal_position "
                "FROM information_schema.key_column_usage "
                "WHERE constraint_schema=DATABASE() AND table_name=%s "
                "AND referenced_table_name IS NOT NULL "
                "ORDER BY constraint_name, ordinal_position", (table,))
    grouped: dict[str, list[str]] = {}
    for name, column, _ordinal in cur.fetchall():
        grouped.setdefault(name, []).append(column)
    return [name for name, local_columns in grouped.items()
            if set(local_columns).issubset(wanted)]


def _fk_ddl_exists(conn, table: str, ddl: str) -> bool:
    match = re.match(
        r"\s*FOREIGN\s+KEY\s*\(([^)]+)\)\s*REFERENCES\s+`?([\w]+)`?\s*\(([^)]+)\)",
        ddl, flags=re.IGNORECASE,
    )
    if not match:
        raise ValueError("外键 DDL 必须包含 FOREIGN KEY (...) REFERENCES table (...)")
    expected_columns = tuple(part.strip().strip("`") for part in match.group(1).split(","))
    expected_table = match.group(2)
    expected_references = tuple(part.strip().strip("`") for part in match.group(3).split(","))
    cur = conn.cursor()
    cur.execute("SELECT constraint_name, column_name, referenced_table_name, "
                "referenced_column_name, ordinal_position "
                "FROM information_schema.key_column_usage "
                "WHERE constraint_schema=DATABASE() AND table_name=%s "
                "AND referenced_table_name IS NOT NULL "
                "ORDER BY constraint_name, ordinal_position", (table,))
    grouped: dict[str, list[tuple[str, str, str]]] = {}
    for name, column, ref_table, ref_column, _ordinal in cur.fetchall():
        grouped.setdefault(name, []).append((column, ref_table, ref_column))
    expected = tuple(zip(expected_columns, (expected_table,) * len(expected_columns),
                         expected_references))
    return any(tuple(rows) == expected for rows in grouped.values())


def add_fk_if_missing(conn, table: str, name: str, ddl: str) -> bool:
    """添加 MySQL 表级外键约束。

    背景（v24 代码批真库首跑抓出）：MySQL **静默忽略** inline `ADD COLUMN ... REFERENCES`
    ——「day-1 真外键」在权威档必须用表级约束补实，否则只是名义外键。
    """
    if _fk_exists(conn, table, name) or _fk_ddl_exists(conn, table, ddl):
        return False
    conn.cursor().execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} {ddl}")
    return True


def drop_index_if_exists(conn, dialect: str, index: str, table: str | None = None) -> bool:
    """删索引（幂等）。MySQL 的 DROP INDEX 语法要带 ON <table>。"""
    if not _index_exists(conn, dialect, index, table or ""):
        return False
    conn.cursor().execute(f"DROP INDEX {index} ON {table}")
    return True


def _drop_fk_if_exists(conn, dialect: str, table: str, constraint: str) -> bool:
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, table):
        return False
    cur = conn.cursor()
    cur.execute("SELECT constraint_name FROM information_schema.table_constraints "
                "WHERE constraint_schema=DATABASE() AND table_name=%s "
                "AND constraint_name=%s AND constraint_type='FOREIGN KEY'",
                (table, constraint))
    if cur.fetchone() is None:
        return False
    cur.execute(f"ALTER TABLE `{table}` DROP FOREIGN KEY `{constraint}`")
    return True


def m027_improvement_proposals_rename(conn, dialect: str) -> None:
    """D4：提案表名统一 + 补齐设计 §3.3 的五个字段。

    设计 §3.3 的表名是 `improvement_proposals`，代码里是 `orchestration_proposals`——
    **一条口径只活在一个地方**，表名必须统一（这里统一到设计侧的名字）。

    同时补设计的五个列（`proposal_diff` / `probe_pack` / `seed` / `blind_rank` /
    `fell_back`）：原先证据包只落在一个 `probe_json` 单串里，**不可按字段查询**。
    维度取值保留代码的可读写法 `invariant` / `domain`（与设计的 `INV` / `DOM` 等价），
    不为字面改数据——等价映射写进设计口径。

    兼容两条路径：
    - 老库（表名是旧的）→ 重命名 + 加列 + 迁索引；
    - 新库（`create_all` 已按 ORM 建出新表名，旧表被历史迁移 013 建出来且为空）→ 搬空表后删旧表。
    """
    old, new = "orchestration_proposals", "improvement_proposals"
    has_old, has_new = _table_exists(conn, dialect, old), _table_exists(conn, dialect, new)
    if has_old and not has_new:
        conn.cursor().execute(f"ALTER TABLE {old} RENAME TO {new}")
    elif has_old and has_new:
        # 新表由 create_all 建：ORM 每个非 Optional 的 `Mapped[X]` 都在 MySQL 落成
        # NOT NULL，而 `default=` 是**客户端默认**（SQLAlchemy 插入时代填，裸 SQL
        # INSERT…SELECT 带不上）——搬旧行即 1364。v24 真库首跑连抓两件
        # （proposal_diff/probe_pack → fell_back），证明逐列点修必漏第三件，
        # 这里**族级止住**：凡「新表有、旧表无、NOT NULL 且无库级默认」的列，
        # 一律先放可空再搬行（ORM 写入恒给值，放可空只是迁移容纳；旧行该列得 NULL，
        # 读取侧 `bool(None)=False` / `json.loads(None or "[]")` 已容）。
        old_cols = _columns(conn, dialect, old)
        new_cols = _columns(conn, dialect, new)
        cur = conn.cursor()
        cur.execute("SELECT column_name, column_type, is_nullable, column_default "
                    "FROM information_schema.columns "
                    "WHERE table_schema=DATABASE() AND table_name=%s", (new,))
        for col, ctype, nullable, dflt in cur.fetchall():
            if col == "id" or col in old_cols:
                continue
            if str(nullable).upper() == "NO" and dflt is None:
                cur.execute(f"ALTER TABLE {new} MODIFY {col} {ctype} NULL")
        # 搬行**带 id**（引用一致性：probe_evidence.proposal_id 指向这些 id）
        shared = [c for c in old_cols if c in new_cols and c != "id"]
        if shared:
            cols_sql = "id, " + ", ".join(shared)
            conn.cursor().execute(
                f"INSERT INTO {new} ({cols_sql}) SELECT id, {', '.join(shared)} FROM {old} "
                f"WHERE id NOT IN (SELECT id FROM {new})"
            )
        conn.cursor().execute(f"DROP TABLE {old}")
    # 五个设计列
    add_column_if_missing(conn, dialect, new, "proposal_diff", "TEXT")
    add_column_if_missing(conn, dialect, new, "probe_pack", "TEXT")
    add_column_if_missing(conn, dialect, new, "seed", "INTEGER")
    add_column_if_missing(conn, dialect, new, "blind_rank", "INTEGER")
    add_column_if_missing(conn, dialect, new, "fell_back", "INTEGER DEFAULT 0")
    # 索引：老名换新名，建新索引后删除旧索引。
    # 重命名后老索引挂在**新表**上（表名变了、索引名没变），所以按新表去删。
    for col in ("dimension", "surface_name", "status"):
        create_index_if_missing(conn, dialect, f"ix_improvement_proposals_{col}", new, col)
        drop_index_if_exists(conn, dialect, f"ix_orchestration_proposals_{col}", new)


def m028_governance_ledgers(conn, dialect: str) -> None:
    """D5：三张治理账表——探针证据包 / 作业预算账 / 规则版本账。

    设计 §3.3 与 §6.30 C/E/I：
    - `probe_evidence`：探针证据包（盲评位次 + 证据三件套 diff/trajectory/produced +
      原始资料 source_ref + `evidence` ∈ {trajectory, deliverable} + `similarity_mean`
      两两行级 Jaccard 均值，塌缩探测输入）。**全表无打分级字段**——把差异摆成布局
      交给模型读，**代码不写打分器**。
    - `exec_ledgers`：作业预算账（恒等式断言**事前写死**：批形状 k base + 2k 候选 +
      k 终身，参数由预算帽生成器定 → expected_*；actual_* 是实际发生；
      `budget_error` 预算偏差；`dup_label` 等式不符或标签重复=**批次失败**，不是事后账单；
      `fp_mark` / `cache_digest` 执行指纹幂等：不同配置绝不复用旧证据、配置漂移拒续跑）。
    - `rule_versions`：规则版本**不可变行账**（每版一行快照 + 理由 + 创建人）。
      运行史每行带 `spec_version`；界面显示 v1…vN + 版本 diff 只读 +「为何停用」可查；
      **不删被引用中的旧快照**（时间线要能复盘当时的规则）。
    """
    pk = _pk_clause(dialect)

    create_table_if_missing(conn, dialect, "probe_evidence",
        f"id {pk}, proposal_id INTEGER NOT NULL, label VARCHAR(64), "
        "diff_ref VARCHAR(512), trajectory_ref VARCHAR(512), produced_ref VARCHAR(512), "
        "source_ref VARCHAR(256), evidence VARCHAR(16) DEFAULT 'trajectory', "
        "similarity_mean FLOAT, created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_probe_evidence_proposal_id",
                            "probe_evidence", "proposal_id")

    create_table_if_missing(conn, dialect, "exec_ledgers",
        f"id {pk}, scope VARCHAR(256) NOT NULL, "
        "expected_rollouts INTEGER DEFAULT 0, expected_sessions INTEGER DEFAULT 0, "
        "actual_rollouts INTEGER DEFAULT 0, actual_sessions INTEGER DEFAULT 0, "
        "budget_error FLOAT, dup_label VARCHAR(256), fp_mark VARCHAR(128), "
        "cache_digest VARCHAR(128), created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_exec_ledgers_scope", "exec_ledgers", "scope")

    create_table_if_missing(conn, dialect, "rule_versions",
        f"id {pk}, automation_id INTEGER NOT NULL, version INTEGER NOT NULL, "
        "spec_json TEXT, reason VARCHAR(512), created_by VARCHAR(64), created_at DATETIME, "
        "UNIQUE(automation_id, version)")
    create_index_if_missing(conn, dialect, "ix_rule_versions_automation_id",
                            "rule_versions", "automation_id")


def m029_automation_kind_and_keys(conn, dialect: str) -> None:
    """D6/D7：自动化触发器加 `api` 型 · 投递账两键分开记账 · 自动化加小队引用列。

    - D6：`automation_triggers.kind` ∈ {schedule, webhook, **api**}——api 型是我方自扩展通道，
      设计明写「收口成本限定在 kind 枚举一处」（列本身是 VARCHAR，无需改 schema，只放开取值）。
    - D6：`webhook_deliveries`（代码表名 `automation_deliveries`）**两键分开记账**：
      `idem_key`（通用 Idempotency-Key）与 `delivery_key`（GitHub X-GitHub-Delivery）
      各一列——**不能合成一个键**（合成 = 一方来键会吃掉另一方的投递）。
      旧的 `dedup_key` 列保留兼容，新写入不再依赖它。
    - D7：不另加引用列——`owner_track="squad" + owner_id_ref` 就是存在指向（两轨负责人），
      级联查询沿它走（`disable_for_squad`）。本迁移只补两键列。
    """
    add_column_if_missing(conn, dialect, "automation_deliveries", "idem_key",
                          "VARCHAR(128)")
    add_column_if_missing(conn, dialect, "automation_deliveries", "delivery_key",
                          "VARCHAR(128)")
    for index, col in (
        ("ix_automation_deliveries_idem_key", "idem_key"),
        ("ix_automation_deliveries_delivery_key", "delivery_key"),
    ):
        create_index_if_missing(conn, dialect, index, "automation_deliveries", col)


def m030_golden_sets(conn, dialect: str) -> None:
    """D10：金标集实体表——「冻结金标 + 异厂系 judge」从**调用方自报布尔**升级为**平台按实体校验**。

    设计 R7-1 终身门：影子重放必须用**冻结的金标**、judge 必须**异厂**。
    现状是 `golden_set_frozen`/`cross_vendor` 两个入参布尔（`rsi_api.py:229-230`），
    平台不校验——等于门禁可被自报绕过。本迁移落实体：
    - `golden_sets`：金标集（cases_json）+ `frozen`（冻结由管理员动作置位，记 frozen_at/by）
      + `produced_by`（金标产出厂牌——异厂判定基准：judge 厂牌 == produced_by ⇒ 拒绝，fail-closed）
      + `eval_mark`（内容指纹：防污染闸的比对物，`rsi_service._pollution_scan` 之外的结构面）。
    """
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "golden_sets",
        f"id {pk}, name VARCHAR(128) NOT NULL, kind VARCHAR(32) DEFAULT 'eval_set', "
        "cases_json TEXT NOT NULL, produced_by VARCHAR(64) DEFAULT '', "
        "frozen BOOLEAN DEFAULT 0, frozen_at DATETIME, frozen_by VARCHAR(64) DEFAULT '', "
        "eval_mark VARCHAR(128) DEFAULT '', owner_id VARCHAR(64) DEFAULT '', "
        "created_at DATETIME, UNIQUE(name)")
    create_index_if_missing(conn, dialect, "ix_golden_sets_name", "golden_sets", "name")


def m031_rsi_switch_reason(conn, dialect: str) -> None:
    """D11：`rsi_switches` 补「操作必填原因」——设计 §3.3/§6.30 E 的状态转换层纪律。

    停用类目是「必须人批」的动作：原因进列、进审计，不靠提示词（CLAUDE.md 纪律）。
    （「四类目 + 全局一行」的全局行本轮仍挂账：前端已按「无总闸端点、逐类目」如实呈现，
    全局行改动面涉及前端聚合语义，另行批次收口。）
    """
    add_column_if_missing(conn, dialect, "rsi_switches", "last_reason", "VARCHAR(512)")
    add_column_if_missing(conn, dialect, "rsi_switches", "last_actor", "VARCHAR(64)")


def m032_rsi_global_switch(conn, dialect: str) -> None:
    """R25-7（人工裁定 · v25）：rsi_switches「四类目 + 全局」的**全局总闸行落表**。

    `category='global'` 一行；off 时短路一切类目（服务层 `assert_category_running`
    先查总闸，见 v25 治理批接线）。初值 enabled=1——总闸默认开 = 现状零行为变化。
    """
    if not _table_exists(conn, dialect, "rsi_switches"):
        return
    cur = conn.cursor()
    cur.execute("SELECT category FROM rsi_switches WHERE category = 'global'")
    if cur.fetchone() is not None:
        return
    ph = "%s"
    cur.execute(
        "INSERT INTO rsi_switches (category, enabled, updated_by, last_reason, last_actor, updated_at) "
        f"VALUES ({ph}, 1, {ph}, {ph}, {ph}, {ph})",
        ("global", "migration", "全局总闸初始插入（v25 R25-7 落表）", "system",
         _db_datetime(utcnow(), dialect)),
    )


def m033_squad_shape(conn, dialect: str) -> None:
    """R25-11（C 组 · 主档 html:1306）：squad 表族列形态补。

    - `squads.avatar_url`：主档有、代码缺 → 补列（NOT NULL DEFAULT ''，L-014 纪律）。
    - `squad_members.created_by`：入池动作留痕列（历史行 '' = 无主，不回填伪造）。
    - leader **真外键**：列名 leader_agent_id 保留（v21/v23 行注已认账，不做破坏性
      rename），MySQL 补表级 `fk_squads_leader_agent`（ON DELETE RESTRICT）。
    """
    add_column_if_missing(conn, dialect, "squads", "avatar_url",
                          "VARCHAR(256) NOT NULL DEFAULT ''")
    add_column_if_missing(conn, dialect, "squad_members", "created_by",
                          "VARCHAR(64) NOT NULL DEFAULT ''")
    if _table_exists(conn, dialect, "agents"):
        add_fk_if_missing(conn, "squads", "fk_squads_leader_agent",
                          "FOREIGN KEY (leader_agent_id) REFERENCES agents(id) ON DELETE RESTRICT")


def m034_queue_shape(conn, dialect: str) -> None:
    """R25-11（C 组 · 主档 html:1307「任务队列扩列设计注」）：七列全补。

    trigger_comment_id / coalesced_comment_ids / handoff_note / fire_at（v21 行注认缺
    的四列）+ is_leader_task / squad_id / workflow_id（同注的其余设计列）。
    全部可空或带库级默认（MySQL 严格语义）。**写路径只接真实存在的投喂点**——
    coalesce 收据依赖评论表（代码暂无、主档 §3.3 未列，缺口挂 RULINGS 残项），
    本迁移先行落列，不造数。
    """
    for column, ddl in (
        ("trigger_comment_id", "INTEGER NULL"),
        ("coalesced_comment_ids", "TEXT NULL"),
        ("handoff_note", "TEXT NULL"),
        ("fire_at", "DATETIME NULL"),
        ("is_leader_task", "INTEGER NOT NULL DEFAULT 0"),
        ("squad_id", "INTEGER NULL"),
        ("workflow_id", "INTEGER NULL"),
    ):
        add_column_if_missing(conn, dialect, "scheduler_queue", column, ddl)
    create_index_if_missing(conn, dialect, "ix_scheduler_queue_squad_id",
                            "scheduler_queue", "squad_id")
    create_index_if_missing(conn, dialect, "ix_scheduler_queue_workflow_id",
                            "scheduler_queue", "workflow_id")


def m035_automation_shape(conn, dialect: str) -> None:
    """R25-11（C 组 · 主档 html:1308/:1311）：automations 三列 + trigger 签名密钥列。

    - `concurrency_policy` ∈ {skip, queue, replace}，默认 queue（=现状行为，不擅改语义）。
    - `issue_title_template`：产任务标题模板（'' = 用默认标题）。
    - `created_by`：创建人留痕（与 owner_id 归属人分开，沿 R8-2 归因纪律）。
    - `automation_triggers.signing_secret`：v25-R25-5 HMAC 双通道的前置列
      （'' = 未启用签名；校验逻辑在治理批，本迁移只落列）。
    """
    add_column_if_missing(conn, dialect, "automations", "concurrency_policy",
                          "VARCHAR(16) NOT NULL DEFAULT 'queue'")
    add_column_if_missing(conn, dialect, "automations", "issue_title_template",
                          "VARCHAR(256) NOT NULL DEFAULT ''")
    add_column_if_missing(conn, dialect, "automations", "created_by",
                          "VARCHAR(64) NOT NULL DEFAULT ''")
    add_column_if_missing(conn, dialect, "automation_triggers", "signing_secret",
                          "VARCHAR(128) NOT NULL DEFAULT ''")


def m036_collab_receipts(conn, dialect: str) -> None:
    """R25-11（C 组 · 主档 html:1313）：提及收据表 + 订阅泛化列。

    - `mention_targets`：「谁被叫醒」收据面（计划 vs 收据分账 §6.0 ⑪）。
      `comment_id` 为普通列非外键——代码无评论表（缺口如实挂账，不凭空造引用目标）。
    - `work_item_subscriptions` 补 subject_type / subscriber_type 泛化列（默认
      task / member = 现状语义）。**旧 UNIQUE(work_item_id,user_id) 保留不删**
      （expand-only）——「按来源多行」需表重建，如实挂残项。
    """
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "mention_targets",
        f"id {pk}, comment_id INTEGER, mentioned_type VARCHAR(16) DEFAULT 'member', "
        "mentioned_id VARCHAR(64) DEFAULT '', route_kind VARCHAR(32) DEFAULT 'explicit', "
        "will_wake INTEGER DEFAULT 0, skip_reason VARCHAR(256), created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_mention_targets_comment_id",
                            "mention_targets", "comment_id")
    create_index_if_missing(conn, dialect, "ix_mention_targets_mentioned_id",
                            "mention_targets", "mentioned_id")
    add_column_if_missing(conn, dialect, "work_item_subscriptions", "subject_type",
                          "VARCHAR(16) NOT NULL DEFAULT 'task'")
    add_column_if_missing(conn, dialect, "work_item_subscriptions", "subscriber_type",
                          "VARCHAR(16) NOT NULL DEFAULT 'member'")


def m037_im_bindings(conn, dialect: str) -> None:
    """R25-11（C 组 · 主档 html:1314）：IM 身份绑定表落表（与连接配置分层两表）。

    channel_configs 管「一 Agent × 一渠道怎么连」（凭据层），本表管
    「外部 workspace 的发信人 ≡ 平台哪个 user」（身份层）——跨租户/群空间
    的绑定不能塞进连接配置单行。状态 pending → bound → revoked（留痕不删行）。
    写入位点 = 入站身份解析处；当前无真实入站解析位点 → **表先行挂账**
    （同 exec_ledgers 模式，宁挂账不伪造绑定）。
    """
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "im_bindings",
        f"id {pk}, workspace_id VARCHAR(64) NOT NULL, external_user_id VARCHAR(128) NOT NULL, "
        "external_tenant VARCHAR(128) NOT NULL DEFAULT '', user_id VARCHAR(64) NOT NULL DEFAULT '', "
        "status VARCHAR(16) NOT NULL DEFAULT 'pending', created_at DATETIME, updated_at DATETIME, "
        "UNIQUE(workspace_id, external_user_id, external_tenant)")
    create_index_if_missing(conn, dialect, "ix_im_bindings_workspace_id",
                            "im_bindings", "workspace_id")
    create_index_if_missing(conn, dialect, "ix_im_bindings_user_id",
                            "im_bindings", "user_id")
    create_index_if_missing(conn, dialect, "ix_im_bindings_status",
                            "im_bindings", "status")



def m038_decision_model_base_url(conn, dialect: str) -> None:
    """决策模型补 `base_url`：云端 provider 必须有可证调用地址（登记时校验）。

    背景：登记表只有 name/track/kind，track=cloud 的记录没有任何「地址」承载列，
    等于登记了一个不知道往哪调的模型。本列可空（历史行不动），云端登记时强制填写。
    """
    add_column_if_missing(conn, dialect, "decision_models", "base_url", "VARCHAR(255)")


def m039_project_tasks_and_lead(conn, dialect: str) -> None:
    """项目负责人与任务项目归属。"""
    add_column_if_missing(conn, dialect, "projects", "lead_kind", "VARCHAR(16)")
    add_column_if_missing(conn, dialect, "projects", "lead_id", "VARCHAR(64)")
    add_column_if_missing(conn, dialect, "work_items", "project_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ix_work_items_project_id", "work_items", "project_id")


def m040_team_execution_profile(conn, dialect: str) -> None:
    """团队可选执行 Leader 与协作规约，小队能力并入团队。"""
    add_column_if_missing(conn, dialect, "teams", "leader_agent_id", "INTEGER")
    add_column_if_missing(conn, dialect, "teams", "instructions", "TEXT")
    create_index_if_missing(conn, dialect, "ix_teams_leader_agent_id", "teams", "leader_agent_id")
    if _table_exists(conn, dialect, "agents"):
        add_fk_if_missing(conn, "teams", "fk_teams_leader_agent",
                          "FOREIGN KEY (leader_agent_id) REFERENCES agents(id) ON DELETE RESTRICT")


def m041_migrate_squads_into_teams(conn, dialect: str) -> None:
    """把历史小队复制为可执行团队；旧 squad 行保留供历史任务/自动化兼容。"""
    if not all(_table_exists(conn, dialect, table) for table in ("squads", "teams", "team_members", "squad_members", "agents")):
        return
    ph = "%s"
    cur = conn.cursor()
    cur.execute("SELECT id, slug, name, leader_agent_id, instructions, status, created_by, created_at, updated_at FROM squads ORDER BY id")
    squads = cur.fetchall()
    for squad_id, old_slug, name, leader_id, instructions, status, created_by, created_at, updated_at in squads:
        leader_cur = conn.cursor()
        leader_cur.execute(f"SELECT owner_id FROM agents WHERE id = {ph}", (leader_id,))
        leader_row = leader_cur.fetchone()
        if not leader_row:
            continue
        owner_id = created_by or leader_row[0] or "admin"
        slug = str(old_slug or f"team-{squad_id}")[:32]
        check = conn.cursor()
        check.execute(f"SELECT id FROM teams WHERE slug = {ph}", (slug,))
        if check.fetchone():
            slug = f"exec-{slug}"[:25] + f"-{squad_id}"[:6]
            check.execute(f"SELECT id FROM teams WHERE slug = {ph}", (slug,))
            if check.fetchone():
                slug = f"exec-team-{squad_id}"
        count_cur = conn.cursor()
        count_cur.execute(f"SELECT COUNT(*) FROM squad_members WHERE squad_id = {ph} AND member_kind = 'agent'", (squad_id,))
        max_agents = max(10, int(count_cur.fetchone()[0]) + 1)
        now = utcnow()
        write = conn.cursor()
        write.execute(
            f"INSERT INTO teams (slug, name, description, owner_user_id, status, leader_agent_id, instructions, "
            f"token_soft_limit, token_hard_limit, max_agents, max_workflows, max_members, created_at, updated_at) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, 80000, 100000, {ph}, 5, 20, {ph}, {ph})",
            (slug, name, "", owner_id,
             "archived" if status == "archived" else "active", leader_id, instructions or "",
             max_agents, _db_datetime(created_at or now, dialect),
             _db_datetime(updated_at or now, dialect)),
        )
        team_id = getattr(write, "lastrowid", None)
        if team_id is None:
            lookup = conn.cursor()
            lookup.execute(f"SELECT id FROM teams WHERE slug = {ph}", (slug,))
            found = lookup.fetchone()
            if not found:
                continue
            team_id = found[0]
        exists = conn.cursor()
        exists.execute(f"SELECT id FROM team_members WHERE team_id = {ph} AND user_id = {ph}", (team_id, owner_id))
        if not exists.fetchone():
            conn.cursor().execute(
                f"INSERT INTO team_members (team_id, user_id, role, created_at) VALUES ({ph}, {ph}, 'owner', {ph})",
                (team_id, owner_id, _db_datetime(now, dialect)),
            )
        members = conn.cursor()
        members.execute(f"SELECT member_kind, member_id FROM squad_members WHERE squad_id = {ph}", (squad_id,))
        for member_kind, member_id in members.fetchall():
            if member_kind == "member":
                exists = conn.cursor()
                exists.execute(f"SELECT id FROM team_members WHERE team_id = {ph} AND user_id = {ph}", (team_id, member_id))
                if not exists.fetchone():
                    conn.cursor().execute(
                        f"INSERT INTO team_members (team_id, user_id, role, created_at) VALUES ({ph}, {ph}, 'member', {ph})",
                        (team_id, member_id, now),
                    )
            # Agent 成员关系由 m043 建立，不改变其资产归属。


def m042_agent_scene_binding(conn, dialect: str) -> None:
    """Agent 可选绑定一个可调用场景。"""
    add_column_if_missing(conn, dialect, "agents", "scene_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ix_agents_scene_id", "agents", "scene_id")


def m043_unified_team_agent_roster(conn, dialect: str) -> None:
    """把原小队混编 Agent 与团队资产 Agent 纳入统一成员池，保留原资产归属。"""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "team_agent_members",
        f"id {pk}, team_id INTEGER NOT NULL, agent_id INTEGER NOT NULL, "
        "role VARCHAR(32) DEFAULT 'member', created_at DATETIME, UNIQUE(team_id, agent_id)")
    create_index_if_missing(conn, dialect, "ix_team_agent_members_team_id", "team_agent_members", "team_id")
    create_index_if_missing(conn, dialect, "ix_team_agent_members_agent_id", "team_agent_members", "agent_id")
    if not all(_table_exists(conn, dialect, table) for table in ("agents", "teams")):
        return
    ph = "%s"
    cur = conn.cursor()
    cur.execute("SELECT id, team_id FROM agents WHERE team_id IS NOT NULL")
    pairs = {(int(team_id), int(agent_id)): "member" for agent_id, team_id in cur.fetchall()}
    cur.execute("SELECT id, leader_agent_id FROM teams WHERE leader_agent_id IS NOT NULL")
    for team_id, agent_id in cur.fetchall():
        pairs[(int(team_id), int(agent_id))] = "leader"
    if all(_table_exists(conn, dialect, table) for table in ("squads", "squad_members")):
        cur.execute("SELECT id, slug, name, leader_agent_id FROM squads")
        for squad_id, slug, name, leader_id in cur.fetchall():
            match = conn.cursor()
            match.execute(f"SELECT id FROM teams WHERE leader_agent_id = {ph} AND name = {ph} ORDER BY id DESC", (leader_id, name))
            row = match.fetchone()
            if row is None:
                match.execute(f"SELECT id FROM teams WHERE slug = {ph}", (slug,))
                row = match.fetchone()
            if row is None:
                continue
            team_id = int(row[0])
            pairs[(team_id, int(leader_id))] = "leader"
            members = conn.cursor()
            members.execute(f"SELECT member_id, role FROM squad_members WHERE squad_id = {ph} AND member_kind = 'agent'", (squad_id,))
            for member_id, role in members.fetchall():
                if str(member_id).isdigit():
                    if int(member_id) != int(leader_id):
                        pairs[(team_id, int(member_id))] = role or "member"
    now = utcnow()
    for (team_id, agent_id), role in pairs.items():
        exists = conn.cursor()
        exists.execute(f"SELECT id FROM team_agent_members WHERE team_id = {ph} AND agent_id = {ph}", (team_id, agent_id))
        if not exists.fetchone():
            conn.cursor().execute(
                f"INSERT INTO team_agent_members (team_id, agent_id, role, created_at) "
                f"SELECT {ph}, id, {ph}, {ph} FROM agents WHERE id = {ph}",
                (team_id, role, _db_datetime(now, dialect), agent_id),
            )


def m044_remove_known_mysql_test_teams(conn, dialect: str) -> None:
    """Historical ledger slot retained; test-data cleanup is explicit maintenance now."""
    return None


def m045_work_item_comments(conn, dialect: str) -> None:
    """任务评论持久化，Agent 运行结果可幂等回填到讨论区。"""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "work_item_comments",
        f"id {pk}, work_item_id INTEGER NOT NULL, author_kind VARCHAR(16) NOT NULL, "
        "author_id VARCHAR(64) NOT NULL, originator_id VARCHAR(64) DEFAULT '', "
        "body TEXT NOT NULL, source_run_id VARCHAR(80) UNIQUE, created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_work_item_comments_work_item_id",
                            "work_item_comments", "work_item_id")


def m046_agent_action_receipts(conn, dialect: str) -> None:
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "work_item_action_receipts",
        f"id {pk}, action_key VARCHAR(120) NOT NULL UNIQUE, work_item_id INTEGER NOT NULL, "
        "agent_id INTEGER NOT NULL, action_type VARCHAR(32) NOT NULL, "
        "result_ref VARCHAR(80) DEFAULT '', created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_work_item_action_receipts_work_item_id",
                            "work_item_action_receipts", "work_item_id")


def m047_team_display_names(conn, dialect: str) -> None:
    """存量小队迁入团队后，产品名称统一为团队。"""
    for table in ("teams", "squads"):
        if _table_exists(conn, dialect, table):
            conn.cursor().execute(
                f"UPDATE {table} SET name = REPLACE(name, '小队', '团队') WHERE name LIKE '%小队%'"
            )


def m048_human_team_roles(conn, dialect: str) -> None:
    """旧团队 admin/viewer 归并为人类成员；唯一拥有者保持不变。"""
    if _table_exists(conn, dialect, "team_members"):
        conn.cursor().execute(
            "UPDATE team_members SET role = 'member' WHERE role IN ('admin', 'viewer')"
        )


def m049_unique_task_run_id(conn, dialect: str) -> None:
    """运行标识由数据库强制唯一，阻止并发评论重复触发同一 Agent。"""
    create_index_if_missing(conn, dialect, "ux_work_item_runs_run_id",
                            "work_item_runs", "run_id", unique=True)


def m050_task_run_conversation(conn, dialect: str) -> None:
    """保留任务运行对应的 Agent 对话，供执行日志读取过程。"""
    add_column_if_missing(conn, dialect, "work_item_runs", "conversation_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ix_work_item_runs_conversation_id",
                            "work_item_runs", "conversation_id")


def m051_task_run_cancellation(conn, dialect: str) -> None:
    """记录状态改变后的运行停止请求；已有运行保留原有结果。"""
    add_column_if_missing(conn, dialect, "work_item_runs", "cancel_requested_at", "DATETIME")


def m052_task_status_events(conn, dialect: str) -> None:
    """每次任务状态更改留独立记录，不依赖会合并的收件箱。"""
    create_table_if_missing(conn, dialect, "work_item_status_events",
        f"id {_pk_clause(dialect)}, work_item_id INTEGER NOT NULL, actor_id VARCHAR(64) NOT NULL, "
        "from_status VARCHAR(24) NOT NULL, to_status VARCHAR(24) NOT NULL, created_at DATETIME")
    create_index_if_missing(conn, dialect, "ix_work_item_status_events_work_item_id",
                            "work_item_status_events", "work_item_id")


def m053_resource_visibility(conn, dialect: str) -> None:
    """公开资源默认私有；旧数据不会因升级被自动公开。"""
    for table in ("agents", "teams", "orchestration_instances", "memories"):
        add_column_if_missing(conn, dialect, table, "visibility", "VARCHAR(16) NOT NULL DEFAULT 'private'")


def m054_conversation_project(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "conversations", "project_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ix_conversations_project_id", "conversations", "project_id")


def m055_task_run_lease(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "work_item_runs", "worker_id", "VARCHAR(64)")
    add_column_if_missing(conn, dialect, "work_item_runs", "heartbeat_at", "DATETIME")


def m056_message_tool_trace(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "messages", "tool_calls_json", "JSON")


def m057_task_run_state_intent(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "work_item_runs", "requested_task_status", "VARCHAR(32)")


def m058_conversation_archive(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "conversations", "archived_at", "DATETIME")


def m059_chat_runs(conn, dialect: str) -> None:
    create_table_if_missing(conn, dialect, "chat_runs",
        f"id {_pk_clause(dialect)}, conversation_id INTEGER NOT NULL, "
        "user_message_id INTEGER NOT NULL UNIQUE, agent_message_id INTEGER NOT NULL UNIQUE, "
        "runtime_name VARCHAR(32) NOT NULL, "
        "status VARCHAR(16) NOT NULL DEFAULT 'queued', lease_owner VARCHAR(128), "
        "lease_expires_at DATETIME, attempts INTEGER NOT NULL DEFAULT 0, "
        "created_at DATETIME, finished_at DATETIME, "
        "FOREIGN KEY (conversation_id) REFERENCES conversations(id), "
        "FOREIGN KEY (user_message_id) REFERENCES messages(id), "
        "FOREIGN KEY (agent_message_id) REFERENCES messages(id)")
    create_index_if_missing(conn, dialect, "ix_chat_runs_status", "chat_runs", "status")
    create_index_if_missing(conn, dialect, "ix_chat_runs_conversation_id", "chat_runs", "conversation_id")


def m060_chat_run_cancellation(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "chat_runs", "cancel_requested_at", "DATETIME")


def m061_project_memory_spaces(conn, dialect: str) -> None:
    """One private memory space per project, with explicit Agent mount edges."""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "memory_spaces",
        f"id {pk}, project_id INTEGER NOT NULL UNIQUE, owner_id VARCHAR(64) NOT NULL, "
        "name VARCHAR(160) NOT NULL, description TEXT, visibility VARCHAR(16) NOT NULL DEFAULT 'private', "
        "created_at DATETIME, updated_at DATETIME, "
        "FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_memory_spaces_project_id", "memory_spaces", "project_id")
    create_index_if_missing(conn, dialect, "ix_memory_spaces_owner_id", "memory_spaces", "owner_id")
    create_table_if_missing(conn, dialect, "agent_memory_space_mounts",
        f"id {pk}, agent_id INTEGER NOT NULL, memory_space_id INTEGER NOT NULL, "
        "mounted_by VARCHAR(64) NOT NULL, created_at DATETIME, "
        "UNIQUE(agent_id, memory_space_id), "
        "FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE, "
        "FOREIGN KEY (memory_space_id) REFERENCES memory_spaces(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_agent_memory_space_mounts_agent_id",
                            "agent_memory_space_mounts", "agent_id")
    create_index_if_missing(conn, dialect, "ix_agent_memory_space_mounts_memory_space_id",
                            "agent_memory_space_mounts", "memory_space_id")

    project_columns = set(_columns(conn, dialect, "projects"))
    if not {"id", "owner_id", "name"}.issubset(project_columns):
        return
    ph = "%s"
    cur = conn.cursor()
    cur.execute("SELECT id, owner_id, name" + (", visibility" if "visibility" in project_columns else "")
                + " FROM projects")
    now = utcnow()
    for row in cur.fetchall():
        project_id, owner_id, name = row[:3]
        visibility = row[3] if len(row) > 3 and row[3] in ("private", "public") else "private"
        check = conn.cursor()
        check.execute(f"SELECT id FROM memory_spaces WHERE project_id = {ph}", (project_id,))
        if check.fetchone():
            continue
        conn.cursor().execute(
            f"INSERT INTO memory_spaces (project_id, owner_id, name, description, visibility, created_at, updated_at) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
            (project_id, owner_id, f"{name} 记忆空间", f"项目「{name}」的共享上下文与资料。",
             visibility, _db_datetime(now, dialect), _db_datetime(now, dialect)),
        )


def m062_memory_space_entries(conn, dialect: str) -> None:
    """Project memory spaces hold owner-managed, searchable reference entries."""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "memory_space_entries",
        f"id {pk}, memory_space_id INTEGER NOT NULL, owner_id VARCHAR(64) NOT NULL, "
        "title VARCHAR(160) NOT NULL, content TEXT NOT NULL, created_at DATETIME, updated_at DATETIME, "
        "FOREIGN KEY (memory_space_id) REFERENCES memory_spaces(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_memory_space_entries_memory_space_id",
                            "memory_space_entries", "memory_space_id")
    create_index_if_missing(conn, dialect, "ix_memory_space_entries_owner_id",
                            "memory_space_entries", "owner_id")


def m063_project_memory_documents(conn, dialect: str) -> None:
    """Project memory spaces own indexed local files and their extracted chunks."""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "memory_space_documents",
        f"id {pk}, memory_space_id INTEGER NOT NULL, owner_id VARCHAR(64) NOT NULL, "
        "name VARCHAR(160) NOT NULL, description TEXT NOT NULL, filename VARCHAR(255) NOT NULL, extension VARCHAR(16) NOT NULL, "
        "file_path VARCHAR(1024) NOT NULL, size_bytes INTEGER NOT NULL, status VARCHAR(24) NOT NULL DEFAULT 'indexed', "
        "chunk_count INTEGER NOT NULL DEFAULT 0, total_chars INTEGER NOT NULL DEFAULT 0, "
        "created_at DATETIME, updated_at DATETIME, "
        "FOREIGN KEY (memory_space_id) REFERENCES memory_spaces(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_memory_space_documents_memory_space_id",
                            "memory_space_documents", "memory_space_id")
    create_index_if_missing(conn, dialect, "ix_memory_space_documents_owner_id",
                            "memory_space_documents", "owner_id")
    create_table_if_missing(conn, dialect, "memory_space_document_chunks",
        f"id {pk}, document_id INTEGER NOT NULL, memory_space_id INTEGER NOT NULL, "
        "chunk_index INTEGER NOT NULL, content TEXT NOT NULL, created_at DATETIME, "
        "UNIQUE(document_id, chunk_index), "
        "FOREIGN KEY (document_id) REFERENCES memory_space_documents(id) ON DELETE CASCADE, "
        "FOREIGN KEY (memory_space_id) REFERENCES memory_spaces(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_memory_space_document_chunks_document_id",
                            "memory_space_document_chunks", "document_id")
    create_index_if_missing(conn, dialect, "ix_memory_space_document_chunks_memory_space_id",
                            "memory_space_document_chunks", "memory_space_id")


def m064_decision_model_scope_and_secret(conn, dialect: str) -> None:
    """Scope decision models to an optional owner domain and store encrypted credentials."""
    add_column_if_missing(conn, dialect, "decision_models", "domain_id", "INTEGER")
    add_column_if_missing(conn, dialect, "decision_models", "api_key_encrypted",
                          "VARCHAR(2048) NOT NULL DEFAULT ''")
    create_index_if_missing(conn, dialect, "ix_decision_models_domain_id",
                            "decision_models", "domain_id")


def m065_message_chat_triage(conn, dialect: str) -> None:
    """Persist the explicitly enabled chat-triage choice on the agent response message."""
    add_column_if_missing(conn, dialect, "messages", "decision_json",
                          "JSON")


def m066_chat_run_execution_mode(conn, dialect: str) -> None:
    """Pin queued chat runs to the execution path selected when they were submitted."""
    add_column_if_missing(conn, dialect, "chat_runs", "execution_mode",
                          "VARCHAR(16) NOT NULL DEFAULT 'runtime_exec'")


def m067_chat_events(conn, dialect: str) -> None:
    """Durable owner-scoped chat notifications; message bodies remain in messages."""
    create_table_if_missing(conn, dialect, "chat_events",
        f"id {_pk_clause(dialect)}, conversation_id INTEGER NOT NULL, owner_id VARCHAR(64) NOT NULL, "
        "event_type VARCHAR(32) NOT NULL, payload JSON NOT NULL, created_at DATETIME NOT NULL, "
        "FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_chat_events_conversation_id_id",
                            "chat_events", "conversation_id, id")
    create_index_if_missing(conn, dialect, "ix_chat_events_owner_id_id", "chat_events", "owner_id, id")


def m068_scene_runs(conn, dialect: str) -> None:
    """Keep caller-private execution records separate from saved scene definitions."""
    create_table_if_missing(conn, dialect, "scene_runs",
        f"id {_pk_clause(dialect)}, scene_id INTEGER NOT NULL, caller_id VARCHAR(64) NOT NULL, "
        "trigger_source VARCHAR(24) NOT NULL DEFAULT 'api', status VARCHAR(16) NOT NULL DEFAULT 'running', "
        "scene_yaml_snapshot TEXT NOT NULL, input_json JSON NOT NULL, output_json JSON, "
        "node_outputs_json JSON NOT NULL, error TEXT NOT NULL, "
        "started_at DATETIME NOT NULL, finished_at DATETIME, "
        "FOREIGN KEY (scene_id) REFERENCES orchestration_instances(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_scene_runs_scene_id", "scene_runs", "scene_id")
    create_index_if_missing(conn, dialect, "ix_scene_runs_caller_id", "scene_runs", "caller_id")
    create_index_if_missing(conn, dialect, "ix_scene_runs_status", "scene_runs", "status")


def m069_project_members(conn, dialect: str) -> None:
    """Explicit, owner-managed human membership for private project access."""
    create_table_if_missing(conn, dialect, "project_members",
        f"id {_pk_clause(dialect)}, project_id INTEGER NOT NULL, user_id VARCHAR(64) NOT NULL, "
        "added_by VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL, "
        "UNIQUE(project_id, user_id), "
        "FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_project_members_project_id",
                            "project_members", "project_id")
    create_index_if_missing(conn, dialect, "ix_project_members_user_id",
                            "project_members", "user_id")


def m070_work_item_comment_threads(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "work_item_comments", "parent_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ix_work_item_comments_parent_id",
                            "work_item_comments", "parent_id")


def m071_work_item_run_leases(conn, dialect: str) -> None:
    create_table_if_missing(conn, dialect, "work_item_run_leases",
        f"id {_pk_clause(dialect)}, work_item_id INTEGER NOT NULL, agent_id INTEGER NOT NULL, "
        "run_id VARCHAR(80) NOT NULL, worker_id VARCHAR(64) NOT NULL, acquired_at DATETIME NOT NULL, "
        "UNIQUE(work_item_id, agent_id), UNIQUE(run_id)")
    create_index_if_missing(conn, dialect, "ix_work_item_run_leases_work_item_id",
                            "work_item_run_leases", "work_item_id")
    create_index_if_missing(conn, dialect, "ix_work_item_run_leases_agent_id",
                            "work_item_run_leases", "agent_id")


def m072_project_resources(conn, dialect: str) -> None:
    """Project-scoped repository references, kept separate from workflow/Agent bindings."""
    create_table_if_missing(conn, dialect, "project_resources",
        f"id {_pk_clause(dialect)}, project_id INTEGER NOT NULL, type VARCHAR(32) NOT NULL, "
        "url VARCHAR(1024) NOT NULL, ref VARCHAR(255) NOT NULL DEFAULT '', "
        "identity_key VARCHAR(64) NOT NULL DEFAULT '', "
        "default_branch_hint VARCHAR(255) NOT NULL DEFAULT '', created_by VARCHAR(64) NOT NULL, "
        "created_at DATETIME NOT NULL, UNIQUE(project_id, type, identity_key), "
        "FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_project_resources_project_id",
                            "project_resources", "project_id")


def m073_runtime_executor_identity(conn, dialect: str) -> None:
    """Per-installation daemon credentials and authenticated heartbeat identity."""
    create_table_if_missing(conn, dialect, "runtime_executors",
        "id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
        "machine_id VARCHAR(64) NOT NULL UNIQUE, name VARCHAR(128) NOT NULL, "
        "token_digest VARCHAR(64) NOT NULL, last_seen DATETIME, revoked_at DATETIME, "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL")
    create_index_if_missing(conn, dialect, "ix_runtime_executors_owner_id",
                            "runtime_executors", "owner_id")
    add_column_if_missing(conn, dialect, "runtime_registry", "executor_id", "VARCHAR(36)")
    create_index_if_missing(conn, dialect, "ix_runtime_registry_executor_id",
                            "runtime_registry", "executor_id")


def m074_remote_execution_leases(conn, dialect: str) -> None:
    """Bind Agents to an exact CLI row and fence authenticated remote run leases."""
    add_column_if_missing(conn, dialect, "agents", "runtime_registry_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ix_agents_runtime_registry_id",
                            "agents", "runtime_registry_id")
    add_column_if_missing(conn, dialect, "work_item_run_leases", "executor_id", "VARCHAR(36)")
    add_column_if_missing(conn, dialect, "work_item_run_leases", "generation",
                          "INTEGER NOT NULL DEFAULT 0")
    add_column_if_missing(conn, dialect, "work_item_run_leases", "lease_expires_at", "DATETIME")
    add_column_if_missing(conn, dialect, "work_item_run_leases", "run_token_digest", "VARCHAR(64)")
    create_index_if_missing(conn, dialect, "ix_work_item_run_leases_executor_id",
                            "work_item_run_leases", "executor_id")
    create_index_if_missing(conn, dialect, "ix_work_item_run_leases_lease_expires_at",
                            "work_item_run_leases", "lease_expires_at")


def m075_execution_events(conn, dialect: str) -> None:
    """Persist ordered remote run events and terminal idempotency credentials."""
    create_table_if_missing(conn, dialect, "execution_events",
        f"id {_pk_clause(dialect)}, run_id VARCHAR(80) NOT NULL, sequence INTEGER NOT NULL, "
        "event_type VARCHAR(32) NOT NULL, payload_json TEXT NOT NULL, created_at DATETIME NOT NULL, "
        "UNIQUE(run_id, sequence), FOREIGN KEY (run_id) REFERENCES work_item_runs(run_id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_execution_events_run_id_id",
                            "execution_events", "run_id, id")
    add_column_if_missing(conn, dialect, "work_item_runs", "executor_id", "VARCHAR(36)")
    add_column_if_missing(conn, dialect, "work_item_runs", "lease_generation",
                          "INTEGER NOT NULL DEFAULT 0")
    add_column_if_missing(conn, dialect, "work_item_runs", "executor_token_digest", "VARCHAR(64)")


def m076_local_directory_resources(conn, dialect: str) -> None:
    """Bind project-local checkouts to exactly one authenticated executor."""
    add_column_if_missing(conn, dialect, "project_resources", "executor_id", "VARCHAR(36)")
    add_column_if_missing(conn, dialect, "project_resources", "execution_mode",
                          "VARCHAR(24) NOT NULL DEFAULT 'in_place'")
    create_index_if_missing(conn, dialect, "ix_project_resources_executor_id",
                            "project_resources", "executor_id")
    create_index_if_missing(conn, dialect, "ux_project_resources_project_type_executor",
                            "project_resources", "project_id, type, executor_id", unique=True)


def m077_editable_task_comments(conn, dialect: str) -> None:
    """Support revisioned comment edits, thread tombstones, and current mention targets."""
    add_column_if_missing(conn, dialect, "work_item_comments", "revision",
                          "INTEGER NOT NULL DEFAULT 1")
    add_column_if_missing(conn, dialect, "work_item_comments", "agent_mentions_json", "TEXT")
    add_column_if_missing(conn, dialect, "work_item_comments", "updated_at", "DATETIME")
    add_column_if_missing(conn, dialect, "work_item_comments", "deleted_at", "DATETIME")


def m078_coalesced_comment_inputs(conn, dialect: str) -> None:
    """Persist every task-comment input carried by a queued Agent run."""
    add_column_if_missing(conn, dialect, "work_item_runs", "trigger_comment_ids_json",
                          "VARCHAR(512) NOT NULL DEFAULT '[]'")


def m079_automation_run_inputs(conn, dialect: str) -> None:
    """Store encrypted trigger payloads and uniquely identify each scheduled minute."""
    add_column_if_missing(conn, dialect, "automation_runs", "input_encrypted",
                          # MySQL rejects defaults on TEXT/BLOB columns. NULL has the same
                          # runtime meaning as an empty encrypted payload (no input).
                          "TEXT NULL")
    add_column_if_missing(conn, dialect, "automation_runs", "schedule_slot", "VARCHAR(32)")
    add_column_if_missing(conn, dialect, "automation_runs", "task_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ux_automation_run_schedule_slot",
                            "automation_runs", "trigger_id,schedule_slot", unique=True)
    add_column_if_missing(conn, dialect, "work_items", "automation_run_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ux_work_items_automation_run_id",
                            "work_items", "automation_run_id", unique=True)


def m080_scene_offline_queue(conn, dialect: str) -> None:
    """Checkpoint a scene node when its runtime-backed chat is queued offline."""
    add_column_if_missing(conn, dialect, "scene_runs", "pending_node",
                          "VARCHAR(128) NOT NULL DEFAULT ''")
    add_column_if_missing(conn, dialect, "scene_runs", "pending_agent_message_id", "INTEGER")


def m081_automation_offline_queue(conn, dialect: str) -> None:
    """Associate queued automation executions with the chat message they resume from."""
    add_column_if_missing(conn, dialect, "automation_runs", "agent_message_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ix_automation_runs_agent_message_id",
                            "automation_runs", "agent_message_id")


def m082_domain_finetune_opt_in(conn, dialect: str) -> None:
    """Require domain owner opt-in and retain domain scope on finetune batches."""
    add_column_if_missing(conn, dialect, "domains", "finetune_enabled",
                          "BOOLEAN NOT NULL DEFAULT 0")
    add_column_if_missing(conn, dialect, "finetune_batches", "domain_id", "INTEGER")
    create_index_if_missing(conn, dialect, "ix_finetune_batches_domain_id",
                            "finetune_batches", "domain_id")


def m083_project_resource_identity_hash(conn, dialect: str) -> None:
    """Use a fixed-width digest for exact repo identity instead of an oversized MySQL URL index."""
    import hashlib
    import json

    add_column_if_missing(conn, dialect, "project_resources", "identity_key",
                          "VARCHAR(64) NOT NULL DEFAULT ''")
    cur = conn.cursor()
    cur.execute("SELECT id, project_id, type, url, ref FROM project_resources")
    rows = cur.fetchall()
    for row in rows:
        digest = hashlib.sha256(json.dumps(
            [row[1], row[2], row[3], row[4] or ""], ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        cur.execute("UPDATE project_resources SET identity_key = %s WHERE id = %s",
                    (digest, row[0]))
    cur.execute("SHOW INDEX FROM project_resources")
    grouped = {}
    for index_row in cur.fetchall():
        key_name, non_unique, seq, column = index_row[2], index_row[1], index_row[3], index_row[4]
        if key_name != "PRIMARY" and not non_unique:
            grouped.setdefault(key_name, []).append((seq, column))
    for name, columns in grouped.items():
        if [column for _seq, column in sorted(columns)] == ["project_id", "type", "url", "ref"]:
            cur.execute(f"ALTER TABLE project_resources DROP INDEX `{name}`")
    create_index_if_missing(conn, dialect, "uq_project_resources_project_type_identity",
                            "project_resources", "project_id, type, identity_key", unique=True)


def m084_finetune_dataset_snapshot(conn, dialect: str) -> None:
    """Keep redacted training snapshots and their source manifest in the owning batch."""
    add_column_if_missing(conn, dialect, "finetune_batches", "dataset_jsonl", "TEXT NULL")
    add_column_if_missing(conn, dialect, "finetune_batches", "source_manifest_json", "JSON NULL")


def m085_scene_node_checkpoints(conn, dialect: str) -> None:
    """Persist per-node execution identity and recover scene runs after worker loss."""
    add_column_if_missing(conn, dialect, "scene_runs", "lease_owner", "VARCHAR(128) NULL")
    add_column_if_missing(conn, dialect, "scene_runs", "lease_expires_at", "DATETIME NULL")
    add_column_if_missing(conn, dialect, "scene_runs", "attempts", "INTEGER NOT NULL DEFAULT 0")
    create_table_if_missing(conn, dialect, "scene_node_runs",
        f"id {_pk_clause(dialect)}, scene_run_id INTEGER NOT NULL, node_name VARCHAR(128) NOT NULL, "
        "agent_id INTEGER NOT NULL, conversation_id INTEGER, user_message_id INTEGER, "
        "agent_message_id INTEGER, status VARCHAR(16) NOT NULL DEFAULT 'pending', "
        "output_text TEXT, error TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "FOREIGN KEY (scene_run_id) REFERENCES scene_runs(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ux_scene_node_runs_run_node", "scene_node_runs",
                            "scene_run_id, node_name", unique=True)
    create_index_if_missing(conn, dialect, "ix_scene_node_runs_status", "scene_node_runs", "status")


def m086_automation_schedule_retries(conn, dialect: str) -> None:
    """Persist bounded retry state for interrupted scheduled automation runs."""
    add_column_if_missing(conn, dialect, "automation_runs", "attempt_count",
                          "INTEGER NOT NULL DEFAULT 0")
    add_column_if_missing(conn, dialect, "automation_runs", "next_retry_at", "DATETIME NULL")
    create_index_if_missing(conn, dialect, "ix_automation_runs_retry",
                            "automation_runs", "status,next_retry_at")


def m087_automation_inbox_reference(conn, dialect: str) -> None:
    """Link private inbox events to their automation without inventing task IDs."""
    add_column_if_missing(conn, dialect, "inbox_items", "automation_id", "INTEGER NULL")
    create_index_if_missing(conn, dialect, "ix_inbox_items_automation_id",
                            "inbox_items", "automation_id")


def m088_finetune_execution(conn, dialect: str) -> None:
    """Persist local LLaMA-Factory training job state and private artifact location."""
    add_column_if_missing(conn, dialect, "finetune_batches", "training_attempts",
                          "INTEGER NOT NULL DEFAULT 0")
    add_column_if_missing(conn, dialect, "finetune_batches", "training_started_at", "DATETIME NULL")
    add_column_if_missing(conn, dialect, "finetune_batches", "training_finished_at", "DATETIME NULL")
    add_column_if_missing(conn, dialect, "finetune_batches", "training_error", "TEXT NULL")
    add_column_if_missing(conn, dialect, "finetune_batches", "training_artifact_dir", "TEXT NULL")
    create_index_if_missing(conn, dialect, "ix_finetune_batches_training_queue",
                            "finetune_batches", "status,id")


def m089_project_file_operations(conn, dialect: str) -> None:
    """Queue caller-authorized file creates without manufacturing work items."""
    create_table_if_missing(conn, dialect, "project_file_operations",
        "id VARCHAR(36) PRIMARY KEY, source_message_id INTEGER NOT NULL UNIQUE, "
        "project_id INTEGER NOT NULL, resource_id INTEGER NOT NULL, owner_id VARCHAR(64) NOT NULL, "
        "requester_id VARCHAR(64) NOT NULL, executor_id VARCHAR(36) NOT NULL, "
        "relative_path VARCHAR(512) NOT NULL, content_encrypted LONGTEXT NOT NULL, "
        "status VARCHAR(16) NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0, "
        "lease_token_digest VARCHAR(64) NOT NULL DEFAULT '', lease_expires_at DATETIME NULL, "
        "result_json JSON NULL, error VARCHAR(512) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, finished_at DATETIME NULL, "
        "FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE, "
        "FOREIGN KEY (resource_id) REFERENCES project_resources(id) ON DELETE CASCADE")
    for column in ("owner_id", "requester_id", "executor_id", "status", "project_id", "resource_id"):
        create_index_if_missing(conn, dialect, f"ix_project_file_operations_{column}",
                                "project_file_operations", column)


def m090_finetune_evaluation(conn, dialect: str) -> None:
    """Persist server-produced candidate/baseline evaluation reports and queue state."""
    add_column_if_missing(conn, dialect, "finetune_batches", "evaluation_status",
                          "VARCHAR(16) NOT NULL DEFAULT 'none'")
    add_column_if_missing(conn, dialect, "finetune_batches", "evaluation_report_json", "JSON NULL")
    add_column_if_missing(conn, dialect, "finetune_batches", "evaluation_error", "TEXT NULL")
    add_column_if_missing(conn, dialect, "finetune_batches", "evaluated_at", "DATETIME NULL")
    create_index_if_missing(conn, dialect, "ix_finetune_batches_evaluation_queue",
                            "finetune_batches", "evaluation_status,id")


def m091_finetune_evaluation_sets(conn, dialect: str) -> None:
    """Persist owner-selected frozen replay-set IDs with the durable evaluation job."""
    add_column_if_missing(conn, dialect, "finetune_batches", "evaluation_set_ids_json", "JSON NULL")


def m092_decision_model_versions(conn, dialect: str) -> None:
    """Persist immutable fine-tune lineage and reversible production model configs."""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "decision_model_versions",
        f"id {pk}, decision_model_id INTEGER NOT NULL, domain_id INTEGER NOT NULL, "
        "owner_id VARCHAR(64) NOT NULL, source_batch_id INTEGER NULL, "
        "kind VARCHAR(16) NOT NULL DEFAULT 'finetuned', model_name VARCHAR(128) NOT NULL, "
        "model_config_json JSON NOT NULL, base_model VARCHAR(128) NOT NULL DEFAULT '', "
        "recipe_json JSON NOT NULL, fingerprint VARCHAR(64) NOT NULL DEFAULT '', "
        "metrics_json JSON NULL, state VARCHAR(16) NOT NULL DEFAULT 'candidate', "
        "created_at DATETIME NOT NULL, promoted_at DATETIME NULL")
    for column in ("decision_model_id", "domain_id", "owner_id", "source_batch_id", "state"):
        create_index_if_missing(conn, dialect, f"ix_decision_model_versions_{column}",
                                "decision_model_versions", column)


def m093_domain_scoped_decision_eval_sets(conn, dialect: str) -> None:
    add_column_if_missing(conn, dialect, "golden_sets", "domain_id", "INTEGER NULL")
    if _table_exists(conn, dialect, "golden_sets") and _table_exists(conn, dialect, "domains"):
        conn.cursor().execute(
            "UPDATE golden_sets AS gs JOIN ("
            "SELECT owner_id, MIN(id) AS domain_id FROM domains "
            "GROUP BY owner_id HAVING COUNT(*) = 1"
            ") AS sole_domain ON sole_domain.owner_id = gs.owner_id "
            "SET gs.domain_id = sole_domain.domain_id "
            "WHERE gs.kind = 'decision_eval' AND gs.domain_id IS NULL"
        )
    create_index_if_missing(conn, dialect, "ix_golden_sets_domain_id",
                            "golden_sets", "domain_id")


def m094_automation_collaborators_and_originators(conn, dialect: str) -> None:
    """Add explicit writer grants and persist the human behind each automation run."""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "automation_collaborators",
        f"id {pk}, automation_id INTEGER NOT NULL, user_id VARCHAR(64) NOT NULL, "
        "granted_by VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL, "
        "CONSTRAINT ux_automation_collaborator_user UNIQUE (automation_id, user_id)")
    create_index_if_missing(conn, dialect, "ix_automation_collaborators_automation_id",
                            "automation_collaborators", "automation_id")
    create_index_if_missing(conn, dialect, "ix_automation_collaborators_user_id",
                            "automation_collaborators", "user_id")
    add_column_if_missing(conn, dialect, "automation_triggers", "created_by",
                          "VARCHAR(64) NOT NULL DEFAULT ''")
    add_column_if_missing(conn, dialect, "automation_runs", "requested_by_id",
                          "VARCHAR(64) NOT NULL DEFAULT ''")


def m095_work_item_child_stages(conn, dialect: str) -> None:
    """Optional ordered stage number for child-task barrier progression."""
    add_column_if_missing(conn, dialect, "work_items", "stage", "INT NULL")


def m096_automation_run_idempotency(conn, dialect: str) -> None:
    """Persist the optional client key used to deduplicate manual run-now retries."""
    add_column_if_missing(conn, dialect, "automation_runs", "idempotency_key",
                          "VARCHAR(128) NULL")
    create_index_if_missing(conn, dialect, "ux_automation_run_idempotency",
                            "automation_runs", "automation_id,idempotency_key", unique=True)


def m097_team_legacy_squad_identity(conn, dialect: str) -> None:
    """Attach each safely resolvable legacy Squad ID to exactly one canonical Team.

    The historic migration 041 copied a squad under its slug, or under one of
    two deterministic collision slugs. Those slug forms are migration evidence;
    current name/leader matching is deliberately never used. When that evidence
    is absent, an isolated Team is created from that one Squad row. Missing
    leaders/owners or ambiguous identity evidence is recorded and left unmapped.
    """
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "teams"):
        return
    add_column_if_missing(conn, dialect, "teams", "legacy_squad_id", "INT NULL")
    create_index_if_missing(conn, dialect, "ux_teams_legacy_squad_id", "teams",
                            "legacy_squad_id", unique=True)
    create_table_if_missing(conn, dialect, "team_squad_migration_conflicts",
        "legacy_squad_id INT PRIMARY KEY, reason VARCHAR(48) NOT NULL, detail TEXT NOT NULL, "
        "detected_at DATETIME NOT NULL, resolution_status VARCHAR(16) NOT NULL DEFAULT 'open', "
        "resolved_at DATETIME NULL")
    add_column_if_missing(conn, dialect, "team_squad_migration_conflicts",
                          "resolution_status", "VARCHAR(16) NOT NULL DEFAULT 'open'")
    add_column_if_missing(conn, dialect, "team_squad_migration_conflicts",
                          "resolved_at", "DATETIME NULL")
    if not all(_table_exists(conn, dialect, table) for table in
               ("squads", "squad_members", "team_members", "agents")):
        return
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "team_agent_members",
        f"id {pk}, team_id INT NOT NULL, agent_id INT NOT NULL, role VARCHAR(32) DEFAULT 'member', "
        "created_at DATETIME, UNIQUE KEY ux_team_agent_member (team_id, agent_id)")
    ph = "%s"

    def conflict(squad_id: int, reason: str, detail: str) -> None:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO team_squad_migration_conflicts "
            "(legacy_squad_id, reason, detail, detected_at, resolution_status, resolved_at) "
            "VALUES (%s, %s, %s, %s, 'open', NULL) "
            "ON DUPLICATE KEY UPDATE reason=VALUES(reason), detail=VALUES(detail), "
            "detected_at=VALUES(detected_at), resolution_status='open', resolved_at=NULL",
            (squad_id, reason, detail[:4000], _db_datetime(utcnow(), dialect)),
        )

    def clear_conflict(squad_id: int) -> None:
        conn.cursor().execute(
            "UPDATE team_squad_migration_conflicts SET resolution_status='resolved', "
            "resolved_at=COALESCE(resolved_at,%s) WHERE legacy_squad_id=%s",
            (_db_datetime(utcnow(), dialect), squad_id))

    def add_members(team_id: int, squad_id: int, owner_id: str,
                    leader_id: int | None) -> list[str]:
        problems: list[str] = []
        now = _db_datetime(utcnow(), dialect)
        cur = conn.cursor()
        # Team is canonical: reconcile the leader role and ensure its current
        # leader is in the roster even when the historical SquadMember snapshot
        # never listed it.
        if leader_id:
            cur.execute("SELECT id FROM agents WHERE id=%s", (leader_id,))
            if cur.fetchone() is None:
                problems.append(f"missing_leader_agent:{leader_id}")
            else:
                cur.execute(
                    "UPDATE team_agent_members SET role='member' "
                    "WHERE team_id=%s AND role='leader' AND agent_id<>%s",
                    (team_id, leader_id),
                )
                cur.execute("SELECT id, role FROM team_agent_members WHERE team_id=%s AND agent_id=%s",
                            (team_id, leader_id))
                leader_row = cur.fetchone()
                if leader_row is None:
                    cur.execute(
                        "INSERT INTO team_agent_members (team_id,agent_id,role,created_at) "
                        "VALUES (%s,%s,'leader',%s)", (team_id, leader_id, now))
                elif leader_row[1] != "leader":
                    cur.execute("UPDATE team_agent_members SET role='leader' WHERE id=%s",
                                (leader_row[0],))
        else:
            cur.execute("UPDATE team_agent_members SET role='member' "
                        "WHERE team_id=%s AND role='leader'", (team_id,))
        cur.execute("SELECT user_id FROM team_members WHERE team_id=%s AND role='owner'", (team_id,))
        owner_row = cur.fetchone()
        if owner_row and owner_row[0] != owner_id:
            problems.append("canonical_owner_differs_from_legacy_creator")
        else:
            cur.execute("SELECT id FROM team_members WHERE team_id=%s AND user_id=%s", (team_id, owner_id))
            if cur.fetchone() is None:
                cur.execute("INSERT INTO team_members (team_id,user_id,role,created_at) VALUES (%s,%s,'owner',%s)",
                            (team_id, owner_id, now))

        cur.execute("SELECT member_kind, member_id, role FROM squad_members WHERE squad_id=%s ORDER BY id", (squad_id,))
        for kind, member_id, role in cur.fetchall():
            if kind == "member":
                cur.execute("SELECT id FROM team_members WHERE team_id=%s AND user_id=%s", (team_id, member_id))
                if cur.fetchone() is None:
                    cur.execute("INSERT INTO team_members (team_id,user_id,role,created_at) VALUES (%s,%s,'member',%s)",
                                (team_id, member_id, now))
            elif kind == "agent" and str(member_id).isdigit():
                agent_id = int(member_id)
                cur.execute("SELECT id FROM agents WHERE id=%s", (agent_id,))
                if cur.fetchone() is None:
                    problems.append(f"missing_agent_member:{member_id}")
                    continue
                member_role = "leader" if agent_id == leader_id else (role or "member")
                if member_role == "leader" and agent_id != leader_id:
                    member_role = "member"
                cur.execute("SELECT id FROM team_agent_members WHERE team_id=%s AND agent_id=%s", (team_id, agent_id))
                if cur.fetchone() is None:
                    cur.execute("INSERT INTO team_agent_members (team_id,agent_id,role,created_at) VALUES (%s,%s,%s,%s)",
                                (team_id, agent_id, member_role[:32], now))
            else:
                problems.append(f"invalid_member:{kind}:{member_id}")
        return problems

    cur = conn.cursor()
    cur.execute("SELECT id, slug, name, leader_agent_id, instructions, status, created_by, created_at, updated_at "
                "FROM squads ORDER BY id")
    for row in cur.fetchall():
        squad_id, old_slug, name, leader_id, instructions, status, created_by, created_at, updated_at = row
        squad_id = int(squad_id)
        existing = conn.cursor()
        existing.execute("SELECT id FROM teams WHERE legacy_squad_id=%s", (squad_id,))
        linked = existing.fetchone()
        if linked:
            team_id = int(linked[0])
            existing.execute("SELECT owner_user_id, leader_agent_id FROM teams WHERE id=%s", (team_id,))
            canonical = existing.fetchone()
            if canonical is None:
                conflict(squad_id, "linked_team_missing", str(team_id))
                continue
            mapping_problems = add_members(team_id, squad_id, str(canonical[0]),
                                           int(canonical[1]) if canonical[1] is not None else None)
            if mapping_problems:
                conflict(squad_id, "incomplete_legacy_roster", ";".join(mapping_problems))
            else:
                clear_conflict(squad_id)
            continue

        # Migration 041's only reproducible identity evidence. The suffix is
        # ID-derived and thus distinguishes two squads with identical names.
        base_slug = str(old_slug or f"team-{squad_id}")[:32]
        generated = [base_slug,
                     (f"exec-{base_slug}"[:25] + f"-{squad_id}"[:6]),
                     f"exec-team-{squad_id}"]
        candidate_ids: set[int] = set()
        for candidate_slug in generated:
            existing.execute("SELECT id FROM teams WHERE slug=%s", (candidate_slug,))
            found = existing.fetchone()
            if found:
                candidate_ids.add(int(found[0]))
        if len(candidate_ids) > 1:
            conflict(squad_id, "ambiguous_migration_identity", ",".join(map(str, sorted(candidate_ids))))
            continue

        existing.execute("SELECT owner_id FROM agents WHERE id=%s", (leader_id,))
        leader = existing.fetchone()
        if not leader:
            conflict(squad_id, "missing_leader_agent", str(leader_id))
            continue
        owner_id = str(created_by or leader[0] or "").strip()
        if not owner_id:
            conflict(squad_id, "missing_owner", str(leader_id))
            continue

        if candidate_ids:
            team_id = next(iter(candidate_ids))
            existing.execute("SELECT legacy_squad_id FROM teams WHERE id=%s", (team_id,))
            current_legacy_id = existing.fetchone()[0]
            if current_legacy_id is not None and int(current_legacy_id) != squad_id:
                conflict(squad_id, "identity_already_claimed", str(current_legacy_id))
                continue
            # Unique slug came from 041, so preserve all canonical edits (rename,
            # owner transfer, leader changes, visibility and status).
            existing.execute("UPDATE teams SET legacy_squad_id=%s WHERE id=%s", (squad_id, team_id))
            existing.execute("SELECT owner_user_id, leader_agent_id FROM teams WHERE id=%s", (team_id,))
            canonical = existing.fetchone()
            mapping_problems = add_members(
                team_id, squad_id, str(canonical[0]),
                int(canonical[1]) if canonical and canonical[1] is not None else None,
            ) if canonical else ["mapped_team_missing"]
        else:
            # No provable link: create a separate canonical Team, never merge by
            # matching labels or leader. The old Squad row remains untouched.
            new_slug = f"legacy-{squad_id}"[:32]
            suffix = 1
            while True:
                existing.execute("SELECT id FROM teams WHERE slug=%s", (new_slug,))
                if existing.fetchone() is None:
                    break
                suffix += 1
                new_slug = f"legacy-{squad_id}-{suffix}"[:32]
            now = _db_datetime(utcnow(), dialect)
            existing.execute(
                "INSERT INTO teams (slug,name,description,owner_user_id,status,visibility,leader_agent_id,"
                "instructions,legacy_squad_id,created_at,updated_at) "
                "VALUES (%s,%s,'',%s,%s,'private',%s,%s,%s,%s,%s)",
                (new_slug, name, owner_id, "archived" if status == "archived" else "active",
                 leader_id, instructions or "", squad_id,
                 _db_datetime(created_at or now, dialect), _db_datetime(updated_at or now, dialect)),
            )
            team_id = int(getattr(existing, "lastrowid", 0) or 0)
            if not team_id:
                existing.execute("SELECT id FROM teams WHERE legacy_squad_id=%s", (squad_id,))
                found = existing.fetchone()
                if not found:
                    conflict(squad_id, "team_insert_unresolved", new_slug)
                    continue
                team_id = int(found[0])
            mapping_problems = add_members(team_id, squad_id, owner_id, int(leader_id))

        if mapping_problems:
            conflict(squad_id, "incomplete_legacy_roster", ";".join(mapping_problems))
        else:
            clear_conflict(squad_id)


def m098_task_saved_views(conn, dialect: str) -> None:
    """Persist task board filters per user without exposing another user's views."""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "task_saved_views",
        f"id {pk}, owner_id VARCHAR(64) NOT NULL, name VARCHAR(128) NOT NULL, "
        "filters_json TEXT NOT NULL, created_at DATETIME, updated_at DATETIME, "
        "UNIQUE KEY ux_task_saved_views_owner_name (owner_id, name)")
    create_index_if_missing(conn, dialect, "ix_task_saved_views_owner_id",
                            "task_saved_views", "owner_id")


def m099_task_metadata(conn, dialect: str) -> None:
    """Task labels, typed property definitions and per-task property values."""
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "task_labels",
        f"id {pk}, scope_type VARCHAR(16) NOT NULL, scope_id VARCHAR(64) NOT NULL, "
        "owner_id VARCHAR(64) NOT NULL, name VARCHAR(32) NOT NULL, normalized_name VARCHAR(64) NOT NULL, "
        "description VARCHAR(500) NOT NULL, color VARCHAR(7) NOT NULL, created_at DATETIME, updated_at DATETIME, "
        "UNIQUE KEY ux_task_labels_scope_name (scope_type, scope_id, normalized_name)")
    create_index_if_missing(conn, dialect, "ix_task_labels_scope_type", "task_labels", "scope_type")
    create_index_if_missing(conn, dialect, "ix_task_labels_scope_id", "task_labels", "scope_id")
    create_index_if_missing(conn, dialect, "ix_task_labels_owner_id", "task_labels", "owner_id")

    create_table_if_missing(conn, dialect, "work_item_label_links",
        f"id {pk}, work_item_id INTEGER NOT NULL, label_id INTEGER NOT NULL, "
        "created_by VARCHAR(64) NOT NULL, created_at DATETIME, "
        "UNIQUE KEY ux_work_item_label_links_item_label (work_item_id, label_id)")
    create_index_if_missing(conn, dialect, "ix_work_item_label_links_work_item_id",
                            "work_item_label_links", "work_item_id")
    create_index_if_missing(conn, dialect, "ix_work_item_label_links_label_id",
                            "work_item_label_links", "label_id")

    create_table_if_missing(conn, dialect, "task_property_definitions",
        f"id {pk}, scope_type VARCHAR(16) NOT NULL, scope_id VARCHAR(64) NOT NULL, "
        "owner_id VARCHAR(64) NOT NULL, name VARCHAR(32) NOT NULL, normalized_name VARCHAR(64) NOT NULL, "
        "type VARCHAR(24) NOT NULL, description VARCHAR(500) NOT NULL, icon VARCHAR(32) NOT NULL, "
        "config_json TEXT NOT NULL, position FLOAT NOT NULL DEFAULT 0, archived_at DATETIME, "
        "created_at DATETIME, updated_at DATETIME, "
        "UNIQUE KEY ux_task_property_scope_name (scope_type, scope_id, normalized_name)")
    create_index_if_missing(conn, dialect, "ix_task_property_definitions_scope_type",
                            "task_property_definitions", "scope_type")
    create_index_if_missing(conn, dialect, "ix_task_property_definitions_scope_id",
                            "task_property_definitions", "scope_id")
    create_index_if_missing(conn, dialect, "ix_task_property_definitions_owner_id",
                            "task_property_definitions", "owner_id")

    create_table_if_missing(conn, dialect, "work_item_property_values",
        f"id {pk}, work_item_id INTEGER NOT NULL, property_id INTEGER NOT NULL, value_json TEXT NOT NULL, "
        "updated_by VARCHAR(64) NOT NULL, created_at DATETIME, updated_at DATETIME, "
        "UNIQUE KEY ux_work_item_property_value_item_property (work_item_id, property_id)")
    create_index_if_missing(conn, dialect, "ix_work_item_property_values_work_item_id",
                            "work_item_property_values", "work_item_id")
    create_index_if_missing(conn, dialect, "ix_work_item_property_values_property_id",
                            "work_item_property_values", "property_id")


def m100_project_planning(conn, dialect: str) -> None:
    """Project planning metadata is independent from runtime execution status."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "projects", "description", "TEXT NULL")
    add_column_if_missing(conn, dialect, "projects", "icon", "VARCHAR(64) NULL")
    add_column_if_missing(conn, dialect, "projects", "priority", "VARCHAR(16) NOT NULL DEFAULT 'none'")
    add_column_if_missing(conn, dialect, "projects", "planning_status", "VARCHAR(16) NOT NULL DEFAULT 'planned'")
    add_column_if_missing(conn, dialect, "projects", "start_date", "DATE NULL")
    add_column_if_missing(conn, dialect, "projects", "due_date", "DATE NULL")


def m101_team_run_provenance(conn, dialect: str) -> None:
    """旧运行没有可信领导者快照，保持非领导者权限。"""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "work_item_runs", "leader_team_id", "INT NULL")
    add_column_if_missing(conn, dialect, "work_item_runs", "is_leader_run", "INT NOT NULL DEFAULT 0")


def m102_task_start_date(conn, dialect: str) -> None:
    """任务增加可空开始日期；既有任务保持未设置。"""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "work_items", "start_date", "DATE NULL")


def m103_task_position(conn, dialect: str) -> None:
    """任务增加可手动排序的位置，并按既有默认顺序回填每个状态列。"""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "work_items"):
        return
    add_column_if_missing(conn, dialect, "work_items", "position", "DOUBLE NULL")
    create_index_if_missing(conn, dialect, "ix_work_items_status_position",
                            "work_items", "status, position")
    cur = conn.cursor()
    columns = set(_columns(conn, dialect, "work_items"))
    legacy_order = "updated_at DESC, id DESC" if "updated_at" in columns else "id DESC"
    cur.execute("SELECT id, status, position FROM work_items "
                f"ORDER BY status ASC, {legacy_order}")
    rows = cur.fetchall()
    next_positions: dict[str, float] = {}
    for item_id, status, position in rows:
        status_key = str(status or "")
        next_position = next_positions.get(status_key, 0.0)
        if position is None:
            cur.execute("UPDATE work_items SET position=%s WHERE id=%s", (next_position, item_id))
            position = next_position
        try:
            next_positions[status_key] = max(next_position, float(position) + 1.0)
        except (TypeError, ValueError, OverflowError):
            next_positions[status_key] = next_position + 1.0


def m104_task_priority_level(conn, dialect: str) -> None:
    """Add Mutica's five-level task priority, mapping only recoverable legacy buckets."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "work_items"):
        return
    added = add_column_if_missing(
        conn, dialect, "work_items", "priority_level", "VARCHAR(16) NOT NULL DEFAULT 'none'",
    )
    create_index_if_missing(conn, dialect, "ix_work_items_priority_level",
                            "work_items", "priority_level")
    if not added:
        return
    cur = conn.cursor()
    cur.execute(
        "UPDATE work_items SET priority_level = CASE "
        "WHEN priority >= 70 THEN 'high' "
        "WHEN priority >= 30 THEN 'medium' "
        "ELSE 'low' END"
    )


def m105_task_revision(conn, dialect: str) -> None:
    """Add the aggregate task revision used for optimistic concurrent edits."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "work_items"):
        return
    add_column_if_missing(conn, dialect, "work_items", "revision", "INT NOT NULL DEFAULT 1")


def m106_knowledge_source_index_generation(conn, dialect: str) -> None:
    """Fence stale asynchronous Agent document-index workers after source changes."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "knowledge_sources", "index_generation",
                          "INT NOT NULL DEFAULT 1")


def m107_scene_chat_message_idempotency(conn, dialect: str) -> None:
    """Bind one chat assistant message to at most one caller-scoped scene run."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "scene_runs", "source_message_id", "INTEGER NULL")
    create_index_if_missing(conn, dialect, "ux_scene_runs_caller_source_message",
                            "scene_runs", "caller_id,source_message_id", unique=True)


def m108_scene_run_cancellation(conn, dialect: str) -> None:
    """Persist a caller's request to cancel an active scene run."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "scene_runs", "cancel_requested_at", "DATETIME NULL")


def m109_scene_node_tool_receipts(conn, dialect: str) -> None:
    """Persist scene-node tool attempts so a recovered node never repeats an uncertain write."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "scene_node_tool_receipts",
        "id INT AUTO_INCREMENT PRIMARY KEY, "
        "scene_node_run_id INT NOT NULL, execution_key VARCHAR(64) NOT NULL, "
        "tool_name VARCHAR(64) NOT NULL, arguments_sha256 VARCHAR(64) NOT NULL, "
        "status VARCHAR(24) NOT NULL DEFAULT 'started', result_json JSON NULL, "
        "error TEXT NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
        "CONSTRAINT fk_scene_node_tool_receipts_node FOREIGN KEY (scene_node_run_id) "
        "REFERENCES scene_node_runs(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ux_scene_node_tool_receipts_node_key",
                            "scene_node_tool_receipts", "scene_node_run_id,execution_key", unique=True)


def m110_task_page_sort_indexes(conn, dialect: str) -> None:
    """Index task-page ordering for default and project-filtered pagination."""
    _require_mysql(dialect)
    create_index_if_missing(conn, dialect, "ix_work_items_updated_at_id",
                            "work_items", "updated_at, id")
    create_index_if_missing(conn, dialect, "ix_work_items_project_updated_at_id",
                            "work_items", "project_id, updated_at, id")


def m111_agent_rsi_memory_mounts(conn, dialect: str) -> None:
    """Persist explicit Agent-to-RSI-Memory references with source/target cascades."""
    _require_mysql(dialect)
    pk = _pk_clause(dialect)
    create_table_if_missing(conn, dialect, "agent_rsi_memory_mounts",
        f"id {pk}, agent_id INT NOT NULL, memory_id INT NOT NULL, "
        "mounted_by VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL, "
        "FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE, "
        "FOREIGN KEY (memory_id) REFERENCES memories(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ux_agent_rsi_memory_mounts_agent_memory",
                            "agent_rsi_memory_mounts", "agent_id, memory_id", unique=True)
    create_index_if_missing(conn, dialect, "ix_agent_rsi_memory_mounts_agent_id",
                            "agent_rsi_memory_mounts", "agent_id")
    create_index_if_missing(conn, dialect, "ix_agent_rsi_memory_mounts_memory_id",
                            "agent_rsi_memory_mounts", "memory_id")


def m112_rsi_memory_run_snapshots(conn, dialect: str) -> None:
    """Record per-message provider calls and the RSI Memory versions placed in context."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "rsi_memory_run_snapshots",
        "id INT AUTO_INCREMENT PRIMARY KEY, agent_message_id INT NOT NULL, "
        "agent_id INT NOT NULL, caller_id VARCHAR(64) NOT NULL, "
        "memory_context_sha256 CHAR(64) NOT NULL, rsi_sources_json JSON NOT NULL, "
        "captured_at DATETIME NOT NULL, "
        "FOREIGN KEY (agent_message_id) REFERENCES messages(id) ON DELETE CASCADE")
    create_index_if_missing(conn, dialect, "ix_rsi_memory_run_snapshots_agent_message_id",
                            "rsi_memory_run_snapshots", "agent_message_id")
    create_index_if_missing(conn, dialect, "ix_rsi_memory_run_snapshots_agent_id",
                            "rsi_memory_run_snapshots", "agent_id")
    create_index_if_missing(conn, dialect, "ix_rsi_memory_run_snapshots_caller_id",
                            "rsi_memory_run_snapshots", "caller_id")


def m113_memory_source_run_fingerprints(conn, dialect: str) -> None:
    """Add hashes for non-RSI memory sources without rewriting historical RSI rows."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "rsi_memory_run_snapshots",
                          "memory_sources_json", "JSON NULL")
    conn.cursor().execute("UPDATE rsi_memory_run_snapshots SET memory_sources_json=JSON_ARRAY() "
                          "WHERE memory_sources_json IS NULL")
    conn.cursor().execute("ALTER TABLE rsi_memory_run_snapshots "
                          "MODIFY COLUMN memory_sources_json JSON NOT NULL")


def m114_remote_executor_prompt_sources(conn, dialect: str) -> None:
    """Persist remote prompt source fingerprints without duplicating private text."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "work_item_runs", "prompt_sources_json", "TEXT NULL")
    add_column_if_missing(conn, dialect, "work_item_runs", "cancel_reason", "VARCHAR(40) NULL")
    conn.cursor().execute("UPDATE work_item_runs SET prompt_sources_json='[]' "
                          "WHERE prompt_sources_json IS NULL")
    conn.cursor().execute("ALTER TABLE work_item_runs "
                          "MODIFY COLUMN prompt_sources_json TEXT NOT NULL")


def m115_channel_callback_receipts(conn, dialect: str) -> None:
    """Store only event fingerprints/statuses to deduplicate retried webhooks."""
    _require_mysql(dialect)
    create_table_if_missing(
        conn, dialect, "channel_callback_receipts",
        "id INT AUTO_INCREMENT PRIMARY KEY, "
        "channel_config_id INT NOT NULL, "
        "event_fingerprint CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, "
        "status VARCHAR(24) NOT NULL DEFAULT 'processing', "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_channel_callback_receipt_config_event "
        "(channel_config_id, event_fingerprint), "
        "INDEX ix_channel_callback_receipts_status (status), "
        "CONSTRAINT fk_channel_callback_receipt_config FOREIGN KEY (channel_config_id) "
        "REFERENCES channel_configs(id) ON DELETE CASCADE",
    )


def m116_channel_conversation_identity(conn, dialect: str) -> None:
    """Prevent concurrent callbacks from creating duplicate external conversations.

    Existing duplicates are preserved and reported for explicit operator resolution;
    this migration never merges or deletes conversations and their dependent history.
    """
    _require_mysql(dialect)
    table = "conversations"
    if not _table_exists(conn, dialect, table):
        raise RuntimeError("cannot add channel conversation identity index: conversations table is missing")
    required = {"id", "agent_id", "owner_id", "channel_type", "channel_conversation_id"}
    missing = required - set(_columns(conn, dialect, table))
    if missing:
        raise RuntimeError(
            "cannot add channel conversation identity index: missing conversations columns "
            + ", ".join(sorted(missing))
        )

    cur = conn.cursor()
    cur.execute(
        "SELECT GROUP_CONCAT(id ORDER BY id SEPARATOR ',') "
        "FROM conversations WHERE channel_conversation_id IS NOT NULL "
        "GROUP BY agent_id, owner_id, channel_type, channel_conversation_id "
        "HAVING COUNT(*) > 1 ORDER BY MIN(id) LIMIT 5"
    )
    duplicate_id_groups = [row[0] for row in cur.fetchall()]
    if duplicate_id_groups:
        raise RuntimeError(
            "duplicate conversations prevent channel identity index; "
            "sample conversation ids: " + "; ".join(duplicate_id_groups) +
            ". No rows were changed; resolve duplicates explicitly and retry."
        )

    index = "ux_conversations_channel_identity"
    expected_columns = ("agent_id", "owner_id", "channel_type", "channel_conversation_id")
    if _index_exists(conn, dialect, index, table):
        cur.execute(
            "SELECT non_unique, column_name FROM information_schema.statistics "
            "WHERE table_schema=DATABASE() AND table_name=%s AND index_name=%s "
            "ORDER BY seq_in_index", (table, index)
        )
        existing = cur.fetchall()
        if (not existing or any(row[0] != 0 for row in existing)
                or tuple(row[1] for row in existing) != expected_columns):
            raise RuntimeError(f"existing {index} does not enforce the expected unique key")
        return
    create_index_if_missing(
        conn, dialect, index, table,
        ", ".join(expected_columns), unique=True,
    )


def m117_automation_delivery_replay(conn, dialect: str) -> None:
    """Retain encrypted webhook input and link each accepted delivery to its run.

    A 64 KiB JSON payload grows beyond MySQL TEXT after authenticated encryption
    and base64 encoding, so the run input column is widened without rewriting data.
    """
    _widen_text_column_to_mediumtext(conn, dialect, "automation_runs", "input_encrypted")
    add_column_if_missing(conn, dialect, "automation_deliveries", "replay_input_encrypted", "MEDIUMTEXT NULL")
    add_column_if_missing(conn, dialect, "automation_deliveries", "run_id", "INTEGER NULL")
    create_index_if_missing(conn, dialect, "ix_automation_deliveries_run_id",
                            "automation_deliveries", "run_id")


def m118_channel_callback_claims(conn, dialect: str) -> None:
    """Fence callback claims and link one durable ChatRun admission per receipt.

    Legacy processing rows deliberately keep NULL claim/lease fields: they may
    predate the atomic message/run admission boundary and therefore cannot be
    safely reclaimed automatically.
    """
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "channel_callback_receipts", "owner_token", "VARCHAR(36) NULL")
    add_column_if_missing(conn, dialect, "channel_callback_receipts", "lease_expires_at", "DATETIME NULL")
    add_column_if_missing(conn, dialect, "chat_runs", "channel_callback_receipt_id", "INTEGER NULL")
    create_index_if_missing(conn, dialect, "ux_chat_run_channel_callback_receipt", "chat_runs",
                            "channel_callback_receipt_id", unique=True)
    if (_table_exists(conn, dialect, "chat_runs")
            and _table_exists(conn, dialect, "channel_callback_receipts")
            and "channel_callback_receipt_id" in _columns(conn, dialect, "chat_runs")):
        cur = conn.cursor()
        cur.execute(
            "SELECT constraint_name FROM information_schema.key_column_usage "
            "WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s "
            "AND referenced_table_name=%s LIMIT 1",
            ("chat_runs", "channel_callback_receipt_id", "channel_callback_receipts"),
        )
        if cur.fetchone() is None:
            cur.execute(
                "ALTER TABLE chat_runs ADD CONSTRAINT fk_chat_run_channel_callback_receipt "
                "FOREIGN KEY (channel_callback_receipt_id) REFERENCES channel_callback_receipts(id) "
                "ON DELETE SET NULL"
            )


def m119_channel_outbound_deliveries(conn, dialect: str) -> None:
    """Persist one encrypted, fenced outbound reply intent per admitted channel run."""
    _require_mysql(dialect)
    create_table_if_missing(
        conn, dialect, "channel_outbound_deliveries",
        "id INT AUTO_INCREMENT PRIMARY KEY, "
        "chat_run_id INT NOT NULL, receipt_id INT NOT NULL, channel_config_id INT NULL, "
        "conversation_id INT NOT NULL, agent_message_id INT NOT NULL, "
        "channel_type VARCHAR(32) NOT NULL, target_ciphertext MEDIUMTEXT NOT NULL, "
        "route_fingerprint CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL, "
        "status VARCHAR(24) NOT NULL DEFAULT 'waiting_for_run', "
        "owner_token VARCHAR(36) NULL, lease_expires_at DATETIME NULL, "
        "attempts INT NOT NULL DEFAULT 0, channel_message_id VARCHAR(256) NULL, "
        "error_code VARCHAR(64) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_channel_outbound_deliveries_chat_run (chat_run_id), "
        "UNIQUE KEY ux_channel_outbound_deliveries_receipt (receipt_id), "
        "INDEX ix_channel_outbound_deliveries_status_id (status, id), "
        "CONSTRAINT fk_channel_outbound_delivery_run FOREIGN KEY (chat_run_id) "
        "REFERENCES chat_runs(id) ON DELETE CASCADE, "
        "CONSTRAINT fk_channel_outbound_delivery_receipt FOREIGN KEY (receipt_id) "
        "REFERENCES channel_callback_receipts(id) ON DELETE CASCADE, "
        "CONSTRAINT fk_channel_outbound_delivery_config FOREIGN KEY (channel_config_id) "
        "REFERENCES channel_configs(id) ON DELETE SET NULL, "
        "CONSTRAINT fk_channel_outbound_delivery_conversation FOREIGN KEY (conversation_id) "
        "REFERENCES conversations(id) ON DELETE CASCADE, "
        "CONSTRAINT fk_channel_outbound_delivery_message FOREIGN KEY (agent_message_id) "
        "REFERENCES messages(id) ON DELETE CASCADE",
    )


def m120_task_identifier_prefix(conn, dialect: str) -> None:
    """Store the deployment workspace prefix and snapshot it on each task."""
    _require_mysql(dialect)
    create_table_if_missing(
        conn, dialect, "task_identifier_configs",
        "id INT PRIMARY KEY, prefix VARCHAR(10) NOT NULL DEFAULT 'TASK', "
        "updated_by VARCHAR(64) NOT NULL DEFAULT 'system', "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
    )
    add_column_if_missing(conn, dialect, "work_items", "identifier_prefix",
                          "VARCHAR(10) NOT NULL DEFAULT 'TASK'")
    conn.cursor().execute(
        "INSERT IGNORE INTO task_identifier_configs (id, prefix, updated_by) "
        "VALUES (1, 'TASK', 'system')"
    )


def m121_workspace_scoped_task_identifiers(conn, dialect: str) -> None:
    """Introduce workspace membership and move task numbering into a workspace row."""
    _require_mysql(dialect)
    create_table_if_missing(
        conn, dialect, "workspaces",
        "id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(128) NOT NULL, "
        "slug VARCHAR(64) NOT NULL, description TEXT NOT NULL, "
        "issue_prefix VARCHAR(10) NOT NULL, issue_counter INT NOT NULL DEFAULT 0, "
        "created_by VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE KEY ux_workspaces_slug (slug)",
    )
    create_table_if_missing(
        conn, dialect, "workspace_members",
        "id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, "
        "user_id VARCHAR(64) NOT NULL, role VARCHAR(16) NOT NULL DEFAULT 'member', "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_workspace_members_workspace_user (workspace_id, user_id), "
        "INDEX ix_workspace_members_user_id (user_id), "
        "CONSTRAINT fk_workspace_members_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces(id) ON DELETE CASCADE",
    )
    add_column_if_missing(conn, dialect, "work_items", "workspace_id", "INT NULL")
    add_column_if_missing(conn, dialect, "work_items", "number", "INT NULL")

    prefix = "TASK"
    if _table_exists(conn, dialect, "task_identifier_configs"):
        row = conn.cursor()
        row.execute("SELECT prefix FROM task_identifier_configs WHERE id=1")
        existing = row.fetchone()
        if existing and existing[0]:
            prefix = str(existing[0]).upper()

    cur = conn.cursor()
    cur.execute(
        "INSERT IGNORE INTO workspaces "
        "(id, name, slug, description, issue_prefix, issue_counter, created_by) "
        "SELECT 1, '默认工作区', 'default', '', %s, "
        "COALESCE((SELECT MAX(id) FROM work_items), 0), 'system'",
        (prefix,),
    )
    if _table_exists(conn, dialect, "app_users"):
        cur.execute(
            "INSERT IGNORE INTO workspace_members (workspace_id, user_id, role) "
            "SELECT 1, id, CASE WHEN role='admin' THEN 'admin' ELSE 'member' END "
            "FROM app_users WHERE active IS NULL OR active=1"
        )
    if _table_exists(conn, dialect, "work_items"):
        cur.execute(
            "UPDATE work_items SET workspace_id=1, number=id, identifier_prefix=%s "
            "WHERE workspace_id IS NULL OR number IS NULL",
            (prefix,),
        )
        cur.execute("ALTER TABLE work_items MODIFY workspace_id INT NOT NULL")
        cur.execute("ALTER TABLE work_items MODIFY number INT NOT NULL")
        create_index_if_missing(conn, dialect, "ux_work_items_workspace_number", "work_items",
                                "workspace_id,number", unique=True)
        if not _fk_exists(conn, "work_items", "fk_work_items_workspace"):
            cur.execute(
                "ALTER TABLE work_items ADD CONSTRAINT fk_work_items_workspace "
                "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT"
            )


def m122_conversation_workspace_context(conn, dialect: str) -> None:
    """Persist the workspace that owns a chat conversation and its queued tools."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "conversations", "workspace_id", "INT NULL")
    cur = conn.cursor()
    cur.execute("UPDATE conversations SET workspace_id=1 WHERE workspace_id IS NULL")
    cur.execute("ALTER TABLE conversations MODIFY workspace_id INT NOT NULL DEFAULT 1")
    create_index_if_missing(conn, dialect, "ix_conversations_workspace_id", "conversations", "workspace_id")
    if not _fk_exists(conn, "conversations", "fk_conversations_workspace"):
        cur.execute(
            "ALTER TABLE conversations ADD CONSTRAINT fk_conversations_workspace "
            "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT"
        )


def m123_approval_workspace_context(conn, dialect: str) -> None:
    """Scope pending human decisions to the workspace that initiated them."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "human_approvals", "workspace_id", "INT NULL")
    cur = conn.cursor()
    if _table_exists(conn, dialect, "work_items"):
        cur.execute(
            "UPDATE human_approvals a JOIN work_items w "
            "ON a.task_id REGEXP '^[0-9]+$' AND w.id=CAST(a.task_id AS UNSIGNED) "
            "SET a.workspace_id=w.workspace_id WHERE a.workspace_id IS NULL"
        )
    cur.execute("UPDATE human_approvals SET workspace_id=1 WHERE workspace_id IS NULL")
    cur.execute("ALTER TABLE human_approvals MODIFY workspace_id INT NOT NULL DEFAULT 1")
    create_index_if_missing(conn, dialect, "ix_human_approvals_workspace_id", "human_approvals", "workspace_id")
    if not _fk_exists(conn, "human_approvals", "fk_human_approvals_workspace"):
        cur.execute(
            "ALTER TABLE human_approvals ADD CONSTRAINT fk_human_approvals_workspace "
            "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT"
        )


def m124_automation_run_workspace_context(conn, dialect: str) -> None:
    """Persist the workspace chosen by a human automation-run request."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "automation_runs", "workspace_id", "INT NULL")
    cur = conn.cursor()
    cur.execute("UPDATE automation_runs SET workspace_id=1 WHERE workspace_id IS NULL")
    cur.execute("ALTER TABLE automation_runs MODIFY workspace_id INT NOT NULL DEFAULT 1")
    create_index_if_missing(conn, dialect, "ix_automation_runs_workspace_id",
                            "automation_runs", "workspace_id")
    if not _fk_exists(conn, "automation_runs", "fk_automation_runs_workspace"):
        cur.execute(
            "ALTER TABLE automation_runs ADD CONSTRAINT fk_automation_runs_workspace "
            "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT"
        )


def m125_public_knowledge_source_mounts(conn, dialect: str) -> None:
    """Add private-by-default knowledge visibility and typed Project/Agent references."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "knowledge_sources", "visibility",
                          "VARCHAR(16) NOT NULL DEFAULT 'private'")
    create_index_if_missing(conn, dialect, "ix_knowledge_sources_visibility",
                            "knowledge_sources", "visibility")
    create_table_if_missing(conn, dialect, "project_knowledge_source_mounts",
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, "
        "project_id INT NOT NULL, knowledge_source_id INT NOT NULL, "
        "mounted_by VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT ux_project_knowledge_source_mount UNIQUE (project_id, knowledge_source_id), "
        "INDEX ix_project_knowledge_source_mounts_project_id (project_id), "
        "INDEX ix_project_knowledge_source_mounts_source_id (knowledge_source_id), "
        "CONSTRAINT fk_project_knowledge_source_mounts_project FOREIGN KEY (project_id) "
        "REFERENCES projects(id) ON DELETE CASCADE, "
        "CONSTRAINT fk_project_knowledge_source_mounts_source FOREIGN KEY (knowledge_source_id) "
        "REFERENCES knowledge_sources(id) ON DELETE CASCADE")
    create_table_if_missing(conn, dialect, "agent_knowledge_source_mounts",
        "id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, "
        "agent_id INT NOT NULL, knowledge_source_id INT NOT NULL, "
        "mounted_by VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT ux_agent_knowledge_source_mount UNIQUE (agent_id, knowledge_source_id), "
        "INDEX ix_agent_knowledge_source_mounts_agent_id (agent_id), "
        "INDEX ix_agent_knowledge_source_mounts_source_id (knowledge_source_id), "
        "CONSTRAINT fk_agent_knowledge_source_mounts_agent FOREIGN KEY (agent_id) "
        "REFERENCES agents(id) ON DELETE CASCADE, "
        "CONSTRAINT fk_agent_knowledge_source_mounts_source FOREIGN KEY (knowledge_source_id) "
        "REFERENCES knowledge_sources(id) ON DELETE CASCADE")


def m126_scene_run_project_workspace_context(conn, dialect: str) -> None:
    """Persist the project and workspace inherited by a scene invocation."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "scene_runs", "project_id", "INT NULL")
    add_column_if_missing(conn, dialect, "scene_runs", "workspace_id", "INT NULL")
    cur = conn.cursor()
    if _table_exists(conn, dialect, "messages") and _table_exists(conn, dialect, "conversations"):
        cur.execute(
            "UPDATE scene_runs sr JOIN messages m ON m.id=sr.source_message_id "
            "JOIN conversations c ON c.id=m.conversation_id "
            "SET sr.project_id=c.project_id, sr.workspace_id=c.workspace_id "
            "WHERE sr.project_id IS NULL AND sr.workspace_id IS NULL"
        )
    cur.execute("UPDATE scene_runs SET workspace_id=1 WHERE workspace_id IS NULL")
    cur.execute("ALTER TABLE scene_runs MODIFY workspace_id INT NOT NULL DEFAULT 1")
    create_index_if_missing(conn, dialect, "ix_scene_runs_project_id", "scene_runs", "project_id")
    create_index_if_missing(conn, dialect, "ix_scene_runs_workspace_id", "scene_runs", "workspace_id")


def m127_automation_delivery_workspace_context(conn, dialect: str) -> None:
    """Scope automation delivery ledger rows to the workspace that received them."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "automation_deliveries", "workspace_id", "INT NULL")
    cur = conn.cursor()
    cur.execute(
        "UPDATE automation_deliveries d "
        "LEFT JOIN automation_runs r ON r.id=d.run_id "
        "SET d.workspace_id=COALESCE(r.workspace_id, 1) "
        "WHERE d.workspace_id IS NULL"
    )
    cur.execute("ALTER TABLE automation_deliveries MODIFY workspace_id INT NOT NULL DEFAULT 1")
    create_index_if_missing(conn, dialect, "ix_automation_deliveries_workspace_id",
                            "automation_deliveries", "workspace_id")
    if not _fk_exists(conn, "automation_deliveries", "fk_automation_deliveries_workspace"):
        cur.execute(
            "ALTER TABLE automation_deliveries ADD CONSTRAINT fk_automation_deliveries_workspace "
            "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT"
        )


def m128_task_status_catalog(conn, dialect: str) -> None:
    """Create the workspace task status catalog and seed immutable built-ins."""
    _require_mysql(dialect)
    if _table_exists(conn, dialect, "work_items"):
        cur = conn.cursor()
        cur.execute(
            "SELECT character_maximum_length FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='work_items' AND column_name='status'"
        )
        length = cur.fetchone()
        if length is not None and int(length[0] or 0) < 32:
            cur.execute("ALTER TABLE work_items MODIFY status VARCHAR(32) NOT NULL")
    create_table_if_missing(conn, dialect, "task_status_catalog",
        "id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, "
        "status_key VARCHAR(32) NOT NULL, name VARCHAR(64) NOT NULL, "
        "category VARCHAR(16) NOT NULL, description VARCHAR(256) NOT NULL DEFAULT '', "
        "color VARCHAR(16) NOT NULL DEFAULT '#64748b', icon VARCHAR(32) NULL, "
        "is_system TINYINT(1) NOT NULL DEFAULT 0, position INT NOT NULL DEFAULT 0, "
        "archived_at DATETIME NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, "
        "UNIQUE KEY ux_task_status_workspace_key (workspace_id, status_key), "
        "INDEX ix_task_status_workspace_order (workspace_id, archived_at, position)")
    if _table_exists(conn, dialect, "workspaces") and not _fk_exists(
            conn, "task_status_catalog", "fk_task_status_catalog_workspace"):
        conn.cursor().execute(
            "ALTER TABLE task_status_catalog ADD CONSTRAINT fk_task_status_catalog_workspace "
            "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE"
        )
    if not _table_exists(conn, dialect, "workspaces"):
        return
    builtins = (
        ("backlog", "Backlog", "unstarted"),
        ("todo", "Todo", "unstarted"),
        ("in_progress", "In Progress", "started"),
        ("in_review", "In Review", "started"),
        ("blocked", "Blocked", "started"),
        ("done", "Done", "done"),
        ("cancelled", "Cancelled", "closed"),
    )
    cur = conn.cursor()
    cur.execute("SELECT id FROM workspaces")
    for workspace_row in cur.fetchall():
        workspace_id = workspace_row[0]
        for position, (key, name, category) in enumerate(builtins):
            cur.execute(
                "INSERT INTO task_status_catalog "
                "(workspace_id, status_key, name, category, is_system, position, created_at, updated_at) "
                "SELECT %s, %s, %s, %s, 1, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP FROM DUAL "
                "WHERE NOT EXISTS (SELECT 1 FROM task_status_catalog "
                "WHERE workspace_id=%s AND status_key=%s)",
                (workspace_id, key, name, category, position, workspace_id, key),
            )


def m129_user_profile_preferences(conn, dialect: str) -> None:
    """Persist the self-service profile fields exposed by Mutica's /api/me."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "app_users", "language", "VARCHAR(16) NULL")
    add_column_if_missing(conn, dialect, "app_users", "timezone", "VARCHAR(64) NULL")
    add_column_if_missing(conn, dialect, "app_users", "profile_description", "TEXT NULL")


def m130_notification_preferences(conn, dialect: str) -> None:
    """Create per-user, per-workspace notification preference storage."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "notification_preferences",
        "id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, "
        "user_id VARCHAR(64) NOT NULL, preferences JSON NOT NULL, updated_at DATETIME NOT NULL, "
        "UNIQUE KEY ux_notification_preferences_workspace_user (workspace_id, user_id), "
        "INDEX ix_notification_preferences_user_id (user_id), "
        "CONSTRAINT fk_notification_preferences_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces(id) ON DELETE CASCADE")


def m131_workspace_editable_details(conn, dialect: str) -> None:
    """Add the metadata fields Mutica exposes through workspace GET/PATCH."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "workspaces", "context", "TEXT NULL")
    add_column_if_missing(conn, dialect, "workspaces", "settings", "JSON NULL")
    add_column_if_missing(conn, dialect, "workspaces", "repos", "JSON NULL")
    add_column_if_missing(conn, dialect, "workspaces", "avatar_url", "VARCHAR(2048) NULL")


def m132_workspace_invitations(conn, dialect: str) -> None:
    """Persist email identity and the workspace invitation lifecycle."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "app_users", "email", "VARCHAR(320) NULL")
    create_index_if_missing(conn, dialect, "uq_app_users_email", "app_users", "email", unique=True)
    create_table_if_missing(conn, dialect, "workspace_invitations",
        "id VARCHAR(36) PRIMARY KEY, workspace_id INT NOT NULL, inviter_id VARCHAR(64) NOT NULL, "
        "invitee_email VARCHAR(320) NOT NULL, invitee_user_id VARCHAR(64) NULL, "
        "role VARCHAR(16) NOT NULL, status VARCHAR(16) NOT NULL, pending_email VARCHAR(320) NULL, "
        "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, expires_at DATETIME NOT NULL, "
        "UNIQUE KEY ux_workspace_invitations_pending_email (workspace_id, pending_email), "
        "INDEX ix_workspace_invitations_workspace_status (workspace_id, status), "
        "INDEX ix_workspace_invitations_invitee (invitee_user_id, invitee_email), "
        "CONSTRAINT fk_workspace_invitations_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces(id) ON DELETE CASCADE")


def m133_workspace_share_links(conn, dialect: str) -> None:
    """Persist revocable, optionally bounded workspace invitation links."""
    _require_mysql(dialect)
    create_table_if_missing(conn, dialect, "workspace_share_links",
        "id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NOT NULL, "
        "code VARCHAR(24) NOT NULL, created_by VARCHAR(64) NOT NULL, "
        "role VARCHAR(16) NOT NULL, expires_at DATETIME NULL, max_uses INT NULL, "
        "use_count INT NOT NULL DEFAULT 0, is_active BOOLEAN NOT NULL DEFAULT TRUE, "
        "created_at DATETIME NOT NULL, UNIQUE KEY ux_workspace_share_links_code (code), "
        "INDEX ix_workspace_share_links_workspace (workspace_id), "
        "INDEX ix_workspace_share_links_active_code (is_active, code), "
        "CONSTRAINT fk_workspace_share_links_workspace FOREIGN KEY (workspace_id) "
        "REFERENCES workspaces(id) ON DELETE CASCADE")


def m134_task_run_transcript_project_snapshot(conn, dialect: str) -> None:
    """Bind newly linked task transcripts to their project context."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "work_item_runs", "project_id_snapshot", "INT NULL")
    add_column_if_missing(conn, dialect, "work_item_runs", "project_snapshot_recorded",
                          "BOOLEAN NOT NULL DEFAULT 0")


def m135_automation_workspace_ownership(conn, dialect: str) -> None:
    """Bind legacy automations to the legacy default workspace.

    Before this migration automations had no workspace identity, so there is no
    safe per-record ownership signal to infer. Preserve every existing rule in
    `workspaces.slug='default'` (the workspace established by migration 121);
    all existing runs/deliveries retain their already-recorded workspace_id.
    """
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "automations"):
        return
    add_column_if_missing(conn, dialect, "automations", "workspace_id", "INT NULL")
    if not _table_exists(conn, dialect, "workspaces"):
        return
    cur = conn.cursor()
    cur.execute("SELECT id FROM workspaces WHERE slug='default' LIMIT 1")
    default = cur.fetchone()
    default_id = int(default[0]) if default else 1
    cur.execute("UPDATE automations SET workspace_id=%s WHERE workspace_id IS NULL",
                (default_id,))
    cur.execute("ALTER TABLE automations MODIFY workspace_id INT NOT NULL DEFAULT 1")
    create_index_if_missing(conn, dialect, "ix_automations_workspace_id",
                            "automations", "workspace_id")
    add_fk_if_missing(conn, "automations", "fk_automations_workspace",
                      "FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT")


def m136_automation_replay_idempotency(conn, dialect: str) -> None:
    """Persist optional manual replay request keys without rewriting old replay history."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "automation_deliveries",
                          "replay_idempotency_key",
                          "VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL")
    create_index_if_missing(
        conn, dialect, "ux_automation_delivery_replay_idempotency",
        "automation_deliveries", "replayed_from,replay_idempotency_key", unique=True,
    )


def m137_automation_manual_run_idempotency_bytes(conn, dialect: str) -> None:
    """Match Mutica's 255-byte manual trigger idempotency key contract."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "automation_runs"):
        return
    if "idempotency_key" not in set(_columns(conn, dialect, "automation_runs")):
        add_column_if_missing(conn, dialect, "automation_runs", "idempotency_key",
                              "VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL")
        return
    conn.cursor().execute(
        "ALTER TABLE automation_runs MODIFY COLUMN idempotency_key "
        "VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL"
    )


def m138_agent_visibility(conn, dialect: str) -> None:
    """Persist Agent public/private sharing so withdrawals take effect immediately."""
    add_column_if_missing(conn, dialect, "agents", "visibility",
                          "VARCHAR(16) NOT NULL DEFAULT 'private'")


def m139_inbox_actor_snapshot(conn, dialect: str) -> None:
    """Record who triggered each merged inbox item; legacy actors stay unknown."""
    add_column_if_missing(conn, dialect, "inbox_items", "actor_type", "VARCHAR(16) NULL")
    add_column_if_missing(conn, dialect, "inbox_items", "actor_id", "VARCHAR(64) NULL")


def down_m137_automation_manual_run_idempotency_bytes(conn, dialect: str) -> None:
    """Refuse downgrade if persisted keys would exceed the old column width."""
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, "automation_runs") or \
            "idempotency_key" not in set(_columns(conn, dialect, "automation_runs")):
        return
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM automation_runs WHERE CHAR_LENGTH(idempotency_key) > 128 LIMIT 1"
    )
    row = cursor.fetchone()
    if row:
        raise RuntimeError("不能回滚：已有手动运行幂等键超过旧列的 128 个字符")
    conn.cursor().execute(
        "ALTER TABLE automation_runs MODIFY COLUMN idempotency_key VARCHAR(128) NULL"
    )


def _widen_text_column_to_mediumtext(conn, dialect: str, table: str, column: str) -> bool:
    _require_mysql(dialect)
    if not _table_exists(conn, dialect, table):
        return False
    cur = conn.cursor()
    cur.execute("SELECT data_type, is_nullable FROM information_schema.columns "
                "WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s",
                (table, column))
    row = cur.fetchone()
    if row is None or str(row[0]).lower() not in {"tinytext", "text"}:
        return False
    nullable = "NULL" if str(row[1]).upper() == "YES" else "NOT NULL"
    cur.execute(f"ALTER TABLE `{table}` MODIFY `{column}` MEDIUMTEXT {nullable}")
    return True


def m209_task_group_bindings(conn, dialect):
    conn.cursor().execute("""CREATE TABLE IF NOT EXISTS task_group_bindings (
        task_id INT NOT NULL PRIMARY KEY,
        conversation_id INT NOT NULL,
        grantor_id VARCHAR(64) NOT NULL,
        creator_id VARCHAR(64) NOT NULL,
        members_json JSON NOT NULL,
        INDEX ix_task_group_bindings_conversation_id (conversation_id),
        FOREIGN KEY (task_id) REFERENCES work_items(id) ON DELETE CASCADE,
        FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")


def _down_m209_task_group_bindings(conn, dialect):
    if conn.cursor().execute('SELECT 1 FROM task_group_bindings LIMIT 1'):
        raise RollbackNotSupported('任务群共享授权仍存在，拒绝删除')
    conn.cursor().execute('DROP TABLE IF EXISTS task_group_bindings')


def m210_sync_server_and_shared_runtimes(conn, dialect):
    _require_mysql(dialect)
    add_column_if_missing(
        conn, dialect, "runtime_registry", "host_kind",
        "VARCHAR(24) NOT NULL DEFAULT 'local_cli'",
    )
    add_column_if_missing(
        conn, dialect, "runtime_registry", "shared_scope",
        "VARCHAR(24) NOT NULL DEFAULT 'private'",
    )
    add_column_if_missing(
        conn, dialect, "runtime_registry", "accepting",
        "TINYINT(1) NOT NULL DEFAULT 1",
    )


def _down_m210_sync_server_and_shared_runtimes(conn, dialect):
    _require_mysql(dialect)
    drop_column_if_exists(conn, dialect, "runtime_registry", "accepting")
    drop_column_if_exists(conn, dialect, "runtime_registry", "shared_scope")
    drop_column_if_exists(conn, dialect, "runtime_registry", "host_kind")


def m211_decision_orchestrator_and_audit(conn, dialect):
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "decision_models", "purpose", "TEXT NULL")
    add_column_if_missing(conn, dialect, "decision_models", "scene_tags", "JSON NULL")
    add_column_if_missing(conn, dialect, "decision_models", "auto_selectable", "TINYINT(1) NOT NULL DEFAULT 0")
    create_table_if_missing(
        conn, dialect, "decision_audit_logs",
        "id INT AUTO_INCREMENT PRIMARY KEY, "
        "owner_id VARCHAR(64) NOT NULL DEFAULT '', "
        "model_id INT NULL, "
        "model_name VARCHAR(128) NOT NULL DEFAULT '', "
        "binding VARCHAR(32) NOT NULL DEFAULT 'route', "
        "outcome VARCHAR(32) NOT NULL DEFAULT 'selected', "
        "fallback_reason VARCHAR(160) NOT NULL DEFAULT '', "
        "selected_id VARCHAR(64) NULL, "
        "confidence DOUBLE NULL, "
        "latency_ms INT NULL, "
        "escalated TINYINT(1) NOT NULL DEFAULT 0, "
        "candidate_count INT NOT NULL DEFAULT 0, "
        "probabilities_json JSON NULL, "
        "input_sha256 VARCHAR(64) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, "
        "KEY ix_decision_audit_owner (owner_id), "
        "KEY ix_decision_audit_binding (binding), "
        "KEY ix_decision_audit_created (created_at)",
    )


def _down_m211_decision_orchestrator_and_audit(conn, dialect):
    _require_mysql(dialect)
    drop_table_if_exists(conn, dialect, "decision_audit_logs")
    drop_column_if_exists(conn, dialect, "decision_models", "auto_selectable")
    drop_column_if_exists(conn, dialect, "decision_models", "scene_tags")
    drop_column_if_exists(conn, dialect, "decision_models", "purpose")


def m212_finetune_three_source_recipe(conn, dialect):
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "finetune_batches", "train_method", "VARCHAR(24) NOT NULL DEFAULT 'lora'")
    add_column_if_missing(conn, dialect, "finetune_batches", "recipe_json", "JSON NULL")
    add_column_if_missing(conn, dialect, "finetune_batches", "data_capabilities", "INT NOT NULL DEFAULT 0")
    add_column_if_missing(conn, dialect, "finetune_batches", "data_knowledge", "INT NOT NULL DEFAULT 0")


def _down_m212_finetune_three_source_recipe(conn, dialect):
    _require_mysql(dialect)
    drop_column_if_exists(conn, dialect, "finetune_batches", "data_knowledge")
    drop_column_if_exists(conn, dialect, "finetune_batches", "data_capabilities")
    drop_column_if_exists(conn, dialect, "finetune_batches", "recipe_json")
    drop_column_if_exists(conn, dialect, "finetune_batches", "train_method")


def m213_four_entity_acl_and_kb_decouple(conn, dialect):
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "knowledge_sources", "workspace_id", "INT NULL")
    add_column_if_missing(conn, dialect, "knowledge_sources", "project_id", "INT NULL")
    if _table_exists(conn, dialect, "knowledge_sources") and "agent_id" in _columns(conn, dialect, "knowledge_sources"):
        conn.cursor().execute("ALTER TABLE knowledge_sources MODIFY COLUMN agent_id INT NULL")
    create_table_if_missing(
        conn, dialect, "resource_acl_grants",
        "id INT AUTO_INCREMENT PRIMARY KEY, "
        "workspace_id INT NOT NULL DEFAULT 1, "
        "resource_type VARCHAR(32) NOT NULL, "
        "resource_id INT NOT NULL, "
        "subject_type VARCHAR(16) NOT NULL, "
        "subject_id VARCHAR(64) NOT NULL, "
        "permission VARCHAR(16) NOT NULL DEFAULT 'read', "
        "granted_by VARCHAR(64) NOT NULL, "
        "created_at DATETIME NOT NULL, "
        "UNIQUE KEY ux_resource_acl_grant_identity (workspace_id, resource_type, resource_id, subject_type, subject_id), "
        "KEY ix_resource_acl_resource (workspace_id, resource_type, resource_id), "
        "KEY ix_resource_acl_subject (workspace_id, subject_type, subject_id)",
    )


def _down_m213_four_entity_acl_and_kb_decouple(conn, dialect):
    _require_mysql(dialect)
    drop_table_if_exists(conn, dialect, "resource_acl_grants")
    drop_column_if_exists(conn, dialect, "knowledge_sources", "project_id")
    drop_column_if_exists(conn, dialect, "knowledge_sources", "workspace_id")


def m214_task_pr_resolve_pins(conn, dialect):
    _require_mysql(dialect)
    add_column_if_missing(
        conn, dialect, "work_item_comments", "resolved_at",
        "DATETIME NULL",
    )
    add_column_if_missing(
        conn, dialect, "work_item_comments", "resolved_by",
        "VARCHAR(64) NULL",
    )
    create_table_if_missing(
        conn, dialect, "work_item_pins",
        "id INT AUTO_INCREMENT PRIMARY KEY, "
        "workspace_id INT NOT NULL DEFAULT 1, "
        "user_id VARCHAR(64) NOT NULL, "
        "work_item_id INT NOT NULL, "
        "created_at DATETIME NOT NULL, "
        "UNIQUE KEY ux_work_item_pins_user_item (workspace_id, user_id, work_item_id), "
        "KEY ix_work_item_pins_user_created (workspace_id, user_id, created_at), "
        "CONSTRAINT fk_work_item_pins_item FOREIGN KEY (work_item_id) REFERENCES work_items(id) ON DELETE CASCADE",
    )
    create_table_if_missing(
        conn, dialect, "work_item_pull_requests",
        "id INT AUTO_INCREMENT PRIMARY KEY, "
        "workspace_id INT NOT NULL DEFAULT 1, "
        "work_item_id INT NOT NULL, "
        "provider VARCHAR(32) NOT NULL DEFAULT 'github', "
        "repo VARCHAR(160) NOT NULL DEFAULT '', "
        "pr_number INT NULL, "
        "title VARCHAR(255) NOT NULL, "
        "url VARCHAR(512) NOT NULL, "
        "branch VARCHAR(160) NOT NULL DEFAULT '', "
        "state VARCHAR(24) NOT NULL DEFAULT 'open', "
        "author VARCHAR(80) NOT NULL DEFAULT '', "
        "created_by VARCHAR(64) NOT NULL DEFAULT '', "
        "created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL, "
        "KEY ix_work_item_prs_work_item_id (work_item_id), "
        "KEY ix_work_item_prs_workspace_id (workspace_id), "
        "CONSTRAINT fk_work_item_prs_item FOREIGN KEY (work_item_id) REFERENCES work_items(id) ON DELETE CASCADE",
    )


def _down_m214_task_pr_resolve_pins(conn, dialect):
    _require_mysql(dialect)
    drop_table_if_exists(conn, dialect, "work_item_pull_requests")
    drop_table_if_exists(conn, dialect, "work_item_pins")
    drop_column_if_exists(conn, dialect, "work_item_comments", "resolved_by")
    drop_column_if_exists(conn, dialect, "work_item_comments", "resolved_at")


def m215_requirement_specs(conn, dialect):
    _require_mysql(dialect)
    create_table_if_missing(
        conn, dialect, "requirement_specs",
        "id INT AUTO_INCREMENT PRIMARY KEY, "
        "workspace_id INT NOT NULL, "
        "project_id INT NULL, "
        "team_id VARCHAR(64) NULL, "
        "creator_id VARCHAR(64) NOT NULL, "
        "title VARCHAR(255) NOT NULL, "
        "raw_input TEXT NOT NULL, "
        "summary TEXT NOT NULL, "
        "subtasks_json TEXT NOT NULL, "
        "status VARCHAR(24) NOT NULL DEFAULT 'draft', "
        "root_work_item_id INT NULL, "
        "dispatched_at DATETIME NULL, "
        "created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL, "
        "KEY ix_requirement_specs_workspace_created (workspace_id, created_at), "
        "KEY ix_requirement_specs_project_id (project_id), "
        "KEY ix_requirement_specs_creator_id (creator_id), "
        "KEY ix_requirement_specs_status (status)",
    )


def _down_m215_requirement_specs(conn, dialect):
    _require_mysql(dialect)
    drop_table_if_exists(conn, dialect, "requirement_specs")


def m216_l0_extraction_checkpoints(conn, dialect):
    conn.cursor().execute("""CREATE TABLE IF NOT EXISTS l0_extraction_checkpoints (
        conversation_id INTEGER NOT NULL PRIMARY KEY,
        last_message_id INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
    ) ENGINE=InnoDB""")


def m217_observability_context(conn, dialect):
    """Expand telemetry with explicit business context; preserve legacy rows."""
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "chat_runs", "trace_context_json", "JSON NULL")
    add_column_if_missing(conn, dialect, "work_item_runs", "trace_context_json", "TEXT NULL")
    common = {"workspace_id": "INTEGER NULL", "project_id": "INTEGER NULL",
              "task_id": "INTEGER NULL", "run_id": "VARCHAR(80) NULL",
              "conversation_id": "INTEGER NULL", "group_id": "INTEGER NULL",
              "agent_id": "INTEGER NULL", "runtime_registry_id": "INTEGER NULL",
              "source_key": "VARCHAR(191) COLLATE utf8mb4_bin NULL"}
    extra = {
        "session_metrics": {"event_kind": "VARCHAR(24) NOT NULL DEFAULT 'legacy'",
            "trace_id": "VARCHAR(32) NULL", "span_id": "INTEGER NULL",
            "usage_source": "VARCHAR(32) NULL", "cache_read_tokens": "BIGINT NULL",
            "cache_write_tokens": "BIGINT NULL", "cost_usd_ticks": "BIGINT NULL"},
        "trace_spans": {"context_fingerprint": "VARCHAR(64) NULL",
            "started_at": "DATETIME NULL", "finished_at": "DATETIME NULL",
            "error_code": "VARCHAR(64) NULL", "links_json": "TEXT NULL"},
    }
    for table, columns in extra.items():
        if not _table_exists(conn, dialect, table):
            continue
        for name, ddl in {**common, **columns}.items():
            add_column_if_missing(conn, dialect, table, name, ddl)
        _create_unique_index_if_missing(conn, table, f"ux_{table}_source_key", ("source_key",))
        for name in ("workspace_id", "project_id", "task_id", "run_id", "conversation_id", "agent_id"):
            create_index_if_missing(conn, dialect, f"ix_{table}_{name}", table, name)
    if _table_exists(conn, dialect, "session_metrics"):
        for column in ("prompt_tokens", "completion_tokens", "total_tokens"):
            conn.cursor().execute(f"ALTER TABLE session_metrics MODIFY COLUMN {column} BIGINT NULL")
    if _table_exists(conn, dialect, "trace_spans"):
        conn.cursor().execute("ALTER TABLE trace_spans MODIFY COLUMN tokens BIGINT NOT NULL")


def m220_observability_attempt(conn, dialect):
    add_column_if_missing(conn, dialect, "trace_spans", "attempt", "INT NOT NULL DEFAULT 0")


def m221_observability_chat_attempt_base(conn, dialect):
    # Initial deployment copied ChatRun's one-based attempts. All new producers
    # now use the zero-based TraceContext convention, including task retries.
    conn.cursor().execute("UPDATE trace_spans SET attempt=attempt-1 WHERE run_id LIKE 'chat:%' AND attempt>0 AND (source_key LIKE 'message:%%' OR source_key LIKE 'chat-run:%%') AND source_key LIKE CONCAT('%%:attempt:',attempt,':%%')")


def m222_automatic_memory_offsets(conn, dialect):
    add_column_if_missing(conn, dialect, "l0_extraction_checkpoints", "next_message_offset", "INT NOT NULL DEFAULT 0")


def m223_automatic_memory_sources(conn, dialect):
    from sqlalchemy.schema import CreateTable
    from sqlalchemy.dialects import mysql
    from models.memory_pipeline import MemoryRunCheckpoint
    conn.cursor().execute(str(CreateTable(MemoryRunCheckpoint.__table__, if_not_exists=True).compile(dialect=mysql.dialect())))
    for name, ddl in {'workspace_id':'INT NULL', 'project_id':'INT NULL', 'agent_id':'INT NULL',
                      'source_context_json':'JSON NULL'}.items():
        add_column_if_missing(conn, dialect, 'memories', name, ddl)
    for name in ('workspace_id', 'project_id', 'agent_id'):
        create_index_if_missing(conn, dialect, f'ix_memories_{name}', 'memories', name)


def m224_memory_lineage(conn, dialect):
    from sqlalchemy.schema import CreateTable
    from sqlalchemy.dialects import mysql
    from models.memory_pipeline import MemoryLineage, MaterializationCursor
    for model in (MemoryLineage, MaterializationCursor):
        conn.cursor().execute(str(CreateTable(model.__table__, if_not_exists=True).compile(dialect=mysql.dialect())))
    add_column_if_missing(conn, dialect, 'memories', 'derivation_key', 'VARCHAR(64) NULL')
    _create_unique_index_if_missing(conn, 'memories', 'ux_memories_derivation_key', ('derivation_key',))


def m225_public_skill_drafts(conn, dialect):
    from sqlalchemy.schema import CreateTable
    from sqlalchemy.dialects import mysql
    from models.skill_draft import SkillDraft
    conn.cursor().execute(str(CreateTable(SkillDraft.__table__, if_not_exists=True).compile(dialect=mysql.dialect())))


def m226_skill_draft_progress(conn, dialect):
    add_column_if_missing(conn, dialect, 'skill_drafts', 'next_offset', 'INT NOT NULL DEFAULT 0')
    add_column_if_missing(conn, dialect, 'skill_drafts', 'progress_json', 'JSON NULL')


def m218_observability_model_source(conn, dialect):
    add_column_if_missing(conn, dialect, "session_metrics", "model_source", "VARCHAR(16) NULL")
    add_column_if_missing(conn, dialect, "work_item_runs", "usage_model_source", "VARCHAR(16) NULL")


def m219_l0_retry_progress(conn, dialect):
    _require_mysql(dialect)
    add_column_if_missing(conn, dialect, "l0_extraction_checkpoints", "last_attempt_at", "DATETIME(6) NULL")
    add_column_if_missing(conn, dialect, "l0_extraction_checkpoints", "next_attempt_at", "DATETIME(6) NULL")
    add_column_if_missing(conn, dialect, "l0_extraction_checkpoints", "last_error_code", "VARCHAR(40) NULL")


MIGRATIONS: list[Migration] = [
    ("001_agent_memories_domain_id", "agent_memories 增加 domain_id（域归属）", m001_agent_memories_domain_id),
    ("002_knowledge_sources_status_file_path", "knowledge_sources 增加 status/file_path", m002_knowledge_sources_status_file_path),
    ("003_knowledge_tags", "新建 knowledge_tags 标签表", m003_knowledge_tags),
    ("004_knowledge_source_tags", "新建 knowledge_source_tags 连接表", m004_knowledge_source_tags),
    ("005_scheduled_tasks", "新建 scheduled_tasks 定时任务表", m005_scheduled_tasks),
    ("006_auth_sessions", "新建 sessions/PAT 令牌表（P0-1 服务端会话）", m006_auth_sessions),
    ("007_cluster_state", "队列落库+租约/心跳，限流/退避/租约/监控偏移四表（P1-7）", m007_cluster_state),
    ("008_alerts_and_queue_merge", "告警落表 + 双队列并表（P1-16）", m008_alerts_and_queue_merge),
    ("009_collab_layer", "任务/运行连接/订阅/收件箱四表（P1-4）", m009_collab_layer),
    ("010_teams_and_squads", "Team/Squad 两实体 + 五类资产归属列（R5）", m010_teams_and_squads),
    ("011_trace_spans_observability", "trace_spans 父子链与产端字段（P2-4）", m011_trace_spans_observability),
    ("012_declarative_api", "change_log 单账本 + resource_conditions（P2-5）", m012_declarative_api),
    ("013_rsi_governance", "记忆四层/提案/可改面/熔断四表（R6/R7）", m013_rsi_governance),
    ("014_rsi_review_and_switches", "记忆因果前缀/防污染 + 晋升评审账 + 类目开关（R6-4/R7-4/R7-5）", m014_rsi_review_and_switches),
    ("015_attribution_columns", "任务/运行归因双列 originator⟂accountable（R8-2）", m015_attribution_columns),
    ("016_domain_attribution_policy", "域级 accountable 策略表（R8-2 剩余面）", m016_domain_attribution_policy),
    ("017_agent_prompt_fields", "Agent 人设三件落库（T-05）", m017_agent_prompt_fields),
    ("018_users_and_audit_tables", "用户档案与审计日志表化（裁定⑦收尾，T-07）", m018_users_and_audit_tables),
    ("019_decision_and_finetune", "决策模型登记 + 微调批次（P4 小模型决策面）", m019_decision_and_finetune),
    ("019_runtime_registry", "运行时发现注册表（§6.28，daemon 上报机器×CLI×协议族）", m019_runtime_registry),
    ("020_tool_skill_files", "工具库多文件技能包（files_json，v23 multica 迁移）", m020_tool_skill_files),
    ("021_tool_skill_files_longtext", "技能文件包拓宽到 MEDIUMTEXT（>64KB 技能包，MySQL）", m021_tool_skill_files_longtext),
    ("022_tool_config_and_squad_role", "工具通用 config + 小队成员 role（v23 multica 迁移）", m022_tool_config_and_squad_role),
    ("023_agent_extra_fields", "Agent 迁移补齐字段（avatar/custom_env/自定义参数/mcp/thinking/服务档/工具白名单）", m023_agent_extra_fields),
    ("024_agent_tools", "Agent ↔ 工具/技能 关联表（multica agent_skill 落点）", m024_agent_tools),
    ("025_automations_center", "自动化中心四表（Runbook/负责人/触发器 + 两级账本，P3-1）", m025_automations_center),
    ("026_memory_dimensions_and_manifests", "记忆表补内容域/生命周期/正文/置信度/静置期/来源链真外键 + 可改面补四个结构字段（D1/D2/D3）", m026_memory_dimensions_and_manifests),
    ("027_improvement_proposals_rename", "提案表名统一为 improvement_proposals + 补五列（D4）", m027_improvement_proposals_rename),
    ("028_governance_ledgers", "三张治理账表：探针证据包 / 作业预算账 / 规则版本账（D5）", m028_governance_ledgers),
    ("029_automation_kind_and_keys", "自动化：api 型触发器 / 投递两键分开记账 / 小队引用列（D6/D7）", m029_automation_kind_and_keys),
    ("030_golden_sets", "金标集实体表：冻结/厂牌/指纹落库，影子门改平台校验（D10）", m030_golden_sets),
    ("031_rsi_switch_reason", "类目开关补必填原因与操作人列（D11）", m031_rsi_switch_reason),
    ("032_rsi_global_switch", "rsi_switches 全局总闸行落表：四类目+global（R25-7 · 人工裁定）", m032_rsi_global_switch),
    ("033_squad_shape", "squad 表族形态补：avatar_url / 成员 created_by / leader 表级 FK（MySQL）（R25-11）", m033_squad_shape),
    ("034_queue_shape", "任务队列设计注七列全补（trigger_comment_id 等 4 + is_leader_task/squad_id/workflow_id）（R25-11）", m034_queue_shape),
    ("035_automation_shape", "automations 并发策略/标题模板/created_by + trigger signing_secret（HMAC 前置）（R25-11）", m035_automation_shape),
    ("036_collab_receipts", "mention_targets 收据表 + 订阅泛化列（旧 UNIQUE 保留挂残项）（R25-11）", m036_collab_receipts),
    ("037_im_bindings", "im_bindings 身份绑定表落表（与连接配置分层 · 表先行挂账）（R25-11）", m037_im_bindings),
    ("038_decision_model_base_url", "决策模型补 base_url（云端调用地址）", m038_decision_model_base_url),
    ("039_project_tasks_and_lead", "项目负责人与任务项目归属", m039_project_tasks_and_lead),
    ("040_team_execution_profile", "团队可选执行 Leader 与协作规约", m040_team_execution_profile),
    ("041_migrate_squads_into_teams", "历史小队迁移为可执行团队", m041_migrate_squads_into_teams),
    ("042_agent_scene_binding", "Agent 可选绑定调用场景", m042_agent_scene_binding),
    ("043_unified_team_agent_roster", "团队统一 Agent 成员池与历史小队成员迁移", m043_unified_team_agent_roster),
    ("044_remove_known_mysql_test_teams", "清理已核实的空白 MySQL 测试团队", m044_remove_known_mysql_test_teams),
    ("045_work_item_comments", "任务评论持久化与 Agent 运行结果留痕", m045_work_item_comments),
    ("046_agent_action_receipts", "Agent 团队任务动作幂等账本", m046_agent_action_receipts),
    ("047_team_display_names", "历史小队显示名称统一为团队", m047_team_display_names),
    ("048_human_team_roles", "人类团队角色归并为拥有者与成员", m048_human_team_roles),
    ("049_unique_task_run_id", "任务运行 ID 并发去重", m049_unique_task_run_id),
    ("050_task_run_conversation", "任务运行关联 Agent 对话", m050_task_run_conversation),
    ("051_task_run_cancellation", "任务运行停止请求时间", m051_task_run_cancellation),
    ("052_task_status_events", "任务状态变更独立历史", m052_task_status_events),
    ("053_resource_visibility", "团队、场景和记忆公开权限", m053_resource_visibility),
    ("054_conversation_project", "对话持久化项目上下文归属", m054_conversation_project),
    ("055_task_run_lease", "任务运行心跳与失联恢复", m055_task_run_lease),
    ("056_message_tool_trace", "对话和任务的真实工具调用过程", m056_message_tool_trace),
    ("057_task_run_state_intent", "区分运行主动提交状态与外部停止", m057_task_run_state_intent),
    ("058_conversation_archive", "私密对话归档与恢复", m058_conversation_archive),
    ("059_chat_runs", "聊天输入与持久运行一一对应", m059_chat_runs),
    ("060_chat_run_cancellation", "聊天运行停止请求", m060_chat_run_cancellation),
    ("061_project_memory_spaces", "每项目一个记忆空间及 Agent 显式挂载关系", m061_project_memory_spaces),
    ("062_memory_space_entries", "项目记忆空间资料条目", m062_memory_space_entries),
    ("063_project_memory_documents", "项目记忆空间文件资料及检索分块", m063_project_memory_documents),
    ("064_decision_model_scope_and_secret", "决策模型域范围与加密凭据", m064_decision_model_scope_and_secret),
    ("065_message_chat_triage", "对话消息分诊结果留存", m065_message_chat_triage),
    ("066_chat_run_execution_mode", "聊天队列固定提交时的执行通道", m066_chat_run_execution_mode),
    ("067_chat_events", "聊天生命周期私有事件流", m067_chat_events),
    ("068_scene_runs", "场景调用运行记录与调用者隔离", m068_scene_runs),
    ("069_project_members", "项目成员及私有项目访问授权", m069_project_members),
    ("070_work_item_comment_threads", "任务评论线程与回复关系", m070_work_item_comment_threads),
    ("071_work_item_run_leases", "任务与 Agent 的单并发执行租约", m071_work_item_run_leases),
    ("072_project_resources", "项目代码仓库资源引用", m072_project_resources),
    ("073_runtime_executor_identity", "运行机器独立凭证与心跳身份", m073_runtime_executor_identity),
    ("074_remote_execution_leases", "Agent 运行环境绑定与远程任务租约", m074_remote_execution_leases),
    ("075_execution_events", "任务运行事件流与远程结果凭据", m075_execution_events),
    ("076_local_directory_resources", "执行器绑定的项目本地目录资源", m076_local_directory_resources),
    ("077_editable_task_comments", "任务评论编辑、删除墓碑与版本", m077_editable_task_comments),
    ("078_coalesced_comment_inputs", "任务运行持久化合并评论输入", m078_coalesced_comment_inputs),
    ("079_automation_run_inputs", "自动化触发数据加密暂存供运行器消费", m079_automation_run_inputs),
    ("080_scene_offline_queue", "场景离线排队与节点续跑检查点", m080_scene_offline_queue),
    ("081_automation_offline_queue", "自动化离线排队与聊天消息续跑检查点", m081_automation_offline_queue),
    ("082_domain_finetune_opt_in", "决策模型微调域级显式授权", m082_domain_finetune_opt_in),
    ("083_project_resource_identity_hash", "项目资源使用定长身份索引以兼容 MySQL", m083_project_resource_identity_hash),
    ("084_finetune_dataset_snapshot", "微调批次保存域内脱敏数据快照", m084_finetune_dataset_snapshot),
    ("085_scene_node_checkpoints", "场景节点持久去重与进程中断恢复", m085_scene_node_checkpoints),
    ("086_automation_schedule_retries", "定时自动化运行崩溃后有限退避重试", m086_automation_schedule_retries),
    ("087_automation_inbox_reference", "收件箱通知关联自动化详情", m087_automation_inbox_reference),
    ("088_finetune_execution", "微调工厂 LLaMA-Factory 本机训练任务台账", m088_finetune_execution),
    ("089_project_file_operations", "项目权限范围内的本机文件创建队列", m089_project_file_operations),
    ("090_finetune_evaluation", "微调批次真实评测队列与三指标报告", m090_finetune_evaluation),
    ("091_finetune_evaluation_sets", "微调评测选择冻结回放集", m091_finetune_evaluation_sets),
    ("092_decision_model_versions", "微调模型版本血缘与可回滚部署配置", m092_decision_model_versions),
    ("093_domain_scoped_decision_eval_sets", "决策评测集域隔离与历史运行样例", m093_domain_scoped_decision_eval_sets),
    ("094_automation_collaborators_and_originators", "自动化协作者授权与运行发起人身份", m094_automation_collaborators_and_originators),
    ("095_work_item_child_stages", "子任务可选阶段", m095_work_item_child_stages),
    ("096_automation_run_idempotency", "自动化手动运行请求幂等键", m096_automation_run_idempotency),
    ("097_team_legacy_squad_identity", "团队与旧小队稳定 ID 映射及冲突清单", m097_team_legacy_squad_identity),
    ("098_task_saved_views", "任务看板个人保存视图", m098_task_saved_views),
    ("099_task_metadata", "任务标签与类型化自定义属性", m099_task_metadata),
    ("100_project_planning", "项目规划字段与独立生命周期", m100_project_planning),
    ("101_team_run_provenance", "团队领导者运行的入队角色快照", m101_team_run_provenance),
    ("102_task_start_date", "任务增加可空开始日期", m102_task_start_date),
    ("103_task_position", "任务增加状态列内人工排序位置", m103_task_position),
    ("104_task_priority_level", "任务增加 Mutica 五档优先级", m104_task_priority_level),
    ("105_task_revision", "任务增加聚合 revision 和并发编辑门禁", m105_task_revision),
    ("106_knowledge_source_index_generation", "知识源索引任务增加持久 generation fence", m106_knowledge_source_index_generation),
    ("107_scene_chat_message_idempotency", "同一调用者聊天消息最多创建一次场景运行", m107_scene_chat_message_idempotency),
    ("108_scene_run_cancellation", "场景运行增加持久取消请求", m108_scene_run_cancellation),
    ("109_scene_node_tool_receipts", "场景节点写工具增加持久去重收据", m109_scene_node_tool_receipts),
    ("110_task_page_sort_indexes", "任务默认与项目分页排序索引", m110_task_page_sort_indexes),
    ("111_agent_rsi_memory_mounts", "Agent 显式引用治理记忆", m111_agent_rsi_memory_mounts),
    ("112_rsi_memory_run_snapshots", "按模型调用记录运行时治理记忆版本指纹", m112_rsi_memory_run_snapshots),
    ("113_memory_source_run_fingerprints", "记录 Agent 记忆与项目空间来源版本指纹", m113_memory_source_run_fingerprints),
    ("114_remote_executor_prompt_sources", "远程任务运行记录提示词快照和来源指纹", m114_remote_executor_prompt_sources),
    ("115_channel_callback_receipts", "渠道回调事件持久化去重回执", m115_channel_callback_receipts),
    ("116_channel_conversation_identity", "渠道外部对话身份并发唯一约束", m116_channel_conversation_identity),
    ("117_automation_delivery_replay", "Webhook 投递加密输入与运行关联", m117_automation_delivery_replay),
    ("118_channel_callback_claims", "渠道回调租约 fencing 与唯一 ChatRun admission 锚点", m118_channel_callback_claims),
    ("119_channel_outbound_deliveries", "渠道回复持久投递意图、租约和结果账本", m119_channel_outbound_deliveries),
    ("120_task_identifier_prefix", "任务编号前缀和稳定任务序号", m120_task_identifier_prefix),
    ("121_workspace_scoped_task_identifiers", "workspace 成员及 workspace 任务编号", m121_workspace_scoped_task_identifiers),
    ("122_conversation_workspace_context", "会话持久化 workspace 上下文", m122_conversation_workspace_context),
    ("123_approval_workspace_context", "审批请求持久化 workspace 上下文", m123_approval_workspace_context),
    ("124_automation_run_workspace_context", "自动化运行持久化 workspace 上下文", m124_automation_run_workspace_context),
    ("125_public_knowledge_source_mounts", "知识源公开范围与项目/Agent 实时引用", m125_public_knowledge_source_mounts),
    ("126_scene_run_project_workspace_context", "场景运行继承项目与工作区上下文", m126_scene_run_project_workspace_context),
    ("127_automation_delivery_workspace_context", "自动化投递记录持久化工作区上下文", m127_automation_delivery_workspace_context),
    ("128_task_status_catalog", "工作区任务状态目录及七个内置状态", m128_task_status_catalog),
    ("129_user_profile_preferences", "用户自助资料、语言和时区偏好", m129_user_profile_preferences),
    ("130_notification_preferences", "用户按工作区配置通知类别偏好", m130_notification_preferences),
    ("131_workspace_editable_details", "工作区上下文、设置、仓库和头像资料", m131_workspace_editable_details),
    ("132_workspace_invitations", "工作区邮箱邀请、接受、拒绝和撤销", m132_workspace_invitations),
    ("133_workspace_share_links", "工作区分享链接、匿名预览和限次加入", m133_workspace_share_links),
    ("134_task_run_transcript_project_snapshot", "任务运行 transcript 绑定 workspace/project 上下文",
     m134_task_run_transcript_project_snapshot),
    ("135_automation_workspace_ownership", "自动化归属工作区并回填历史规则到 default",
     m135_automation_workspace_ownership),
    ("136_automation_replay_idempotency", "自动化人工重放按原投递和请求键幂等去重",
     m136_automation_replay_idempotency),
    ("137_automation_manual_run_idempotency_bytes", "自动化手动运行幂等键按 255 UTF-8 字节限制",
     m137_automation_manual_run_idempotency_bytes),
    ("138_agent_visibility", "Agent 公开范围与即时撤权", m138_agent_visibility),
    ("139_inbox_actor_snapshot", "收件箱通知触发者快照", m139_inbox_actor_snapshot),
    ("140_project_workspace_scope", "项目归属单一工作区并校验旧数据", m140_project_workspace_scope),
    ("141_workspace_file_cleanup_ledger", "工作区删除后的私有上传文件可重试清理", m141_workspace_file_cleanup_ledger),
    ("142_scene_run_workspace_fence", "场景运行 admission 与工作区删除互斥围栏", m142_scene_run_workspace_fence),
    ("143_inbox_notification_events", "收件箱保留事件并按任务分组展示", m143_inbox_notification_events),
    ("144_chat_session_pinning", "私密对话会话置顶与优先排序", m144_chat_session_pinning),
    ("145_chat_unread_cursor", "私密会话回复未读计数与已读游标", m145_chat_unread_cursor),
    ("146_work_item_comment_reactions", "任务评论 emoji 回应", m146_work_item_comment_reactions),
    ("147_work_item_reactions", "任务本体 emoji 回应", m147_work_item_reactions),
    ("148_agent_tool_enabled", "Agent 技能绑定可暂停和恢复", m148_agent_tool_enabled),
    ("149_workspace_mcp", "工作区 MCP 资源库与按工作区 Agent 授权", m149_workspace_mcp),
    ("150_agent_upload_cleanup_ledger", "Agent 知识源上传文件删除持久重试", m150_agent_upload_cleanup_ledger),
    ("151_finetune_source_consent", "对话和记忆训练来源逐项授权及撤回围栏", m151_finetune_source_consent),
    ("152_finetune_artifact_cleanup_ledger", "微调训练输入和模型产物撤回后可重试清理", m152_finetune_artifact_cleanup_ledger),
    ("153_finetune_training_labels", "授权对话的人工决策标签和训练来源追踪", m153_finetune_training_labels),
    ("154_chat_agent_pinning", "对话中心按用户固定 Agent", m154_chat_agent_pinning),
    ("155_chat_turn_agent", "持久化每轮对话所选 Agent 并支持会话内接力", m155_chat_turn_agent),
    ("156_chat_run_priority", "聊天队列支持用户指定下一条运行", m156_chat_run_priority),
    ("157_chat_run_clear_history", "已清空队列运行保留状态并删除消息内容", m157_chat_run_clear_history),
    ("158_chat_draft_restores", "停止中的聊天输入可在刷新后由本人恢复", m158_chat_draft_restores),
    ("159_chat_run_draft_restore_reason", "区分用户停止与系统取消的草稿恢复语义", m159_chat_run_draft_restore_reason),
    ("160_workspace_runtime_profiles", "工作区级外部运行时启动配置", m160_workspace_runtime_profiles),
    ("161_agent_workspace_runtime_profile", "Agent 工作区与运行时配置绑定", m161_agent_workspace_runtime_profile),
    ("162_runtime_registry_profile_identity", "运行时注册记录区分 workspace profile 身份", m162_runtime_registry_profile_identity),
    ("163_workspace_quick_actions", "工作区任务快捷操作定义", m163_workspace_quick_actions),
    ("164_comment_quick_action_attribution", "任务评论记录快捷操作来源", m164_comment_quick_action_attribution),
    ("165_product_feedback", "登录用户提交产品反馈及限频", m165_product_feedback),
    ("166_chat_decision_model_opt_in", "对话决策分诊默认关闭并持久化逐轮选择", m166_chat_decision_model_opt_in),
    ("167_decision_probe_latency", "决策模型单次健康探测耗时与基准 P95 分离", m167_decision_probe_latency),
    ("168_work_item_run_runtime_identity", "远程任务领取时固化实际运行时身份", m168_work_item_run_runtime_identity),
    ("169_cli_login_grants", "浏览器到 CLI 的单次授权交接", m169_cli_login_grants),
    ("170_task_view_preferences", "用户工作区任务视图栏隐藏与顺序偏好", m170_task_view_preferences),
    ("171_remote_runtime_usage", "远程任务运行持久化实际 token 用量与模型快照", m171_remote_runtime_usage),
    ("172_runtime_custom_name", "运行时自定义名称与 daemon 上报名称分离", m172_runtime_custom_name),
    ("173_conversation_swarms", "持久化对话蜂群父运行与成员运行快照", m173_conversation_swarms),
    ("174_client_usage_daily", "登录用户 Web 客户端按安装与 UTC 日登记活跃", m174_client_usage_daily),
    ("175_instance_telemetry_state", "持久化部署级每日聚合快照与可重试投递状态", m175_instance_telemetry_state),
    ("176_instance_telemetry_run_indexes", "为部署遥测 24 小时任务聚合增加时间索引", m176_instance_telemetry_run_indexes),
    ("177_runtime_model_discovery", "运行时按需模型发现请求与目录快照", m177_runtime_model_discovery),
    ("178_task_attachments", "任务附件上传、读取和持久清理队列", m178_task_attachments),
    ("179_project_resource_labels_positions", "项目资源显示标签和手动排序位置", m179_project_resource_labels_positions),
    ("180_work_item_source_contexts", "持久化评论来源子任务的不可变快照", m180_work_item_source_contexts),
    ("181_work_item_comment_attachments", "评论附件上传、绑定与来源快照", m181_work_item_comment_attachments),
    ("182_work_item_source_attachment_copies", "评论来源快照与子任务附件副本映射", m182_work_item_source_attachment_copies),
    ("183_work_item_source_context_request_keys", "评论来源 Agent 工具创建幂等键", m183_work_item_source_context_request_keys),
    ("184_work_item_run_action_scope", "任务运行重试继承 Agent 工具幂等作用域", m184_work_item_run_action_scope),
    ("185_work_item_source_context_object_intents", "评论来源附件对象持久清理意图", m185_work_item_source_context_object_intents),
    ("186_runtime_update_requests", "持久化运行时更新请求和 daemon 回报", m186_runtime_update_requests),
    ("187_runtime_local_skill_requests", "持久化运行时本地技能扫描与导入", m187_runtime_local_skill_requests),
    ("188_runtime_local_skill_import_actions", "本机技能导入冲突后的明确覆盖动作", m188_runtime_local_skill_import_actions),
    ("189_user_onboarding", "首次使用问卷与完成状态；已有用户跳过", m189_user_onboarding),
    ("190_workspace_system_agent_identity", "工作区内置 Agent 唯一身份", m190_workspace_system_agent_identity),
    ("191_workspace_plugin_packages", "工作区插件包不可变发布与安装引用", m191_workspace_plugin_packages),
    ("192_chat_run_runtime_attribution", "聊天运行记录实际运行时与安全回退原因", m192_chat_run_runtime_attribution),
    ("193_group_conversation_members", "群会话类型、持久成员与逐人状态", m193_group_conversation_members),
    ("194_chat_message_quick_actions", "聊天快捷建议关联助手消息并随历史持久化", m194_chat_message_quick_actions),
    ("195_chat_agent_workspace_pins", "Agent 快捷固定按工作区隔离并稳定排序", m195_chat_agent_workspace_pinning),
    ("196_plugin_installation_lifecycle", "插件安装授权、配置与密钥", m196_plugin_installation_lifecycle),
    ("197_group_message_identity", "群消息作者、同会话引用、幂等与结构化提及", m197_group_message_identity),
    ("198_group_access_grants", "群默认Agent可空与持久调用授权", m198_group_access_grants),
    ("199_group_message_mention_all", "持久化群消息所有人提及原始意图", m199_group_message_mention_all),
    ("200_group_request_nodes", "群请求与调用者绑定的多节点运行", m200_group_request_nodes),
    ("201_group_execution_scope", "群运行冻结调用身份与有限材料范围", m201_group_execution_scope),
    ("202_conversation_attachments", "私有群附件与持久清理账本", m202_conversation_attachments),
    ("203_group_routing", "群策略版本与显式保存的群级分派规则", m203_group_routing),
    ("204_group_model_connections", "应用自有群模型连接与显式授权", m204_group_model_connections),
    ("205_automation_project_binding", "自动化可选项目关联", m205_automation_project_binding),
    ("206_group_auto_routing", "群级自动路由配置与持久判定队列", m206_group_auto_routing),
    ("207_group_decisions", "显式群决定及来源失效边界", m207_group_decisions),
    ("208_group_run_handoffs", "Agent明确协作与真人回复持久交接", m208_group_run_handoffs),
    ("209_task_group_bindings", "任务级群共享与成员范围", m209_task_group_bindings),
    ("210_sync_server_and_shared_runtimes", "独立同步服务端共享运行时与接单控制", m210_sync_server_and_shared_runtimes),
    ("211_decision_orchestrator_and_audit", "内置决策调度 Agent 用途元数据与审计表", m211_decision_orchestrator_and_audit),
    ("212_finetune_three_source_recipe", "微调工厂三源配方与训练方式列", m212_finetune_three_source_recipe),
    ("213_four_entity_acl_and_kb_decouple", "四主体权限授权表与工作区知识源解耦", m213_four_entity_acl_and_kb_decouple),
    ("214_task_pr_resolve_pins", "任务置顶、评论解决状态与关联 PR 表", m214_task_pr_resolve_pins),
    ("215_requirement_specs", "工作台需求解析规格持久化与派发表", m215_requirement_specs),
    ("216_l0_extraction_checkpoints", "对话记忆抽取持久增量进度", m216_l0_extraction_checkpoints),
    ("217_observability_context", "真实调用用量与业务链路上下文", m217_observability_context),
    ("218_observability_model_source", "区分响应模型与运行时自报模型来源", m218_observability_model_source),
    ("219_l0_retry_progress", "记忆抽取逐会话失败退避与公平尝试进度", m219_l0_retry_progress),
    ("220_observability_attempt", "调用链持久化尝试序号", m220_observability_attempt),
    ("221_observability_chat_attempt_base", "统一首次对话调用链尝试序号", m221_observability_chat_attempt_base),
    ("222_automatic_memory_offsets", "超长对话自动记忆增量偏移", m222_automatic_memory_offsets),
    ("223_automatic_memory_sources", "任务自动记忆与归属来源", m223_automatic_memory_sources),
    ("224_memory_lineage", "分层记忆来源谱系与资料游标", m224_memory_lineage),
    ("225_public_skill_drafts", "公共文档自动技能草稿", m225_public_skill_drafts),
    ("226_skill_draft_progress", "公共长文档技能抽取分段进度", m226_skill_draft_progress),
]


# ── 执行器 ──────────────────────────────────────────────────

def _ensure_ledger(conn, dialect: str) -> None:
    create_table_if_missing(conn, dialect, LEDGER,
        "version VARCHAR(64) PRIMARY KEY, description VARCHAR(255), applied_at DATETIME")


def applied_versions(conn, dialect: str) -> list[str]:
    _ensure_ledger(conn, dialect)
    cur = conn.cursor()
    cur.execute(f"SELECT version FROM {LEDGER} ORDER BY version")
    return [r[0] for r in cur.fetchall()]


def pending_versions(conn, dialect: str, migrations: Iterable[Migration] | None = None) -> list[str]:
    done = set(applied_versions(conn, dialect))
    return [v for v, _d, _f in (migrations or MIGRATIONS) if v not in done]


def apply_migrations(conn, dialect: str, migrations: Iterable[Migration] | None = None) -> list[str]:
    """应用未执行的迁移；返回本次应用的版本号列表（幂等：重跑返回 []）。"""
    _require_mysql(dialect)
    _ensure_ledger(conn, dialect)
    todo = pending_versions(conn, dialect, migrations)
    applied: list[str] = []
    for version, desc, fn in (migrations or MIGRATIONS):
        if version not in todo:
            continue
        fn(conn, dialect)                      # 异常直接上抛，由调用方回滚
        conn.cursor().execute(
            f"INSERT INTO {LEDGER} (version, description, applied_at) VALUES (%s, %s, %s)",
            (version, desc, _db_datetime(utcnow(), dialect)),
        )
        applied.append(version)
    conn.commit()
    return applied


# ── 回滚（D9：波 0 判据「可回滚」的兑现）────────────────────
#
# 机制：`DOWN` 登记「版本 → 回滚函数」；`rollback_to()` 从账上最高版**逐版逆序**回滚，
# 每版执行 down 并删除账行（之后 `apply_migrations` 可幂等重放）。
# **没登记 down 的版本显式拒绝**（`RollbackNotSupported`）——与执行隔离同一精神：
# 不假装能回滚。001–025 属历史迁移（部分含整表重建，不可逆），按需补 down，不冒充全量。

class RollbackNotSupported(RuntimeError):
    """该版本未登记 down，或目标区间内含未登记版本：显式拒绝，不静默半回滚。"""


def drop_column_if_exists(conn, dialect: str, table: str, column: str) -> bool:
    if not _table_exists(conn, dialect, table):
        return False
    if column not in _columns(conn, dialect, table):
        return False
    conn.cursor().execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    return True


def drop_table_if_exists(conn, dialect: str, table: str) -> bool:
    if not _table_exists(conn, dialect, table):
        return False
    conn.cursor().execute(f"DROP TABLE {table}")
    return True


def _down_026(conn, dialect: str) -> None:
    # MySQL：列被外键引用时不许 DROP COLUMN。模型建表和历史迁移可能使用不同约束名，
    # 因此按来源列发现并移除所有对应约束，而不是只找迁移自有的固定名字。
    for name in _fk_names_for_columns(
            conn, "memories", ("source_run_id", "source_conversation_id")):
        conn.cursor().execute(f"ALTER TABLE memories DROP FOREIGN KEY `{name}`")
    # 先删索引再删列，避免 MySQL 因索引仍引用该列而拒绝删除。
    for index in ("ix_memories_domain", "ix_memories_life_status",
                  "ix_memories_source_run_id", "ix_memories_source_conversation_id"):
        drop_index_if_exists(conn, dialect, index, "memories")
    for col in ("domain", "life_status", "content", "confidence", "quarantine_until",
                "source_run_id", "source_conversation_id"):
        drop_column_if_exists(conn, dialect, "memories", col)
    for col in ("path_pattern", "cap_bytes", "structure_rules", "exclusions"):
        drop_column_if_exists(conn, dialect, "surface_manifests", col)


def _down_027(conn, dialect: str) -> None:
    for col in ("proposal_diff", "probe_pack", "seed", "blind_rank", "fell_back"):
        drop_column_if_exists(conn, dialect, "improvement_proposals", col)
    if _table_exists(conn, dialect, "improvement_proposals"):
        conn.cursor().execute("ALTER TABLE improvement_proposals RENAME TO orchestration_proposals")


def _down_028(conn, dialect: str) -> None:
    for table in ("probe_evidence", "exec_ledgers", "rule_versions"):
        drop_table_if_exists(conn, dialect, table)


def _down_029(conn, dialect: str) -> None:
    for index in ("ix_automation_deliveries_idem_key",
                  "ix_automation_deliveries_delivery_key"):
        drop_index_if_exists(conn, dialect, index, "automation_deliveries")
    for col in ("idem_key", "delivery_key"):
        drop_column_if_exists(conn, dialect, "automation_deliveries", col)


def _down_030(conn, dialect: str) -> None:
    drop_table_if_exists(conn, dialect, "golden_sets")


def _down_031(conn, dialect: str) -> None:
    for col in ("last_reason", "last_actor"):
        drop_column_if_exists(conn, dialect, "rsi_switches", col)


def _down_032(conn, dialect: str) -> None:
    if _table_exists(conn, dialect, "rsi_switches"):
        conn.cursor().execute("DELETE FROM rsi_switches WHERE category = 'global'")


def _down_033(conn, dialect: str) -> None:
    # MySQL：先摘 leader_agent_id 的外键（模型建表也可能用另一个约束名）。
    for name in _fk_names_for_columns(conn, "squads", ("leader_agent_id",)):
        conn.cursor().execute(f"ALTER TABLE squads DROP FOREIGN KEY `{name}`")
    drop_column_if_exists(conn, dialect, "squads", "avatar_url")
    drop_column_if_exists(conn, dialect, "squad_members", "created_by")


def _down_034(conn, dialect: str) -> None:
    for index in ("ix_scheduler_queue_squad_id", "ix_scheduler_queue_workflow_id"):
        drop_index_if_exists(conn, dialect, index, "scheduler_queue")
    for col in ("trigger_comment_id", "coalesced_comment_ids", "handoff_note",
                "fire_at", "is_leader_task", "squad_id", "workflow_id"):
        drop_column_if_exists(conn, dialect, "scheduler_queue", col)


def _down_035(conn, dialect: str) -> None:
    for col in ("concurrency_policy", "issue_title_template", "created_by"):
        drop_column_if_exists(conn, dialect, "automations", col)
    drop_column_if_exists(conn, dialect, "automation_triggers", "signing_secret")


def _down_036(conn, dialect: str) -> None:
    drop_table_if_exists(conn, dialect, "mention_targets")
    for col in ("subject_type", "subscriber_type"):
        drop_column_if_exists(conn, dialect, "work_item_subscriptions", col)


def _down_037(conn, dialect: str) -> None:
    drop_table_if_exists(conn, dialect, "im_bindings")



def _down_038(conn, dialect: str) -> None:
    drop_column_if_exists(conn, dialect, "decision_models", "base_url")


def _down_039(conn, dialect: str) -> None:
    drop_index_if_exists(conn, dialect, "ix_work_items_project_id", "work_items")
    drop_column_if_exists(conn, dialect, "work_items", "project_id")
    drop_column_if_exists(conn, dialect, "projects", "lead_id")
    drop_column_if_exists(conn, dialect, "projects", "lead_kind")


def _down_068(conn, dialect: str) -> None:
    for index in ("ix_scene_runs_status", "ix_scene_runs_caller_id", "ix_scene_runs_scene_id"):
        drop_index_if_exists(conn, dialect, index, "scene_runs")
    drop_table_if_exists(conn, dialect, "scene_runs")


def _down_069(conn, dialect: str) -> None:
    for index in ("ix_project_members_user_id", "ix_project_members_project_id"):
        drop_index_if_exists(conn, dialect, index, "project_members")
    drop_table_if_exists(conn, dialect, "project_members")


def _down_070(conn, dialect: str) -> None:
    drop_index_if_exists(conn, dialect, "ix_work_item_comments_parent_id", "work_item_comments")
    drop_column_if_exists(conn, dialect, "work_item_comments", "parent_id")


def _down_071(conn, dialect: str) -> None:
    for index in ("ix_work_item_run_leases_agent_id", "ix_work_item_run_leases_work_item_id"):
        drop_index_if_exists(conn, dialect, index, "work_item_run_leases")
    drop_table_if_exists(conn, dialect, "work_item_run_leases")


def _down_072(conn, dialect: str) -> None:
    drop_index_if_exists(conn, dialect, "ix_project_resources_project_id", "project_resources")
    drop_table_if_exists(conn, dialect, "project_resources")


def _down_073(conn, dialect: str) -> None:
    drop_index_if_exists(conn, dialect, "ix_runtime_registry_executor_id", "runtime_registry")
    drop_column_if_exists(conn, dialect, "runtime_registry", "executor_id")
    drop_index_if_exists(conn, dialect, "ix_runtime_executors_owner_id", "runtime_executors")
    drop_table_if_exists(conn, dialect, "runtime_executors")


def _down_074(conn, dialect: str) -> None:
    drop_index_if_exists(conn, dialect, "ix_work_item_run_leases_lease_expires_at",
                         "work_item_run_leases")
    drop_index_if_exists(conn, dialect, "ix_work_item_run_leases_executor_id",
                         "work_item_run_leases")
    drop_column_if_exists(conn, dialect, "work_item_run_leases", "run_token_digest")
    drop_column_if_exists(conn, dialect, "work_item_run_leases", "lease_expires_at")
    drop_column_if_exists(conn, dialect, "work_item_run_leases", "generation")
    drop_column_if_exists(conn, dialect, "work_item_run_leases", "executor_id")
    drop_index_if_exists(conn, dialect, "ix_agents_runtime_registry_id", "agents")
    drop_column_if_exists(conn, dialect, "agents", "runtime_registry_id")


def _down_076(conn, dialect: str) -> None:
    drop_index_if_exists(conn, dialect, "ux_project_resources_project_type_executor",
                         "project_resources")
    drop_index_if_exists(conn, dialect, "ix_project_resources_executor_id",
                         "project_resources")
    drop_column_if_exists(conn, dialect, "project_resources", "execution_mode")
    drop_column_if_exists(conn, dialect, "project_resources", "executor_id")


def _down_077(conn, dialect: str) -> None:
    for column in ("deleted_at", "updated_at", "agent_mentions_json", "revision"):
        drop_column_if_exists(conn, dialect, "work_item_comments", column)


def _down_078(conn, dialect: str) -> None:
    drop_column_if_exists(conn, dialect, "work_item_runs", "trigger_comment_ids_json")


def _down_075(conn, dialect: str) -> None:
    drop_index_if_exists(conn, dialect, "ix_execution_events_run_id_id", "execution_events")
    drop_table_if_exists(conn, dialect, "execution_events")
    drop_column_if_exists(conn, dialect, "work_item_runs", "executor_token_digest")
    drop_column_if_exists(conn, dialect, "work_item_runs", "lease_generation")
    drop_column_if_exists(conn, dialect, "work_item_runs", "executor_id")


def _down_193_group_conversation_members(conn, dialect: str) -> None:
    """仅用于停写维护窗口；不支持与群写入并发的在线回滚。"""
    # MySQL DDL 自动提交：先完整检查，任何群数据存在都不能开始删结构。
    _require_mysql(dialect)
    checks = [("conversation_member_states", "1=1"), ("conversation_members", "1=1")]
    if "kind" in _columns(conn, dialect, "conversations"):
        checks.append(("conversations", "kind <> 'direct'"))
    for table, predicate in checks:
        if _table_exists(conn, dialect, table):
            cursor = conn.cursor()
            try:
                cursor.execute(f"SELECT 1 FROM {table} WHERE {predicate} LIMIT 1")
                if cursor.fetchone() is not None:
                    raise RollbackNotSupported("群会话/成员/个人状态已有数据，拒绝回滚193以免数据丢失")
            finally:
                cursor.close()
    drop_table_if_exists(conn, dialect, "conversation_member_states")
    drop_table_if_exists(conn, dialect, "conversation_members")
    drop_column_if_exists(conn, dialect, "conversations", "kind")


def _down_m195_chat_agent_workspace_pinning(conn, dialect: str) -> None:
    _require_mysql(dialect)
    if (_table_exists(conn, dialect, "chat_agent_workspace_pins")
            and _table_exists(conn, dialect, "chat_agent_pins")):
        cursor = conn.cursor()
        cursor.execute(
            "INSERT IGNORE INTO chat_agent_pins (owner_id, agent_id, created_at) "
            "SELECT owner_id, agent_id, MIN(created_at) FROM chat_agent_workspace_pins "
            "GROUP BY owner_id, agent_id"
        )
    drop_table_if_exists(conn, dialect, "chat_agent_workspace_pins")


def _down_197_group_message_identity(conn, dialect: str) -> None:
    """只允许停写维护窗口内的无损回滚；先完成所有数据检查，再发DDL。"""
    _require_mysql(dialect)
    checks = []
    if _table_exists(conn, dialect, "message_mentions"):
        checks.append("SELECT 1 FROM message_mentions LIMIT 1")
    if "kind" in _columns(conn, dialect, "conversations"):
        checks.append("SELECT 1 FROM conversations WHERE kind<>'direct' LIMIT 1")
    columns = set(_columns(conn, dialect, "messages"))
    for column in ("reply_to_message_id", "client_message_id"):
        if column in columns:
            checks.append(f"SELECT 1 FROM messages WHERE {column} IS NOT NULL LIMIT 1")
    if "sender_user_id" in columns:
        if {"owner_id", "kind", "channel_type"}.issubset(_columns(conn, dialect, "conversations")):
            checks.append("SELECT 1 FROM messages m LEFT JOIN conversations c ON c.id=m.conversation_id "
                          "WHERE m.sender_user_id IS NOT NULL AND NOT COALESCE("
                          "m.role='user' AND c.kind='direct' AND c.channel_type='web' "
                          "AND BINARY m.sender_user_id=BINARY c.owner_id, FALSE) LIMIT 1")
        else:
            checks.append("SELECT 1 FROM messages WHERE sender_user_id IS NOT NULL LIMIT 1")
    for query in checks:
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            if cursor.fetchone() is not None:
                raise RollbackNotSupported("群消息/引用/幂等/提及或不可恢复作者已有数据，拒绝回滚197")
        finally:
            cursor.close()
    drop_table_if_exists(conn, dialect, "message_mentions")
    _drop_fk_if_exists(conn, dialect, "messages", "fk_messages_reply_same_conversation")
    if _fk_exists(conn, "messages", "ck_messages_client_sender"):
        conn.cursor().execute("ALTER TABLE messages DROP CHECK ck_messages_client_sender")
    for index in ("ix_messages_conversation_reply", "ux_messages_client_identity", "ux_messages_conversation_id"):
        drop_index_if_exists(conn, dialect, index, "messages")
    for column in ("reply_to_message_id", "client_message_id", "sender_user_id"):
        drop_column_if_exists(conn, dialect, "messages", column)
    drop_index_if_exists(conn, dialect, "ux_conversation_members_conversation_id", "conversation_members")


def _down_198_group_access_grants(conn, dialect: str) -> None:
    """Maintenance only: every refusal check precedes every destructive DDL."""
    _require_mysql(dialect)
    checks = []
    if _table_exists(conn, dialect, "conversation_agent_grants"):
        checks.append("SELECT 1 FROM conversation_agent_grants LIMIT 1")
    if _table_exists(conn, dialect, "conversations"):
        checks.append("SELECT 1 FROM conversations WHERE kind<>'direct' OR agent_id IS NULL LIMIT 1")
    for sql in checks:
        cursor = conn.cursor()
        try:
            cursor.execute(sql)
            if cursor.fetchone() is not None:
                raise RollbackNotSupported("已有群或Agent授权数据，拒绝回滚198以免丢失数据")
        finally:
            cursor.close()
    drop_table_if_exists(conn, dialect, "conversation_agent_grants")
    if _fk_exists(conn, "conversations", "ck_conversations_kind_agent"):
        conn.cursor().execute("ALTER TABLE conversations DROP CHECK ck_conversations_kind_agent")
    if _table_exists(conn, dialect, "conversations"):
        conn.cursor().execute("ALTER TABLE conversations MODIFY COLUMN agent_id INT NOT NULL")


def _down_199_group_message_mention_all(conn, dialect: str) -> None:
    """Maintenance-only rollback must retain any persisted all-member intent."""
    if "mention_all" in _columns(conn, dialect, "messages"):
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT 1 FROM messages WHERE mention_all<>0 LIMIT 1")
            if cursor.fetchone() is not None:
                raise RollbackNotSupported("已有所有人提及消息，拒绝回滚199以免丢失原始意图")
        finally:
            cursor.close()
    drop_column_if_exists(conn, dialect, "messages", "mention_all")


DOWN: dict[str, Callable[[object, str], None]] = {
    "209_task_group_bindings": _down_m209_task_group_bindings,
    "205_automation_project_binding": _down_m205_automation_project_binding,
    "206_group_auto_routing": _down_206_group_auto_routing,
    "207_group_decisions": _down_207_group_decisions,
    "208_group_run_handoffs": _down_208_group_run_handoffs,
    "202_conversation_attachments": _down_202_conversation_attachments,
    "203_group_routing": _down_203_group_routing,
    "204_group_model_connections": _down_204_group_model_connections,
    "201_group_execution_scope": _down_201_group_execution_scope,
    "200_group_request_nodes": _down_200_group_request_nodes,
    "199_group_message_mention_all": _down_199_group_message_mention_all,
    "210_sync_server_and_shared_runtimes": _down_m210_sync_server_and_shared_runtimes,
    "211_decision_orchestrator_and_audit": _down_m211_decision_orchestrator_and_audit,
    "212_finetune_three_source_recipe": _down_m212_finetune_three_source_recipe,
    "213_four_entity_acl_and_kb_decouple": _down_m213_four_entity_acl_and_kb_decouple,
    "214_task_pr_resolve_pins": _down_m214_task_pr_resolve_pins,
    "215_requirement_specs": _down_m215_requirement_specs,
    "198_group_access_grants": _down_198_group_access_grants,
    "197_group_message_identity": _down_197_group_message_identity,
    "196_plugin_installation_lifecycle": _down_m196_plugin_installation_lifecycle,
    "195_chat_agent_workspace_pins": _down_m195_chat_agent_workspace_pinning,
    "194_chat_message_quick_actions": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "messages", "quick_actions_json"),
    "193_group_conversation_members": _down_193_group_conversation_members,
    "190_workspace_system_agent_identity": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ux_agents_workspace_system_key", "agents"),
        drop_column_if_exists(conn, dialect, "agents", "system_key"),
    ),
    "191_workspace_plugin_packages": lambda conn, dialect: (
        drop_table_if_exists(conn, dialect, "plugin_installations"),
        drop_table_if_exists(conn, dialect, "plugin_package_files"),
        drop_table_if_exists(conn, dialect, "plugin_package_versions"),
        drop_table_if_exists(conn, dialect, "plugin_packages"),
    ),
    "192_chat_run_runtime_attribution": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "chat_runs", "runtime_fallback_reason"),
        drop_column_if_exists(conn, dialect, "chat_runs", "runtime_fallback_from"),
        drop_column_if_exists(conn, dialect, "chat_runs", "actual_runtime_name"),
    ),
    "189_user_onboarding": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "app_users", "onboarded_at"),
        drop_column_if_exists(conn, dialect, "app_users", "onboarding_questionnaire"),
    ),
    "188_runtime_local_skill_import_actions": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "runtime_local_skill_requests", "target_tool_id"),
        drop_column_if_exists(conn, dialect, "runtime_local_skill_requests", "action"),
    ),
    "187_runtime_local_skill_requests": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "runtime_local_skill_requests",
    ),
    "186_runtime_update_requests": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "runtime_update_requests",
    ),
    "185_work_item_source_context_object_intents": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "work_item_source_context_object_intents",
    ),
    "184_work_item_run_action_scope": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "work_item_runs", "action_scope_id",
    ),
    "183_work_item_source_context_request_keys": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ux_work_item_source_context_request_key",
                             "work_item_source_contexts"),
        drop_column_if_exists(conn, dialect, "work_item_source_contexts", "request_digest"),
        drop_column_if_exists(conn, dialect, "work_item_source_contexts", "request_key"),
    ),
    "182_work_item_source_attachment_copies": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "work_item_source_contexts", "attachment_copies_json",
    ),
    "181_work_item_comment_attachments": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "work_item_comment_attachments",
    ),
    "180_work_item_source_contexts": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "work_item_source_contexts",
    ),
    "179_project_resource_labels_positions": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_project_resources_project_position", "project_resources"),
        drop_column_if_exists(conn, dialect, "project_resources", "position"),
        drop_column_if_exists(conn, dialect, "project_resources", "label"),
    ),
    "178_task_attachments": lambda conn, dialect: (
        drop_table_if_exists(conn, dialect, "task_attachment_cleanups"),
        drop_table_if_exists(conn, dialect, "task_attachments"),
        drop_index_if_exists(conn, dialect, "ux_work_items_id_workspace_id", "work_items"),
    ),
    "156_chat_run_priority": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "chat_runs", "priority"),
    "155_chat_turn_agent": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_chat_runs_agent_id", "chat_runs"),
        drop_index_if_exists(conn, dialect, "ix_messages_agent_id", "messages"),
        drop_column_if_exists(conn, dialect, "chat_runs", "agent_id"),
        drop_column_if_exists(conn, dialect, "messages", "agent_id"),
    ),
    "155_chat_turn_agent": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_chat_runs_agent_id", "chat_runs"),
        drop_index_if_exists(conn, dialect, "ix_messages_agent_id", "messages"),
        drop_column_if_exists(conn, dialect, "chat_runs", "agent_id"),
        drop_column_if_exists(conn, dialect, "messages", "agent_id"),
    ),
    "154_chat_agent_pinning": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "chat_agent_pins"),
    "153_finetune_training_labels": _down_m153_finetune_training_labels,
    "160_workspace_runtime_profiles": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "workspace_runtime_profiles"),
    "161_agent_workspace_runtime_profile": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "agents", "fk_agents_runtime_profile"),
        _drop_fk_if_exists(conn, dialect, "agents", "fk_agents_runtime_profile_workspace"),
        drop_index_if_exists(conn, dialect, "ix_agents_runtime_profile_id", "agents"),
        drop_index_if_exists(conn, dialect, "ix_agents_workspace_id", "agents"),
        drop_column_if_exists(conn, dialect, "agents", "runtime_profile_id"),
        drop_column_if_exists(conn, dialect, "agents", "workspace_id"),
    ),
    "162_runtime_registry_profile_identity": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_runtime_registry_profile_id", "runtime_registry"),
        drop_index_if_exists(conn, dialect, "ux_runtime_registry_profile_identity", "runtime_registry"),
        drop_column_if_exists(conn, dialect, "runtime_registry", "profile_key"),
        drop_column_if_exists(conn, dialect, "runtime_registry", "profile_id"),
        _create_unique_index_if_missing(conn, "runtime_registry", "ux_runtime_registry_machine_cli_protocol",
                                        ("machine_id", "cli", "protocol_family")),
    ),
    "163_workspace_quick_actions": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "quick_actions"),
    "164_comment_quick_action_attribution": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_work_item_comments_quick_action_id", "work_item_comments"),
        drop_column_if_exists(conn, dialect, "work_item_comments", "quick_action_id"),
    ),
    "165_product_feedback": lambda conn, dialect: drop_table_if_exists(conn, dialect, "feedback"),
    "166_chat_decision_model_opt_in": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "chat_runs", "decision_model_enabled"),
        drop_column_if_exists(conn, dialect, "conversations", "decision_model_enabled"),
    ),
    "168_work_item_run_runtime_identity": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_work_item_runs_runtime_registry_id", "work_item_runs"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "runtime_registry_id"),
    ),
    "169_cli_login_grants": lambda conn, dialect: drop_table_if_exists(conn, dialect, "cli_login_grants"),
    "170_task_view_preferences": lambda conn, dialect: drop_table_if_exists(conn, dialect, "task_view_preferences"),
    "171_remote_runtime_usage": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "work_item_runs", "usage_input_tokens"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "usage_output_tokens"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "usage_cache_read_tokens"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "usage_cache_write_tokens"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "usage_cost_usd_ticks"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "usage_provider"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "usage_model"),
    ),
    "172_runtime_custom_name": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "runtime_registry", "custom_name"),
    "173_conversation_swarms": lambda conn, dialect: (
        drop_table_if_exists(conn, dialect, "conversation_swarm_members"),
        drop_table_if_exists(conn, dialect, "conversation_swarms")),
    "177_runtime_model_discovery": lambda conn, dialect: (
        drop_table_if_exists(conn, dialect, "runtime_model_catalogs"),
        drop_table_if_exists(conn, dialect, "runtime_model_requests")),
    "152_finetune_artifact_cleanup_ledger": _down_m152_finetune_artifact_cleanup_ledger,
    "151_finetune_source_consent": _down_m151_finetune_source_consent,
    "150_agent_upload_cleanup_ledger": _down_m150_agent_upload_cleanup_ledger,
    "149_workspace_mcp": _down_m149_workspace_mcp,
    "148_agent_tool_enabled": _down_m148_agent_tool_enabled,
    "147_work_item_reactions": _down_m147_work_item_reactions,
    "146_work_item_comment_reactions": _down_m146_work_item_comment_reactions,
    "145_chat_unread_cursor": _down_m145_chat_unread_cursor,
    "144_chat_session_pinning": _down_m144_chat_session_pinning,
    "143_inbox_notification_events": _down_m143_inbox_notification_events,
    "127_automation_delivery_workspace_context": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "automation_deliveries",
                           "fk_automation_deliveries_workspace"),
        drop_index_if_exists(conn, dialect, "ix_automation_deliveries_workspace_id",
                             "automation_deliveries"),
        drop_column_if_exists(conn, dialect, "automation_deliveries", "workspace_id"),
    ),
    "126_scene_run_project_workspace_context": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_scene_runs_workspace_id", "scene_runs"),
        drop_index_if_exists(conn, dialect, "ix_scene_runs_project_id", "scene_runs"),
        drop_column_if_exists(conn, dialect, "scene_runs", "workspace_id"),
        drop_column_if_exists(conn, dialect, "scene_runs", "project_id"),
    ),
    "125_public_knowledge_source_mounts": lambda conn, dialect: (
        drop_table_if_exists(conn, dialect, "agent_knowledge_source_mounts"),
        drop_table_if_exists(conn, dialect, "project_knowledge_source_mounts"),
        drop_index_if_exists(conn, dialect, "ix_knowledge_sources_visibility", "knowledge_sources"),
        drop_column_if_exists(conn, dialect, "knowledge_sources", "visibility"),
    ),
    "129_user_profile_preferences": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "app_users", "profile_description"),
        drop_column_if_exists(conn, dialect, "app_users", "timezone"),
        drop_column_if_exists(conn, dialect, "app_users", "language"),
    ),
    "130_notification_preferences": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "notification_preferences"),
    "131_workspace_editable_details": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "workspaces", "avatar_url"),
        drop_column_if_exists(conn, dialect, "workspaces", "repos"),
        drop_column_if_exists(conn, dialect, "workspaces", "settings"),
        drop_column_if_exists(conn, dialect, "workspaces", "context"),
    ),
    "132_workspace_invitations": lambda conn, dialect: (
        drop_table_if_exists(conn, dialect, "workspace_invitations"),
        drop_index_if_exists(conn, dialect, "uq_app_users_email", "app_users"),
        drop_column_if_exists(conn, dialect, "app_users", "email"),
    ),
    "133_workspace_share_links": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "workspace_share_links"),
    "134_task_run_transcript_project_snapshot": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "work_item_runs", "project_snapshot_recorded"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "project_id_snapshot"),
    ),
    "135_automation_workspace_ownership": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "automations", "fk_automations_workspace"),
        drop_index_if_exists(conn, dialect, "ix_automations_workspace_id", "automations"),
        drop_column_if_exists(conn, dialect, "automations", "workspace_id"),
    ),
    "136_automation_replay_idempotency": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ux_automation_delivery_replay_idempotency",
                             "automation_deliveries"),
        drop_column_if_exists(conn, dialect, "automation_deliveries",
                              "replay_idempotency_key"),
    ),
    "137_automation_manual_run_idempotency_bytes": down_m137_automation_manual_run_idempotency_bytes,
    "138_agent_visibility": lambda conn, dialect: drop_column_if_exists(conn, dialect, "agents", "visibility"),
    "139_inbox_actor_snapshot": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "inbox_items", "actor_id"),
        drop_column_if_exists(conn, dialect, "inbox_items", "actor_type"),
    ),
    "140_project_workspace_scope": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "work_items", "fk_work_items_project_workspace"),
        _drop_fk_if_exists(conn, dialect, "conversations", "fk_conversations_project_workspace"),
        _drop_fk_if_exists(conn, dialect, "projects", "fk_projects_workspace"),
        drop_index_if_exists(conn, dialect, "ux_projects_id_workspace", "projects"),
        drop_index_if_exists(conn, dialect, "ix_projects_workspace_id", "projects"),
        drop_column_if_exists(conn, dialect, "projects", "workspace_id"),
    ),
    "124_automation_run_workspace_context": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "automation_runs", "fk_automation_runs_workspace"),
        drop_index_if_exists(conn, dialect, "ix_automation_runs_workspace_id", "automation_runs"),
        drop_column_if_exists(conn, dialect, "automation_runs", "workspace_id"),
    ),
    "123_approval_workspace_context": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "human_approvals", "fk_human_approvals_workspace"),
        drop_index_if_exists(conn, dialect, "ix_human_approvals_workspace_id", "human_approvals"),
        drop_column_if_exists(conn, dialect, "human_approvals", "workspace_id"),
    ),
    "122_conversation_workspace_context": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "conversations", "fk_conversations_workspace"),
        drop_index_if_exists(conn, dialect, "ix_conversations_workspace_id", "conversations"),
        drop_column_if_exists(conn, dialect, "conversations", "workspace_id"),
    ),
    "121_workspace_scoped_task_identifiers": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "work_items", "fk_work_items_workspace"),
        drop_index_if_exists(conn, dialect, "ux_work_items_workspace_number", "work_items"),
        drop_column_if_exists(conn, dialect, "work_items", "number"),
        drop_column_if_exists(conn, dialect, "work_items", "workspace_id"),
        drop_table_if_exists(conn, dialect, "workspace_members"),
        drop_table_if_exists(conn, dialect, "workspaces"),
    ),
    "120_task_identifier_prefix": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "work_items", "identifier_prefix"),
        drop_table_if_exists(conn, dialect, "task_identifier_configs"),
    ),
    "119_channel_outbound_deliveries": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "channel_outbound_deliveries"),
    "118_channel_callback_claims": lambda conn, dialect: (
        _drop_fk_if_exists(conn, dialect, "chat_runs", "fk_chat_run_channel_callback_receipt"),
        drop_index_if_exists(conn, dialect, "ux_chat_run_channel_callback_receipt", "chat_runs"),
        drop_column_if_exists(conn, dialect, "chat_runs", "channel_callback_receipt_id"),
        drop_column_if_exists(conn, dialect, "channel_callback_receipts", "lease_expires_at"),
        drop_column_if_exists(conn, dialect, "channel_callback_receipts", "owner_token"),
    ),
    "117_automation_delivery_replay": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_automation_deliveries_run_id", "automation_deliveries"),
        drop_column_if_exists(conn, dialect, "automation_deliveries", "run_id"),
        drop_column_if_exists(conn, dialect, "automation_deliveries", "replay_input_encrypted"),
    ),
    "116_channel_conversation_identity": lambda conn, dialect: drop_index_if_exists(
        conn, dialect, "ux_conversations_channel_identity", "conversations"),
    "115_channel_callback_receipts": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "channel_callback_receipts"),
    "114_remote_executor_prompt_sources": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "work_item_runs", "cancel_reason"),
        drop_column_if_exists(conn, dialect, "work_item_runs", "prompt_sources_json"),
    ),
    "113_memory_source_run_fingerprints": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "rsi_memory_run_snapshots", "memory_sources_json"),
    "112_rsi_memory_run_snapshots": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "rsi_memory_run_snapshots"),
    "111_agent_rsi_memory_mounts": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "agent_rsi_memory_mounts"),
    "110_task_page_sort_indexes": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_work_items_project_updated_at_id", "work_items"),
        drop_index_if_exists(conn, dialect, "ix_work_items_updated_at_id", "work_items"),
    ),
    "109_scene_node_tool_receipts": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ux_scene_node_tool_receipts_node_key",
                             "scene_node_tool_receipts"),
        drop_table_if_exists(conn, dialect, "scene_node_tool_receipts"),
    ),
    "108_scene_run_cancellation": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "scene_runs", "cancel_requested_at"),
    "107_scene_chat_message_idempotency": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ux_scene_runs_caller_source_message", "scene_runs"),
        drop_column_if_exists(conn, dialect, "scene_runs", "source_message_id"),
    ),
    "106_knowledge_source_index_generation": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "knowledge_sources", "index_generation"),
    "096_automation_run_idempotency": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ux_automation_run_idempotency", "automation_runs"),
        drop_column_if_exists(conn, dialect, "automation_runs", "idempotency_key"),
    ),
    "095_work_item_child_stages": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "work_items", "stage"),
    "094_automation_collaborators_and_originators": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "automation_runs", "requested_by_id"),
        drop_column_if_exists(conn, dialect, "automation_triggers", "created_by"),
        drop_index_if_exists(conn, dialect, "ix_automation_collaborators_user_id", "automation_collaborators"),
        drop_index_if_exists(conn, dialect, "ix_automation_collaborators_automation_id", "automation_collaborators"),
        drop_table_if_exists(conn, dialect, "automation_collaborators"),
    ),
    "093_domain_scoped_decision_eval_sets": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_golden_sets_domain_id", "golden_sets"),
        drop_column_if_exists(conn, dialect, "golden_sets", "domain_id"),
    ),
    "092_decision_model_versions": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_decision_model_versions_state", "decision_model_versions"),
        drop_index_if_exists(conn, dialect, "ix_decision_model_versions_source_batch_id", "decision_model_versions"),
        drop_index_if_exists(conn, dialect, "ix_decision_model_versions_owner_id", "decision_model_versions"),
        drop_index_if_exists(conn, dialect, "ix_decision_model_versions_domain_id", "decision_model_versions"),
        drop_index_if_exists(conn, dialect, "ix_decision_model_versions_decision_model_id", "decision_model_versions"),
        drop_table_if_exists(conn, dialect, "decision_model_versions"),
    ),
    "091_finetune_evaluation_sets": lambda conn, dialect: drop_column_if_exists(
        conn, dialect, "finetune_batches", "evaluation_set_ids_json"),
    "090_finetune_evaluation": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_finetune_batches_evaluation_queue", "finetune_batches"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "evaluated_at"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "evaluation_error"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "evaluation_report_json"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "evaluation_status"),
    ),
    "089_project_file_operations": lambda conn, dialect: drop_table_if_exists(
        conn, dialect, "project_file_operations"),
    "088_finetune_execution": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_finetune_batches_training_queue", "finetune_batches"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "training_artifact_dir"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "training_error"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "training_finished_at"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "training_started_at"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "training_attempts"),
    ),
    "084_finetune_dataset_snapshot": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "finetune_batches", "source_manifest_json"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "dataset_jsonl"),
    ),
    "083_project_resource_identity_hash": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "uq_project_resources_project_type_identity",
                             "project_resources"),
        drop_column_if_exists(conn, dialect, "project_resources", "identity_key"),
    ),
    "082_domain_finetune_opt_in": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_finetune_batches_domain_id", "finetune_batches"),
        drop_column_if_exists(conn, dialect, "finetune_batches", "domain_id"),
        drop_column_if_exists(conn, dialect, "domains", "finetune_enabled"),
    ),
    "081_automation_offline_queue": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ix_automation_runs_agent_message_id", "automation_runs"),
        drop_column_if_exists(conn, dialect, "automation_runs", "agent_message_id"),
    ),
    "080_scene_offline_queue": lambda conn, dialect: (
        drop_column_if_exists(conn, dialect, "scene_runs", "pending_agent_message_id"),
        drop_column_if_exists(conn, dialect, "scene_runs", "pending_node"),
    ),
    "079_automation_run_inputs": lambda conn, dialect: (
        drop_index_if_exists(conn, dialect, "ux_automation_run_schedule_slot", "automation_runs"),
        drop_index_if_exists(conn, dialect, "ux_work_items_automation_run_id", "work_items"),
        drop_column_if_exists(conn, dialect, "work_items", "automation_run_id"),
        drop_column_if_exists(conn, dialect, "automation_runs", "task_id"),
        drop_column_if_exists(conn, dialect, "automation_runs", "schedule_slot"),
        drop_column_if_exists(conn, dialect, "automation_runs", "input_encrypted"),
    ),
    "078_coalesced_comment_inputs": _down_078,
    "077_editable_task_comments": _down_077,
    "076_local_directory_resources": _down_076,
    "075_execution_events": _down_075,
    "074_remote_execution_leases": _down_074,
    "073_runtime_executor_identity": _down_073,
    "072_project_resources": _down_072,
    "071_work_item_run_leases": _down_071,
    "070_work_item_comment_threads": _down_070,
    "069_project_members": _down_069,
    "069_project_members": _down_069,
    "068_scene_runs": _down_068,
    "039_project_tasks_and_lead": _down_039,
    "038_decision_model_base_url": _down_038,
    "037_im_bindings": _down_037,
    "036_collab_receipts": _down_036,
    "035_automation_shape": _down_035,
    "034_queue_shape": _down_034,
    "033_squad_shape": _down_033,
    "032_rsi_global_switch": _down_032,
    "031_rsi_switch_reason": _down_031,
    "026_memory_dimensions_and_manifests": _down_026,
    "027_improvement_proposals_rename": _down_027,
    "028_governance_ledgers": _down_028,
    "029_automation_kind_and_keys": _down_029,
    "030_golden_sets": _down_030,
}


def rollback_to(conn, dialect: str, target_version: str,
                migrations: Iterable[Migration] | None = None) -> list[str]:
    """把已应用迁移逐版回滚到 `target_version`（**不含**它，即它保持已应用）。

    - 先全量预检：回滚区间内任何一版没登记 down → 立刻 `RollbackNotSupported`，
      **一版都不动**（不做「回滚到一半发现不行」的半截状态）。
    - 成功路径：逆序执行 down + 从账本删行；返回本次回滚的版本列表（新→旧）。
    """
    _ensure_ledger(conn, dialect)
    known = [v for v, _d, _f in (migrations or MIGRATIONS)]
    done = applied_versions(conn, dialect)
    if target_version not in known:
        raise RollbackNotSupported(f"目标版本不在账本词汇表里：{target_version!r}")
    # 需要回滚的 = 已应用且排在 target 之后的版本，逆序（账上有、词汇表没有的不动它）
    to_undo = [v for v in done if v in known
               and known.index(v) > known.index(target_version)][::-1]
    missing = [v for v in to_undo if v not in DOWN]
    if missing:
        raise RollbackNotSupported(
            f"以下版本未登记 down，拒绝半截回滚：{missing}（001–025 属历史迁移，按需补登记）")
    rolled_back: list[str] = []
    ph = "%s"
    for version in to_undo:
        DOWN[version](conn, dialect)
        conn.cursor().execute(
            f"DELETE FROM {LEDGER} WHERE version = {ph}", (version,))
        rolled_back.append(version)
    conn.commit()
    return rolled_back
