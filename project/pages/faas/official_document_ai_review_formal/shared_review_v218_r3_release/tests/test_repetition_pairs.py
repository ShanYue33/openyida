import copy
import json
import pathlib
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import types
import sys
from test_repeated_text import c, r, sf, payload
import repetition_semantics as s


class PairSemanticsTests(unittest.TestCase):
    def item(self,text='这件事情已经结结束。'):
        return c.repeated_text_candidates(payload(text))[0][0]

    def test_pair_prompt_requires_complete_original_and_edit_evidence(self):
        for text in ['发展规划经经理层讨论确定。','2026年中标一供供方。','工程技术部部长','总装装配','这件事情已经结结束。']:
            item=self.item(text);data=json.loads(s.prompt([item]).splitlines()[-1])[0]
            self.assertEqual([v['unitCount'] for v in data['variants']],[2,1])
            self.assertEqual(data['originalSentence'],text)
            self.assertIn('unitUses',s.prompt([item]))

    def test_pair_legacy_verdict_cannot_authorize_false_positive(self):
        item=self.item('发展规划经经理层讨论确定。')
        state=s.judge([item],lambda *a:json.dumps({'repetitionChecks':[sf.row(item['id'],'error',item['editedSentence'])]}),10000)
        self.assertFalse(state['complete']);self.assertEqual(state['calls'],2)

    def test_pair_incomplete_unit_explanation_rejected(self):
        item=self.item();row=sf.model_row(item)
        row['variantChecks'][0]['unitUses'].pop()
        self.assertFalse(s.parse(json.dumps({'repetitionChecks':[row]}),[item])[1])

    def test_redundant_unit_needs_reason_but_no_independent_word_meaning(self):
        item=self.item('这件事情已经结结束。');row=sf.model_row(item)
        redundant=next(u for u in row['variantChecks'][0]['unitUses'] if u['role']=='redundant')
        redundant.pop('meaning')
        row['variantChecks'][0]['reason']='“结结束”只构成一个“结束”动作，前一“结”没有独立作用。'
        self.assertTrue(s.parse(json.dumps({'repetitionChecks':[row]},ensure_ascii=False),[item])[1])
        row['variantChecks'][0]['reason']=''
        self.assertFalse(s.parse(json.dumps({'repetitionChecks':[row]},ensure_ascii=False),[item])[1])

    def test_missing_repetition_field_retries_and_reports_exhaustion(self):
        item=self.item('计划经经理层讨论。');responses=[]
        def call(prompt,suffix):
            responses.append(prompt)
            return '{}' if len(responses)==1 else json.dumps({'repetitionChecks':[sf.model_row(json.loads(prompt.splitlines()[-1])[0],'valid')]})
        state=s.judge([item],call,10000)
        self.assertTrue(state['complete']);self.assertIn('缺少或未完整填写必填字段repetitionChecks',responses[1])
        exhausted=s.judge([item],lambda *args:'{}',10000)
        self.assertFalse(exhausted['complete'])
        self.assertTrue(any(f['reason']=='semantic_response_missing_repetitionChecks' for f in exhausted['failures']))

    def test_pair_original_roles_must_support_error(self):
        item=self.item();row=sf.model_row(item)
        row['variantChecks'][0]['unitUses'][0]['role']='meaningful'
        self.assertFalse(s.parse(json.dumps({'repetitionChecks':[row]}),[item])[1])

    def test_unknown_unit_role_does_not_authorize_deletion(self):
        item=self.item();row=sf.model_row(item)
        row['variantChecks'][0]['unitUses'][1]['role']='uncertain'
        parsed,ok=s.parse(json.dumps({'repetitionChecks':[row]}),[item])
        self.assertTrue(ok);self.assertEqual(parsed[item['id']]['decision'],'uncertain')

    def test_pair_meaning_change_blocks_deletion(self):
        item=self.item();row=sf.model_row(item)
        row['variantChecks'][1]['meaningPreserved']=False
        parsed,ok=s.parse(json.dumps({'repetitionChecks':[row]}),[item])
        self.assertTrue(ok);self.assertEqual(parsed[item['id']]['decision'],'uncertain')

    def test_pair_cached_error_without_matrix_does_not_make_issue(self):
        p=payload('这件事情已经结结束。');items=c.repeated_text_candidates(p)[0]
        state=sf.state(p,{items[0]['id']:'error'})
        for phase in ['first','audit']:state['assessments'][items[0]['id']][phase].pop('variantChecks')
        self.assertEqual(s.corrected_candidates(items,state,state['sha256']),[])

    def test_restricted_minimal_edit_preserves_unit_identity(self):
        item=self.item('总装装装配');item['editOptions']=item['editOptions'][:1]
        data=json.loads(s.prompt([item]).splitlines()[-1])[0]
        self.assertEqual([v['unitCount'] for v in s.comparison_variants(data)],[3,2])
        self.assertEqual(data['repeatedUnit'],'装')

    def test_unseen_normal_expression_remains_a_semantic_candidate(self):
        item=self.item('由新设科科长主持会议。')
        self.assertEqual(item['token'],'科科');self.assertIsNone(r.LEGAL.search(item['originalSentence']))

    def test_runtime_prompt_does_not_embed_fixture_terms(self):
        source=pathlib.Path(s.__file__).read_text(encoding='utf-8')
        for term in ['经经理层','一供供方','工程技术部部长','总装装配']:
            self.assertNotIn(term,source)

    def test_health_requires_all_candidate_unit_accounting(self):
        self.assertTrue(s.health()['allCandidateUnitAccounting'])
        self.assertFalse(s.health()['lexicalAllowlistExpanded'])

    def test_first_stage_contains_source_only_no_proposed_edit(self):
        item=self.item('发展规划经经理层讨论确定。')
        text=s.original_prompt([item]);row=json.loads(text.splitlines()[-1])[0]
        self.assertNotIn('editOptions',row);self.assertNotIn(item['editedSentence'],text)
        self.assertNotIn('correctedSentence',text);self.assertEqual(row['originalSentence'],item['originalSentence'])

    def test_original_proof_rejects_malformed_rows(self):
        item=self.item()
        for checks in [[None],['original'],[],[{}],[{'variantId':'delete_1'}]]:
            self.assertIsNone(s.normalize_original({'variantChecks':checks},item))

    def test_first_stage_valid_decision_has_no_proposed_correction(self):
        item=self.item('计划经经理层讨论确定。')
        row=sf.model_row(dict(item,originalOnly=True),'valid')
        result=s.normalize_original(row,item)
        self.assertEqual(result['decision'],'valid');self.assertEqual(result['correctedSentence'],'')
        self.assertIsNone(result['deletionPreservesMeaning'])

    def test_semantic_phrase_cannot_borrow_a_later_identical_character(self):
        item=self.item('自管库库入库。');row=sf.model_row(dict(item,originalOnly=True),'valid')
        row['variantChecks'][0]['unitUses'][0]['phrase']='自管库'
        row['variantChecks'][0]['unitUses'][1]['phrase']='入库'
        self.assertIsNone(s.normalize_original(row,item))

    def test_semantic_phrase_cannot_assign_one_job_word_to_two_units(self):
        item=self.item('工程技术部部部长');row=sf.model_row(dict(item,originalOnly=True),'valid')
        row['variantChecks'][0]['unitUses'][0]['phrase']='工程技术部'
        row['variantChecks'][0]['unitUses'][1]['phrase']='部长'
        row['variantChecks'][0]['unitUses'][2]['phrase']='部长'
        self.assertIsNone(s.normalize_original(row,item))

    def test_semantic_phrases_allow_independent_preposition_and_business_designation(self):
        for text,phrases in [('经经理层讨论。',['经','经理层']),('一供供方交货。',['一供','供方'])]:
            item=self.item(text);row=sf.model_row(dict(item,originalOnly=True),'valid')
            for use,phrase in zip(row['variantChecks'][0]['unitUses'],phrases):use['phrase']=phrase
            self.assertEqual(s.normalize_original(row,item)['decision'],'valid')

    def test_phrase_with_reordered_or_invented_source_is_rejected(self):
        item=self.item('一供供方交货。')
        for phrase in ['供一','主供','供给','']:
            row=sf.model_row(dict(item,originalOnly=True),'valid')
            row['variantChecks'][0]['unitUses'][0]['phrase']=phrase
            self.assertIsNone(s.normalize_original(row,item))

    def reinterpret(self,comparison='error',audit='error'):
        item=self.item('自管库库入库。');seen=[]
        def call(prompt,suffix):
            seen.append((prompt,suffix));data=json.loads(prompt.splitlines()[-1])[0]
            if suffix.startswith('semantic-'):
                row=sf.model_row(data,'valid')
                for use in row['variantChecks'][0]['unitUses']:use['phrase']='自管库库入库'
            elif suffix.startswith('interpretation-'):
                if comparison=='missing':return '{}'
                row=sf.model_row(data,comparison)
            else:row=sf.model_row(data,audit)
            return json.dumps({'repetitionChecks':[row]})
        return item,s.judge([item],call,10000),seen

    def test_invented_word_interpretation_requires_two_independent_error_checks(self):
        item,state,seen=self.reinterpret()
        self.assertEqual(state['verdicts'][item['id']],'error')
        self.assertEqual([x[1] for x in seen],['semantic-1','interpretation-1','source-conflict-1','audit-1'])
        self.assertTrue(state['assessments'][item['id']]['first']['initialOriginal']['originalAcceptable'])

    def test_compound_reassessment_can_keep_a_normal_expression(self):
        item,state,seen=self.reinterpret('valid')
        self.assertEqual(state['verdicts'][item['id']],'valid');self.assertEqual(len(seen),2)

    def test_failed_compound_reassessment_does_not_claim_normal_or_error(self):
        item,state,seen=self.reinterpret('missing')
        self.assertEqual(state['verdicts'][item['id']],'uncertain');self.assertEqual(len(seen),3)

    def test_disagreed_compound_reassessment_does_not_authorize_deletion(self):
        item,state,seen=self.reinterpret('error','valid')
        self.assertEqual(state['verdicts'][item['id']],'valid')
        self.assertIn('independentNormal',state['assessments'][item['id']]['first'])

    def test_compound_reassessment_does_not_receive_initial_verdict(self):
        _,_,seen=self.reinterpret()
        for prompt,_ in seen[1:]:
            self.assertNotIn('语义对照测试用判断',prompt)
            self.assertNotIn('initialOriginal',prompt)

    def test_rejected_edit_word_does_not_discard_grounded_normal_original(self):
        item=self.item('关于支付续费费用的请示');row=sf.model_row(item,'valid')
        row['variantChecks'][1].update(acceptable=False,meaningPreserved=False)
        row['variantChecks'][1]['unitUses'][0]['phrase']='续'
        result=s.normalize_comparison(row,item)
        self.assertEqual(result['decision'],'valid')

    def test_accepted_edit_still_requires_matching_word_position(self):
        item=self.item();row=sf.model_row(item)
        row['variantChecks'][1]['unitUses'][0]['phrase']='事情'
        self.assertIsNone(s.normalize_comparison(row,item))

    def test_longer_runs_keep_complete_comparison_sentences(self):
        item=self.item('总装装装配');data=json.loads(s.prompt([item]).splitlines()[-1])[0]
        self.assertEqual([x['sentence'] for x in data['variants']],['总装装装配','总装装配','总装配'])
        self.assertEqual(data['variants'][1]['leftContext'],'总')

    def test_standalone_audit_missing_envelope_has_one_bounded_format_repair(self):
        item=self.item('这件事情已经结结结束。');seen=[]
        def call(prompt,suffix):
            seen.append(suffix)
            if suffix=='audit-1-minimal-1':return '{"details":[]}'
            batch=json.loads(prompt.splitlines()[-1])
            return json.dumps({'repetitionChecks':[sf.model_row(x,corrected='这件事情已经结束。') for x in batch]})
        state=s.judge([item],call,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['calls'],5)
        self.assertEqual(seen[-1],'audit-1-minimal-1-format-repair')
        self.assertEqual(state['assessments'][item['id']]['audit']['correctedSentence'],'这件事情已经结束。')

    def test_repeated_standalone_format_failure_still_blocks_deletion(self):
        item=self.item('这件事情已经结结结束。');seen=[]
        def call(prompt,suffix):
            seen.append(suffix)
            if '-minimal-' in suffix:return '{"details":[]}'
            batch=json.loads(prompt.splitlines()[-1])
            return json.dumps({'repetitionChecks':[sf.model_row(x,corrected='这件事情已经结束。') for x in batch]})
        state=s.judge([item],call,10000)
        self.assertFalse(state['complete']);self.assertEqual(state['calls'],3)
        self.assertEqual(state['verdicts'][item['id']],'uncertain')

    def test_duplicate_role_explanation_needs_independent_semantics(self):
        item=self.item('请按按照计划执行。');seen=[]
        def call(prompt,suffix):
            seen.append(suffix);data=json.loads(prompt.splitlines()[-1])[0]
            row=sf.model_row(data,'valid' if suffix.startswith('semantic-') else 'error')
            if suffix.startswith('semantic-'):
                for use,phrase in zip(row['variantChecks'][0]['unitUses'],['按','按照']):
                    use.update(phrase=phrase,meaning='介词，引出动作依据')
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],call,10000)
        self.assertEqual(state['verdicts'][item['id']],'error')
        self.assertEqual(seen,['semantic-1','interpretation-1','source-conflict-1','audit-1'])

    def test_original_context_preserves_actual_neighboring_character_order(self):
        for text,right in [('发展规划经经理层讨论确定。','理层讨论确定。'),('自管库库入库。','入库。')]:
            item=self.item(text);data=json.loads(s.original_prompt([item]).splitlines()[-1])[0]
            self.assertEqual(data['rightContext'],right)
            self.assertEqual(data['leftContext']+data['repeatedUnit']*data['unitCount']+data['rightContext'],text)

    def resolve_difference(self,reverse=False,confirmation='error'):
        item=self.item('中标一供供供方。');seen=[]
        def call(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];seen.append((prompt,suffix))
            if suffix.startswith('disagreement-'):
                self.assertEqual(len(data['editOptions']),1)
                self.assertEqual(data['editOptions'][0]['editedSentence'],'中标一供供方。')
                self.assertNotIn('中标一供方。',prompt)
                if confirmation=='missing':return '{}'
                row=sf.model_row(data,confirmation)
            elif '-minimal-' in suffix:row=sf.model_row(data,'error')
            else:
                more=suffix.startswith('audit-') if reverse else suffix.startswith('semantic-')
                row=sf.model_row(data,corrected='中标一供方。' if more else '中标一供供方。')
            return json.dumps({'repetitionChecks':[row]})
        return item,s.judge([item],call,10000),seen

    def test_different_deletions_need_fresh_minimal_edit_confirmation(self):
        item,state,seen=self.resolve_difference()
        self.assertTrue(state['complete']);self.assertEqual(state['verdicts'][item['id']],'error')
        first=state['assessments'][item['id']]['first']
        self.assertEqual(first['correctedSentence'],'中标一供供方。')
        self.assertEqual(first['priorDisagreement']['correctedSentence'],'中标一供方。')
        self.assertEqual(seen[-1][1],'disagreement-minimal-1')
        state['sha256']='source';self.assertEqual(s.corrected_candidates([item],state,'source')[0]['replacement'],'供供')

    def test_independent_resolution_also_handles_audit_overdeletion(self):
        item,state,_=self.resolve_difference(reverse=True)
        self.assertTrue(state['complete'])
        audit=state['assessments'][item['id']]['audit']
        self.assertEqual(audit['correctedSentence'],'中标一供供方。')
        self.assertEqual(audit['priorDisagreement']['correctedSentence'],'中标一供方。')

    def test_disagreement_is_not_resolved_when_source_is_judged_normal(self):
        item,state,_=self.resolve_difference(confirmation='valid')
        self.assertFalse(state['complete']);self.assertEqual(state['verdicts'][item['id']],'uncertain')

    def test_disagreement_is_not_resolved_on_uncertainty(self):
        item,state,_=self.resolve_difference(confirmation='uncertain')
        self.assertFalse(state['complete']);self.assertEqual(state['verdicts'][item['id']],'uncertain')

    def test_disagreement_missing_proof_is_bounded_and_visible(self):
        item,state,seen=self.resolve_difference(confirmation='missing')
        self.assertFalse(state['complete']);self.assertEqual(state['verdicts'][item['id']],'uncertain')
        self.assertEqual([suffix for _,suffix in seen if suffix.startswith('disagreement-')],
            ['disagreement-minimal-1','disagreement-minimal-1-format-repair'])

    def test_invalid_word_position_produces_precise_repair_feedback(self):
        item=self.item('请按按照计划执行。');row=sf.model_row(item)
        row['variantChecks'][0]['unitUses'][0].update(role='meaningful',phrase='按照')
        row['variantChecks'][0]['unitUses'][1].update(role='redundant',phrase='')
        problems=[];_,ok=s.parse(json.dumps({'repetitionChecks':[row]}),[item],problems=problems)
        self.assertFalse(ok);self.assertEqual(problems[0]['unitIndex'],1)
        self.assertEqual(problems[0]['unitPosition'],1);self.assertEqual(problems[0]['sentence'],item['originalSentence'])
        self.assertIn('没有覆盖',s.repair_prompt('原问题',problems))

    def test_pair_audit_has_actual_neighboring_text(self):
        item=self.item('请按按照计划执行。');data=json.loads(s.prompt([item],audit=True).splitlines()[-1])[0]
        self.assertEqual(data['leftContext'],'请');self.assertEqual(data['rightContext'],'照计划执行。')

    def test_mixed_pairs_never_share_model_input(self):
        good=self.item('计划经经理层讨论。');bad=self.item('事情已经结结束。');seen=[]
        def call(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1]);self.assertEqual(len(data),1)
            seen.append(suffix)
            item=data[0];decision='valid' if item['id']==good['id'] else 'error'
            if decision=='valid':self.assertNotIn(bad['originalSentence'],prompt)
            else:self.assertNotIn(good['originalSentence'],prompt)
            return json.dumps({'repetitionChecks':[sf.model_row(item,decision)]})
        state=s.judge([good,bad],call,10000)
        self.assertTrue(state['complete']);self.assertTrue(state['isolatedPairContexts'])
        self.assertEqual(state['verdicts'],{good['id']:'valid',bad['id']:'error'})
        self.assertEqual(state['calls'],5);self.assertEqual(len(set(seen)),5)

    def test_one_missing_pair_proof_does_not_discard_other_candidates(self):
        good=self.item('计划经经理层讨论。');missing=self.item('事情已经结结束。')
        def call(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0]
            return '{}' if data['id']==missing['id'] else json.dumps({'repetitionChecks':[sf.model_row(data,'valid')]})
        state=s.judge([good,missing],call,10000)
        self.assertFalse(state['complete']);self.assertEqual(state['verdicts'][good['id']],'valid')
        self.assertNotIn(missing['id'],state['verdicts']);self.assertEqual(state['calls'],4)

    def test_identical_contexts_share_proof_without_losing_occurrences(self):
        items=[dict(self.item('计划经经理层讨论。'),id=str(i)) for i in range(24)]
        seen=[]
        def call(prompt,suffix):
            seen.append(suffix);row=json.loads(prompt.splitlines()[-1])[0]
            return json.dumps({'repetitionChecks':[sf.model_row(row,'valid')]})
        state=s.judge(items,call,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['calls'],2)
        self.assertEqual(len(seen),2);self.assertEqual(len(state['verdicts']),24)
        self.assertEqual(state['uniqueContextCount'],1)
        self.assertIsNot(state['assessments']['0'],state['assessments']['1'])

    def test_distinct_contexts_beyond_old_budget_are_all_checked(self):
        items=[dict(self.item('第{}项计划经经理层讨论。'.format(i)),id=str(i)) for i in range(24)]
        def call(prompt,suffix):
            row=json.loads(prompt.splitlines()[-1])[0]
            return json.dumps({'repetitionChecks':[sf.model_row(row,'valid')]})
        state=s.judge(items,call,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['calls'],48)
        self.assertEqual(len(state['verdicts']),24)
        self.assertLessEqual(state['calls'],state['callBudget'])

    def test_isolated_pair_workers_are_bounded(self):
        items=[dict(self.item('第{}项计划经经理层讨论。'.format(i)),id=str(i)) for i in range(3)]
        barrier=threading.Barrier(3);threads=set()
        def call(prompt,suffix):
            threads.add(threading.get_ident());barrier.wait(timeout=5)
            return json.dumps({'repetitionChecks':[sf.model_row(json.loads(prompt.splitlines()[-1])[0],'valid')]})
        state=s.judge(items,call,10000)
        self.assertTrue(state['complete']);self.assertEqual(len(threads),3)
        self.assertEqual(s.health()['maxConcurrentSemanticCalls'],3)

    def test_non_pair_candidates_are_retained_in_mixed_review(self):
        items=[self.item('计划经经理层讨论。'),self.item('中标一供供方交货。'),self.item('总装装装配')]
        def call(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])
            return json.dumps({'repetitionChecks':[sf.model_row(x,'error' if x['id']==items[-1]['id'] else 'valid') for x in data]})
        state=s.judge(items,call,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['verdicts'][items[-1]['id']],'error')

    def test_worker_http_sessions_are_private_and_reused(self):
        barrier=threading.Barrier(3)
        def run(_):
            first=c.get_http_session();barrier.wait(timeout=5)
            return first,c.get_http_session()
        fake=types.SimpleNamespace(Session=lambda:object())
        with patch.dict(sys.modules,{'requests':fake}):
            with ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(run,range(3)))
        self.assertTrue(all(a is b for a,b in rows));self.assertEqual(len({id(a) for a,_ in rows}),3)

    def test_main_http_session_behavior_is_preserved(self):
        sentinel=object()
        with patch.object(c,'SESSION',sentinel):self.assertIs(c.get_http_session(),sentinel)



if __name__=='__main__':unittest.main()
