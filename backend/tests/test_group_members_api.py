"""Real MySQL group membership, grants and private history lifecycle boundaries."""
import unittest

from models.agent import Agent
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from models.message import Message
from models.workspace import Workspace, WorkspaceMember
from tests._auth_harness import AuthHarness


class GroupMembersApiTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member'), ('admin', 'admin')]

    def setUp(self):
        super().setUp()
        self.alice = self.client('alice')
        self.bob = self.client('bob')
        self.admin = self.client('admin')
        self.db.add(Agent(id=15, owner_id='alice', name='Private agent', runtime='hermes',
            model_provider='openai', model_name='test', api_key_encrypted='', visibility='private'))
        self.db.commit()

    def create(self):
        response = self.alice.post('/api/chat/groups', json={'title': 'Research'})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()['id']

    def test_owner_delete_persists_archive_and_removes_group_access(self):
        cid = self.create()
        self.add(cid, member_kind='user', user_id='bob')
        member = self.add(cid, member_kind='agent', agent_id=15).json()
        endpoint = f'/api/chat/groups/{cid}'
        self.assertEqual(self.bob.delete(endpoint).status_code, 403)
        response = self.alice.delete(endpoint)
        self.assertEqual(response.status_code, 204, response.text)
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(Conversation, cid).archived_at)
        self.assertEqual(self.alice.get('/api/chat/groups').json(), [])
        self.assertEqual(self.bob.get('/api/chat/groups').json(), [])
        self.assertEqual(self.alice.get(endpoint + '/members').status_code, 404)
        self.assertEqual(self.bob.get(endpoint + '/messages').status_code, 404)
        from models.agent_grant import ConversationAgentGrant
        grant = self.db.query(ConversationAgentGrant).filter_by(conversation_id=cid).one()
        self.assertIsNotNone(grant.revoked_at)

    def add(self, cid, **identity):
        return self.alice.post(f'/api/chat/groups/{cid}/members', json=identity)

    def test_create_group_without_default_agent_and_list_only_current_members(self):
        cid = self.create()
        self.db.expire_all()
        conv = self.db.get(Conversation, cid)
        self.assertIsNone(conv.agent_id)
        self.assertEqual(conv.kind, 'group')
        self.assertEqual(self.alice.get('/api/chat/conversations').json(), [])
        self.assertEqual([r['id'] for r in self.alice.get('/api/chat/groups').json()], [cid])
        self.assertEqual(self.bob.get('/api/chat/groups').json(), [])
        self.assertEqual(self.admin.get('/api/chat/groups').json(), [])
        for client in (self.bob, self.admin):
            self.assertEqual(client.get(f'/api/chat/groups/{cid}/members').status_code, 404)

    def test_invite_remove_reinvite_preserves_identity_and_advances_membership(self):
        cid = self.create()
        added = self.add(cid, member_kind='user', user_id='bob')
        self.assertEqual(added.status_code, 201, added.text)
        member = added.json()
        self.assertEqual(self.add(cid, member_kind='user', user_id='bob').json()['id'], member['id'])
        self.assertEqual(len(self.bob.get('/api/chat/groups').json()), 1)
        removed = self.alice.delete(f'/api/chat/groups/{cid}/members/{member["id"]}')
        self.assertEqual(removed.status_code, 204, removed.text)
        self.assertEqual(self.bob.get('/api/chat/groups').json(), [])
        self.assertEqual(self.bob.get(f'/api/chat/groups/{cid}/members').status_code, 404)
        restored = self.add(cid, member_kind='user', user_id='bob').json()
        self.assertEqual(restored['id'], member['id'])
        self.assertGreater(restored['membership_version'], member['membership_version'])

    def test_member_cannot_manage_and_owner_cannot_leave_last_admin(self):
        cid = self.create()
        member = self.add(cid, member_kind='user', user_id='bob').json()
        self.assertEqual(self.bob.post(f'/api/chat/groups/{cid}/members',
            json={'member_kind': 'user', 'user_id': 'admin'}).status_code, 403)
        self.assertEqual(self.alice.post(f'/api/chat/groups/{cid}/leave').status_code, 409)
        self.assertEqual(self.bob.post(f'/api/chat/groups/{cid}/leave').status_code, 204)
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(ConversationMember, member['id']).left_at)

    def test_workspace_membership_is_required_for_inviter_and_invitee(self):
        cid = self.create()
        self.db.query(WorkspaceMember).filter_by(user_id='bob', workspace_id=1).delete()
        self.db.commit()
        self.assertEqual(self.add(cid, member_kind='user', user_id='bob').status_code, 404)
        self.db.query(WorkspaceMember).filter_by(user_id='alice', workspace_id=1).delete()
        self.db.commit()
        self.assertEqual(self.alice.get(f'/api/chat/groups/{cid}/members').status_code, 404)
        self.assertEqual(self.alice.post('/api/chat/groups', json={'title': 'Invalid'}).status_code, 404)

    def test_private_agent_grant_requires_owner_and_current_agent_membership(self):
        from models.agent_grant import ConversationAgentGrant
        from services.conversation_access import can_invoke_group_agent
        cid = self.create()
        self.add(cid, member_kind='user', user_id='bob')
        endpoint = f'/api/chat/groups/{cid}/agent-grants/15'
        self.assertEqual(self.alice.put(endpoint, json={}).status_code, 404)
        member = self.add(cid, member_kind='agent', agent_id=15)
        self.assertEqual(member.status_code, 201, member.text)
        self.assertEqual(self.bob.put(endpoint, json={}).status_code, 403)
        granted = self.alice.put(endpoint, json={})
        self.assertEqual(granted.status_code, 200, granted.text)
        self.db.expire_all()
        grant = self.db.query(ConversationAgentGrant).one()
        self.assertEqual(grant.grantor_id, 'alice')
        self.assertEqual(grant.resource_scope, {})
        actor = {'id': 'bob', 'workspace_id': 1, 'active': True, 'role': 'member'}
        self.assertTrue(can_invoke_group_agent(self.db, cid, 15, actor))
        self.assertEqual(self.bob.delete(endpoint).status_code, 403)
        self.assertEqual(self.alice.delete(endpoint).status_code, 204)
        self.db.rollback()
        self.assertFalse(can_invoke_group_agent(self.db, cid, 15, actor))

    def test_removing_agent_revokes_grant_and_owner_readding_reauthorizes(self):
        from services.conversation_access import can_invoke_group_agent
        cid = self.create()
        member = self.add(cid, member_kind='agent', agent_id=15).json()
        endpoint = f'/api/chat/groups/{cid}/agent-grants/15'
        self.assertEqual(self.alice.put(endpoint, json={}).status_code, 200)
        self.assertEqual(self.alice.delete(f'/api/chat/groups/{cid}/members/{member["id"]}').status_code, 204)
        self.add(cid, member_kind='agent', agent_id=15)
        self.db.rollback()
        self.assertTrue(can_invoke_group_agent(self.db, cid, 15,
            {'id': 'alice', 'workspace_id': 1, 'role': 'member'}))

    def test_agent_delete_rejects_active_and_historical_group_references(self):
        cid = self.create()
        member = self.add(cid, member_kind='agent', agent_id=15).json()
        self.db.add(Message(conversation_id=cid, role='user', content='Keep history'))
        self.db.commit()
        response = self.alice.delete('/api/agents/15')
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn('活跃', response.json()['detail'])
        self.alice.delete(f'/api/chat/groups/{cid}/members/{member["id"]}')
        response = self.alice.delete('/api/agents/15')
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn('历史', response.json()['detail'])
        self.db.expire_all()
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=cid).one().content, 'Keep history')

    def test_agent_delete_cannot_delete_group_default_agent_history(self):
        cid = self.create()
        self.db.get(Conversation, cid).agent_id = 15
        self.db.add(Message(conversation_id=cid, role='user', content='Keep default history'))
        self.db.commit()
        response = self.alice.delete('/api/agents/15')
        self.assertEqual(response.status_code, 409, response.text)
        self.db.expire_all()
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=cid).count(), 1)

    def test_group_routes_reject_private_conversation_and_other_workspace(self):
        cid = self.create()
        self.db.add(Workspace(id=2, name='Other', slug='other', created_by='alice'))
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=2, user_id='alice', role='member'))
        direct = Conversation(agent_id=15, owner_id='alice', workspace_id=1, title='Private')
        self.db.add(direct)
        self.db.commit()
        self.assertEqual(self.alice.get(f'/api/chat/groups/{direct.id}/members').status_code, 404)
        response = self.alice.get(f'/api/chat/groups/{cid}/members', headers={'X-Workspace-ID': '2'})
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.alice.get('/api/chat/groups', headers={'X-Workspace-ID': '2'}).json(), [])

    def test_invalid_identities_cannot_elevate_role_or_add_foreign_private_agent(self):
        cid = self.create()
        for payload in ({'member_kind': 'user', 'user_id': 'bob', 'agent_id': 15},
                        {'member_kind': 'agent', 'agent_id': True},
                        {'member_kind': 'invalid', 'user_id': 'bob'}):
            self.assertEqual(self.add(cid, **payload).status_code, 400)
        member = self.add(cid, member_kind='user', user_id='bob', role='owner').json()
        self.assertEqual(member['role'], 'member')
        self.db.get(Agent, 15).owner_id = 'bob'
        self.db.commit()
        self.assertEqual(self.add(cid, member_kind='agent', agent_id=15).status_code, 404)

    def test_grant_never_bypasses_caller_membership_owner_transfer_or_agent_status(self):
        from services.conversation_access import can_invoke_group_agent
        cid = self.create()
        bob = self.add(cid, member_kind='user', user_id='bob').json()
        self.add(cid, member_kind='agent', agent_id=15)
        self.alice.put(f'/api/chat/groups/{cid}/agent-grants/15', json={})
        actor = {'id': 'bob', 'workspace_id': 1}
        self.db.rollback()
        self.assertTrue(can_invoke_group_agent(self.db, cid, 15, actor))
        self.assertFalse(can_invoke_group_agent(self.db, cid, 15, {'id': 'admin', 'workspace_id': 1}))
        self.assertFalse(can_invoke_group_agent(self.db, cid, 15, actor, capability='tools'))
        self.db.get(Agent, 15).status = 'disabled'
        self.db.commit()
        self.assertFalse(can_invoke_group_agent(self.db, cid, 15, actor))
        self.db.get(Agent, 15).status = 'idle'
        self.db.get(Agent, 15).owner_id = 'bob'
        self.db.commit()
        self.assertFalse(can_invoke_group_agent(self.db, cid, 15, actor))
        self.db.get(Agent, 15).owner_id = 'alice'
        self.db.commit()
        self.alice.delete(f'/api/chat/groups/{cid}/members/{bob["id"]}')
        self.db.rollback()
        self.assertFalse(can_invoke_group_agent(self.db, cid, 15, actor))

    def test_grantor_workspace_removal_invalidates_delegation(self):
        from services.conversation_access import can_invoke_group_agent
        cid = self.create()
        self.add(cid, member_kind='user', user_id='bob')
        self.add(cid, member_kind='agent', agent_id=15)
        self.alice.put(f'/api/chat/groups/{cid}/agent-grants/15', json={})
        self.db.query(WorkspaceMember).filter_by(workspace_id=1, user_id='alice').delete()
        self.db.commit()
        self.assertFalse(can_invoke_group_agent(self.db, cid, 15, {'id': 'bob', 'workspace_id': 1}))

    def test_orm_direct_without_agent_is_rejected(self):
        from sqlalchemy.exc import IntegrityError, OperationalError
        with self.assertRaises((IntegrityError, OperationalError)):
            with self.db.begin_nested():
                self.db.add(Conversation(kind='direct', agent_id=None, owner_id='alice', workspace_id=1))
                self.db.flush()

    def test_grant_list_redacts_resources_and_excludes_revoked_or_invalid_grants(self):
        cid = self.create()
        bob = self.add(cid, member_kind='user', user_id='bob').json()
        self.add(cid, member_kind='agent', agent_id=15)
        listing = f'/api/chat/groups/{cid}/agent-grants'
        endpoint = listing + '/15'
        self.assertEqual(self.bob.get(listing).json(),
            [{'agent_id': 15, 'capabilities': ['chat'], 'status': 'authorized', 'version': 1}])
        rows = self.bob.get(listing).json()
        self.assertEqual(rows, [{'agent_id': 15, 'capabilities': ['chat'], 'status': 'authorized', 'version': 1}])
        self.assertEqual(self.admin.get(listing).status_code, 404)
        self.db.get(Agent, 15).status = 'disabled'
        self.db.commit()
        self.assertEqual(self.bob.get(listing).json(), [])
        self.db.get(Agent, 15).status = 'idle'
        self.db.commit()
        self.alice.delete(endpoint)
        self.assertEqual(self.bob.get(listing).json(), [])
        self.alice.put(endpoint, json={})
        self.alice.delete(f'/api/chat/groups/{cid}/members/{bob["id"]}')
        self.assertEqual(self.bob.get(listing).status_code, 404)

    def test_owner_transfer_then_leave_preserves_one_owner_and_history(self):
        cid = self.create()
        bob = self.add(cid, member_kind='user', user_id='bob').json()
        endpoint = f'/api/chat/groups/{cid}/owner'
        self.assertEqual(self.bob.put(endpoint, json={'member_id': bob['id']}).status_code, 403)
        self.assertEqual(self.alice.put(endpoint, json={'member_id': 999999}).status_code, 404)
        response = self.alice.put(endpoint, json={'member_id': bob['id']})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['owner_id'], 'bob')
        self.assertEqual(self.alice.post(f'/api/chat/groups/{cid}/leave').status_code, 204)
        self.assertEqual(self.bob.get(f'/api/chat/groups/{cid}/members').status_code, 200)
        self.db.expire_all()
        self.assertEqual(self.db.query(ConversationMember).filter_by(
            conversation_id=cid, role='owner', left_at=None).one().user_id, 'bob')

    def test_concurrent_owner_transfers_have_exactly_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        cid = self.create()
        bob = self.add(cid, member_kind='user', user_id='bob').json()
        admin = self.add(cid, member_kind='user', user_id='admin').json()
        start = threading.Barrier(2)

        def transfer(member_id):
            start.wait(timeout=5)
            return self.alice.put(f'/api/chat/groups/{cid}/owner',
                                  json={'member_id': member_id}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(transfer, [bob['id'], admin['id']]))
        self.assertEqual(sorted(results), [200, 403])
        self.db.expire_all()
        owner = self.db.query(ConversationMember).filter_by(
            conversation_id=cid, role='owner', left_at=None).one()
        self.assertEqual(self.db.get(Conversation, cid).owner_id, owner.user_id)

    def test_workspace_teardown_cleans_group_graph_after_active_run_stops(self):
        from models.agent_grant import ConversationAgentGrant
        from models.chat_run import ChatRun
        from models.conversation_member import ConversationMemberState
        from models.message_mention import MessageMention
        keep = self.create()
        wid = self.alice.post('/api/workspaces', json={'name': 'Delete group workspace'}).json()['workspace']['id']
        self.alice.post(f'/api/workspaces/{wid}/members', json={'user_id': 'bob'})
        header = {'X-Workspace-ID': str(wid)}
        created = self.alice.post('/api/chat/groups', headers=header, json={'title': 'Temporary group'})
        self.assertEqual(created.status_code, 201, created.text)
        cid = created.json()['id']
        member = self.alice.post(f'/api/chat/groups/{cid}/members', headers=header,
            json={'member_kind': 'agent', 'agent_id': 15}).json()
        self.alice.put(f'/api/chat/groups/{cid}/agent-grants/15', headers=header, json={})
        first = Message(conversation_id=cid, role='user', content='First', sender_user_id='alice')
        self.db.add(first)
        self.db.flush()
        second = Message(conversation_id=cid, role='agent', content='Reply', reply_to_message_id=first.id)
        self.db.add(second)
        self.db.flush()
        self.db.add(MessageMention(conversation_id=cid, message_id=first.id, target_member_id=member['id']))
        run = ChatRun(conversation_id=cid, agent_id=15, user_message_id=first.id,
                      agent_message_id=second.id, runtime_name='hermes', status='running')
        self.db.add(run)
        self.db.commit()
        self.assertEqual(self.bob.delete(f'/api/workspaces/{wid}').status_code, 403)
        self.assertEqual(self.alice.delete(f'/api/workspaces/{wid}').status_code, 409)
        self.db.expire_all()
        self.assertIsNotNone(run.cancel_requested_at)
        run.status = 'done'
        self.db.commit()
        response = self.alice.delete(f'/api/workspaces/{wid}')
        self.assertEqual(response.status_code, 204, response.text)
        self.db.rollback()
        for model in (ConversationMember, ConversationMemberState, ConversationAgentGrant, MessageMention, Message, ChatRun):
            self.assertEqual(self.db.query(model).filter_by(conversation_id=cid).count(), 0)
        self.assertIsNone(self.db.get(Conversation, cid))
        self.assertIsNotNone(self.db.get(Conversation, keep))
        self.assertIsNotNone(self.db.get(Agent, 15))

    def test_workspace_remove_and_rejoin_never_resurrects_grant(self):
        from models.agent_grant import ConversationAgentGrant
        cid = self.create()
        self.add(cid, member_kind='user', user_id='bob')
        self.add(cid, member_kind='agent', agent_id=15)
        endpoint = f'/api/chat/groups/{cid}/agent-grants'
        self.alice.put(endpoint + '/15', json={})
        membership = self.db.query(WorkspaceMember).filter_by(workspace_id=1, user_id='alice').one()
        removed = self.admin.delete(f'/api/workspaces/1/members/{membership.id}')
        self.assertEqual(removed.status_code, 204, removed.text)
        self.assertEqual(self.bob.get(endpoint).json(), [])
        restored = self.admin.post('/api/workspaces/1/members', json={'user_id': 'alice'})
        self.assertEqual(restored.status_code, 201, restored.text)
        self.assertEqual(self.bob.get(endpoint).json(), [])
        self.db.rollback()
        self.assertIsNotNone(self.db.query(ConversationAgentGrant).one().revoked_at)

    def test_workspace_leave_and_rejoin_never_resurrects_grant(self):
        cid = self.create()
        self.add(cid, member_kind='user', user_id='bob')
        self.add(cid, member_kind='agent', agent_id=15)
        endpoint = f'/api/chat/groups/{cid}/agent-grants'
        self.alice.put(endpoint + '/15', json={})
        response = self.alice.post('/api/workspaces/1/leave')
        self.assertEqual(response.status_code, 204, response.text)
        self.admin.post('/api/workspaces/1/members', json={'user_id': 'alice'})
        self.assertEqual(self.bob.get(endpoint).json(), [])

    def test_grantor_group_leave_and_rejoin_never_resurrects_grant(self):
        cid = self.create()
        bob = self.add(cid, member_kind='user', user_id='bob').json()
        self.add(cid, member_kind='agent', agent_id=15)
        endpoint = f'/api/chat/groups/{cid}/agent-grants'
        self.alice.put(endpoint + '/15', json={})
        self.alice.put(f'/api/chat/groups/{cid}/owner', json={'member_id': bob['id']})
        self.alice.post(f'/api/chat/groups/{cid}/leave')
        response = self.bob.post(f'/api/chat/groups/{cid}/members',
            json={'member_kind': 'user', 'user_id': 'alice'})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(self.bob.get(endpoint).json(), [])
