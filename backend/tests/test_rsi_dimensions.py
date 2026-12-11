"""v24-doc-refresh D1/D2/D3：记忆表的两个正交维度 + 来源链真外键 + 可改面四个结构字段。

D1：设计 §3.3 要求「层级 + **内容域**（与层级正交）+ **生命周期**」三件事，代码只落了层级，
    且 `status` 列被晋升状态占用。裁定：两个维度都要有，**列名以不破坏既有 API/UI 契约为约束**
    —— `status` 保持晋升状态（`GET /api/rsi/memories?status=` 是已发布契约），
    新增 `domain`（内容域）与 `life_status`（生命周期）。
D2：补 `content` / `confidence` / `quarantine_until`（静置期）/ 来源链**真外键**两列。
D3：`surface_manifests` 补设计要求的四个结构字段。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from sqlalchemy.orm import sessionmaker

import migrations
from models.rsi import (
    MEMORY_DOMAINS,
    MEMORY_LIFE_STATUSES,
    Memory,
    SurfaceManifest,
)
from services import rsi_service as rsi
from tests._mysql_harness import reset_mysql_test_engine, disposable_mysql_database
from tests.test_migrations import MySQLConnection

EV = [{"ref": "TEST.md", "note": "复现"}]


class _Base(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.Session = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        self.db = self.Session()

    def tearDown(self):
        self.db.close()

    def _promote(self, **kw):
        payload = dict(layer="L1", cue="遇到 X", lesson="先看日志", evidence=EV,
                       confounded=False)
        payload.update(kw)
        return rsi.propose_memory(self.db, **payload)


class TestMigration026(unittest.TestCase):
    """迁移 026：用真实 MySQL 表验证补列与重复执行幂等。"""

    def test_026_adds_memory_and_manifest_columns_idempotently(self):
        with disposable_mysql_database() as engine:
            conn = MySQLConnection(engine.raw_connection())
            conn.execute("CREATE TABLE work_item_runs (id INT AUTO_INCREMENT PRIMARY KEY)")
            conn.execute("CREATE TABLE conversations (id INT AUTO_INCREMENT PRIMARY KEY)")
            conn.execute("CREATE TABLE memories (id INT AUTO_INCREMENT PRIMARY KEY, status VARCHAR(16))")
            conn.execute("CREATE TABLE surface_manifests (id INT AUTO_INCREMENT PRIMARY KEY)")
            migrations.m026_memory_dimensions_and_manifests(conn, "mysql")
            migrations.m026_memory_dimensions_and_manifests(conn, "mysql")
            for table, expected in {
                "memories": ("domain", "life_status", "content", "confidence",
                             "quarantine_until", "source_run_id", "source_conversation_id", "status"),
                "surface_manifests": ("path_pattern", "cap_bytes", "structure_rules", "exclusions"),
            }.items():
                actual = {r[0] for r in conn.execute(
                    "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s", (table,)).fetchall()}
                self.assertTrue(set(expected).issubset(actual), (table, set(expected) - actual))
            fk_count = conn.execute(
                "SELECT COUNT(*) FROM information_schema.table_constraints "
                "WHERE constraint_schema=DATABASE() AND table_name='memories' "
                "AND constraint_type='FOREIGN KEY'"
            ).fetchone()[0]
            self.assertEqual(fk_count, 2)
            conn.close()


class TestMemoryDimensions(_Base):
    """D1：内容域与生命周期两个正交维度。"""

    def test_domain_defaults_to_semantic_and_is_validated(self):
        out = self._promote()
        self.assertEqual(out["memory"]["domain"], "semantic")
        out = self._promote(domain="procedural")
        self.assertEqual(out["memory"]["domain"], "procedural")
        with self.assertRaises(rsi.RsiError):
            self._promote(domain="not-a-domain")

    def test_domain_is_orthogonal_to_layer(self):
        """同一层级可挂不同内容域（正交的含义）。"""
        self._promote(layer="L1", domain="semantic")
        self._promote(layer="L1", domain="preference")
        rows = self.db.query(Memory).all()
        self.assertEqual({r.layer for r in rows}, {"L1"})
        self.assertEqual({r.domain for r in rows}, {"semantic", "preference"})

    def test_life_status_defaults_active_and_accepts_three_values(self):
        out = self._promote()
        self.assertEqual(out["memory"]["life_status"], "active")
        self.assertEqual(set(MEMORY_LIFE_STATUSES), {"active", "revoked", "stale-flagged"})
        row = self.db.query(Memory).first()
        row.life_status = "stale-flagged"
        self.db.commit()
        # 生命周期与晋升状态**互不影响**（两个维度）
        self.assertEqual(row.status, "promoted")
        self.assertEqual(row.life_status, "stale-flagged")

    def test_domain_and_life_status_are_filterable(self):
        self._promote(domain="semantic")
        self._promote(domain="rule")
        only = rsi.list_memories(self.db, domain="rule")
        self.assertEqual(len(only), 1)
        self.assertEqual(only[0]["domain"], "rule")
        self.assertEqual(len(rsi.list_memories(self.db, life_status="active")), 2)
        self.assertEqual(len(rsi.list_memories(self.db, life_status="revoked")), 0)

    def test_domain_vocabulary_is_five_values(self):
        self.assertEqual(
            set(MEMORY_DOMAINS),
            {"semantic", "procedural", "preference", "instruction", "rule"},
        )


class TestMemoryFields(_Base):
    """D2：正文 / 置信度 / 静置期 / 来源链真外键。"""

    def test_content_defaults_to_cue(self):
        out = self._promote(cue="一句话经验")
        self.assertEqual(out["memory"]["content"], "一句话经验")

    def test_explicit_content_wins(self):
        out = self._promote(cue="cue", content="完整正文")
        self.assertEqual(out["memory"]["content"], "完整正文")

    def test_confidence_stored_and_range_checked(self):
        out = self._promote(confidence=0.8)
        self.assertAlmostEqual(out["memory"]["confidence"], 0.8)
        with self.assertRaises(rsi.RsiError):
            self._promote(confidence=1.5)
        with self.assertRaises(rsi.RsiError):
            self._promote(confidence=-0.1)

    def test_quarantine_sets_quarantine_until(self):
        self._promote(source_ref="document:7")
        n = rsi.quarantine_source(self.db, "document:7")
        self.assertEqual(n, 1)
        row = self.db.query(Memory).filter(Memory.source_ref == "document:7").first()
        self.assertEqual(row.status, "quarantined")
        self.assertIsNotNone(row.quarantine_until)  # 静置期落时间列，不再只是布尔态

    def test_source_chain_real_fk_columns_exist(self):
        """来源链真外键：两列 + 外键约束（表级）。"""
        out = self._promote(source_run_id=None, source_conversation_id=None)
        self.assertIsNone(out["memory"]["source_run_id"])
        self.assertIsNone(out["memory"]["source_conversation_id"])
        # 约束存在性：写入一个不存在的来源 id 必须被 DB 层拒绝
        from sqlalchemy.exc import IntegrityError
        with self.assertRaises(IntegrityError):
            self.db.add(Memory(source_conversation_id=999999))
            self.db.commit()
        self.db.rollback()

    def test_source_conversation_id_roundtrips(self):
        from models.agent import Agent
        from models.conversation import Conversation
        agent = Agent(owner_id="admin", name="a", runtime="hermes",
                      model_provider="cli", model_name="m", api_key_encrypted="")
        self.db.add(agent)
        self.db.commit()
        conv = Conversation(agent_id=agent.id, owner_id="admin", title="t")
        self.db.add(conv)
        self.db.commit()
        from models.workspace import WorkspaceMember
        self.db.add(WorkspaceMember(workspace_id=1, user_id="admin", role="member"))
        self.db.commit()
        out = self._promote(owner_id="admin", source_conversation_id=conv.id)
        self.assertEqual(out["memory"]["source_conversation_id"], conv.id)


class TestSurfaceStructure(_Base):
    """D3：可改面声明对象的四个结构字段。"""

    def test_create_surface_stores_four_structure_fields(self):
        row = rsi.create_surface(
            self.db, "orchestration", ["prompts/"], owner_id="admin",
            path_pattern="prompts/**/*.md", cap_bytes=65536,
            structure_rules=["frontmatter 必须有 name"],
            exclusions=["scripts/"],
        )
        d = row.to_dict()
        self.assertEqual(d["path_pattern"], "prompts/**/*.md")
        self.assertEqual(d["cap_bytes"], 65536)
        self.assertEqual(d["structure_rules"], ["frontmatter 必须有 name"])
        self.assertEqual(d["exclusions"], ["scripts/"])

    def test_update_surface_changes_structure_fields(self):
        row = rsi.create_surface(self.db, "s1", ["a/"])
        rsi.update_surface(self.db, row.id, None, "admin",
                           path_pattern="b/**", cap_bytes=10,
                           structure_rules=["r1"], exclusions=["e1"])
        got = self.db.query(SurfaceManifest).filter(SurfaceManifest.id == row.id).first()
        self.assertEqual(got.path_pattern, "b/**")
        self.assertEqual(got.cap_bytes, 10)
        self.assertEqual(got.structure_rules, '["r1"]')
        self.assertEqual(got.exclusions, '["e1"]')

    def test_structure_rules_must_be_list(self):
        row = rsi.create_surface(self.db, "s2", ["a/"])
        with self.assertRaises(rsi.RsiError):
            rsi.update_surface(self.db, row.id, None, "admin", structure_rules="nope")
        with self.assertRaises(rsi.RsiError):
            rsi.update_surface(self.db, row.id, None, "admin", exclusions={"a": 1})


if __name__ == "__main__":
    unittest.main()
