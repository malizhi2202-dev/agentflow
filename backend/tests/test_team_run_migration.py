"""现有 run 的领导者来源不可由可变任务反推。"""
import unittest
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection, _columns
import migrations

class TeamRunMigrationTests(unittest.TestCase):
    def test_migration_adds_fail_closed_snapshot_without_granting_old_runs_leader_role(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            try:
                conn.execute("CREATE TABLE work_item_runs (id INT PRIMARY KEY, run_id VARCHAR(80), status VARCHAR(16))")
                conn.execute("INSERT INTO work_item_runs VALUES (1, 'old-run', 'running')")
                migrations.m101_team_run_provenance(conn, "mysql")
                migrations.m101_team_run_provenance(conn, "mysql")
                self.assertTrue({"leader_team_id", "is_leader_run"}.issubset(_columns(conn, "work_item_runs")))
                self.assertEqual(conn.execute("SELECT is_leader_run, leader_team_id FROM work_item_runs WHERE id=1").fetchone(), (0, None))
                self.assertIn("101_team_run_provenance", [row[0] for row in migrations.MIGRATIONS])
            finally:
                conn.close()
