from tests.test_memory_pipeline import TestTaskMemoryPipeline
from models.rsi import Memory


class TestConsolidation(TestTaskMemoryPipeline):
    def parents(self):
        rows = [Memory(owner_id='alice', workspace_id=1, agent_id=self.agent.id,
            cue='编译失败', lesson=f'经验{i}', evidence_json='["original"]',
            layer='L1', status='confounded', source_ref=f'document:{i}') for i in range(2)]
        self.db.add_all(rows)
        self.db.commit()
        return rows

    def test_scene_candidate_is_automatic_and_idempotent_with_lineage(self):
        from services.memory_consolidation import run_once
        parents = self.parents()
        result = run_once(self.db)
        self.assertEqual(result['created'], 1)
        candidate = self.db.query(Memory).filter_by(layer='L2').one()
        self.assertEqual(candidate.status, 'confounded')
        self.assertEqual(run_once(self.db)['created'], 0)
        from models.memory_pipeline import MemoryLineage
        self.assertEqual({edge.parent_id for edge in self.db.query(MemoryLineage).filter_by(child_id=candidate.id)},
                         {parent.id for parent in parents})

    def test_revoking_parent_blocks_derived_memory(self):
        from services.memory_consolidation import run_once, approve_memory
        from services.rsi_service import memory_is_usable_by
        parents = self.parents()
        run_once(self.db)
        candidate = self.db.query(Memory).filter_by(layer='L2').one()
        approve_memory(self.db, candidate, {'id':'alice', 'role':'member'})
        self.assertTrue(memory_is_usable_by(candidate, 'alice', db=self.db))
        parents[0].life_status = 'revoked'
        self.db.commit()
        self.assertFalse(memory_is_usable_by(candidate, 'alice', db=self.db))

    def test_same_source_batch_cannot_manufacture_multiple_evidence(self):
        from services.memory_consolidation import run_once
        parents = self.parents()
        for parent in parents:
            parent.source_ref = 'same-source'
            parent.source_context_json = {'batch': 1}
        self.db.commit()
        self.assertEqual(run_once(self.db)['created'], 0)

    def test_polluted_or_quarantined_parent_cannot_promote_through_clean_child(self):
        from services.memory_consolidation import run_once, approve_memory
        from services import rsi_service
        from time_utils import utcnow
        import datetime
        parents = self.parents()
        parents[0].pollution_flagged = 1
        self.db.commit()
        self.assertEqual(run_once(self.db)['created'], 0)
        parents[0].pollution_flagged = 0
        self.db.commit()
        run_once(self.db)
        candidate = self.db.query(Memory).filter_by(layer='L2').one()
        parents[0].quarantine_until = utcnow() + datetime.timedelta(days=1)
        self.db.commit()
        with self.assertRaises(rsi_service.GateError):
            approve_memory(self.db, candidate, {'id':'alice','role':'member'})

    def test_core_candidate_requires_reviewed_scenes_and_admin_activation(self):
        from services.memory_consolidation import run_once, approve_memory
        from services import rsi_service
        self.parents()
        run_once(self.db)
        first = self.db.query(Memory).filter_by(layer='L2').one()
        approve_memory(self.db, first, {'id':'alice','role':'member'})
        self.db.add(Memory(owner_id='alice', workspace_id=1, agent_id=self.agent.id,
            cue='编译失败', lesson='经验third', evidence_json='["source"]',
            layer='L1', status='confounded', source_ref='document:third'))
        self.db.commit()
        run_once(self.db)
        second = self.db.query(Memory).filter(Memory.layer == 'L2', Memory.id != first.id).one()
        approve_memory(self.db, second, {'id':'alice','role':'member'})
        run_once(self.db)
        core = self.db.query(Memory).filter_by(layer='L3').one()
        self.assertEqual(core.status, 'confounded')
        with self.assertRaises(rsi_service.GateError):
            approve_memory(self.db, core, {'id':'alice','role':'member'})
        approve_memory(self.db, core, {'id':'alice','role':'admin'})
        self.assertTrue(rsi_service.memory_is_usable_by(core, 'alice', db=self.db))
        first.status = 'confounded'
        self.db.commit()
        self.assertFalse(rsi_service.memory_is_usable_by(core, 'alice', db=self.db))
