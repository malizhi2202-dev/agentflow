import json
import os
import unittest
from unittest.mock import patch

from models.agent import Agent
from models.user import AppUser
from models.channel_config import ChannelConfig
from models.channel_outbound_delivery import ChannelOutboundDelivery
from models.chat_run import ChatRun
from models.im_binding import ImBinding
from services.adapters.wechat import BASE, WeChatAdapter, origin
from services.channel_adapter import UniversalMessage
from services.encryption_service import decrypt
from services.wechat_poll import _accept, _cursor
from tests._auth_harness import AuthHarness


class TestWechat(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    @patch("services.adapters.wechat.HTTPSConnection")
    @patch("services.adapters.wechat.httpx.post")
    def test_bind_receive_and_reply(self, post, connection):
        self.enterContext(patch.dict(os.environ, {"ENCRYPTION_KEY": "wechat-test-only"}))
        agent = Agent(owner_id="alice", name="Test", visibility="public",
                      model_provider="openai", model_name="test", api_key_encrypted="")
        self.db.add(agent)
        self.db.commit()
        client = self.client("alice")
        other = self.client("bob")
        self.db.add(AppUser(id="bob", name="Bob", role="member", active=True))
        self.db.add(AppUser(id="alice", name="Alice", role="member", active=True))
        self.db.commit()
        api = "/api/channels/wechat/oauth/"
        base = f"/api/agents/{agent.id}/channels"
        self.assertEqual(client.post(base, json={"channel_type": "wechat", "credentials": {}}).status_code, 400)
        post.return_value.json.return_value = {"qrcode": "secret-ticket", "qrcode_img_content": "public-qr"}
        start = client.post(api + "start", json={"agent_id": agent.id})
        self.assertNotIn("secret-ticket", start.text)
        code = start.json()["device_code"]
        pin = {"device_code": code, "verify_code": "001234"}
        self.assertEqual(other.post(api + "verify", json=pin).status_code, 404)
        res = connection.return_value.getresponse.return_value
        res.status = 200
        res.read.return_value = b'{"status":"need_verifycode"}'
        asked = client.get(api + "poll", params={"device_code": code})
        self.assertEqual(asked.json()["status"], "need_verifycode")
        from routes.channel_api import _oauth_states
        _oauth_states[code]["last_poll"] -= 2
        res.read.return_value = json.dumps(dict(status="confirmed", bot_token="private-token",
                                                 ilink_bot_id="bot", ilink_user_id="wx", baseurl=BASE))
        result = client.post(api + "verify", json=pin)
        self.assertNotIn("private-token", result.text)
        self.assertEqual(result.json()["status"], "authorized")
        cfg = self.db.query(ChannelConfig).one()
        key = f"wechat:{cfg.id}"
        encrypted = cfg.credentials_encrypted
        raw = dict(from_user_id="wx", message_type=1, message_id=123, context_token="ctx",
                   item_list=[{"type": 1, "text_item": {"text": "hello"}}])
        _accept(cfg.id, encrypted, key, "", {"msgs": [dict(raw, from_user_id="other"), raw],
                                              "get_updates_buf": "one"})
        self.assertEqual(_cursor(key), "one")
        self.assertEqual(self.db.query(ChatRun).count(), 0)
        binding = self.db.query(ImBinding).one()
        bound = client.put(f"{base}/{cfg.id}/bindings/{binding.id}", json={"user_id": "alice"})
        self.assertEqual(bound.status_code, 200, bound.text)
        with patch("services.chat_queue.runtime_is_offline", return_value=True):
            _accept(cfg.id, encrypted, key, "one", {"msgs": [dict(raw, message_id=124)] * 2})
        self.db.expire_all()
        self.assertEqual(self.db.query(ChatRun).count(), 1)
        target = decrypt(self.db.query(ChannelOutboundDelivery).one().target_ciphertext)
        post.return_value.json.return_value = {"ret": 0}
        WeChatAdapter().send_message(UniversalMessage("reply"), json.loads(decrypt(encrypted)), target)
        msg = post.call_args.kwargs["json"]["msg"]
        self.assertEqual((msg["context_token"], msg["to_user_id"]), ("ctx", "wx"))
        with self.assertRaises(ValueError):
            origin(BASE + ".example.org")
