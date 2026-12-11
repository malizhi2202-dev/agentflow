import unittest
from tests import test_memory_pipeline
from models.rsi import Memory

class SemanticTests(test_memory_pipeline.TestTaskMemoryPipeline):
    def parents(self):
        rows=[Memory(owner_id='alice',workspace_id=1,agent_id=self.agent.id,layer='L1',status='confounded',cue=cue,lesson='Fix the first compiler error before cascading diagnostics.',evidence_json='["compiler log"]',source_ref=f'document:{i}') for i,cue in enumerate(('Build produces many errors','Compiler cascade after syntax typo'))]
        self.db.add_all(rows); self.db.commit()
        return rows

    def test_different_cues_group_once(self):
        from services.memory_semantic_consolidation import run_once
        parents=self.parents(); calls=[]
        def generate(text):
            calls.append(text)
            return {'groups':[{'cue':'Compiler diagnostic cascade','lesson':'Fix the first compiler error, then rebuild.','parent_ids':[p.id for p in parents]}]}
        self.assertEqual(run_once(self.db,generator=generate)['created'],1)
        self.db.commit()
        self.assertEqual(run_once(self.db,generator=generate)['created'],0)
        self.assertEqual(len(calls),1)
        child=self.db.query(Memory).filter_by(layer='L2').one()
        self.assertEqual(child.status,'confounded')

    def test_forged_parent_rejected(self):
        from services.memory_semantic_consolidation import run_once
        parents=self.parents()
        result=run_once(self.db,generator=lambda _: {'groups':[{'cue':'c','lesson':'l','parent_ids':[parents[0].id,999999]}]})
        self.assertEqual(result['created'],0)
        self.assertEqual(result['failed'],1)

    def test_revoked_parent_after_inference_rejected(self):
        from services.memory_semantic_consolidation import run_once
        from sqlalchemy.orm import sessionmaker
        parents=self.parents(); ids=[p.id for p in parents]
        self.db.bind=self.engine.execution_options(isolation_level='READ COMMITTED')
        def generate(text):
            with sessionmaker(bind=self.engine)() as other:
                other.query(Memory).filter_by(id=ids[0]).update({'life_status':'revoked'}); other.commit()
            return {'groups':[{'cue':'c','lesson':'l','parent_ids':ids}]}
        result=run_once(self.db,generator=generate)
        self.assertEqual(result['created'],0)
        self.assertEqual(self.db.query(Memory).filter_by(layer='L2').count(),0)

    def test_real_codex_semantic_lineage(self):
        import os
        if os.environ.get('AGENTFLOW_RT04_REAL_CODEX')!='1': self.skipTest('explicit single-call integration only')
        from unittest.mock import patch
        from sqlalchemy.orm import sessionmaker
        import config
        from models.memory_pipeline import MemoryLineage
        from services.memory_semantic_consolidation import run_once
        parents=self.parents(); ids={p.id for p in parents}
        with patch.object(config,'RSI_EXTRACTOR_PROVIDER','cli'), patch.object(config,'RSI_EXTRACTOR_RUNTIME','codex'), patch.object(config,'RSI_EXTRACTOR_MODEL',''), patch('database.SessionLocal',sessionmaker(bind=self.engine)):
            result=run_once(self.db)
        self.db.commit()
        self.assertEqual(result['calls'],1)
        self.assertEqual(result['failed'],0,result)
        self.assertEqual(result['created'],1,result)
        child=self.db.query(Memory).filter_by(layer='L2').one()
        self.assertEqual(child.status,'confounded')
        self.assertEqual({e.parent_id for e in self.db.query(MemoryLineage).filter_by(child_id=child.id)},ids)
        print('REAL_SEMANTIC_CODEX_L2_VERIFIED child_id='+str(child.id)+' parents='+str(sorted(ids)))

    def test_empty_result_is_durable_no_entry(self):
        from services.memory_semantic_consolidation import run_once
        from models.memory_pipeline import MaterializationCursor
        self.parents(); calls=[]
        def generate(text): calls.append(text); return {'groups':[]}
        self.assertEqual(run_once(self.db,generator=generate)['calls'],1)
        self.db.commit()
        self.assertEqual(self.db.query(MaterializationCursor).filter(MaterializationCursor.name.like('semantic:%')).one().position_json['status'],'no_entry')
        self.assertEqual(run_once(self.db,generator=generate)['calls'],0)
        self.assertEqual(len(calls),1)

    def test_budget_wait_is_not_model_failure(self):
        from services.memory_semantic_consolidation import run_once
        from services.l0_llm_extractor import BudgetExhausted
        from models.memory_pipeline import MaterializationCursor
        self.parents()
        def generate(text): raise BudgetExhausted()
        result=run_once(self.db,generator=generate)
        self.assertEqual(result['failed'],0)
        self.db.commit()
        self.assertEqual(self.db.query(MaterializationCursor).filter(MaterializationCursor.name.like('semantic:%')).one().position_json['status'],'budget_wait')
        self.assertEqual(run_once(self.db,generator=generate)['calls'],0)

    def test_workspace_revocation_after_inference_blocks_admission_even_under_rr(self):
        from services.memory_semantic_consolidation import run_once
        from sqlalchemy.orm import sessionmaker
        from models.workspace import WorkspaceMember
        parents=self.parents()
        for index,parent in enumerate(parents):
            parent.source_ref=f'run:{self.run.id}'; parent.source_run_id=self.run.id
            parent.source_context_json={'offset_start':index*100,'offset_end':(index+1)*100}
        self.db.commit(); ids=[p.id for p in parents]
        def generate(text):
            with sessionmaker(bind=self.engine)() as other:
                other.query(WorkspaceMember).filter_by(user_id='alice').delete(); other.commit()
            return {'groups':[{'cue':'c','lesson':'l','parent_ids':ids}]}
        result=run_once(self.db,generator=generate)
        self.assertEqual(result['created'],0)
        self.assertEqual(result['failed'],1)
        self.assertEqual(self.db.query(Memory).filter_by(layer='L2').count(),0)

    def test_unselected_input_remains_source_dependency(self):
        from services.memory_semantic_consolidation import run_once
        from services.memory_consolidation import approve_memory
        from services.rsi_service import memory_is_usable_by
        from models.memory_pipeline import MemoryLineage
        parents=self.parents()
        third=Memory(owner_id='alice',workspace_id=1,agent_id=self.agent.id,layer='L1',status='confounded',cue='Another build symptom',lesson='Inspect compiler diagnostic order',evidence_json='["log"]',source_ref='document:third')
        self.db.add(third); self.db.commit()
        selected=[p.id for p in parents]; all_ids=set(selected+[third.id])
        result=run_once(self.db,generator=lambda _: {'groups':[{'cue':'compiler cascade','lesson':'Fix first diagnostic before rebuilding','parent_ids':selected}]})
        self.assertEqual(result['created'],1)
        child=self.db.query(Memory).filter_by(layer='L2').one()
        self.assertEqual(set(child.source_context_json['scene_parent_ids']),set(selected))
        self.assertEqual(set(child.source_context_json['influence_parent_ids']),all_ids)
        self.assertEqual({e.parent_id for e in self.db.query(MemoryLineage).filter_by(child_id=child.id)},all_ids)
        approve_memory(self.db,child,{'id':'alice','role':'member'})
        self.assertTrue(memory_is_usable_by(child,'alice',db=self.db))
        third.life_status='revoked'; self.db.commit()
        self.assertFalse(memory_is_usable_by(child,'alice',db=self.db))
