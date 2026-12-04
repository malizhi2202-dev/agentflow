"""Channel reply delivery state follows its durable ChatRun on MySQL."""
import os
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from models.agent import Agent
from models.channel_config import ChannelConfig
from models.channel_outbound_delivery import ChannelOutboundDelivery
from models.channel_webhook_receipt import ChannelWebhookReceipt
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.message import Message
from models.runtime_registry import RuntimeRegistry
from services.chat_service import chat_service
from services.encryption_service import encrypt
from tests._auth_harness import AuthHarness
from time_utils import utcnow


class ChannelOutboundDeliveryTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member")]

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"ENCRYPTION_KEY": "channel-outbound-delivery-test"}))
        self.agent = Agent(owner_id="alice", name="Channel Agent", runtime="codex",
                           model_provider="cli", model_name="", api_key_encrypted="",
                           status="running", visibility="private")
        self.config = ChannelConfig(
            agent_id=1, owner_id="alice", channel_type="slack", webhook_uuid=uuid4().hex,
            credentials_encrypted="encrypted-fixture-credentials", status="active", enabled=True,
        )
        self.db.add(self.agent)
        self.db.flush()
        self.config.agent_id = self.agent.id
        self.db.add(self.config)
        self.db.flush()
        self.conversation = Conversation(
            agent_id=self.agent.id, owner_id="alice", channel_type="slack",
            channel_conversation_id="external:private-room-hash",
        )
        self.db.add(self.conversation)
        self.receipt = ChannelWebhookReceipt(
            channel_config_id=self.config.id, event_fingerprint="a" * 64, status="processing",
            owner_token=uuid4().hex, lease_expires_at=utcnow() + timedelta(minutes=1),
        )
        self.db.add(self.receipt)
        self.db.commit()

    def _admit(self):
        from services.chat_service import chat_service

        return chat_service.admit_channel_callback(
            agent_id=self.agent.id, content="hello", owner_id="alice", db=self.db,
            conversation_id=self.conversation.id, receipt_id=self.receipt.id,
            claim_token=self.receipt.owner_token, channel_type="slack",
            target_conversation_id="C-CHANNEL-48291",
        )

    def _make_pending_delivery(self, content="final channel reply"):
        from services.channel_outbound_delivery import activate_channel_delivery, channel_route_fingerprint

        with patch("services.chat_service.runtime_exec.enabled", return_value=True):
            run, prompt, answer = self._admit()
        answer.content = content
        answer.status = "done"
        run.status = "done"
        self.config.credentials_encrypted = encrypt(json.dumps({"bot_token": "test-token"}))
        delivery = self.db.query(ChannelOutboundDelivery).filter_by(chat_run_id=run.id).one()
        delivery.route_fingerprint = channel_route_fingerprint(self.config)
        activate_channel_delivery(self.db, run, answer, "done")
        self.db.commit()
        return run, delivery

    def test_inline_chat_run_completion_activates_one_durable_delivery(self):
        run, prompt, answer = self._admit()
        actor = {"id": "alice", "role": "member", "active": True,
                 "custom_permissions": ["project:read", "project:write"]}

        def complete_message(_agent_id, _content, _owner_id, db, _conversation_id=None,
                             _channel_type="web", _actor=None, _project_id=None,
                             _resume_message_ids=None, _enqueue_web=False,
                             _execution_mode=None, _source_manifest=None,
                             _use_decision_model=None, _swarm_agent_ids=None, **_kwargs):
            message = db.query(Message).filter_by(id=_resume_message_ids[1]).one()
            message.content = "the final reply"
            message.status = "done"
            db.commit()
            return {"agent_message": message.to_dict()}

        with patch("services.chat_queue._heartbeat"), \
             patch.object(chat_service, "_send_message_impl", side_effect=complete_message):
            result = chat_service.send_message(
                self.agent.id, prompt.content, "alice", self.db,
                conversation_id=self.conversation.id, channel_type="slack", actor=actor,
                _resume_message_ids=(prompt.id, answer.id), _managed_online_run_id=run.id,
            )

        self.assertEqual(result["agent_message"]["content"], "the final reply")
        delivery = self.db.query(ChannelOutboundDelivery).filter_by(chat_run_id=run.id).one()
        self.assertEqual(delivery.status, "pending")
        self.assertEqual(self.db.query(ChatRun).filter_by(id=run.id).one().status, "done")

    def test_queued_callback_completion_activates_delivery_in_terminal_transaction(self):
        from services.chat_queue import consume_one_queued_chat

        runtime = RuntimeRegistry(machine_id="offline-machine", cli="codex",
                                  protocol_family="exec", owner_id="alice",
                                  last_seen=utcnow() - timedelta(days=1))
        self.db.add(runtime)
        self.db.commit()
        with patch("services.chat_service.runtime_exec.enabled", return_value=True):
            run, prompt, answer = self._admit()
        self.assertEqual(run.status, "queued")
        self.assertEqual(self.db.query(ChannelOutboundDelivery).filter_by(
            chat_run_id=run.id).one().status, "waiting_for_run")

        with patch("services.chat_queue.runtime_exec.enabled", return_value=True), \
             patch("services.chat_queue.runtime_is_offline", return_value=False), \
             patch("services.chat_service._generate", return_value=("queued final reply", {})):
            self.assertTrue(consume_one_queued_chat(self.Session))

        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, run.id).status, "done",
                         self.db.get(Message, answer.id).content)
        self.assertEqual(self.db.get(Message, answer.id).content, "queued final reply")
        delivery = self.db.query(ChannelOutboundDelivery).filter_by(chat_run_id=run.id).one()
        self.assertEqual(delivery.status, "pending")
        from services.channel_outbound_delivery import activate_channel_delivery
        activate_channel_delivery(self.db, self.db.get(ChatRun, run.id),
                                  self.db.get(Message, answer.id), "done")
        self.db.commit()
        self.assertEqual(self.db.query(ChannelOutboundDelivery).filter_by(
            chat_run_id=run.id).count(), 1)

    def test_cancelled_run_never_activates_external_reply(self):
        run, _prompt, answer = self._admit()
        from services.channel_outbound_delivery import activate_channel_delivery

        answer.status = "stopped"
        run.status = "cancelled"
        delivery = activate_channel_delivery(self.db, run, answer, "cancelled")
        self.db.commit()
        self.assertEqual(delivery.status, "cancelled")
        self.assertEqual(delivery.error_code, "run_cancelled")

    def test_failed_run_with_persisted_error_reply_is_deliverable(self):
        run, _prompt, answer = self._admit()
        from services.channel_outbound_delivery import activate_channel_delivery

        answer.status = "error"
        answer.content = "Agent 运行失败，请稍后重试"
        run.status = "failed"
        delivery = activate_channel_delivery(self.db, run, answer, "failed")
        self.db.commit()
        self.assertEqual(delivery.status, "pending")
        self.assertEqual(delivery.error_code, "")

    def test_archived_conversation_cancels_waiting_reply(self):
        run, _prompt, answer = self._admit()
        from services.channel_outbound_delivery import activate_channel_delivery

        self.conversation.archived_at = utcnow()
        self.conversation.channel_conversation_id = None
        answer.status = "done"
        answer.content = "late reply"
        run.status = "done"
        delivery = activate_channel_delivery(self.db, run, answer, "done")
        self.db.commit()
        self.assertEqual(delivery.status, "cancelled")
        self.assertEqual(delivery.error_code, "conversation_archived")
        self.assertEqual(self.db.get(ChannelWebhookReceipt, delivery.receipt_id).status, "archived")

    def test_actual_slack_adapter_success_persists_provider_message_id_once(self):
        _run, delivery = self._make_pending_delivery()
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append({
                    "path": self.path,
                    "authorization": self.headers.get("Authorization"),
                    "body": json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                })
                payload = b'{"ok":true,"ts":"1712345678.000100"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()

        from services.channel_outbound_delivery import deliver_channel_outbound
        try:
            with patch("services.adapters.slack.SlackAdapter.API_BASE_URL",
                       f"http://127.0.0.1:{server.server_port}"):
                result = deliver_channel_outbound(delivery.id, self.Session)
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=2)
        self.assertEqual(result, {"status": "sent", "channel_message_id": "1712345678.000100"})
        self.assertEqual(received, [{
            "path": "/chat.postMessage", "authorization": "Bearer test-token", "body": {
            "channel": "C-CHANNEL-48291", "text": "final channel reply",
            },
        }])
        self.db.expire_all()
        saved = self.db.get(ChannelOutboundDelivery, delivery.id)
        self.assertEqual(saved.status, "sent")
        self.assertEqual(saved.attempts, 1)
        self.assertEqual(saved.channel_message_id, "1712345678.000100")
        self.assertEqual(self.db.get(ChannelWebhookReceipt, delivery.receipt_id).status, "completed")
        self.assertEqual(deliver_channel_outbound(delivery.id, self.Session)["status"], "sent")
        self.assertEqual(len(received), 1)

    def test_provider_exception_becomes_unknown_and_is_never_replayed(self):
        _run, delivery = self._make_pending_delivery()
        from services.channel_outbound_delivery import deliver_channel_outbound
        with patch("services.adapters.slack.urllib.request.urlopen",
                   side_effect=TimeoutError("response lost")) as send:
            result = deliver_channel_outbound(delivery.id, self.Session)
            again = deliver_channel_outbound(delivery.id, self.Session)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(again["status"], "unknown")
        self.assertEqual(send.call_count, 1)
        self.db.expire_all()
        saved = self.db.get(ChannelOutboundDelivery, delivery.id)
        self.assertEqual(saved.status, "unknown")
        self.assertEqual(saved.error_code, "provider_outcome_unknown")
        self.assertEqual(self.db.get(ChannelWebhookReceipt, delivery.receipt_id).status,
                         "delivery_unknown")

    def test_inline_and_recovery_worker_race_sends_only_once(self):
        _run, delivery = self._make_pending_delivery()
        entered = threading.Event()
        release = threading.Event()

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"ok":true,"ts":"race-message"}'

        def provider_send(_request, timeout=30):
            entered.set()
            self.assertTrue(release.wait(5))
            return Response()

        from services.channel_outbound_delivery import deliver_channel_outbound
        with patch("services.adapters.slack.urllib.request.urlopen", side_effect=provider_send) as send:
            with ThreadPoolExecutor(max_workers=1) as pool:
                first = pool.submit(deliver_channel_outbound, delivery.id, self.Session)
                self.assertTrue(entered.wait(3), "first delivery did not reach provider boundary")
                second = deliver_channel_outbound(delivery.id, self.Session)
                self.assertEqual(second["status"], "sending")
                release.set()
                self.assertEqual(first.result(timeout=5)["status"], "sent")
        self.assertEqual(send.call_count, 1)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChannelOutboundDelivery, delivery.id).status, "sent")
        self.assertEqual(self.db.get(ChannelWebhookReceipt, delivery.receipt_id).status, "completed")

    def test_expired_sending_delivery_becomes_unknown_without_replay(self):
        _run, delivery = self._make_pending_delivery()
        delivery.status = "sending"
        delivery.owner_token = "expired-worker"
        delivery.lease_expires_at = utcnow() - timedelta(seconds=2)
        self.db.commit()
        from services.channel_outbound_delivery import deliver_one_pending_channel_message
        with patch("services.adapters.slack.urllib.request.urlopen") as send:
            self.assertFalse(deliver_one_pending_channel_message(self.Session))
        self.db.expire_all()
        self.assertEqual(self.db.get(ChannelOutboundDelivery, delivery.id).status, "unknown")
        self.assertEqual(self.db.get(ChannelWebhookReceipt, delivery.receipt_id).status,
                         "delivery_unknown")
        send.assert_not_called()

    def test_route_drift_cancels_delivery_before_provider_call(self):
        _run, delivery = self._make_pending_delivery()
        self.config.credentials_encrypted = encrypt(json.dumps({"bot_token": "rotated-token"}))
        self.db.commit()
        from services.channel_outbound_delivery import deliver_channel_outbound
        with patch("services.adapters.slack.urllib.request.urlopen") as send:
            result = deliver_channel_outbound(delivery.id, self.Session)
        self.assertEqual(result["status"], "cancelled")
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
