import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal',
                  YIDA_RUNTIME_CONFIG_PATH=str(BASE / 'formal-runtime-config.json'),
                  YIDA_WRITE_ENABLED='false')
import review_core as c


def review(body):
    p = {'documentType': '请示', 'documentTitle': '合成事项请示',
         '_bodyRichText': body, 'bodyText': c.rich_text_to_plain_text(body)}
    structure = c.parse_document_structure(p)
    return p, structure, c.detect_f5_details(p, structure)


class F5TailLocationTests(unittest.TestCase):
    def test_standard_closing_and_attachment_signature(self):
        for ending in ('妥否，请批示。', '妥否，\n请批示。'):
            with self.subTest(ending=ending):
                p, structure, details = review('<p>各部门：</p><p>请批准项目。</p>'
                    + ''.join('<p>' + line + '</p>' for line in ending.splitlines())
                    + '<p>附件：1.项目表</p><p>新网科技</p><p>2026年11月19日</p>')
                self.assertTrue(structure['f5TailEvidence']['reliable'])
                self.assertEqual(details, [])

    def test_short_attachment_heading_preserves_actual_closing(self):
        for heading in ('附：项目表', '附:项目表', '附1：项目表', '附1、项目表'):
            with self.subTest(heading=heading):
                p, structure, details = review('<p>请批准项目。</p><p>妥否，请批示。</p>'
                    f'<p>{heading}</p><p>新网科技</p><p>2026年11月25日</p>')
                self.assertEqual(structure['lastMainBodySentence'], '妥否，请批示。')
                self.assertTrue(structure['f5TailEvidence']['reliable'])
                self.assertEqual(details, [])

    def test_short_attachment_heading_does_not_replace_nonstandard_closing(self):
        p, structure, details = review('<p>请批准项目。</p><p>请领导批示。</p>'
            '<p>附：项目表</p>')
        self.assertEqual(structure['lastMainBodySentence'], '请领导批示。')
        self.assertEqual(len(details), 1)
        self.assertEqual(details[0]['originalSnippet'], '请领导批示。')
        self.assertEqual(details[0]['location'], '正文第2行末尾')

    def test_qs2339_saved_text_decision_separate_from_quote(self):
        p, structure, details = review('<p>请批准项目。</p><p>以上，妥否，请批示。</p>'
            '<p>附：Yosmart及深圳柚石申明</p>')
        self.assertEqual(structure['lastMainBodySentence'], '以上，妥否，请批示。')
        # The existing exact-closing rule remains unchanged. Only the quoted
        # paragraph moves from the attachment note to the actual closing.
        self.assertEqual(len(details), 1)
        self.assertEqual(details[0]['originalSnippet'], '以上，妥否，请批示。')
        self.assertEqual(details[0]['location'], '正文第2行末尾')

    def test_account_paragraphs_do_not_hide_actual_closing(self):
        p, structure, details = review('<p>请批准项目。</p><p>收款账号名称：甲公司</p>'
            '<p>开户行账号：123456789</p><p>以上妥否，请领导批示。</p>')
        self.assertEqual(len(details), 1)
        self.assertEqual(details[0]['originalSnippet'], '以上妥否，请领导批示。')
        self.assertEqual(details[0]['location'], '正文第4行末尾')

    def test_long_unpunctuated_tail_keeps_suffix(self):
        tail = '项目编号：' + 'A' * 170 + '结尾'
        p, structure, details = review('<p>请批准项目。</p><p>' + tail + '</p>')
        self.assertEqual(len(details), 1)
        self.assertEqual(details[0]['originalSnippet'], tail[-120:])
        self.assertEqual(c.normalize_original_snippet(details[0]['originalSnippet'],
                         details[0]['rule']), tail[-120:])

    def test_last_business_paragraph_after_attachment(self):
        p, structure, details = review('<p>请批准项目。</p><p>请领导批示。</p>'
            '<p>附件：1.明细</p><p>新网科技</p><p>2026年11月19日</p>')
        self.assertEqual(details[0]['originalSnippet'], '请领导批示。')

    def test_unreliable_tail_is_pending_without_fabricated_quote(self):
        p, structure, details = review('<p>请批准项目。</p><table><tr><td>编号</td>'
            '<td>A123</td></tr></table>')
        self.assertFalse(structure['f5TailEvidence']['reliable'])
        self.assertEqual(details, [])
        self.assertIn('正文以表格结尾', p['_f5TailUnreliable'])
        parsed = {'details': [{'issueTitle': '模型猜测的结束语', 'riskLevel': '蓝色提示',
                              'rule': 'F5 文种专属结束语规范', 'location': '正文开头',
                              'originalSnippet': '请批准项目。'}]}
        with patch.dict(os.environ, {'YIDA_HARD_RULES_ENABLED': 'true',
                                     'YIDA_HARD_RULES_SHADOW_MODE': 'false'}):
            c.apply_hard_rule_review(p, parsed)
        self.assertEqual(parsed['details'], [])
        self.assertEqual(parsed['reviewConclusion'], '待确认')
        self.assertIn('F5结束语定位待核实', parsed['riskSummary'])


if __name__ == '__main__':
    unittest.main()
