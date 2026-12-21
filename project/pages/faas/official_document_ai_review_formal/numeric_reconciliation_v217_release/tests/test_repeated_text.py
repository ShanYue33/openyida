import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal', YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'),
                  YIDA_WRITE_ENABLED='false', DINGTALK_NOTIFY_ENABLED='false', YIDA_HARD_RULES_ENABLED='false')
import review_core as c
import repeated_text as r
import semantic_fixture as sf

def payload(body='', **kw):
    p = dict(mode='trial', documentTitle='合成事项通报', documentType='通报',
             bodyText=c.rich_text_to_plain_text(body), _bodyRichText=body, attachmentTitles=[])
    p.update(kw)
    return p

def detail(quote='结结束', **kw):
    d = dict(issueTitle='重复字错误', riskLevel='红色风险', rule='K4 标点与文字表述规范',
             location='正文', originalSnippet=quote, description='重复输入了文字',
             suggestion='删除重复字', handleType='修改后再提交')
    d.update(kw)
    return d

def review(p, details=()):
    # These tests verify the existing projection/source/history contracts after
    # a successful semantic review. Dedicated semantic tests cover no-proof paths.
    if '_repeatedTextState' not in p:
        items,_=c.repeated_text_candidates(p)
        selected={x['id'] for x in items if x['certain']}
        for d in details:selected.update(x['id'] for x in r.matching_candidates(d,items))
        p['_repeatedTextState']=sf.state(p,{x['id']:'error' for x in items if x['id'] in selected})
    parsed = dict(parseSuccess=True, details=copy.deepcopy(list(details)))
    c.apply_deterministic_reviews(p, parsed)
    return parsed

def rows(p):
    return c.build_record_detail_rows(review(p)['details'], c.REVIEW_RECORD_FIELDS)

