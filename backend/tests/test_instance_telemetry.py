"""Instance telemetry opt-out, aggregate allowlist, durable delivery and retry."""
import json
import threading
import unittest
from datetime import timedelta

import httpx

from tests._auth_harness import AuthHarness
from time_utils import utcnow


class FakeSender:
    def __init__(self, statuses):
        self.statuses = list(statuses)
        self.bodies = []
        self.closed = False

    def send(self, body):
        self.bodies.append(body)
        return self.statuses.pop(0)

    def close(self):
        self.closed = True


class TestInstanceTelemetry(AuthHarness, unittest.TestCase):
    def test_do_not_track_contract_and_disabled_worker_has_no_dependencies(self):
        from services.instance_telemetry import telemetry_enabled, build_worker
        self.assertTrue(telemetry_enabled(None))
        self.assertTrue(telemetry_enabled("false"))
        self.assertTrue(telemetry_enabled("yes"))
        self.assertFalse(telemetry_enabled(" 1 "))
        self.assertFalse(telemetry_enabled(" TrUe "))
        created = []
        self.assertIsNone(build_worker("true", factories={
            "store": lambda: created.append("store"),
            "collector": lambda: created.append("collector"),
            "sender": lambda: created.append("sender"),
        }))
        self.assertEqual(created, [])

    def test_daily_snapshot_contains_only_buckets_and_24_hour_task_counts(self):
        from models.agent import Agent
        from models.collab import WorkItem, WorkItemRun
        from models.runtime_registry import RuntimeRegistry
        from models.workspace import Workspace, WorkspaceMember
        from services.instance_telemetry import collect_snapshot

        now = utcnow()
        agent = Agent(owner_id="alice", name="private-agent-name", runtime="custom",
                      model_provider="openai", model_name="secret-model", api_key_encrypted="secret")
        registry = RuntimeRegistry(machine_id="machine-private-1", owner_id="alice", cli="codex",
                                   last_seen=now - timedelta(minutes=3))
        second_registry_row = RuntimeRegistry(machine_id="machine-private-1", owner_id="alice", cli="dsh",
                                              last_seen=now - timedelta(minutes=2))
        self.db.add_all([agent, registry, second_registry_row])
        self.db.flush()
        item = WorkItem(workspace_id=1, title="private task title", creator_id="alice")
        self.db.add(item)
        self.db.flush()
        run_rows = [
            WorkItemRun(work_item_id=item.id, run_id=f"telemetry-{i}", status=status,
                        started_at=now - timedelta(hours=2), finished_at=now - timedelta(hours=1))
            for i, status in enumerate(("succeeded", "failed", "cancelled"), 1)
        ]
        self.db.add_all(run_rows)
        self.db.add(WorkItemRun(work_item_id=item.id, run_id="telemetry-old-run", status="failed",
                                started_at=now - timedelta(hours=26), finished_at=now - timedelta(hours=25)))
        self.db.flush()
        counts = collect_snapshot(self.db, now)
        event = json.loads(counts)
        self.assertEqual(set(event), {"event_name", "schema_version", "instance_id", "occurred_at", "payload"})
        self.assertEqual(event["event_name"], "instance_daily_snapshot")
        self.assertEqual(event["schema_version"], 1)
        self.assertEqual(set(event["payload"]), {
            "server_version", "workspace_count_bucket", "human_member_count_bucket",
            "agent_count_bucket", "active_daemon_count_24h_bucket", "tasks_started_24h",
            "tasks_completed_24h", "tasks_failed_24h", "tasks_cancelled_24h",
        })
        self.assertEqual(event["payload"]["tasks_started_24h"], 3)
        self.assertEqual(event["payload"]["tasks_completed_24h"], 1)
        self.assertEqual(event["payload"]["tasks_failed_24h"], 1)
        self.assertEqual(event["payload"]["tasks_cancelled_24h"], 1)
        self.assertEqual(event["payload"]["workspace_count_bucket"], "1")
        self.assertEqual(event["payload"]["human_member_count_bucket"], "2-5")
        self.assertEqual(event["payload"]["agent_count_bucket"], "1")
        self.assertEqual(event["payload"]["active_daemon_count_24h_bucket"], "1")
        self.assertNotIn("private-agent-name", counts.decode())
        self.assertNotIn("secret-model", counts.decode())
        self.assertNotIn("alice", counts.decode())

    def test_snapshot_retries_same_durable_body_and_success_is_once_per_day(self):
        from models.instance_telemetry import InstanceTelemetryState
        from services.instance_telemetry import InstanceTelemetryWorker

        sender = FakeSender([503, 202])
        worker = InstanceTelemetryWorker(session_factory=self.Session, sender=sender,
                                         lease_owner="telemetry-test-1", server_version="v1.2.3")
        now = utcnow().replace(hour=8, minute=0, second=0, microsecond=0)
        worker.run_once(now)
        row = self.db.query(InstanceTelemetryState).one()
        self.assertEqual(row.attempt_count, 1)
        first_body = bytes(row.pending_body)
        self.assertEqual(sender.bodies, [first_body])
        retry_time = row.next_attempt_at

        worker.run_once(retry_time + timedelta(seconds=1))
        self.db.expire_all()
        row = self.db.query(InstanceTelemetryState).one()
        self.assertEqual(sender.bodies, [first_body, first_body])
        self.assertEqual(row.last_successful_day, now.date())
        self.assertIsNone(row.pending_body)

        worker.run_once(retry_time + timedelta(minutes=2))
        self.assertEqual(len(sender.bodies), 2)

    def test_old_pending_snapshot_is_dropped_before_next_day_collection(self):
        from models.instance_telemetry import InstanceTelemetryState
        from services.instance_telemetry import InstanceTelemetryWorker
        sender = FakeSender([202])
        worker = InstanceTelemetryWorker(session_factory=self.Session, sender=sender,
                                         lease_owner="telemetry-test-2", server_version="unknown")
        now = utcnow().replace(hour=8, minute=0, second=0, microsecond=0)
        worker.run_once(now)
        row = self.db.query(InstanceTelemetryState).one()
        row.pending_day = now.date() - timedelta(days=1)
        row.pending_body = b'{"old":"snapshot"}'
        row.next_attempt_at = now - timedelta(days=1)
        row.attempt_count = 1
        row.last_successful_day = None
        self.db.commit()
        sender.statuses.append(202)

        worker.run_once(now + timedelta(days=1))

        self.db.expire_all()
        self.assertNotIn(b'"old":"snapshot"', sender.bodies)
        self.assertEqual(len(sender.bodies), 2)
        self.assertEqual(self.db.query(InstanceTelemetryState).one().last_successful_day,
                         (now + timedelta(days=1)).date())

    def test_http_sender_uses_fixed_endpoint_and_never_follows_redirects(self):
        from services.instance_telemetry import ENDPOINT, FixedEndpointSender
        requests = []
        sender = FixedEndpointSender()
        sender.client = httpx.Client(transport=httpx.MockTransport(lambda request: (
            requests.append(request) or httpx.Response(302, headers={"Location": "https://example.com/"})
        )))
        try:
            status = sender.send(b'{"event_name":"instance_daily_snapshot"}')
        finally:
            sender.close()
        self.assertEqual(status, 302)
        self.assertEqual(len(requests), 1)
        self.assertEqual(str(requests[0].url), ENDPOINT)

    def test_lease_database_error_does_not_terminate_retry_schedule(self):
        from datetime import datetime
        from services.instance_telemetry import InstanceTelemetryWorker, LEADER_RETRY
        now = datetime(2026, 11, 28, 9, 0, 0)
        worker = InstanceTelemetryWorker(
            session_factory=self.Session, sender=FakeSender([]), lease_owner="telemetry-lease-error",
            server_version="unknown", lease=lambda _acquire, _owner: (_ for _ in ()).throw(RuntimeError("db")),
        )
        self.assertEqual(worker.run_once(now), now + LEADER_RETRY)

    def test_two_workers_share_one_mysql_lease_and_only_one_sends_daily_snapshot(self):
        from concurrent.futures import ThreadPoolExecutor
        from datetime import datetime

        from services import cluster_store
        from services.instance_telemetry import (
            InstanceTelemetryWorker,
            LEADER_RETRY,
            LEASE_NAME,
            LEASE_TTL_SECONDS,
        )

        now = datetime(2026, 11, 28, 9, 0, 0)
        sending = threading.Event()
        finish_send = threading.Event()
        sender_a_bodies = []
        sender_b_bodies = []

        class BlockingSender:
            def send(self, body):
                sender_a_bodies.append(bytes(body))
                sending.set()
                if not finish_send.wait(5):
                    return None
                return 202

            def close(self):
                return None

        class SecondarySender:
            def send(self, body):
                sender_b_bodies.append(bytes(body))
                return 202

            def close(self):
                return None

        def mysql_lease(acquire, owner):
            lease_db = self.Session()
            try:
                if acquire:
                    return cluster_store.acquire_lease(
                        LEASE_NAME, LEASE_TTL_SECONDS, owner=owner, db=lease_db, now=now,
                    )
                return cluster_store.release_lease(LEASE_NAME, owner=owner, db=lease_db)
            finally:
                lease_db.close()

        worker_a = InstanceTelemetryWorker(
            session_factory=self.Session, sender=BlockingSender(), lease_owner="telemetry-replica-a",
            server_version="v1.2.3", lease=mysql_lease,
        )
        worker_b = InstanceTelemetryWorker(
            session_factory=self.Session, sender=SecondarySender(), lease_owner="telemetry-replica-b",
            server_version="v1.2.3", lease=mysql_lease,
        )

        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(worker_a.run_once, now)
            self.assertTrue(sending.wait(5), "first replica should reach the sender while holding the lease")
            self.assertEqual(worker_b.run_once(now), now + LEADER_RETRY)
            self.assertEqual(len(sender_a_bodies), 1)
            self.assertEqual(sender_b_bodies, [])
            finish_send.set()
            self.assertGreaterEqual(first.result(timeout=5), now)

        # After A releases its lease, B may take leadership, but the persisted
        # successful-day marker must still prevent a duplicate report.
        worker_b.run_once(now + timedelta(seconds=1))
        self.assertEqual(len(sender_a_bodies), 1)
        self.assertEqual(sender_b_bodies, [])

    def test_expired_worker_lease_allows_another_worker_to_send_durable_pending_snapshot(self):
        from datetime import datetime

        from models.cluster import ClusterLease
        from models.instance_telemetry import InstanceTelemetryState
        from services import cluster_store
        from services.instance_telemetry import (
            InstanceTelemetryWorker,
            LEASE_NAME,
            LEASE_TTL_SECONDS,
        )

        now = datetime(2026, 11, 28, 9, 0, 0)
        pending_body = b'{"event_name":"instance_daily_snapshot","payload":{"tasks_started_24h":3}}'
        self.db.add(InstanceTelemetryState(
            singleton=1,
            instance_id="6ea1964b-3a69-4f15-b49c-c95d34386411",
            pending_day=now.date(),
            pending_body=pending_body,
            next_attempt_at=now,
            attempt_count=1,
        ))
        self.db.commit()

        lease_db = self.Session()
        try:
            self.assertTrue(cluster_store.acquire_lease(
                LEASE_NAME, LEASE_TTL_SECONDS, owner="crashed-replica", db=lease_db, now=now,
            ))
        finally:
            lease_db.close()

        clock = [now + timedelta(seconds=LEASE_TTL_SECONDS + 1)]

        def mysql_lease(acquire, owner):
            session = self.Session()
            try:
                if acquire:
                    return cluster_store.acquire_lease(
                        LEASE_NAME, LEASE_TTL_SECONDS, owner=owner, db=session, now=clock[0],
                    )
                return cluster_store.release_lease(LEASE_NAME, owner=owner, db=session)
            finally:
                session.close()

        sender = FakeSender([202])
        recovering_worker = InstanceTelemetryWorker(
            session_factory=self.Session, sender=sender, lease_owner="recovery-replica",
            server_version="v1.2.3", lease=mysql_lease,
        )
        recovering_worker.run_once(clock[0])

        self.db.expire_all()
        state = self.db.query(InstanceTelemetryState).one()
        lease = self.db.query(ClusterLease).filter_by(name=LEASE_NAME).one()
        self.assertEqual(sender.bodies, [pending_body])
        self.assertEqual(state.last_successful_day, now.date())
        self.assertIsNone(state.pending_body)
        self.assertEqual(lease.owner, "recovery-replica")


if __name__ == "__main__":
    unittest.main()
