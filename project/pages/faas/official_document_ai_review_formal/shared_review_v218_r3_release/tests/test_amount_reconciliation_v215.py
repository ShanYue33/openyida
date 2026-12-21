"""Money regression tests run without a model, accounts or workflow writes."""
import copy
import json
import unittest
from unittest.mock import patch

import amount_reconciliation as arithmetic
import amount_semantics as semantic
import review_core as core


def grid(*rows):
    return '<table>'+''.join('<tr>'+''.join(
        '<td><p>{}</p></td>'.format(c) for c in row)+'</tr>' for row in rows)+'</table>'


def payload(body, title='费用明细'):
    return dict(documentTitle=title,bodyText=body,attachmentTitles=[],mode='trial')


def calc(body):
    p=payload(body)
    return arithmetic.reconcile(core.review_source_snapshot(p),core.source_document_blocks(p))


def final(p, details=None, reply=None):
    parsed={'details':details or []}
    with patch.object(core,'call_dingtalk_ai',side_effect=reply or AssertionError('unexpected call')) as model:
        core.run_amount_conflict_review(p,parsed,'test')
        for _ in range(3):
            core.apply_final_source_boundary(p,parsed)
            core.record_rule_catalog_diagnostics(p,parsed)
        core.apply_issue_group_presentation(parsed)
    return parsed,model.call_count


def periodic(sub='66.61',total='75.61'):
    return grid(['费用清单','单位：元'],['日期','项目','金额'],
                ['2024-03-01','甲','40.1'],['2024-03-30','乙','26.06'],
                ['3月小计：'+sub+'元','',''],['2024-04-15','丙','9.00'],
                ['4月小计：9元','',''],['总计','',total])


def products(value='32.00',price='10.5',qty='3'):
    return grid(['物品','单价（元）','数量','金额（元）'],['耗材',price,qty,value],['合计','','',value])


def allegation(quote, **kw):
    data=dict(issueTitle='表格小计与明细金额不一致',description='小计金额与逐笔求和不符。',
              rule='L4 标题、正文一致性',location='正文表格',riskLevel='红色风险',
              originalSnippet=quote,suggestion='核实金额。',handleType='修改后再提交')
    return dict(data,**kw)


