import unittest
from unittest.mock import patch
from tests.test_memory_pagination_api import TestMemoryPagination
from models.rsi import Memory
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from models.message import Message
from models.workspace import WorkspaceMember
from time_utils import utcnow

class L0BrowserTests(unittest.TestCase):
    setUp = TestMemoryPagination.setUp
    tearDown = TestMemoryPagination.tearDown
    client = TestMemoryPagination.client

    @patch('auth.get_user', side_effect=lambda uid: {'id': uid, 'active': True, 'role': 'member'})
    def test_l0_paging_private_admin_and_removed_group(self, _user):
        group = Conversation(owner_id='alice', workspace_id=1, kind='group', title='Group source')
        self.db.add(group)
        self.db.flush()
        member = ConversationMember(conversation_id=group.id, member_kind='user', user_id='alice', role='owner')
        self.db.add(member)
        self.db.add(Message(conversation_id=group.id, role='user', content='evidence'))
        self.db.commit()
        with self.client() as c:
            base='/api/rsi/l0-sources'
            result=c.get(base+'?kind=direct&limit=1&offset=1').json()
            self.assertEqual(result['total'], 3)
            self.assertEqual(len(result['items']), 1)
            self.assertEqual(c.get(base+'?kind=group').json()['total'], 1)
            self.assertEqual(c.get(base+'?kind=group').json()['message_total'], 1)
            self.assertEqual(c.get(base+f'/{group.id}/messages?limit=1').json()['items'][0]['content'], 'evidence')
            member.left_at=utcnow(); self.db.commit()
            self.assertEqual(c.get(base+'?kind=group').json()['total'], 0)
            self.assertEqual(c.get(base+'?kind=group').json()['message_total'], 0)
            self.assertEqual(c.get(base+f'/{group.id}/messages').status_code,404)
            self.assertEqual(c.get(base+'?offset=-1').status_code,422)
        self.db.add(WorkspaceMember(workspace_id=1,user_id='bob',role='admin'));self.db.commit()
        with self.client(actor='bob',role='admin') as c:
            self.assertEqual(c.get('/api/rsi/l0-sources').json()['total'],0)
            self.assertEqual(c.get('/api/rsi/l0-sources/1/messages').status_code,404)

    def test_project_agent_filters_and_layer_counts_include_legacy_but_not_hidden_source(self):
        from models.agent import Agent
        from models.project import Project
        agent=self.db.query(Agent).first()
        project=Project(name='Scope',owner_id='alice',workspace_id=1);self.db.add(project);self.db.flush()
        rows=[Memory(owner_id='alice',layer='L2',cue='legacy'),Memory(owner_id='alice',layer='L1',project_id=project.id,agent_id=agent.id,cue='scoped'),Memory(owner_id='alice',layer='L3',source_ref='conversation:999999',cue='hidden')]
        self.db.add_all(rows);self.db.commit()
        with self.client() as c:
            path='/api/rsi/memories?limit=10'
            self.assertEqual([r['cue'] for r in c.get(path+f'&project_id={project.id}').json()['memories']],['scoped'])
            self.assertEqual([r['cue'] for r in c.get(path+f'&agent_id={agent.id}').json()['memories']],['scoped'])
            counts=c.get('/api/rsi/automatic-status').json()['memory_counts']
            self.assertEqual(counts['L2'],c.get(path+'&layer=L2').json()['total'])
            self.assertEqual(counts.get('L3',0),0)
            self.assertEqual(counts['L0'],3)

    def test_final_authorization_uses_fresh_bound_session_after_payload(self):
        from services import l0_source_browser as browser
        from fastapi import HTTPException
        from sqlalchemy import update
        conversation = self.db.query(Conversation).first()
        original = browser._visible
        checks = []
        def revoke_before_final(session, actor, row):
            checks.append(session)
            if len(checks) == 2:
                self.assertIsNot(session, self.db)
                with self.engine.begin() as connection:
                    connection.execute(update(Conversation).where(Conversation.id == conversation.id).values(owner_id='bob'))
                session.expire_all()
                row = session.get(Conversation, conversation.id)
            return original(session, actor, row)
        with patch.object(browser, '_visible', side_effect=revoke_before_final):
            with self.assertRaises(HTTPException) as denied:
                browser.source_messages(self.db, {'id':'alice','workspace_id':1}, conversation.id)
        self.assertEqual(denied.exception.status_code, 404)
        self.assertEqual(len(checks), 2)

del TestMemoryPagination
