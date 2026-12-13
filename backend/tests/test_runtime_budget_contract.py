import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))


class RuntimeBudgetContractTests(unittest.TestCase):
    def test_run_guard_tracks_deltas_and_identical_tools(self):
        from runtime_budget_contract import RunGuard
        guard = RunGuard(dict(loop_tokens=100, max_loops=2))
        totals = {'input_tokens':50000}
        guard.observe(totals, {}, {'inputTokens':10})
        guard.observe(totals, totals, {'inputTokens':10})
        self.assertIsNone(guard.reason)
        guard.observe({'input_tokens':50090}, totals, {})
        self.assertEqual(guard.reason, 'max_loops')
        guard = RunGuard(dict(loop_tokens=100))
        guard.observe({'input_tokens':50101}, totals, {})
        self.assertEqual(guard.reason, 'loop_tokens')
        guard = RunGuard(dict(stall_limit=2))
        for key in ('a', 'b', 'b'):
            guard.tool(key)
        self.assertEqual(guard.reason,'stall_limit')

    def test_entry_points_do_not_share_unsupported_flags(self):
        from runtime_budget_contract import discover_capabilities, cli_budget_args
        caps=discover_capabilities('claude_code','print','--max-turns --max-budget-usd --output-format')
        policy={'output_tokens':2000,'compact_at_tokens':45000,'remaining_tokens':64000}
        self.assertIn('turn_limit',caps)
        self.assertNotIn('native_compaction',caps)
        self.assertEqual(cli_budget_args('claude_code','print',caps,policy),['--max-turns','16'])
        self.assertEqual(cli_budget_args('hermes','exec',[],policy),[])
        self.assertEqual(cli_budget_args('codex','custom-profile',[],policy),[])

    def test_codex_configuration_only_after_schema_discovery(self):
        from runtime_budget_contract import discover_capabilities, cli_budget_args
        caps=discover_capabilities('codex','app-server','--config','{"model_auto_compact_token_limit": {}, "model_context_window": {}}')
        args=cli_budget_args('codex','app-server',caps,{'compact_at_tokens':45000,'context_tokens':65536})
        self.assertIn('model_auto_compact_token_limit=45000',args)
        self.assertEqual(cli_budget_args('codex','exec',[],{}),[])
        self.assertEqual(cli_budget_args('codex','exec',caps,{'compact_at_tokens':45000}),[])

    def test_platform_compaction_retains_goal_and_sources_for_all_runtimes(self):
        from services.context_compaction import compact_messages
        messages=[{'role':'system','content':'Do actual work'}, {'role':'user','content':'Original goal'}]
        messages += [{'role':'user','content':'tool '+str(i)+' '+('x'*6000)} for i in range(12)]
        compacted,checkpoint=compact_messages(messages,trigger_tokens=500,target_tokens=4000)
        self.assertEqual(compacted[1]['content'],'Original goal')
        self.assertLess(sum(len(x['content']) for x in compacted),sum(len(x['content']) for x in messages))
        self.assertEqual(checkpoint['original_messages'],14)
        self.assertEqual(compacted[-1],messages[-1])
        self.assertTrue(checkpoint['source_sha256'])
