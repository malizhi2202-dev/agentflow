from tests.test_memory_pipeline import TestTaskMemoryPipeline


class TestAutomaticMemoryMigrations(TestTaskMemoryPipeline):
    def test_new_migrations_are_repeatable_and_preserve_business_sources(self):
        from migrations import (m222_automatic_memory_offsets, m223_automatic_memory_sources,
            m224_memory_lineage, m225_public_skill_drafts, m226_skill_draft_progress)
        connection = self.engine.raw_connection()
        try:
            for _ in range(2):
                for migration in (m222_automatic_memory_offsets, m223_automatic_memory_sources,
                                  m224_memory_lineage, m225_public_skill_drafts, m226_skill_draft_progress):
                    migration(connection, 'mysql')
                connection.commit()
        finally:
            connection.close()
        from models.collab import WorkItemRun
        self.assertEqual(self.db.query(WorkItemRun).count(), 1)
