import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import omission_review as omission
import review_core as core


def source(body):
    payload=dict(documentTitle='关于设备事项的请示', bodyText=body, attachmentTitles=[])
    return payload, core.review_source_snapshot(payload), core.source_document_blocks(payload)


def proposal(prompt, token='，'):
    items=json.loads(prompt.splitlines()[-1])['sentences']
    target=next(x for x in items if '评审现申请' in x['text'])
    quote=target['text']
    return json.dumps(dict(checkedSentenceIds=[x['id'] for x in items],
        candidates=[dict(sentenceId=target['id'],exactQuote=quote,occurrence=1,
            insertionIndex=quote.index('评审')+2,insertText=token,
            reason='两个独立分句粘连，需断句才能明确申请动作。')]),ensure_ascii=False)


class OmissionPunctuationV210(unittest.TestCase):
    def test_necessary_punctuation_is_checked_and_routed_to_k4(self):
        p,snap,structure=source('设备升级方案完成评审现申请采购工装。')
        def call(prompt,suffix):
            if 'checkedSentenceIds' in prompt:return proposal(prompt)
            return json.dumps(dict(decision='confirmed',reason='评审结束后另起申请动作，需有断句标点。'),ensure_ascii=False)
        result=omission.judge(snap,structure,call,20000)
        self.assertTrue(result['complete'])
        self.assertEqual(result['uncheckedSentenceIds'],[])
        self.assertEqual(len(result['details']),1)
        item=result['details'][0]
        self.assertEqual(item['rule'],'K4 标点与文字表述规范')
        self.assertEqual(item['riskLevel'],'黄色预警')
        self.assertIn(item['originalSnippet'],p['bodyText'])
        self.assertEqual(item['_w5Edit']['replacement'],'，')
        parsed={'details':[]}
        with patch.object(core.typo_review,'judge',return_value=dict(
                complete=True,details=[],checkedWindows=1,windowCount=1,failures=[])), \
             patch.object(core.omission_review,'judge',return_value=result):
            core.run_typo_review(p,parsed,'OFFLINE')
        _,state=core.detail_quality_state(p)
        state['semanticAuditRequired']=True
        core.apply_detail_quality_gate(p,parsed)
        core.apply_final_source_boundary(p,parsed)
        self.assertEqual(len(parsed['details']),1)
        self.assertEqual(parsed['details'][0]['rule'],'K4 标点与文字表述规范')
        self.assertFalse(parsed['typoReviewIncomplete'])

    def test_optional_punctuation_is_rejected_without_incomplete(self):
        _,snap,structure=source('设备升级方案完成评审现申请采购工装。')
        def call(prompt,suffix):
            if 'checkedSentenceIds' in prompt:return proposal(prompt)
            if 'locationReview' in prompt:
                return json.dumps(dict(decision='no_issue',reason='原句已可自然理解，补标点属于可选润色。'),ensure_ascii=False)
            return json.dumps(dict(decision='rejected',reason='原句足以理解，标点只是可选润色。'),ensure_ascii=False)
        result=omission.judge(snap,structure,call,20000)
        self.assertTrue(result['complete'])
        self.assertEqual(result['details'],[])

    def test_wrong_counted_position_is_corrected_with_exact_source_split(self):
        _,snap,structure=source('设备升级方案完成评审现申请采购工装。')
        calls=[]
        def call(prompt,suffix):
            calls.append(suffix)
            if 'checkedSentenceIds' in prompt:
                data=json.loads(proposal(prompt))
                data['candidates'][0]['insertionIndex']-=2
                return json.dumps(data,ensure_ascii=False)
            if 'locationReview' in prompt:
                quote=json.loads(prompt.splitlines()[-1])['exactQuote']
                at=quote.index('评审')+2
                return json.dumps(dict(decision='corrected',leftText=quote[:at],
                    rightText=quote[at:],insertText='，',
                    reason='前一位置仍粘连，应在评审后断句。'),ensure_ascii=False)
            data=json.loads(prompt.splitlines()[-1])
            if data['insertionIndex']==data['exactQuote'].index('评审')+2:
                return json.dumps(dict(decision='confirmed',reason='两项动作须在评审后断句。'),ensure_ascii=False)
            return json.dumps(dict(decision='rejected',reason='此位置仍使评审现申请粘连。'),ensure_ascii=False)
        result=omission.judge(snap,structure,call,20000)
        self.assertTrue(result['complete'])
        self.assertEqual(len(calls),4)
        self.assertEqual(len(result['details']),1)
        self.assertEqual(result['details'][0]['rule'],'K4 标点与文字表述规范')
        self.assertEqual(result['attempts'][-2]['status'],'corrected')
        self.assertEqual(result['attempts'][-1]['status'],'confirmed')

    def test_unverifiable_corrected_position_stays_incomplete(self):
        _,snap,structure=source('设备升级方案完成评审现申请采购工装。')
        def call(prompt,suffix):
            if 'checkedSentenceIds' in prompt:return proposal(prompt)
            if 'locationReview' in prompt:
                return json.dumps(dict(decision='corrected',leftText='不存在',rightText='原文',
                                       insertText='，',reason='位置不清。'),ensure_ascii=False)
            return json.dumps(dict(decision='rejected',reason='原插入位置不准确。'),ensure_ascii=False)
        result=omission.judge(snap,structure,call,20000)
        self.assertFalse(result['complete'])
        self.assertEqual(result['details'],[])
        self.assertIn('confirmation_format_failed',result['failures'])

    def test_mixed_character_and_punctuation_is_not_one_minimal_edit(self):
        _,snap,structure=source('设备升级方案完成评审现申请采购工装。')
        result=omission.judge(snap,structure,lambda p,s:proposal(p,'，下'),20000)
        self.assertFalse(result['complete'])
        self.assertTrue(result['uncheckedSentenceIds'])
        self.assertIn('model_response_invalid',result['incompleteReasons'])

    def test_successful_retry_recovers_coverage_after_invalid_reply(self):
        _,snap,structure=source('设备升级方案完成评审现申请采购工装。')
        calls=[]
        def call(prompt,suffix):
            calls.append(suffix)
            if 'checkedSentenceIds' in prompt:
                return proposal(prompt,'，下' if len(calls)==1 else '，')
            if 'locationReview' in prompt:
                return json.dumps(dict(decision='no_issue',reason='原句可自然理解，标点仅属可选润色。'),ensure_ascii=False)
            return json.dumps(dict(decision='rejected',reason='原句仍可自然理解，暂不提示。'),ensure_ascii=False)
        result=omission.judge(snap,structure,call,20000)
        self.assertEqual(len(calls),4)
        self.assertTrue(result['complete'])
        self.assertEqual(result['uncheckedSentenceIds'],[])
        self.assertEqual(result['details'],[])
        self.assertEqual(result['attempts'][0]['status'],'format_failed')
        self.assertEqual(result['attempts'][1]['status'],'complete')


if __name__=='__main__':unittest.main()
