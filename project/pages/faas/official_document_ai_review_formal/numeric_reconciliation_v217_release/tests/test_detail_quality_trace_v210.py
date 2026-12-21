import json
import unittest
from unittest.mock import patch

from test_repeated_text import c, detail, payload
import text_claims


class DetailQualityTraceTests(unittest.TestCase):
    def candidate(self):
        p = payload('资料难以满足交付需求特申请补充设备，具体如下。')
        item = detail('难以满足交付需求特申请补充设备', rule='W5',
                      issueTitle='文字衔接及标点问题',
                      description='需求与特申请之间疑似缺少断句标点。')
        snapshot, state = c.detail_quality_state(p)
        row = c.detail_quality.candidate(item, [], snapshot)
        row['atomicTextClaims'] = True
        row['reasons'] = ['cross_rule_atomic_semantics']
        state['pending'][row['id']] = row
        return p, state, row

    def test_invalid_batch_is_retried_individually_without_false_risk(self):
        p, state, row = self.candidate()
        parsed = {'parseSuccess': True, 'details': []}
        calls = []

        def answer(prompt, **kwargs):
            calls.append(kwargs['request_id'])
            if len(calls) < 3:
                return '{"verdicts":[]}'
            candidate_id = json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            return json.dumps({'verdicts': [{'id': candidate_id, 'complete': True,
                'claims': [{'kind': 'normal', 'reason': '独立复核未能证明有必需的文字改动。'}]}]},
                ensure_ascii=False)

        with patch.object(c, 'call_dingtalk_ai', side_effect=answer):
            c.repair_detail_quality_candidates(p, parsed, 'offline')
        self.assertEqual(len(calls), 3)
        self.assertEqual(parsed['detailQualityPendingCount'], 0)
        self.assertEqual(parsed['details'], [])
        diagnostics = p['_sourceDiagnostics']['detailQuality']
        self.assertEqual(diagnostics['pendingCount'], 0)
        self.assertEqual([x['stage'] for x in diagnostics['attempts']],
                         ['initial', 'format_retry', 'single_retry'])

    def test_evidence_insufficient_stays_pending_with_reason(self):
        p, state, row = self.candidate()
        parsed = {'parseSuccess': True, 'details': []}
        calls = []

        def answer(prompt, **kwargs):
            calls.append(kwargs['request_id'])
            candidate_id = json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            return json.dumps({'verdicts': [{'id': candidate_id, 'complete': False,
                'claims': [{'kind': 'normal', 'reason': '原文证据不足。'}]}]}, ensure_ascii=False)

        with patch.object(c, 'call_dingtalk_ai', side_effect=answer):
            c.repair_detail_quality_candidates(p, parsed, 'offline')
        self.assertEqual(len(calls), 2)
        self.assertEqual(parsed['detailQualityPendingCount'], 1)
        self.assertEqual(state['pending'][row['id']]['lastReasonCode'],
                         'candidate_review_incomplete')
        self.assertEqual(p['_sourceDiagnostics']['detailQuality']['pending'][0]
                         ['lastReasonCode'], 'candidate_review_incomplete')
        c.refresh_parsed_review_counts(parsed)
        self.assertEqual(parsed['reviewConclusion'], '待确认')
        self.assertIn('独立复核证据不足', parsed['riskSummary'])

    def test_model_failure_stays_pending_and_is_not_counted_as_pass(self):
        p, state, row = self.candidate()
        parsed = {'parseSuccess': True, 'details': []}
        with patch.object(c, 'call_dingtalk_ai', side_effect=TimeoutError('offline timeout')):
            c.repair_detail_quality_candidates(p, parsed, 'offline')
        c.refresh_parsed_review_counts(parsed)
        self.assertEqual(parsed['detailQualityPendingCount'], 1)
        self.assertEqual(parsed['reviewConclusion'], '待确认')
        self.assertIn('复核调用失败', parsed['riskSummary'])
        self.assertEqual(state['pending'][row['id']]['lastReasonCode'],
                         'model_call_or_validation_failed')

    def test_source_edit_is_still_required_for_atomic_acceptance(self):
        p, state, row = self.candidate()
        snapshot = c.review_source_snapshot(p)
        raw = json.dumps({'verdicts': [{'id': row['id'], 'complete': True,
            'claims': [{'kind': 'other', 'sourceId': 'body',
                        'exactQuote': '不存在的引文', 'occurrence': 1,
                        'replacement': '不存在，的引文', 'issueTitle': '标点问题',
                        'description': '缺少断句标点。', 'suggestion': '补充标点。'}]}]},
            ensure_ascii=False)
        accepted = text_claims.decisions(raw, [row], snapshot, [], {}, [])
        self.assertEqual(accepted, {})
        self.assertEqual(text_claims.unresolved_reasons(raw, [row], accepted)[row['id']],
                         'source_edit_or_claim_unverified')

    def test_multi_edit_replies_become_source_bound_retry_hints_only(self):
        p = payload('上费用入对应产品成本摊销。')
        snapshot, state = c.detail_quality_state(p)
        item = detail('上费用入对应产品成本摊销', rule='W5',
                      issueTitle='疑似漏字', description='句首和费用入账动作疑似缺字。')
        row = c.detail_quality.candidate(item, [], snapshot)
        row['atomicTextClaims'] = True
        row['reasons'] = ['cross_rule_atomic_semantics']
        state['pending'][row['id']] = row
        def reply(quote):
            return json.dumps({'verdicts': [{'id': row['id'], 'complete': True,
                'claims': [{'kind': 'other', 'sourceId': 'body', 'exactQuote': quote,
                            'occurrence': 1, 'replacement': '上述费用计入对应产品成本摊销',
                            'issueTitle': '疑似漏字', 'description': '两处可能缺字。',
                            'suggestion': '核对两处。'}]}]}, ensure_ascii=False)
        raw=reply('上费用入对应产品成本摊销')
        self.assertEqual(text_claims.decisions(raw,[row],snapshot,[],{},[]),{})
        hints=text_claims.multi_edit_hints(raw,[row],snapshot)
        self.assertEqual(len(hints[row['id']][0]['proposedSites']),2)
        self.assertEqual(text_claims.multi_edit_hints(reply('不存在的原句'),[row],snapshot),{})
        prompts=[]
        def answer(prompt,**kwargs):
            prompts.append(prompt)
            candidate_id=json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            return raw.replace(row['id'],candidate_id)
        parsed={'parseSuccess':True,'details':[]}
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):
            c.repair_detail_quality_candidates(p,parsed,'offline')
        self.assertEqual(parsed['detailQualityPendingCount'],1)
        self.assertEqual(parsed['details'],[])
        self.assertEqual(len(prompts),4)
        self.assertIn('unverifiedEditSites',prompts[1])
        self.assertIn('unverifiedEditSites',prompts[2])
        self.assertIn('proposedSites',prompts[2])
        self.assertIn('unverifiedSite',prompts[3])

    def test_one_verified_site_survives_when_other_site_is_unverified(self):
        p=payload('上费用入对应产品成本摊销。')
        snapshot,state=c.detail_quality_state(p)
        item=detail('上费用入对应产品成本摊销',rule='W5',issueTitle='疑似漏字',
                    description='句首与入账动作疑似文字不完整。')
        row=c.detail_quality.candidate(item,[],snapshot)
        row['atomicTextClaims']=True;row['reasons']=['cross_rule_atomic_semantics']
        state['pending'][row['id']]=row
        quote='上费用入对应产品成本摊销'
        def atomic(identifier,replacement):
            return json.dumps({'verdicts':[{'id':identifier,'complete':True,'claims':[
                {'kind':'other','sourceId':'body','exactQuote':quote,'occurrence':1,
                 'replacement':replacement,'issueTitle':'句首漏字',
                 'description':'原文句首缺少必要的指代文字，影响原意。',
                 'suggestion':'在原文句首补字。'}]}]},ensure_ascii=False)
        def answer(prompt,**kwargs):
            ident=json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            request=kwargs['request_id']
            if '-detail-quality-site-' in request:
                return atomic(ident,'上述费用入对应产品成本摊销')
            if request.endswith('-detail-quality-2'):
                return json.dumps({'verdicts':[{'id':ident,'decision':'confirmed',
                    'reasonCode':'defect_confirmed','reason':'原文句首指代文字不完整，需补足。',
                    'detail':{'issueTitle':'句首缺字','description':'原文句首缺字。',
                              'suggestion':'补全句首指代。'},
                    'textCheck':{'kind':'ordinary_word','basis':'lexical_norm',
                        'originalAcceptable':False,'options':[
                            {'correctedSnippet':'上述费用计入对应产品成本摊销',
                             'meaningPreserved':True,'contextSupported':True,'reason':'补字恢复指代。'},
                            {'correctedSnippet':'以上费用计入对应产品成本摊销',
                             'meaningPreserved':True,'contextSupported':True,'reason':'另一补法也保留原意。'}]}}]},
                    ensure_ascii=False)
            return atomic(ident,'上述费用计入对应产品成本摊销')
        parsed={'parseSuccess':True,'details':[]}
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):
            c.repair_detail_quality_candidates(p,parsed,'offline')
        self.assertEqual(len(parsed['details']),1)
        self.assertEqual(parsed['details'][0]['rule'],'W5 错别字与文字准确性')
        self.assertEqual(parsed['detailQualityPendingCount'],1)
        self.assertIn('independent_site_unverified',parsed['detailQualityPendingReasonCodes'])

    def test_source_bound_punctuation_survives_targeted_retry(self):
        p, _, _ = self.candidate()
        parsed = {'parseSuccess': True, 'details': []}
        calls = []

        def answer(prompt, **kwargs):
            calls.append(kwargs['request_id'])
            if len(calls) < 3:
                return '{"verdicts":[]}'
            candidate_id = json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            return json.dumps({'verdicts': [{'id': candidate_id, 'complete': True,
                'claims': [{'kind': 'other', 'sourceId': 'body',
                            'exactQuote': '需求特申请', 'occurrence': 1,
                            'replacement': '需求，特申请', 'issueTitle': '缺少断句标点',
                            'description': '两项意思之间缺少必要的断句标点。',
                            'suggestion': '在需求后加逗号。'}]}]}, ensure_ascii=False)

        with patch.object(c, 'call_dingtalk_ai', side_effect=answer):
            c.repair_detail_quality_candidates(p, parsed, 'offline')
        c.apply_final_source_boundary(p, parsed)
        self.assertEqual(parsed['detailQualityPendingCount'], 0)
        self.assertEqual(len(parsed['details']), 1)
        self.assertIn('需求特申请', parsed['details'][0]['originalSnippet'])
        self.assertEqual(parsed['details'][0]['rule'], 'K4 标点与文字表述规范')

    def test_summary_log_includes_bounded_quality_and_w5_diagnostics(self):
        p, _, _ = self.candidate()
        parsed = {'parseSuccess': True, 'details': []}
        c.apply_detail_quality_gate(p, parsed)
        p['_sourceDiagnostics']['typoReview'] = {'complete': False,
            'windowCount': 2, 'checkedWindowIds': ['B1'], 'failures': ['unchecked_windows']}
        p['_sourceDiagnostics']['omissionReview'] = {'complete': True,
            'sentenceCount': 1, 'checkedSentenceIds': ['B1-S1'], 'failures': []}
        logged = c.review_detail_count_log_detail(parsed, p)
        self.assertEqual(logged['detailQuality']['pendingCount'], 1)
        self.assertEqual(logged['typoReview']['checkedWindowIds'], ['B1'])
        self.assertEqual(logged['omissionReview']['complete'], True)

    def test_incomplete_reason_codes_are_durable_without_raw_model_reply(self):
        p, _, _ = self.candidate()
        parsed = {'parseSuccess': True, 'details': []}
        c.apply_detail_quality_gate(p, parsed)
        p['_sourceDiagnostics']['detailQuality']['pending'][0]['lastReasonCode'] = \
            'source_edit_or_claim_unverified'
        p['_sourceDiagnostics']['typoReview'] = {'complete': False,
            'windowCount': 2, 'checkedWindowIds': ['B1'],
            'failures': ['unchecked_windows']}
        status = c.durable_review_check_status(p, dict(parsed, typoReviewIncomplete=True))
        self.assertEqual(status['pending'][0]['lastReasonCode'],
                         'source_edit_or_claim_unverified')
        self.assertEqual(status['w5']['checkedWindowIds'], ['B1'])
        self.assertNotIn('rawResponse', json.dumps(status))
        with patch.object(c, 'resolve_current_todo_context', return_value={}), \
             patch.object(c, 'current_todo_visibility_is_other_task', return_value=False):
            c.prepare_flow_compensation_task(p, dict(parsed, typoReviewIncomplete=True),
                                             'pass_to_review', 'AI审查完成', 1)
        self.assertEqual(p['_flowCompensationTask']['reviewCheckStatus'], status)


if __name__ == '__main__':
    unittest.main()
