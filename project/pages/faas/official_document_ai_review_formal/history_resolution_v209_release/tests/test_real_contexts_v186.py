import unittest
import repetition_actual_context_support as actual
import repetition_semantics as semantics
import review_core as c


class ActualContextTests(unittest.TestCase):
    def test_both_repeated_sentences_have_distinct_source_locations(self):
        cases=actual.cases()
        for case in cases:
            p=actual.payload(case)
            items=actual.candidates(p,case)
            self.assertEqual(len(items),2 if case['id'].startswith('qs1946') else 1)
            for item in items:
                prompt=semantics.original_prompt([item])
                self.assertIn(item['originalSentence'],prompt)
                self.assertNotIn(case['documentNo'],prompt)
                if case['id'].startswith('qs1946'):
                    shown=semantics.model_input_item(item)
                    self.assertEqual(shown['contextSentence'],item['originalSentence'])
                    self.assertEqual(shown['originalSentence'],'收到运营商发布的常态化检测测试结果合格通知')
                    self.assertEqual(shown['originalSentence'][shown['candidateStart']:shown['candidateEnd']],'测测')
    def test_missing_semantic_evidence_is_system_status_not_text_error(self):
        for case in actual.cases():
            p=actual.payload(case);items=actual.candidates(p,case)
            p['_repeatedTextState']={'version':semantics.VERSION,'sha256':c.review_source_snapshot(p)['sha256'],
                'complete':False,'verdicts':{},'assessments':{},'failures':[{'reason':'semantic_call_failed'}]}
            out={'parseSuccess':True,'details':[]}
            c.apply_final_source_boundary(p,out)
            self.assertTrue(out['repeatedTextIncomplete'])
            self.assertEqual(out['redCount'],0)
            self.assertEqual(out['yellowCount'],0)
            self.assertFalse(any('重复字' in str(x) for x in out['details']))


if __name__=='__main__':unittest.main()
