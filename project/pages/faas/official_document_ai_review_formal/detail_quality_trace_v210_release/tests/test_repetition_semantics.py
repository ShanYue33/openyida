import copy
import json
import os
import os
import pathlib
import sys
import unittest
from unittest.mock import patch
BASE=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
with patch.dict(os.environ,{'YIDA_ENV_PROFILE':'formal',
                            'YIDA_RUNTIME_CONFIG_PATH':str(BASE/'formal-runtime-config.json'),
                            'YIDA_WRITE_ENABLED':'false'}):
    import review_core as c
import repeated_text as r
import repetition_semantics as s
import semantic_fixture as f
from test_repeated_text import payload,detail

class SemanticTests(unittest.TestCase):
    def items(self,text):return c.repeated_text_candidates(payload(text))[0]
    def evaluate(self,text,decisions):
        p=payload(text);items=c.repeated_text_candidates(p)[0]
        p['_repeatedTextState']=f.state(p,{x['id']:decisions for x in items})
        out={'parseSuccess':True,'details':[]};c.apply_final_source_boundary(p,out)
        return p,items,out
    def oldrows(self,p,items):return c.build_record_detail_rows(r.findings(items,{x['id']:'error' for x in items}),c.REVIEW_RECORD_FIELDS)

    def test_complete_sentence_and_minimal_edit(self):
        x=self.items('前句。盘活生产产能，形成新的业务增量。后句。')[0]
        self.assertEqual(x['originalSentence'],'盘活生产产能，形成新的业务增量。')
        self.assertEqual(x['editedSentence'],'盘活生产能，形成新的业务增量。')
        self.assertEqual(x['originalSentence'][x['candidateStart']:x['candidateEnd']],'产产')

    def test_triple_deletes_only_semantically_approved_copy(self):
        p,_,out=self.evaluate('盘活现有生产产产能。','error')
        self.assertEqual(out['details'][0]['issueTitle'],'重复字疑误')
        self.assertIn('“产产产”改为“产产”',out['details'][0]['suggestion'])

    def test_unsupported_model_rewrite_rejected(self):
        items=self.items('已经结结束。');row=f.row(items[0]['id'],corrected='事情处理完毕。')
        self.assertFalse(s.parse(json.dumps({'repetitionChecks':[row]}),items)[1])

    def test_citation_footer_supported_without_accepting_truncated_json(self):
        items=self.items('已经结结束。');raw=f.reply(s.prompt(items))
        for data in [raw+'\n\n**引用文档**：\n1. [规则](https://example.test/rules)', '```json\n'+raw+'\n```\n**引用文档**：\n1. [规则](https://example.test/rules)']:
            self.assertTrue(s.parse(data,items)[1])
        self.assertFalse(s.parse(raw+'\n{"repetitionChecks":[',items)[1])

    def test_original_and_edit_stages_must_both_confirm_error(self):
        items=self.items('已经结结结束。')
        def call(prompt,suffix):
            batch=json.loads(prompt.splitlines()[-1])
            return json.dumps({'repetitionChecks':[f.model_row(x,'valid' if suffix.startswith('audit') else 'error') for x in batch]})
        state=s.judge(items,call,10000)
        self.assertEqual(set(state['verdicts'].values()),{'uncertain'})

    def test_no_added_lexical_allowlist(self):
        for text in ['生产产能','控股股东','项目目录','公司司机','产能能够满足需求']:
            self.assertTrue(self.items(text));self.assertIsNone(r.LEGAL.search(text))

    def test_no_semantic_evidence_cannot_authorize_deletion(self):
        for text in ['生产产能','已经结结束']:
            p=payload(text);out={'parseSuccess':True,'details':[detail(text)]}
            c.apply_final_source_boundary(p,out)
            self.assertEqual(out['yellowCount'],0);self.assertEqual(out['reviewConclusion'],'待确认')
            self.assertIn('待核实位置',out['riskSummary'])

    def test_one_error_decision_is_insufficient(self):
        items=self.items('已经结结束。')
        state=s.judge(items,lambda prompt,suffix:f.reply(prompt) if suffix.startswith('semantic') else '{}',10000)
        self.assertEqual(set(state['verdicts'].values()),{'uncertain'});self.assertFalse(state['complete'])

    def test_independent_audit_receives_no_prior_verdict(self):
        seen=[]
        def call(prompt,suffix):seen.append((prompt,suffix));return f.reply(prompt)
        state=s.judge(self.items('已经结结束。'),call,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['calls'],3)
        self.assertTrue(json.loads(seen[1][0].splitlines()[-1])[0]['originalOnly'])
        self.assertIn('独立复核',seen[2][0]);self.assertNotIn('语义对照测试用判断',seen[2][0])

    def test_contradictory_audit_does_not_delete(self):
        def call(prompt,suffix):return json.dumps({'repetitionChecks':[f.model_row(x,'valid' if suffix.startswith('audit') else 'error') for x in json.loads(prompt.splitlines()[-1])]})
        state=s.judge(self.items('生产产能。'),call,10000)
        self.assertEqual(set(state['verdicts'].values()),{'uncertain'})

    def test_valid_requires_only_one_call(self):
        def model(prompt,suffix):
            row=f.model_row(json.loads(prompt.splitlines()[-1])[0],'valid')
            for use,phrase in zip(row['variantChecks'][0]['unitUses'],['生产','产能']):use['phrase']=phrase
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge(self.items('生产产能。'),model,10000)
        self.assertEqual(state['calls'],1);self.assertTrue(state['complete'])

    def test_missing_specialist_envelope_has_one_bounded_format_retry(self):
        seen=[]
        def call(prompt,suffix):
            seen.append(suffix)
            if suffix=='audit-1':return '{"details":[]}'
            return f.reply(prompt)
        state=s.judge(self.items('已经结结束。'),call,10000)
        self.assertTrue(state['complete']);self.assertEqual(seen,['semantic-1','interpretation-1','audit-1','audit-1-format-repair'])

    def test_repeated_format_failure_is_pending_and_bounded(self):
        state=s.judge(self.items('生产产能。'),lambda *args:'{"details":[]}',10000)
        self.assertFalse(state['complete']);self.assertEqual(state['calls'],2);self.assertEqual(state['verdicts'],{})

    def test_parser_rejects_unjustified_and_inconsistent_corrections(self):
        items=self.items('生产产能。')
        for change in [{'acceptable':True},{'acceptable':0},{'meaningPreserved':'true'},{'unitUses':[]},{'reason':''},{'reason':'字'*1001}]:
            row=f.model_row(items[0]);row['variantChecks'][0].update(change)
            self.assertFalse(s.parse(json.dumps({'repetitionChecks':[row]}),items)[1])

    def test_parser_requires_complete_unique_candidate_ids(self):
        items=self.items('生产产能。控股股东。')
        for rows in [[f.model_row(items[0])],[f.model_row(items[0])]*2,[dict(f.model_row(items[0]),id='wrong')],[]]:
            self.assertFalse(s.parse(json.dumps({'repetitionChecks':rows}),items)[1])

    def test_parser_rejects_missing_semantic_fields_and_truncation(self):
        items=self.items('已经结结束。')
        for text in [json.dumps({'repetitionChecks':[{'id':items[0]['id'],'decision':'error'}]}),'{}\n{"repetitionChecks":[','{} noise']:
            self.assertFalse(s.parse(text,items)[1])

    def test_validated_error_remains_yellow_and_preserves_source(self):
        p,_,out=self.evaluate('这件事情已经结结束。','error')
        self.assertEqual((out['redCount'],out['yellowCount']),(0,1))
        self.assertEqual(c.decide_route(out['redCount'],out['reviewConclusion']),'pass_to_review')
        self.assertEqual(p['bodyText'],'这件事情已经结结束。')

    def test_normal_expression_suppresses_main_model_claim_under_both_rules(self):
        for rule in ['K4 标点与文字表述规范','W5 错别字、漏字、多字']:
            p,_,_=self.evaluate('生产产能正常。','valid');out={'parseSuccess':True,'details':[detail('生产产能正常',rule=rule)]}
            c.apply_deterministic_reviews(p,out);c.apply_final_source_boundary(p,out)
            self.assertEqual(out['details'],[])

    def test_other_w5_defects_and_mixed_claim_not_repetition(self):
        for title,description in [('错别字','存在错别字'),('重复字并有漏字','存在重复字，同时存在漏字')]:
            self.assertFalse(r.is_detail(detail(rule='W5 错别字',issueTitle=title,description=description)))

    def test_explicit_normal_resolves_existing_false_positive(self):
        p,items,_=self.evaluate('生产产能正常。','valid');old=self.oldrows(p,items)
        self.assertEqual(c.unmatched_repeated_text_history(old,[],c.REVIEW_RECORD_FIELDS,p),{0})
        self.assertEqual(c.normal_repeated_text_history(old,c.REVIEW_RECORD_FIELDS,p),{0})

    def test_uncertainty_and_missing_decisions_do_not_resolve_history(self):
        p,items,_=self.evaluate('生产产能正常。','uncertain');old=self.oldrows(p,items)
        for state in [p['_repeatedTextState'],{},f.state('stale',{items[0]['id']:'valid'})]:
            p['_repeatedTextState']=state
            self.assertEqual(c.unmatched_repeated_text_history(old,[],c.REVIEW_RECORD_FIELDS,p),set())

    def test_only_one_of_same_tokens_can_be_revoked(self):
        p=payload('甲处生产产能充足。\n乙处生产产能充足。');items=c.repeated_text_candidates(p)[0]
        p['_repeatedTextState']=f.state(p,{items[0]['id']:'valid',items[1]['id']:'uncertain'})
        self.assertEqual(c.normal_repeated_text_history(self.oldrows(p,items),c.REVIEW_RECORD_FIELDS,p),{0})

    def test_history_revocation_is_visible_and_preserved(self):
        form=next(iter(c.FORM_SOURCE_FIELDS));p,items,_=self.evaluate('生产产能正常。','valid');p.update(sourceFormUuid=form,sourceFormInstId='SOURCE')
        # Source IDs/field metadata changed, so build the matching current state.
        items=c.repeated_text_candidates(p)[0];p['_repeatedTextState']=f.state(p,{x['id']:'valid' for x in items})
        fields=c.REVIEW_RECORD_FIELDS;old=self.oldrows(p,items)
        record={'formInstId':'OLD','formData':{fields['sourceFormUuid']:form,fields['sourceInstanceId']:'SOURCE',fields['reviewStatus']:'审查完成',fields['detailTable']:old}}
        for run in range(2):
            with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'test-writer'}),patch.object(c,'dingtalk_yida_write_openapi_context',return_value=('app','user','fake','fake')),patch.object(c,'fetch_dingtalk_yida_form_instance_ids_by_search',return_value={'data':['OLD']}),patch.object(c,'extract_form_instance_ids_from_response',return_value=['OLD']),patch.object(c,'fetch_dingtalk_yida_form_instances_by_ids',return_value=[record]),patch.object(c,'update_review_record_detail_subtable') as write:
                c.reconcile_historical_review_detail_resolution(p,set(),'CURRENT',[])
            projected=next(x.args[2] for x in write.call_args_list if x.args[1]=='CURRENT')
            self.assertEqual(len(projected),1);self.assertEqual(projected[0][fields['detailResolved']],'本轮未再检出')
            self.assertEqual(record['formData'][fields['detailTable']],old)
            p['_repeatedTextState']=f.state(p,{x['id']:'uncertain' for x in items})

    def test_long_sentence_and_budget_overflow_remain_pending(self):
        items=self.items('长'*1700+'生产产能。')
        with patch('builtins.print'):
            state=s.judge(items,lambda *a:(_ for _ in ()).throw(AssertionError('no call')),10000)
        self.assertFalse(state['complete']);self.assertEqual(state['calls'],0)
        state=s.judge(self.items('生产产能。'),lambda *a:(_ for _ in ()).throw(AssertionError('no call')),1)
        self.assertFalse(state['complete']);self.assertEqual(state['calls'],0)

    def test_three_sources_and_formatting_boundaries(self):
        p=payload('<p>生产<strong>产</strong>能正常。</p>',documentTitle='控股股东说明',attachmentTitles=['项目目录.pdf'])
        items,_=c.repeated_text_candidates(p)
        self.assertEqual({x['kind'] for x in items},{'title','body','attachment'})
        self.assertTrue(all(x['contextComplete'] for x in items))
        self.assertEqual(c.repeated_text_candidates(payload('<p>生产</p><p>产能</p>'))[0],[])

    def test_group_projection_keeps_pending_conclusion_and_summary(self):
        p,items,out=self.evaluate('已经结结束。已经结结束。生产产能正常。','error')
        p['_repeatedTextState']=f.state(p,{x['id']:'uncertain' if x['token']=='产产' else 'error' for x in items})
        c.apply_final_source_boundary(p,out);c.apply_issue_group_presentation(out)
        self.assertEqual(out['yellowCount'],1);self.assertIn('未完成',out['riskSummary']);self.assertEqual(out['reviewConclusion'],'待确认')

if __name__=='__main__':unittest.main()
