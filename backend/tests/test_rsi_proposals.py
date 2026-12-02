"""v24-doc-refresh D4：提案表名统一 + 补齐设计 §3.3 的五个字段。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker

import migrations
from models import Base
from models.rsi import Proposal
from services import rsi_service as rsi
from tests._mysql_harness import disposable_mysql_database
from tests.test_migrations import MySQLConnection, _columns


class _Base(unittest.TestCase):
    def setUp(self):
        self._database = disposable_mysql_database()
        self.engine = self._database.__enter__()
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self.db = self.Session()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        self._database.__exit__(None, None, None)


class TestMigration027(_Base):
    def test_027_renames_table_and_adds_five_columns(self):
        conn = MySQLConnection(self.engine.raw_connection())
        applied = migrations.apply_migrations(conn, "mysql")
        self.assertIn("027_improvement_proposals_rename", applied)
        tables = set(inspect(self.engine).get_table_names())
        self.assertIn("improvement_proposals", tables)
        self.assertNotIn("orchestration_proposals", tables)
        cols = _columns(conn, "improvement_proposals")
        for c in ("proposal_diff", "probe_pack", "seed", "blind_rank", "fell_back"):
            self.assertIn(c, cols)
        conn.close()

    def test_027_is_idempotent(self):
        conn = MySQLConnection(self.engine.raw_connection())
        migrations.apply_migrations(conn, "mysql")
        self.assertEqual(migrations.apply_migrations(conn, "mysql"), [])
        conn.close()

    def test_027_keeps_rows_of_old_table(self):
        """老库场景：旧表有数据 → 重命名后数据还在。"""
        conn = MySQLConnection(self.engine.raw_connection())
        migrations.apply_migrations(conn, "mysql")
        # 造一条旧表数据（模拟老库），删掉迁移记录让 027 重跑
        conn.execute("SET FOREIGN_KEY_CHECKS=0")
        conn.execute("DROP TABLE improvement_proposals")
        conn.execute("SET FOREIGN_KEY_CHECKS=1")
        conn.execute(
            "CREATE TABLE orchestration_proposals (id INT AUTO_INCREMENT PRIMARY KEY, "
            "title VARCHAR(255), dimension VARCHAR(16), status VARCHAR(24))"
        )
        conn.execute("INSERT INTO orchestration_proposals (title, dimension, status) "
                     "VALUES ('旧提案', 'domain', 'generated')")
        conn.commit()
        conn.execute("DELETE FROM schema_migrations WHERE version LIKE %s", ("027%",))
        conn.commit()
        migrations.apply_migrations(conn, "mysql")
        rows = list(conn.execute("SELECT title FROM improvement_proposals"))
        self.assertEqual([r[0] for r in rows], ["旧提案"])
        conn.close()

    def test_orm_tablename_matches_design(self):
        self.assertEqual(Proposal.__tablename__, "improvement_proposals")
        names = set(inspect(self.engine).get_table_names())
        self.assertIn("improvement_proposals", names)


class TestProposalFields(_Base):
    def setUp(self):
        super().setUp()
        rsi.create_surface(self.db, "orchestration", ["prompts/", "config/"])

    def _proposal(self):
        return rsi.create_proposal(self.db, title="t", dimension="domain",
                                   surface_name="orchestration",
                                   target="prompts/system.md")

    def test_five_fields_are_queryable_columns(self):
        p = self._proposal()
        p.proposal_diff = "- old\n+ new"
        p.probe_pack = '{"cases": 3}'
        p.seed = 42
        p.blind_rank = 1
        p.fell_back = 1
        self.db.commit()
        row = self.db.query(Proposal).filter(Proposal.id == p.id).first()
        self.assertEqual(row.proposal_diff, "- old\n+ new")
        self.assertEqual(row.seed, 42)
        self.assertEqual(row.blind_rank, 1)
        self.assertEqual(row.fell_back, 1)

    def test_to_dict_exposes_five_fields(self):
        p = self._proposal()
        d = p.to_dict()
        for k in ("proposal_diff", "probe_pack", "seed", "blind_rank", "fell_back"):
            self.assertIn(k, d)
        self.assertIs(d["fell_back"], False)

    def test_dimension_vocabulary_is_readable_equivalent_to_design(self):
        """设计写 {INV, DOM}，代码用 {invariant, domain}——语义等价，字面不迁。"""
        p = self._proposal()
        self.assertEqual(p.dimension, "domain")
        from models.rsi import PROPOSAL_DIMENSIONS
        self.assertEqual(set(PROPOSAL_DIMENSIONS), {"invariant", "domain"})


if __name__ == "__main__":
    unittest.main()
