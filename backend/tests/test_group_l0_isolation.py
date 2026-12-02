"""Group transcripts never enter the legacy private L0 memory pipeline."""
import datetime
import unittest

from models.agent import Agent
from models.conversation import Conversation
from models.message import Message
from services import l0_extractor, l0_job
from tests._auth_harness import AuthHarness


class GroupL0IsolationTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        super().setUp()
        self.db.add(Agent(id=15, owner_id='alice', name='L0 agent', runtime='hermes',
                          model_provider='openai', model_name='test', api_key_encrypted=''))
        self.db.flush()
        self.direct = Conversation(agent_id=15, owner_id='alice', workspace_id=1,
                                   kind='direct', channel_type='web', title='Private',
                                   updated_at=datetime.datetime(2020, 1, 1))
        self.group = Conversation(agent_id=None, owner_id='alice', workspace_id=1,
                                  kind='group', channel_type='web', title='Group',
                                  updated_at=datetime.datetime(2021, 1, 1))
        self.db.add_all((self.direct, self.group))
        self.db.flush()
        self.db.add_all((
            Message(conversation_id=self.direct.id, role='user', content='private text'),
            Message(conversation_id=self.group.id, role='user', content='group secret'),
        ))
        self.db.commit()

    def test_targeted_l0_route_rejects_group_and_keeps_direct(self):
        client = self.client('alice')
        group = client.post('/api/rsi/l0/extract', json={'conversation_id': self.group.id})
        self.assertEqual(group.status_code, 404, group.text)
        direct = client.post('/api/rsi/l0/extract', json={'conversation_id': self.direct.id})
        self.assertEqual(direct.status_code, 200, direct.text)
        self.assertEqual(direct.json()['messages'], 1)

    def test_background_l0_skips_group_before_limit_and_extractor(self):
        seen = []

        def extractor(contents):
            seen.append(contents)
            return []

        result = l0_job.run_once(self.db, extractor=extractor, max_conversations=1)
        self.assertEqual(result['conversations'], 1)
        self.assertEqual([row['conversation_id'] for row in result['details']], [self.direct.id])
        self.assertEqual(seen, [['private text']])

    def test_legacy_extractor_rejects_group_even_when_called_directly(self):
        seen = []

        def extractor(contents):
            seen.append(contents)
            return []

        with self.assertRaises(l0_extractor.ExtractorError):
            l0_extractor.extract(self.db, self.group, extractor=extractor)
        self.assertEqual(seen, [])
