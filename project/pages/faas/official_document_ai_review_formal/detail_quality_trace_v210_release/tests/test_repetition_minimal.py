import copy
import json
import unittest
from test_repeated_text import c, r, sf, payload
import repetition_semantics as s


class MinimalSemanticTests(unittest.TestCase):
    def item(self,text='工程技术部部部长'):
        return c.repeated_text_candidates(payload(text))[0][0]

    def parse(self,row,item):
        return s.parse(json.dumps({'repetitionChecks':[row]},ensure_ascii=False),[item])

    def test_unit_accounting_uses_original_coordinates(self):
        item=self.item();variants=s.comparison_variants(item)
        self.assertEqual([x['unitCount'] for x in variants],[3,2,1])
        self.assertEqual([x['deletedUnits'] for x in variants],[0,1,2])
        self.assertEqual(variants[0]['markedSpan'],'部[1]部[2]部[3]')
        self.assertEqual(variants[1]['sentence'],'工程技术部部长')
        self.assertEqual(variants[1]['leftContext'],'工程技术')
        self.assertEqual(variants[1]['rightContext'],'长')

    def test_least_semantically_valid_deletion_wins_even_if_shorter_is_fluent(self):
        item=self.item('总装装装配');row=sf.model_row(item)
        self.assertTrue(all(x['acceptable'] for x in row['variantChecks'][1:]))
        # Old-style final choice cannot override the complete semantic comparisons.
        row.update(decision='error',correctedSentence='总装配')
        result,ok=self.parse(row,item)
        self.assertTrue(ok);self.assertEqual(result[item['id']]['correctedSentence'],'总装装配')

    def test_rejects_previous_unaccounted_valid_response(self):
        item=self.item()
        self.assertFalse(self.parse(sf.row(item['id'],'valid'),item)[1])
        row=sf.model_row(item,'valid');row['variantChecks'][0]['unitUses'].pop()
        self.assertFalse(self.parse(row,item)[1])

    def test_rejects_previous_bare_overdeletion_response(self):
        item=self.item('总装装装配')
        self.assertFalse(self.parse(sf.row(item['id'],'error','总装配'),item)[1])

    def test_correctly_requires_two_deletions_when_one_does_not_repair_sentence(self):
        item=self.item('已经结结结束。')
        result,ok=self.parse(sf.model_row(item,corrected='已经结束。'),item)
        self.assertTrue(ok);self.assertEqual(result[item['id']]['correctedSentence'],'已经结束。')

    def test_uncertain_smaller_edit_blocks_larger_edit(self):
        item=self.item();row=sf.model_row(item)
        row['variantChecks'][1]['acceptable']=None
        result,ok=self.parse(row,item)
        self.assertTrue(ok);self.assertEqual(result[item['id']]['decision'],'uncertain')

    def test_meaning_changed_smaller_edit_is_not_accepted(self):
        item=self.item();row=sf.model_row(item)
        for check in row['variantChecks'][1:]:check['meaningPreserved']=False
        result,ok=self.parse(row,item)
        self.assertTrue(ok);self.assertEqual(result[item['id']]['decision'],'uncertain')

    def test_deleted_variant_can_be_ungrammatical_without_remaining_redundancy(self):
        item=self.item();row=sf.model_row(item)
        row['variantChecks'][-1].update(acceptable=False,meaningPreserved=False,reason='删除破坏了词语结构')
        result,ok=self.parse(row,item)
        self.assertTrue(ok);self.assertEqual(result[item['id']]['correctedSentence'],'工程技术部部长')

    def test_normal_triplication_is_not_forced_to_error_by_count(self):
        item=self.item();calls=[]
        def call(prompt,suffix):
            calls.append(suffix)
            return json.dumps({'repetitionChecks':[sf.model_row(item,'valid')]})
        state=s.judge([item],call,10000)
        self.assertEqual(state['verdicts'][item['id']],'valid');self.assertEqual(calls,['semantic-1'])

    def test_matrix_rejects_missing_duplicate_and_unknown_variants(self):
        item=self.item();original=sf.model_row(item)
        for mutate in (lambda x:x.pop(),lambda x:x.append(x[0]),lambda x:x[1].update(variantId='unknown')):
            row=copy.deepcopy(original);mutate(row['variantChecks'])
            self.assertFalse(self.parse(row,item)[1])

    def test_matrix_rejects_invalid_types_counts_and_conflicting_roles(self):
        item=self.item();original=sf.model_row(item)
        for change in ({'acceptable':1},{'meaningPreserved':'true'},{'unitUses':[]},{'acceptable':True},{'reason':''}):
            row=copy.deepcopy(original);row['variantChecks'][0].update(change)
            self.assertFalse(self.parse(row,item)[1])

    def test_contradictory_independent_matrix_still_requires_confirmation(self):
        item=self.item()
        def call(prompt,suffix):
            return json.dumps({'repetitionChecks':[sf.model_row(item,'valid' if suffix.startswith('audit') else 'error')]})
        state=s.judge([item],call,10000)
        self.assertEqual(state['verdicts'][item['id']],'uncertain');self.assertFalse(state['complete'])

    def test_single_bounded_format_repair_can_supply_missing_matrix(self):
        item=self.item();seen=[]
        def call(prompt,suffix):
            seen.append(suffix)
            row=sf.model_row(item) if suffix!='semantic-1' else sf.row(item['id'],corrected=item['editedSentence'])
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],call,10000)
        self.assertTrue(state['complete']);self.assertEqual(seen,['semantic-1','semantic-1-format-repair','audit-1'])

    def test_missing_matrix_never_falls_back_to_lexical_or_old_decision(self):
        item=self.item();seen=[]
        def call(prompt,suffix):
            seen.append(suffix)
            return json.dumps({'repetitionChecks':[sf.row(item['id'],corrected=item['editedSentence'])]})
        state=s.judge([item],call,10000)
        self.assertFalse(state['complete']);self.assertEqual(len(seen),2);self.assertEqual(state['verdicts'],{})

    def test_pending_matrix_remains_visible_and_preserves_source(self):
        p=payload('工程技术部部部长');before=copy.deepcopy(p)
        state=s.judge(c.repeated_text_candidates(p)[0],lambda *args:'{}',10000)
        state['sha256']=c.review_source_snapshot(p)['sha256'];p['_repeatedTextState']=state
        out=dict(parseSuccess=True,details=[]);c.apply_final_source_boundary(p,out)
        self.assertEqual(out['reviewConclusion'],'待确认');self.assertEqual(out['redCount'],0)
        self.assertEqual(p['bodyText'],before['bodyText'])

    def test_candidate_correction_revalidates_semantic_matrix(self):
        p=payload('总装装装配');items=c.repeated_text_candidates(p)[0]
        state=sf.state(p,{items[0]['id']:'error'})
        self.assertEqual(s.corrected_candidates(items,state,state['sha256'])[0]['replacement'],'装装')
        for phase in ('first','audit'):state['assessments'][items[0]['id']][phase]['correctedSentence']='总装配'
        self.assertEqual(s.corrected_candidates(items,state,state['sha256']),[])

    def test_standalone_semantics_prevents_comparative_overdeletion(self):
        item=self.item('总装装装配');seen=[]
        def call(prompt,suffix):
            seen.append((prompt,suffix));batch=json.loads(prompt.splitlines()[-1])
            if '-minimal-' in suffix:
                self.assertEqual(batch[0]['originalSentence'],'总装装配')
                self.assertNotIn('总装装装配',prompt)
                return json.dumps({'repetitionChecks':[sf.model_row(batch[0],'valid')]})
            return json.dumps({'repetitionChecks':[sf.model_row(item,corrected='总装配')]})
        state=s.judge([item],call,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['calls'],4)
        self.assertEqual(state['assessments'][item['id']]['first']['correctedSentence'],'总装装配')
        self.assertEqual(state['assessments'][item['id']]['audit']['correctedSentence'],'总装装配')

    def test_unknown_standalone_semantics_blocks_overdeletion(self):
        item=self.item('总装装装配')
        def call(prompt,suffix):
            return '{}' if '-minimal-' in suffix else json.dumps({'repetitionChecks':[sf.model_row(item,corrected='总装配')]})
        state=s.judge([item],call,10000)
        self.assertFalse(state['complete']);self.assertEqual(state['verdicts'][item['id']],'uncertain')

    def test_standalone_budget_is_bounded_and_overflow_pending(self):
        items=[dict(self.item('第{}项已经结结结束。'.format(i)),id=str(i)) for i in range(12)]
        def call(prompt,suffix):
            batch=json.loads(prompt.splitlines()[-1])
            return json.dumps({'repetitionChecks':[sf.model_row(x,corrected=x['originalSentence'].replace('结结结','结')) for x in batch]})
        state=s.judge(items,call,50000)
        self.assertFalse(state['complete']);self.assertLessEqual(state['calls'],10)

    def test_meaning_rejection_cannot_bypass_independent_minimal_check(self):
        item=self.item('总装装装配');seen=[]
        def call(prompt,suffix):
            seen.append(suffix);batch=json.loads(prompt.splitlines()[-1])
            if '-minimal-' in suffix:return json.dumps({'repetitionChecks':[sf.model_row(batch[0],'valid')]})
            if '-preserve-' in suffix:
                self.assertEqual(len(batch[0]['editOptions']),1)
                self.assertEqual(batch[0]['editOptions'][0]['editedSentence'],'总装装配')
                return json.dumps({'repetitionChecks':[sf.model_row(batch[0])]})
            row=sf.model_row(item,corrected='总装配');row['variantChecks'][1]['meaningPreserved']=False
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],call,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['calls'],6)
        self.assertEqual(state['assessments'][item['id']]['first']['correctedSentence'],'总装装配')

    def test_unknown_preservation_cannot_authorize_either_deletion(self):
        item=self.item('总装装装配')
        def call(prompt,suffix):
            batch=json.loads(prompt.splitlines()[-1])
            if '-minimal-' in suffix:return json.dumps({'repetitionChecks':[sf.model_row(batch[0],'valid')]})
            if '-preserve-' in suffix:return '{}'
            row=sf.model_row(item,corrected='总装配');row['variantChecks'][1]['meaningPreserved']=False
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],call,10000)
        self.assertFalse(state['complete']);self.assertEqual(state['verdicts'][item['id']],'uncertain')

    def test_internal_explanation_does_not_pollute_user_facing_detail(self):
        p=payload('总装装装配');items=c.repeated_text_candidates(p)[0];item=items[0]
        row=sf.model_row(item)
        for check in row['variantChecks']:
            check['reason']='内部核验说明'*50
            for use in check['unitUses']:use['meaning']='内部语义依据'*20
        state=s.judge(items,lambda *a:json.dumps({'repetitionChecks':[row]}),10000)
        self.assertTrue(state['complete']);state['sha256']=c.review_source_snapshot(p)['sha256'];p['_repeatedTextState']=state
        out=dict(parseSuccess=True,details=[]);c.apply_final_source_boundary(p,out)
        self.assertEqual(out['yellowCount'],1)
        self.assertNotIn('内部核验说明',json.dumps(out['details'],ensure_ascii=False))
        self.assertLess(len(out['details'][0]['description']),200)

    def test_internal_explanations_are_still_bounded(self):
        item=self.item();row=sf.model_row(item);row['variantChecks'][0]['reason']='字'*1001
        self.assertFalse(self.parse(row,item)[1])
        row=sf.model_row(item);row['variantChecks'][0]['unitUses'][0]['meaning']='字'*201
        self.assertFalse(self.parse(row,item)[1])

if __name__=='__main__':unittest.main()
