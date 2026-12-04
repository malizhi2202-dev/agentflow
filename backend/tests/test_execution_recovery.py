from time_utils import utcnow
import datetime
import threading
import unittest
import warnings
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.exc import SAWarning

from tests import test_task_execution_identity as identity
from services import collab_service as cs
from models.collab import WorkItemRunLease


class ExecutionRecoveryTests(unittest.TestCase):
    setUp = identity.TaskExecutionIdentityTests.setUp
    tearDown = identity.TaskExecutionIdentityTests.tearDown
    def test_expired_running_run_is_preserved_as_retryable_failure(self):
        from models.declarative import ChangeLog
        self.run.status = "running"
        self.run.heartbeat_at = utcnow() - datetime.timedelta(minutes=10)
        self.run.started_at = self.run.heartbeat_at
        self.run.worker_id = "dead-worker"
        self.db.commit()
        self.db.add(WorkItemRunLease(work_item_id=self.item.id, agent_id=self.run.agent_id,
                                     run_id=self.run.run_id, worker_id="dead-worker"))
        self.db.commit()
        self.assertEqual(cs.recover_expired_runs(self.db), 1)
        self.assertEqual(self.run.status, "failed")
        self.assertIn("中断", self.run.summary)
        self.assertEqual(self.item.status, "todo")
        self.assertEqual(self.db.query(WorkItemRunLease).count(), 0)
        self.assertEqual(self.db.query(ChangeLog).filter_by(
            resource_type="run", resource_id=str(self.run.id), action="update",
        ).count(), 1)
        self.assertEqual(cs.recover_expired_runs(self.db), 0)

    def test_live_worker_is_not_recovered(self):
        self.run.status = "running"
        self.run.heartbeat_at = utcnow()
        self.db.commit()
        self.assertEqual(cs.recover_expired_runs(self.db), 0)
        self.assertEqual(self.run.status, "running")

    def test_terminal_run_orphan_lease_is_cleaned(self):
        self.run.status = "succeeded"
        self.db.add(WorkItemRunLease(work_item_id=self.item.id, agent_id=self.run.agent_id,
                                     run_id=self.run.run_id, worker_id="dead-after-finish"))
        self.db.commit()
        self.assertEqual(cs.recover_expired_runs(self.db), 0)
        self.assertEqual(self.db.query(WorkItemRunLease).count(), 0)

    def test_expired_cancelled_run_does_not_retry(self):
        self.run.status = "running"
        self.run.cancel_requested_at = utcnow()
        self.run.started_at = utcnow() - datetime.timedelta(minutes=10)
        self.db.commit()
        cs.recover_expired_runs(self.db)
        self.assertEqual(self.run.status, "cancelled")

    def test_remote_lease_recovery_appends_terminal_event_even_with_recent_heartbeat(self):
        from models.execution_event import ExecutionEvent
        from models.collab import WorkItemRun

        now = utcnow()
        self.run.status = "running"
        self.run.worker_id = "executor:executor-1"
        self.run.executor_id = "executor-1"
        self.run.lease_generation = self.run.id
        self.run.heartbeat_at = now
        self.run.started_at = now - datetime.timedelta(minutes=1)
        lease = WorkItemRunLease(
            work_item_id=self.item.id, agent_id=self.run.agent_id,
            run_id=self.run.run_id, worker_id="executor:executor-1",
            executor_id="executor-1", generation=self.run.id,
            lease_expires_at=now - datetime.timedelta(seconds=1),
        )
        self.db.add(lease)
        self.db.add(ExecutionEvent(
            run_id=self.run.run_id, sequence=1, event_type="text",
            payload_json='{"text":"partial output"}', created_at=now,
        ))
        self.db.commit()

        self.assertEqual(cs.recover_expired_runs(self.db), 1)
        self.db.refresh(self.run)
        terminal = self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id, event_type="failed",
        ).one()
        self.assertEqual(terminal.sequence, 2)
        self.assertIn("租约过期", terminal.payload_json)
        self.assertEqual(self.run.status, "failed")

    def test_concurrent_remote_lease_recovery_settles_run_once(self):
        from models.execution_event import ExecutionEvent

        now = utcnow()
        self.run.status = "running"
        self.run.worker_id = "executor:executor-1"
        self.run.executor_id = "executor-1"
        self.run.lease_generation = self.run.id
        self.run.heartbeat_at = now
        self.run.started_at = now - datetime.timedelta(minutes=1)
        self.db.add(WorkItemRunLease(
            work_item_id=self.item.id, agent_id=self.run.agent_id,
            run_id=self.run.run_id, worker_id="executor:executor-1",
            executor_id="executor-1", generation=self.run.id,
            lease_expires_at=now - datetime.timedelta(seconds=1),
        ))
        self.db.commit()

        barrier = threading.Barrier(2)
        errors = []
        counts = []
        sa_warnings = []

        def before_cursor_execute(_conn, _cursor, statement, _parameters, _context, _executemany):
            normalized = " ".join(statement.lower().split())
            if "from work_item_run_leases" in normalized and "lease_expires_at" in normalized:
                barrier.wait(timeout=10)

        event.listen(self.engine, "before_cursor_execute", before_cursor_execute)

        def recover():
            db = self.sessions()
            try:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always", SAWarning)
                    counts.append(cs.recover_expired_runs(db))
                    sa_warnings.extend(str(row.message) for row in caught
                                       if issubclass(row.category, SAWarning))
            except Exception as exc:  # capture thread failures for the assertion
                errors.append(exc)
            finally:
                db.close()

        workers = [threading.Thread(target=recover) for _ in range(2)]
        try:
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=20)
        finally:
            event.remove(self.engine, "before_cursor_execute", before_cursor_execute)

        self.assertFalse(any(worker.is_alive() for worker in workers), "recovery workers did not finish")
        self.assertEqual(errors, [])
        self.assertEqual(sa_warnings, [])
        self.assertEqual(sorted(counts), [0, 1])
        self.db.expire_all()
        terminal = self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id, event_type="failed",
        ).all()
        self.assertEqual(len(terminal), 1)

    def test_local_worker_recovery_appends_terminal_event(self):
        from models.execution_event import ExecutionEvent

        now = utcnow()
        self.run.status = "running"
        self.run.worker_id = "dead-worker"
        self.run.heartbeat_at = now - datetime.timedelta(minutes=10)
        self.run.started_at = self.run.heartbeat_at
        self.db.add(ExecutionEvent(
            run_id=self.run.run_id, sequence=4, event_type="text",
            payload_json='{"text":"partial output"}', created_at=now,
        ))
        self.db.commit()

        self.assertEqual(cs.recover_expired_runs(self.db), 1)
        terminal = self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id, event_type="failed",
        ).one()
        self.assertEqual(terminal.sequence, 5)
