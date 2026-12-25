"""F5 uses the same authored units as the other rules, never inferred row strings."""
import copy
import html
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
with patch.dict(os.environ, YIDA_ENV_PROFILE='formal',
                YIDA_RUNTIME_CONFIG_PATH=str(ROOT / 'formal-runtime-config.json'),
                YIDA_WRITE_ENABLED='false'):
    import review_core as c


def table(*rows):
    return '<table>' + ''.join(
        '<tr>' + ''.join('<td><p>' + v + '</p></td>' for v in row) + '</tr>'
        for row in rows) + '</table>'


DATA = table(['材料', '数量'], ['画架', '6'], ['说明', '按需领用'])
CLOSING = '<p>妥否，请批示。</p>'
MONEY = table(['品名', '数量（件）', '单价（元/件）', '金额（元）'],
              ['展板', '3', '60', '190'], ['展架', '2', '80', '160'],
              ['合计', '', '', '350'])


def form(body, kind='请示', **extra):
    return dict(documentType=kind, documentTitle='关于调拨活动物资的请示', _bodyRichText=body,
                bodyText=c.rich_text_to_plain_text(body), **extra)


def evaluate(payload):
    structure = c.parse_document_structure(payload)
    rows = c.detect_f5_details(payload, structure)
    return structure, rows


class TableClosingTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, YIDA_HARD_RULES_ENABLED='true', YIDA_HARD_RULES_SHADOW_MODE='false',
                         YIDA_HARD_RULE_F5_ENABLED='true', YIDA_WRITE_ENABLED='false')
        env.start()
        self.addCleanup(env.stop)
        net = patch.object(c, 'http_request', side_effect=AssertionError('local detector only'))
        net.start()
        self.addCleanup(net.stop)

    def check_missing(self, body, quote, where, **extra):
        p = form(body, **extra)
        structure, rows = evaluate(p)
        self.assertEqual(len(rows), 1)
        self.assertEqual(structure['lastMainBodySentence'], '')
        self.assertNotIn('_f5TailUnreliable', p)
        row = rows[0]
        self.assertEqual(row['rule'], 'F5 文种专属结束语规范')
        self.assertEqual(row['riskLevel'], '蓝色提示')
        self.assertEqual(row['issueTitle'], '请示缺少结束语')
        self.assertEqual(row['originalSnippet'], quote)
        self.assertIn('表格后', row['suggestion'])
        self.assertIn('仅用于定位', row['description'])
        self.assertEqual(row['location'], '正文表格{}第{}行第{}列之后'.format(*where))
        ref = row['sourceRef']
        self.assertEqual((ref['tableId'], ref['row'], ref['column']), where)
        snap = c.review_source_snapshot(p)
        self.assertEqual(ref['snapshotSha256'], snap['sha256'])
        self.assertEqual(ref['kind'], 'body')
        text = snap['records'][1]['text']
        self.assertEqual(text[ref['start']:ref['end']], quote)
        self.assertFalse(text[ref['end']:].strip())
        self.assertTrue(any(x['sourcePath'] == ref['sourcePath'] for x in snap['cells']))
        return row

    def check_pending(self, body):
        p = form(body)
        structure, details = evaluate(p)
        self.assertFalse(structure['f5TailEvidence']['reliable'])
        self.assertEqual(details, [])
        self.assertTrue(p.get('_f5TailUnreliable'))

    def test_table_only(self):
        self.check_missing(DATA, '按需领用', ('T1', 3, 2))

    def test_empty_around_table(self):
        self.check_missing('<p><br/></p>' + DATA + '<p>　</p><p>&nbsp;</p><p></p>',
                           '按需领用', ('T1', 3, 2))

    def test_multiple_and_trailing_empty_cells(self):
        self.check_missing(DATA + table(['保管点', '南库', ''], ['', '', '']),
                           '南库', ('T2', 1, 2))

    def test_html_without_paragraph_wrapper(self):
        self.check_missing('<table><tr><td>采购类别</td><td>纸张</td></tr></table>', '纸张', ('T1', 1, 2))

    def test_last_of_identical_values(self):
        self.check_missing(table(['站点', '分区'], ['东区', '北区'], ['西区', '北区']),
                           '北区', ('T1', 3, 2))

    def test_literal_last_line_in_multiline_cell(self):
        self.check_missing(table(['品名', '仓库'], ['油漆', '西区<br>九号库']), '九号库', ('T1', 2, 2))

    def test_long_cell_suffix(self):
        s = '一项很长的表内说明' * 25 + '清单结束'
        self.check_missing(table(['项目', '详情'], ['新建仓库', s]), s[-120:], ('T1', 2, 2))

    def test_dense_editor_grid_respects_merge(self):
        node = ['root', {}, ['p', {}], ['table', {'colsWidth': [80, 80, 80]},
                ['tr', {}, ['tc', {'colSpan': 2}, ['p', {}, '调拨对象']],
                 ['tc', {'hidden': True}, ''], ['tc', {}, ['p', {}, '办公室']]]], ['p', {}]]
        for v in (node, json.dumps(node, ensure_ascii=False), html.escape(json.dumps(node))):
            with self.subTest(serialized=isinstance(v, str)):
                self.check_missing(v, '办公室', ('T1', 1, 3))

    def test_nested_uses_source_order_not_table_number(self):
        inner = table(['部门', '测试中心'])
        self.check_missing('<table><tr><td>' + inner + '</td><td>采购组</td></tr></table>',
                           '采购组', ('T1', 1, 2))
        self.check_missing('<table><tr><td>' + inner + '</td></tr></table>',
                           '测试中心', ('T2', 1, 2))

    def test_table_end_label_is_not_a_closing(self):
        self.check_missing(table(['品名', '数量'], ['横幅', '9'], ['确认人：', '填报人：甲方']),
                           '填报人：甲方', ('T1', 3, 2))

    def test_approved_closing_after_table(self):
        for ending in [CLOSING, '<p>妥否，</p><p>请批示。</p>', '<p>妥否，<span>请批示。</span></p>']:
            p = form(DATA + ending)
            structure, rows = evaluate(p)
            self.assertEqual(rows, [])
            self.assertNotIn('_f5TailUnreliable', p)
            self.assertTrue(structure['f5TailEvidence']['reliable'])

    def test_valid_end_before_attachment_and_signature(self):
        p = form(DATA + CLOSING + '<p>附件：1.明细</p><p>新网科技</p><p>2026年12月18日</p>')
        structure, rows = evaluate(p)
        self.assertEqual(rows, [])
        self.assertEqual(structure['lastMainBodySentence'], '妥否，请批示。')

    def test_nonstandard_after_table(self):
        for quote in ('以上，妥否，请批示。', '特此请示。', '请领导批示。', '请予批准。'):
            with self.subTest(quote=quote):
                p = form(DATA + '<p>' + quote + '</p><p></p>')
                _, rows = evaluate(p)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['issueTitle'], '请示结束语不符合规范')
                self.assertEqual(rows[0]['originalSnippet'], quote)
                self.assertNotIn('_f5TailUnreliable', p)

    def test_only_last_sentence_controls(self):
        p = form(DATA + '<p>以上事项已核准。妥否，请批示。</p>')
        structure, rows = evaluate(p)
        self.assertEqual(rows, [])
        self.assertTrue(structure['f5TailEvidence']['reliable'])

    def test_other_document_types(self):
        for kind in ('报告', '通报', '通知', ''):
            p = form(DATA, kind)
            self.assertEqual(evaluate(p)[1], [])
            self.assertNotIn('_f5TailUnreliable', p)

    def test_never_use_summary_or_upload_as_body(self):
        self.check_missing(DATA, '按需领用', ('T1', 3, 2),
                           summary='妥否，请批示。', attachmentTitles=['妥否，请批示。'],
                           history=[{'originalSnippet':'妥否，请批示。'}])

    def test_mixed_prose_with_final_table_is_not_table_only(self):
        for initial in ['<p>请批准采购。</p>', CLOSING]:
            self.check_pending(initial + DATA)

    def test_ambiguous_closing_inside_cell(self):
        for cells in [['请示语', '妥否，请批示。'], ['妥否，', '请批示。'], ['说明', '以上请领导批示。']]:
            self.check_pending(table(['材料', '数量'], cells))

    def test_column_label_is_not_a_closing(self):
        self.check_missing(table(['批示编号','归档地点'], ['16','东库']), '东库', ('T1', 2, 2))

    def test_invented_quote_or_cell_is_not_authorized(self):
        for mutate in ('quote','sourceRef'):
            p = form(DATA)
            structure = c.parse_document_structure(p)
            evidence = structure['f5TailEvidence']
            if mutate == 'quote':
                evidence['quote'] = '用户未填写的文字'
            else:
                evidence['sourceRef']['row'] += 1
            self.assertFalse(c.detect_f5_details(p,structure))
            self.assertTrue(p.get('_f5TailUnreliable'))

    def test_unreadable_content(self):
        for bad in [DATA + '<p><img src="data:image/png;base64,X"/></p>',
                    DATA + '<p><object data="unknown"></object></p>',
                    table(['图片', '<img src="a.png"/>']),
                    ['root', {}, ['table', {}, ['tr', {}, ['tc', {}, '报销']]],
                     ['image', {'src':'ignored'}]],
                    ['root', {}, ['table', {}, ['tr', {}, ['tc', {}, '报销']]],
                     {'insert':{'image':'unknown'}}]]:
            self.check_pending(bad)

    def test_invalid_grid_or_broken_transport(self):
        for body in ['<table><tr><td rowspan="20">表格未完</td></tr></table>',
                     '<table><tr><td>表未结束', '<table><tr></tr></table>',
                     table(['','']), '<table><tr><td colspan="4096">标题</td></tr></table>',
                     ['root', {}, ['table', {'colsWidth':[40,40]},
                      ['tr', {}, ['tc', {}, '编号'], ['tc', {'hidden':True}, '异常']]]]]:
            self.check_pending(body)

    def test_unverified_positions(self):
        p = form(DATA)
        c.source_document_blocks(p)['tableLocationsVerified'] = False
        self.assertFalse(evaluate(p)[1])
        self.assertTrue(p.get('_f5TailUnreliable'))

    def test_changed_body_between_placement_and_decision(self):
        p = form(DATA)
        structure = c.parse_document_structure(p)
        p.update(form(DATA + CLOSING))
        self.assertEqual(c.detect_f5_details(p, structure), [])
        self.assertTrue(p.get('_f5TailUnreliable'))

    def test_repeated_application_and_generated_claim(self):
        p = form(DATA)
        parsed = dict(details=[{'rule': 'F5 文种专属结束语规范', 'issueTitle':'请示结束语不符合规范',
                                'riskLevel':'红色风险', 'location':'标题', 'originalSnippet':'模拟模型臆测'}])
        c.apply_hard_rule_review(p, parsed)
        c.apply_final_source_boundary(p, parsed)
        frozen = copy.deepcopy(parsed['details'])
        c.apply_hard_rule_review(p, parsed)
        c.apply_final_source_boundary(p, parsed)
        c.apply_issue_group_presentation(parsed)
        self.assertEqual(parsed['details'], frozen)
        self.assertEqual((parsed['redCount'], parsed['yellowCount'], parsed['blueCount']), (0,0,1))
        self.assertEqual(parsed['details'][0]['originalSnippet'], '按需领用')
        self.assertNotIn('待核实',parsed['riskSummary'])

    def test_two_independent_risks_and_one_carried_total(self):
        p = form(MONEY)
        parsed = dict(details=[],parseSuccess=True)
        c.apply_deterministic_reviews(p,parsed)
        c.apply_final_source_boundary(p,parsed)
        c.apply_issue_group_presentation(parsed)
        self.assertEqual(sorted(d['rule'].split()[0] for d in parsed['details']), ['F5','K3'])
        self.assertEqual((parsed['redCount'], parsed['yellowCount'], parsed['blueCount']), (0,1,1))
        self.assertEqual(parsed['reviewConclusion'], '待确认')
        self.assertNotIn('待核实',parsed['riskSummary'])
        self.assertEqual(len(p['_sourceDiagnostics']['sourceBoundary'].get('dropped',[])),0)
        self.assertEqual({r['sourceRef']['row'] for r in parsed['details']},{2,4})

    def test_unverified_unit_does_not_erase_missing_closing(self):
        p = form(MONEY.replace('数量（件）','数量'))
        parsed = dict(details=[],parseSuccess=True)
        c.apply_deterministic_reviews(p,parsed)
        self.assertEqual([d['rule'].split()[0] for d in parsed['details']], ['F5'])
        report = c.table_amount_review(p,c.review_source_snapshot(p))
        self.assertIn('quantity_unit_ambiguous', {r['reasonCode'] for r in report['pending']})
        self.assertNotIn('F5结束语定位待核实',parsed['riskSummary'])

    def test_unverified_ending_keeps_arithmetic(self):
        p = form(MONEY + '<p><img src="a.png"></p>')
        parsed = dict(details=[],parseSuccess=True)
        c.apply_hard_rule_review(p,parsed)
        c.apply_final_source_boundary(p,parsed)
        self.assertEqual([d['rule'].split()[0] for d in parsed['details']], ['K3'])
        self.assertEqual((parsed['yellowCount'], parsed['blueCount']),(1,0))
        self.assertIn('F5结束语定位待核实',parsed['riskSummary'])

    def test_only_incomplete_is_not_a_pass(self):
        p = form(table(['物品','妥否，请批示。']))
        parsed = dict(details=[])
        c.apply_hard_rule_review(p,parsed)
        self.assertFalse(parsed['details'])
        self.assertEqual(parsed['reviewConclusion'], '待确认')
        self.assertIn('未计入风险条数',parsed['riskSummary'])

    def test_disabled_or_shadow_produces_no_change(self):
        for flag in [{'YIDA_HARD_RULE_F5_ENABLED':'false'}, {'YIDA_HARD_RULES_SHADOW_MODE':'true'}]:
            p, parsed = form(DATA), dict(details=[])
            with patch.dict(os.environ,flag):
                c.apply_hard_rule_review(p,parsed)
                self.assertFalse(parsed['details'])
                self.assertFalse(parsed.get('f5ReviewIncomplete'))


if __name__ == '__main__':
    unittest.main()
