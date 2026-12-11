import unittest
from types import SimpleNamespace


class DecisionPairMathTests(unittest.TestCase):
    def test_metadata_failure_does_not_mask_both_inference_failures(self):
        from unittest.mock import patch
        from services.decision_pairs import run_group_decision
        from services.observability import TraceContext,bind_context
        primary=ValueError('primary private error');primary.decision_source_key='small'
        original=RuntimeError('baseline private error');original.decision_source_key='base'
        model={'budget_tokens':512,'candidate_version':'b'*64,'decision_binding':{
            'conversation_id':1,'revision':1,'model_id':1,'name':'local','kind':'ollama',
            'base_url':'http://127.0.0.1:11434','api_key_encrypted':''}}
        context=TraceContext(trace_id='c'*32,owner_id='alice',workspace_id=1,conversation_id=1,group_id=1)
        with bind_context(context),patch('services.decision_pairs.claim_pair',return_value=(True,'pair')),patch(
                'services.decision_runtime.complete_decision',side_effect=primary),patch(
                'services.decision_runtime.complete_baseline',side_effect=original),patch(
                'services.decision_pairs._save_report',side_effect=RuntimeError('metadata')) as save:
            with self.assertRaises(RuntimeError) as caught:
                run_group_decision(None,model,{'source':{'message_id':1}},'request')
        self.assertIs(caught.exception,original)
        report=save.call_args.args[2]
        self.assertEqual(report['candidate_keys'],['small','base'])
        self.assertEqual(report['status'],'incomplete')
        self.assertNotIn('private error',str(report))

    def test_valid_primary_only_calls_baseline_when_paired(self):
        from services.decision_pairs import run_decision_path
        from services.decision_runtime import DecisionPayload
        calls=[]
        def value(key):
            result=DecisionPayload(intent='task',candidate_ids=[3],reason=key)
            result.source_key=key;return result
        def primary():calls.append('primary');return value('small')
        def baseline():calls.append('baseline');return value('base')
        result,report=run_decision_path(primary,baseline,lambda x:x,paired=False)
        self.assertEqual(calls,['primary']);self.assertEqual(result.source_key,'small')
        calls.clear()
        result,report=run_decision_path(primary,baseline,lambda x:x,paired=True)
        self.assertEqual(calls,['primary','baseline'])
        self.assertEqual(result.source_key,'small');self.assertTrue(report['agreement'])

    def test_invalid_candidate_reuses_one_baseline_and_counts_it_as_fallback(self):
        from services.decision_pairs import run_decision_path
        from services.decision_runtime import DecisionPayload
        calls=[]
        def primary():
            result=DecisionPayload(intent='invalid');result.source_key='small';return result
        def baseline():
            calls.append('baseline');result=DecisionPayload(intent='task');result.source_key='base';return result
        def validate(value):
            if value['intent']=='invalid':raise ValueError('invalid schema')
            return value
        result,report=run_decision_path(primary,baseline,validate,paired=True)
        self.assertEqual(calls,['baseline']);self.assertEqual(result.source_key,'base')
        self.assertEqual(report['candidate_keys'],['small','base'])
        self.assertEqual(report['baseline_key'],'base')
        self.assertEqual(report['primary_status'],'invalid_decision')
        self.assertIsNone(report['agreement'])
    def test_fallback_cost_is_in_candidate_and_negative_savings_are_retained(self):
        from services.decision_pairs import summarize_pair
        pair=SimpleNamespace(candidate_keys=['small','baseline'],baseline_key='baseline',agreement=None)
        metrics={'small':{'total_tokens':40,'duration_ms':100},'baseline':{'total_tokens':100,'duration_ms':200}}
        result=summarize_pair(pair,metrics)
        self.assertEqual(result['candidate_tokens'],140)
        self.assertEqual(result['baseline_tokens'],100)
        self.assertEqual(result['token_delta'],-40)
        self.assertEqual(result['candidate_ms'],300)
        self.assertEqual(result['latency_delta_ms'],-100)
        self.assertAlmostEqual(result['speedup_rate'],-0.5)
        self.assertIsNone(result['correct'])

    def test_missing_usage_or_zero_baseline_remains_unknown(self):
        from services.decision_pairs import summarize_pair
        pair=SimpleNamespace(candidate_keys=['small'],baseline_key='baseline',agreement=True)
        result=summarize_pair(pair,{'small':{'total_tokens':None,'duration_ms':5},
            'baseline':{'total_tokens':7,'duration_ms':0}})
        self.assertIsNone(result['token_delta'])
        self.assertIsNone(result['speedup_rate'])
        missing=summarize_pair(pair,{'baseline':{'total_tokens':7,'duration_ms':10}})
        self.assertIsNone(missing['candidate_ms'])
        self.assertIsNone(missing['candidate_tokens'])

    def test_duplicate_candidate_key_is_not_charged_twice(self):
        from services.decision_pairs import summarize_pair
        pair=SimpleNamespace(candidate_keys=['small','small'],baseline_key='baseline',agreement=True)
        r=summarize_pair(pair,{'small':{'total_tokens':8,'duration_ms':5},
            'baseline':{'total_tokens':20,'duration_ms':10}})
        self.assertEqual(r['candidate_tokens'],8)
        self.assertEqual(r['token_delta'],12)