class ArithmeticTests(unittest.TestCase):
    def test_subtotal_error_cascades_once_without_ai_candidate(self):
        p=payload(periodic())
        result,calls=final(p)
        self.assertEqual((result['redCount'],result['yellowCount'],result['blueCount'],calls),(0,1,0,0))
        self.assertEqual(result['amountReviewPendingCount'],0)
        d,=result['details']
        self.assertEqual(d['rule'],'K3 '+core.FORMAL_RULE_CATALOG['K3'])
        self.assertEqual(d['handleType'],'人工确认')
        self.assertEqual(d['location'],'正文表格T1第5行第1列')
        self.assertEqual(d['originalSnippet'],'3月小计：66.61元')
        for value in ('66.16','66.61','0.45','75.16','75.61','第3至4行第3列'):
            self.assertIn(value,d['description'])
        self.assertEqual(result['reviewConclusion'],'待确认')
        self.assertNotEqual(core.decide_route(0,result['reviewConclusion']),'return_to_drafter')
        status=core.durable_review_check_status(p,result)['amountReview']
        self.assertEqual((status['checkedEquations'],status['propagated'],status['differences']),(3,1,1))
        self.assertNotIn('inputs',json.dumps(status))

    def test_only_total_wrong(self):
        d,=calc(periodic('66.16','75.61'))['details']
        self.assertEqual(d['originalSnippet'],'75.61')
        self.assertIn('第8行第3列',d['location'])

    def test_correct_total_does_not_mask_bad_subtotal(self):
        report=calc(periodic(total='75.16'))
        self.assertEqual([x['status'] for x in report['checks']],['difference','equal','equal'])

    def test_independent_total_error_is_not_suppressed(self):
        report=calc(periodic(total='90'))
        self.assertEqual(len(report['details']),2)
        self.assertIn('14.84',report['details'][1]['description'])

    def test_no_false_positive_on_exact_sum_and_scale(self):
        for vals in (('0.10','0.20','0.3'),('1,240.25','−35.5','1204.75'),('0','0','0')):
            with self.subTest(values=vals):
                a,b,total=vals
                report=calc(grid(['服务','金额（元）'],['甲',a],['乙',b],['合计',total]))
                self.assertEqual(report['checks'][0]['status'],'equal')
                self.assertFalse(report['pending'] or report['details'])

    def test_quantity_times_price_and_total_deduplicate(self):
        report=calc(products())
        self.assertEqual([x['status'] for x in report['checks']],['difference','propagated'])
        self.assertIn('31.50',report['details'][0]['description'])
        self.assertEqual([x['column'] for x in report['checks'][0]['inputs']],[2,3])

    def test_equal_product_with_quantity_unit(self):
        report=calc(products('31.50',qty='3件'))
        self.assertEqual([x['status'] for x in report['checks']],['equal','equal'])
        self.assertFalse(report['pending'])

    def test_price_precision_is_not_a_confirmed_error(self):
        for value,price,count in [('30.01','10.00','3'),('3.34','1.112','3'),('32.34','1.62','20')]:
            with self.subTest(value=value):
                report=calc(products(value,price,count))
                self.assertFalse(report['details'])
                self.assertEqual(report['pending'][0]['reasonCode'],'rounding_ambiguous')

    def test_multiple_identical_short_values_keep_distinct_positions(self):
        body=grid(['品类','数量','单价(元)','金额(元)'],['甲','2','10','7'],['乙','3','10','7'])
        p=payload(body)
        parsed,_=final(p)
        details=parsed['details']
        self.assertEqual(len(details),2)
        self.assertNotEqual(details[0]['sourceRef']['start'],details[1]['sourceRef']['start'])
        self.assertEqual({d['sourceRef']['row'] for d in details},{2,3})
        for d in details:
            ref=d['sourceRef']
            raw=core.review_source_snapshot(p)['records'][1]['text']
            self.assertEqual(raw[ref['start']:ref['end']],d['originalSnippet'])

    def test_independent_tables(self):
        result=calc(products('31.5')+products('36'))
        self.assertEqual(len(result['details']),1)
        self.assertEqual(result['details'][0]['sourceRef']['tableId'],'T2')

    def test_period_mismatch_does_not_guess_scope(self):
        for bad in ('2024-05-01','2025-03-01','2024-02-31','未定'):
            with self.subTest(bad=bad):
                r=calc(periodic().replace('2024-03-01',bad))
                self.assertFalse(r['details'])
                self.assertEqual(r['pending'][0]['reasonCode'],'period_ambiguous')

    def test_wrong_currency_never_summed(self):
        for text in ('300美元','300欧元','300港元','300万元','300%','3万5千元'):
            with self.subTest(text=text):
                r=calc(grid(['用途','金额（元）'],['甲','300'],['乙',text],['合计','650']))
                self.assertTrue(r['pending'])
                self.assertFalse(r['details'])

    def test_currency_column_and_foreign_units(self):
        body=grid(['品类','币种','金额'],['甲','USD','30.25'],['乙','USD','49.25'],['合计','','70'])
        self.assertIn('79.50美元',calc(body)['details'][0]['description'])
        self.assertFalse(calc(body.replace('USD','EUR',1))['details'])

    def test_missing_cell_shall_not_become_zero(self):
        report=calc(grid(['项目','金额(元)'],['甲','2'],['乙',''],['合计','9']))
        self.assertFalse(report['details'])
        self.assertEqual(report['pending'][0]['reasonCode'],'missing_operand')

    def test_non_money_tables_and_prose_are_outside_arithmetic(self):
        for body in ('总计100元。',grid(['名称','数量'],['甲','7'],['合计','9']),
                     grid(['客户','累计余额'],['甲','20'],['乙','10'],['合计','10'])):
            r=calc(body)
            self.assertFalse(r['checks'] or r['pending'] or r['details'])

    def test_ambiguous_price_units_or_adjustments(self):
        for body in (products().replace('单价（元）','单价（元/箱）').replace('数量','数量（个）'),
                     products().replace('单价','含税单价'),products().replace('耗材','耗材折扣'),
                     products().replace('10.5','10.5%'),products().replace('数量','数量（万件）')):
            with self.subTest(body=body):
                r=calc(body)
                self.assertFalse(r['details'])
                self.assertTrue(r['pending'])

    def test_adjusted_total_with_a_note_is_not_a_math_error(self):
        lines=grid(['项目','金额（元）'],['服务费','100'],['合计','90'])
        for body in ('<p>下表合计已扣减10元。</p>'+lines,lines+'<p>以上价格优惠后合计减免10元。</p>',
                     lines.replace('服务费','服务费，合计按折让后结算')):
            with self.subTest(body=body):
                report=calc(body)
                self.assertFalse(report['details'])
                self.assertEqual(report['pending'][0]['reasonCode'],'adjustment_ambiguous')
        self.assertEqual(len(calc('<p>项目完成进度为90%。</p>'+lines)['details']),1)

    def test_separate_quantity_unit_is_used_but_not_converted(self):
        same=grid(['材料','计量单位','数量','单价（元/捆）','金额（元）'],['捆扎带','捆','2','20','40'])
        check,=calc(same)['checks']
        self.assertEqual((check['status'],check['computed']),('equal','40.00'))
        self.assertEqual(len(calc(same.replace('40','44'))['details']),1)
        for body in (same.replace('>捆<','>根<').replace('40','80'),
                     grid(['材料','计量单位','数量','单价（元）','金额（元）'],['卷材','卷','8米','20','20']),
                     grid(['品类','单位','数量','单价（元）','金额（元）'],['耗材','万件','12','1','120000'])):
            with self.subTest(body=body):
                result=calc(body)
                self.assertFalse(result['details'])
                self.assertEqual(result['pending'][0]['reasonCode'],'quantity_unit_ambiguous')

    def test_incomplete_source_and_position_gaps_never_approve(self):
        p=payload(products())
        s=core.review_source_snapshot(p)
        structure=core.source_document_blocks(p)
        for kind in ('bad_units','partial','text_change'):
            layout=copy.deepcopy(structure)
            snap=copy.deepcopy(s)
            if kind=='partial':layout['tableLocationsVerified']=False
            if kind=='bad_units':layout['positionUnits']=layout['positionUnits'][1:]
            if kind=='text_change':snap['records'][1]['text']+='未映射金额'
            r=arithmetic.reconcile(snap,layout)
            self.assertFalse(r['details'])
            self.assertEqual(r['pending'][0]['reasonCode'],'location_unverified')

    def test_dense_hidden_merge_slots_preserve_grid_and_source_path(self):
        def cell(value,**attrs):return ['tc',attrs,['p',{},value]]
        rows=[['tr',{},cell('品名'),cell('数量'),cell('金额（元）')],
              ['tr',{},cell('甲'),cell('1'),cell('4.06')],
              ['tr',{},cell('合计',colSpan=2),cell('',hidden=True),cell('4.60')]]
        def body():return json.dumps(['r',{},['table',{'colsWidth':[20,20,20]},*rows]],ensure_ascii=False)
        r=calc(body())
        self.assertEqual(r['details'][0]['location'],'正文表格T1第3行第3列')
        rows[2][3]=cell('1',hidden=True)
        bad=calc(body())
        self.assertFalse(bad['details'])
        self.assertTrue(bad['pending'])

    def test_merged_money_is_not_double_counted(self):
        r=calc('<table><tr><td>项目</td><td>金额(元)</td></tr><tr><td>甲</td>'
               '<td rowspan="2">40</td></tr><tr><td>乙</td></tr><tr><td>合计</td><td>80</td></tr></table>')
        self.assertFalse(r['details'])
        self.assertTrue(r['pending'])

    def test_nested_cells_are_not_summed_into_parent(self):
        report=calc(grid(['类别','金额（元）'],[products(),'32'],['合计','60']))
        self.assertTrue(any(i['reasonCode']=='nested_scope' for i in report['pending']))
        self.assertEqual([d['sourceRef']['tableId'] for d in report['details']],['T2'])

    def test_non_authored_fields_and_fake_state_cannot_make_error(self):
        good=products('31.50')
        p=payload(good)
        p.update(summary=products(),_tableAmountReview={'details':[allegation('32.00')]},
                 _bodyRichText=products(),_sourceHistoryJob={'details':products()})
        parsed,_=final(p)
        self.assertEqual(parsed['details'],[])

    def test_resource_cap_marks_pending(self):
        with patch.object(arithmetic,'MAX_CELLS',4):
            r=calc(products())
        self.assertFalse(r['details'])
        self.assertEqual(r['pending'][0]['reasonCode'],'table_budget')

    def test_overlapping_amount_claims_are_one_verified_warning(self):
        claim=allegation('3月小计：66.61元')
        result,calls=final(payload(periodic()),[claim,dict(claim,rule='W5 文字')])
        self.assertEqual((calls,len(result['details']),result['amountReviewPendingCount']),(0,1,0))
        self.assertEqual(result['details'][0]['riskLevel'],'黄色预警')

    def test_equal_sums_rebut_arithmetic_claim_only(self):
        body=periodic('66.16','75.16')
        result,calls=final(payload(body),[allegation('3月小计：66.16元')])
        self.assertFalse(result['details'])
        self.assertEqual(calls,0)
        other=allegation('3月小计：66.16元',issueTitle='正文与表格金额不一致')
        self.assertIsNone(arithmetic.equation_for(other,calc(body)))

    def test_compound_arithmetic_alias_does_not_become_a_second_risk(self):
        d=allegation('3月小计：66.61元；总计75.61',
                     issueTitle='小计及总计计算错误',
                     description='正文表T1中明细加总为66.16元，表填66.61元；总计应为75.16元，表填75.61元。')
        r=calc(periodic())
        match=arithmetic.equation_for(d,r)
        self.assertEqual(match['matchedLocations'],[r['checks'][i]['location'] for i in (0,2)])
        for quote in [d['originalSnippet'],'3月小计：66.61元','75.61']:
            result,calls=final(payload(periodic()),[dict(d,originalSnippet=quote)])
            self.assertEqual((calls,result['redCount'],result['yellowCount'],result['amountReviewPendingCount']),(0,0,1,0))
            self.assertIn('75.16',result['details'][0]['description'])

    def test_compound_arithmetic_claim_does_not_merge_independent_errors(self):
        body=periodic('66.61','80.00')
        d=allegation('3月小计：66.61元；合计80.00',issueTitle='小计及总计计算错误',
                     description='正文表格中小计应为66.16元，合计应为75.16元。')
        result,calls=final(payload(body),[d])
        self.assertEqual((calls,result['redCount'],result['yellowCount']),(0,0,2))
        self.assertEqual({a['originalSnippet'] for a in result['details']},{'3月小计：66.61元','80.00'})

    def test_total_accepts_verified_sibling_but_not_another_section(self):
        # The second group's subtotal differs from all individual amounts.
        rows=[['日期','金额（元）'],['1月1日','13'],['1月8日','18'],
              ['1月小计','35'],['2月2日','20'],['2月6日','33'],['2月小计','53'],
              ['总计','88'],['3月5日','41'],['3月6日','6'],['3月小计','47'],['总计','47']]
        body=grid(*rows)
        d=allegation('1月小计35；总计88',issueTitle='小计及总计计算错误',
                     description='1月明细加总为31元，表填35元；2月小计53元无误，总计应为84元，表填88元。')
        report=calc(body)
        alias=arithmetic.equation_for(d,report)
        self.assertEqual(set(alias['supportingLocations']),{x['location'] for x in report['checks'][:3]})
        result,calls=final(payload(body),[d])
        self.assertEqual((calls,result['redCount'],result['yellowCount'],result['amountReviewPendingCount']),(0,0,1,0))
        unrelated=dict(d,description=d['description'].replace('53元','47元'))
        self.assertIsNone(arithmetic.equation_for(unrelated,report))

    def test_verified_component_prices_can_explain_a_total(self):
        body=grid(['服务','数量','单价（元）','金额（元）'],['修理','4','15','65'],
                  ['安装','3','11','33'],['合计','','','98'])
        d=allegation('合计98',issueTitle='明细和总计有误',
                     description='按单价15元和11元分别乘数量计算，应合计93元，表内多计5元。')
        result,calls=final(payload(body),[d])
        self.assertEqual((calls,result['redCount'],result['yellowCount'],result['amountReviewPendingCount']),(0,0,1,0))
        self.assertIn('93.00',result['details'][0]['description'])

    def test_mixed_role_unverified_value_and_repeated_anchors_are_not_aliases(self):
        base=allegation('3月小计：66.61元；合计75.61')
        for clause in ('另有一项金额518.00元。','另一处金额75.61万元。','正文与表格不符。','标题所列金额不符。'):
            detail=dict(base,description=base['description']+clause)
            self.assertIsNone(arithmetic.equation_for(detail,calc(periodic())))
        self.assertIsNone(arithmetic.equation_for(base,calc(periodic()+periodic())))

    def test_different_complaint_not_silenced_by_arithmetic(self):
        other=allegation('3月小计：66.61元',issueTitle='申请金额与合计金额不一致')
        result,calls=final(payload(periodic()),[other],lambda *a,**kw:'{}')
        self.assertEqual(calls,1)
        self.assertEqual((result['amountReviewPendingCount'],result['yellowCount']),(1,1))
        self.assertIn('未计入风险条数',result['riskSummary'])


