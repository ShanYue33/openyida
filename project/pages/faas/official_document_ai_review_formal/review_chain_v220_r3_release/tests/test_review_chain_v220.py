"""Source-bound regression cases for the shared review chain."""
import json
import unittest
from unittest.mock import patch

import amount_reconciliation as ledger
import detail_quality as quality
import review_core as core
import text_evidence
import typo_review
from test_amount_reconciliation_v215 import calc, final, grid, payload


class ReviewChainTests(unittest.TestCase):
    def test_project_repeated_context_onto_local_edit(self):
        original = '并于车间核对记录'
        prefix = '资料由业务部门复核，并'
        body = prefix + original[1:] + '。'
        corrected = prefix + '与车间核对记录'
        proposal = '并' + corrected
        sources = [dict(sourceId='body', complete=True, parts=[body])]
        self.assertEqual(text_evidence.project_to_quote(original, proposal, sources),
                         '并与车间核对记录')
        self.assertEqual(text_evidence.project_to_quote(original, proposal, sources*2), proposal)
        entry = dict(decision='confirmed', reasonCode='defect_confirmed', reason='介词误用',
                     textCheck=dict(kind='ordinary_word', basis='lexical_norm', originalAcceptable=False,
                                    options=[dict(correctedSnippet=proposal, meaningPreserved=True,
                                                  contextSupported=True, reason='恢复语法关系')]))
        result = text_evidence.check(entry, dict(originalSnippet=original), sources)
        self.assertEqual(result['correctedSnippet'], '并与车间核对记录')
        self.assertEqual(body.replace(original, result['correctedSnippet']), corrected+'。')
        entry['textCheck']['options'][0]['correctedSnippet'] = '并'+prefix+'与项目组核对记录'
        self.assertNotEqual(text_evidence.check(entry, dict(originalSnippet=original), sources)['decision'],
                            'confirmed')

    def test_explicit_no_error_requires_consistent_evidence(self):
        quote = '项目资料已归档'
        detail = dict(originalSnippet=quote, rule='W5')
        sources = [dict(sourceId='body', complete=True, parts=[quote])]
        entry = dict(id='x', decision='not_applicable', reasonCode='no_error', reason='原句正确',
                     textCheck=dict(kind='ordinary_word', basis='no_error', options=[], originalAcceptable=True))
        def check(verdict, context):
            return quality.decisions(json.dumps({'verdicts':[verdict]}),
                                     [dict(id='x',detail=detail)],context)['x']['decision']
        self.assertEqual(check(entry, sources), 'not_applicable')
        self.assertEqual(check(dict(entry, decision='uncertain'), sources), 'uncertain')
        self.assertEqual(check(dict(entry, textCheck=dict(entry['textCheck'], originalAcceptable=False)), sources), 'uncertain')
        self.assertEqual(check(entry, [dict(sources[0], complete=False)]), 'uncertain')
        self.assertEqual(check(entry, [dict(sources[0], parts=[quote+quote])]), 'uncertain')

    def test_disabled_pair_does_not_suppress_independent_spelling(self):
        claim = dict(rule='W5', issueTitle='引号不成对', description='引号缺失', suggestion='补齐引号')
        self.assertTrue(core.punctuation_review.pair_only(claim))
        self.assertFalse(core.punctuation_review.pair_only(dict(claim,description='另有错别字')))

    def test_retry_fits_and_persists_failure(self):
        p = payload('项目资料核对。'*175)
        snap = core.review_source_snapshot(p)
        calls = []
        def transport(text, suffix):
            calls.append(len(text))
            windows = json.loads(text.splitlines()[-1])['document_windows']
            return json.dumps(dict(checkedWindowIds=[w['id'] for w in windows] if len(calls)>1 else [],
                                   details=[]))
        state = typo_review.judge(snap, transport, 9000)
        self.assertTrue(state['complete'])
        self.assertLessEqual(max(calls), 9000)
        self.assertEqual(len(state['checkedWindowIds']), state['windowCount'])
        receipt = core.durable_review_check_status(dict(_sourceDiagnostics={'typoReview':state}), {})
        self.assertEqual([x['status'] for x in receipt['w5']['retryTrace']], ['failed','complete'])

    def test_single_window_adapts_to_capacity(self):
        snap = core.review_source_snapshot(payload('核实工作事项。'*250))
        def transport(text,suffix):
            self.assertLessEqual(len(text), 8400)
            windows = json.loads(text.splitlines()[-1])['document_windows']
            return json.dumps(dict(checkedWindowIds=[w['id'] for w in windows],details=[]))
        state = typo_review.judge(snap,transport,8400)
        self.assertTrue(state['complete'])
        self.assertEqual(state['checkedWindows'],state['windowCount'])

    def test_tax_breakdown_and_real_price_error(self):
        note = '<p>价税合计120元，不含税金额100元，税额20元，税率20%。</p>'
        table = grid(['内容','数量（套）','单价（元）','金额（元）'],['设备','4','30','120'],['合计','','','120'])
        report = calc(note+table)
        self.assertEqual([x['status'] for x in report['checks']], ['equal','equal'])
        self.assertFalse(report['pending'])
        bad = calc(note+table.replace('120','110'))
        self.assertEqual(len(bad['details']),1)
        self.assertTrue(calc(note.replace('税率','单价折扣率')+table)['pending'])

    def test_scope_cannot_override_arithmetic(self):
        body = '<p>费用金额按数量乘单价计算，税率为5%。</p>'+grid(
            ['物品','单价（元）','数量','金额（元）'],['材料','40','3','125'])
        def answer(text,**kw):
            q=json.loads(text.splitlines()[-1])['questions'][0]
            return json.dumps({'items':[dict(location=q['location'],decision='comparable',
                                 quote='费用金额按数量乘单价计算', reason='同一行数量和单价')]},ensure_ascii=False)
        result,calls=final(payload(body),reply=answer)
        self.assertEqual((calls,result['amountTablePendingCount'],result['yellowCount']),(1,0,1))
        def unrelated(text,**kw):
            return answer(text,**kw).replace('费用金额按数量乘单价计算','单价（元）')
        result,_=final(payload(body),reply=unrelated)
        self.assertEqual(result['amountTablePendingCount'],1)

    def test_same_row_conversion_and_rate_claim(self):
        body = grid(['项目','结算金额USD','结算金额RMB','汇率'],['运费','2万','14.4万','USD 7.2，GBP 8.5'])
        claim = dict(rule=ledger.RULE,issueTitle='汇率对应不明确',description='结算金额的汇率对应关系不明确',
                     originalSnippet='USD 7.2，GBP 8.5',location='正文表格T1第2行第4列',
                     riskLevel='黄色预警',suggestion='核对汇率',handleType='人工确认')
        result,calls = final(payload(body),[claim])
        self.assertEqual((calls,result['yellowCount'],result['amountTablePendingCount']),(0,0,0))
        result,calls = final(payload(body.replace('14.4万','15.4万')),[claim])
        self.assertEqual((calls,result['yellowCount']),(0,1))
        self.assertIn('汇率换算',result['details'][0]['issueTitle'])
        self.assertIsNone(ledger.equation_for(dict(claim,location='正文表格T1第3行第4列'),calc(body)))
        self.assertIsNone(ledger.equation_for(dict(claim,description='汇率对应不明确，另有合同金额问题'),calc(body)))

    def test_conversion_direction_and_explicit_units(self):
        table = grid(['项目','处理金额USD','处理金额RMB','汇率'],['运费','2万美元','14.4万元','USD 7.2，GBP 8.5'])
        body = '<p>拟按表列金额结算。金额按当月汇率折算为人民币。</p>'+table
        self.assertEqual(calc(body)['checks'][0]['status'], 'equal')
        self.assertEqual(len(calc(body.replace('14.4万元','15.4万元'))['details']), 1)
        for bad in (body.replace('美元','欧元'), body.replace('万元','万美元'),
                    body.replace('人民币。','人民币，另加手续费。'),
                    body.replace('当月汇率','约定汇率7.5'),
                    body.replace('人民币。','人民币并四舍五入。')):
            report = calc(bad)
            self.assertFalse(report['checks'])
            self.assertTrue(report['pending'])

    def test_whole_row_conversion_claim(self):
        table = grid(['项目','结算金额USD','结算金额RMB','汇率'],['运费','2万美元','15.4万元','USD 7.2，GBP 8.5'])
        claim = dict(rule='L4', issueTitle='结算金额与汇率折算结果不一致',
                     description='同一行结算金额与汇率折算结果存在差异',
                     originalSnippet='运费 2万美元 15.4万元 USD 7.2，GBP 8.5',
                     location='正文表T1行2', riskLevel='红色风险',
                     suggestion='核对汇率与金额', handleType='修改后再提交')
        report = calc(table)
        self.assertEqual(ledger.equation_for(claim,report)['status'], 'difference')
        result,calls = final(payload(table), [claim])
        self.assertEqual((calls,result['yellowCount'],result['amountReviewPendingCount']),(0,1,0))
        for other in (dict(claim,location='正文表T1行3'),dict(claim,location='正文表T2行2'),
                      dict(claim,originalSnippet='运费 2万美元 15.4万元'),
                      dict(claim,description='结算金额汇率与附件不一致')):
            self.assertIsNone(ledger.equation_for(other,report))
        self.assertIsNone(ledger.equation_for(claim,calc(table+table)))

    def test_ambiguous_rate_and_role_are_not_assumed(self):
        table = grid(['项目','结算金额EUR','结算金额RMB','汇率'],['物流','3万','24万','EUR 8'])
        for bad in (table.replace('EUR 8','EUR 8，EUR 7'),table.replace('EUR 8','USD 8'),
                    table.replace('EUR 8','8'),table.replace('结算金额RMB','申请金额RMB')):
            self.assertFalse(calc(bad)['checks'])
        self.assertEqual(calc(table)['checks'][0]['status'],'equal')
        self.assertEqual(calc(table.replace('24万','240000'))['checks'][0]['status'],'equal')

    def test_normal_and_uncertain_transport(self):
        snap = core.review_source_snapshot(payload('资料已按要求归档。'))
        def unavailable(*args):
            raise TimeoutError()
        state = typo_review.judge(snap, unavailable, 9000)
        self.assertFalse(state['complete'])
        self.assertEqual(state['attempts'][0]['error'],'TimeoutError')
        self.assertEqual(state['calls'],1)
