"""MySQL migration discipline: forward-only, idempotent, and ledgered."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import migrations
from models import Base
from models.task_source_context import WorkItemSourceContext
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection


RETIRED_LEGACY_TABLES = {"scheduling_queue"}
FORBIDDEN = ("DROP COLUMN", "TRUNCATE", "DELETE FROM")


class TestMigrationDiscipline(unittest.TestCase):
    def setUp(self):
        self._database = disposable_mysql_database()
        self.engine = self._database.__enter__()
        self.conn = MySQLConnection(self.engine.raw_connection())

    def tearDown(self):
        self.conn.close()
        self.engine.dispose()
        self._database.__exit__(None, None, None)

    def test_no_forbidden_destructive_sql(self):
        with open(migrations.__file__, encoding="utf-8") as source:
            src = source.read()
        marker = "── 回滚（D9"
        self.assertIn(marker, src, "回滚区标记必须存在（纪律边界）")
        up_src = src.split(marker)[0].upper()
        offenders = [kw for kw in FORBIDDEN if kw in up_src]
        self.assertEqual(offenders, [], f"up 迁移里出现禁止的破坏性 SQL: {offenders}")

    def test_down_registered_only_for_allowed_versions(self):
        for version in migrations.DOWN:
            self.assertGreaterEqual(int(version[:3]), 26, f"{version} 属历史迁移，不应有 down")

    def test_plain_drop_table_is_rebuild_or_retired_legacy(self):
        with open(migrations.__file__, encoding="utf-8") as source:
            upper = source.read().upper()
        plain = re.findall(r"DROP TABLE (?!IF EXISTS )([A-Za-z_][A-Za-z0-9_]*)", upper)
        self.assertTrue(plain, "预期迁移里存在表重建（若已全部改写，请同步本用例）")
        for table in plain:
            rebuilt = f"RENAME TO {table}" in upper
            retired = table.lower() in RETIRED_LEGACY_TABLES
            self.assertTrue(rebuilt or retired,
                            f"DROP TABLE {table} 既不是表重建，也不在历史表白名单里")

    def test_each_migration_is_idempotent_on_its_own(self):
        Base.metadata.create_all(bind=self.engine)
        migrations.apply_migrations(self.conn, "mysql")
        for _version, _description, function in migrations.MIGRATIONS:
            function(self.conn, "mysql")
            function(self.conn, "mysql")
        self.assertEqual(migrations.applied_versions(self.conn, "mysql"),
                         [item[0] for item in migrations.MIGRATIONS])

    def test_onboarding_upgrade_skips_existing_users_but_not_new_accounts(self):
        self.conn.execute("CREATE TABLE app_users (id VARCHAR(64) PRIMARY KEY)")
        self.conn.execute("INSERT INTO app_users (id) VALUES ('existing')")
        migrations.m189_user_onboarding(self.conn, "mysql")
        self.assertIsNotNone(self.conn.execute(
            "SELECT onboarded_at FROM app_users WHERE id='existing'").fetchone()[0])
        self.conn.execute("INSERT INTO app_users (id) VALUES ('new')")
        migrations.m189_user_onboarding(self.conn, "mysql")
        self.assertIsNone(self.conn.execute(
            "SELECT onboarded_at FROM app_users WHERE id='new'").fetchone()[0])

    def test_workspace_system_agent_identity_is_unique_and_reentrant(self):
        self.conn.execute("CREATE TABLE agents (id INT PRIMARY KEY, workspace_id INT NULL)")
        migrations.m190_workspace_system_agent_identity(self.conn, "mysql")
        migrations.m190_workspace_system_agent_identity(self.conn, "mysql")
        self.conn.execute("INSERT INTO agents (id, workspace_id, system_key) VALUES (1, 7, 'mika')")
        with self.assertRaises(Exception):
            self.conn.execute("INSERT INTO agents (id, workspace_id, system_key) VALUES (2, 7, 'mika')")
        self.conn.execute("INSERT INTO agents (id, workspace_id, system_key) VALUES (3, 8, 'mika')")
        self.conn.execute("INSERT INTO agents (id, workspace_id, system_key) VALUES (4, 7, NULL)")

    def test_chat_agent_pin_workspace_backfill_is_ordered_capped_reentrant_and_preserves_legacy(self):
        self.conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY) ENGINE=InnoDB")
        self.conn.execute(
            "CREATE TABLE workspace_members (workspace_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, "
            "PRIMARY KEY (workspace_id, user_id)) ENGINE=InnoDB")
        self.conn.execute(
            "CREATE TABLE agents (id INT PRIMARY KEY, workspace_id INT NULL, system_key VARCHAR(32) NULL) ENGINE=InnoDB")
        self.conn.execute(
            "CREATE TABLE chat_agent_pins (id INT AUTO_INCREMENT PRIMARY KEY, owner_id VARCHAR(64) NOT NULL, "
            "agent_id INT NOT NULL, created_at DATETIME NOT NULL, UNIQUE KEY ux_old_pin (owner_id, agent_id)) ENGINE=InnoDB")
        for workspace_id in (1, 2, 3):
            self.conn.execute("INSERT INTO workspaces (id) VALUES (%s)", (workspace_id,))
        for workspace_id, user_id in ((1, "alice"), (2, "alice"), (3, "bob")):
            self.conn.execute(
                "INSERT INTO workspace_members (workspace_id, user_id) VALUES (%s, %s)",
                (workspace_id, user_id))
        for agent_id in range(1, 7):
            self.conn.execute("INSERT INTO agents (id) VALUES (%s)", (agent_id,))
        self.conn.execute("INSERT INTO agents (id, workspace_id, system_key) VALUES (7, 3, 'mika')")
        for agent_id in range(1, 7):
            self.conn.execute(
                "INSERT INTO chat_agent_pins (owner_id, agent_id, created_at) VALUES ('alice', %s, %s)",
                (agent_id, f"2026-01-0{agent_id} 00:00:00"))
        self.conn.execute(
            "INSERT INTO chat_agent_pins (owner_id, agent_id, created_at) VALUES ('bob', 7, '2026-01-07 00:00:00')")

        migrations.m195_chat_agent_workspace_pinning(self.conn, "mysql")
        migrations.m195_chat_agent_workspace_pinning(self.conn, "mysql")

        for workspace_id in (1, 2):
            rows = self.conn.execute(
                "SELECT agent_id, position FROM chat_agent_workspace_pins "
                "WHERE owner_id='alice' AND workspace_id=%s ORDER BY position", (workspace_id,)
            ).fetchall()
            self.assertEqual(rows, ((2, 1), (3, 2), (4, 3), (5, 4), (6, 5)))
        mika_rows = self.conn.execute(
            "SELECT workspace_id, agent_id, position FROM chat_agent_workspace_pins WHERE owner_id='bob'"
        ).fetchall()
        self.assertEqual(mika_rows, ((3, 7, 1),))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM chat_agent_pins").fetchone()[0], 7)

        migrations.DOWN["195_chat_agent_workspace_pins"](self.conn, "mysql")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM chat_agent_pins").fetchone()[0], 7)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='chat_agent_workspace_pins'"
        ).fetchone()[0], 0)

    def test_plugin_installation_lifecycle_migration_is_repeatable_and_preserves_legacy_installs(self):
        self.conn.execute(
            "CREATE TABLE plugin_installations (id VARCHAR(36) PRIMARY KEY) "
            "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
        )
        self.conn.execute("INSERT INTO plugin_installations (id) VALUES ('legacy-install')")

        migration = getattr(migrations, "m196_plugin_installation_lifecycle", None)
        self.assertTrue(callable(migration), "migration 196 must be registered and executable")
        migration(self.conn, "mysql")
        migration(self.conn, "mysql")

        columns = {row[0] for row in self.conn.execute(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='plugin_installations'"
        ).fetchall()}
        self.assertIn("granted_scopes", columns)
        self.assertEqual("[]", self.conn.execute(
            "SELECT CAST(granted_scopes AS CHAR) FROM plugin_installations WHERE id='legacy-install'"
        ).fetchone()[0])
        self.assertEqual(1, self.conn.execute(
            "SELECT COUNT(*) FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='plugin_installation_secrets'"
        ).fetchone()[0])
        self.assertEqual("[]", self.conn.execute(
            "SELECT CAST(granted_scopes AS CHAR) FROM plugin_installations WHERE id='legacy-install'"
        ).fetchone()[0])
        self.conn.execute(
            "UPDATE plugin_installations SET granted_scopes=JSON_ARRAY('tasks:read') "
            "WHERE id='legacy-install'"
        )
        with self.assertRaises(migrations.RollbackNotSupported):
            migrations.DOWN["196_plugin_installation_lifecycle"](self.conn, "mysql")
        self.assertEqual(1, self.conn.execute(
            "SELECT COUNT(*) FROM plugin_installations WHERE id='legacy-install'"
        ).fetchone()[0])
        self.conn.execute("UPDATE plugin_installations SET granted_scopes=JSON_ARRAY()")
        migrations.DOWN["196_plugin_installation_lifecycle"](self.conn, "mysql")
        self.assertNotIn("granted_scopes", {
            row[0] for row in self.conn.execute(
                "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='plugin_installations'"
            ).fetchall()
        })

    def test_failure_midway_keeps_prior_versions_and_skips_failed(self):
        calls = []
        def ok(_conn, _dialect): calls.append("ok")
        def boom(_conn, _dialect):
            calls.append("boom")
            raise RuntimeError("simulated migration failure")
        batch = [("901_ok", "prior succeeds", ok), ("902_boom", "then fails", boom)]
        with self.assertRaises(RuntimeError):
            migrations.apply_migrations(self.conn, "mysql", migrations=batch)
        applied = migrations.applied_versions(self.conn, "mysql")
        self.assertIn("901_ok", applied)
        self.assertNotIn("902_boom", applied)
        self.assertEqual(migrations.apply_migrations(
            self.conn, "mysql", migrations=[("902_boom", "fixed", ok)]), ["902_boom"])

    def test_ledger_records_description(self):
        Base.metadata.create_all(bind=self.engine)
        migrations.apply_migrations(self.conn, "mysql")
        row = self.conn.execute(
            "SELECT version, description FROM schema_migrations WHERE version = %s",
            (migrations.MIGRATIONS[0][0],)).fetchone()
        self.assertEqual(row, (migrations.MIGRATIONS[0][0], migrations.MIGRATIONS[0][1]))

    def test_migration_versions_are_unique_and_ordered(self):
        versions = [version for version, _description, _function in migrations.MIGRATIONS]
        self.assertEqual(len(versions), len(set(versions)), "迁移号必须唯一")
        self.assertEqual(versions, sorted(versions), "迁移号必须递增排列（按文件名跑）")
        for version in versions:
            self.assertRegex(version, r"^\d{3}_", "迁移号形如 017_xxx（三位数字前缀）")

    def test_decision_probe_latency_migration_preserves_old_probe_as_probe_latency(self):
        self.conn.execute(
            "CREATE TABLE decision_models (id INT AUTO_INCREMENT PRIMARY KEY, latency_p95_ms INT NULL)"
        )
        self.conn.execute("INSERT INTO decision_models (latency_p95_ms) VALUES (456)")

        migrations.m167_decision_probe_latency(self.conn, "mysql")
        migrations.m167_decision_probe_latency(self.conn, "mysql")

        migrated = self.conn.execute(
            "SELECT probe_latency_ms, latency_p95_ms FROM decision_models"
        ).fetchone()
        self.assertEqual(migrated, (456, None))

    def test_instance_telemetry_indexes_are_added_to_existing_run_table(self):
        self.conn.execute(
            "CREATE TABLE work_item_runs (id INT PRIMARY KEY, status VARCHAR(16), "
            "started_at DATETIME NULL, finished_at DATETIME NULL)"
        )
        migrations.m176_instance_telemetry_run_indexes(self.conn, "mysql")
        migrations.m176_instance_telemetry_run_indexes(self.conn, "mysql")
        names = {row[0] for row in self.conn.execute(
            "SELECT INDEX_NAME FROM information_schema.statistics "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='work_item_runs'"
        ).fetchall()}
        self.assertIn("ix_work_item_runs_started_at", names)
        self.assertIn("ix_work_item_runs_status_finished_at", names)

    def test_startup_preflight_adds_composite_index_before_source_context_table_creation(self):
        self.conn.execute("CREATE TABLE workspaces (id INT PRIMARY KEY) ENGINE=InnoDB")
        self.conn.execute(
            "CREATE TABLE work_items (id INT PRIMARY KEY, workspace_id INT NOT NULL) ENGINE=InnoDB"
        )

        with self.assertRaises(Exception) as missing_index:
            WorkItemSourceContext.__table__.create(bind=self.engine)
        self.assertRegex(str(missing_index.exception),
                         r"Missing (?:index|unique key) for constraint")
        self.conn.rollback()

        self.assertTrue(migrations.ensure_work_item_source_context_parent_index(self.conn, "mysql"))
        self.assertFalse(migrations.ensure_work_item_source_context_parent_index(self.conn, "mysql"))

        index_columns = self.conn.execute(
            "SELECT COLUMN_NAME FROM information_schema.statistics "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='work_items' "
            "AND INDEX_NAME='ux_work_items_id_workspace_id' ORDER BY SEQ_IN_INDEX"
        ).fetchall()
        self.assertEqual(index_columns, (("id",), ("workspace_id",)))
        WorkItemSourceContext.__table__.create(bind=self.engine)

    def test_comment_source_request_key_migration_adds_idempotent_unique_key_and_digest(self):
        Base.metadata.create_all(bind=self.engine)
        migrations.m183_work_item_source_context_request_keys(self.conn, "mysql")
        migrations.m183_work_item_source_context_request_keys(self.conn, "mysql")

        columns = {row[0] for row in self.conn.execute(
            "SELECT COLUMN_NAME FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='work_item_source_contexts'"
        ).fetchall()}
        index = self.conn.execute(
            "SELECT NON_UNIQUE FROM information_schema.statistics "
            "WHERE table_schema=DATABASE() AND table_name='work_item_source_contexts' "
            "AND index_name='ux_work_item_source_context_request_key'"
        ).fetchone()
        self.assertIn("request_key", columns)
        self.assertIn("request_digest", columns)
        self.assertEqual(index[0], 0)

    def test_work_item_run_action_scope_migration_is_idempotent(self):
        self.conn.execute(
            "CREATE TABLE work_item_runs (id INT PRIMARY KEY, run_id VARCHAR(80) NOT NULL)"
        )
        migrations.m184_work_item_run_action_scope(self.conn, "mysql")
        migrations.m184_work_item_run_action_scope(self.conn, "mysql")

        columns = {row[0] for row in self.conn.execute(
            "SELECT COLUMN_NAME FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='work_item_runs'"
        ).fetchall()}
        self.assertIn("action_scope_id", columns)

    def test_runtime_update_requests_migration_is_idempotent_and_reversible(self):
        self.conn.execute("CREATE TABLE runtime_registry (id INT PRIMARY KEY)")

        migrations.m186_runtime_update_requests(self.conn, "mysql")
        migrations.m186_runtime_update_requests(self.conn, "mysql")

        columns = {row[0] for row in self.conn.execute(
            "SELECT COLUMN_NAME FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='runtime_update_requests'"
        ).fetchall()}
        self.assertTrue({"runtime_id", "initiator_id", "target_version", "status",
                         "output", "error", "created_at", "updated_at", "run_started_at"}
                        .issubset(columns))
        foreign_keys = self.conn.execute(
            "SELECT REFERENCED_TABLE_NAME FROM information_schema.key_column_usage "
            "WHERE table_schema=DATABASE() AND table_name='runtime_update_requests' "
            "AND constraint_name='fk_runtime_update_requests_runtime'"
        ).fetchall()
        self.assertEqual(foreign_keys, (("runtime_registry",),))

        migrations.DOWN["186_runtime_update_requests"](self.conn, "mysql")
        remaining = self.conn.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema=DATABASE() AND table_name='runtime_update_requests'"
        ).fetchone()[0]
        self.assertEqual(remaining, 0)

    def test_source_context_object_intent_migration_is_idempotent(self):
        migrations.m185_work_item_source_context_object_intents(self.conn, "mysql")
        migrations.m185_work_item_source_context_object_intents(self.conn, "mysql")

        columns = {row[0] for row in self.conn.execute(
            "SELECT COLUMN_NAME FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='work_item_source_context_object_intents'"
        ).fetchall()}
        indexes = {row[0] for row in self.conn.execute(
            "SELECT DISTINCT INDEX_NAME FROM information_schema.statistics "
            "WHERE table_schema=DATABASE() AND table_name='work_item_source_context_object_intents'"
        ).fetchall()}
        self.assertTrue({"workspace_id", "work_item_id", "attachment_id", "file_path", "status",
                         "not_before", "lease_token", "lease_expires_at", "attempts"}.issubset(columns))
        self.assertIn("ux_source_context_object_intent_attachment", indexes)
