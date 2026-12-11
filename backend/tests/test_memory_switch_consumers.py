from tests import test_l0_job, test_memory_pipeline
from services import rsi_service


class ConversationSwitchTests(test_l0_job.TestL0Job):
    def test_paused_memory_never_calls_model_or_consumes_progress(self):
        from services.l0_job import run_once
        from models.l0_checkpoint import L0Checkpoint
        rsi_service.set_switch(self.db,'memory',False,actor='alice',reason='pause verification')
        calls=[]
        result=run_once(self.db,extractor=lambda messages:calls.append(messages) or [])
        self.assertEqual(calls,[])
        self.assertTrue(result['paused'])
        self.assertEqual(self.db.query(L0Checkpoint).count(),0)


class TaskSwitchTests(test_memory_pipeline.TestTaskMemoryPipeline):
    def test_paused_task_memory_never_calls_model_or_consumes_progress(self):
        from services.memory_pipeline import extract_runs
        from models.memory_pipeline import MemoryRunCheckpoint
        rsi_service.set_switch(self.db,'memory',False,actor='alice',reason='pause verification')
        calls=[]
        result=extract_runs(self.db,extractor=lambda messages:calls.append(messages) or [])
        self.assertEqual(calls,[])
        self.assertTrue(result['paused'])
        self.assertEqual(self.db.query(MemoryRunCheckpoint).count(),0)
