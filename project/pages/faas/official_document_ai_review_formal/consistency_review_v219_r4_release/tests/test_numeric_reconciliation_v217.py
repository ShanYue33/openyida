"""The shared numeric ledger checks explicit original assertions once."""
import copy
import json
import unittest
from unittest.mock import patch

import amount_reconciliation as arithmetic
import review_core as core
from test_amount_reconciliation_v215 import calc, final, grid, payload, periodic


class NumericReconciliationTests(unittest.TestCase):
    def test_original_inventory_pattern(self):
        p=payload('处理要求：\n将库存物料 23040 + 3840 = 27880 pcs 退至隔离库位。')
        result,calls=final(p)
        detail,=result['details']
        self.assertEqual((result['redCount'],result['yellowCount'],calls),(0,1,0))
        self.assertEqual(detail['originalSnippet'],'23040 + 3840 = 27880 pcs')
        self.assertIn('26880',detail['description'])
        self.assertIn('1000',detail['description'])
        self.assertTrue(detail['location'].startswith('正文第2行'))
        ref=detail['sourceRef']
        source=core.review_source_snapshot(p)['records'][1]['text']
        self.assertEqual(source[ref['start']:ref['end']],detail['originalSnippet'])
        status=core.durable_review_check_status(p,result)['amountReview']
        self.assertEqual((status['checkedParagraphEquations'],status['checkedTableRelations'],
                          status['checkedEquations'],status['calls']),(1,0,1,0))

    def test_correct_and_inexact_values(self):
        valid=('3600+2300=5900 pcs','1,200+2,300=3,500 元','0.1+0.2=0.3',
               '1-2=-1','12×3=36台','8÷2=4','1+2*3=7 pcs',
               '1kg+500g=1.5kg','1/4=25%','10*20%=2','2%+3%=5%',
               '(1+2)*3=9','1-(2+3)=-4','(1kg+500g)*2=3kg','（1+(2+3)=6）')
        for equation in valid:
            with self.subTest(equation=equation):
                report=calc('本次计算：'+equation+'。')
                self.assertEqual([x['status'] for x in report['checks']],['equal'])
                self.assertFalse(report['details'] or report['pending'])
        for equation in ('3-2=4件','1kg+500g=3kg','2*3=7元','1/4=30%','20%+3%=25%',
                         '(1+2)*3=10','1-(2+3)=-3','（1+2=4）'):
            with self.subTest(equation=equation):
                report=calc(equation)
                self.assertEqual([x['status'] for x in report['checks']],['difference'])
                self.assertEqual(len(report['details']),1)

    def test_no_unsupported_unit_or_rounding_assertion(self):
        for equation, reason in (('1箱+2件=3件','inline_unit_ambiguous'),
                                 ('1kg+2=3g','inline_unit_ambiguous'),
                                 ('1/3=0.33','inline_rounding_ambiguous'),
                                 ('1kg+500g=2kg','inline_rounding_ambiguous'),
                                 ('1+2=4kg/件','inline_expression_ambiguous'),
                                 ('((1+2=4)','inline_expression_ambiguous'),
                                 ('1÷0=3','inline_division_zero'),
                                 ('约1+2=4','inline_rounding_ambiguous')):
            with self.subTest(equation=equation):
                result,calls=final(payload(equation))
                self.assertEqual((result['yellowCount'],result['amountInlinePendingCount'],calls),(0,1,0))
                self.assertEqual(result['reviewConclusion'],'待确认')
                self.assertIn('算式复算待核实',result['riskSummary'])
                self.assertEqual(result['amountTablePendingCount'],0)

    def test_non_assertions_and_source_boundaries(self):
        report=calc('型号：A-1+2=4。日期2026-12-21=1。示例1+2=4，应为3。')
        self.assertFalse(report['checks'] or report['pending'])
        p=payload('<p>1+2</p><p>=4</p>',title='1+2=4')
        p['attachmentTitles']=['1+2=4.pdf']
        result,calls=final(p)
        self.assertEqual((result['yellowCount'],calls),(0,0))
        report=calc(grid(['1+2','=4'],['正常','1+2=3']))
        self.assertEqual(len(report['checks']),1)
        self.assertFalse(report['details'])

    def test_real_assertions_after_contract_or_correction_language(self):
        for body in ('按合同约定：200+100=400元。','申请将本次数量改为 1+2=4件。'):
            with self.subTest(body=body):
                report=calc(body)
                self.assertEqual(len(report['details']),1)
                self.assertFalse(report['pending'])

    def test_one_ledger_for_table_equations_and_paragraph(self):
        p=payload('<p>库存 30+10=41件。</p>'+periodic()+
                  grid(['备注','3+3=7'],['备注','2+2=4']))
        result,calls=final(p)
        self.assertEqual((result['yellowCount'],calls),(3,0))
        status=core.durable_review_check_status(p,result)['amountReview']
        self.assertEqual((status['checkedParagraphEquations'],status['checkedCellEquations'],
                          status['checkedTableRelations'],status['checkedEquations']),(1,2,3,6))
        self.assertEqual(status['propagated'],1)
        self.assertTrue(any('正文表格T2第1行第2列' in x['location'] for x in result['details']))

    def test_identical_occurrences_are_retained_before_grouping(self):
        p=payload('1+2=4；1+2=4。')
        parsed={'details':[]}
        with patch.object(core,'call_dingtalk_ai',side_effect=AssertionError):
            core.run_amount_conflict_review(p,parsed,'test')
            core.apply_final_source_boundary(p,parsed)
        self.assertEqual(len(parsed['details']),2)
        self.assertEqual(len({x['sourceRef']['start'] for x in parsed['details']}),2)
        core.apply_issue_group_presentation(parsed)
        self.assertEqual(parsed['yellowCount'],1)
        self.assertEqual(len(parsed['details'][0]['_groupOccurrences']),2)

    def test_model_pure_arithmetic_claim_deduplicates_with_no_ai_call(self):
        detail=dict(issueTitle='加总计算有误',description='库存明细相加与算式结果不一致。',
                    rule='K2 数字与序号表述规范',location='正文',riskLevel='红色风险',
                    originalSnippet='23040 + 3840 = 27880 pcs',
                    suggestion='核对原始数据',handleType='人工确认')
        p=payload('库存：'+detail['originalSnippet'])
        result,calls=final(p,[detail])
        self.assertEqual((result['yellowCount'],result['redCount'],calls),(1,0,0))
        self.assertEqual(result['details'][0]['rule'],arithmetic.RULE)
        report=core.table_amount_review(p,core.review_source_snapshot(p))
        unrelated=dict(detail,description='算式金额与标题金额不一致。')
        self.assertIsNone(arithmetic.equation_for(unrelated,report))
        self.assertIsNone(arithmetic.equation_for(dict(detail,originalSnippet='27880'),report))
        self.assertIsNone(arithmetic.equation_for(dict(detail,originalSnippet='123040 + 3840 = 27880 pcs'),report))

    def test_w5_verified_numeric_replacement_routes_only_exact_result(self):
        for body,old,new in [('库存 40+10=60件。','60','50'),
                             (grid(['品名','数量','单价（元）','金额（元）'],['展架','4','75.00','310.00']),'310.00','300.00'),
                             ('复测比例 1÷4=30%。','30%','25%')]:
            with self.subTest(body=body):
                p=payload(body)
                snap=core.review_source_snapshot(p);report=core.table_amount_review(p,snap)
                source=next(x for x in snap['records'] if x['kind']=='body')
                quote=source['text'];at=quote.index(old)
                d=dict(rule='W5 文字',originalSnippet=quote,description='按原式和计算关系应核对结果。',
                       sourceRef=dict(sourceId='body',start=0,end=len(quote),snapshotSha256=snap['sha256']),
                       _w5Edit=dict(sourceId='body',start=at,typo=old,replacement=new))
                self.assertEqual(arithmetic.verified_numeric_edit(d,report)['status'],'difference')
                for changed in (dict(d['_w5Edit'],start=at+1),dict(d['_w5Edit'],replacement='999'),
                                dict(d['_w5Edit'],replacement='编造')):
                    self.assertIsNone(arithmetic.verified_numeric_edit(dict(d,_w5Edit=changed),report))
                self.assertIsNone(arithmetic.verified_numeric_edit(dict(d,description='附件金额与正文不一致。'),report))
                self.assertIsNone(arithmetic.verified_numeric_edit(dict(d,sourceRef=dict(d['sourceRef'],snapshotSha256='stale')),report))

    def test_w5_alias_on_correct_equation_preserves_independent_text_claim(self):
        p=payload('库存数量 40+10=50件。')
        snap=core.review_source_snapshot(p);report=core.table_amount_review(p,snap)
        quote=p['bodyText'];at=quote.index('50')
        d=dict(rule='W5',originalSnippet=quote,description='算式结果计算错误。',
               sourceRef=dict(sourceId='body',start=0,end=len(quote),snapshotSha256=snap['sha256']),
               _w5Edit=dict(sourceId='body',start=at,typo='50',replacement='60'))
        self.assertEqual(arithmetic.verified_numeric_edit(d,report)['status'],'equal')
        self.assertIsNone(arithmetic.verified_numeric_edit(dict(d,description='按库存台账实际数量核实。'),report))
        self.assertIsNone(arithmetic.verified_numeric_edit(dict(d,_w5Edit=dict(sourceId='body',start=0,typo='库存',replacement='存库')),report))

    def test_real_table_w5_reply_is_routed_in_normal_pipeline(self):
        body=grid(['物品','计量单位','数量','单价（元/件）','金额（元）'],
                  ['展架','件','4','75.00','310.00'],['底座','件','2','45.00','90.00'],['合计','','','','400.00'])
        p=payload(body)
        quote='展架\n件\n4\n75.00\n310.00'
        def reply(prompt,request_id='',**kwargs):
            data=json.loads(prompt.splitlines()[-1])
            if '-w5-omission-' in request_id:
                return json.dumps(dict(checkedSentenceIds=[x['id'] for x in data['sentences']],candidates=[]))
            if '-w5-' in request_id:
                windows=data['document_windows']
                details=[dict(windowId=x['id'],originalSnippet=quote,occurrence=1,typo='310.00',replacement='300.00',
                     riskLevel='红色风险',description='展架数量4件、单价75.00元，金额应为300.00元，原文误写为310.00元，属于关键金额文字错误。')
                    for x in windows if quote in x['text']]
                return json.dumps(dict(checkedWindowIds=[x['id'] for x in windows],details=details))
            self.fail('Numeric alias invoked an unnecessary model call '+request_id)
        with patch.object(core,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}), \
             patch.object(core,'call_dingtalk_ai',side_effect=reply) as model, \
             patch.object(arithmetic,'reconcile',wraps=arithmetic.reconcile) as ledger:
            result=core.run_ai_review_pipeline(p,'table-alias')
        self.assertEqual((ledger.call_count,result['redCount'],result['yellowCount'],result['detailQualityPendingCount']),(1,0,1,0))
        self.assertEqual(p['_sourceDiagnostics']['typoReview']['numericAliasCount'],1)
        self.assertEqual(result['details'][0]['originalSnippet'],'310.00')
        self.assertTrue(all('-w5-' in x.kwargs['request_id'] for x in model.call_args_list))

    def test_shared_cache_and_legacy_formula_guard(self):
        p=payload('费用合计 1+2=3元')
        d=dict(issueTitle='金额格式',description='公式而非金额数值。',rule='D1',
               location='正文',riskLevel='黄色预警',originalSnippet='1+2=3元',
               suggestion='核对',handleType='人工确认')
        parsed={'details':[d]}
        with patch.object(arithmetic,'reconcile',wraps=arithmetic.reconcile) as calls:
            core.apply_d1_formula_guard(p,parsed)
            core.run_amount_conflict_review(p,parsed,'test')
            core.apply_final_source_boundary(p,parsed)
            core.apply_amount_pending_status(p,parsed)
            self.assertEqual(calls.call_count,1)
            self.assertFalse(parsed['details'])
            p['bodyText']='费用合计 1+2=4元'
            core.apply_final_source_boundary(p,parsed)
            self.assertEqual(calls.call_count,2)
            self.assertEqual(len(parsed['details']),1)

    def test_normal_pipeline_with_empty_initial_ai_details(self):
        p=payload('库存 40+10=60件。')
        # Use the normal shared orchestration, with only the initial AI
        # response and pre-existing W5 calls replaced by valid replies.
        def existing_w5(prompt,request_id='',**kwargs):
            data=json.loads(prompt.splitlines()[-1])
            if request_id.endswith('-w5-1'):
                return json.dumps(dict(checkedWindowIds=[x['id'] for x in data['document_windows']],details=[]))
            if request_id.endswith('-w5-omission-1'):
                return json.dumps(dict(checkedSentenceIds=[x['id'] for x in data['sentences']],candidates=[]))
            self.fail('Unexpected model request '+request_id)
        with patch.object(core,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}), \
             patch.object(core,'call_dingtalk_ai',side_effect=existing_w5) as model, \
             patch.object(arithmetic,'reconcile',wraps=arithmetic.reconcile) as ledger:
            result=core.run_ai_review_pipeline(p,'numeric-pipeline')
        self.assertEqual((ledger.call_count,model.call_count,result['yellowCount']),(1,2,1))
        self.assertEqual(result['details'][0]['originalSnippet'],'40+10=60件')
        self.assertEqual(result['amountReviewPendingCount'],0)
        self.assertEqual(core.durable_review_check_status(p,result)['amountReview']['calls'],0)

    def test_exact_fullwidth_quote_and_multiple_assertions(self):
        p=payload('说明：１＋２＝４件。\n2+2=5台。')
        snapshot=core.review_source_snapshot(p)
        report=core.table_amount_review(p,snapshot)
        self.assertEqual([d['originalSnippet'] for d in report['details']],['１＋２＝４件','2+2=5台'])
        for detail in report['details']:
            ref=detail['sourceRef']
            self.assertEqual(snapshot['records'][1]['text'][ref['start']:ref['end']],detail['originalSnippet'])

    def test_explicit_budget_and_invalid_location(self):
        p=payload('1+2=4')
        snapshot=core.review_source_snapshot(p)
        structure=copy.deepcopy(core.source_document_blocks(p))
        structure['positionUnits'][0]['text']='1+2=3'
        report=arithmetic.reconcile(snapshot,structure)
        self.assertFalse(report['details'])
        self.assertEqual(report['pending'][0]['reasonCode'],'inline_location_unverified')
        with patch.object(arithmetic,'MAX_EQUATIONS',2):
            report=calc('1+2=3；1+2=4；2+2=4')
            self.assertEqual(len(report['checks']),2)
            self.assertEqual(report['pending'][0]['reasonCode'],'equation_budget')


if __name__=='__main__':
    unittest.main()
