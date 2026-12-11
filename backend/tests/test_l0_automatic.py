"""Automatic extraction must cover live group sources without consuming unfinished turns."""
from unittest.mock import patch, Mock
from tests.test_l0_job import TestL0Job
from models.conversation import Conversation
from models.conversation_member import ConversationMember
from models.message import Message
from models.rsi import Memory
from services import l0_job, l0_llm_extractor


class TestAutomaticExtraction(TestL0Job):
    def group(self):
        conv = Conversation(kind='group', owner_id='alice', title='group')
        self.db.add(conv)
        self.db.flush()
        self.db.add(ConversationMember(conversation_id=conv.id, member_kind='user', user_id='alice', role='owner'))
        self.db.add(Message(conversation_id=conv.id, role='agent', content='Group lesson', status='done'))
        self.db.commit()
        return conv

    def test_group_is_automatically_extracted_with_source(self):
        group = self.group()
        out = l0_job.run_once(self.db, extractor=lambda messages: [
            {'cue': 'collaboration', 'lesson': messages[0], 'evidence': [messages[0]]}])
        self.assertEqual(out['failed'], 0)
        memory = self.db.query(Memory).filter_by(source_conversation_id=group.id).one_or_none()
        self.assertIsNotNone(memory)
        self.assertEqual(memory.owner_id, 'alice')
        self.assertEqual(memory.status, 'confounded')

    def test_revoked_group_source_is_not_sent_to_extractor(self):
        group = self.group()
        from time_utils import utcnow
        member = self.db.query(ConversationMember).filter_by(conversation_id=group.id).one()
        member.left_at = utcnow()
        self.db.commit()
        seen = []
        l0_job.run_once(self.db, extractor=lambda messages: seen.extend(messages) or [])
        self.assertNotIn('Group lesson', seen)

    def test_pending_turn_blocks_progress_until_finished(self):
        self.db.query(Message).delete()
        conv = self.db.query(Conversation).first()
        first = Message(conversation_id=conv.id, role='agent', content='partial', status='processing')
        self.db.add_all([first, Message(conversation_id=conv.id, role='user', content='later', status='done')])
        self.db.commit()
        seen = []
        l0_job.run_once(self.db, extractor=lambda messages: seen.extend(messages) or [])
        self.assertEqual(seen, [])
        first.content = 'finished'
        first.status = 'done'
        self.db.commit()
        l0_job.run_once(self.db, extractor=lambda messages: seen.extend(messages) or [])
        self.assertEqual(seen, ['finished', 'later'])

    def test_dedicated_cli_runtime_does_not_use_global_decision_runtime(self):
        with patch.object(l0_llm_extractor.config, 'RSI_EXTRACTOR_PROVIDER', 'cli'), \
             patch.object(l0_llm_extractor.config, 'RSI_EXTRACTOR_MODEL', 'test-model'), \
             patch.object(l0_llm_extractor.config, 'RSI_EXTRACTOR_RUNTIME', 'codex', create=True), \
             patch.object(l0_llm_extractor, 'get_provider', return_value=Mock()) as get:
            l0_llm_extractor.build_extractor()
            self.assertEqual(get.call_args.args, ('cli', 'codex'))

    def test_long_message_is_incrementally_consumed_instead_of_stalling(self):
        self.db.query(Message).delete()
        conv = self.db.query(Conversation).first()
        self.db.add(Message(conversation_id=conv.id, role='user', content='a' * 9000))
        self.db.commit()
        seen = []
        for _ in range(3):
            l0_job.run_once(self.db, extractor=lambda messages: seen.extend(messages) or [])
        self.assertEqual([len(text) for text in seen], [8000, 1000])
