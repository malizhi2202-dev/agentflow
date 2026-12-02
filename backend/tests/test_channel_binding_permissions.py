"""Private Agent channel settings and OAuth state transitions on disposable MySQL."""
import os
import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from models.agent import Agent
from models.channel_config import ChannelConfig
from models.channel_outbound_delivery import ChannelOutboundDelivery
from models.channel_webhook_receipt import ChannelWebhookReceipt
from models.chat_run import ChatRun
from models.conversation import Conversation
from models.im_binding import ImBinding
from models.message import Message
from models.user import AppUser
from fastapi.testclient import TestClient
from services.channel_adapter import UniversalMessage
from services.encryption_service import encrypt
from services.oauth_provider import OAuthPollResult, OAuthStartResult
from tests._auth_harness import AuthHarness, PW
from passwords import hash_password
from time_utils import utcnow


class TestChannelBindingPermissions(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"ENCRYPTION_KEY": "test-channel-binding-key"}))
        self.agent = Agent(owner_id="alice", name="Shared", visibility="public",
                           model_provider="openai", model_name="test", api_key_encrypted="")
        self.db.add(self.agent)
        self.db.commit()
        self.base = f"/api/agents/{self.agent.id}/channels"
        self.owner = self.client("alice")
        self.other = self.client("bob")
        self.credentials = {"channel_type": "telegram", "credentials": {"bot_token": "fixture"}}

    def test_only_agent_owner_can_attach_channel_or_probe_existing_binding(self):
        self.assertEqual(self.other.post(self.base, json=self.credentials).status_code, 404)
        cfg = ChannelConfig(agent_id=self.agent.id, owner_id="bob", channel_type="telegram",
                            webhook_uuid=uuid4().hex, credentials_encrypted="fixture")
        self.db.add(cfg)
        self.db.commit()
        detail = f"{self.base}/{cfg.id}"
        self.assertEqual(self.other.put(detail, json={"enabled": True}).status_code, 404)
        self.assertEqual(self.other.post(detail + "/test").status_code, 404)

    def test_disabled_agent_refuses_enabled_config_but_owner_can_disable_it(self):
        cfg = self.owner.post(self.base, json=self.credentials).json()["channel"]
        self.agent.status = "disabled"
        self.db.commit()
        self.assertEqual(self.owner.post(self.base, json=self.credentials).status_code, 409)
        detail = f"{self.base}/{cfg['id']}"
        self.assertEqual(self.owner.put(detail, json={"status": "active"}).status_code, 409)
        disabled = self.owner.put(detail, json={"enabled": False})
        self.assertEqual(disabled.status_code, 200)
        self.assertEqual(disabled.json()["channel"]["status"], "disabled")

    def oauth_provider(self):
        factory = self.enterContext(patch("routes.channel_api._get_oauth_provider"))
        provider = factory.return_value
        provider.start_oauth.return_value = OAuthStartResult("fixture", uuid4().hex, 300)
        provider.poll_oauth.return_value = OAuthPollResult("authorized", {"access_token": "fixture"})
        return provider

    def test_oauth_requires_owned_runnable_target_at_start(self):
        self.oauth_provider()
        url = "/api/channels/feishu/oauth/start"
        self.assertEqual(self.other.post(url, json={"agent_id": self.agent.id}).status_code, 404)
        self.agent.status = "archived"
        self.db.commit()
        self.assertEqual(self.owner.post(url, json={"agent_id": self.agent.id}).status_code, 409)

    def test_oauth_uses_original_user_and_channel_before_polling_or_rate_limiting(self):
        self.oauth_provider()
        start = self.owner.post("/api/channels/feishu/oauth/start", json={"agent_id": self.agent.id})
        self.assertEqual(start.status_code, 200)
        code = start.json()["device_code"]
        valid = "/api/channels/feishu/oauth/poll"
        self.assertEqual(self.other.get(valid, params={"device_code": code}).status_code, 404)
        wrong = "/api/channels/dingtalk/oauth/poll"
        self.assertEqual(self.owner.get(wrong, params={"device_code": code}).status_code, 404)
        result = self.owner.get(valid, params={"device_code": code})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["channel"]["owner_id"], "alice")
        self.assertEqual(self.db.query(ChannelConfig).count(), 1)

    def test_oauth_rechecks_ownership_after_provider_returns(self):
        provider = self.oauth_provider()
        start = self.owner.post("/api/channels/feishu/oauth/start", json={"agent_id": self.agent.id})

        def complete(_code):
            self.agent.owner_id = "bob"
            self.db.commit()
            return OAuthPollResult("authorized", {"access_token": "fixture"})

        provider.poll_oauth.side_effect = complete
        response = self.owner.get("/api/channels/feishu/oauth/poll",
                                  params={"device_code": start.json()["device_code"]})
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.db.query(ChannelConfig).count(), 0)

    def test_scanning_without_target_completes_without_creating_channel(self):
        self.oauth_provider()
        start = self.owner.post("/api/channels/feishu/oauth/start")
        self.assertEqual(start.status_code, 200)
        response = self.owner.get("/api/channels/feishu/oauth/poll",
                                  params={"device_code": start.json()["device_code"]})
        self.assertEqual(response.json()["status"], "authorized")
        self.assertEqual(self.db.query(ChannelConfig).count(), 0)

    def test_probe_discards_result_if_configuration_changes_while_waiting(self):
        cfg = self.owner.post(self.base, json=self.credentials).json()["channel"]
        detail = f"{self.base}/{cfg['id']}"

        def rotate(_credentials):
            row = self.db.get(ChannelConfig, cfg["id"])
            row.credentials_encrypted = "replacement"
            self.db.commit()

        with patch("routes.channel_api._get_adapter") as adapter:
            adapter.return_value.check_connection.side_effect = rotate
            adapter.return_value.get_channel_info.return_value.channel_type = "telegram"
            adapter.return_value.get_channel_info.return_value.display_name = "Telegram"
            adapter.return_value.get_channel_info.return_value.icon = ""
            response = self.owner.post(detail + "/test")
        self.assertEqual(response.status_code, 409)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChannelConfig, cfg["id"]).status, "draft")

    def test_callback_ignores_disabled_and_stale_bindings(self):
        cfg = ChannelConfig(agent_id=self.agent.id, owner_id="alice", channel_type="telegram",
                            webhook_uuid=uuid4().hex, credentials_encrypted=encrypt(json.dumps({
                                "bot_token": "fixture", "webhook_secret": "secret-token",
                            })),
                            status="active", enabled=False)
        self.db.add(cfg)
        self.db.commit()
        callback = f"/api/channels/telegram/callback/{cfg.webhook_uuid}"
        self.assertEqual(self.owner.post(callback, json={}).status_code, 404)
        cfg.enabled = True
        self.agent.owner_id = "bob"
        self.db.commit()
        self.assertEqual(self.owner.post(callback, json={}).status_code, 404)

    def test_callback_requires_a_provider_signature_even_for_a_logged_in_user(self):
        cfg = ChannelConfig(agent_id=self.agent.id, owner_id="alice", channel_type="telegram",
                            webhook_uuid=uuid4().hex, credentials_encrypted="fixture",
                            status="active", enabled=True)
        self.db.add(cfg)
        self.db.commit()
        callback = f"/api/channels/telegram/callback/{cfg.webhook_uuid}"
        with patch("routes.channel_api.decrypt", return_value='{"bot_token":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message") as send_message:
            adapter.return_value.validate_request.return_value = False
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="read private context", sender_id="external-1", conversation_id="chat-1",
            )
            send_message.return_value = {"agent_message": {"content": "private output"}}
            response = self.other.post(callback, json={"message": {"text": "read private context"}})

        self.assertEqual(response.status_code, 401, response.text)
        send_message.assert_not_called()

    def test_slack_url_verification_returns_signed_challenge_without_receipt(self):
        cfg, callback = self._active_channel()
        payload = {"type": "url_verification", "challenge": "slack-challenge"}
        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message") as send_message:
            adapter.return_value.validate_request.return_value = True
            response = TestClient(self._app, client=("127.0.0.1", 50000)).post(callback, json=payload)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"challenge": "slack-challenge"})
        self.assertEqual(self.db.query(ChannelWebhookReceipt).filter_by(
            channel_config_id=cfg.id,
        ).count(), 0)
        send_message.assert_not_called()

    def _active_channel(self):
        cfg = ChannelConfig(agent_id=self.agent.id, owner_id="alice", channel_type="slack",
                            webhook_uuid=uuid4().hex,
                            credentials_encrypted=encrypt(json.dumps({
                                "bot_token": "fixture", "signing_secret": "fixture",
                            })),
                            status="active", enabled=True)
        self.db.add_all([
            cfg,
            AppUser(id="alice", name="Alice", role="member", active=True),
            AppUser(id="bob", name="Bob", role="member", active=True),
        ])
        self.db.commit()
        return cfg, f"/api/channels/slack/callback/{cfg.webhook_uuid}"

    def _complete_mock_callback_run(self, kwargs, reply="reply"):
        run = self.db.query(ChatRun).filter_by(
            conversation_id=kwargs["conversation_id"],
        ).order_by(ChatRun.id.desc()).first()
        answer = self.db.get(Message, run.agent_message_id)
        answer.status = "done"
        answer.content = reply
        run.status = "done"
        run.lease_owner = None
        run.lease_expires_at = None
        run.finished_at = utcnow()
        from services.channel_outbound_delivery import activate_channel_delivery
        activate_channel_delivery(self.db, run, answer, "done")
        self.db.commit()

    def test_unknown_signed_sender_is_pending_and_never_calls_agent(self):
        cfg, callback = self._active_channel()
        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message") as send_message:
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            client = TestClient(self._app, client=("127.0.0.1", 50000))
            response = client.post(callback, json={"event_id": "slack-event-pending"})
            duplicate = client.post(callback, json={"event_id": "slack-event-pending"})

        self.assertEqual(response.status_code, 202, response.text)
        self.assertIn(duplicate.status_code, (200, 202), duplicate.text)
        self.assertTrue(duplicate.json()["duplicate"])
        send_message.assert_not_called()
        binding = self.db.query(ImBinding).filter_by(
            workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
        ).one()
        self.assertEqual(binding.status, "pending")

    def test_bound_non_owner_sender_is_rejected_without_creating_conversation(self):
        cfg, callback = self._active_channel()
        self.agent.visibility = "public"
        binding = ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                            external_tenant="", user_id="bob", status="bound")
        self.db.add(binding)
        self.db.commit()
        calls = []

        def record_send(**kwargs):
            calls.append(kwargs)
            self._complete_mock_callback_run(kwargs)
            return {"agent_message": {"content": "reply"}}

        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message", side_effect=record_send):
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            adapter.return_value.send_message.return_value = "sent"
            client = TestClient(self._app, client=("127.0.0.1", 50000))
            first = client.post(callback, json={"event_id": "slack-event-first"})
            second = client.post(callback, json={"event_id": "slack-event-second"})

        self.assertEqual(first.status_code, 403, first.text)
        self.assertEqual(second.status_code, 403, second.text)
        self.assertEqual(len(calls), 0)
        self.assertEqual(self.db.query(Conversation).filter_by(channel_type="slack").count(), 0)

    def test_duplicate_provider_event_is_acknowledged_without_running_agent_twice(self):
        cfg, callback = self._active_channel()
        binding = ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                            external_tenant="", user_id="alice", status="bound")
        self.db.add(binding)
        self.db.commit()
        calls = []

        def record_send(**kwargs):
            calls.append(kwargs)
            return {"agent_message": {"content": "reply"}}

        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message", side_effect=record_send):
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            adapter.return_value.send_message.return_value = "sent"
            client = TestClient(self._app, client=("127.0.0.1", 50000))
            first = client.post(callback, json={"event_id": "slack-event-123"})
            repeated = client.post(callback, json={"event_id": "slack-event-123"})

        self.assertEqual(first.status_code, 200, first.text)
        self.assertIn(repeated.status_code, (200, 202), repeated.text)
        self.assertEqual(len(calls), 1)

    def test_offline_callback_persists_one_encrypted_outbound_target_with_run(self):
        from services.encryption_service import decrypt

        cfg, callback = self._active_channel()
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              external_tenant="", user_id="alice", status="bound"))
        self.db.commit()
        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("services.chat_queue.runtime_is_offline", return_value=True):
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="C-PRIVATE-314159",
            )
            response = TestClient(self._app, client=("127.0.0.1", 50000)).post(
                callback, json={"event_id": "slack-event-offline-outbound"},
            )

        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(self.db.query(ChannelOutboundDelivery).count(), 1)
        delivery = self.db.query(ChannelOutboundDelivery).first()
        self.assertIsNotNone(delivery)
        run = self.db.query(ChatRun).filter_by(
            channel_callback_receipt_id=delivery.receipt_id,
        ).one()
        self.assertEqual(delivery.chat_run_id, run.id)
        self.assertEqual(delivery.agent_message_id, run.agent_message_id)
        self.assertEqual(delivery.channel_type, "slack")
        self.assertEqual(delivery.status, "waiting_for_run")
        self.assertNotIn("C-PRIVATE-314159", delivery.target_ciphertext)
        self.assertEqual(decrypt(delivery.target_ciphertext), "C-PRIVATE-314159")

        from services.chat_queue import consume_one_queued_chat
        with patch("services.chat_service._generate", return_value=("worker reply", {})) as generate:
            self.assertTrue(consume_one_queued_chat(self.Session))
        self.assertEqual(generate.call_count, 1)
        self.db.expire_all()
        self.assertEqual(self.db.get(ChatRun, run.id).status, "done")
        self.assertEqual(self.db.get(ChannelOutboundDelivery, delivery.id).status, "pending")

        from services.channel_outbound_delivery import deliver_one_pending_channel_message
        with patch("services.adapters.slack.SlackAdapter.send_message",
                   return_value="worker-channel-message") as provider_send:
            self.assertTrue(deliver_one_pending_channel_message(self.Session))
        provider_send.assert_called_once()
        self.db.expire_all()
        self.assertEqual(self.db.get(ChannelOutboundDelivery, delivery.id).status, "sent")
        self.assertEqual(self.db.get(ChannelOutboundDelivery, delivery.id).channel_message_id,
                         "worker-channel-message")
        self.assertEqual(self.db.get(ChannelWebhookReceipt, delivery.receipt_id).status, "completed")

        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as duplicate_adapter:
            duplicate_adapter.return_value.validate_request.return_value = True
            duplicate_adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="C-PRIVATE-314159",
            )
            duplicate = TestClient(self._app, client=("127.0.0.1", 50000)).post(
                callback, json={"event_id": "slack-event-offline-outbound"},
            )
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        self.assertTrue(duplicate.json()["duplicate"])
        self.assertEqual(self.db.query(ChatRun).filter_by(
            channel_callback_receipt_id=delivery.receipt_id).count(), 1)
        self.assertEqual(generate.call_count, 1)
        provider_send.assert_called_once()

    def test_expired_unadmitted_receipt_claim_is_reclaimed_and_runs_once(self):
        import hashlib

        cfg, callback = self._active_channel()
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              external_tenant="", user_id="alice", status="bound"))
        event_id = "slack-event-stuck-processing"
        self.db.add(ChannelWebhookReceipt(
            channel_config_id=cfg.id,
            event_fingerprint=hashlib.sha256(event_id.encode()).hexdigest(),
            status="processing",
            owner_token="stale-owner-token",
            lease_expires_at=utcnow() - timedelta(hours=1),
        ))
        self.db.commit()
        calls = []
        def record_send(**kwargs):
            calls.append(kwargs)
            self._complete_mock_callback_run(kwargs)
            return {"agent_message": {"content": "reply"}}

        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message", side_effect=record_send):
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            adapter.return_value.send_message.return_value = "sent"
            response = TestClient(self._app, client=("127.0.0.1", 50000)).post(
                callback, json={"event_id": event_id},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("duplicate", response.json())
        self.assertEqual(len(calls), 1)
        receipt = self.db.query(ChannelWebhookReceipt).filter_by(channel_config_id=cfg.id).one()
        self.assertEqual(receipt.status, "completed")
        self.assertIsNone(receipt.owner_token)

    def test_stale_claim_fences_old_admission_and_atomically_links_one_run(self):
        from routes.channel_api import _reserve_callback_receipt
        from models.channel_webhook_receipt import CallbackReceiptClaimLost
        from services.chat_service import chat_service

        cfg, _ = self._active_channel()
        conversation = Conversation(agent_id=self.agent.id, owner_id="alice", channel_type="slack",
                                    channel_conversation_id="external:claim-fence")
        self.db.add(conversation)
        self.db.commit()
        first, is_new = _reserve_callback_receipt(self.db, cfg, "slack-event-claim-fence")
        self.assertTrue(is_new)
        old_token = first.owner_token
        first.lease_expires_at = utcnow() - timedelta(seconds=1)
        self.db.commit()
        reclaimed, did_reclaim = _reserve_callback_receipt(self.db, cfg, "slack-event-claim-fence")
        self.assertTrue(did_reclaim)
        self.assertNotEqual(reclaimed.owner_token, old_token)

        with self.assertRaises(CallbackReceiptClaimLost):
            chat_service.admit_channel_callback(
                agent_id=self.agent.id, content="hello", owner_id="alice", db=self.db,
                conversation_id=conversation.id, receipt_id=first.id, claim_token=old_token,
                channel_type="slack", target_conversation_id="room-1",
            )
        self.assertEqual(self.db.query(Message).count(), 0)
        self.assertEqual(self.db.query(ChatRun).count(), 0)

        run, user_message, agent_message = chat_service.admit_channel_callback(
            agent_id=self.agent.id, content="hello", owner_id="alice", db=self.db,
            conversation_id=conversation.id, receipt_id=reclaimed.id,
            claim_token=reclaimed.owner_token,
            channel_type="slack", target_conversation_id="room-1",
        )
        self.assertEqual(run.channel_callback_receipt_id, reclaimed.id)
        self.assertEqual(run.user_message_id, user_message.id)
        self.assertEqual(run.agent_message_id, agent_message.id)
        self.assertEqual(reclaimed.status, "admitted")
        self.assertEqual(self.db.query(ChatRun).count(), 1)
        self.assertEqual(self.db.query(Message).count(), 2)

    def test_crash_after_receipt_commit_before_message_persistence_stays_fail_closed(self):
        cfg, callback = self._active_channel()
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              external_tenant="", user_id="alice", status="bound"))
        self.db.commit()
        event_id = "slack-event-crash-before-persist"
        client = TestClient(self._app, client=("127.0.0.1", 50000))
        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api._resolve_channel_binding",
                   side_effect=RuntimeError("simulated crash after receipt commit")), \
             patch("routes.channel_api.chat_service.send_message") as send_message:
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            with self.assertRaisesRegex(RuntimeError, "after receipt commit"):
                client.post(callback, json={"event_id": event_id})

            receipt = self.db.query(ChannelWebhookReceipt).filter_by(
                channel_config_id=cfg.id,
            ).one()
            # Simulate a pre-fencing receipt upgraded from the legacy schema;
            # no lease/token means we cannot prove it was never admitted.
            receipt.updated_at = utcnow() - timedelta(hours=1)
            receipt.owner_token = None
            receipt.lease_expires_at = None
            self.db.commit()
            retry = client.post(callback, json={"event_id": event_id})

        self.assertEqual(retry.status_code, 202, retry.text)
        self.assertTrue(retry.json()["duplicate"])
        self.assertEqual(retry.json()["status"], "processing")
        self.assertEqual(self.db.query(Message).count(), 0)
        send_message.assert_not_called()

    def test_crash_after_admission_keeps_one_linked_run_and_retry_does_not_reinvoke_agent(self):
        cfg, callback = self._active_channel()
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              external_tenant="", user_id="alice", status="bound"))
        self.db.commit()
        event_id = "slack-event-crash-after-admission"
        calls = []

        def crash_after_admission(**kwargs):
            calls.append(kwargs)
            raise RuntimeError("simulated interruption after durable admission")

        client = TestClient(self._app, client=("127.0.0.1", 50000))
        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message", side_effect=crash_after_admission):
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            interrupted = client.post(callback, json={"event_id": event_id})
            retry = client.post(callback, json={"event_id": event_id})

        self.assertEqual(interrupted.status_code, 500, interrupted.text)
        receipt = self.db.query(ChannelWebhookReceipt).filter_by(
            channel_config_id=cfg.id,
        ).one()
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertTrue(retry.json()["duplicate"])
        self.assertEqual(receipt.status, "failed")
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.db.query(ChatRun).count(), 1)
        self.assertEqual(self.db.query(ChatRun).one().channel_callback_receipt_id, receipt.id)
        self.assertEqual(self.db.query(Message).count(), 2)

    def test_concurrent_duplicate_provider_event_calls_agent_once(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor

        cfg, callback = self._active_channel()
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              external_tenant="", user_id="alice", status="bound"))
        self.db.commit()
        entered = threading.Event()
        release = threading.Event()
        calls = []
        calls_lock = threading.Lock()

        def record_send(**kwargs):
            with calls_lock:
                calls.append(kwargs)
                ordinal = len(calls)
            if ordinal == 1:
                entered.set()
                release.wait(5)
            return {"agent_message": {"content": "reply"}}

        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message", side_effect=record_send):
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            adapter.return_value.send_message.return_value = "sent"
            first_client = TestClient(self._app, client=("127.0.0.1", 50000))
            duplicate_client = TestClient(self._app, client=("127.0.0.1", 50001))
            with ThreadPoolExecutor(max_workers=1) as pool:
                first_future = pool.submit(
                    first_client.post, callback, json={"event_id": "slack-event-race"},
                )
                self.assertTrue(entered.wait(3), "first callback did not reach ChatService")
                duplicate = duplicate_client.post(callback, json={"event_id": "slack-event-race"})
                release.set()
                first = first_future.result(timeout=5)

        self.assertEqual(first.status_code, 200, first.text)
        self.assertIn(duplicate.status_code, (200, 202), duplicate.text)
        self.assertEqual(len(calls), 1)

    def test_concurrent_distinct_events_share_one_external_conversation(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from sqlalchemy.orm import Query

        cfg, callback = self._active_channel()
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              external_tenant="", user_id="alice", status="bound"))
        self.db.commit()
        same_key_reads = threading.Barrier(2)
        original_first = Query.first
        calls = []
        calls_lock = threading.Lock()

        def wait_for_both_missing_rows(query):
            row = original_first(query)
            is_conversation_lookup = (
                query.column_descriptions
                and query.column_descriptions[0].get("entity") is Conversation
                and "channel_conversation_id" in str(query.statement)
            )
            if row is None and is_conversation_lookup:
                same_key_reads.wait(timeout=5)
            return row

        def record_send(**kwargs):
            with calls_lock:
                calls.append(kwargs)
            return {"agent_message": {"content": "reply"}}

        with patch.object(Query, "first", wait_for_both_missing_rows), \
             patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message", side_effect=record_send):
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            adapter.return_value.send_message.return_value = "sent"
            clients = [
                TestClient(self._app, client=("127.0.0.1", 50000)),
                TestClient(self._app, client=("127.0.0.1", 50001)),
            ]
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(
                    lambda pair: pair[0].post(callback, json={"event_id": pair[1]}),
                    zip(clients, ("slack-event-distinct-1", "slack-event-distinct-2")),
                ))

        self.assertEqual([response.status_code for response in responses], [200, 200],
                         [response.text for response in responses])
        self.assertEqual(len(calls), 2)
        self.assertEqual(len({call["conversation_id"] for call in calls}), 1)
        conversation = self.db.query(Conversation).filter_by(
            agent_id=self.agent.id, owner_id="alice", channel_type="slack",
        ).all()
        self.assertEqual(len(conversation), 1)

    def test_archiving_channel_conversation_unbinds_it_and_next_event_starts_fresh_session(self):
        cfg, callback = self._active_channel()
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              user_id="alice", status="bound"))
        self.db.commit()
        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message") as send_message:
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="first", sender_id="external-1", conversation_id="room-1",
            )
            adapter.return_value.send_message.return_value = "sent"

            def finish_admitted_run(**kwargs):
                run = self.db.query(ChatRun).filter_by(conversation_id=kwargs["conversation_id"]).order_by(
                    ChatRun.id.desc()).first()
                run.status = "done"
                run.lease_owner = None
                run.lease_expires_at = None
                run.finished_at = utcnow()
                self.db.commit()
                return {"agent_message": {"content": "reply"}}

            send_message.side_effect = finish_admitted_run
            first = self.owner.post(callback, json={"event_id": "slack-archive-first"})
            self.assertEqual(first.status_code, 200, first.text)
            old = self.db.query(Conversation).filter_by(
                owner_id="alice", channel_type="slack",
            ).one()

            archived = self.owner.put(
                f"/api/chat/conversations/{old.id}/archive", json={"archived": True},
            )
            self.assertEqual(archived.status_code, 200, archived.text)
            self.assertIsNotNone(archived.json()["archived_at"])
            self.assertIsNone(archived.json()["channel_conversation_id"])

            restored = self.owner.put(
                f"/api/chat/conversations/{old.id}/archive", json={"archived": False},
            )
            self.assertEqual(restored.status_code, 200, restored.text)
            self.assertIsNone(restored.json()["channel_conversation_id"])

            second = self.owner.post(callback, json={"event_id": "slack-archive-second"})

        self.assertEqual(second.status_code, 200, second.text)
        self.db.expire_all()
        rows = self.db.query(Conversation).filter_by(
            owner_id="alice", channel_type="slack",
        ).order_by(Conversation.id).all()
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0].id, rows[1].id)
        self.assertIsNone(rows[0].channel_conversation_id)
        self.assertIsNotNone(rows[1].channel_conversation_id)

    def test_archiving_during_channel_generation_suppresses_outbound_reply(self):
        cfg, callback = self._active_channel()
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              user_id="alice", status="bound"))
        self.db.commit()
        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message") as send_message:
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="room-1",
            )

            def finish_after_archive(**kwargs):
                run = self.db.query(ChatRun).filter_by(
                    conversation_id=kwargs["conversation_id"],
                ).one()
                run.status = "done"
                run.lease_owner = None
                run.lease_expires_at = None
                run.finished_at = utcnow()
                self.db.commit()
                response = self.owner.put(
                    f"/api/chat/conversations/{kwargs['conversation_id']}/archive",
                    json={"archived": True},
                )
                self.assertEqual(response.status_code, 200, response.text)
                return {"agent_message": {"content": "late reply"}}

            send_message.side_effect = finish_after_archive
            response = self.owner.post(callback, json={"event_id": "slack-archive-inflight"})

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json().get("status"), "archived")
        adapter.return_value.send_message.assert_not_called()
        self.db.expire_all()
        old = self.db.query(Conversation).filter_by(
            owner_id="alice", channel_type="slack",
        ).one()
        self.assertIsNotNone(old.archived_at)
        receipt = self.db.query(ChannelWebhookReceipt).filter_by(
            channel_config_id=cfg.id,
        ).one()
        self.assertEqual(receipt.status, "archived")

    def test_binding_management_is_config_owner_scoped_and_only_active_users_bind(self):
        cfg, _callback = self._active_channel()
        pending = ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-2",
                            status="pending")
        self.db.add(pending)
        self.db.commit()
        base = f"{self.base}/{cfg.id}/bindings"

        self.assertEqual(self.other.get(base).status_code, 404)
        listing = self.owner.get(base)
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertEqual(listing.json()[0]["status"], "pending")
        rejected = self.owner.put(f"{base}/{pending.id}", json={"user_id": "missing"})
        self.assertEqual(rejected.status_code, 409)
        bound = self.owner.put(f"{base}/{pending.id}", json={"user_id": "alice"})
        self.assertEqual(bound.status_code, 200, bound.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(ImBinding, pending.id).status, "bound")

        revoked = self.owner.delete(f"{base}/{pending.id}")
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(ImBinding, pending.id).status, "revoked")

    def test_binding_targets_only_expose_config_owner_across_agent_visibility_changes(self):
        cfg, _callback = self._active_channel()
        self.db.add_all([
            AppUser(id="root", name="Root Admin", role="admin", active=True),
            AppUser(id="inactive", name="Inactive", role="member", active=False),
        ])
        self.db.commit()
        url = f"{self.base}/{cfg.id}/binding-targets"

        public_targets = self.owner.get(url)
        self.assertEqual(public_targets.status_code, 200, public_targets.text)
        public_rows = public_targets.json()["users"]
        self.assertEqual({row["id"] for row in public_rows}, {"alice"})
        self.assertNotIn("inactive", {row["id"] for row in public_rows})
        self.assertNotIn("bob", {row["id"] for row in public_rows})
        self.assertNotIn("root", {row["id"] for row in public_rows})
        self.assertTrue(all(set(row) == {"id", "name"} for row in public_rows))
        self.assertEqual(self.other.get(url).status_code, 404)

        self.agent.visibility = "private"
        self.db.commit()
        private_targets = self.owner.get(url)
        self.assertEqual(private_targets.status_code, 200, private_targets.text)
        self.assertEqual({row["id"] for row in private_targets.json()["users"]}, {"alice"})

    def test_non_admin_channel_owner_cannot_bind_external_identity_to_admin_or_other_user(self):
        cfg, _callback = self._active_channel()
        self.db.add(AppUser(id="root", name="Root Admin", role="admin", active=True))
        pending = ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-escalation",
                            status="pending")
        self.db.add(pending)
        self.db.commit()
        endpoint = f"{self.base}/{cfg.id}/bindings/{pending.id}"

        for target_id in ("root", "bob"):
            response = self.owner.put(endpoint, json={"user_id": target_id})
            self.assertEqual(response.status_code, 409, response.text)

        self.db.expire_all()
        unchanged = self.db.get(ImBinding, pending.id)
        self.assertEqual(unchanged.status, "pending")
        self.assertEqual(unchanged.user_id, "")

    def test_historical_non_owner_bindings_are_rejected_by_channel_callback(self):
        cfg, callback = self._active_channel()
        self.db.add(AppUser(id="root", name="Root Admin", role="admin", active=True))
        self.db.add_all([
            ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="old-admin-binding",
                      user_id="root", status="bound"),
            ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="old-bob-binding",
                      user_id="bob", status="bound"),
        ])
        self.db.commit()

        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message") as send_message:
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.side_effect = [
                UniversalMessage(content="do privileged action", sender_id="old-admin-binding", conversation_id="chat-1"),
                UniversalMessage(content="impersonate another user", sender_id="old-bob-binding", conversation_id="chat-2"),
            ]
            client = TestClient(self._app, client=("127.0.0.1", 50000))
            admin_binding_response = client.post(
                callback, json={"event_id": "historical-admin-binding-event"},
            )
            bob_binding_response = client.post(
                callback, json={"event_id": "historical-bob-binding-event"},
            )

        self.assertEqual(admin_binding_response.status_code, 403, admin_binding_response.text)
        self.assertEqual(bob_binding_response.status_code, 403, bob_binding_response.text)
        send_message.assert_not_called()

    def test_admin_channel_owner_targets_are_also_limited_to_self(self):
        admin_agent = Agent(owner_id="root", name="Admin Agent", visibility="public",
                            model_provider="openai", model_name="test", api_key_encrypted="")
        self.db.add_all([
            AppUser(id="root", name="Root Admin", role="admin", password_hash=hash_password(PW), active=True),
            AppUser(id="alice", name="Alice", role="member", active=True),
            AppUser(id="bob", name="Bob", role="member", active=True),
            admin_agent,
        ])
        self.db.commit()
        cfg = ChannelConfig(agent_id=admin_agent.id, owner_id="root", channel_type="slack",
                            webhook_uuid=uuid4().hex, credentials_encrypted="fixture")
        self.db.add(cfg)
        self.db.commit()
        pending = ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="admin-owned-sender",
                            status="pending")
        self.db.add(pending)
        self.db.commit()

        root_client = self.client("root")
        response = root_client.get(
            f"/api/agents/{admin_agent.id}/channels/{cfg.id}/binding-targets",
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual({row["id"] for row in response.json()["users"]}, {"root"})
        refused = root_client.put(
            f"/api/agents/{admin_agent.id}/channels/{cfg.id}/bindings/{pending.id}",
            json={"user_id": "alice"},
        )
        self.assertEqual(refused.status_code, 409, refused.text)

    def test_binding_listing_marks_inactive_and_historically_unauthorized_targets_unavailable(self):
        cfg, _callback = self._active_channel()
        self.db.add(AppUser(id="root", name="Root Admin", role="admin", active=True))
        owner_binding = ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="owned-sender",
                                  user_id="alice", status="bound")
        legacy_binding = ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="legacy-bob",
                                   user_id="bob", status="bound")
        self.db.add_all([owner_binding, legacy_binding])
        self.db.commit()
        url = f"{self.base}/{cfg.id}/bindings"

        rows = {row["external_user_id"]: row for row in self.owner.get(url).json()}
        self.assertTrue(rows["owned-sender"]["target_available"])
        self.assertFalse(rows["legacy-bob"]["target_available"])

        # Visibility changes must be re-evaluated; the owner remains authorized,
        # while legacy mappings to anyone else remain unavailable.
        self.agent.visibility = "private"
        self.db.commit()
        rows = {row["external_user_id"]: row for row in self.owner.get(url).json()}
        self.assertTrue(rows["owned-sender"]["target_available"])
        self.assertFalse(rows["legacy-bob"]["target_available"])

        self.db.query(AppUser).filter_by(id="alice").update({"active": False})
        self.db.commit()
        from types import SimpleNamespace
        from routes.channel_api import list_channel_bindings

        request = SimpleNamespace(state=SimpleNamespace(user={"id": "alice"}))
        rows = {row["external_user_id"]: row for row in list_channel_bindings(
            self.agent.id, cfg.id, request, self.db,
        )}
        self.assertFalse(rows["owned-sender"]["target_available"])
        self.assertFalse(rows["legacy-bob"]["target_available"])

    def test_binding_target_endpoint_returns_empty_for_no_active_users_without_leaking(self):
        cfg, _callback = self._active_channel()
        self.db.query(AppUser).delete(synchronize_session=False)
        self.db.commit()
        response = self.owner.get(f"{self.base}/{cfg.id}/binding-targets")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"users": []})

    def test_callback_credential_updates_merge_without_reading_back_secrets_and_require_retest(self):
        from services.encryption_service import decrypt

        cfg = self.owner.post(self.base, json={
            "channel_type": "feishu",
            "credentials": {"app_id": "app-1", "app_secret": "secret-1",
                            "encrypt_key": "old-encrypt", "verification_token": "old-verify"},
        }).json()["channel"]
        self.owner.put(f"{self.base}/{cfg['id']}", json={"status": "active"})

        updated = self.owner.put(f"{self.base}/{cfg['id']}", json={
            "credential_updates": {"verification_token": "new-verify"},
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        public_channel = updated.json()["channel"]
        self.assertEqual(public_channel["status"], "draft")
        self.assertEqual(public_channel["credentials_encrypted"], "***")
        self.db.expire_all()
        saved = self.db.get(ChannelConfig, cfg["id"])
        credentials = json.loads(decrypt(saved.credentials_encrypted))
        self.assertEqual(credentials, {
            "app_id": "app-1", "app_secret": "secret-1",
            "encrypt_key": "old-encrypt", "verification_token": "new-verify",
        })

    def test_callback_credential_updates_reject_unknown_empty_and_non_owner_changes(self):
        from services.encryption_service import decrypt

        cfg = self.owner.post(self.base, json={
            "channel_type": "telegram",
            "credentials": {"bot_token": "token-1", "webhook_secret": "old-secret"},
        }).json()["channel"]
        endpoint = f"{self.base}/{cfg['id']}"

        self.assertEqual(self.other.put(endpoint, json={
            "credential_updates": {"webhook_secret": "new-secret"},
        }).status_code, 404)
        unknown = self.owner.put(endpoint, json={
            "credential_updates": {"bot_token": "replacement-token"},
        })
        self.assertEqual(unknown.status_code, 400, unknown.text)
        empty = self.owner.put(endpoint, json={
            "credential_updates": {"webhook_secret": "  "},
        })
        self.assertEqual(empty.status_code, 400, empty.text)
        self.db.expire_all()
        saved = self.db.get(ChannelConfig, cfg["id"])
        credentials = json.loads(decrypt(saved.credentials_encrypted))
        self.assertEqual(credentials["webhook_secret"], "old-secret")

    def test_telegram_update_id_receipt_deduplicates_authenticated_webhook(self):
        cfg = ChannelConfig(agent_id=self.agent.id, owner_id="alice", channel_type="telegram",
                            webhook_uuid=uuid4().hex, credentials_encrypted=encrypt(json.dumps({
                                "bot_token": "fixture", "webhook_secret": "secret-token",
                            })),
                            status="active", enabled=True)
        self.db.add(cfg)
        self.db.commit()
        self.db.add_all([
            AppUser(id="alice", name="Alice", role="member", active=True),
            AppUser(id="bob", name="Bob", role="member", active=True),
            ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="42",
                      external_tenant="", user_id="alice", status="bound"),
        ])
        self.db.commit()
        calls = []

        def record_send(**kwargs):
            calls.append(kwargs)
            self._complete_mock_callback_run(kwargs)
            return {"agent_message": {"content": "reply"}}

        with patch("routes.channel_api.decrypt", return_value='{"bot_token":"fixture","webhook_secret":"secret-token"}'):
            with patch("routes.channel_api.chat_service.send_message", side_effect=record_send), \
                 patch("services.adapters.telegram.TelegramAdapter.send_message", return_value="sent"), \
                 patch("services.adapters.telegram.TelegramAdapter.update_message", return_value=True):
                client = TestClient(self._app, client=("127.0.0.1", 50000))
                payload = {"update_id": 88001, "message": {
                    "from": {"id": 42}, "chat": {"id": 9}, "text": "hi",
                }}
                headers = {"x-telegram-bot-api-secret-token": "secret-token"}
                callback = f"/api/channels/telegram/callback/{cfg.webhook_uuid}"
                response = client.post(callback, json=payload, headers=headers)
                duplicate = client.post(callback, json=payload, headers=headers)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        self.assertTrue(duplicate.json()["duplicate"])
        self.assertEqual(len(calls), 1)
        receipt = self.db.query(ChannelWebhookReceipt).filter_by(
            channel_config_id=cfg.id,
        ).one()
        self.assertEqual(receipt.status, "completed")
        self.assertNotIn("88001", receipt.event_fingerprint)

    def test_telegram_callback_requires_valid_secret_and_update_id(self):
        cfg = ChannelConfig(agent_id=self.agent.id, owner_id="alice", channel_type="telegram",
                            webhook_uuid=uuid4().hex, credentials_encrypted="fixture",
                            status="active", enabled=True)
        self.db.add(cfg)
        self.db.commit()
        payload = {"update_id": 88002, "message": {
            "from": {"id": 42}, "chat": {"id": 9}, "text": "hi",
        }}
        callback = f"/api/channels/telegram/callback/{cfg.webhook_uuid}"
        client = TestClient(self._app, client=("127.0.0.1", 50000))
        with patch("routes.channel_api.decrypt", return_value='{"webhook_secret":"secret-token"}'):
            missing_secret = client.post(callback, json=payload)
            missing_id = client.post(
                callback, json={"message": payload["message"]},
                headers={"x-telegram-bot-api-secret-token": "secret-token"},
            )
        self.assertEqual(missing_secret.status_code, 401, missing_secret.text)
        self.assertEqual(missing_id.status_code, 400, missing_id.text)
        self.assertEqual(self.db.query(ChannelWebhookReceipt).count(), 0)

    def test_bound_user_cannot_use_another_owners_private_agent(self):
        cfg, callback = self._active_channel()
        self.agent.visibility = "private"
        self.db.add(ImBinding(workspace_id=f"channel:{cfg.id}", external_user_id="external-1",
                              external_tenant="", user_id="bob", status="bound"))
        self.db.commit()
        with patch("routes.channel_api.decrypt", return_value='{"signing_secret":"fixture"}'), \
             patch("routes.channel_api._get_adapter") as adapter, \
             patch("routes.channel_api.chat_service.send_message") as send_message:
            adapter.return_value.validate_request.return_value = True
            adapter.return_value.parse_message.return_value = UniversalMessage(
                content="hello", sender_id="external-1", conversation_id="chat-1",
            )
            response = TestClient(self._app, client=("127.0.0.1", 50000)).post(
                callback, json={"event_id": "slack-event-private"})

        self.assertEqual(response.status_code, 403, response.text)
        send_message.assert_not_called()
