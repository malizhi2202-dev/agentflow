import base64
import hashlib
import hmac
import json
import os
import re
import time
import unittest
from unittest.mock import patch

from models.user import AppUser
from models.message import Message
from models.project import Project
from services import group_conversations as groups
from tests._auth_harness import AuthHarness


class PersonalTest(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"ENCRYPTION_KEY": "test-only", "AF_PERSONAL_DINGTALK_APP_SECRET": "fixture"}))
        self.owner = self.client("alice")
        self.other = self.client("bob")
        self.root = self.client("root")
        for uid, role in self.users:
            self.db.add(AppUser(id=uid, name=uid, role=role, active=True, custom_permissions=["project:write"]))
        self.db.commit()
        self.actor = {"id":"alice", "workspace_id":1}
        self.group = groups.create_group(self.db, self.actor, "研发群")["id"]
        groups.create_group(self.db, self.actor, "产品群")
        groups.create_group(self.db, {"id":"bob", "workspace_id":1}, "私密群")

    def say(self, text):
        response = self.owner.post("/api/personal-channels/chat", json={"text":text})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["reply"]

    def test_dialog(self):
        self.assertNotIn("私密群", self.say("我的群"))
        self.assertIn("研发群", self.say("发群消息，晚上发布"))
        self.assertIn("所有人", self.say("研发群"))
        self.assertIn("可提及对象", self.say("这个群有哪些人"))
        self.assertIn("所有人", self.say("继续"))
        old = self.say("不提及")
        self.assertIn("晚上发布", old)
        self.say("改成明天发布")
        code = lambda s: re.search("确认 [A-F0-9]{4}", s)[0]
        new = self.say(code(old))
        self.assertIn("不匹配", new)
        self.assertEqual(self.db.query(Message).count(), 0)
        self.assertIn("已发送", self.say(code(new)))
        self.say(code(new))
        msg = self.db.query(Message).one()
        self.assertEqual((msg.content, msg.sender_user_id, msg.conversation_id), ("明天发布","alice",self.group))
        self.assertIn("我的任务", self.say("我的任务"))
        self.assertIn("可见知识源", self.say("知识库"))
        self.assertIn("可见记忆空间", self.say("记忆空间"))
        self.db.add(Project(name="项目甲", workspace_id=1, owner_id="alice"))
        self.db.commit()
        self.assertIn("项目甲", self.say("创建任务，登录测试"))
        self.assertIn("已创建", self.say(code(self.say("项目甲"))))
        self.say("项目进度")
        self.assertIn("可见任务", self.say("项目甲"))

    def test_targets(self):
        from models.agent import Agent
        groups.add_member(self.db, self.group, self.actor, {"member_kind":"user","user_id":"bob"})
        agent = Agent(owner_id="alice", name="后端工程师", visibility="public", model_provider="openai",
                      model_name="gpt-6-luna", api_key_encrypted="")
        self.db.add(agent)
        self.db.commit()
        groups.add_member(self.db, self.group, self.actor, {"member_kind":"agent","agent_id":agent.id})
        self.assertIn("我的群", self.say("我能做什么"))
        self.assertIn("研发群", self.say("2"))
        self.assertIn("后端工程师", self.say("研发群"))
        self.assertIn("后端工程师", self.say("帮我找个负责后端的Agent"))
        self.assertIn("检查接口", self.say("第一个，检查接口"))
        self.assertIn("取消", self.say("取消"))
        self.assertIn("确认", self.say("在研发群里 @bob，明天上线"))
        self.assertIn("产品群", self.say("换群"))
        self.assertNotIn("bob", self.say("产品群"))
        self.say("取消")
        self.assertIn("我的任务", self.say("今日任务"))
        self.assertIn("后端工程师", self.say("调用 Agent"))
        self.assertEqual(self.db.query(Message).count(),0)

    def test_personal_qr(self):
        from services.oauth_provider import OAuthStartResult, OAuthPollResult
        from services.adapters.wechat import WeChatOAuth, BASE
        from services.personal_channels import wechat_updates
        from models.personal_channel import PersonalChannel
        def fake_start(provider):
            provider.ticket,provider.base = "ticket",BASE
            return OAuthStartResult("url","code",300)
        base = "/api/personal-channels/wechat/oauth/"
        with patch.object(WeChatOAuth,"start_oauth",fake_start):
            self.assertEqual(self.owner.post(base+"start").json()["device_code"], "code")
        self.assertEqual(self.other.get(base+"poll?device_code=code").json()["status"], "expired")
        with patch.object(WeChatOAuth, "poll_oauth", return_value=OAuthPollResult(
                "authorized", credentials={"ilink_user_id":"wx", "bot_token":"secret", "baseurl":BASE})):
            result = self.owner.get(base+"poll?device_code=code")
            self.assertNotIn("secret",result.text)
            self.assertEqual(result.json()["status"],"authorized")
        link = self.db.query(PersonalChannel).one()
        raw = dict(from_user_id="wx", message_type=1, message_id=1, context_token="ctx",
                   item_list=[{"type":1,"text_item":{"text":"我的群"}}])
        with patch("services.personal_channels.WeChatAdapter.send_message") as send:
            wechat_updates(link.id,link.credentials,{"msgs":[raw, raw]})
            self.assertEqual(send.call_count,1)
            self.assertIn("研发群",send.call_args.args[0].content)

    def test_enterprise_scan(self):
        from urllib.parse import urlsplit, parse_qs
        from services.personal_channels import digest, receive
        for provider in ('feishu','dingtalk'):
            cfg = dict(app_id="app", app_secret="secret", encrypt_key="encrypt", verification_token="verify",
                       public_origin="https://assistant.example.org", corp_id="corp")
            self.assertEqual(self.root.put("/api/personal-channels/bots/"+provider,json=cfg).status_code,200)
            path = "/api/personal-channels/"+provider+"/scan"
            result = self.owner.post(path,json={"action":"start"}).json()
            query = parse_qs(urlsplit(result["url"]).query)
            self.assertNotIn("secret", result["url"])
            self.assertEqual(query["redirect_uri"][0], cfg["public_origin"]+"/personal-oauth.html")
            callback = "/api/channels/personal-"+provider+"/callback/oauth"
            data = {"state":query["state"][0],"code":"demo"}
            confirm = {"action":"confirm","ticket":result["ticket"]}
            self.assertEqual(self.owner.post(path,json=confirm).json()["status"],"pending")
            requests = ([{"access_token":"token"},{"data":{"tenant_key":"tenant","open_id":"open","name":"Alice"}}]
                        if provider == "feishu" else [{"accessToken":"token"},{"unionId":"union","nick":"Alice"},{"accessToken":"app"}])
            with patch("services.personal_oauth._request", side_effect=requests), patch(
                    "services.personal_oauth._staff_id",return_value="staff123"):
                from fastapi.testclient import TestClient
                mobile = TestClient(self._app,client=("127.0.0.1",50000))
                self.assertEqual(mobile.post(callback,json=data).json(),{"ok":True})
                self.assertEqual(mobile.post(callback,json=data).status_code,410)
            sender = (digest(provider,"tenant","open") if provider=="feishu" else
                      digest(provider,"corp","staff","staff123"))
            self.assertIsNone(receive(provider,sender,"before","我的群"))
            self.assertEqual(self.other.post(path,json=confirm).json()["status"],"expired")
            poll = self.owner.post(path,json={**confirm,"action":"poll"}).json()
            self.assertIn("Alice",poll["label"])
            self.assertEqual(self.owner.post(path,json=confirm).json()["status"],"bound")
            self.assertIn("研发群",receive(provider,sender,"after","我的群"))

    def test_feishu(self):
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives.padding import PKCS7
        cfg = dict(app_id="mybot", app_secret="test", encrypt_key="fixture", verification_token="verify")
        resp = self.root.put("/api/personal-channels/bots/feishu",json=cfg)
        self.assertEqual(resp.status_code, 200, resp.text)
        code = self.owner.post("/api/personal-channels/users/alice/feishu",json={"action":"pair"}).json()["code"]
        def post(content, mid, bad=False):
            event = dict(header=dict(event_type="im.message.receive_v1",tenant_key="tenant",
                                     app_id="mybot", token="verify"), event=dict(
                sender=dict(sender_type="user",sender_id={"open_id":"open"}),
                message=dict(chat_type="p2p", message_type="text", message_id=mid, chat_id="chat",
                             content=json.dumps({"text":content}))))
            iv = os.urandom(16)
            cipher = Cipher(algorithms.AES(hashlib.sha256(b"fixture").digest()),modes.CBC(iv)).encryptor()
            pad = PKCS7(128).padder()
            encrypted = iv + cipher.update(pad.update(json.dumps(event).encode())+pad.finalize()) + cipher.finalize()
            body = json.dumps({"encrypt":base64.b64encode(encrypted).decode()}).encode()
            ts = str(int(time.time()))
            sign = hashlib.sha256((ts+"noncefixture").encode()+body).hexdigest()
            return self.other.post("/api/channels/personal-feishu/callback/inbox",content=body,
                headers={"x-lark-request-timestamp":ts,"x-lark-request-nonce":"nonce",
                         "x-lark-signature": "bad" if bad else sign})
        with patch("services.personal_channels.FeishuAdapter.send_message") as send:
            self.assertEqual(post("绑定 "+code,"1",True).status_code,401)
            self.assertEqual(post("绑定 "+code,"1").status_code,200)
            self.assertEqual(post("发群消息","2").status_code,200)
            self.assertIn("选择群聊",send.call_args.args[0].content)
            self.assertEqual(send.call_args.args[2],"chat")

    def test_pair(self):
        path = "/api/personal-channels/users/alice/dingtalk"
        self.assertEqual(self.other.post(path, json={"action":"pair"}).status_code,403)
        self.assertEqual(self.root.post(path, json={"action":"pair"}).status_code,403)
        code = self.owner.post(path, json={"action":"pair"}).json()["code"]
        ts = str(int(time.time()*1000))
        sign = base64.b64encode(hmac.digest(b"fixture",f"{ts}\nfixture".encode(),"sha256")).decode()
        url = "/api/channels/personal-dingtalk/callback/inbox"
        def post(text, mid, kind="1"):
            return self.other.post(url, headers={"timestamp":ts,"sign":sign}, json=dict(
                conversationType=kind, msgtype="text", senderCorpId="corp", senderId="sender", msgId=mid,
                sessionWebhook="https://oapi.dingtalk.com/robot/sendBySession?x=fixture",text={"content":text}))
        self.assertEqual(self.owner.post(url,json={}).status_code,401)
        with patch("services.personal_channels.HTTPSConnection") as client:
            client.return_value.getresponse.return_value.status = 200
            client.return_value.getresponse.return_value.read.return_value = b'{"errcode":0}'
            post("绑定 "+code, "1")
            post("我的群","2")
            post("我的群","2")
            post("我的群","3","2")
            self.assertEqual(client.return_value.request.call_count,2)
            self.assertIn("研发群", json.loads(client.return_value.request.call_args.args[2])["text"]["content"])
            self.root.post(path,json={"action":"disable"})
            post("我的群","4")
            self.assertEqual(client.return_value.request.call_count,2)
