"""Shared source, editing and coverage regressions. All model replies are local fixtures."""
import json
import os
import unittest
from unittest.mock import patch

import detail_quality
import amount_reconciliation
import document_structure
import interval_repetition as interval
import omission_review as omission
import review_core as core


def payload(rich, kind='报告'):
    return dict(mode='trial', documentTitle='设备验收安排', documentType=kind,
                bodyText=core.rich_text_to_plain_text(rich), _bodyRichText=rich, attachmentTitles=[])


def response(prompt, suffix):
    rows=json.loads(prompt.splitlines()[-1])
    return json.dumps(dict(checks=[dict(id=r['id'], decision='error', roles='same',
        dropFirst='preserves', dropSecond='preserves', reason='相同成分限定同一个谓语。') for r in rows]))


class SharedReviewTests(unittest.TestCase):
    def test_literal_editor_and_html_share_source_mapping(self):
        quote='控制器SN123<D99/1511-A8>，编号<p>和["a"]'
        html='<table><tr><td>控制器SN123&lt;D99/1511-A8&gt;，编号&lt;p&gt;和["a"]</td></tr></table>'
        editor=['table',{},['tr',{},['tc',{},['p',{},['span',{'data-type':'leaf'},
            '控制器SN123&lt;D99/1511-A8&gt;，编号&lt;p&gt;和["a"]']]]]]
        for rich in (html,editor,json.dumps(editor,ensure_ascii=False)):
            with self.subTest(rich=rich):
                p=payload(rich);snap=core.review_source_snapshot(p);structure=core.source_document_blocks(p)
                units,complete=document_structure.aligned_units(snap,structure)
                self.assertTrue(complete)
                self.assertEqual(snap['records'][1]['text'],quote)
                self.assertEqual([r[2] for r in units if r[0]['kind']=='body'],[quote])
                self.assertEqual(snap['cells'][0]['text'],quote)

    def test_same_cell_multiple_paragraphs_have_distinct_locations(self):
        p=payload('<table><tr><td><p>请定期按计划定期检查。</p><p>请定期按计划定期检查。</p></td></tr></table>')
        snap=core.review_source_snapshot(p);s=core.source_document_blocks(p)
        items,mapped,_=interval.candidates(snap,s)
        self.assertTrue(mapped)
        self.assertEqual(len(items),2)
        self.assertNotEqual(items[0]['location'],items[1]['location'])
        self.assertNotEqual(items[0]['starts'],items[1]['starts'])

    def test_single_character_retrieved_without_phrase_exception(self):
        for text,token in [('已于2025年11月3日已完成盘点。','已'),('将于2027年2月5日将完成安装。','将')]:
            p=payload(text);snap=core.review_source_snapshot(p);s=core.source_document_blocks(p)
            state=interval.judge(snap,s,[],response,18000)
            items=[x for x in state['candidates'] if x['token']==token]
            self.assertEqual(len(items),1)
            self.assertTrue(any(token in d['description'] for d in interval.findings(state,snap)))

    def test_distinct_numeric_context_can_be_valid(self):
        p=payload('于2025年5月5日于会议室办理登记。')
        snap=core.review_source_snapshot(p);s=core.source_document_blocks(p)
        def normal(prompt,suffix):
            return json.dumps(dict(checks=[dict(id=r['id'],decision='valid',roles='distinct',
                dropFirst='changes',dropSecond='changes',reason='分别引出时间和地点。')
                for r in json.loads(prompt.splitlines()[-1])]))
        state=interval.judge(snap,s,[],normal,18000)
        self.assertTrue(state['complete'])
        self.assertFalse(interval.findings(state,snap))

    def test_punctuation_competition_verifies_both_source_roles(self):
        p=payload('完成设备验收现将验收意见汇总。');snap=core.review_source_snapshot(p)
        point=snap['records'][1]['text'].index('现将')
        for choice,want in [('distinct',0),('both',1),('uncertain',0)]:
            with self.subTest(choice=choice):
                state=interval.judge(snap,core.source_document_blocks(p),[],response,18000)
                item=state['candidates'][0]
                edit=dict(sourceRef=dict(item['sourceRef'],start=point,end=point),replacement='，')
                def compare(prompt,suffix):
                    self.assertIn('完成设备验收，现将验收意见汇总。',prompt)
                    return json.dumps(dict(choice=choice,firstPhrase='设备验收',secondPhrase='验收意见',
                        reason='前面是执行动作，后面是意见的修饰成分。'),ensure_ascii=False)
                self.assertFalse(interval.compare_spelling(state,snap,{'punct':edit},compare,18000))
                self.assertEqual(len(interval.findings(state,snap)),want)
                self.assertEqual(state['complete'],choice!='uncertain')

    def test_adaptive_long_document_keeps_call_budget_and_covers_all(self):
        p=payload('\n'.join('第{}项：办理完毕。'.format(i) for i in range(341)))
        snap=core.review_source_snapshot(p)
        calls=[]
        def no_error(prompt,suffix):
            calls.append(suffix)
            items=json.loads(prompt.splitlines()[-1])['sentences']
            return json.dumps(dict(checkedSentenceIds=[s['id'] for s in items],candidates=[]))
        state=omission.judge(snap,core.source_document_blocks(p),no_error,18000)
        self.assertTrue(state['complete'])
        self.assertEqual(state['sentenceCount'],342)
        self.assertEqual(state['checkedCount'],342)
        self.assertLess(len(calls),omission.MAX_CALLS)

    def test_completed_diagnostics_persist_without_candidate(self):
        p={'_sourceDiagnostics':{'typoReview':{'complete':True,'windowCount':1,'checkedWindowIds':['1']},
                                 'omissionReview':{'complete':True,'sentenceCount':1,'checkedSentenceIds':['1']}}}
        receipt=core.durable_review_check_status(p,{})
        self.assertTrue(receipt['w5']['complete'])
        self.assertEqual(receipt['w5Omission']['checkedCount'],1)

    def test_closing_same_insertion_merges_but_other_sites_survive(self):
        p=payload('<p>请核准活动安排。</p><p>妥否，请批示</p>','请示')
        snap=core.review_source_snapshot(p);quality=core.detail_quality_state(p)[1]
        closing=core.detect_f5_details(p,core.parse_document_structure(p))[0]
        ref=core.source_boundary.locate(snap,closing,strict=True)[0][0]
        k4=dict(issueTitle='缺少断句标点',rule='K4 标点与文字表述规范',riskLevel='黄色预警',
            handleType='人工确认',location='正文第2行',originalSnippet='妥否，请批示',description='句末缺句号。',suggestion='补“。”。')
        independent=dict(k4,location='正文第1行',originalSnippet='请核准活动安排。')
        for point,want in [(ref['end'],2),(ref['start'],3)]:
            with self.subTest(point=point):
                quality['approvedEdits']={detail_quality.identity(k4):dict(sourceRef=dict(ref,start=point,end=point),replacement='。',_textEditKey='test')}
                result=core.merge_closing_punctuation(p,snap,[closing,k4,independent])
                self.assertEqual(len(result),want)
                self.assertIn(independent,result)
                if want==2:self.assertTrue(any('F5' in d['description'] for d in result))

    def test_final_boundary_multiple_passes_keep_same_single_edit(self):
        p=payload('<p>拟申请领用仪器。</p><p>妥否，请批示</p>','请示')
        snap=core.review_source_snapshot(p)
        sentence=next(x for x in omission.sentences(snap,core.source_document_blocks(p))[0]
                      if x['text']=='妥否，请批示')
        claim=dict(sentence=sentence,quote=sentence['text'],occurrence=1,insertionIndex=len(sentence['text']),
                   offset=sentence['start']+len(sentence['text']),insertText='。',kind='punctuation')
        k4=omission.finding(claim,snap,'请示独立结束句缺少句末标点。')
        k4.pop('_w5Edit')
        p['_omissionReviewState']={'sha256':snap['sha256'],'details':[k4]}
        quality=core.detail_quality_state(p)[1]
        ref=dict(k4['sourceRef'],start=claim['offset'],end=claim['offset'])
        quality.setdefault('approvedEdits',{})[detail_quality.identity(k4)]=dict(sourceRef=ref,replacement='。',_textEditKey='closing')
        with patch.dict(os.environ,YIDA_HARD_RULES_ENABLED='true',YIDA_HARD_RULES_SHADOW_MODE='false',YIDA_HARD_RULE_F5_ENABLED='true'):
            closing=core.detect_f5_details(p,core.parse_document_structure(p))[0]
            result={'parseSuccess':True,'details':[k4,closing]}
            for _ in range(3):
                core.apply_final_source_boundary(p,result)
                self.assertEqual((result['yellowCount'],result['blueCount']),(1,0),result)
                self.assertEqual(len(result['details']),1)
                self.assertIn('F5',result['details'][0]['description'])

    def test_ledger_roles_route_verified_semantic_conflict_to_one_equation(self):
        for target,status in [('190','difference'),('180','equal')]:
            with self.subTest(target=target):
                p=payload('<table><tr><td>品名</td><td>数量（件）</td><td>单价（元/件）</td><td>金额（元）</td></tr>'
                          '<tr><td>仪器</td><td>3</td><td>60</td><td>'+target+'</td></tr></table>')
                snap=core.review_source_snapshot(p);report=core.table_amount_review(p,snap)
                quote='仪器 3 60 '+target
                body=snap['records'][1]['text'];quote=body[body.index('仪器'):].strip()
                refs=[dict(sourceId='body',quote=quote,amountText=token) for token in (target,'60')]
                check=amount_reconciliation.equation_for_evidence(refs,report,snap)
                self.assertEqual((check['operation'],check['status']),('product',status))
                other=[dict(refs[0],sourceId='title'),refs[1]]
                self.assertIsNone(amount_reconciliation.equation_for_evidence(other,report,snap))
                self.assertIsNone(amount_reconciliation.equation_for_evidence([dict(refs[0],amountText='3'),refs[1]],report,snap))
                candidate=dict(issueTitle='同一事项金额不一致',rule='L4 标题、摘要与正文一致性审查',riskLevel='红色风险',
                    location='正文',originalSnippet=quote,description='原文两处金额不一致。',suggestion='核对金额。',handleType='修改后再提交')
                parsed={'parseSuccess':True,'details':[candidate]}
                with patch.object(core.amount_semantics,'judge',return_value=dict(decision='confirmed',evidence=refs,calls=1)):
                    core.run_amount_conflict_review(p,parsed,'local')
                self.assertEqual([d['rule'] for d in parsed['details']],['K3 金额、币种及计量单位完整规范'] if status=='difference' else [])


if __name__=='__main__':
    unittest.main()
