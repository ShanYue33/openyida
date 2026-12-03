import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import typo_review
import review_core as core


class PunctuationRoutingTests(unittest.TestCase):
    def setUp(self):
        omission=patch.object(core.omission_review,'judge',return_value=dict(
            complete=True,details=[],failures=[],checkedSentenceIds=[],sentenceCount=0))
        omission.start();self.addCleanup(omission.stop)
    def test_attachment_bracket_edit_is_not_a_w5_finding(self):
        title = '河边智能制造产业园G05生产厂档案室升级改造项目验收报告（202611-23).pdf'
        window = {'id': '9', 'sourceId': 'attachment:5', 'start': 0, 'text': title}
        snapshot = {'records': [{'sourceId': 'attachment:5', 'text': title}]}
        response = {'checkedWindowIds': ['9'], 'details': [{
            'windowId': '9', 'originalSnippet': title, 'occurrence': 1,
            'typo': '（202611-23)', 'replacement': '（202611-23）',
            'riskLevel': '黄色预警', 'description': '括号写法不一致。',
        }]}
        delegated = []
        self.assertEqual(typo_review.parse(json.dumps(response, ensure_ascii=False), [window], snapshot, delegated), [])
        self.assertEqual(delegated[0]['owner'], 'punctuation')

    def test_text_edit_still_belongs_to_w5(self):
        self.assertFalse(typo_review.punctuation_only_edit('比列', '比例'))
        self.assertFalse(typo_review.punctuation_only_edit('Wi-F6', 'Wi-Fi6'))
        self.assertTrue(typo_review.punctuation_only_edit('13；00', '13：00'))

    def test_symbol_only_w5_reply_does_not_create_risk_or_pending_review(self):
        body = '请核对编号（A)。'
        payload = {'mode':'trial','documentType':'请示','documentTitle':'关于核对编号的请示',
                   'bodyText':body,'attachmentTitles':[]}
        snapshot = core.review_source_snapshot(payload)
        windows = typo_review.windows(snapshot)
        target = next(x for x in windows if x['sourceId'] == 'body')
        response = {'checkedWindowIds':[x['id'] for x in windows], 'details':[{
            'windowId':target['id'],'originalSnippet':body,'occurrence':1,
            'typo':'（A)','replacement':'（A）','riskLevel':'黄色预警',
            'description':'符号成对建议。'}]}
        parsed = {'parseSuccess':True,'details':[]}
        with patch.object(core,'call_dingtalk_ai',return_value=json.dumps(response,ensure_ascii=False)):
            core.run_typo_review(payload,parsed,'offline-symbol-route')
        core.refresh_parsed_review_counts(parsed)
        self.assertEqual(parsed['details'],[])
        self.assertEqual(parsed['redCount'],0)
        self.assertEqual(parsed['yellowCount'],0)
        self.assertFalse(parsed.get('typoReviewIncomplete'))
        self.assertFalse(parsed.get('detailQualityPendingCount'))


if __name__ == '__main__':
    unittest.main()
