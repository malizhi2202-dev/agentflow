"""The fine-tuning snapshot schema is upgraded on MySQL and keeps legacy rows."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.decision import FinetuneBatch
from tests._mysql_harness import disposable_mysql_database, mysql_test_engine, reset_mysql_test_database
from sqlalchemy.orm import sessionmaker
from sqlalchemy import text
import migrations


class FineTuneMySQLMigrationTests(unittest.TestCase):
    def test_artifact_cleanup_ledger_migration_is_idempotent_and_reversible(self):
        with disposable_mysql_database() as engine:
            raw = engine.raw_connection()
            try:
                cursor = raw.cursor()
                migration = [item for item in migrations.MIGRATIONS
                             if item[0] == "152_finetune_artifact_cleanup_ledger"]
                self.assertEqual(migrations.apply_migrations(raw, "mysql", migration),
                                 ["152_finetune_artifact_cleanup_ledger"])
                self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), [])
                cursor.execute("SELECT TABLE_NAME FROM information_schema.TABLES "
                               "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='finetune_artifact_cleanups'")
                self.assertIsNotNone(cursor.fetchone())
                migrations.DOWN["152_finetune_artifact_cleanup_ledger"](raw, "mysql")
                cursor.execute("SELECT TABLE_NAME FROM information_schema.TABLES "
                               "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='finetune_artifact_cleanups'")
                self.assertIsNone(cursor.fetchone())
                raw.commit()
                cursor.close()
            finally:
                raw.close()

    def test_training_label_migration_is_idempotent_and_reversible(self):
        with disposable_mysql_database() as engine:
            raw = engine.raw_connection()
            try:
                cursor = raw.cursor()
                migration = [item for item in migrations.MIGRATIONS
                             if item[0] == "153_finetune_training_labels"]
                self.assertEqual(migrations.apply_migrations(raw, "mysql", migration),
                                 ["153_finetune_training_labels"])
                self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), [])
                cursor.execute("SELECT TABLE_NAME FROM information_schema.TABLES "
                               "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='finetune_training_labels'")
                self.assertIsNotNone(cursor.fetchone())
                migrations.DOWN["153_finetune_training_labels"](raw, "mysql")
                cursor.execute("SELECT TABLE_NAME FROM information_schema.TABLES "
                               "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='finetune_training_labels'")
                self.assertIsNone(cursor.fetchone())
                raw.commit()
                cursor.close()
            finally:
                raw.close()

    def test_training_label_migration_revokes_legacy_raw_sft_models_and_queues_cleanup(self):
        from models import Base
        from models.decision import DecisionModel, DecisionModelVersion
        from models.domain import Domain

        with disposable_mysql_database() as engine:
            Base.metadata.create_all(bind=engine)
            Session = sessionmaker(bind=engine)
            db = Session()
            try:
                domain = Domain(name="legacy domain", owner_id="alice", finetune_enabled=True)
                db.add(domain)
                db.flush()
                model = DecisionModel(owner_id="alice", domain_id=domain.id, name="legacy-router",
                                      enabled=True, bindings=["route"])
                db.add(model)
                db.flush()
                batch = FinetuneBatch(
                    owner_id="alice", domain_id=domain.id, task_name="legacy raw SFT",
                    status="trained", dataset_jsonl='{"messages":[]}\n',
                    source_manifest_json={"version": 1, "sample_count": 1,
                                          "conversation_ids": [99]},
                    training_artifact_dir="/srv/agentflow/finetune/owner/batch/adapter",
                )
                db.add(batch)
                db.flush()
                version = DecisionModelVersion(
                    decision_model_id=model.id, domain_id=domain.id, owner_id="alice",
                    source_batch_id=batch.id, kind="finetuned", model_name="legacy-v1",
                    model_config_json={"name": "legacy-v1"}, base_model="base",
                    recipe_json={}, fingerprint="f" * 64, state="production",
                )
                db.add(version)
                db.commit()

                raw = engine.raw_connection()
                cursor = raw.cursor()
                cursor.execute("DROP TABLE finetune_training_labels")
                migration = [item for item in migrations.MIGRATIONS
                             if item[0] == "153_finetune_training_labels"]
                self.assertEqual(migrations.apply_migrations(raw, "mysql", migration),
                                 ["153_finetune_training_labels"])
                raw.commit()
                cursor.close()
                raw.close()

                db.expire_all()
                db.refresh(batch); db.refresh(version); db.refresh(model)
                self.assertIsNone(batch.dataset_jsonl)
                self.assertIsNone(batch.training_artifact_dir)
                self.assertEqual(batch.status, "failed")
                self.assertEqual(version.state, "revoked")
                self.assertFalse(model.enabled)
                cleanup = db.execute(text("SELECT status, directory_path "
                    "FROM finetune_artifact_cleanups WHERE batch_id=:id"), {"id": batch.id}).one()
                self.assertEqual(cleanup.status, "pending")
                self.assertEqual(cleanup.directory_path, "/srv/agentflow/finetune/owner/batch")
            finally:
                db.close()

    def test_source_consent_migration_is_idempotent_and_preserves_batch(self):
        engine = mysql_test_engine()
        reset_mysql_test_database(engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            db.add(FinetuneBatch(owner_id="alice", domain_id=5, task_name="legacy consent",
                                 base_model="base", fingerprint="preserve-me"))
            db.commit()
            raw = engine.raw_connection()
            cursor = raw.cursor()
            cursor.execute("ALTER TABLE finetune_batches DROP COLUMN cancel_requested_at")
            cursor.execute("DROP TABLE finetune_source_consents")
            raw.commit()
            migration = [item for item in migrations.MIGRATIONS
                         if item[0] == "151_finetune_source_consent"]
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration),
                             ["151_finetune_source_consent"])
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), [])
            cursor.execute("SELECT fingerprint, cancel_requested_at FROM finetune_batches "
                           "WHERE owner_id=%s", ("alice",))
            self.assertEqual(cursor.fetchone(), ("preserve-me", None))
            cursor.execute("SELECT TABLE_NAME FROM information_schema.TABLES "
                           "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='finetune_source_consents'")
            self.assertIsNotNone(cursor.fetchone())
            raw.commit()
            cursor.close()
            raw.close()
        finally:
            db.close()

    def test_snapshot_columns_are_added_idempotently_without_losing_batches(self):
        engine = mysql_test_engine()
        reset_mysql_test_database(engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            db.add(FinetuneBatch(owner_id="alice", domain_id=5, task_name="legacy batch",
                                 base_model="base", fingerprint="old-fingerprint"))
            db.commit()
            db.close()

            raw = engine.raw_connection()
            cursor = raw.cursor()
            cursor.execute("ALTER TABLE finetune_batches DROP COLUMN source_manifest_json")
            cursor.execute("ALTER TABLE finetune_batches DROP COLUMN dataset_jsonl")
            migration = [item for item in migrations.MIGRATIONS
                         if item[0] == "084_finetune_dataset_snapshot"]
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration),
                             ["084_finetune_dataset_snapshot"])
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), [])
            cursor.execute("SELECT dataset_jsonl, source_manifest_json, fingerprint "
                           "FROM finetune_batches WHERE owner_id=%s", ("alice",))
            self.assertEqual(cursor.fetchone(), (None, None, "old-fingerprint"))
            cursor.execute("SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                           "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='finetune_batches'")
            columns = {row[0] for row in cursor.fetchall()}
            self.assertTrue({"dataset_jsonl", "source_manifest_json"}.issubset(columns))
            raw.commit()
            cursor.close()
            raw.close()
        finally:
            db.close()

    def test_evaluation_set_ids_migration_is_idempotent_and_preserves_batch(self):
        engine = mysql_test_engine()
        reset_mysql_test_database(engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            db.add(FinetuneBatch(owner_id="alice", domain_id=5, task_name="legacy evaluation",
                                 base_model="base", fingerprint="kept"))
            db.commit()
            raw = engine.raw_connection()
            cursor = raw.cursor()
            cursor.execute("ALTER TABLE finetune_batches DROP COLUMN evaluation_set_ids_json")
            raw.commit()
            migration = [item for item in migrations.MIGRATIONS
                         if item[0] == "091_finetune_evaluation_sets"]
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration),
                             ["091_finetune_evaluation_sets"])
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), [])
            cursor.execute("SELECT evaluation_set_ids_json, fingerprint FROM finetune_batches "
                           "WHERE owner_id=%s", ("alice",))
            ids_json, fingerprint = cursor.fetchone()
            self.assertIsNone(ids_json)
            self.assertEqual(fingerprint, "kept")
            raw.commit()
            cursor.close()
            raw.close()
        finally:
            db.close()

    def test_model_versions_migration_is_idempotent_and_preserves_model(self):
        from models.decision import DecisionModel
        engine = mysql_test_engine()
        reset_mysql_test_database(engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            model = DecisionModel(owner_id="alice", domain_id=5, name="existing-model",
                                  base_url="http://localhost:9000/v1", health="healthy")
            db.add(model)
            db.commit()
            raw = engine.raw_connection()
            cursor = raw.cursor()
            cursor.execute("DROP TABLE decision_model_versions")
            raw.commit()
            migration = [item for item in migrations.MIGRATIONS
                         if item[0] == "092_decision_model_versions"]
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration),
                             ["092_decision_model_versions"])
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), [])
            cursor.execute("SELECT name, base_url FROM decision_models WHERE owner_id=%s", ("alice",))
            self.assertEqual(cursor.fetchone(), ("existing-model", "http://localhost:9000/v1"))
            cursor.execute("SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                           "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='decision_model_versions'")
            columns = {row[0] for row in cursor.fetchall()}
            self.assertTrue({"source_batch_id", "recipe_json", "fingerprint", "metrics_json", "state"}.issubset(columns))
            raw.commit()
            cursor.close()
            raw.close()
        finally:
            db.close()

    def test_domain_scoped_eval_set_migration_is_idempotent_and_preserves_legacy_sets(self):
        from models.domain import Domain
        from models.rsi import GoldenSet
        engine = mysql_test_engine()
        reset_mysql_test_database(engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            alice_domain = Domain(name="alice sole domain", owner_id="alice")
            self_domains = [Domain(name="bob domain one", owner_id="bob"),
                            Domain(name="bob domain two", owner_id="bob")]
            db.add_all([alice_domain, *self_domains])
            db.flush()
            db.add(GoldenSet(name="legacy eval set", owner_id="alice", kind="decision_eval",
                             cases_json='[{"id":"x"}]'))
            db.add(GoldenSet(name="ambiguous legacy eval set", owner_id="bob", kind="decision_eval",
                             cases_json='[{"id":"y"}]'))
            db.commit()
            raw = engine.raw_connection()
            cursor = raw.cursor()
            cursor.execute("ALTER TABLE golden_sets DROP INDEX ix_golden_sets_domain_id")
            cursor.execute("ALTER TABLE golden_sets DROP COLUMN domain_id")
            raw.commit()
            migration = [item for item in migrations.MIGRATIONS
                         if item[0] == "093_domain_scoped_decision_eval_sets"]
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration),
                             ["093_domain_scoped_decision_eval_sets"])
            self.assertEqual(migrations.apply_migrations(raw, "mysql", migration), [])
            cursor.execute("SELECT owner_id, domain_id, cases_json FROM golden_sets WHERE name=%s",
                           ("legacy eval set",))
            owner, domain_id, cases = cursor.fetchone()
            self.assertEqual(owner, "alice")
            self.assertEqual(domain_id, alice_domain.id)
            self.assertEqual(cases, '[{"id":"x"}]')
            cursor.execute("SELECT domain_id FROM golden_sets WHERE name=%s",
                           ("ambiguous legacy eval set",))
            self.assertIsNone(cursor.fetchone()[0])
            cursor.execute("SELECT INDEX_NAME FROM information_schema.STATISTICS "
                           "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='golden_sets' "
                           "AND INDEX_NAME='ix_golden_sets_domain_id'")
            self.assertIsNotNone(cursor.fetchone())
            raw.commit()
            cursor.close()
            raw.close()
        finally:
            db.close()
