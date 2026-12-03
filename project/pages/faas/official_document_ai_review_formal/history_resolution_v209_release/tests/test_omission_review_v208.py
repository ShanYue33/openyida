import json
import unittest
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

import omission_review as o
import review_core as core


def source(body):
    payload=dict(documentTitle='关于工作事项的请示',bodyText=body,attachmentTitles=[])
    return core.review_source_snapshot(payload),core.source_document_blocks(payload)


def answer(prompt, proposed=True, decision='confirmed'):
    if 'checkedSentenceIds' in prompt:
        data=json.loads(prompt.splitlines()[-1])['sentences']
        candidates=[]
        if proposed:
            s=next(x for x in data if '现场指导' in x['text'])
            candidates=[dict(sentenceId=s['id'],exactQuote=s['text'],occurrence=1,
                             insertionIndex=s['text'].index('现场指导')+len('现场指导'),
                             insertText='下',reason='介词结构缺少必要连接字。')]
        return json.dumps(dict(checkedSentenceIds=[x['id'] for x in data],candidates=candidates),ensure_ascii=False)
    return json.dumps(dict(decision=decision,reason='原句的介词结构需要该字才能完整表达。'),ensure_ascii=False)


class OmissionReviewV208(unittest.TestCase):
    def test_source_bound_insert_and_independent_confirmation(self):
        snap,structure=source('在工程师的现场指导，班组完成了设备调试。')
        calls=[]
        def call(prompt,suffix):
            calls.append(prompt);return answer(prompt)
        state=o.judge(snap,structure,call,20000)
        self.assertTrue(state['complete']);self.assertEqual(len(calls),2)
        self.assertEqual(len(state['details']),1)
        detail=state['details'][0]
        self.assertEqual(detail['_w5Edit']['start'],snap['records'][1]['text'].index('现场指导')+len('现场指导'))
        self.assertEqual(detail['_w5Edit']['replacement'],'下')
        self.assertEqual(detail['riskLevel'],'黄色预警')
        self.assertIn(detail['originalSnippet'],snap['records'][1]['text'])

    def test_normal_sentence_and_rejected_candidate_do_not_emit(self):
        snap,structure=source('在工程师的现场指导，班组完成了设备调试。')
        rejected=o.judge(snap,structure,lambda p,s:answer(p,decision='rejected'),20000)
        self.assertTrue(rejected['complete']);self.assertEqual(rejected['details'],[])
        normal=o.judge(snap,structure,lambda p,s:answer(p,proposed=False),20000)
        self.assertTrue(normal['complete']);self.assertEqual(normal['details'],[])

    def test_invalid_source_and_partial_coverage_are_not_complete(self):
        snap,structure=source('在工程师的现场指导，班组完成了设备调试。')
        def wrong(prompt,suffix):
            if 'checkedSentenceIds' in prompt:
                data=json.loads(prompt.splitlines()[-1])['sentences']
                return json.dumps(dict(checkedSentenceIds=[],candidates=[dict(sentenceId=data[0]['id'],
                    exactQuote='不存在的原句',occurrence=1,insertionIndex=1,insertText='下',reason='缺字')]),ensure_ascii=False)
            return answer(prompt)
        state=o.judge(snap,structure,wrong,20000)
        self.assertFalse(state['complete']);self.assertTrue(state['uncheckedSentenceIds'])
        self.assertIn('sentences_unchecked',state['failures'])

    def test_transport_failure_and_evidence_insufficient_have_distinct_states(self):
        snap,structure=source('在工程师的现场指导，班组完成了设备调试。')
        failed=o.judge(snap,structure,lambda p,s:(_ for _ in ()).throw(RuntimeError('offline')),20000)
        self.assertFalse(failed['complete']);self.assertTrue(any(x['status']=='call_failed' for x in failed['attempts']))
        uncertain=o.judge(snap,structure,lambda p,s:answer(p,decision='uncertain'),20000)
        self.assertFalse(uncertain['complete']);self.assertEqual(len(uncertain['evidenceInsufficient']),1)
        self.assertIn('evidence_insufficient',uncertain['incompleteReasons'])
        self.assertEqual(uncertain['details'],[])

    def test_table_cells_remain_separate_sentence_units(self):
        snap,structure=source('<table><tr><td>工程技术部</td><td>按计划开验收</td></tr></table>')
        units,complete=o.sentences(snap,structure)
        self.assertTrue(complete)
        cells=[x for x in units if x['label']]
        self.assertEqual([x['text'] for x in cells],['工程技术部','按计划开验收'])
        self.assertNotIn('工程技术部按计划开验收',[x['text'] for x in units])

    def test_confirmed_omission_survives_final_quality_gate(self):
        payload=dict(documentTitle='关于工作事项的请示',
                     bodyText='在工程师的现场指导，班组完成了设备调试。',attachmentTitles=[])
        snap,structure=source(payload['bodyText'])
        verified=o.judge(snap,structure,lambda p,s:answer(p),20000)
        broad=dict(verified['details'][0])
        broad.update(issueTitle='文字存在错漏',description='文字疑似缺字。',
                     suggestion='在指导后补下。')
        parsed={'details':[]}
        with patch.object(core.typo_review,'judge',return_value=dict(complete=True,details=[broad],
                        checkedWindows=1,windowCount=1,failures=[])), \
             patch.object(core.omission_review,'judge',return_value=verified):
            core.run_typo_review(payload,parsed,'OFFLINE')
        self.assertEqual(len(parsed['details']),1)
        self.assertEqual(parsed['details'][0]['issueTitle'],'文字存在漏字')
        _,quality=core.detail_quality_state(payload)
        quality['semanticAuditRequired']=True
        core.apply_detail_quality_gate(payload,parsed)
        self.assertEqual(len(parsed['details']),1)
        core.apply_final_source_boundary(payload,parsed)
        self.assertEqual(len(parsed['details']),1)
        self.assertEqual(parsed['details'][0]['riskLevel'],'黄色预警')


if __name__=='__main__':unittest.main()
