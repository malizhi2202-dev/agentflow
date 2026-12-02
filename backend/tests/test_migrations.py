"""MySQL migration integration tests run against disposable schemas only."""
import hashlib
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import migrations
from models import Base
from tests._mysql_harness import disposable_mysql_database
from pymysql.err import IntegrityError as MySQLIntegrityError


class MySQLConnection:
    """Small DB-API helper with SQLAlchemy-free test queries."""
    def __init__(self, raw):
        self.raw = raw

    def cursor(self):
        return self.raw.cursor()

    def execute(self, statement, parameters=()):
        cursor = self.raw.cursor()
        cursor.execute(statement.replace("?", "%s"), parameters)
        return cursor

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


def _columns(conn, table):
    return {row[0] for row in conn.execute(
        "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s", (table,)).fetchall()}


def _indexes(conn, table):
    return {row[0] for row in conn.execute(
        "SELECT DISTINCT INDEX_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s", (table,)).fetchall()}


def _index_columns(conn, table):
    rows = conn.execute(
        "SELECT INDEX_NAME, COLUMN_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s "
        "ORDER BY INDEX_NAME, SEQ_IN_INDEX", (table,)).fetchall()
    columns = {}
    for name, column in rows:
        columns.setdefault(name, []).append(column)
    return {name: tuple(values) for name, values in columns.items()}


