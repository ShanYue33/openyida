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


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        self.rf = c.REVIEW_RECORD_FIELDS
        self.old = '拟接收一名实习生来我单位通讯部实习'
        self.new = '拟接收一名实习生来我单位通讯终端软件研发部实习'
        self.issue = dict(issueTitle='内部部门名称不符合标准清单', riskLevel='红色风险',
                          rule='B1 公司、部门称谓规范', location='正文第2行', originalSnippet=self.old,
                          description='责任部门名称不规范。', suggestion='核实实际责任部门。', handleType='修改后再提交')
        self.p = dict(sourceFormUuid=c.HISTORY_STATUS_PILOT_FORM_UUID, sourceFormInstId='SOURCE',
                      processInstanceId='SOURCE', documentTitle='关于实习的请示', bodyText='公司领导：\n'+self.new+'。\n妥否，请批示。',
                      documentType='请示', requestId='test-history', _sourceHistoryJob={})
        self.row = c.build_record_detail_rows([self.issue], self.rf)[0]
        self.row[self.rf['detailResolved']] = c.HISTORY_STATUS_NOT_DETECTED
        self.parsed = dict(parseSuccess=True, reviewConclusion='通过', details=[])

    def enable(self):
        self.p['_historyResolutionContext'] = dict(snapshotSha256=c.review_source_snapshot(self.p)['sha256'], complete=h.complete_review(c,self.p,self.parsed))

    def verdict(self, **changes):
        result = dict(id=h.identity(c,self.row),decision='corrected',oldIssueValid=True,ruleSatisfied=True,sameOccurrence=True,
                      changeType='replacement',beforeQuote=self.old,afterQuote=self.new,sourceId='body',
                      ruleBasis='测试规则规定使用标准部门全称。',reason='原位置已改为标准部门全称。')
        result.update(changes)
        return json.dumps(result,ensure_ascii=False)

    def run_projection(self, current=None, records=None, response=None, enabled=True, previous_body=None):
        if enabled:self.enable()
        old = c.review_source_snapshot(dict(self.p, bodyText=self.old if previous_body is None else previous_body))
        old_job = {'sourceSnapshot': old, 'currentRows': [self.row]}
        record = {self.rf['flowActionPayload']: {
            'sourceSync': {'data': c.source_sync_pack({'historyJob': old_job}), 'sourceSnapshotSha256': old['sha256']}}}
        origins = {h.identity(c, self.row): 'ORIGINAL'}
        with patch.object(c,'call_dingtalk_ai',return_value=response or self.verdict()) as ai:
            result=h.project(c,self.p,[copy.deepcopy(self.row)],current or [],
                             list(records or [])+[({}, record, 'ORIGINAL')], 'NEW', origins)
        return result[0],ai.call_count

    def test_real_replacement_gets_evidence_and_does_not_mutate_old_row(self):
        old=copy.deepcopy(self.row)
        row,calls=self.run_projection()
        self.assertEqual(row[self.rf['detailResolved']],h.RESOLVED)
        self.assertEqual(calls,1)
        self.assertEqual(self.row,old)
        self.assertEqual(self.p['_sourceHistoryJob']['resolutionEvidence'][h.identity(c,self.row)]['beforeQuote'],self.old)

    def test_other_location_stays_current_and_is_linked(self):
        issue=dict(self.issue,originalSnippet='为充实通讯部门工作力量',location='正文第1行')
        self.p['bodyText']='为充实通讯部门工作力量。\n'+self.new+'。'
        current=c.build_record_detail_rows([issue],self.rf);saved=copy.deepcopy(current)
        row,_=self.run_projection(current)
        self.assertEqual(row[self.rf['detailResolved']],h.RESOLVED)
        self.assertIn('其他位置',row[self.rf['detailDescription']])
        self.assertEqual(current,saved)

    def test_unchanged_model_omission_never_resolves(self):
        self.p['bodyText']=self.old
        row,calls=self.run_projection()
        self.assertEqual(calls,0)
        self.assertEqual(row[self.rf['detailResolved']],c.HISTORY_STATUS_NOT_DETECTED)

    def test_missing_old_quote_in_historical_snapshot_cannot_confirm_fix(self):
        row, calls = self.run_projection(previous_body='过去的正文是另一处问题。')
        self.assertEqual(calls, 0)
        self.assertEqual(row[self.rf['detailResolved']], c.HISTORY_STATUS_NOT_DETECTED)
        self.assertIn('缺少可唯一定位的历史原文', row[self.rf['detailDescription']])

    def test_changed_wording_can_link_same_current_defect(self):
        changed = '拟接收两名实习生来我单位通讯部实习'
        self.p['bodyText'] = changed
        current = c.build_record_detail_rows([dict(self.issue, originalSnippet=changed)], self.rf)
        response = self.verdict(decision='still_present', localAssessment='old_invalid_new_invalid',
                                ruleSatisfied=False, afterQuote=changed, reason='人数变了，部门仍使用不规范称谓。')
        row, calls = self.run_projection(current=current, response=response)
        self.assertEqual(calls, 1)
        self.assertEqual(row[self.rf['detailResolved']], c.HISTORY_STATUS_STILL)
        self.p['_sourceHistoryJob'] = {}
        row, _ = self.run_projection(response=response)
        self.assertEqual(row[self.rf['detailResolved']], c.HISTORY_STATUS_NOT_DETECTED)

    def test_moved_old_quote_never_resolves(self):
        self.p['bodyText']=self.new+'\n另一个段落：'+self.old
        row,calls=self.run_projection()
        self.assertEqual(calls,0)
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_fabricated_quote_rejected(self):
        row,_=self.run_projection(response=self.verdict(afterQuote='拟接收一名实习生来我单位不存在的部门实习'))
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_wrong_candidate_and_partial_old_quote_rejected(self):
        for change in ({'id':'other'},{'beforeQuote':'通讯部'},{'sourceId':'title'}):
            with self.subTest(change=change):
                self.p['_sourceHistoryJob']={}
                row,_=self.run_projection(response=self.verdict(**change))
                self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_current_finding_at_same_changed_occurrence_blocks_resolution(self):
        current=c.build_record_detail_rows([dict(self.issue,originalSnippet=self.new)],self.rf)
        row,_=self.run_projection(current)
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_incomplete_review_never_calls_model(self):
        for change in ({'parseSuccess':False},{'typoReviewIncomplete':True},{'amountReviewPendingCount':1}):
            with self.subTest(change=change):
                self.parsed=dict(parseSuccess=True,reviewConclusion='通过',**change) if 'parseSuccess' not in change else dict(change,reviewConclusion='通过')
                row,calls=self.run_projection()
                self.assertEqual(calls,0)
                self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_recovery_without_receipt_has_no_model_calls(self):
        row,calls=self.run_projection(enabled=False)
        self.assertEqual(calls,0)
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_frozen_receipt_recovery_has_no_model_calls(self):
        row,_=self.run_projection()
        self.p.pop('_historyResolutionContext',None)
        recovered,calls=self.run_projection(enabled=False)
        self.assertEqual(calls,0)
        self.assertEqual(recovered,row)

    def test_uncertain_attempt_is_retained_not_retried(self):
        row,_=self.run_projection(response=json.dumps(dict(id=h.identity(c,self.row),decision='uncertain',reason='规则证据不足')))
        second,calls=self.run_projection()
        self.assertEqual(calls,0)
        self.assertEqual(second,row)

    def test_wrong_or_changed_snapshot_cannot_reuse_receipt(self):
        self.run_projection()
        self.p['bodyText']=self.old+'。'
        self.p.pop('_historyResolutionContext',None)
        row,calls=self.run_projection(enabled=False)
        self.assertEqual(calls,0)
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)
        self.assertIn('此前已确认解决',row[self.rf['detailDescription']])

    def test_false_positive_is_not_a_user_correction(self):
        row,_=self.run_projection(response=self.verdict(oldIssueValid=False))
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_ambiguous_replacement_location_fails_closed(self):
        self.p['bodyText']=self.new+'。\n'+self.new+'。'
        row,_=self.run_projection()
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_signature_removed_has_deterministic_guard(self):
        self.old='成都长虹网络科技有限责任公司'
        self.issue.update(issueTitle='正文存在手工落款',rule='F2 要素完整性',location='正文落款',originalSnippet=self.old)
        self.row=c.build_record_detail_rows([self.issue],self.rf)[0]
        self.row[self.rf['detailResolved']]=c.HISTORY_STATUS_NOT_DETECTED
        row,_=self.run_projection(response=self.verdict(changeType='removal',afterQuote='妥否，请批示。',reason='原手工落款已经删除。'))
        self.assertEqual(row[self.rf['detailResolved']],h.RESOLVED)
        self.p['_sourceHistoryJob']={}
        self.p['bodyText']+='\n批准：张三'
        row,_=self.run_projection(response=self.verdict(changeType='removal',afterQuote='批准：张三'))
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_latest_receipt_persists_across_next_round_with_same_source(self):
        self.run_projection()
        job=copy.deepcopy(self.p['_sourceHistoryJob'])
        digest=c.review_source_snapshot(self.p)['sha256']
        record={self.rf['flowActionPayload']:json.dumps({'sourceSync':{'data':c.source_sync_pack({'historyJob':job}),'sourceSnapshotSha256':digest}})}
        self.p['_sourceHistoryJob']={}
        self.p.pop('_historyResolutionContext',None)
        row,calls=self.run_projection(records=[({},record,'PREVIOUS')],enabled=False)
        self.assertEqual(calls,0)
        self.assertEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_rediscovered_current_issue_clears_resolved_projection(self):
        self.run_projection()
        self.row[self.rf['detailResolved']]=c.HISTORY_STATUS_STILL
        row,calls=self.run_projection()
        self.assertEqual(calls,0)
        self.assertEqual(row[self.rf['detailResolved']],c.HISTORY_STATUS_STILL)

    def test_knowledge_citation_footer_is_accepted_but_second_verdict_is_not(self):
        row,_=self.run_projection(response=self.verdict()+'\n\n**引用文档**：\n1. [规则](https://example.invalid/rule)')
        self.assertEqual(row[self.rf['detailResolved']],h.RESOLVED)
        self.p['_sourceHistoryJob']={}
        row,_=self.run_projection(response=self.verdict()+'\n{}')
        self.assertNotEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_exact_legacy_signature_contract_uses_program_evidence(self):
        self.old='成都长虹网络科技有限责任公司'
        self.issue.update(issueTitle='正文存在手工落款',rule='F2 要素完整性',location='正文落款',originalSnippet=self.old,
            description='富文本正文中存在部门、日期或批准、审核、拟制等角色组成的手工落款。',
            suggestion='请删除正文中的手工落款，使用表单或公文模板生成的结构化落款。')
        self.row=c.build_record_detail_rows([self.issue],self.rf)[0]
        self.row[self.rf['detailResolved']]=c.HISTORY_STATUS_NOT_DETECTED
        row,calls=self.run_projection()
        self.assertEqual(calls,0)
        self.assertEqual(row[self.rf['detailResolved']],h.RESOLVED)

    def test_health_guards_real_and_invented_quotes(self):
        self.assertTrue(h.health()['selfTestPassed'])


if __name__=='__main__':unittest.main()
