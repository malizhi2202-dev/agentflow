import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import os
os.environ.setdefault('DATABASE_URL','mysql+pymysql://unused:unused@127.0.0.1/unused')
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from routes.control_plane_api import list_probes

class ProbeSemanticsTests(unittest.TestCase):
    def test_health_does_not_replace_execution_state(self):
        for health in ['skipped','healthy','unhealthy','error']:
            with self.subTest(health=health):
                agent=SimpleNamespace(id=7,name='CLI',status='standby',runtime='codex',model_name='m',token_soft_limit=0,token_hard_limit=0)
                probe=SimpleNamespace(agent_id=7,probe_type='health',status=health,detail='',consecutive_failures=0,created_at=None)
                db=Mock()
                db.query.return_value.all.return_value=[probe]
                db.query.return_value.filter.return_value.first.return_value=agent
                from services.token_budgets import daily_key
                db.query.return_value.filter.return_value.all.return_value=[
                    SimpleNamespace(key=daily_key(None,'agent',7),used_tokens=123,reserved_tokens=77)]
                with patch('routes.control_plane_api._user',return_value={'id':'root'}), patch('routes.control_plane_api.is_admin',return_value=True):
                    row=list_probes(Mock(),db)[0]
                self.assertEqual(row['status'],'standby')
                self.assertEqual(row['health'],health)
                self.assertEqual(row['tokens_used'],200)
                self.assertEqual(row['runtime'],'codex')

    def test_unimplemented_actions_reject_after_authorization_without_success_audit(self):
        from fastapi import HTTPException
        from routes import control_plane_api as api
        for action in [api.restart_agent,api.reschedule_agent]:
            with self.subTest(action=action.__name__):
                with patch.object(api,'_manageable_agent') as auth, patch.object(api,'log_audit') as audit, patch.object(api,'_enforce_rate_limit'), self.assertRaises(HTTPException) as failure:
                    action(7,Mock(),Mock())
                self.assertEqual(failure.exception.status_code,501)
                auth.assert_called_once()
                audit.assert_not_called()