class EditorQuoteTests(unittest.TestCase):
    def inputs(self,rows):
        p=payload(grid(['项目','用途','金额（元）','备注'],*rows),'工程款2600元')
        return semantic.sources(core.review_source_snapshot(p)),core.source_document_blocks(p)

    def evaluate(self,records,structure,quote,amount='8100'):
        refs=[dict(sourceId='title',quote='工程款2600元',amountText='2600',unitQuote='元',
                   object='工程款',purpose='本期'),
              dict(sourceId='body',quote=quote,amountText=amount,unitQuote='金额（元）',
                   object='工程款',purpose='本期')]
        raw=json.dumps(dict(id='A',decision='confirmed',reason='本期工程款金额冲突',
                            samePurpose=True,sameObject=True,evidence=refs))
        return semantic.parse(raw,{'id':'A'},records,structure)

    def test_recover_exact_verified_cells_only(self):
        records,structure=self.inputs([['工程款','本期','8100','仅此一笔']])
        for separator in ('\t','  ',' \t '):
            with self.subTest(separator=separator):
                verdict=self.evaluate(records,structure,separator.join(['工程款','本期','8100','仅此一笔']))
                self.assertEqual(verdict['decision'],'confirmed')
                quote=verdict['evidence'][1]['quote']
                self.assertEqual(quote,'工程款\n本期\n8100\n仅此一笔')
                self.assertIn(quote,next(r['text'] for r in records if r['kind']=='body'))

    def test_reject_changed_cell_missing_middle_cell_or_edited_amount(self):
        records,structure=self.inputs([['工程款','本期','8100','仅此一笔']])
        for quote in ['工程款\t8100','工程款\t上期\t8100','程款\t本期\t8100',
                      '工程款\t本期\t8101','本期\t8 100','本期\t8100\t仅此','工程款本期\t8100']:
            with self.subTest(quote=quote),self.assertRaisesRegex(ValueError,'unanchored_amount_quote'):
                self.evaluate(records,structure,quote,'8101' if '8101' in quote else '8100')

    def test_reject_row_crossing_and_nonunique_row(self):
        records,structure=self.inputs([['工程款','本期','8100','甲'],['工程款','本期','8100','乙']])
        for quote in ('工程款\t本期\t8100','8100\t甲\t工程款','甲\t工程款\t本期\t8100'):
            with self.subTest(quote=quote),self.assertRaisesRegex(ValueError,'unanchored_amount_quote'):
                self.evaluate(records,structure,quote)

    def test_reject_unverified_map_or_truncated_sign(self):
        records,structure=self.inputs([['工程款','本期','-8100','冲销']])
        with self.assertRaisesRegex(ValueError,'partial_numeric_token'):
            self.evaluate(records,structure,'本期\t-8100')
        structure['tableLocationsVerified']=False
        with self.assertRaisesRegex(ValueError,'unanchored_amount_quote'):
            self.evaluate(records,structure,'本期\t-8100','-8100')

    def test_exact_multiline_excerpt_cannot_mix_separate_rows(self):
        records,structure=self.inputs([['工程款','本期','8100','甲'],['保险费','下期','55','乙']])
        raw=next(r['text'] for r in records if r['kind']=='body')
        span=raw[raw.index('8100'):raw.index('55')+2]
        with self.assertRaisesRegex(ValueError,'cross_row_amount_quote'):
            self.evaluate(records,structure,span)


