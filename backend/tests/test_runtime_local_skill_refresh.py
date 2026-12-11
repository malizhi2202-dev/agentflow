import datetime
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
from services import runtime_local_skills as service
from time_utils import utcnow

class SkillRefreshTests(unittest.TestCase):
    def test_refresh_intervals(self):
        now=utcnow()
        self.assertTrue(service._discovery_due(None,now))
        for status,supported,seconds in [('completed',True,900),('failed',False,120),('timeout',False,120),('completed',False,3600)]:
            row=SimpleNamespace(status=status,result_json='{"supported":'+str(supported).lower()+'}',updated_at=now-datetime.timedelta(seconds=seconds-1))
            self.assertFalse(service._discovery_due(row,now))
            row.updated_at-=datetime.timedelta(seconds=2)
            self.assertTrue(service._discovery_due(row,now))
        self.assertFalse(service._discovery_due(SimpleNamespace(status='running'),now))

    def test_snapshot_authorizes_owner_before_read_and_distinguishes_unscanned(self):
        db=Mock()
        db.query.return_value.filter_by.return_value.order_by.return_value.first.return_value=None
        with patch.object(service,'_runtime') as authorize:
            result=service.snapshot(db,7,'alice')
        authorize.assert_called_once_with(db,7,owner_id='alice',require_online=False)
        self.assertEqual(result['status'],'never_scanned')
        self.assertIsNone(result['supported'])

    def test_claim_first_contact_creates_only_discovery_with_executor_owner(self):
        db=Mock()
        db.query.return_value.filter_by.return_value.order_by.return_value.with_for_update.return_value.limit.return_value.all.return_value=[]
        with patch.object(service,'_runtime',return_value=SimpleNamespace(owner_id='alice')) as auth, patch.object(service,'_latest_discovery',return_value=None), patch.object(service,'_new',return_value=SimpleNamespace(status='pending')) as new, patch.object(service,'_payload',return_value={'kind':'discover'}) :
            result=service.claim(db,7,'executor')
        auth.assert_called_once_with(db,7,executor_id='executor')
        new.assert_called_once_with(db,7,'alice','discover')
        self.assertEqual(result,{'kind':'discover'})
