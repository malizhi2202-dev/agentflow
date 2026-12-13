import unittest
from tests._auth_harness import AuthHarness
from models.user import AppUser


class BudgetPolicyTests(AuthHarness, unittest.TestCase):
    users = [('root','admin'), ('alice','member')]

    def test_workspace_admin_can_adjust_valid_policy(self):
        admin, member = self.client('root'), self.client('alice')
        for uid, role in self.users:
            self.db.add(AppUser(id=uid,name=uid,role=role,active=True))
        self.db.commit()
        url = '/api/observability/budgets'
        self.assertEqual(member.put(url+'/policy', json={'max_loops':10}).status_code,403)
        self.assertEqual(admin.put(url+'/policy', json={'context_tokens':10}).status_code,400)
        response = admin.put(url+'/policy', json={'max_loops':10})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(admin.get(url).json()['policy']['max_loops'],10)
        self.assertTrue(admin.get(url).json()['can_manage'])
        self.assertEqual(member.get(url).status_code,403)

    def test_context_reserves_output_before_launch(self):
        from services.context_compaction import prepare_budget_messages
        from services.token_budgets import BudgetDenied
        budget = dict(context_tokens=5000, remaining_tokens=5000, loop_tokens=1100,
                      compact_at_tokens=3000, output_tokens=1000)
        with self.assertRaises(BudgetDenied):
            prepare_budget_messages([dict(role='user',content='文'*300)],budget)