class ReviewContextTests(unittest.TestCase):
    def test_short_quote_cannot_reverse_sign_or_cut_digits(self):
        for raw in ['预算金额为1120元','实收-120元','实收120万元']:
            e=dict(sourceId='body',quote='120',amountText='120',unitQuote='元',object='款项',purpose='本次')
            with self.assertRaisesRegex(ValueError,'partial_numeric_token'):
                semantic.numeric(e,[dict(sourceId='body',text=raw)])

    def test_focus_only_elides_redundant_indexes_with_full_raw_text(self):
        p=payload(grid(['项目','金额（元）','备注'],*[['项目'+str(i),str(12000+i),'补充文字'] for i in range(178)]))
        records=semantic.sources(core.review_source_snapshot(p))
        layout=core.source_document_blocks(p)
        item=dict(id='test',detail=allegation('12048',description='正文12048元与12135元不一致。'))
        def response(text):
            data=json.loads(text.splitlines()[-1])
            self.assertEqual(data['authoredSources'],records)
            index=data['bodyStructure'][0]
            self.assertGreater(index['omittedLayoutRows'],0)
            self.assertEqual(index['rows']['50']['2'],'12048')
            self.assertEqual(index['rows']['137']['2'],'12135')
            self.assertEqual(index['rows']['1']['3'],'备注')
            return json.dumps(dict(id='test',decision='uncertain',reason='证据不足'))
        verdict=semantic.judge(item,records,layout,response,9000)
        self.assertTrue(verdict['focusedLayout'])
        self.assertEqual(verdict['reasonCode'],'insufficient_evidence')
        self.assertLessEqual(verdict['inputChars'],9000)
        self.assertGreater(verdict['fullInputChars'],9000)

    def test_excessive_table_preserves_unchecked_rows(self):
        p=payload(grid(['编号','金额（元）'],*[['长项目说明'*30,str(300+i)] for i in range(80)]))
        snapshot=core.review_source_snapshot(p)
        item=dict(id='test',detail=allegation('300',description='正文300元与359元不一致。'))
        result=semantic.judge(item,semantic.sources(snapshot),core.source_document_blocks(p),
                              lambda *_:self.fail('budget must prevent dispatch'),9000)
        self.assertEqual((result['calls'],result['reasonCode']),(0,'context_budget'))
        self.assertIn('T1第1至81行',result['unchecked'])

    def test_long_editor_layout_is_losslessly_compact(self):
        body=grid(['项目','金额（元）','备注'],*[['服务'+str(i),str(i+10),'按期支付'] for i in range(52)])
        p=payload(body)
        snapshot=core.review_source_snapshot(p)
        structure=core.source_document_blocks(p)
        self.assertGreater(len(json.dumps(structure,ensure_ascii=False)),9000)
        submitted=[]
        def reply(text):
            submitted.append(text)
            return json.dumps(dict(id='review',decision='uncertain',reason='无法判定用途'))
        r=semantic.judge(dict(id='review',detail=allegation('服务1')),semantic.sources(snapshot),structure,reply,9000)
        self.assertEqual((r['calls'],len(submitted)),(1,1))
        actual=json.loads(submitted[0].splitlines()[-1])
        self.assertEqual(actual['authoredSources'],semantic.sources(snapshot))
        self.assertEqual(len(actual['bodyStructure'][0]['rows']),53)
        self.assertNotIn('sourcePath',submitted[0])
        self.assertLessEqual(len(submitted[0]),9000)

    def test_budget_and_location_persist_at_zero_risk(self):
        p=payload('首笔费用20元。'+'业务描述'*2500)
        result,calls=final(p,[allegation('首笔费用20元。',location='正文第1行')])
        self.assertEqual((calls,result['amountReviewPendingCount']),(0,1))
        self.assertEqual(result['details'],[])
        self.assertIn('正文第1行',result['riskSummary'])
        self.assertIn('超出输入上限',result['riskSummary'])
        self.assertEqual(result['reviewConclusion'],'待确认')
        pending=core.durable_review_check_status(p,result)['amountReview']['pending'][0]
        self.assertEqual(pending['reasonCode'],'context_budget')
        self.assertGreater(pending['inputChars'],pending['inputLimit'])
        self.assertNotIn('业务描述',json.dumps(pending,ensure_ascii=False))

    def test_calculated_amount_is_not_authorized_as_an_original_quote(self):
        p=payload(periodic())
        records=semantic.sources(core.review_source_snapshot(p))
        with self.assertRaisesRegex(ValueError,'unanchored_amount_quote'):
            semantic.numeric(dict(sourceId='body',quote='3月小计：66.16元',amountText='66.16',unitQuote='元',
                                  object='服务',purpose='小计'),records)

    def test_ambiguous_period_calls_one_advisory_per_table(self):
        p=payload(periodic().replace('2024-03-01','2024-05-01'))
        def answer(prompt,**kw):
            self.assertIn('日期',prompt)
            self.assertIn('2024-05-01',prompt)
            self.assertIn('3月小计',prompt)
            self.assertIn('单位',prompt)
            issue=json.loads(prompt.splitlines()[-1])['questions'][0]
            return json.dumps(dict(items=[dict(location=issue['location'],decision='comparable',quote='3月小计',reason='模型判断可以相加')]))
        result,calls=final(p,reply=answer)
        self.assertEqual(calls,1)
        self.assertFalse(result['details'])
        self.assertIn('所属期间',result['riskSummary'])
        self.assertIn('advice',p['_sourceDiagnostics']['amountReview']['scope']['T1'])
        self.assertEqual(result['reviewConclusion'],'待确认')

    def test_scope_call_failure_is_distinct(self):
        p=payload(products('30.01','10','3'))
        result,calls=final(p,reply=TimeoutError())
        self.assertEqual((calls,result['yellowCount']),(1,0))
        self.assertIn('调用失败',result['riskSummary'])
        self.assertIn('舍入',result['riskSummary'])
        self.assertEqual(result['amountTablePendingCount'],1)

    def test_semantic_call_failure_does_not_drop_verified_math(self):
        p=payload(periodic())
        result,calls=final(p,[allegation('其他金额',issueTitle='正文与标题金额冲突')],TimeoutError())
        self.assertEqual((calls,result['amountReviewPendingCount'],result['yellowCount']),(1,1,1))
        self.assertIn('调用失败',result['riskSummary'])

    def test_changed_body_during_scope_review_aborts(self):
        p=payload(products('30.01','10','3'))
        def mutate(*a,**kw):
            p['bodyText']='正文发生变化。'
            return '{}'
        with self.assertRaises(core.ReviewError):final(p,reply=mutate)

    def test_approved_fact_not_reused_on_source_change(self):
        p=payload(periodic())
        p['_reviewSourceHash']=core.review_source_snapshot(p)['sha256']
        parsed,_=final(p)
        self.assertEqual(parsed['yellowCount'],1)
        p['bodyText']=periodic('66.16','75.16')
        with self.assertRaises(core.ReviewError):core.apply_final_source_boundary(p,parsed)

    def test_scope_unanchored_claims_cannot_hide_deficiencies(self):
        p=payload(products('30.01','10','3'))
        def answer(text,**kw):
            q=json.loads(text.splitlines()[-1])['questions'][0]
            return json.dumps({'items':[dict(location=q['location'],decision='excluded',reason='排除',quote='凭证写明折让')]})
        result,_=final(p,reply=answer)
        self.assertEqual(result['amountTablePendingCount'],1)
        self.assertEqual(p['_sourceDiagnostics']['amountReview']['scope']['T1']['reasonCode'],'scope_unverified')
        self.assertFalse(result['details'])


if __name__=='__main__':
    unittest.main()
