import copy
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal', YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'), YIDA_WRITE_ENABLED='false')
import review_core as c
import history_resolution as h


class LocationResolutionTests(unittest.TestCase):
    def setUp(self):
        self.rf = c.REVIEW_RECORD_FIELDS
        self.quote = '数字化转型部-数字技术与平台处\n2026年11月2日'
        self.issue = dict(issueTitle='正文存在手工落款', rule='F2 要素完整性',
            location='正文内容块B10', originalSnippet=self.quote, riskLevel='红色风险',
            description='富文本正文中存在部门、日期或批准、审核、拟制等角色组成的手工落款。',
            suggestion='请删除正文中的手工落款，使用表单或公文模板生成的结构化落款。')
        self.p = dict(sourceFormUuid=c.HISTORY_STATUS_PILOT_FORM_UUID, sourceFormInstId='SOURCE',
            documentTitle='关于开展工作的请示', bodyText='公司领导：\n申请开展工作。\n妥否，请批示。',
            _sourceHistoryJob={})

    def project(self, issue=None):
        row = c.build_record_detail_rows([issue or self.issue], self.rf)[0]
        row[self.rf['detailResolved']] = c.HISTORY_STATUS_NOT_DETECTED
        self.p['_historyResolutionContext'] = dict(complete=h.complete_review(c,self.p,dict(parseSuccess=True,reviewConclusion='通过')),
            snapshotSha256=c.review_source_snapshot(self.p)['sha256'])
        with patch.object(c,'call_dingtalk_ai',side_effect=AssertionError('No model needed for verified signature removal')) as ai:
            result=h.project(c,self.p,[row],[],[],'NEW')[0]
        ai.assert_not_called()
        return result

    def test_current_and_legacy_locations_resolve_without_model(self):
        for location in ('正文落款','正文内容块10','正文内容块B10','正文表格1第1行第2列','正文表格T1第1行第2列'):
            with self.subTest(location=location):
                self.p['_sourceHistoryJob']={}
                row=self.project(dict(self.issue,location=location))
                self.assertEqual(row[self.rf['detailResolved']],h.RESOLVED)
                self.assertEqual(row[self.rf['detailOriginalSnippet']],self.quote)

    def test_unrecognized_locations_and_unproven_origin_are_rejected(self):
        for change in ({'location':'正文内容块X10'},{'location':'正文表格B1第1行第2列'},
                       {'location':'附件内容块B10'},{'location':'正文内容块B10末尾'},
                       {'description':'模型猜测可能存在落款'}, {'suggestion':'随意删除公司名称'}):
            with self.subTest(change=change):
                candidate={'ruleIds':['F2'],'detail':dict(self.issue,**change)}
                self.assertFalse(h.legacy_signature_origin(candidate))

    def test_real_parser_location_enters_deterministic_resolution(self):
        # Use the producer's actual block ID rather than inventing a fixture label.
        old=dict(self.p,bodyText=self.p['bodyText']+'\n'+self.quote)
        structure=c.parse_document_structure(old)
        evidence=c.document_quality.body_f2_evidence(structure,old['documentTitle'],c.looks_like_signature_line,c.looks_like_signature_date)
        self.assertTrue(evidence['complete'])
        item=next(x for x in evidence['signatures'] if self.quote==x['text'])
        self.assertRegex(item['location'],r'^正文内容块B\d+$')
        row=self.project(dict(self.issue,location=item['location']))
        self.assertEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_prefixed_location_unchanged_or_moved_is_not_resolved(self):
        for body in (self.p['bodyText']+'\n'+self.quote,self.quote+'\n'+self.p['bodyText']):
            with self.subTest(body=body):
                self.p['bodyText']=body;self.p['_sourceHistoryJob']={}
                self.assertEqual(self.project()[self.rf['detailResolved']],c.HISTORY_STATUS_NOT_DETECTED)

    def test_frozen_prefixed_resolution_recovers_without_model(self):
        row=self.project();self.p.pop('_historyResolutionContext')
        with patch.object(c,'call_dingtalk_ai',side_effect=AssertionError('Recovery cannot call AI')):
            recovered=h.project(c,self.p,[copy.deepcopy(row)],[],[],'NEW')[0]
        self.assertEqual(recovered,row)


if __name__=='__main__':unittest.main()
