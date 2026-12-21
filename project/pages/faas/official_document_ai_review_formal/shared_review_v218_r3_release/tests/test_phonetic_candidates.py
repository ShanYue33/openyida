import json
from pathlib import Path
import unittest
import phonetic_candidates as p
import detail_quality as q


class PhoneticTests(unittest.TestCase):
    def test_general_index_is_frozen_and_has_no_manual_entries(self):
        data,_=p.index()
        manifest=json.loads((Path(p.__file__).with_name('language_data')/'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['manualEntries'],0)
        self.assertGreater(len(data['words']),20000)
        self.assertGreater(len(data['characters']),20000)

    def test_substitution_candidates_preserve_length_and_other_characters(self):
        for text in ('系统通过验收后转入正试运行。','请及时提拱申请资料。','请记录结伦。'):
            proposals=p.alternatives(text)
            self.assertTrue(proposals)
            for proposal in proposals:
                self.assertEqual(len(text),len(proposal))
                self.assertEqual(sum(a!=b for a,b in zip(text,proposal)),1)

    def test_general_index_recalls_multiple_unrelated_examples(self):
        for text,correct in [('系统通过验收后转入正试运行。','系统通过验收后转入正式运行。'),
                             ('请及时提拱申请资料。','请及时提供申请资料。'),
                             ('请记录结伦。','请记录结论。')]:
            self.assertIn(correct,p.alternatives(text))

    def test_proposals_never_approve_a_candidate_on_their_own(self):
        d={'rule':'W5','originalSnippet':'系统通过验收后转入正试运行。'}
        raw=json.dumps({'verdicts':[{'id':'a','decision':'confirmed','reasonCode':'defect_confirmed','reason':'存在候选'}]})
        self.assertEqual(q.decisions(raw,[{'id':'a','detail':d}])['a']['decision'],'uncertain')

    def test_english_names_and_digits_not_rewritten(self):
        self.assertEqual(p.alternatives('BLUE OPTICSQ 2026'),())

    def test_production_generator_contains_no_target_word_entries(self):
        text=Path(p.__file__).read_text(encoding='utf-8')
        for word in ('提拱','正试','比列','SKY','OPTICSQ'):
            self.assertNotIn(word,text)

if __name__=='__main__':unittest.main()