class TestMigrations(unittest.TestCase):
    def setUp(self):
        self._database = disposable_mysql_database()
        self.engine = self._database.__enter__()
        self.conn = MySQLConnection(self.engine.raw_connection())

    def tearDown(self):
        self.conn.close()
        self.engine.dispose()
        self._database.__exit__(None, None, None)

    def _fresh_db(self):
        return self.conn

    def test_automation_project_binding_migration_is_nullable_indexed_and_idempotent(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE projects (id INT NOT NULL PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("CREATE TABLE automations (id INT NOT NULL PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO projects (id) VALUES (9)")
        conn.execute("INSERT INTO automations (id) VALUES (3)")
        migration = next(item for item in migrations.MIGRATIONS
                         if item[0] == "205_automation_project_binding")

        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["205_automation_project_binding"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("project_id", _columns(conn, "automations"))
        self.assertIn("ix_automations_project_id", _indexes(conn, "automations"))
        nullable = conn.execute(
            "SELECT IS_NULLABLE FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='automations' AND column_name='project_id'"
        ).fetchone()[0]
        self.assertEqual(nullable, "YES")
        self.assertTrue(migrations._fk_exists(
            conn, "automations", "fk_automations_project"))

        migrations.DOWN["205_automation_project_binding"](conn, "mysql")
        self.assertNotIn("project_id", _columns(conn, "automations"))

    def _project_workspace_fixture(self, *, owner_workspaces=(1,), task_workspaces=(), conversation_workspaces=(), member_workspaces=(), memory_owner_workspace=None, project_workspace=None):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("CREATE TABLE workspace_members (id INT PRIMARY KEY AUTO_INCREMENT, workspace_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, role VARCHAR(16) NOT NULL) ENGINE=InnoDB")
        project_workspace_column = ", workspace_id INT NULL" if project_workspace is not None else ""
        conn.execute(f"CREATE TABLE projects (id INT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL{project_workspace_column}) ENGINE=InnoDB")
        conn.execute("CREATE TABLE work_items (id INT PRIMARY KEY, project_id INT NULL, workspace_id INT NOT NULL) ENGINE=InnoDB")
        conn.execute("CREATE TABLE conversations (id INT PRIMARY KEY, project_id INT NULL, workspace_id INT NOT NULL) ENGINE=InnoDB")
        conn.execute("CREATE TABLE project_members (id INT PRIMARY KEY, project_id INT NOT NULL, user_id VARCHAR(64) NOT NULL) ENGINE=InnoDB")
        conn.execute("CREATE TABLE memory_spaces (id INT PRIMARY KEY, project_id INT NOT NULL, owner_id VARCHAR(64) NOT NULL) ENGINE=InnoDB")
        workspace_ids = {1, *owner_workspaces, *task_workspaces, *conversation_workspaces, *member_workspaces}
        if memory_owner_workspace is not None:
            workspace_ids.add(memory_owner_workspace)
        for workspace_id in workspace_ids:
            conn.execute("INSERT INTO workspaces (id) VALUES (%s)", (workspace_id,))
        membership_rows = {(workspace_id, 'owner', 'owner') for workspace_id in owner_workspaces}
        membership_rows.update((workspace_id, 'member', 'member') for workspace_id in member_workspaces)
        if memory_owner_workspace is not None:
            membership_rows.add((memory_owner_workspace, 'memory-owner', 'member'))
        for workspace_id, user_id, role in membership_rows:
            conn.execute("INSERT INTO workspace_members (workspace_id, user_id, role) VALUES (%s, %s, %s)", (workspace_id, user_id, role))
        if project_workspace is None:
            conn.execute("INSERT INTO projects (id, owner_id) VALUES (77, 'owner')")
        else:
            conn.execute("INSERT INTO projects (id, owner_id, workspace_id) VALUES (77, 'owner', %s)", (project_workspace,))
        for index, workspace_id in enumerate(task_workspaces, start=1):
            conn.execute("INSERT INTO work_items (id, project_id, workspace_id) VALUES (%s, 77, %s)", (index, workspace_id))
        for index, workspace_id in enumerate(conversation_workspaces, start=1):
            conn.execute("INSERT INTO conversations (id, project_id, workspace_id) VALUES (%s, 77, %s)", (index, workspace_id))
        if member_workspaces:
            conn.execute("INSERT INTO project_members (id, project_id, user_id) VALUES (1, 77, 'member')")
        if memory_owner_workspace is not None:
            conn.execute("INSERT INTO memory_spaces (id, project_id, owner_id) VALUES (1, 77, 'memory-owner')")
        conn.commit()
        return conn

    def _project_workspace_migration(self):
        migration = [item for item in migrations.MIGRATIONS if item[0] == "140_project_workspace_scope"]
        self.assertEqual(len(migration), 1, "project workspace scope migration is missing")
        return migration

    def test_project_workspace_migration_uses_unique_owner_membership_and_is_idempotent(self):
        conn = self._project_workspace_fixture(owner_workspaces=(2,))
        migration = self._project_workspace_migration()
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["140_project_workspace_scope"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertEqual(conn.execute("SELECT workspace_id FROM projects WHERE id=77").fetchone(), (2,))
        self.assertIn("ix_projects_workspace_id", _indexes(conn, "projects"))
        self.assertEqual(conn.execute("SELECT delete_rule FROM information_schema.referential_constraints WHERE constraint_schema=DATABASE() AND table_name='projects' AND constraint_name='fk_projects_workspace'").fetchone(), ("RESTRICT",))

    def test_project_workspace_migration_enforces_task_and_conversation_workspace_foreign_keys(self):
        conn = self._project_workspace_fixture(owner_workspaces=(1,), project_workspace=1)
        migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())
        with self.assertRaises(MySQLIntegrityError):
            conn.execute("INSERT INTO work_items (id, project_id, workspace_id) VALUES (90, 77, 2)")
        conn.rollback()
        with self.assertRaises(MySQLIntegrityError):
            conn.execute("INSERT INTO conversations (id, project_id, workspace_id) VALUES (91, 77, 2)")
        conn.rollback()
        keys = {(row[0], row[1], row[2]) for row in conn.execute(
            "SELECT table_name, constraint_name, referenced_table_name "
            "FROM information_schema.key_column_usage WHERE table_schema=DATABASE() "
            "AND constraint_name IN ('fk_work_items_project_workspace', 'fk_conversations_project_workspace')"
        ).fetchall()}
        self.assertIn(("work_items", "fk_work_items_project_workspace", "projects"), keys)
        self.assertIn(("conversations", "fk_conversations_project_workspace", "projects"), keys)

    def test_project_workspace_migration_uses_unanimous_task_workspace(self):
        conn = self._project_workspace_fixture(owner_workspaces=(1, 2), task_workspaces=(2, 2))
        migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())
        self.assertEqual(conn.execute("SELECT workspace_id FROM projects WHERE id=77").fetchone(), (2,))

    def test_project_workspace_migration_uses_unanimous_conversation_workspace(self):
        conn = self._project_workspace_fixture(
            owner_workspaces=(1, 2), conversation_workspaces=(2, 2),
        )
        migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())
        self.assertEqual(conn.execute("SELECT workspace_id FROM projects WHERE id=77").fetchone(), (2,))

    def test_project_workspace_migration_rejects_existing_project_task_workspace_mismatch(self):
        conn = self._project_workspace_fixture(
            owner_workspaces=(1, 2), task_workspaces=(2,), project_workspace=1,
        )
        with self.assertRaisesRegex(RuntimeError, r"project 77.*workspace"):
            migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())

    def test_project_workspace_migration_rejects_existing_project_conversation_workspace_mismatch(self):
        conn = self._project_workspace_fixture(
            owner_workspaces=(1, 2), conversation_workspaces=(2,), project_workspace=1,
        )
        with self.assertRaisesRegex(RuntimeError, r"project 77.*workspace"):
            migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())

    def test_project_workspace_migration_rejects_conflicting_task_workspaces_with_project_id(self):
        conn = self._project_workspace_fixture(owner_workspaces=(1, 2), task_workspaces=(1, 2))
        with self.assertRaisesRegex(RuntimeError, r"project 77.*workspace"):
            migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())
        self.assertIsNone(conn.execute("SELECT workspace_id FROM projects WHERE id=77").fetchone()[0])

    def test_project_workspace_migration_rejects_missing_owner_membership(self):
        conn = self._project_workspace_fixture(owner_workspaces=())
        with self.assertRaisesRegex(RuntimeError, r"project 77.*owner"):
            migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())

    def test_project_workspace_migration_rejects_ambiguous_owner_membership(self):
        conn = self._project_workspace_fixture(owner_workspaces=(1, 2))
        with self.assertRaisesRegex(RuntimeError, r"project 77.*owner"):
            migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())

    def test_project_workspace_migration_rejects_project_member_workspace_mismatch(self):
        conn = self._project_workspace_fixture(owner_workspaces=(1,), member_workspaces=(2,))
        with self.assertRaisesRegex(RuntimeError, r"project 77.*member"):
            migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())

    def test_project_workspace_migration_rejects_memory_owner_workspace_mismatch(self):
        conn = self._project_workspace_fixture(owner_workspaces=(1,), memory_owner_workspace=2)
        with self.assertRaisesRegex(RuntimeError, r"project 77.*memory"):
            migrations.apply_migrations(conn, "mysql", self._project_workspace_migration())

    def test_agent_visibility_migration_is_idempotent_and_defaults_private(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE agents (id INT NOT NULL PRIMARY KEY, name VARCHAR(128) NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO agents (id, name) VALUES (1, 'legacy-agent')")
        migration = next(item for item in migrations.MIGRATIONS if item[0] == "138_agent_visibility")

        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), ["138_agent_visibility"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("visibility", _columns(conn, "agents"))
        self.assertEqual(conn.execute("SELECT visibility FROM agents WHERE id=1").fetchone(), ("private",))

        migrations.DOWN["138_agent_visibility"](conn, "mysql")
        self.assertNotIn("visibility", _columns(conn, "agents"))

    def test_inbox_actor_snapshot_migration_preserves_legacy_rows_as_unknown(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE inbox_items (id INT NOT NULL PRIMARY KEY, user_id VARCHAR(64) NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO inbox_items (id, user_id) VALUES (1, 'alice')")
        migration = next(item for item in migrations.MIGRATIONS if item[0] == "139_inbox_actor_snapshot")

        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), ["139_inbox_actor_snapshot"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertTrue({"actor_type", "actor_id"}.issubset(_columns(conn, "inbox_items")))
        self.assertEqual(conn.execute("SELECT actor_type, actor_id FROM inbox_items WHERE id=1").fetchone(),
                         (None, None))

        migrations.DOWN["139_inbox_actor_snapshot"](conn, "mysql")
        self.assertFalse({"actor_type", "actor_id"}.intersection(_columns(conn, "inbox_items")))

    def test_inbox_event_migration_removes_task_uniqueness_and_down_keeps_newest(self):
        conn = self._fresh_db()
        conn.execute(
            "CREATE TABLE inbox_items (id INT NOT NULL PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
            "work_item_id INT NULL, archived_at DATETIME NULL, created_at DATETIME NOT NULL, "
            "UNIQUE KEY ux_inbox_user_item (user_id, work_item_id)) ENGINE=InnoDB"
        )
        conn.execute(
            "INSERT INTO inbox_items (id, user_id, work_item_id, created_at) "
            "VALUES (1, 'alice', 9, '2026-01-01 00:00:00')"
        )
        migration = next(item for item in migrations.MIGRATIONS
                         if item[0] == "143_inbox_notification_events")

        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["143_inbox_notification_events"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertNotIn("ux_inbox_user_item", _indexes(conn, "inbox_items"))
        self.assertEqual(_index_columns(conn, "inbox_items")[
            "ix_inbox_user_archived_group_created"
        ], ("user_id", "archived_at", "work_item_id", "created_at", "id"))
        conn.execute(
            "INSERT INTO inbox_items (id, user_id, work_item_id, created_at) "
            "VALUES (2, 'alice', 9, '2026-01-02 00:00:00')"
        )
        conn.commit()

        migrations.DOWN["143_inbox_notification_events"](conn, "mysql")
        self.assertIn("ux_inbox_user_item", _indexes(conn, "inbox_items"))
        self.assertNotIn("ix_inbox_user_archived_group_created", _indexes(conn, "inbox_items"))
        self.assertEqual(list(conn.execute(
            "SELECT id FROM inbox_items WHERE user_id='alice' AND work_item_id=9"
        ).fetchall()), [(2,)])

    def test_chat_session_pinning_migration_is_idempotent_and_reversible(self):
        conn = self._fresh_db()
        conn.execute(
            "CREATE TABLE conversations (id INT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
            "workspace_id INT NOT NULL, updated_at DATETIME NOT NULL) ENGINE=InnoDB"
        )
        conn.execute(
            "INSERT INTO conversations (id, owner_id, workspace_id, updated_at) "
            "VALUES (1, 'alice', 1, '2026-01-01 00:00:00')"
        )
        migration = next(item for item in migrations.MIGRATIONS
                         if item[0] == "144_chat_session_pinning")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["144_chat_session_pinning"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("pinned_at", _columns(conn, "conversations"))
        self.assertEqual(_index_columns(conn, "conversations")[
            "ix_conversations_owner_workspace_pinned_updated"
        ], ("owner_id", "workspace_id", "pinned_at", "updated_at"))
        self.assertEqual(conn.execute(
            "SELECT pinned_at FROM conversations WHERE id=1"
        ).fetchone(), (None,))

        migrations.DOWN["144_chat_session_pinning"](conn, "mysql")
        self.assertNotIn("pinned_at", _columns(conn, "conversations"))
        self.assertNotIn("ix_conversations_owner_workspace_pinned_updated",
                         _indexes(conn, "conversations"))

    def test_chat_unread_cursor_migration_backfills_existing_rows_and_is_reversible(self):
        conn = self._fresh_db()
        conn.execute(
            "CREATE TABLE conversations (id INT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
            "workspace_id INT NOT NULL, updated_at DATETIME NOT NULL) ENGINE=InnoDB"
        )
        conn.execute(
            "CREATE TABLE messages (id INT PRIMARY KEY, conversation_id INT NOT NULL, "
            "role VARCHAR(16) NOT NULL, created_at DATETIME NOT NULL) ENGINE=InnoDB"
        )
        conn.execute(
            "INSERT INTO conversations (id, owner_id, workspace_id, updated_at) "
            "VALUES (1, 'alice', 1, '2026-01-01 00:00:00')"
        )
        conn.execute(
            "INSERT INTO messages (id, conversation_id, role, created_at) "
            "VALUES (1, 1, 'agent', '2026-01-01 00:00:00')"
        )
        migration = next(item for item in migrations.MIGRATIONS
                         if item[0] == "145_chat_unread_cursor")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["145_chat_unread_cursor"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("last_read_at", _columns(conn, "conversations"))
        self.assertIn("ix_conversations_owner_workspace_read", _indexes(conn, "conversations"))
        self.assertIn("ix_messages_conversation_role_created", _indexes(conn, "messages"))
        self.assertIsNotNone(conn.execute(
            "SELECT last_read_at FROM conversations WHERE id=1"
        ).fetchone()[0])

        migrations.DOWN["145_chat_unread_cursor"](conn, "mysql")
        self.assertNotIn("last_read_at", _columns(conn, "conversations"))
        self.assertNotIn("ix_conversations_owner_workspace_read", _indexes(conn, "conversations"))
        self.assertNotIn("ix_messages_conversation_role_created", _indexes(conn, "messages"))

    def test_task_reactions_migration_is_idempotent_and_reversible(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_items (id INT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO work_items (id) VALUES (1)")
        migration = next(item for item in migrations.MIGRATIONS
                         if item[0] == "147_work_item_reactions")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["147_work_item_reactions"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("ux_work_item_reaction_actor_emoji", _indexes(conn, "work_item_reactions"))
        conn.execute(
            "INSERT INTO work_item_reactions (work_item_id, actor_type, actor_id, emoji) "
            "VALUES (1, 'member', 'alice', '👍')"
        )
        conn.execute(
            "INSERT INTO work_item_reactions (work_item_id, actor_type, actor_id, emoji) "
            "VALUES (1, 'member', 'alice', '👍🏻')"
        )
        self.assertEqual(conn.execute("SELECT count(*) FROM work_item_reactions").fetchone()[0], 2)
        migrations.DOWN["147_work_item_reactions"](conn, "mysql")
        self.assertNotIn("work_item_reactions", {
            row[0] for row in conn.execute(
                "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
            ).fetchall()
        })

    def test_agent_tool_enabled_migration_defaults_existing_bindings_and_is_reversible(self):
        conn = self._fresh_db()
        conn.execute(
            "CREATE TABLE agent_tools (id INT PRIMARY KEY, agent_id INT, tool_id INT) ENGINE=InnoDB"
        )
        conn.execute("INSERT INTO agent_tools (id, agent_id, tool_id) VALUES (1, 7, 11)")
        migration = next(item for item in migrations.MIGRATIONS
                         if item[0] == "148_agent_tool_enabled")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["148_agent_tool_enabled"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("enabled", _columns(conn, "agent_tools"))
        self.assertEqual(conn.execute("SELECT enabled FROM agent_tools WHERE id=1").fetchone()[0], 1)
        migrations.DOWN["148_agent_tool_enabled"](conn, "mysql")
        self.assertNotIn("enabled", _columns(conn, "agent_tools"))

    def test_workspace_mcp_migration_is_idempotent_scoped_and_reversible(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("CREATE TABLE agents (id INT PRIMARY KEY) ENGINE=InnoDB")
        migration = next(item for item in migrations.MIGRATIONS if item[0] == "149_workspace_mcp")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), ["149_workspace_mcp"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertEqual(_index_columns(conn, "agent_workspace_mcp")["ux_agent_workspace_mcp"],
                         ("workspace_id", "agent_id", "server_id"))
        conn.execute("INSERT INTO workspaces (id) VALUES (1)")
        conn.execute("INSERT INTO agents (id) VALUES (1)")
        conn.execute("INSERT INTO workspace_mcp_servers (workspace_id, name, config, created_by) "
                     "VALUES (1, 'search', JSON_OBJECT('url', 'https://example.test'), 'alice')")
        conn.execute("INSERT INTO agent_workspace_mcp (workspace_id, agent_id, server_id) "
                     "VALUES (1, 1, 1)")
        migrations.DOWN["149_workspace_mcp"](conn, "mysql")
        tables = {row[0] for row in conn.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
        ).fetchall()}
        self.assertNotIn("workspace_mcp_servers", tables)
        self.assertNotIn("agent_workspace_mcp", tables)

    def test_agent_upload_cleanup_migration_is_idempotent_and_reversible(self):
        conn = self._fresh_db()
        migration = next(item for item in migrations.MIGRATIONS
                         if item[0] == "150_agent_upload_cleanup_ledger")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["150_agent_upload_cleanup_ledger"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        conn.execute(
            "INSERT INTO agent_upload_cleanups (agent_id, file_path, created_at, updated_at) "
            "VALUES (17, '/tmp/agent/guide.md', NOW(), NOW())"
        )
        self.assertEqual(conn.execute(
            "SELECT agent_id, status, attempts FROM agent_upload_cleanups"
        ).fetchone(), (17, "pending", 0))
        migrations.DOWN["150_agent_upload_cleanup_ledger"](conn, "mysql")
        tables = {row[0] for row in conn.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
        ).fetchall()}
        self.assertNotIn("agent_upload_cleanups", tables)

    def test_user_profile_preferences_migration_is_idempotent_and_preserves_rows(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE app_users (id VARCHAR(64) PRIMARY KEY, name VARCHAR(128)) ENGINE=InnoDB")
        conn.execute("INSERT INTO app_users (id, name) VALUES ('alice', 'Alice')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "129_user_profile_preferences"]
        self.assertEqual(len(migration), 1)
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["129_user_profile_preferences"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"language", "timezone", "profile_description"}.issubset(_columns(conn, "app_users")))
        self.assertEqual(conn.execute("SELECT name, language, timezone, profile_description FROM app_users WHERE id='alice'").fetchone(),
                         ("Alice", None, None, None))

    def test_notification_preferences_migration_is_idempotent_and_workspace_cascading(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO workspaces (id) VALUES (1)")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "130_notification_preferences"]
        self.assertEqual(len(migration), 1)
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["130_notification_preferences"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"workspace_id", "user_id", "preferences", "updated_at"}.issubset(
            _columns(conn, "notification_preferences")))
        self.assertIn("ux_notification_preferences_workspace_user", _indexes(conn, "notification_preferences"))

    def test_workspace_editable_details_migration_preserves_existing_data(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY, name VARCHAR(128) NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO workspaces (id, name) VALUES (1, 'Existing')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "131_workspace_editable_details"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["131_workspace_editable_details"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"context", "settings", "repos", "avatar_url"}.issubset(_columns(conn, "workspaces")))
        self.assertEqual(conn.execute("SELECT name, context, settings, repos, avatar_url FROM workspaces WHERE id=1").fetchone(),
                         ("Existing", None, None, None, None))

    def test_workspace_invitations_migration_adds_email_and_pending_constraint(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE app_users (id VARCHAR(64) PRIMARY KEY, name VARCHAR(128)) ENGINE=InnoDB")
        conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO app_users (id, name) VALUES ('alice', 'Alice')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "132_workspace_invitations"]
        self.assertEqual(len(migration), 1)
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["132_workspace_invitations"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertIn("email", _columns(conn, "app_users"))
        self.assertTrue({"workspace_id", "invitee_email", "invitee_user_id", "role", "status",
                         "expires_at", "pending_email"}.issubset(_columns(conn, "workspace_invitations")))
        self.assertIn("ux_workspace_invitations_pending_email", _indexes(conn, "workspace_invitations"))
        self.assertIn("uq_app_users_email", _indexes(conn, "app_users"))
        self.assertEqual(conn.execute("SELECT name, email FROM app_users WHERE id='alice'").fetchone(),
                         ("Alice", None))

    def test_workspace_share_links_migration_is_idempotent_and_reversible(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY) ENGINE=InnoDB")
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "133_workspace_share_links"]
        self.assertEqual(len(migration), 1)
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["133_workspace_share_links"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"workspace_id", "code", "created_by", "role", "expires_at",
                         "max_uses", "use_count", "is_active"}.issubset(
                             _columns(conn, "workspace_share_links")))
        self.assertIn("ux_workspace_share_links_code", _indexes(conn, "workspace_share_links"))
        migrations.DOWN["133_workspace_share_links"](conn, "mysql")
        self.assertFalse(_columns(conn, "workspace_share_links"))

    def test_task_run_transcript_snapshot_migration_defaults_legacy_rows(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_item_runs (id INT NOT NULL PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO work_item_runs (id) VALUES (1)")
        migration = next((item for item in migrations.MIGRATIONS
                          if item[0] == "134_task_run_transcript_project_snapshot"), None)
        self.assertIsNotNone(migration, "task run transcript snapshot migration must be registered")

        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["134_task_run_transcript_project_snapshot"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertTrue({"project_id_snapshot", "project_snapshot_recorded"}.issubset(
            _columns(conn, "work_item_runs")))
        self.assertEqual(conn.execute(
            "SELECT project_id_snapshot, project_snapshot_recorded FROM work_item_runs WHERE id=1"
        ).fetchone(), (None, 0))

        migrations.DOWN["134_task_run_transcript_project_snapshot"](conn, "mysql")
        self.assertFalse({"project_id_snapshot", "project_snapshot_recorded"} &
                         _columns(conn, "work_item_runs"))

    def test_automation_workspace_migration_backfills_legacy_records_to_default(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE workspaces (id INT NOT NULL PRIMARY KEY, slug VARCHAR(64) NOT NULL UNIQUE) ENGINE=InnoDB")
        conn.execute("INSERT INTO workspaces (id, slug) VALUES (1, 'default'), (2, 'other')")
        conn.execute("CREATE TABLE automations (id INT NOT NULL PRIMARY KEY, owner_id VARCHAR(64) NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO automations (id, owner_id) VALUES (7, 'alice'), (8, 'bob')")
        conn.execute("CREATE TABLE automation_triggers (id INT NOT NULL PRIMARY KEY, automation_id INT NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO automation_triggers (id, automation_id) VALUES (9, 7)")
        conn.execute("CREATE TABLE automation_runs (id INT NOT NULL PRIMARY KEY, automation_id INT NOT NULL, workspace_id INT NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO automation_runs (id, automation_id, workspace_id) VALUES (10, 7, 1)")
        conn.execute("CREATE TABLE automation_deliveries (id INT NOT NULL PRIMARY KEY, automation_id INT NOT NULL, workspace_id INT NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO automation_deliveries (id, automation_id, workspace_id) VALUES (11, 7, 1)")
        migration = next((item for item in migrations.MIGRATIONS
                          if item[0] == "135_automation_workspace_ownership"), None)
        self.assertIsNotNone(migration, "automation workspace ownership migration must be registered")

        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["135_automation_workspace_ownership"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("workspace_id", _columns(conn, "automations"))
        self.assertEqual(conn.execute(
            "SELECT id, workspace_id FROM automations ORDER BY id").fetchall(), ((7, 1), (8, 1)))
        self.assertEqual(conn.execute(
            "SELECT id, automation_id FROM automation_triggers").fetchall(), ((9, 7),))
        self.assertEqual(conn.execute(
            "SELECT id, workspace_id FROM automation_runs").fetchall(), ((10, 1),))
        self.assertEqual(conn.execute(
            "SELECT id, workspace_id FROM automation_deliveries").fetchall(), ((11, 1),))
        self.assertIn("ix_automations_workspace_id", _indexes(conn, "automations"))
        migrations.DOWN["135_automation_workspace_ownership"](conn, "mysql")
        self.assertNotIn("workspace_id", _columns(conn, "automations"))

    def test_automation_replay_idempotency_migration_preserves_legacy_replays(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE automation_deliveries ("
                     "id INT NOT NULL PRIMARY KEY, replayed_from INT NULL, "
                     "idem_key VARCHAR(128) NOT NULL DEFAULT '') ENGINE=InnoDB")
        # Older manual replays have no API replay key and can share the same source.
        conn.execute("INSERT INTO automation_deliveries (id, replayed_from, idem_key) "
                     "VALUES (1, 88, ''), (2, 88, '')")
        migration = next((item for item in migrations.MIGRATIONS
                          if item[0] == "136_automation_replay_idempotency"), None)
        self.assertIsNotNone(migration, "automation replay idempotency migration must be registered")

        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["136_automation_replay_idempotency"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("replay_idempotency_key", _columns(conn, "automation_deliveries"))
        self.assertEqual(conn.execute(
            "SELECT id, replayed_from, idem_key, replay_idempotency_key "
            "FROM automation_deliveries ORDER BY id").fetchall(),
            ((1, 88, "", None), (2, 88, "", None)))
        collation = conn.execute(
            "SELECT COLLATION_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='automation_deliveries' "
            "AND COLUMN_NAME='replay_idempotency_key'").fetchone()[0]
        self.assertEqual(collation, "utf8mb4_bin")
        self.assertIn("ux_automation_delivery_replay_idempotency",
                      _indexes(conn, "automation_deliveries"))
        conn.execute("INSERT INTO automation_deliveries "
                     "(id, replayed_from, replay_idempotency_key) VALUES (3, 88, 'same-key')")
        conn.execute("INSERT INTO automation_deliveries "
                     "(id, replayed_from, replay_idempotency_key) VALUES (4, 88, 'Same-Key')")
        with self.assertRaises(MySQLIntegrityError):
            conn.execute("INSERT INTO automation_deliveries "
                         "(id, replayed_from, replay_idempotency_key) VALUES (5, 88, 'same-key')")
        conn.rollback()

        migrations.DOWN["136_automation_replay_idempotency"](conn, "mysql")
        self.assertNotIn("replay_idempotency_key", _columns(conn, "automation_deliveries"))
        self.assertNotIn("ux_automation_delivery_replay_idempotency",
                         _indexes(conn, "automation_deliveries"))

    def test_task_status_catalog_migration_seeds_each_workspace_idempotently(self):
        self.conn.execute(
            "CREATE TABLE workspaces (id INT NOT NULL PRIMARY KEY, name VARCHAR(128) NOT NULL) ENGINE=InnoDB"
        )
        self.conn.execute("INSERT INTO workspaces (id, name) VALUES (1, 'default'), (2, 'second')")
        self.conn.execute(
            "CREATE TABLE work_items (id INT NOT NULL PRIMARY KEY, status VARCHAR(24) NOT NULL) ENGINE=InnoDB"
        )
        migration = next((item for item in migrations.MIGRATIONS
                          if item[0] == "128_task_status_catalog"), None)
        self.assertIsNotNone(migration, "task status catalog migration must be registered")

        migration[2](self.conn, "mysql")
        self.conn.execute(
            "DELETE FROM task_status_catalog"
        )
        self.conn.execute(
            "ALTER TABLE task_status_catalog MODIFY created_at DATETIME NOT NULL, "
            "MODIFY updated_at DATETIME NOT NULL"
        )
        migration[2](self.conn, "mysql")
        self.conn.commit()

        rows = self.conn.execute(
            "SELECT workspace_id, status_key, category, is_system FROM task_status_catalog "
            "ORDER BY workspace_id, position"
        ).fetchall()
        self.assertEqual(len(rows), 14)
        self.assertEqual({row[0] for row in rows}, {1, 2})
        status_length = self.conn.execute(
            "SELECT character_maximum_length FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='work_items' AND column_name='status'"
        ).fetchone()[0]
        self.assertEqual(status_length, 32)
        self.assertEqual(
            [(row[1], row[2], row[3]) for row in rows[:7]],
            [("backlog", "unstarted", 1), ("todo", "unstarted", 1),
             ("in_progress", "started", 1), ("in_review", "started", 1),
             ("blocked", "started", 1), ("done", "done", 1),
             ("cancelled", "closed", 1)],
        )

    def test_public_knowledge_mount_migration_private_backfills_and_is_idempotent(self):
        self.conn.execute(
            "CREATE TABLE knowledge_sources (id INT NOT NULL AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB"
        )
        self.conn.execute("INSERT INTO knowledge_sources () VALUES ()")
        self.conn.execute("CREATE TABLE projects (id INT NOT NULL AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        self.conn.execute("CREATE TABLE agents (id INT NOT NULL AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        migration = next((item for item in migrations.MIGRATIONS
                          if item[0] == "125_public_knowledge_source_mounts"), None)
        self.assertIsNotNone(migration, "public knowledge mount migration must be registered")

        migration[2](self.conn, "mysql")
        migration[2](self.conn, "mysql")
        self.conn.commit()

        self.assertEqual(self.conn.execute(
            "SELECT visibility FROM knowledge_sources WHERE id=1"
        ).fetchone()[0], "private")
        tables = {row[0] for row in self.conn.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
        ).fetchall()}
        self.assertTrue({"project_knowledge_source_mounts", "agent_knowledge_source_mounts"}.issubset(tables))
        self.assertIn("visibility", _columns(self.conn, "knowledge_sources"))

        self.conn.execute("INSERT INTO projects () VALUES ()")
        self.conn.execute("INSERT INTO agents () VALUES ()")
        self.conn.execute(
            "INSERT INTO project_knowledge_source_mounts (project_id, knowledge_source_id, mounted_by) "
            "VALUES (1, 1, 'alice')"
        )
        self.conn.execute(
            "INSERT INTO agent_knowledge_source_mounts (agent_id, knowledge_source_id, mounted_by) "
            "VALUES (1, 1, 'alice')"
        )
        self.conn.commit()
        with self.assertRaises(MySQLIntegrityError):
            self.conn.execute(
                "INSERT INTO project_knowledge_source_mounts (project_id, knowledge_source_id, mounted_by) "
                "VALUES (1, 1, 'alice')"
            )
        self.conn.rollback()
        self.conn.execute("DELETE FROM knowledge_sources WHERE id=1")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM project_knowledge_source_mounts"
        ).fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM agent_knowledge_source_mounts"
        ).fetchone()[0], 0)

    def test_scene_run_context_migration_backfills_project_and_workspace_from_source_message(self):
        self.conn.execute(
            "CREATE TABLE conversations (id INT NOT NULL PRIMARY KEY, project_id INT NULL, "
            "workspace_id INT NOT NULL) ENGINE=InnoDB"
        )
        self.conn.execute(
            "CREATE TABLE messages (id INT NOT NULL PRIMARY KEY, conversation_id INT NOT NULL) ENGINE=InnoDB"
        )
        self.conn.execute(
            "CREATE TABLE scene_runs (id INT NOT NULL PRIMARY KEY, source_message_id INT NULL) ENGINE=InnoDB"
        )
        self.conn.execute("INSERT INTO conversations (id, project_id, workspace_id) VALUES (1, 27, 3), (2, NULL, 1)")
        self.conn.execute("INSERT INTO messages (id, conversation_id) VALUES (101, 1), (102, 2)")
        self.conn.execute("INSERT INTO scene_runs (id, source_message_id) VALUES (1, 101), (2, 102), (3, 999)")
        migration = next((item for item in migrations.MIGRATIONS
                          if item[0] == "126_scene_run_project_workspace_context"), None)
        self.assertIsNotNone(migration, "scene runs must persist their caller context")

        migration[2](self.conn, "mysql")
        migration[2](self.conn, "mysql")
        self.conn.commit()

        columns = _columns(self.conn, "scene_runs")
        self.assertIn("project_id", columns)
        self.assertIn("workspace_id", columns)
        self.assertEqual(self.conn.execute(
            "SELECT project_id, workspace_id FROM scene_runs WHERE id=1"
        ).fetchone(), (27, 3))
        self.assertEqual(self.conn.execute(
            "SELECT project_id, workspace_id FROM scene_runs WHERE id=2"
        ).fetchone(), (None, 1))
        self.assertEqual(self.conn.execute(
            "SELECT project_id, workspace_id FROM scene_runs WHERE id=3"
        ).fetchone(), (None, 1))

    def test_automation_delivery_workspace_migration_backfills_from_run(self):
        self.conn.execute(
            "CREATE TABLE workspaces (id INT NOT NULL PRIMARY KEY) ENGINE=InnoDB")
        self.conn.execute("INSERT INTO workspaces (id) VALUES (1), (3)")
        self.conn.execute(
            "CREATE TABLE automation_runs (id INT NOT NULL PRIMARY KEY, workspace_id INT NOT NULL) ENGINE=InnoDB")
        self.conn.execute(
            "CREATE TABLE automation_deliveries (id INT NOT NULL PRIMARY KEY, automation_id INT NOT NULL, "
            "run_id INT NULL) ENGINE=InnoDB")
        self.conn.execute("INSERT INTO automation_runs (id, workspace_id) VALUES (7, 3)")
        self.conn.execute(
            "INSERT INTO automation_deliveries (id, automation_id, run_id) "
            "VALUES (11, 4, 7), (12, 4, NULL)")
        migration = next((item for item in migrations.MIGRATIONS
                          if item[0] == "127_automation_delivery_workspace_context"), None)
        self.assertIsNotNone(migration, "delivery workspace scope migration must be registered")

        migration[2](self.conn, "mysql")
        migration[2](self.conn, "mysql")
        self.conn.commit()

        self.assertIn("workspace_id", _columns(self.conn, "automation_deliveries"))
        self.assertEqual(list(self.conn.execute(
            "SELECT id, workspace_id FROM automation_deliveries ORDER BY id"
        ).fetchall()), [(11, 3), (12, 1)])
        self.assertIn("ix_automation_deliveries_workspace_id",
                      _indexes(self.conn, "automation_deliveries"))

    def test_channel_outbound_delivery_has_a_unique_durable_ledger(self):
        Base.metadata.create_all(bind=self.engine)
        migrations.apply_migrations(self.conn, "mysql")

        self.assertIn("channel_outbound_deliveries", {
            row[0] for row in self.conn.execute(
                "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
            ).fetchall()
        })
        columns = _columns(self.conn, "channel_outbound_deliveries")
        self.assertTrue({
            "chat_run_id", "receipt_id", "channel_config_id", "conversation_id",
            "agent_message_id", "channel_type", "target_ciphertext", "route_fingerprint",
            "status", "owner_token", "lease_expires_at", "attempts", "channel_message_id",
        }.issubset(columns))
        indexes = _index_columns(self.conn, "channel_outbound_deliveries")
        unique_index_columns = {}
        for name, column in self.conn.execute(
            "SELECT INDEX_NAME, COLUMN_NAME FROM information_schema.STATISTICS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND NON_UNIQUE=0 "
            "ORDER BY INDEX_NAME, SEQ_IN_INDEX", ("channel_outbound_deliveries",),
        ).fetchall():
            unique_index_columns.setdefault(name, []).append(column)
        unique_keys = {tuple(columns) for columns in unique_index_columns.values()}
        self.assertIn(("chat_run_id",), unique_keys)
        self.assertIn(("receipt_id",), unique_keys)

    def test_task_identifier_prefix_migration_adds_config_and_backfills_column_default(self):
        self.conn.execute("CREATE TABLE work_items (id INT AUTO_INCREMENT PRIMARY KEY)")
        migrations.m120_task_identifier_prefix(self.conn, "mysql")
        self.conn.commit()

        self.assertIn("identifier_prefix", _columns(self.conn, "work_items"))
        row = self.conn.execute(
            "SELECT prefix FROM task_identifier_configs WHERE id=1"
        ).fetchone()
        self.assertEqual(row[0], "TASK")
        self.conn.execute("INSERT INTO work_items () VALUES ()")
        prefix = self.conn.execute(
            "SELECT identifier_prefix FROM work_items WHERE id=1"
        ).fetchone()[0]
        self.assertEqual(prefix, "TASK")

    def test_workspace_task_migration_backfills_scoped_numbers_prefix_and_members(self):
        self.conn.execute("CREATE TABLE work_items (id INT AUTO_INCREMENT PRIMARY KEY, identifier_prefix VARCHAR(10) NOT NULL DEFAULT 'TASK')")
        self.conn.execute("CREATE TABLE task_identifier_configs (id INT PRIMARY KEY, prefix VARCHAR(10) NOT NULL)")
        self.conn.execute("INSERT INTO task_identifier_configs (id, prefix) VALUES (1, 'AF')")
        self.conn.execute("INSERT INTO work_items (id, identifier_prefix) VALUES (7, 'AF'), (9, 'AF')")
        self.conn.execute("CREATE TABLE app_users (id VARCHAR(64) PRIMARY KEY, role VARCHAR(16), active BOOLEAN)")
        self.conn.execute("INSERT INTO app_users (id, role, active) VALUES ('alice', 'member', 1), ('root', 'admin', 1)")

        migrations.m121_workspace_scoped_task_identifiers(self.conn, "mysql")
        self.conn.commit()

        workspace = self.conn.execute(
            "SELECT id, slug, issue_prefix, issue_counter FROM workspaces WHERE slug='default'"
        ).fetchone()
        self.assertEqual(workspace[1:], ("default", "AF", 9))
        self.assertEqual(list(self.conn.execute(
            "SELECT workspace_id, number, identifier_prefix FROM work_items ORDER BY id"
        ).fetchall()), [(workspace[0], 7, "AF"), (workspace[0], 9, "AF")])
        self.assertEqual(list(self.conn.execute(
            "SELECT user_id, role FROM workspace_members ORDER BY user_id"
        ).fetchall()), [("alice", "member"), ("root", "admin")])

        migrations.m121_workspace_scoped_task_identifiers(self.conn, "mysql")
        self.conn.commit()
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM workspace_members").fetchone()[0], 2)

    def test_conversation_workspace_migration_backfills_existing_history_and_is_idempotent(self):
        self.conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY)")
        self.conn.execute("INSERT INTO workspaces (id) VALUES (1), (2)")
        self.conn.execute(
            "CREATE TABLE conversations (id INT AUTO_INCREMENT PRIMARY KEY, workspace_id INT NULL)"
        )
        self.conn.execute(
            "INSERT INTO conversations (id, workspace_id) VALUES (1, NULL), (2, 2)"
        )

        migrations.m122_conversation_workspace_context(self.conn, "mysql")
        self.conn.commit()
        self.assertEqual(list(self.conn.execute(
            "SELECT id, workspace_id FROM conversations ORDER BY id"
        ).fetchall()), [(1, 1), (2, 2)])

        migrations.m122_conversation_workspace_context(self.conn, "mysql")
        self.conn.commit()
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM conversations WHERE workspace_id IS NULL"
        ).fetchone()[0], 0)

    def test_approval_workspace_migration_follows_linked_task_and_is_idempotent(self):
        self.conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY)")
        self.conn.execute("INSERT INTO workspaces (id) VALUES (1), (2)")
        self.conn.execute(
            "CREATE TABLE work_items (id INT PRIMARY KEY, workspace_id INT NOT NULL)"
        )
        self.conn.execute("INSERT INTO work_items (id, workspace_id) VALUES (9, 2)")
        self.conn.execute(
            "CREATE TABLE human_approvals (id INT AUTO_INCREMENT PRIMARY KEY, task_id VARCHAR(128) NULL)"
        )
        self.conn.execute(
            "INSERT INTO human_approvals (id, task_id) VALUES (1, '9'), (2, 'invalid'), (3, NULL)"
        )

        migrations.m123_approval_workspace_context(self.conn, "mysql")
        self.conn.commit()
        self.assertEqual(list(self.conn.execute(
            "SELECT id, workspace_id FROM human_approvals ORDER BY id"
        ).fetchall()), [(1, 2), (2, 1), (3, 1)])

        migrations.m123_approval_workspace_context(self.conn, "mysql")
        self.conn.commit()
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM human_approvals WHERE workspace_id IS NULL"
        ).fetchone()[0], 0)

    def test_automation_run_workspace_migration_backfills_default_and_is_idempotent(self):
        self.conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY)")
        self.conn.execute("INSERT INTO workspaces (id) VALUES (1), (2)")
        self.conn.execute(
            "CREATE TABLE automation_runs (id INT PRIMARY KEY, workspace_id INT NULL)"
        )
        self.conn.execute(
            "INSERT INTO automation_runs (id, workspace_id) VALUES (1, NULL), (2, 2)"
        )

        migrations.m124_automation_run_workspace_context(self.conn, "mysql")
        self.conn.commit()
        self.assertEqual(list(self.conn.execute(
            "SELECT id, workspace_id FROM automation_runs ORDER BY id"
        ).fetchall()), [(1, 1), (2, 2)])

        migrations.m124_automation_run_workspace_context(self.conn, "mysql")
        self.conn.commit()
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM automation_runs WHERE workspace_id IS NULL"
        ).fetchone()[0], 0)

    def test_fresh_metadata_project_workspace_has_non_null_fk_and_migration_is_idempotent(self):
        Base.metadata.create_all(bind=self.engine)
        migration = self._project_workspace_migration()
        self.assertEqual(migrations.apply_migrations(self.conn, "mysql", migration), ["140_project_workspace_scope"])
        self.assertEqual(migrations.apply_migrations(self.conn, "mysql", migration), [])
        self.assertIn("workspace_id", _columns(self.conn, "projects"))
        nullable = self.conn.execute(
            "SELECT is_nullable FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='projects' AND column_name='workspace_id'"
        ).fetchone()[0]
        self.assertEqual(nullable, "NO")
        self.assertEqual(self.conn.execute(
            "SELECT delete_rule FROM information_schema.referential_constraints WHERE constraint_schema=DATABASE() AND table_name='projects' AND constraint_name='fk_projects_workspace'"
        ).fetchone(), ("RESTRICT",))
        workspace_fks = [row[0] for row in self.conn.execute(
            "SELECT DISTINCT constraint_name FROM information_schema.key_column_usage "
            "WHERE table_schema=DATABASE() AND table_name='projects' AND column_name='workspace_id' "
            "AND referenced_table_name='workspaces'"
        ).fetchall()]
        self.assertEqual(workspace_fks, ["fk_projects_workspace"])
        migrations.DOWN["140_project_workspace_scope"](self.conn, "mysql")
        self.assertNotIn("workspace_id", _columns(self.conn, "projects"))

    def test_fresh_db_applies_all_and_creates_expected_tables(self):
        conn = self._fresh_db()
        # Production init_db creates ORM tables before applying incremental migrations.
        Base.metadata.create_all(bind=self.engine)
        applied = migrations.apply_migrations(conn, "mysql")
        self.assertEqual(len(applied), len(migrations.MIGRATIONS))
        self.assertEqual(migrations.applied_versions(conn, "mysql"),
                         [entry[0] for entry in migrations.MIGRATIONS])
        tables = {row[0] for row in conn.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
        ).fetchall()}
        for name in ("schema_migrations", "knowledge_tags", "knowledge_source_tags", "scheduled_tasks"):
            self.assertIn(name, tables)

    def test_idempotent_second_run_and_pending_ledger(self):
        conn = self._fresh_db()
        Base.metadata.create_all(bind=self.engine)
        self.assertEqual(len(migrations.pending_versions(conn, "mysql")), len(migrations.MIGRATIONS))
        first = migrations.apply_migrations(conn, "mysql")
        self.assertTrue(first)
        self.assertEqual(migrations.apply_migrations(conn, "mysql"), [])
        self.assertEqual(migrations.pending_versions(conn, "mysql"), [])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
                         len(migrations.MIGRATIONS))

    def test_child_stage_migration_is_idempotent_and_reversible(self):
        conn = self._fresh_db()
        Base.metadata.create_all(bind=self.engine)
        versions = [version for version, _description, _up in migrations.MIGRATIONS]
        stage_index = versions.index("095_work_item_child_stages")
        through_stage = migrations.MIGRATIONS[:stage_index + 1]
        applied = migrations.apply_migrations(conn, "mysql", migrations=through_stage)
        self.assertIn("095_work_item_child_stages", applied)
        self.assertIn("stage", _columns(conn, "work_items"))
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migrations=through_stage), [])
        rolled_back = migrations.rollback_to(
            conn, "mysql", "094_automation_collaborators_and_originators", migrations=through_stage)
        self.assertEqual(rolled_back, ["095_work_item_child_stages"])
        self.assertNotIn("stage", _columns(conn, "work_items"))

    def test_knowledge_source_generation_migration_preserves_legacy_rows(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE knowledge_sources (id INT PRIMARY KEY, name VARCHAR(128) NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO knowledge_sources (id, name) VALUES (1, 'legacy')")
        conn.commit()

        migrations.m106_knowledge_source_index_generation(conn, "mysql")
        self.assertIn("index_generation", _columns(conn, "knowledge_sources"))
        self.assertEqual(conn.execute(
            "SELECT index_generation FROM knowledge_sources WHERE id=1").fetchone()[0], 1)
        migrations.m106_knowledge_source_index_generation(conn, "mysql")
        self.assertEqual(conn.execute(
            "SELECT index_generation FROM knowledge_sources WHERE id=1").fetchone()[0], 1)

    def test_manual_run_idempotency_migration_adds_nullable_scoped_unique_key(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE automation_runs (id INT AUTO_INCREMENT PRIMARY KEY, "
                     "automation_id INT NOT NULL) ENGINE=InnoDB")
        conn.commit()

        migrations.m096_automation_run_idempotency(conn, "mysql")
        migrations.m096_automation_run_idempotency(conn, "mysql")

        self.assertIn("idempotency_key", _columns(conn, "automation_runs"))
        self.assertIn("ux_automation_run_idempotency", _indexes(conn, "automation_runs"))
        nullable = conn.execute(
            "SELECT IS_NULLABLE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() "
            "AND TABLE_NAME='automation_runs' AND COLUMN_NAME='idempotency_key'").fetchone()[0]
        self.assertEqual(nullable, "YES")
        conn.execute("INSERT INTO automation_runs (automation_id, idempotency_key) VALUES (1, NULL)")
        conn.execute("INSERT INTO automation_runs (automation_id, idempotency_key) VALUES (1, NULL)")
        conn.execute("INSERT INTO automation_runs (automation_id, idempotency_key) VALUES (1, 'same')")
        with self.assertRaises(MySQLIntegrityError):
            conn.execute("INSERT INTO automation_runs (automation_id, idempotency_key) VALUES (1, 'same')")

    def test_manual_run_idempotency_byte_migration_expands_column_without_losing_keys(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE automation_runs (id INT AUTO_INCREMENT PRIMARY KEY, "
                     "automation_id INT NOT NULL, idempotency_key VARCHAR(128) NULL, "
                     "UNIQUE KEY ux_automation_run_idempotency (automation_id, idempotency_key)) "
                     "ENGINE=InnoDB")
        conn.execute("INSERT INTO automation_runs (automation_id, idempotency_key) VALUES (1, 'legacy-key')")
        conn.commit()

        migrations.m137_automation_manual_run_idempotency_bytes(conn, "mysql")
        migrations.m137_automation_manual_run_idempotency_bytes(conn, "mysql")

        column_type, collation = conn.execute(
            "SELECT COLUMN_TYPE, COLLATION_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='automation_runs' "
            "AND COLUMN_NAME='idempotency_key'").fetchone()
        self.assertEqual(column_type, "varchar(255)")
        self.assertEqual(collation, "utf8mb4_bin")
        self.assertEqual(conn.execute(
            "SELECT idempotency_key FROM automation_runs WHERE id=1").fetchone()[0], "legacy-key")
        conn.execute("INSERT INTO automation_runs (automation_id, idempotency_key) VALUES (1, 'LEGACY-KEY')")

    def test_child_stage_migration_adds_column_to_legacy_work_items(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_items (id INT PRIMARY KEY)")
        migrations.m095_work_item_child_stages(conn, "mysql")
        migrations.m095_work_item_child_stages(conn, "mysql")
        self.assertIn("stage", _columns(conn, "work_items"))
        column = conn.execute(
            "SELECT DATA_TYPE, IS_NULLABLE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='work_items' AND COLUMN_NAME='stage'").fetchone()
        self.assertEqual(column, ("int", "YES"))

    def test_failure_is_not_recorded(self):
        def boom(_conn, _dialect):
            raise RuntimeError("boom")
        with self.assertRaisesRegex(RuntimeError, "boom"):
            migrations.apply_migrations(self.conn, "mysql", migrations=[("900_boom", "故意失败", boom)])
        self.conn.rollback()
        self.assertNotIn("900_boom", migrations.applied_versions(self.conn, "mysql"))

    def test_legacy_db_expands(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE agent_memories (id INTEGER AUTO_INCREMENT PRIMARY KEY, agent_id INTEGER NOT NULL, content TEXT)")
        conn.execute("CREATE TABLE knowledge_sources (id INTEGER AUTO_INCREMENT PRIMARY KEY, name VARCHAR(128) NOT NULL)")
        conn.commit()
        applied = migrations.apply_migrations(conn, "mysql", migrations=migrations.MIGRATIONS[:2])
        self.assertIn("001_agent_memories_domain_id", applied)
        self.assertIn("002_knowledge_sources_status_file_path", applied)
        self.assertIn("domain_id", _columns(conn, "agent_memories"))
        self.assertTrue({"status", "file_path"}.issubset(_columns(conn, "knowledge_sources")))

    def test_works_through_proxy_connection(self):
        class Proxy:
            def __init__(self, inner): self._inner = inner
            def cursor(self): return self._inner.cursor()
            def commit(self): self._inner.commit()
            def rollback(self): self._inner.rollback()
            def close(self): self._inner.close()
        raw = self.engine.raw_connection()
        proxy = Proxy(raw)
        try:
            Base.metadata.create_all(bind=self.engine)
            applied = migrations.apply_migrations(proxy, "mysql")
            self.assertEqual(len(applied), len(migrations.MIGRATIONS))
            self.assertEqual(migrations.pending_versions(proxy, "mysql"), [])
        finally:
            try:
                proxy.rollback()
            finally:
                proxy.close()

    def test_project_memory_spaces_backfill_is_one_per_project_and_idempotent(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE agents (id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, owner_id VARCHAR(64), name VARCHAR(128), visibility VARCHAR(16))")
        conn.execute("INSERT INTO projects VALUES (1, 'alice', 'Project A', 'public')")
        conn.execute("INSERT INTO projects VALUES (2, 'bob', 'Project B', 'private')")
        migrations.m061_project_memory_spaces(conn, "mysql")
        migrations.m061_project_memory_spaces(conn, "mysql")
        rows = list(conn.execute("SELECT project_id, owner_id, name, visibility FROM memory_spaces ORDER BY project_id").fetchall())
        self.assertEqual(rows, [(1, "alice", "Project A 记忆空间", "public"),
                                (2, "bob", "Project B 记忆空间", "private")])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM memory_spaces").fetchone()[0], 2)

    def test_decision_model_scope_and_secret_upgrade_preserves_legacy_row(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE decision_models (id INTEGER PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, name VARCHAR(128) NOT NULL, bindings JSON, health VARCHAR(16), base_url VARCHAR(255))")
        conn.execute("INSERT INTO decision_models VALUES (1, 'alice', 'old', JSON_ARRAY(), 'unprobed', NULL)")
        conn.commit()
        migrations.m064_decision_model_scope_and_secret(conn, "mysql")
        migrations.m064_decision_model_scope_and_secret(conn, "mysql")
        self.assertTrue({"domain_id", "api_key_encrypted"}.issubset(_columns(conn, "decision_models")))
        self.assertEqual(conn.execute("SELECT domain_id, api_key_encrypted FROM decision_models WHERE id=1").fetchone(), (None, ""))

    def test_chat_triage_message_column_upgrade_is_idempotent_and_preserves_history(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, content TEXT NOT NULL)")
        conn.execute("INSERT INTO messages VALUES (1, 'old history')")
        conn.commit()
        migrations.m065_message_chat_triage(conn, "mysql")
        migrations.m065_message_chat_triage(conn, "mysql")
        self.assertIn("decision_json", _columns(conn, "messages"))
        self.assertEqual(conn.execute("SELECT content, decision_json FROM messages WHERE id=1").fetchone(),
                         ("old history", None))

    def test_scene_runs_migration_is_idempotent_and_caller_scoped(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE orchestration_instances (id INTEGER PRIMARY KEY)")
        conn.commit()
        migration = [item for item in migrations.MIGRATIONS if item[0] == "068_scene_runs"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["068_scene_runs"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"scene_id", "caller_id", "trigger_source", "status", "input_json",
                         "output_json", "node_outputs_json", "scene_yaml_snapshot"}.issubset(_columns(conn, "scene_runs")))
        self.assertTrue({"ix_scene_runs_scene_id", "ix_scene_runs_caller_id", "ix_scene_runs_status"}.issubset(_indexes(conn, "scene_runs")))

    def test_scene_chat_idempotency_migration_adds_unique_caller_message_key(self):
        from pymysql.err import IntegrityError

        conn = self._fresh_db()
        conn.execute("CREATE TABLE scene_runs (id INT PRIMARY KEY, caller_id VARCHAR(64) NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO scene_runs (id, caller_id) VALUES (1, 'legacy')")
        conn.commit()
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "107_scene_chat_message_idempotency"]

        self.assertEqual([item[0] for item in migration], ["107_scene_chat_message_idempotency"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["107_scene_chat_message_idempotency"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertIn("source_message_id", _columns(conn, "scene_runs"))
        self.assertIn("ux_scene_runs_caller_source_message", _indexes(conn, "scene_runs"))
        self.assertEqual(conn.execute(
            "SELECT caller_id, source_message_id FROM scene_runs WHERE id=1").fetchone(),
            ("legacy", None))

        conn.execute("INSERT INTO scene_runs (id, caller_id, source_message_id) VALUES (2, 'bob', 44)")
        conn.execute("INSERT INTO scene_runs (id, caller_id, source_message_id) VALUES (3, 'alice', 44)")
        conn.commit()
        with self.assertRaises(IntegrityError):
            conn.execute("INSERT INTO scene_runs (id, caller_id, source_message_id) VALUES (4, 'bob', 44)")
        conn.rollback()

    def test_scene_run_cancel_migration_preserves_legacy_rows_and_is_idempotent(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE scene_runs (id INT PRIMARY KEY, caller_id VARCHAR(64) NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO scene_runs (id, caller_id) VALUES (1, 'alice')")
        conn.commit()
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "108_scene_run_cancellation"]

        self.assertEqual([item[0] for item in migration], ["108_scene_run_cancellation"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["108_scene_run_cancellation"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertIn("cancel_requested_at", _columns(conn, "scene_runs"))
        self.assertEqual(conn.execute(
            "SELECT caller_id, cancel_requested_at FROM scene_runs WHERE id=1").fetchone(),
            ("alice", None))

    def test_task_comment_thread_migration_is_idempotent_and_preserves_rows(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_item_comments (id INTEGER PRIMARY KEY, work_item_id INTEGER NOT NULL, body TEXT NOT NULL)")
        conn.execute("INSERT INTO work_item_comments VALUES (1, 7, 'existing')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "070_work_item_comment_threads"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["070_work_item_comment_threads"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertIn("parent_id", _columns(conn, "work_item_comments"))
        self.assertIn("ix_work_item_comments_parent_id", _indexes(conn, "work_item_comments"))
        self.assertEqual(conn.execute("SELECT body, parent_id FROM work_item_comments WHERE id=1").fetchone(), ("existing", None))

    def test_task_run_lease_migration_enforces_unique_active_slot(self):
        conn = self._fresh_db()
        migration = [item for item in migrations.MIGRATIONS if item[0] == "071_work_item_run_leases"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["071_work_item_run_leases"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        conn.execute("INSERT INTO work_item_run_leases (work_item_id, agent_id, run_id, worker_id, acquired_at) VALUES (1, 2, 'run-a', 'worker-a', '2026-11-16 00:00:00')")
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO work_item_run_leases (work_item_id, agent_id, run_id, worker_id, acquired_at) VALUES (1, 2, 'run-b', 'worker-b', '2026-11-16 00:00:01')")

    def test_task_saved_views_migration_is_idempotent_and_owner_scoped(self):
        conn = self._fresh_db()
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "098_task_saved_views"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["098_task_saved_views"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"id", "owner_id", "name", "filters_json"}.issubset(
            _columns(conn, "task_saved_views")))
        self.assertIn("ux_task_saved_views_owner_name", _indexes(conn, "task_saved_views"))
        conn.execute("INSERT INTO task_saved_views (owner_id, name, filters_json) VALUES ('alice', 'Mine', '{}')")
        conn.execute("INSERT INTO task_saved_views (owner_id, name, filters_json) VALUES ('bob', 'Mine', '{}')")
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO task_saved_views (owner_id, name, filters_json) VALUES ('alice', 'Mine', '{}')")

    def test_task_metadata_migration_is_idempotent_and_scope_unique(self):
        conn = self._fresh_db()
        migration = [item for item in migrations.MIGRATIONS if item[0] == "099_task_metadata"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["099_task_metadata"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"id", "scope_type", "scope_id", "normalized_name", "color"}.issubset(
            _columns(conn, "task_labels")))
        self.assertTrue({"work_item_id", "label_id"}.issubset(_columns(conn, "work_item_label_links")))
        self.assertTrue({"scope_type", "scope_id", "type", "config_json", "archived_at"}.issubset(
            _columns(conn, "task_property_definitions")))
        self.assertTrue({"work_item_id", "property_id", "value_json"}.issubset(
            _columns(conn, "work_item_property_values")))
        self.assertIn("ux_task_labels_scope_name", _indexes(conn, "task_labels"))
        self.assertIn("ux_task_property_scope_name", _indexes(conn, "task_property_definitions"))
        conn.execute("INSERT INTO task_labels (scope_type, scope_id, owner_id, name, normalized_name, description, color) VALUES ('user', 'alice', 'alice', 'Bug', 'bug', '', '#cc2233')")
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO task_labels (scope_type, scope_id, owner_id, name, normalized_name, description, color) VALUES ('user', 'alice', 'alice', 'bug', 'bug', '', '#cc2233')")

    def test_project_planning_migration_preserves_runtime_status(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE projects (id INT AUTO_INCREMENT PRIMARY KEY, status VARCHAR(16) NOT NULL DEFAULT 'pending')")
        conn.execute("INSERT INTO projects (status) VALUES ('running')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "100_project_planning"]

        self.assertEqual(len(migration), 1, "project planning migration must be registered")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["100_project_planning"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"description", "icon", "priority", "planning_status", "start_date", "due_date"}.issubset(
            _columns(conn, "projects")))
        row = conn.execute("SELECT status, planning_status, priority FROM projects WHERE id = 1").fetchone()
        self.assertEqual(row, ("running", "planned", "none"))

    def test_task_date_migration_adds_nullable_start_date_to_legacy_work_items(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_items (id INT AUTO_INCREMENT PRIMARY KEY, due_date VARCHAR(32) NULL)")
        conn.execute("INSERT INTO work_items (due_date) VALUES ('2026-11-30')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "102_task_start_date"]

        self.assertEqual(len(migration), 1, "task date migration must be registered")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["102_task_start_date"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertIn("start_date", _columns(conn, "work_items"))
        column = conn.execute(
            "SELECT DATA_TYPE, IS_NULLABLE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='work_items' AND COLUMN_NAME='start_date'").fetchone()
        self.assertEqual(column, ("date", "YES"))
        self.assertEqual(conn.execute("SELECT start_date, due_date FROM work_items WHERE id=1").fetchone(),
                         (None, "2026-11-30"))

    def test_team_run_provenance_migration_is_idempotent_and_legacy_runs_are_unprivileged(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_item_runs (id INTEGER AUTO_INCREMENT PRIMARY KEY, run_id VARCHAR(80) NOT NULL)")
        conn.execute("INSERT INTO work_item_runs (run_id) VALUES ('legacy')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "101_team_run_provenance"]

        self.assertEqual(len(migration), 1, "team run provenance migration must be registered")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["101_team_run_provenance"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"leader_team_id", "is_leader_run"}.issubset(_columns(conn, "work_item_runs")))
        self.assertEqual(conn.execute(
            "SELECT leader_team_id, is_leader_run FROM work_item_runs WHERE run_id='legacy'",
        ).fetchone(), (None, 0))

    def test_project_resource_migration_adds_scoped_unique_constraint(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY)")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "072_project_resources"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["072_project_resources"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"project_id", "type", "url", "ref", "default_branch_hint", "created_by"}.issubset(_columns(conn, "project_resources")))
        conn.execute("INSERT INTO projects (id) VALUES (1)")
        conn.execute("INSERT INTO project_resources (project_id, type, url, ref, created_by, created_at) VALUES (1, 'github_repo', 'https://example.test/repo', 'main', 'alice', '2026-11-16')")
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO project_resources (project_id, type, url, ref, created_by, created_at) VALUES (1, 'github_repo', 'https://example.test/repo', 'main', 'alice', '2026-11-16')")

    def test_project_resource_label_position_migration_backfills_stable_order(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE project_resources (id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, "
                     "created_at DATETIME NOT NULL) ENGINE=InnoDB")
        conn.execute("INSERT INTO project_resources (id, project_id, created_at) VALUES "
                     "(12, 1, '2026-01-01'), (10, 1, '2026-01-02'), (20, 2, '2026-01-01')")

        migrations.m179_project_resource_labels_positions(conn, "mysql")
        self.assertTrue({"label", "position"}.issubset(_columns(conn, "project_resources")))
        self.assertEqual(conn.execute(
            "SELECT id, label, position FROM project_resources ORDER BY id",
        ).fetchall(), ((10, None, 0), (12, None, 1), (20, None, 0)))

        conn.execute("UPDATE project_resources SET position = 9 WHERE id = 10")
        migrations.m179_project_resource_labels_positions(conn, "mysql")
        self.assertEqual(conn.execute(
            "SELECT id, position FROM project_resources ORDER BY id",
        ).fetchall(), ((10, 9), (12, 1), (20, 0)))

    def test_automation_run_migration_adds_inputs_and_schedule_dedup(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE automation_runs (id INTEGER AUTO_INCREMENT PRIMARY KEY, trigger_id INTEGER)")
        conn.execute("CREATE TABLE work_items (id INTEGER AUTO_INCREMENT PRIMARY KEY)")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "079_automation_run_inputs"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["079_automation_run_inputs"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"input_encrypted", "schedule_slot", "task_id"}.issubset(_columns(conn, "automation_runs")))
        self.assertIn("automation_run_id", _columns(conn, "work_items"))
        conn.execute("INSERT INTO automation_runs (trigger_id, schedule_slot) VALUES (2, 'slot')")
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO automation_runs (trigger_id, schedule_slot) VALUES (2, 'slot')")

    def test_automation_collaborator_migration_adds_grants_and_originators(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE automation_triggers (id INTEGER AUTO_INCREMENT PRIMARY KEY, automation_id INTEGER NOT NULL)")
        conn.execute("CREATE TABLE automation_runs (id INTEGER AUTO_INCREMENT PRIMARY KEY, automation_id INTEGER NOT NULL)")
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "094_automation_collaborators_and_originators"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["094_automation_collaborators_and_originators"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertIn("created_by", _columns(conn, "automation_triggers"))
        self.assertIn("requested_by_id", _columns(conn, "automation_runs"))
        self.assertIn("granted_by", _columns(conn, "automation_collaborators"))
        conn.execute("INSERT INTO automation_collaborators (automation_id, user_id, granted_by, created_at) VALUES (1, 'bob', 'alice', NOW())")
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO automation_collaborators (automation_id, user_id, granted_by, created_at) VALUES (1, 'bob', 'root', NOW())")

    def test_scene_and_automation_offline_migrations_add_checkpoints(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE scene_runs (id INTEGER AUTO_INCREMENT PRIMARY KEY, status VARCHAR(16))")
        scene = [item for item in migrations.MIGRATIONS if item[0] == "080_scene_offline_queue"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", scene), ["080_scene_offline_queue"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", scene), [])
        self.assertTrue({"pending_node", "pending_agent_message_id"}.issubset(_columns(conn, "scene_runs")))
        conn.execute("CREATE TABLE automation_runs (id INTEGER AUTO_INCREMENT PRIMARY KEY)")
        automation = [item for item in migrations.MIGRATIONS if item[0] == "081_automation_offline_queue"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", automation), ["081_automation_offline_queue"])
        self.assertIn("agent_message_id", _columns(conn, "automation_runs"))

    def test_domain_finetune_opt_in_defaults_closed(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE domains (id INTEGER PRIMARY KEY, name VARCHAR(128))")
        conn.execute("CREATE TABLE finetune_batches (id INTEGER PRIMARY KEY, owner_id VARCHAR(64))")
        conn.execute("INSERT INTO domains VALUES (1, 'private')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "082_domain_finetune_opt_in"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["082_domain_finetune_opt_in"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertEqual(conn.execute("SELECT finetune_enabled FROM domains WHERE id=1").fetchone()[0], 0)
        self.assertIn("domain_id", _columns(conn, "finetune_batches"))

    def test_project_resource_identity_hash_backfills_and_adds_short_unique_index(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE project_resources (id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, type VARCHAR(32) NOT NULL, url VARCHAR(1024) NOT NULL, ref VARCHAR(128) NOT NULL)")
        conn.execute("INSERT INTO project_resources VALUES (1, 2, 'github_repo', 'https://example.test/repo.git', 'main')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "083_project_resource_identity_hash"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["083_project_resource_identity_hash"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        expected = hashlib.sha256(json.dumps([2, "github_repo", "https://example.test/repo.git", "main"],
                                             ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        identity_key = conn.execute("SELECT identity_key FROM project_resources WHERE id=1").fetchone()[0]
        self.assertEqual(identity_key, expected)
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO project_resources VALUES (2, 2, 'github_repo', 'https://other.test/repo.git', 'main', %s)", (identity_key,))

    def test_runtime_executor_and_remote_lease_migrations_preserve_legacy_rows(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE runtime_registry (id INTEGER PRIMARY KEY, machine_id VARCHAR(64), cli VARCHAR(64))")
        conn.execute("INSERT INTO runtime_registry VALUES (1, 'legacy-machine', 'dsh')")
        conn.execute("CREATE TABLE agents (id INTEGER PRIMARY KEY, name VARCHAR(128))")
        conn.execute("INSERT INTO agents VALUES (1, 'legacy-agent')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "073_runtime_executor_identity"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["073_runtime_executor_identity"])
        self.assertEqual(conn.execute("SELECT machine_id, executor_id FROM runtime_registry").fetchone(), ("legacy-machine", None))
        self.assertIn("token_digest", _columns(conn, "runtime_executors"))
        conn.execute("CREATE TABLE work_item_run_leases (id INTEGER PRIMARY KEY, work_item_id INTEGER NOT NULL, agent_id INTEGER NOT NULL, run_id VARCHAR(80) NOT NULL, worker_id VARCHAR(64) NOT NULL, acquired_at DATETIME NOT NULL, UNIQUE(work_item_id, agent_id), UNIQUE(run_id))")
        conn.execute("INSERT INTO work_item_run_leases VALUES (1, 2, 1, 'legacy-run', 'worker', '2026-11-16 00:00:00')")
        remote = [item for item in migrations.MIGRATIONS if item[0] == "074_remote_execution_leases"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", remote), ["074_remote_execution_leases"])
        self.assertIn("run_token_digest", _columns(conn, "work_item_run_leases"))
        self.assertEqual(conn.execute("SELECT run_id, generation FROM work_item_run_leases WHERE id=1").fetchone(), ("legacy-run", 0))

    def test_execution_events_migration_preserves_legacy_runs(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_item_runs (id INTEGER PRIMARY KEY, run_id VARCHAR(80) NOT NULL UNIQUE, summary TEXT)")
        conn.execute("INSERT INTO work_item_runs VALUES (1, 'legacy-run', 'old result')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "075_execution_events"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["075_execution_events"])
        self.assertTrue({"run_id", "sequence", "event_type", "payload_json", "created_at"}.issubset(_columns(conn, "execution_events")))
        self.assertEqual(conn.execute("SELECT run_id, summary, lease_generation FROM work_item_runs").fetchone(),
                         ("legacy-run", "old result", 0))

    def test_finetune_dataset_snapshot_migration_preserves_legacy_batches(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE finetune_batches (id INTEGER PRIMARY KEY, owner_id VARCHAR(64), fingerprint VARCHAR(64))")
        conn.execute("INSERT INTO finetune_batches VALUES (1, 'alice', 'old-fingerprint')")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "084_finetune_dataset_snapshot"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["084_finetune_dataset_snapshot"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"dataset_jsonl", "source_manifest_json"}.issubset(_columns(conn, "finetune_batches")))
        self.assertEqual(conn.execute("SELECT dataset_jsonl, source_manifest_json, fingerprint FROM finetune_batches WHERE id=1").fetchone(),
                         (None, None, "old-fingerprint"))

    def test_finetune_execution_migration_adds_durable_job_fields_idempotently(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE finetune_batches (id INTEGER PRIMARY KEY, owner_id VARCHAR(64), status VARCHAR(24))")
        migration = [item for item in migrations.MIGRATIONS if item[0] == "088_finetune_execution"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), ["088_finetune_execution"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"training_attempts", "training_started_at", "training_finished_at",
                         "training_error", "training_artifact_dir"}.issubset(
                             _columns(conn, "finetune_batches")))
        self.assertIn("ix_finetune_batches_training_queue", _indexes(conn, "finetune_batches"))

    def test_scene_node_checkpoint_migration_adds_leases_and_unique_node_identity(self):
        conn = self._fresh_db()
        Base.metadata.create_all(bind=self.engine)
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "085_scene_node_checkpoints"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["085_scene_node_checkpoints"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"lease_owner", "lease_expires_at", "attempts"}.issubset(
            _columns(conn, "scene_runs")))
        self.assertTrue({"scene_run_id", "node_name", "conversation_id", "agent_message_id",
                         "output_text", "attempts"}.issubset(_columns(conn, "scene_node_runs")))

    def test_scene_node_tool_receipt_migration_adds_unique_node_execution_key(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE scene_node_runs (id INT AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        migration = next(item for item in migrations.MIGRATIONS
                         if item[0] == "109_scene_node_tool_receipts")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["109_scene_node_tool_receipts"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        self.assertIn("scene_node_run_id", _columns(conn, "scene_node_tool_receipts"))
        self.assertIn("result_json", _columns(conn, "scene_node_tool_receipts"))
        self.assertIn("ux_scene_node_tool_receipts_node_key",
                      _indexes(conn, "scene_node_tool_receipts"))

        from pymysql.err import IntegrityError
        conn.execute("INSERT INTO scene_node_runs () VALUES ()")
        conn.execute("INSERT INTO scene_node_tool_receipts "
                     "(scene_node_run_id, execution_key, tool_name, arguments_sha256, "
                     "status, error, created_at, updated_at) "
                     "VALUES (1, 'same-key', 'create_project', 'args-hash', 'started', '', NOW(), NOW())")
        conn.commit()
        with self.assertRaises(IntegrityError):
            conn.execute("INSERT INTO scene_node_tool_receipts "
                         "(scene_node_run_id, execution_key, tool_name, arguments_sha256, "
                         "status, error, created_at, updated_at) "
                         "VALUES (1, 'same-key', 'create_project', 'args-hash', 'started', '', NOW(), NOW())")

    def test_task_page_sort_indexes_migration_is_idempotent_and_keeps_project_lookup_index(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_items (id INT AUTO_INCREMENT PRIMARY KEY, "
                     "project_id INT NULL, updated_at DATETIME NULL) ENGINE=InnoDB")
        conn.execute("CREATE INDEX ix_work_items_project_id ON work_items (project_id)")
        conn.commit()

        migration = next((item for item in migrations.MIGRATIONS
                          if item[0] == "110_task_page_sort_indexes"), None)
        self.assertIsNotNone(migration, "task page sort indexes need a new migration")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]),
                         ["110_task_page_sort_indexes"])
        indexes = _index_columns(conn, "work_items")
        self.assertEqual(indexes.get("ix_work_items_updated_at_id"), ("updated_at", "id"))
        self.assertEqual(indexes.get("ix_work_items_project_updated_at_id"),
                         ("project_id", "updated_at", "id"))
        self.assertEqual(indexes.get("ix_work_items_project_id"), ("project_id",))

        self.assertEqual(migrations.apply_migrations(conn, "mysql", [migration]), [])
        migration[2](conn, "mysql")
        migration[2](conn, "mysql")
        self.assertEqual(_index_columns(conn, "work_items"), indexes)
        migrations.DOWN["110_task_page_sort_indexes"](conn, "mysql")
        rolled_back_indexes = _index_columns(conn, "work_items")
        self.assertIn("ix_work_items_project_id", rolled_back_indexes)
        self.assertNotIn("ix_work_items_updated_at_id", rolled_back_indexes)
        self.assertNotIn("ix_work_items_project_updated_at_id", rolled_back_indexes)
        migration[2](conn, "mysql")
        self.assertEqual(_index_columns(conn, "work_items"), indexes)

    def test_work_item_metadata_declares_task_page_sort_indexes(self):
        Base.metadata.create_all(bind=self.engine)
        indexes = _index_columns(self._fresh_db(), "work_items")
        self.assertEqual(indexes.get("ix_work_items_updated_at_id"), ("updated_at", "id"))
        self.assertEqual(indexes.get("ix_work_items_project_updated_at_id"),
                         ("project_id", "updated_at", "id"))
        self.assertEqual(indexes.get("ix_work_items_project_id"), ("project_id",))

    def test_agent_rsi_memory_mount_migration_is_idempotent_and_cascades(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE agents (id INT AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("CREATE TABLE memories (id INT AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        conn.commit()

        migrations.m111_agent_rsi_memory_mounts(conn, "mysql")
        migrations.m111_agent_rsi_memory_mounts(conn, "mysql")

        self.assertEqual(_columns(conn, "agent_rsi_memory_mounts"), {
            "id", "agent_id", "memory_id", "mounted_by", "created_at",
        })
        created_at_nullable = conn.execute(
            "SELECT IS_NULLABLE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='agent_rsi_memory_mounts' "
            "AND COLUMN_NAME='created_at'"
        ).fetchone()[0]
        self.assertEqual(created_at_nullable, "NO")
        indexes = _index_columns(conn, "agent_rsi_memory_mounts")
        self.assertEqual(indexes["ux_agent_rsi_memory_mounts_agent_memory"], ("agent_id", "memory_id"))
        self.assertEqual(indexes["ix_agent_rsi_memory_mounts_agent_id"], ("agent_id",))
        self.assertEqual(indexes["ix_agent_rsi_memory_mounts_memory_id"], ("memory_id",))

        conn.execute("INSERT INTO agents () VALUES ()")
        conn.execute("INSERT INTO memories () VALUES ()")
        conn.execute("INSERT INTO agent_rsi_memory_mounts (agent_id, memory_id, mounted_by, created_at) "
                     "VALUES (1, 1, 'alice', '2026-11-18 00:00:00')")
        from pymysql.err import IntegrityError
        with self.assertRaises(IntegrityError):
            conn.execute("INSERT INTO agent_rsi_memory_mounts (agent_id, memory_id, mounted_by, created_at) "
                         "VALUES (1, 1, 'alice', '2026-11-18 00:00:00')")
        conn.execute("DELETE FROM memories WHERE id=1")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM agent_rsi_memory_mounts").fetchone()[0], 0)

        migrations.DOWN["111_agent_rsi_memory_mounts"](conn, "mysql")
        tables = {row[0] for row in conn.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
        ).fetchall()}
        self.assertNotIn("agent_rsi_memory_mounts", tables)

    def test_rsi_memory_run_snapshot_migration_is_idempotent_and_message_scoped(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE messages (id INT AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        conn.commit()

        migrations.m112_rsi_memory_run_snapshots(conn, "mysql")
        migrations.m112_rsi_memory_run_snapshots(conn, "mysql")

        self.assertEqual(_columns(conn, "rsi_memory_run_snapshots"), {
            "id", "agent_message_id", "agent_id", "caller_id",
            "memory_context_sha256", "rsi_sources_json", "captured_at",
        })
        indexes = _index_columns(conn, "rsi_memory_run_snapshots")
        self.assertEqual(indexes["ix_rsi_memory_run_snapshots_agent_message_id"],
                         ("agent_message_id",))
        self.assertEqual(indexes["ix_rsi_memory_run_snapshots_agent_id"], ("agent_id",))
        self.assertEqual(indexes["ix_rsi_memory_run_snapshots_caller_id"], ("caller_id",))
        foreign_keys = conn.execute(
            "SELECT REFERENCED_TABLE_NAME, DELETE_RULE FROM information_schema.REFERENTIAL_CONSTRAINTS "
            "WHERE CONSTRAINT_SCHEMA=DATABASE() AND TABLE_NAME='rsi_memory_run_snapshots'"
        ).fetchall()
        self.assertEqual(list(foreign_keys), [("messages", "CASCADE")])

        conn.execute("INSERT INTO messages () VALUES ()")
        conn.execute(
            "INSERT INTO rsi_memory_run_snapshots "
            "(agent_message_id, agent_id, caller_id, memory_context_sha256, "
            "rsi_sources_json, captured_at) VALUES (1, 7, 'alice', REPEAT('a', 64), '[]', "
            "'2026-11-18 00:00:00')"
        )
        conn.execute(
            "INSERT INTO rsi_memory_run_snapshots "
            "(agent_message_id, agent_id, caller_id, memory_context_sha256, "
            "rsi_sources_json, captured_at) VALUES (1, 7, 'alice', REPEAT('b', 64), '[]', "
            "'2026-11-18 00:00:00')"
        )
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM rsi_memory_run_snapshots WHERE agent_message_id=1"
        ).fetchone()[0], 2)
        conn.execute("DELETE FROM messages WHERE id=1")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM rsi_memory_run_snapshots").fetchone()[0], 0)

        migrations.DOWN["112_rsi_memory_run_snapshots"](conn, "mysql")
        tables = {row[0] for row in conn.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
        ).fetchall()}
        self.assertNotIn("rsi_memory_run_snapshots", tables)

    def test_memory_source_fingerprint_migration_backfills_and_preserves_rsi_ledger(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE messages (id INT AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        migrations.m112_rsi_memory_run_snapshots(conn, "mysql")
        conn.execute("INSERT INTO messages () VALUES ()")
        conn.execute(
            "INSERT INTO rsi_memory_run_snapshots "
            "(agent_message_id, agent_id, caller_id, memory_context_sha256, "
            "rsi_sources_json, captured_at) VALUES (1, 7, 'alice', REPEAT('a', 64), "
            "'[{\"memory_id\":3}]', '2026-11-18 00:00:00')"
        )
        conn.commit()

        migrations.m113_memory_source_run_fingerprints(conn, "mysql")
        migrations.m113_memory_source_run_fingerprints(conn, "mysql")

        self.assertIn("memory_sources_json", _columns(conn, "rsi_memory_run_snapshots"))
        old_row = conn.execute(
            "SELECT rsi_sources_json, memory_sources_json FROM rsi_memory_run_snapshots WHERE id=1"
        ).fetchone()
        self.assertEqual(json.loads(old_row[0]), [{"memory_id": 3}])
        self.assertEqual(json.loads(old_row[1]), [])
        conn.execute(
            "UPDATE rsi_memory_run_snapshots SET memory_sources_json='[{\"source_type\":\"agent_memory\"}]' "
            "WHERE id=1"
        )
        conn.commit()

        migrations.DOWN["113_memory_source_run_fingerprints"](conn, "mysql")
        self.assertNotIn("memory_sources_json", _columns(conn, "rsi_memory_run_snapshots"))
        self.assertIn("rsi_sources_json", _columns(conn, "rsi_memory_run_snapshots"))
        self.assertEqual(json.loads(conn.execute(
            "SELECT rsi_sources_json FROM rsi_memory_run_snapshots WHERE id=1"
        ).fetchone()[0]), [{"memory_id": 3}])

    def test_remote_executor_prompt_source_migration_backfills_without_prompt_text_column(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE work_item_runs (id INT AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO work_item_runs () VALUES ()")
        conn.commit()

        migrations.m114_remote_executor_prompt_sources(conn, "mysql")
        migrations.m114_remote_executor_prompt_sources(conn, "mysql")

        self.assertTrue({"prompt_sources_json", "cancel_reason"}.issubset(
            _columns(conn, "work_item_runs")))
        self.assertNotIn("prompt_snapshot", _columns(conn, "work_item_runs"))
        self.assertEqual(conn.execute(
            "SELECT prompt_sources_json FROM work_item_runs WHERE id=1"
        ).fetchone()[0], "[]")

        migrations.DOWN["114_remote_executor_prompt_sources"](conn, "mysql")
        self.assertFalse({"prompt_sources_json", "cancel_reason"}.intersection(
            _columns(conn, "work_item_runs")))

    def test_channel_callback_receipt_migration_is_idempotent_and_unique(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE channel_configs (id INT AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO channel_configs () VALUES ()")
        migrations.m115_channel_callback_receipts(conn, "mysql")
        migrations.m115_channel_callback_receipts(conn, "mysql")

        columns = _columns(conn, "channel_callback_receipts")
        self.assertTrue({"id", "channel_config_id", "event_fingerprint", "status",
                         "created_at", "updated_at"}.issubset(columns))
        self.assertEqual(_index_columns(conn, "channel_callback_receipts").get(
            "ux_channel_callback_receipt_config_event"), ("channel_config_id", "event_fingerprint"))
        conn.execute("INSERT INTO channel_callback_receipts "
                     "(channel_config_id, event_fingerprint, status) VALUES (1, %s, 'processing')",
                     ("a" * 64,))
        conn.commit()
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO channel_callback_receipts "
                         "(channel_config_id, event_fingerprint, status) VALUES (1, %s, 'processing')",
                         ("a" * 64,))
        conn.rollback()
        migrations.DOWN["115_channel_callback_receipts"](conn, "mysql")
        self.assertFalse(migrations._table_exists(conn, "mysql", "channel_callback_receipts"))

    def test_channel_callback_claim_migration_adds_fencing_and_unique_run_anchor(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE channel_callback_receipts ("
                     "id INT AUTO_INCREMENT PRIMARY KEY, channel_config_id INT NOT NULL, "
                     "event_fingerprint CHAR(64) NOT NULL, status VARCHAR(24) NOT NULL, "
                     "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
                     "UNIQUE KEY ux_channel_callback_receipt_config_event "
                     "(channel_config_id, event_fingerprint)) ENGINE=InnoDB")
        conn.execute("CREATE TABLE chat_runs (id INT AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO channel_callback_receipts "
                     "(channel_config_id, event_fingerprint, status, created_at, updated_at) "
                     "VALUES (1, %s, 'processing', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                     ("a" * 64,))
        migrations.m118_channel_callback_claims(conn, "mysql")
        migrations.m118_channel_callback_claims(conn, "mysql")

        receipt_columns = _columns(conn, "channel_callback_receipts")
        run_columns = _columns(conn, "chat_runs")
        self.assertTrue({"owner_token", "lease_expires_at"}.issubset(receipt_columns))
        self.assertIn("channel_callback_receipt_id", run_columns)
        self.assertEqual(_index_columns(conn, "chat_runs").get(
            "ux_chat_run_channel_callback_receipt"), ("channel_callback_receipt_id",))
        legacy = conn.execute("SELECT owner_token, lease_expires_at "
                              "FROM channel_callback_receipts WHERE id=1").fetchone()
        self.assertEqual(legacy, (None, None), "legacy processing receipts must remain fail-closed")
        conn.execute("INSERT INTO chat_runs (channel_callback_receipt_id) VALUES (1)")
        conn.commit()
        with self.assertRaises(Exception):
            conn.execute("INSERT INTO chat_runs (channel_callback_receipt_id) VALUES (1)")
        conn.rollback()
        conn.execute("DELETE FROM channel_callback_receipts WHERE id=1")
        conn.commit()
        linked = conn.execute("SELECT channel_callback_receipt_id FROM chat_runs LIMIT 1").fetchone()
        self.assertEqual(linked, (None,), "deleting a channel config must not erase chat history")
        migrations.DOWN["118_channel_callback_claims"](conn, "mysql")
        self.assertNotIn("channel_callback_receipt_id", _columns(conn, "chat_runs"))
        self.assertNotIn("owner_token", _columns(conn, "channel_callback_receipts"))

    def test_channel_conversation_identity_migration_refuses_legacy_duplicates(self):
        conn = self._fresh_db()
        conn.execute(
            "CREATE TABLE conversations (id INT PRIMARY KEY, agent_id INT NOT NULL, "
            "owner_id VARCHAR(64) NOT NULL, channel_type VARCHAR(32) NOT NULL, "
            "channel_conversation_id VARCHAR(256) NULL) ENGINE=InnoDB"
        )
        conn.execute(
            "INSERT INTO conversations (id, agent_id, owner_id, channel_type, channel_conversation_id) "
            "VALUES (1, 10, 'alice', 'slack', 'external:duplicate'), "
            "(2, 10, 'alice', 'slack', 'external:duplicate')"
        )
        conn.commit()
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "116_channel_conversation_identity"]
        self.assertEqual(len(migration), 1, "channel conversation identity migration is missing")

        with self.assertRaisesRegex(RuntimeError, "duplicate conversations.*1.*2"):
            migrations.apply_migrations(conn, "mysql", migration)

        self.assertEqual(list(conn.execute(
            "SELECT id FROM conversations ORDER BY id").fetchall()), [(1,), (2,)])
        self.assertNotIn("ux_conversations_channel_identity", _indexes(conn, "conversations"))
        self.assertNotIn("116_channel_conversation_identity",
                         migrations.applied_versions(conn, "mysql"))

    def test_channel_conversation_identity_migration_adds_idempotent_unique_key(self):
        conn = self._fresh_db()
        conn.execute(
            "CREATE TABLE conversations (id INT AUTO_INCREMENT PRIMARY KEY, agent_id INT NOT NULL, "
            "owner_id VARCHAR(64) NOT NULL, channel_type VARCHAR(32) NOT NULL, "
            "channel_conversation_id VARCHAR(256) NULL) ENGINE=InnoDB"
        )
        conn.commit()
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "116_channel_conversation_identity"]
        self.assertEqual(len(migration), 1, "channel conversation identity migration is missing")

        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["116_channel_conversation_identity"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertEqual(_index_columns(conn, "conversations").get(
            "ux_conversations_channel_identity"),
            ("agent_id", "owner_id", "channel_type", "channel_conversation_id"))
        conn.execute(
            "INSERT INTO conversations (agent_id, owner_id, channel_type, channel_conversation_id) "
            "VALUES (10, 'alice', 'slack', 'external:one'), "
            "(10, 'alice', 'slack', NULL), (10, 'alice', 'slack', NULL)"
        )
        conn.commit()
        with self.assertRaises(MySQLIntegrityError):
            conn.execute(
                "INSERT INTO conversations (agent_id, owner_id, channel_type, channel_conversation_id) "
                "VALUES (10, 'alice', 'slack', 'external:one')"
            )
        conn.rollback()

    def test_automation_delivery_replay_migration_adds_columns_and_rolls_back(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE automation_deliveries (id INT PRIMARY KEY, automation_id INT NOT NULL) ENGINE=InnoDB")
        conn.execute("CREATE TABLE automation_runs (id INT PRIMARY KEY, input_encrypted TEXT NULL) ENGINE=InnoDB")
        conn.commit()
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "117_automation_delivery_replay"]
        self.assertEqual(len(migration), 1, "automation delivery replay migration is missing")
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["117_automation_delivery_replay"])
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        self.assertTrue({"run_id", "replay_input_encrypted"}.issubset(
            _columns(conn, "automation_deliveries")))
        self.assertIn("ix_automation_deliveries_run_id", _indexes(conn, "automation_deliveries"))
        run_input_type = conn.execute(
            "SELECT data_type FROM information_schema.columns WHERE table_schema=DATABASE() "
            "AND table_name='automation_runs' AND column_name='input_encrypted'").fetchone()[0]
        replay_input_type = conn.execute(
            "SELECT data_type FROM information_schema.columns WHERE table_schema=DATABASE() "
            "AND table_name='automation_deliveries' AND column_name='replay_input_encrypted'").fetchone()[0]
        self.assertEqual(run_input_type, "mediumtext")
        self.assertEqual(replay_input_type, "mediumtext")
        migrations.DOWN["117_automation_delivery_replay"](conn, "mysql")
        self.assertFalse({"run_id", "replay_input_encrypted"}.intersection(
            _columns(conn, "automation_deliveries")))
        self.assertNotIn("ix_automation_deliveries_run_id", _indexes(conn, "automation_deliveries"))
        run_input_type_after_rollback = conn.execute(
            "SELECT data_type FROM information_schema.columns WHERE table_schema=DATABASE() "
            "AND table_name='automation_runs' AND column_name='input_encrypted'").fetchone()[0]
        self.assertEqual(run_input_type_after_rollback, "mediumtext",
                         "rollback keeps the non-destructive widening to preserve large encrypted inputs")

    def test_chat_decision_opt_in_migration_defaults_existing_rows_off(self):
        conn = self._fresh_db()
        conn.execute("CREATE TABLE conversations (id INT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("CREATE TABLE chat_runs (id INT PRIMARY KEY) ENGINE=InnoDB")
        conn.execute("INSERT INTO conversations (id) VALUES (1)")
        conn.execute("INSERT INTO chat_runs (id) VALUES (1)")
        conn.commit()
        migration = [item for item in migrations.MIGRATIONS
                     if item[0] == "166_chat_decision_model_opt_in"]
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration),
                         ["166_chat_decision_model_opt_in"])
        self.assertEqual(conn.execute(
            "SELECT decision_model_enabled FROM conversations WHERE id=1").fetchone()[0], 0)
        self.assertEqual(conn.execute(
            "SELECT decision_model_enabled FROM chat_runs WHERE id=1").fetchone()[0], 0)
        self.assertEqual(migrations.apply_migrations(conn, "mysql", migration), [])
        migrations.DOWN["166_chat_decision_model_opt_in"](conn, "mysql")
        self.assertFalse({"decision_model_enabled"}.intersection(_columns(conn, "conversations")))
        self.assertFalse({"decision_model_enabled"}.intersection(_columns(conn, "chat_runs")))
