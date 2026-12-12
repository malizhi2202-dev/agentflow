import os
import unittest
from unittest.mock import patch

from models.user import AppUser
from models.agent import Agent
from models.workspace import WorkspaceMember
from services import group_conversations
from tests._auth_harness import AuthHarness


class ContactTest(AuthHarness, unittest.TestCase):
    users = [("root","admin"), ("alice","member"), ("bob","member")]

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"ENCRYPTION_KEY":"contacts-test"}))
        self.a, self.b, self.root = [self.client(x) for x in ("alice","bob","root")]
        for uid, role in self.users:
            self.db.add(AppUser(id=uid,name=uid,role=role,active=True))
        self.agent = Agent(owner_id="alice", name="后端工程师", visibility="private", model_provider="openai",
                           model_name="gpt-6-luna", api_key_encrypted="")
        self.db.add(self.agent)
        self.db.commit()

    def test_private_preferences_and_alias_resolution(self):
        path = "/api/chat/contacts"
        key = f"agent:{self.agent.id}"
        self.assertEqual(self.b.put(path,json={"key":key,"favorite":True}).status_code,404)
        saved = self.a.put(path,json={"key":key,"favorite":True,"remark":"后端","alias":"小黑"})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertIn("小黑",self.a.get(path).text)
        self.assertNotIn("小黑",self.root.get(path).text)
        self.assertEqual(self.a.put(path,json={"key":"user:bob","alias":"小黑"}).status_code,409)
        def ask(text):
            return self.a.post("/api/personal-channels/chat",json={"text":text}).json()["reply"]
        self.assertIn("后端工程师",ask("小黑，检查接口"))
        ask("取消")
        self.assertIn("后端工程师",ask("小黑，查我的任务"))
        ask("取消")
        actor = dict(id="alice",workspace_id=1)
        gid = group_conversations.create_group(self.db,actor,"研发群")["id"]
        group_conversations.add_member(self.db,gid,actor,{"member_kind":"agent","agent_id":self.agent.id})
        self.assertIn("后端工程师",ask("在研发群里 @小黑，检查接口"))
        self.assertNotIn("确认",ask("取消"))

    def test_add_agent_to_new_group(self):
        self.agent.status = 'standby'
        self.agent.workspace_id = 1
        self.db.commit()
        root = '/api/chat/groups'
        result = self.a.post(root, json={'title':'新建协作群'})
        self.assertEqual(result.status_code,201,result.text)
        path = root+'/'+str(result.json()['id'])
        body = dict(member_kind='agent',agent_id=self.agent.id)
        added = self.a.post(path+'/members',json=body)
        self.assertEqual(added.status_code,201,added.text)
        self.assertEqual(added.json()['agent_id'], self.agent.id)
        self.assertEqual([m['agent_id'] for m in self.a.get(path+'/members').json()
                          if m['member_kind']=='agent'],[self.agent.id])
        grants = self.a.get(path+'/agent-grants').json()
        self.assertEqual([(g['agent_id'],g['status']) for g in grants],[(self.agent.id,'authorized')])

    def test_voice_scope(self):
        path = "/api/chat/voice"
        gid = group_conversations.create_group(self.db,dict(id="alice",workspace_id=1),"音频群")["id"]
        self.assertEqual(self.root.post(path,json=dict(action="join",group=gid)).status_code,404)
        room = self.a.post(path,json=dict(action="join",group=gid)).json()["sid"]
        a = self.a.post(path,json=dict(action="join",peer="bob")).json()["sid"]
        b = self.b.post(path,json=dict(action="join",peer="alice")).json()["sid"]
        self.assertEqual(self.a.post(path,json=dict(action="poll",peer="bob",sid=b)).status_code,410)
        self.assertEqual(self.a.post(path,json=dict(action="poll",group=gid,sid=room)).json()["peers"],[])
        kind = "offer" if a < b else "answer"
        signal = dict(action="signal",peer="bob",sid=a,to=b,kind=kind,sdp="m=audio 9 RTP/AVP 0")
        self.assertEqual(self.a.post(path,json={**signal,"sdp":"m=video 9"}).status_code,400)
        self.assertEqual(self.a.post(path,json=signal).status_code,200)
        poll = dict(action="poll",peer="alice",sid=b)
        self.assertEqual(self.b.post(path,json=poll).json()["signals"][0]["from"],a)
        self.assertFalse(self.b.post(path,json=poll).json()["signals"])
        self.a.post(path,json=dict(action="leave",peer="bob",sid=a))
        self.assertFalse(self.b.post(path,json=poll).json()["peers"])
        self.b.post(path,json={**poll,"action":"leave"})
        self.a.post(path,json=dict(action="leave",group=gid,sid=room))

    def test_peers_are_private_and_revocable(self):
        path = "/api/chat/peer-messages"
        data = {"peer":"bob","client_id":"request-1234","content":"仅测试库双方可读"}
        sent = self.a.post(path,json=data)
        self.assertEqual(sent.status_code,200,sent.text)
        self.assertTrue(sent.json()["mine"])
        self.assertEqual(self.a.post(path,json=data).json(),sent.json())
        self.assertEqual(self.a.post(path,json={**data,"content":"changed"}).status_code,409)
        rows = self.b.get(path+"?peer=alice").json()["items"]
        self.assertEqual(len(rows),1)
        self.assertFalse(rows[0]["mine"])
        self.assertEqual(self.b.get("/api/chat/peer-recent").json()["items"][0]["ref"],"alice")
        self.assertEqual(self.root.get("/api/chat/peer-recent").json()["items"],[])
        self.assertEqual(self.root.get(path+"?peer=bob").json()["items"],[])
        self.db.query(WorkspaceMember).filter_by(workspace_id=1,user_id="bob").delete()
        self.db.commit()
        self.assertEqual(self.a.get(path+"?peer=bob").status_code,404)
        self.assertEqual(self.a.post(path,json=data).status_code,404)
