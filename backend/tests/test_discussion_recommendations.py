import unittest
from models.agent import Agent
from tests._auth_harness import AuthHarness

class DiscussionRecommendationsTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        super().setUp()
        self.alice = self.client('alice')
        for aid, owner, name, status, workspace in (
            (15, 'alice', '总调度', 'active', 1),
            (16, 'alice', '目标验收评测员', 'active', 1),
            (17, 'bob', '需求专家', 'active', 1),
            (18, 'alice', '产品专家', 'disabled', 1),
        ):
            self.db.add(Agent(id=aid, owner_id=owner, name=name, status=status,
                runtime='hermes', visibility='private', workspace_id=workspace,
                model_provider='openai', model_name='test', api_key_encrypted=''))
        self.db.commit()

    def test_relevance_filters_private_and_disabled_and_has_no_side_effects(self):
        from models.message import Message
        from models.conversation_swarm import ConversationSwarm
        result = self.alice.post('/api/chat/discussion-recommendations', json={
            'agent_id': 15, 'content': '你们觉得这个任务目标制定得如何'})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual([r['id'] for r in result.json()['candidates']], [16])
        self.assertIn('需求与目标', result.json()['candidates'][0]['reason'])
        self.assertEqual(self.db.query(Message).count(), 0)
        self.assertEqual(self.db.query(ConversationSwarm).count(), 0)

    def test_plain_question_does_not_recommend_and_foreign_coordinator_denied(self):
        result = self.alice.post('/api/chat/discussion-recommendations', json={
            'agent_id': 15, 'content': '你好'})
        self.assertEqual(result.json(), {'candidates': []})
        result = self.alice.post('/api/chat/discussion-recommendations', json={
            'agent_id': 17, 'content': '目标如何'})
        self.assertEqual(result.status_code, 404)

    def test_admin_recommendations_do_not_include_other_owners_private_experts(self):
        from services.discussion_recommendations import recommend
        result = recommend(self.db, {'id': 'alice', 'role': 'admin', 'active': True,
            'workspace_id': 1}, 15, '目标如何')
        self.assertEqual([row['id'] for row in result['candidates']], [16])
