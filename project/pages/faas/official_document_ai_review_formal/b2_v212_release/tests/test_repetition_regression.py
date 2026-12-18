"""Offline contract tests with explicit stubs, not a claim of model accuracy.

Run run_repetition_live_regression.py separately to verify actual AI decisions.
"""
import copy
import json
import unittest

from test_repeated_text import c, r, sf
import repetition_semantics as s
import repetition_regression_support as corpus


class RecentRepetitionRegressionTests(unittest.TestCase):
    def test_corpus_accounts_for_all_twelve_real_false_positive_occurrences(self):
        cases = corpus.cases()
        normal = [x for x in cases if x['origin'] == 'confirmed_false_positive']
        self.assertEqual(len(normal), 12)
        self.assertEqual(len({x['documentNo'] for x in normal}), 11)
        self.assertEqual({x['token'] for x in normal}, {'厂厂', '部部', '费费', '装装', '经经', '供供'})
        self.assertEqual(len({x['id'] for x in cases}), len(cases))
        for case in cases:
            if case.get('pairedWith'):
                paired = next(x for x in cases if x['id'] == case['pairedWith'])
                self.assertEqual(case['correctedSentence'], paired['text'])

    def test_recent_normals_are_candidates_not_lexically_whitelisted(self):
        for case in corpus.cases():
            with self.subTest(case=case['id']):
                self.assertIsNone(r.LEGAL.search(case['text']))
                items = corpus.candidates(corpus.payload(case), case)
                self.assertEqual(len(items), 1)

    def test_uncertain_cannot_resolve_recent_false_positives_or_claim_success(self):
        for case in corpus.cases():
            if case['expected'] != 'valid':
                continue
            with self.subTest(case=case['id']):
                p = corpus.payload(case)
                items = corpus.candidates(p, case)
                corpus.bind(p, sf.state(p, {x['id']: 'uncertain' for x in items}))
                old = c.build_record_detail_rows(r.findings(items, {x['id']: 'error' for x in items}), c.REVIEW_RECORD_FIELDS)
                self.assertEqual(c.normal_repeated_text_history(old, c.REVIEW_RECORD_FIELDS, p), set())
                self.assertEqual(c.unmatched_repeated_text_history(old, [], c.REVIEW_RECORD_FIELDS, p), set())
                out = dict(parseSuccess=True, details=[])
                c.apply_final_source_boundary(p, out)
                self.assertEqual(out['reviewConclusion'], '待确认')

    def test_three_authored_sources_and_excluded_metadata(self):
        for text, token in [('总装装配说明.pdf', '装装'), ('事项结结束说明.pdf', '结结')]:
            case = dict(id='attachment', kind='attachment', text=text, token=token)
            p = corpus.payload(case)
            p.update(summary='已经结结束', companyName='已经结结束', documentNo='已经结结束', content='已经结结束')
            items = corpus.candidates(p, case)
            self.assertEqual({x['kind'] for x in items}, {'attachment'})

    def test_same_normal_and_error_remain_distinct_in_one_document(self):
        p = dict(mode='trial', documentTitle='事项说明', documentType='通报', attachmentTitles=[],
                 bodyText='总装装配\n这件事情已经结结束。', _bodyRichText='<p>总装装配</p><p>这件事情已经结结束。</p>')
        original = copy.deepcopy(p)
        items, _ = c.repeated_text_candidates(p)
        corpus.bind(p, sf.state(p, {x['id']: 'valid' if x['token'] == '装装' else 'error' for x in items}))
        out = dict(parseSuccess=True, details=[])
        c.apply_final_source_boundary(p, out)
        c.apply_issue_group_presentation(out)
        self.assertEqual((out['redCount'], out['yellowCount'], len(out['details'])), (0, 1, 1))
        self.assertIn('结结', out['details'][0]['originalSnippet'])
        for key, value in original.items():
            self.assertEqual(p[key], value)


def case_test(case):
    def test(self):
        p = corpus.payload(case)
        items = corpus.candidates(p, case)
        seen = []

        def stub(prompt, suffix):
            # Deliberate stub: validates parsing, independent audit, and projection.
            seen.append(suffix)
            return json.dumps({'repetitionChecks': [sf.model_row(x, case['expected'], case['correctedSentence']) for x in json.loads(prompt.splitlines()[-1])]})

        state = s.judge(items, stub, 10000)
        expected_calls=['semantic-1']
        # The fixture uses single-unit anchors, requiring grammar composition.
        if case['expected']=='valid':expected_calls.append('interpretation-1')
        if case['expected']=='error':
            if len(items[0]['editOptions'])==1:expected_calls.append('interpretation-1')
            smaller=next(i for i,o in enumerate(items[0]['editOptions']) if o['editedSentence']==case['correctedSentence'])
            expected_calls += ['semantic-1-minimal-'+str(i+1) for i in range(smaller)]
            expected_calls += ['audit-1']+['audit-1-minimal-'+str(i+1) for i in range(smaller)]
        self.assertEqual(seen,expected_calls)
        corpus.validate(case, p, items, state)
    return test


for _case in corpus.cases():
    setattr(RecentRepetitionRegressionTests, 'test_case_' + _case['id'], case_test(_case))

if __name__ == '__main__':
    unittest.main()
