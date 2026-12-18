import json
import unittest
from unittest.mock import patch

import review_core as c
import attachment_semantics as a
import temporal_consistency as t
import text_claims
import amount_semantics
import punctuation_review


class AttachmentTemporalV193(unittest.TestCase):
    def test_ascii_period_after_chinese_close_bracket_is_canonical(self):
        p={'documentTitle':'关于材料的请示','bodyText':'服务协议（详见附件1）.前期已核实。',
           'attachmentTitles':[],'mode':'trial'}
        canonical=c.build_punctuation_details(p)
        self.assertEqual(len(canonical),1)
        self.assertEqual(canonical[0]['issueTitle'],'中英文句号混用')
        self.assertEqual(canonical[0]['suggestion'],'将“.”改为“。”。')
        model={'rule':'W5 文字语言审查','issueTitle':'标点符号使用不规范',
               'description':'右括号后英文句点误用。','originalSnippet':'）.前期',
               'location':'正文'}
        self.assertTrue(punctuation_review.overlaps_model(model,canonical))
        self.assertFalse(c.needs_atomic_text_claims(model,[],canonical))

    def test_attachment_protocol_retry_accepts_only_bounded_mapping(self):
        body=['服务协议'];files=['服务支持协议.pdf']
        bad=json.dumps({'schemaVersion':'1.0','details':[]},ensure_ascii=False)
        good=json.dumps({'decision':'matched','pairs':[{'bodyIndex':0,'uploadIndex':0,
             'bodyTitle':body[0],'uploadTitle':files[0],'reason':'标题和用途对应'}],
             'missingBodyIndexes':[],'reason':'逐项对应'},ensure_ascii=False)
        answers=iter([bad,good])
        result=a.judge(body,files,lambda _:next(answers),20000,'正文提到签署服务协议。')
        self.assertEqual(result['decision'],'matched')
        self.assertEqual(result['calls'],2)

    def test_numbered_heading_preserves_decimal_dates(self):
        body = '附件1：服务协议\n附件2：7.23盈利分析测算表\n附件3: 10.22盈利分析测算表'
        self.assertEqual(c.extract_body_attachment_titles(body),
                         ['服务协议','7.23盈利分析测算表','10.22盈利分析测算表'])

    def test_file_number_and_extension_are_presentation_only(self):
        body = ['需求计划明细','2026年实验室改造项目（控制价）','采购方案审批表','控制价申请审批表']
        files = ['附1 需求计划明细.png','附2 2026年实验室改造项目（控制价）.xlsx',
                 '附3 采购方案审批表.pdf','附4 控制价申请审批表.pdf']
        self.assertFalse(c.compare_attachment_titles(body,files)['hasMismatch'])
        self.assertFalse(c.attachment_titles_equivalent('7.23盈利分析表','7月24日盈利分析表.png'))
        self.assertFalse(c.attachment_titles_equivalent('采购方案审批表','控制价申请审批表.pdf'))

    def test_semantic_mapping_requires_exact_source_titles(self):
        body = ['服务协议','7.23盈利分析测算表']
        files = ['附1 服务协议.pdf','7月23日盈利分析表.png']
        response = {'decision':'matched','pairs':[
            {'bodyIndex':0,'uploadIndex':0,'bodyTitle':body[0],'uploadTitle':files[0],'reason':'同一协议'},
            {'bodyIndex':1,'uploadIndex':1,'bodyTitle':body[1],'uploadTitle':files[1],'reason':'同一日期与分析表'}],
            'missingBodyIndexes':[],'reason':'逐项对应'}
        self.assertEqual(a.parse(json.dumps(response,ensure_ascii=False),body,files)['decision'],'matched')
        response['pairs'][1]['uploadTitle']='另一份表'
        with self.assertRaisesRegex(ValueError,'unanchored_title'):
            a.parse(json.dumps(response,ensure_ascii=False),body,files)

    def test_unresolved_attachment_is_not_confirmed_risk(self):
        p={'documentTitle':'关于资料的请示','bodyText':'附件：1.市场测算表',
           'attachmentTitles':['测算附表.pdf'],'mode':'trial'}
        parsed={'details':[c.build_attachment_consistency_detail(p)]}
        with patch.object(c,'call_dingtalk_ai',return_value=json.dumps({
            'decision':'uncertain','pairs':[],'missingBodyIndexes':[],
            'reason':'标题不足以确认是否同一份材料'},ensure_ascii=False)):
            c.run_attachment_title_review(p,parsed,'unit')
        self.assertFalse(any(c.is_attachment_consistency_detail(d) for d in parsed['details']))
        self.assertEqual(parsed['attachmentReviewPendingCount'],1)
        self.assertIn('证据不足',parsed['riskSummary'])

    def test_confirmed_missing_attachment_keeps_a_real_b2_finding(self):
        p={'documentTitle':'关于资料的请示','bodyText':'附件：1.市场测算表\n2.采购方案审批表',
           'attachmentTitles':['附1 市场测算表.pdf'],'mode':'trial'}
        parsed={'details':[]}
        verdict={'decision':'missing','pairs':[{'bodyIndex':0,'uploadIndex':0,
            'bodyTitle':'市场测算表','uploadTitle':'附1 市场测算表.pdf','reason':'名称一致'}],
            'missingBodyIndexes':[1],
            'missingEvidence':[{'bodyIndex':1,'bodyQuote':'2.采购方案审批表',
                                'reason':'正文单独列为第二份附件，上传标题仅有第一份。'}],
            'reason':'第二项无对应上传标题'}
        with patch.object(c,'call_dingtalk_ai',return_value=json.dumps(verdict,ensure_ascii=False)):
            c.run_attachment_title_review(p,parsed,'unit')
        self.assertEqual(parsed['yellowCount'],1)
        self.assertTrue(any(c.is_attachment_consistency_detail(d) for d in parsed['details']))
        self.assertEqual(parsed['attachmentReviewPendingCount'],0)

    def test_year_check_distinguishes_event_and_registration(self):
        title='关于申请参加2026年荷兰IBC展会的请示'
        body='现特申请参加2027年9月10日在荷兰举行的IBC展会。我司于2026年四季度报名参展2027年IBC展会。'
        self.assertTrue(t.candidate(title,body))
        answer={'decision':'confirmed','reason':'同一IBC展会举办年份冲突',
                'titleQuote':title,'bodyQuote':'现特申请参加2027年9月10日在荷兰举行的IBC展会。',
                'titleYear':'2026年','bodyYear':'2027年'}
        self.assertEqual(t.parse(json.dumps(answer,ensure_ascii=False),title,body)['decision'],'confirmed')
        p={'documentTitle':title,'bodyText':body,'attachmentTitles':[],'mode':'trial'}
        parsed={'details':[]}
        with patch.object(c,'call_dingtalk_ai',return_value=json.dumps(answer,ensure_ascii=False)):
            c.run_temporal_year_review(p,parsed,'unit')
        self.assertEqual(parsed['yellowCount'],1)
        self.assertIn('L4',parsed['details'][0]['rule'])
        c.apply_final_source_boundary(p,parsed)
        self.assertEqual(parsed['detailQualityPendingCount'],0)
        self.assertEqual(parsed['yellowCount'],1)
        normal={'decision':'normal','reason':'标题事项为报名工作，正文年份为参展年度'}
        self.assertEqual(t.parse(json.dumps(normal,ensure_ascii=False),title,body)['decision'],'normal')

    def test_year_verdict_rejects_unquoted_or_equal_year(self):
        title='关于参加2026年展会的请示';body='申请参加2027年展会。'
        response={'decision':'confirmed','reason':'同一事项','titleQuote':title,'bodyQuote':body,
                  'titleYear':'2026年','bodyYear':'2026年'}
        with self.assertRaisesRegex(ValueError,'invalid_year_reference'):
            t.parse(json.dumps(response,ensure_ascii=False),title,body)

    def test_normal_year_verdict_needs_independent_semantic_recheck(self):
        title='关于申请参加2026年展会的请示';body='现申请参加2027年展会。'
        normal={'decision':'normal','reason':'误将活动年份当申请年份'}
        confirmed={'decision':'confirmed','reason':'两处都是参展活动年份',
                   'titleQuote':title,'bodyQuote':body,'titleYear':'2026年','bodyYear':'2027年'}
        answers=iter(json.dumps(x,ensure_ascii=False) for x in (normal,confirmed))
        result=t.judge(title,body,lambda _:next(answers),20000)
        self.assertEqual(result['decision'],'confirmed')
        self.assertEqual(result['calls'],2)

    def test_year_labels_may_omit_unit_only_when_quote_has_it(self):
        title='关于参加2026年展会的请示';body='申请参加2027年展会。'
        row={'decision':'confirmed','reason':'同一展会年份不同','titleQuote':title,'bodyQuote':body,
             'titleYear':'2026','bodyYear':'2027'}
        result=t.parse(json.dumps(row,ensure_ascii=False),title,body)
        self.assertEqual((result['titleYear'],result['bodyYear']),('2026年','2027年'))

    def test_paired_delimiter_edit_is_one_source_bound_claim(self):
        quote='{盈利能力预测分析管理办法}'
        snapshot=c.review_source_snapshot({'documentTitle':'制度引用','bodyText':quote,'attachmentTitles':[]})
        candidate={'rule':'W5 文字语言审查','riskLevel':'黄色预警','handleType':'人工确认',
                   'issueTitle':'制度名称符号误用','description':'制度名称引用符号错误。',
                   'suggestion':'将花括号改为书名号。','originalSnippet':quote,'location':'正文'}
        claim={'kind':'other','sourceId':'body','exactQuote':quote,'occurrence':1,
               'replacement':'《盈利能力预测分析管理办法》','issueTitle':'制度名称符号误用',
               'description':'制度名称引用符号错误。','suggestion':'将花括号改为书名号。'}
        row=text_claims.other_detail(claim,candidate,snapshot,[],[])
        self.assertIsNotNone(row)
        self.assertEqual(row['_textEditKind'],'punctuation')
        self.assertEqual(row['sourceRef']['end']-row['sourceRef']['start'],len(quote))
        self.assertIsNone(text_claims.other_detail(dict(claim,replacement='《盈利能力预测分析管理办法》更新'),
                                                    candidate,snapshot,[],[]))

    def test_mixed_amount_and_unrelated_discrepancy_is_not_conflict_candidate(self):
        mixed={'issueTitle':'金额税务属性缺失且附件引用不明',
               'description':'费用总额上限24.2万元注明含税但未写税率；同时附件标题与正文名称存在差异。',
               'suggestion':'补充税率；核对附件对应关系。'}
        actual={'issueTitle':'同一事项金额不一致',
                'description':'标题金额为100万元，正文同一事项金额为200万元，二者不一致。'}
        self.assertFalse(amount_semantics.applies(mixed))
        self.assertTrue(amount_semantics.applies(actual))

    def test_single_indicator_unit_mismatch_stays_out_of_amount_conflict_route(self):
        unit={'issueTitle':'财务金额类指标单位使用错误',
              'description':'净利润属于金额类指标，但原文使用百分比单位，指标名称与计量单位不匹配。',
              'originalSnippet':'净利润为-1.73%'}
        conflict={'issueTitle':'付款金额不匹配',
                  'description':'本次付款金额100万元与合同本次付款金额200万元不匹配。'}
        self.assertFalse(amount_semantics.applies(unit))
        self.assertTrue(amount_semantics.applies(conflict))

    def test_atomic_punctuation_resolution_does_not_requeue_lexical_check(self):
        p={'documentTitle':'关于材料的请示','bodyText':'说明（详见附件1）.前期已核实。',
           'attachmentTitles':[],'mode':'trial'}
        detail={'rule':'W5 错别字与文字准确性','riskLevel':'黄色预警',
                'handleType':'人工确认','issueTitle':'标点符号使用不规范',
                'description':'右括号后英文句点误用。','suggestion':'将英文句点改为中文句号。',
                'originalSnippet':'）.前期','location':'正文'}
        snap,state=c.detail_quality_state(p)
        row=c.detail_quality.candidate(detail,[],snap)
        row['atomicTextClaims']=True
        state['pending'][row['id']]=row
        claim={'kind':'other','sourceId':'body','exactQuote':'）.前期','occurrence':1,
               'replacement':'）。前期','issueTitle':detail['issueTitle'],
               'description':detail['description'],'suggestion':detail['suggestion']}
        parsed={'parseSuccess':True,'details':[]}
        def answer(prompt,**_):
            ident=json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            return json.dumps({'verdicts':[{'id':ident,'complete':True,'claims':[claim]}]},ensure_ascii=False)
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):
            c.repair_detail_quality_candidates(p,parsed,'unit')
        c.apply_final_source_boundary(p,parsed)
        self.assertEqual(parsed['detailQualityPendingCount'],0)
        self.assertEqual(len(parsed['details']),1)
        self.assertEqual(parsed['details'][0]['issueTitle'],'中英文句号混用')


if __name__=='__main__':unittest.main()
