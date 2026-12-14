import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal', YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'), YIDA_WRITE_ENABLED='false')
import review_core as c
import punctuation_review as p
import issue_grouping as g

FORMULA = '“（账期+在途时间）/30天*信用系数*预测月均加工材料规模”'

def payload(raw):
    return dict(mode='trial', documentTitle='额度测算报告', documentType='报告',
                bodyText=c.rich_text_to_plain_text(raw), _bodyRichText=raw, attachmentTitles=[])

def findings(raw):
    data = payload(raw)
    return c.build_punctuation_details(data)

def item(**extra):
    d = dict(issueTitle='成对符号不匹配', riskLevel='黄色预警', rule='K4 标点与文字表述规范',
             description='该语段中的成对符号缺失、方向或配对类型不一致。',
             suggestion='补齐对应的左侧符号或删除多余符号。', handleType='人工确认',
             location='正文第1行第3字', originalSnippet='说明）')
    d.update(extra)
    return d

class FormulaMappingTests(unittest.TestCase):
    def test_table_text_repeats_inside_preceding_formula(self):
        raw='<p>额度不超过'+FORMULA+'。测算如下：</p><table><tr><td>账期+在途时间</td><td>'+FORMULA+'</td></tr></table>'
        self.assertEqual(findings(raw), [])

    def test_jsonml_formula_and_repeated_table_header(self):
        raw=json.dumps(['div',{},['p',{},'不超过'+FORMULA],['table',{},['tr',{},['td',{},['p',{},'账期+在途时间']],['td',{},['p',{},FORMULA]]]]],ensure_ascii=False)
        self.assertEqual(findings(raw), [])

    def test_real_mismatch_in_cell_localizes_after_paragraph(self):
        raw='<p>指标（示例）用于测算。</p><table><tr><td>指标（</td><td>另一个）</td></tr></table>'
        data=payload(raw); ds=c.build_punctuation_details(data)
        self.assertEqual(ds,[])

    def test_whitespace_normalization_keeps_original_offsets(self):
        raw='<p>原文  指标（完整）。</p><table><tr><td>原文&nbsp; 指标（</td><td>下一项）</td></tr></table>'
        data=payload(raw); ds=c.build_punctuation_details(data)
        self.assertEqual(ds,[])

    def test_paragraphs_between_two_tables_stay_whole(self):
        raw='<table><tr><td>指标</td></tr></table><p>“前段</p><p>指标（说明）结束”</p><table><tr><td>说明</td></tr></table>'
        self.assertEqual(findings(raw),[])

    def test_unmapped_content_does_not_invent_pair_errors(self):
        data=payload('<p>'+FORMULA+'</p><table><tr><td>账期+在途时间</td></tr></table>')
        structure=c.source_document_blocks(data)
        structure['blocks'][0]['text']='无法定位'
        ds=p.findings(c.review_source_snapshot(data),structure)
        self.assertEqual(ds,[])

    def test_empty_cells_and_line_breaks_preserve_actual_pair_error(self):
        raw='<p>'+FORMULA+'</p><table><tr><td> </td><td><p>说明</p><p>错误（</p></td><td>\n</td></tr></table>'
        ds=findings(raw)
        self.assertEqual(ds,[])

    def test_time_and_repeat_still_detected_around_formula(self):
        raw='<p>'+FORMULA+'。下午14；35起飞，，</p><table><tr><td>账期+在途时间</td></tr></table>'
        ds=findings(raw)
        self.assertEqual({d['issueTitle'] for d in ds},{'时间分隔符误用','标点符号重复'})

    def test_two_cells_do_not_balance_each_other(self):
        ds=findings('<table><tr><td>甲（</td><td>乙）</td></tr></table>')
        self.assertEqual(ds,[])

class HistoryPresentationCountTests(unittest.TestCase):
    def setUp(self):
        self.rf=c.REVIEW_RECORD_FIELDS
        self.sf=next(v for v in c.FORM_FIELD_MAPS.values() if v.get('historyDetailTable'))
        self.details=[item(),item(location='正文第2行第3字',originalSnippet='附件）')]

    def test_history_reconciliation_keeps_grouped_count_and_both_locations(self):
        parsed={'parseSuccess':True,'details':copy.deepcopy(self.details)}
        c.refresh_parsed_review_counts(parsed)
        atoms=c.apply_issue_group_presentation(parsed)
        rows=c.build_record_detail_rows(atoms,self.rf)
        with patch.object(c,'get_form_config',return_value=self.sf),patch.object(c,'update_review_record_detail_subtable') as write:
            c.reconcile_pilot_history_status({},'new',rows,[])
        stored=write.call_args.args[2]
        self.assertEqual(parsed['yellowCount'],len(stored))
        self.assertEqual(len(g.expand_rows(stored,self.rf,c.simple_text_value)),2)
        projected=c.build_source_detail_rows_from_review_record_rows(stored,self.sf,preserve_status=True)
        self.assertEqual(len(projected),parsed['yellowCount'])
        self.assertEqual(projected[0][self.sf['detailResolved']],c.HISTORY_STATUS_CURRENT)
        self.assertIn('[2]',projected[0][self.sf['detailOriginalSnippet']])

    def test_partial_fix_keeps_history_atomic_and_status_distinct(self):
        old=c.build_record_detail_rows(self.details,self.rf)
        frozen=copy.deepcopy(old)
        current=c.build_record_detail_rows(self.details[:1],self.rf)
        with patch.object(c,'get_form_config',return_value=self.sf),patch.object(c,'update_review_record_detail_subtable') as write:
            c.reconcile_pilot_history_status({},'new',current,[({}, {self.rf['detailTable']:old},'old')])
        stored=write.call_args.args[2]
        statuses=[r[self.rf['detailResolved']] for r in stored]
        self.assertEqual(statuses.count(c.HISTORY_STATUS_CURRENT),1)
        self.assertEqual(statuses.count(c.HISTORY_STATUS_STILL),1)
        self.assertEqual(statuses.count(c.HISTORY_STATUS_NOT_DETECTED),1)
        self.assertEqual(old,frozen)

    def test_preserve_status_projection_does_not_expand_or_truncate(self):
        ds=[item(originalSnippet='甲'*50+'）'),item(location='正文第2行',originalSnippet='乙'*50+'）')]
        rows=c.build_record_detail_rows(g.group_details(ds),self.rf)
        rows[0][self.rf['detailResolved']]=c.HISTORY_STATUS_CURRENT
        projected=c.build_source_detail_rows_from_review_record_rows(rows,self.sf,preserve_status=True)
        self.assertEqual(len(projected),1)
        self.assertEqual(projected[0][self.sf['detailOriginalSnippet']],rows[0][self.rf['detailOriginalSnippet']])

if __name__=='__main__':unittest.main()
