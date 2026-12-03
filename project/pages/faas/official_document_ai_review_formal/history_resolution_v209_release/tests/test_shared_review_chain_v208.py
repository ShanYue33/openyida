import json
import unittest

import attachment_semantics
import temporal_consistency
import text_claims
from test_repeated_text import c


class SharedReviewChainV208(unittest.TestCase):
    def test_wrong_ai_rule_number_routes_only_source_bound_missing_character(self):
        source = '在政策引领企业转型。'
        snapshot = c.review_source_snapshot({'documentTitle':'工作报告', 'bodyText':source, 'attachmentTitles':[]})
        original = dict(issueTitle='正文存在漏字', riskLevel='黄色预警', rule='W2 表述',
                        location='正文', originalSnippet=source, description='引领后漏字。',
                        suggestion='补全漏字。', handleType='人工确认')
        claim = dict(sourceId='body', exactQuote=source, occurrence=1,
                     replacement='在政策引领下企业转型。', issueTitle='正文存在漏字',
                     description='引领后漏字。', suggestion='在引领后补下。')
        detail = text_claims.other_detail(claim, original, snapshot, [], [])
        self.assertIsNotNone(detail)
        self.assertEqual(detail['rule'], 'W5 错别字与文字准确性')
        self.assertEqual(detail['sourceRef']['start'], source.index('企'))
        unrelated = dict(claim, replacement='在政策引领企业发展。', description='词语更通顺。',
                         issueTitle='表述优化')
        other = text_claims.other_detail(unrelated, original, snapshot, [], [])
        self.assertTrue(other is None or other['rule'] != 'W5 错别字与文字准确性')

    def test_wrong_ai_category_keeps_exact_punctuation_edit(self):
        source = '为表彰先进、激励团队、特对以下员工申请奖励。'
        snapshot = c.review_source_snapshot({'documentTitle':'奖励申请', 'bodyText':source, 'attachmentTitles':[]})
        original = dict(issueTitle='标点误用', riskLevel='黄色预警', rule='W2 文字表述',
                        location='正文', originalSnippet=source, description='顿号连接两个分句。',
                        suggestion='改为逗号。', handleType='人工确认')
        claim = dict(sourceId='body', exactQuote=source, occurrence=1,
                     replacement=source.replace('团队、特', '团队，特'),
                     issueTitle='标点误用', description='顿号连接两个分句。', suggestion='将顿号改为逗号。')
        detail = text_claims.other_detail(claim, original, snapshot, [], [])
        self.assertIsNotNone(detail)
        self.assertEqual(detail['_textEditKind'], 'punctuation')
        self.assertEqual(detail['rule'], 'K4 标点与文字表述规范')

    def test_long_quote_keeps_single_verified_edit(self):
        source = '本次项目资料已经逐项核验，具体事项由工程技术部统一组织推进，' * 2 + '请认真办里后归档。'
        snapshot = c.review_source_snapshot({'documentTitle':'项目报告', 'bodyText':source, 'attachmentTitles':[]})
        original = dict(issueTitle='文字误写', riskLevel='黄色预警', rule='W5 错别字与文字准确性',
                        location='正文', originalSnippet=source[-30:], description='办里误写。',
                        suggestion='将办里改为办理。', handleType='人工确认')
        claim = dict(sourceId='body', exactQuote=source, occurrence=1,
                     replacement=source.replace('办里', '办理'), issueTitle='文字误写',
                     description='办里误写。', suggestion='将办里改为办理。')
        detail = text_claims.other_detail(claim, original, snapshot, [], [])
        self.assertIsNotNone(detail)
        self.assertEqual(detail['sourceRef']['start'], source.index('办里') + 1)

    def test_generic_year_reply_gets_one_specialist_retry(self):
        title = '关于参加2028年技术展的请示'
        body = '申请参加2029年技术展。'
        reply = dict(decision='confirmed', reason='同一展会年份冲突', titleQuote=title,
                     bodyQuote=body, titleYear='2028年', bodyYear='2029年')
        calls = []
        def call(prompt):
            calls.append(prompt)
            return '请人工核对' if len(calls) == 1 else json.dumps(reply, ensure_ascii=False)
        result = temporal_consistency.judge(title, body, call, 20000)
        self.assertEqual((result['decision'], result['calls']), ('confirmed', 2))

    def test_aggregate_attachment_title_is_not_file_content_proof(self):
        request = attachment_semantics.prompt(['主板测试明细'], ['测试结果汇总.xlsx'])
        self.assertIn('汇总文件中的明细引用', request)
        self.assertIn('不能断言各明细存在，也不能断言它们缺失', request)


if __name__ == '__main__':
    unittest.main()
