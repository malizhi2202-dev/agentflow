"""Real MySQL contracts for group-local, versioned dispatch settings."""
import unittest

from models.agent import Agent
from tests._auth_harness import AuthHarness


class GroupRoutingRulesTests(AuthHarness, unittest.TestCase):
    users = [('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        super().setUp()
        self.alice = self.client('alice')
        self.bob = self.client('bob')
        self.db.add(Agent(id=81, owner_id='alice', name='Reviewer', runtime='hermes',
            model_provider='openai', model_name='fixture', api_key_encrypted='', visibility='private'))
        self.db.commit()
        self.gid = self.alice.post('/api/chat/groups', json={'title': 'Review'}).json()['id']
        self.base = f'/api/chat/groups/{self.gid}'

    def grant(self):
        self.assertEqual(self.alice.post(f'{self.base}/members', json={
            'member_kind': 'agent', 'agent_id': 81}).status_code, 201)
        self.assertEqual(self.alice.put(f'{self.base}/agent-grants/81', json={}).status_code, 200)

    def test_default_and_versioned_mode_update(self):
        initial = self.alice.get(f'{self.base}/policy')
        self.assertEqual(initial.status_code, 200, initial.text)
        self.assertEqual((initial.json()['mode'], initial.json()['revision']), ('mention_only', 0))
        update = self.alice.put(f'{self.base}/policy', json={'mode': 'suggest', 'revision': 0})
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual((update.json()['mode'], update.json()['revision']), ('suggest', 1))
        self.assertEqual(self.alice.put(f'{self.base}/policy', json={
            'mode': 'auto', 'revision': 0}).status_code, 409)
        self.assertEqual(self.alice.put(f'{self.base}/policy', json={
            'mode': 'auto', 'revision': 1}).json()['revision'], 2)

    def test_only_current_manager_can_change_policy_and_rule(self):
        self.assertEqual(self.bob.get(f'{self.base}/policy').status_code, 404)
        self.assertEqual(self.alice.post(f'{self.base}/members', json={
            'member_kind': 'user', 'user_id': 'bob'}).status_code, 201)
        self.assertEqual(self.bob.get(f'{self.base}/policy').status_code, 200)
        self.assertEqual(self.bob.put(f'{self.base}/policy', json={
            'mode': 'auto', 'revision': 0}).status_code, 403)
        self.assertEqual(self.bob.post(f'{self.base}/routing-rules', json={
            'intent': 'code_review', 'target_agent_id': 81, 'policy_revision': 0}).status_code, 403)

    def test_rule_requires_current_authorized_agent_and_explicit_save(self):
        url = f'{self.base}/routing-rules'
        body = {'intent': 'code_review', 'target_agent_id': 81, 'policy_revision': 0}
        self.assertEqual(self.alice.post(url, json=body).status_code, 409)
        self.grant()
        created = self.alice.post(url, json=body)
        self.assertEqual(created.status_code, 201, created.text)
        rule = created.json()
        self.assertEqual((rule['intent'], rule['target_agent_id'], rule['version']),
                         ('code_review', 81, 1))
        self.assertEqual(self.alice.get(url).json()['policy_revision'], 1)
        self.assertEqual(self.alice.post(url, json=body).status_code, 409)
        self.assertEqual(self.alice.post(url, json={**body, 'policy_revision': 1}).status_code, 409)

    def test_rule_edit_revoke_and_target_revalidation(self):
        self.grant()
        url = f'{self.base}/routing-rules'
        rule = self.alice.post(url, json={'intent': 'summarize', 'mime_type': 'application/pdf',
            'target_agent_id': 81, 'priority': 10, 'policy_revision': 0}).json()
        item = f'{url}/{rule["id"]}'
        self.assertEqual(self.alice.patch(item, json={'priority': 20,
            'version': 0, 'policy_revision': 1}).status_code, 409)
        edited = self.alice.patch(item, json={'priority': 20,
            'version': 1, 'policy_revision': 1})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual((edited.json()['priority'], edited.json()['version']), (20, 2))
        self.assertEqual(self.alice.delete(item, params={'version': 2, 'policy_revision': 2}).status_code, 204)
        self.assertEqual(self.alice.get(url).json()['rules'], [])

    def test_rule_remains_visible_but_ineligible_after_agent_grant_revoked(self):
        self.grant()
        url = f'{self.base}/routing-rules'
        self.assertEqual(self.alice.post(url, json={'intent': 'draft',
            'target_agent_id': 81, 'policy_revision': 0}).status_code, 201)
        self.assertTrue(self.alice.get(url).json()['rules'][0]['target_available'])
        self.alice.delete(f'{self.base}/agent-grants/81')
        self.assertFalse(self.alice.get(url).json()['rules'][0]['target_available'])

    def test_stale_repeatable_read_snapshot_cannot_save_revoked_agent(self):
        from fastapi import HTTPException
        from services.group_dispatch import create_rule
        self.grant()
        self.db.rollback()
        self.assertIsNotNone(self.db.query(Agent).filter_by(id=81).first())
        self.assertEqual(self.alice.delete(f'{self.base}/agent-grants/81').status_code, 204)
        with self.assertRaises(HTTPException) as error:
            create_rule(self.db, self.gid, {'id': 'alice', 'workspace_id': 1}, {
                'intent': 'review', 'target_agent_id': 81, 'policy_revision': 0})
        self.assertEqual(error.exception.status_code, 409)
        self.db.rollback()

    def test_stale_member_snapshot_cannot_read_policy_or_rules_after_removal(self):
        from fastapi import HTTPException
        from services.group_dispatch import get_policy, list_rules
        member = self.alice.post(f'{self.base}/members', json={
            'member_kind': 'user', 'user_id': 'bob'}).json()
        self.db.rollback()
        self.assertIsNotNone(self.db.query(Agent).filter_by(id=81).first())
        self.assertEqual(self.alice.delete(f'{self.base}/members/{member["id"]}').status_code, 204)
        actor = {'id': 'bob', 'workspace_id': 1}
        for operation in (get_policy, list_rules):
            with self.assertRaises(HTTPException) as error:
                operation(self.db, self.gid, actor)
            self.assertEqual(error.exception.status_code, 404)
            self.db.rollback()

    def test_each_new_message_freezes_policy_mode_and_revision(self):
        first = self.alice.post(f'{self.base}/messages', json={
            'content': 'First', 'client_message_id': 'policy-first'})
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual((first.json()['message']['group_policy_mode'],
                          first.json()['message']['group_policy_revision']),
                         ('mention_only', 0))
        self.alice.put(f'{self.base}/policy', json={'mode': 'suggest', 'revision': 0})
        second = self.alice.post(f'{self.base}/messages', json={
            'content': 'Second', 'client_message_id': 'policy-second'})
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual((second.json()['message']['group_policy_mode'],
                          second.json()['message']['group_policy_revision']),
                         ('suggest', 1))
        replay = self.alice.post(f'{self.base}/messages', json={
            'content': 'First', 'client_message_id': 'policy-first'})
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual((replay.json()['message']['group_policy_mode'],
                          replay.json()['message']['group_policy_revision']),
                         ('mention_only', 0))

    def test_migration_refuses_to_discard_saved_policy(self):
        from migrations import DOWN, RollbackNotSupported
        self.assertEqual(self.alice.put(f'{self.base}/policy', json={
            'mode': 'auto', 'revision': 0}).status_code, 200)
        conn = self.engine.raw_connection()
        try:
            with self.assertRaises(RollbackNotSupported):
                DOWN['203_group_routing'](conn, 'mysql')
        finally:
            conn.close()

    def test_fresh_schema_has_rule_indexes_and_checks(self):
        from migrations import m203_group_routing
        conn = self.engine.raw_connection()
        try:
            m203_group_routing(conn, 'mysql')
            cur = conn.cursor()
            try:
                cur.execute('SHOW INDEX FROM group_routing_rules')
                indexes = {row[2] for row in cur.fetchall()}
                self.assertIn('ix_group_routing_rules_target', indexes)
                self.assertIn('ix_group_routing_rules_match', indexes)
                cur.execute('SELECT CONSTRAINT_NAME FROM information_schema.TABLE_CONSTRAINTS '
                            'WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND CONSTRAINT_TYPE=%s',
                            ('group_routing_rules', 'CHECK'))
                checks = {row[0] for row in cur.fetchall()}
                self.assertIn('ck_group_routing_rules_priority', checks)
                self.assertIn('ck_group_routing_rules_version', checks)
            finally:
                cur.close()
        finally:
            conn.close()
