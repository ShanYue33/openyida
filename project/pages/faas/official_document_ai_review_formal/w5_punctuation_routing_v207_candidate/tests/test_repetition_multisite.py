"""Target identity and independent original semantics; no live model in unit tests."""
import json
import pathlib
import unittest
from test_repeated_text import c, sf, payload
import repetition_semantics as s
import repetition_multisite_support as corpus


class MultisiteSemanticsTests(unittest.TestCase):
    def items(self,text):
        items,complete=c.repeated_text_candidates(payload(text))
        self.assertTrue(complete)
        return items

    def test_each_occurrence_focus_keeps_exact_clause_and_complete_context(self):
        text='佣金金额调整后，佣金金额双方确认，最终佣金金额按约执行。'
        items=self.items(text)
        self.assertEqual(len(items),3)
        seen=[]
        for item in items:
            row=json.loads(s.original_prompt([item]).splitlines()[-1])[0]
            marked=row['markedSentence'];seen.append(marked)
            self.assertEqual(marked.count('金[1]金[2]'),1)
            clause=marked.replace('金[1]金[2]','金金')
            self.assertEqual(clause,row['originalSentence'])
            self.assertEqual(row['contextSentence'],text)
            self.assertEqual(text[row['contextStart']:row['contextStart']+len(clause)],clause)
            self.assertEqual(marked.index('金[1]')+row['contextStart'],item['candidateStart'])
            self.assertEqual(item['originalSentence'],text)
            self.assertNotIn('editOptions',row)
            self.assertEqual(''.join(row['joinReading']),clause)
            self.assertEqual(len(row['joinReading'][0]),row['candidateStart']+1)
        self.assertEqual(len(set(seen)),3)

    def test_pair_edit_marks_only_target_and_preserves_other_occurrences(self):
        items=self.items('佣金金额及佣金金额经确认后支付。')
        for item in items:
            row=json.loads(s.prompt([item],audit=True).splitlines()[-1])[0]
            for v,expected in zip(row['variants'],s.comparison_variants(item)):
                self.assertEqual(v['markedSentence'],expected['markedSentence'])
                self.assertEqual(v['markedSentence'].replace('金[1]','金').replace('金[2]','金'),expected['sentence'])
                if v['unitCount']==2:self.assertEqual(''.join(v['joinReading']),expected['sentence'])
                else:self.assertNotIn('joinReading',v)

    def test_broad_normal_anchor_gets_original_only_independent_reassessment(self):
        items=self.items('佣金金额双方确认，最终佣金金额按约执行。')
        calls=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];calls.append((data,suffix))
            self.assertTrue(data['originalOnly'])
            self.assertNotIn('editOptions',data)
            row=sf.model_row(data,'valid')
            phrases=['佣金金额','金额'] if suffix.startswith('semantic-') else ['佣金','金额']
            for use,phrase in zip(row['variantChecks'][0]['unitUses'],phrases):use['phrase']=phrase
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge(items,model,10000)
        self.assertTrue(state['complete'])
        self.assertEqual(state['calls'],4)
        self.assertEqual(set(state['verdicts'].values()),{'valid'})
        self.assertTrue(all('audit-' not in suffix for _,suffix in calls))

    def test_unresolved_reassessment_remains_incomplete_without_deletion(self):
        item=self.items('佣金金额双方确认。')[0]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0]
            if suffix.startswith('interpretation-'):return '{}'
            row=sf.model_row(data,'valid')
            row['variantChecks'][0]['unitUses'][0]['phrase']='佣金金额'
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],model,10000)
        self.assertFalse(state['complete'])
        self.assertEqual(state['calls'],3)
        self.assertEqual(state['verdicts'][item['id']],'uncertain')

    def test_same_sentence_normal_and_error_have_independent_positions(self):
        items=self.items('实施总结结论已形成，相关事项已经结结束。')
        self.assertEqual(len(items),2)
        seen=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];seen.append(data)
            decision='valid' if data['id']==items[0]['id'] else 'error'
            return json.dumps({'repetitionChecks':[sf.model_row(data,decision)]})
        state=s.judge(items,model,10000)
        self.assertEqual(state['verdicts'],{items[0]['id']:'valid',items[1]['id']:'error'})
        self.assertEqual(state['calls'],5)
        self.assertEqual(len({x['candidateStart']+x.get('contextStart',0) for x in seen}),2)
        self.assertTrue(state['complete'])

    def test_no_case_words_added_to_production_module(self):
        text=pathlib.Path(s.__file__).read_text(encoding='utf-8')
        for word in ['佣金金额','综合合计','实施总结结论','徐徐']:
            self.assertNotIn(word,text)

    def test_single_character_function_needs_grammar_composition_check(self):
        item=self.items('请按按照计划执行。')[0];calls=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];calls.append(suffix)
            decision='valid' if suffix=='semantic-1' else 'error'
            row=sf.model_row(data,decision)
            if suffix=='semantic-1':
                for use,phrase in zip(row['variantChecks'][0]['unitUses'],['按','按照']):
                    use.update(phrase=phrase,meaning='介词功能'+phrase)
            if suffix.startswith('interpretation-'):
                self.assertIn('两个同义介词连续引出同一个依据',prompt)
                self.assertNotIn('editOptions',data)
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],model,10000)
        self.assertTrue(state['complete'])
        self.assertEqual(state['verdicts'][item['id']],'error')
        self.assertEqual(calls,['semantic-1','interpretation-1','source-conflict-1','audit-1'])
        self.assertEqual(state['assessments'][item['id']]['audit']['correctedSentence'],'请按照计划执行。')

    def test_pair_error_requires_independent_source_before_deletion(self):
        item=self.items('这件事情已经结结束。')[0];calls=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];calls.append((data,suffix))
            if suffix.startswith(('semantic-','interpretation-')):
                self.assertTrue(data['originalOnly'])
                self.assertNotIn('editOptions',data)
            return json.dumps({'repetitionChecks':[sf.model_row(data,'error')]})
        state=s.judge([item],model,10000)
        self.assertTrue(state['complete'])
        self.assertEqual(state['verdicts'][item['id']],'error')
        self.assertEqual([suffix for _,suffix in calls],['semantic-1','interpretation-1','audit-1'])
        self.assertEqual(state['assessments'][item['id']]['audit']['correctedSentence'],'这件事情已经结束。')

    def test_missing_independent_source_does_not_authorize_error(self):
        item=self.items('这件事情已经结结束。')[0];calls=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];calls.append(suffix)
            if suffix.startswith('interpretation-'):return '{}'
            return json.dumps({'repetitionChecks':[sf.model_row(data,'error')]})
        state=s.judge([item],model,10000)
        self.assertFalse(state['complete'])
        self.assertEqual(state['verdicts'][item['id']],'uncertain')
        self.assertFalse(any(x.startswith('audit-') for x in calls))
        self.assertEqual(len(calls),3)

    def normal_conflict(self,confirmation):
        item=self.items('事项由工程技术部部长确认。')[0];seen=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];seen.append((data,suffix))
            if suffix.startswith('normal-confirm-'):
                self.assertTrue(data['originalOnly'])
                self.assertNotIn('editOptions',data)
                self.assertNotIn('priorError',prompt)
                if confirmation=='missing':return '{}'
                decision=confirmation
            else:decision='error' if suffix.startswith('semantic-') else 'valid'
            return json.dumps({'repetitionChecks':[sf.model_row(data,decision)]})
        return item,s.judge([item],model,10000),seen

    def test_disagreement_needs_two_normal_proofs_to_restore_normal(self):
        item,state,seen=self.normal_conflict('valid')
        self.assertEqual(state['verdicts'][item['id']],'valid')
        self.assertEqual(state['calls'],3)
        self.assertEqual(seen[-1][1],'normal-confirm-1')
        proof=state['assessments'][item['id']]['first']
        self.assertEqual(proof['priorError']['decision'],'error')
        self.assertEqual(proof['independentNormal']['decision'],'valid')

    def test_disagreement_with_unknown_or_opposite_proof_stays_pending(self):
        for outcome in ('uncertain','error','missing'):
            item,state,_=self.normal_conflict(outcome)
            self.assertFalse(state['complete'])
            self.assertEqual(state['verdicts'][item['id']],'uncertain')
            self.assertLessEqual(state['calls'],4)

    def test_overwide_normal_explanation_must_survive_source_validation(self):
        item=self.items('自管库库入库完成。')[0];seen=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];seen.append(suffix)
            row=sf.model_row(data,'valid' if suffix=='interpretation-1' else 'error')
            if suffix=='interpretation-1':
                for use,phrase in zip(row['variantChecks'][0]['unitUses'],['自管库','库入库']):
                    use['phrase']=phrase
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],model,10000)
        self.assertTrue(state['complete'])
        self.assertEqual(state['verdicts'][item['id']],'error')
        self.assertEqual(seen,['semantic-1','interpretation-1','normal-confirm-1','audit-1'])
        proof=state['assessments'][item['id']]
        self.assertIn('unconfirmedNormal',proof['first'])
        self.assertEqual(proof['audit']['correctedSentence'],'自管库入库完成。')

    def misordered_three_units(self):
        item=self.items('盘活现有生产产产能。')[0]
        row=sf.model_row(item,'error')
        uses=row['variantChecks'][0]['unitUses']
        for use,role,phrase in zip(uses,['meaningful','meaningful','redundant'],['生产','产能','']):
            use.update(role=role,phrase=phrase)
        return item,row

    def test_unique_three_unit_phrase_inventory_aligns_without_changing_edit(self):
        item,row=self.misordered_three_units()
        parsed=s.normalize_comparison(row,item)
        self.assertEqual(parsed['decision'],'error')
        self.assertEqual(parsed['correctedSentence'],'盘活现有生产产能。')
        check=parsed['variantChecks'][0]
        self.assertEqual([u['role'] for u in check['unitUses']],['meaningful','redundant','meaningful'])
        self.assertEqual(check['sourceUnitAlignment']['providedUnitUses'],row['variantChecks'][0]['unitUses'])
        self.assertEqual(row['variantChecks'][0]['unitUses'][1]['phrase'],'产能')

    def test_unique_alignment_still_requires_independent_deletion_audit(self):
        item,row=self.misordered_three_units();calls=[]
        def model(prompt,suffix):
            calls.append(suffix)
            return json.dumps({'repetitionChecks':[row]}) if suffix=='semantic-1' else '{}'
        state=s.judge([item],model,10000)
        self.assertFalse(state['complete'])
        self.assertEqual(state['verdicts'][item['id']],'uncertain')
        self.assertEqual(calls,['semantic-1','audit-1','audit-1-format-repair'])

    def test_alignment_cannot_borrow_another_occurrence_or_invent_phrase(self):
        item,row=self.misordered_three_units()
        row['variantChecks'][0]['unitUses'][1]['phrase']='生产能力'
        self.assertIsNone(s.normalize_comparison(row,item))
        item=self.items('产能不足，盘活现有生产产产能。')[0]
        row['id']=item['id']
        row['variantChecks'][0]['unitUses'][1]['phrase']='产能不足'
        self.assertIsNone(s.normalize_comparison(row,item))

    def test_two_unit_and_normal_claims_cannot_be_relabelled(self):
        item=self.items('盘活生产产能。')[0];row=sf.model_row(item,'error')
        row['variantChecks'][0]['unitUses'][0].update(role='meaningful',phrase='产能')
        row['variantChecks'][0]['unitUses'][1].update(role='redundant',phrase='')
        self.assertIsNone(s.normalize_comparison(row,item))
        item,row=self.misordered_three_units()
        row['variantChecks'][0]['acceptable']=True
        self.assertIsNone(s.normalize_comparison(row,item))


def corpus_test(case):
    def test(self):
        p=corpus.payload(case);items=corpus.candidates(p,case)
        expected={x['id']:(x,e) for x,e in zip(items,case['expectedOccurrences'])}
        def call(prompt,suffix):
            rows=[]
            for data in json.loads(prompt.splitlines()[-1]):
                item,e=expected[data['id']]
                corrected=corpus.expected_sentence(item,e) if e['decision']=='error' else None
                rows.append(sf.model_row(data,e['decision'],corrected))
            return json.dumps({'repetitionChecks':rows})
        state=s.judge(items,call,10000)
        corpus.validate(case,p,items,state)
    return test

for case in corpus.cases():
    setattr(MultisiteSemanticsTests,'test_corpus_'+case['id'],corpus_test(case))

if __name__=='__main__':
    unittest.main()