class RepeatedTextTests(unittest.TestCase):
    def setUp(self):
        # These cases measure the existing repetition budget independently.
        omission=patch.object(c.omission_review,'judge',return_value=dict(
            complete=True,details=[],failures=[],checkedSentenceIds=[],sentenceCount=0))
        omission.start();self.addCleanup(omission.stop)
    def test_certain_user_sample(self):
        p = payload('这件事情已经结结束。')
        out = review(p)
        self.assertEqual((out['redCount'],out['yellowCount']),(0,1))
        self.assertEqual(c.decide_route(out['redCount'],out['reviewConclusion']),'pass_to_review')
        self.assertIn('“结结”改为“结”',out['details'][0]['suggestion'])
        self.assertEqual(p['bodyText'],'这件事情已经结结束。')

    def test_multiple_findings_and_both_projection_layers(self):
        p=payload('这件事情已经结结束，请按要求求提交材料。本次会议会议定于周五召开。')
        ds=review(p)['details']
        self.assertEqual(len(ds),3)
        self.assertEqual(len({x['location'] for x in ds}),3)
        rs=c.build_record_detail_rows(ds,c.REVIEW_RECORD_FIELDS)
        self.assertEqual(len(c.deduplicate_review_detail_rows(rs,c.REVIEW_RECORD_FIELDS)),3)
        self.assertEqual(len(c.deduplicate_source_detail_rows(rs,c.REVIEW_RECORD_FIELDS)),3)
        source=c.build_source_detail_rows_from_review_record_rows(rs,next(iter(c.FORM_FIELD_MAPS.values())))
        self.assertEqual(len(source),3)

    def test_same_token_twice_same_line(self):
        ds=review(payload('甲事项已经结结束，乙事项已经结结束。'))['details']
        self.assertEqual(len(ds),2)
        self.assertNotEqual(ds[0]['sourceRef']['start'],ds[1]['sourceRef']['start'])

    def test_short_model_quote_is_grounded_and_expanded(self):
        p=payload('事项已结结束。')
        out=review(p,[detail()])
        self.assertEqual(len(out['details']),1)
        self.assertEqual(out['details'][0]['originalSnippet'],'事项已结结束。')
        self.assertEqual(out['redCount'],0)

    def test_generic_short_guard_unchanged(self):
        d=detail('结束',issueTitle='其他错误',description='其他问题')
        self.assertEqual(c.model_detail_evidence_guard_reason(payload('结束'),None,d),'missing_or_short_original_snippet')

    def test_main_and_canonical_same_occurrence_merge(self):
        p=payload('这件事情已经结结束。')
        self.assertEqual(len(review(p,[detail(),detail('这件事情已经结结束。')])['details']),1)

    def test_legitimate_phrases_not_findings(self):
        phrases=['人人参与','年年开展','研究所所长','董事会会议','认认真真','看看材料','提交交接','请研究研究这个方案']
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                p=payload(phrase)
                self.assertEqual(review(p,[detail(phrase)])['details'],[])

    def test_triple_not_hidden_by_legal_double(self):
        self.assertEqual(r.scan('常常常开展活动')[0]['token'],'常常常')

    def test_quoted_negative_example_excluded(self):
        for text in ['错误示例：“这件事情已经结结束”。','不要写成“请按要求求提交材料”。','代码 `这件事情已经结结束`']:
            self.assertEqual(review(payload(text))['details'],[])

    def test_only_three_sources(self):
        p=payload('正常正文。', documentTitle='本次会议会议定于周五召开',attachmentTitles=['请将材料材料提交.pdf'])
        p.update(summary='已经结结束',companyName='已经结结束',content='已经结结束',documentNo='已经结结束')
        ds=review(p)['details']
        self.assertEqual(sum(d['rule'].startswith('B2') for d in ds), 1)
        ds = [d for d in ds if not d['rule'].startswith('B2')]
        self.assertEqual(len(ds),2)
        self.assertEqual({x['sourceRef']['kind'] for x in ds},{'title','attachment'})

    def test_separate_attachments_do_not_merge(self):
        p=payload('正常正文。',attachmentTitles=['请将材料材料提交甲.pdf','请将材料材料提交乙.pdf'])
        ds = review(p)['details']
        self.assertEqual(sum(d['rule'].startswith('B2') for d in ds), 1)
        refs = [d['sourceRef']['sourceId'] for d in ds if not d['rule'].startswith('B2')]
        self.assertCountEqual(refs, ['attachment:1', 'attachment:2'])

    def test_template_location_cannot_authorize(self):
        p=payload('事项结结束。')
        self.assertEqual(review(p,[detail(location='表单抬头',sourceRef={'sourceId':'body'})])['details'],[])

    def test_fabricated_evidence_dropped(self):
        self.assertEqual(review(payload('正常正文。'),[detail(sourceRef={'sourceId':'body','start':1,'end':3})])['details'],[])

    def test_inline_formatting(self):
        self.assertEqual(len(review(payload('<p>这件事情已经结<strong>结</strong>束。</p>'))['details']),1)

    def test_table_cells_and_paragraphs_do_not_join(self):
        for body in ['<p>合成事项结</p><p>结束。</p>', '<table><tr><td>事项结</td><td>结束。</td></tr></table>']:
            self.assertEqual(c.repeated_text_candidates(payload(body))[0],[])
        p=payload('<table><tr><td>已经结结束</td><td>按要求求提交</td></tr></table>')
        ds=review(p)['details'];self.assertEqual(len(ds),2)
        self.assertTrue(all('表格' in x['location'] for x in ds))

    def test_positive_general_word_requires_context_verdict(self):
        p=payload('经审查，本批资料资料均已提交。')
        items,_=c.repeated_text_candidates(p)
        self.assertEqual(review(p)['details'],[])
        p['_repeatedTextState']=sf.state(p,{items[0]['id']:'error'})
        self.assertEqual(len(review(p)['details']),1)

    def test_model_valid_overrides_broad_claim(self):
        p=payload('请核查人人平等原则。')
        self.assertEqual(review(p,[detail('人人平等')])['details'],[])
        p=payload('请看看结果。');items,_=c.repeated_text_candidates(p)
        p['_repeatedTextState']=sf.state(p,{x['id']:'valid' for x in items})
        self.assertEqual(review(p,[detail('请看看结果。')])['details'],[])

    def test_real_red_business_risk_retained(self):
        p=payload('这件事情已经结结束。合同缺少审批依据。')
        d=detail('合同缺少审批依据',issueTitle='审批依据缺失',rule='P1 决策程序',description='合同未按要求履行审批')
        self.assertEqual(review(p,[d])['redCount'],1)

    def test_repetition_and_punctuation_same_rule(self):
        self.assertEqual(len(review(payload('这件事情已经结结束，，请按要求求提交。'))['details']),3)

    def test_partial_fix_and_shifted_position(self):
        old=rows(payload('甲事项已经结结束。\n请按要求求提交材料。'))
        p=payload('新增合成说明。\n甲事项已经结束。\n请按要求求提交材料。')
        self.assertEqual(c.unmatched_repeated_text_history(old,rows(p),c.REVIEW_RECORD_FIELDS,p),{0})

    def test_same_error_one_fixed(self):
        old=rows(payload('甲事项已经结结束。\n乙事项已经结结束。'))
        p=payload('甲事项已经结束。\n乙事项已经结结束。')
        self.assertEqual(c.unmatched_repeated_text_history(old,rows(p),c.REVIEW_RECORD_FIELDS,p),{0})

    def test_all_fixed(self):
        old=rows(payload('已经结结束。\n按要求求提交材料。'))
        p=payload('已经结束。\n按要求提交材料。')
        self.assertEqual(c.unmatched_repeated_text_history(old,[],c.REVIEW_RECORD_FIELDS,p),{0,1})

    def test_model_omission_not_resolution(self):
        p=payload('合成资料资料齐备。')
        old=c.build_record_detail_rows(review(p,[detail('合成资料资料齐备。')])['details'],c.REVIEW_RECORD_FIELDS)
        self.assertEqual(c.unmatched_repeated_text_history(old,[],c.REVIEW_RECORD_FIELDS,p),set())

    def test_incomplete_structure_not_resolution(self):
        old=rows(payload('已经结结束。'))
        p=payload('<table><tr><td>内容')
        self.assertEqual(c.unmatched_repeated_text_history(old,[],c.REVIEW_RECORD_FIELDS,p),set())

    def test_parser_rejects_invalid_identity_and_incomplete_json(self):
        items,_=c.repeated_text_candidates(payload('已经结结束。'))
        ident=items[0]['id']
        for raw in ['{}','{"repetitionChecks":[',json.dumps({'repetitionChecks':[{'id':'fake','decision':'error'}]}),json.dumps({'repetitionChecks':[{'id':ident,'decision':'error'}]*2})]:
            self.assertFalse(r.decisions(raw,items)[1])
        raw=json.dumps({'repetitionChecks':[{'id':ident,'decision':'error'}]})
        self.assertTrue(r.decisions('```json\n'+raw+'\n```',items)[1])

    def test_pipeline_specialist_and_private_state_reset(self):
        p=payload('合成资料资料齐备。');p['_repeatedTextState']={'verdicts':{'forged':'error'}}
        def respond(text,**kw):
            inputs=json.loads(text.splitlines()[-1])
            return sf.reply(text)
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}),patch.object(c,'call_dingtalk_ai',side_effect=respond):
            out=c.run_ai_review_pipeline(p)
        self.assertEqual(len(out['details']),1)
        self.assertNotIn('forged',p['_repeatedTextState']['verdicts'])

    def test_specialist_failure_pending_without_unsupported_correction(self):
        p=payload('已经结结束。')
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}),patch.object(c,'call_dingtalk_ai',side_effect=RuntimeError('offline')):
            out=c.run_ai_review_pipeline(p)
        self.assertIn('未完成',out['riskSummary'])
        self.assertEqual((out['redCount'],out['yellowCount']),(0,0))
        self.assertEqual(out['reviewConclusion'],'待确认')

    def test_no_extra_call_without_candidates(self):
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}),patch.object(c,'call_dingtalk_ai',side_effect=AssertionError('unexpected')):
            self.assertEqual(c.run_ai_review_pipeline(payload('正常正文。'))['details'],[])

    def test_stale_verdict_does_not_apply(self):
        p=payload('资料资料齐备。');items,_=c.repeated_text_candidates(p)
        p['_repeatedTextState']={'sha256':'stale','verdicts':{items[0]['id']:'error'},'complete':True}
        self.assertEqual(review(p)['details'],[])

    def test_health(self):
        self.assertTrue(c.repeated_text_health()['selfTestPassed'])

    def test_historical_projection_deduplicates_shifted_occurrences_across_rounds(self):
        fields=c.REVIEW_RECORD_FIELDS;form=next(iter(c.FORM_SOURCE_FIELDS))
        first=payload('甲事项已经结结束，请按要求求提交材料。\n乙事项已经结结束。')
        second=payload('甲事项已经结束，请按要求求提交材料。\n乙事项已经结结束。')
        final=payload('甲事项已经结束，请按要求提交材料。\n乙事项已经结束。',sourceFormUuid=form,sourceFormInstId='SOURCE')
        earlier=rows(first);later=rows(second)+[earlier[0]]
        records=[{'formInstId':ident,'formData':{fields['sourceFormUuid']:form,fields['sourceInstanceId']:'SOURCE',
                    fields['reviewStatus']:'审查完成',fields['detailTable']:rs}} for ident,rs in [('LATEST',later),('EARLIER',earlier)]]
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'test-writer'}),patch.object(c,'dingtalk_yida_write_openapi_context',return_value=('app','user','fake','fake')),patch.object(c,'fetch_dingtalk_yida_form_instance_ids_by_search',return_value={'data':['LATEST','EARLIER']}),patch.object(c,'extract_form_instance_ids_from_response',return_value=['LATEST','EARLIER']),patch.object(c,'fetch_dingtalk_yida_form_instances_by_ids',return_value=records),patch.object(c,'update_review_record_detail_subtable') as write:
            c.reconcile_historical_review_detail_resolution(final,set(),'CURRENT',[])
        projected=next(x.args[2] for x in write.call_args_list if x.args[1]=='CURRENT')
        self.assertEqual(len(projected),3)
        self.assertTrue(all(x[fields['detailResolved']]=='本轮未再检出' for x in projected))

    def test_short_model_variants_all_yellow(self):
        for title in ('文字重复','词语重复','重复文字','重复输入'):
            self.assertEqual(review(payload('事项结结束。'),[detail(issueTitle=title)])['yellowCount'],1)

    def test_candidate_budget_is_bounded_and_failure_visible(self):
        p=payload('\n'.join('资料资料已归档。' for _ in range(85)))
        def reply(text,**kw):
            if 'document_windows' in text:
                windows=json.loads(text.splitlines()[-1])['document_windows']
                return json.dumps({'checkedWindowIds':[x['id'] for x in windows], 'details':[]})
            return sf.reply(text)
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}),patch.object(c,'call_dingtalk_ai',side_effect=reply) as call:
            result=c.run_ai_review_pipeline(p)
        self.assertEqual(call.call_count,4)  # Three repetition calls plus one W5 coverage check.
        self.assertFalse(p['_sourceDiagnostics']['repeatedText']['complete'])
        self.assertIn('未完成',result['riskSummary'])
        self.assertEqual(len(result['details']),80)

    def test_context_changes_dont_mark_existing_repeat_fixed(self):
        old=rows(payload('甲事项已经结结束。'))
        p=payload('在重新组织的很长的一段说明文字中提及该批处理已经结结束且等候归档。')
        self.assertEqual(c.unmatched_repeated_text_history(old,[],c.REVIEW_RECORD_FIELDS,p),set())

if __name__=='__main__':unittest.main()
