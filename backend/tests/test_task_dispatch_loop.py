import unittest
from unittest.mock import patch

import main


class TaskDispatchLoopTests(unittest.TestCase):
    def test_expired_run_recovery_runs_even_when_worker_capacity_is_full(self):
        db = object()
        with patch("services.collab_service.recover_expired_runs") as recover, patch(
                'services.collab_service.reconcile_cancelled_queued_runs') as reconcile:
            self.assertEqual(main._task_dispatch_pending(db, capacity=0), [])
        recover.assert_called_once_with(db)
        reconcile.assert_called_once_with(db)


if __name__ == "__main__":
    unittest.main()
