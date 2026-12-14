import copy
import json
import os
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal', YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'),
                  YIDA_WRITE_ENABLED='false', DINGTALK_NOTIFY_ENABLED='false')
import review_core as c
import document_quality as q

TITLE = '2026年9月合成事项通报'
def payload(body, title=TITLE):
    return {'mode':'trial', 'documentType':'通报', 'documentTitle':title,
            'bodyText':c.rich_text_to_plain_text(body), '_bodyRichText':body, 'attachmentTitles':[]}
def f2(p):
    return c.detect_f2_details(p,c.parse_document_structure(p))
def review(p, details=()):
    parsed={'parseSuccess':True,'details':copy.deepcopy(list(details))}
    with patch.dict(os.environ,{'YIDA_HARD_RULES_ENABLED':'true','YIDA_HARD_RULES_SHADOW_MODE':'false'}):
        c.apply_deterministic_reviews(p,parsed)
    return parsed
def item(quote, **kw):
    x={'issueTitle':'正文存在手工落款','riskLevel':'红色风险','rule':'F2 要素完整性','location':'正文',
       'originalSnippet':quote,'description':'正文存在审批落款','suggestion':'删除手工落款','handleType':'修改后再提交'}
    x.update(kw);return x

class QualityTests(unittest.TestCase):
    def test_approval_roles_same_line(self):
        for label in ('批准','审批','审核','审定','拟制','拟稿','签发'):
            with self.subTest(label=label):
                ds=f2(payload('各部门：\n合成事项。\n'+label+'：张三'))
                self.assertEqual([d['_detectorId'] for d in ds],['F2_MANUAL_SIGNATURE'])

    def test_signatures_before_appendix_and_business_table(self):
        p=payload('<p>各部门：</p><p>合成事项。</p><p>特此通报。</p><p>附件：1.合成明细表</p>'
                  '<p>合成管理中心</p><p>2026年10月12日</p><p>批准：张三 审核：李四 拟制：王五、赵六</p>'
                  '<p>附件1</p><p>合成明细表</p><table><tr><td>责任部门</td><td>责任人</td></tr>'
                  '<tr><td>采购部</td><td>张三</td></tr></table>')
        ds=f2(p);self.assertEqual(len(ds),2)
        self.assertTrue(all(d['_detectorId']=='F2_MANUAL_SIGNATURE' for d in ds))

    def test_approval_table_separate_cells(self):
        p=payload('<p>合成事项。</p><table><tr><td>批准：</td><td>张三</td><td>审核：</td><td>李四</td></tr></table>')
        self.assertEqual(len(f2(p)),1)

    def test_multiple_titles_positions_and_cells(self):
        p=payload('<p>各部门：</p><p>'+TITLE+'</p><p>合成事项。</p><p>'+TITLE+'</p>'
                  '<table><tr><td>'+TITLE+'</td></tr></table>')
        ds=f2(p);self.assertEqual(len(ds),3);self.assertEqual(len({d['location'] for d in ds}),3)

    def test_wrapped_title(self):
        self.assertEqual(len(f2(payload('<p>各部门：</p><p>2026年9月</p><p>合成事项通报</p>'))),1)

    def test_attachment_prefix_and_section_heading_not_main_title(self):
        self.assertEqual(f2(payload('各部门：\n一、合成事项\n附件：1.'+TITLE+'明细表\n附件1\n'+TITLE+'明细表')),[])

    def test_narrative_and_business_names_are_not_signatures(self):
        for body in ('审核完成后提交批准，拟制人员登记材料。','审核：完成后提交',
                     '<p>责任人员名单</p><p>采购部</p><p>2026年9月30日</p>',
                     '<table><tr><td>责任部门</td><td>责任人</td><td>完成时间</td></tr>'
                     '<tr><td>采购部</td><td>张三</td><td>2026年9月30日</td></tr></table>'):
            with self.subTest(body=body): self.assertEqual(f2(payload(body)),[])

    def test_encoded_editor_and_non_source_metadata(self):
        body=json.dumps(['root',{},['p',{},'各部门：'],['p',{},'批准：张三']],ensure_ascii=False).replace('"','&quot;')
        p=payload(body);self.assertEqual(len(f2(p)),1)
        p=payload('各部门：\n合成事项。');p.update(summary='批准：张三',companyName=TITLE,content=TITLE)
        self.assertEqual(f2(p),[])

    def test_f2_model_and_code_merge_only_same_finding(self):
        p=payload('各部门：\n'+TITLE+'\n合成事项。\n批准：张三\n审核：李四')
        r=review(p,[item('批准：张三')])
        self.assertEqual(len([x for x in r['details'] if 'F2' in x['rule']]),3)
        self.assertEqual(r['redCount'],3)

    def test_same_rule_different_positions_survive_all_projection_layers(self):
        p=payload('各部门：\n'+TITLE+'\n合成事项。\n'+TITLE)
        ds=review(p)['details'];self.assertEqual(len(ds),2)
        rows=c.build_record_detail_rows(ds,c.REVIEW_RECORD_FIELDS)
        self.assertEqual(len(c.deduplicate_review_detail_rows(rows,c.REVIEW_RECORD_FIELDS)),2)
        self.assertEqual(len(c.deduplicate_source_detail_rows(rows,c.REVIEW_RECORD_FIELDS)),2)

    def test_unknown_f2_coverage_keeps_evidenced_confirmation(self):
        d=item('合成事项说明尚待补充',issueTitle='正文要素结构异常',description='事项说明与编号没有对应关系',suggestion='请补充事项说明')
        r=review(payload('合成事项说明尚待补充。'),[d])
        self.assertEqual(len(r['details']),1);self.assertEqual(r['yellowCount'],1)

    def test_template_only_model_claim_is_removed(self):
        p=payload('合成事项。');p['companyName']='批准：张三'
        self.assertEqual(review(p,[item('批准：张三')])['details'],[])

    def test_model_combined_signature_synonym_is_covered(self):
        p=payload('各部门：\n合成事项。\n批准：张三\n审核：李四')
        d=item('批准：张三\n审核：李四',issueTitle='正文末尾重复录入落款信息',description='正文业务内容结束后出现审批人姓名')
        self.assertEqual(len(review(p,[d])['details']),2)

    def test_combined_historical_signature_not_resolved_after_partial_fix(self):
        fields=c.REVIEW_RECORD_FIELDS
        old=c.build_record_detail_rows([item('批准：张三\n审核：李四',issueTitle='正文末尾重复录入落款信息'),item('批准：张三')],fields)
        p=payload('各部门：\n合成事项。\n批准：张三')
        new=c.build_record_detail_rows(review(p)['details'],fields)
        self.assertEqual(c.unmatched_f2_historical_rows(old,new,fields,p),set())

    def test_refresh_source_hash_changed_aborts_before_ai_and_writes(self):
        def hydrate(p):p.update(_reviewSourceHash='changed',_sourceFormData={})
        with patch.object(c.source_recovery,'verify',side_effect=lambda _,p:p.update(sourceFormInstId='source')),patch.object(c,'require_formal_runtime_ready'),patch.object(c,'hydrate_formal_payload',side_effect=hydrate),patch.object(c,'get_form_config',return_value={}),patch.object(c,'run_ai_review_pipeline',side_effect=AssertionError('AI forbidden')),patch.object(c,'create_review_record',side_effect=AssertionError('write forbidden')):
            with self.assertRaises(c.ReviewError) as e:c.refresh_result_only({'requestId':'x','expectedRecordId':'old','expectedSourceSnapshotSha256':'expected'})
            self.assertEqual(e.exception.code,'REVIEW_SOURCE_CHANGED')

    def test_refresh_same_id_requires_live_identity_proof(self):
        with patch.object(c,'require_formal_runtime_ready'),patch.object(c,'fetch_dingtalk_yida_form_instance_by_id',return_value={'formInstId':'wrong'}),patch.object(c,'hydrate_formal_payload',side_effect=AssertionError('hydrate forbidden')):
            with self.assertRaises(c.ReviewError) as e:c.refresh_result_only({'requestId':'x','processInstanceId':'process','sourceFormInstId':'process','sourceFormUuid':'form','expectedRecordId':'old','expectedSourceSnapshotSha256':'hash'})
            self.assertEqual(e.exception.code,'SOURCE_IDENTITY_MISMATCH')

    def test_history_one_to_one_and_shifted_locations(self):
        fields=c.REVIEW_RECORD_FIELDS
        old=c.build_record_detail_rows(review(payload('各部门：\n'+TITLE+'\n合成事项。\n'+TITLE))['details'],fields)
        p=payload('各部门：\n合成事项。\n'+TITLE)
        new=c.build_record_detail_rows(review(p)['details'],fields)
        self.assertEqual(len(c.unmatched_f2_historical_rows(old,new,fields,p)),1)
        self.assertEqual(c.unmatched_f2_historical_rows(old,[],fields,payload('合成事项。')),{0,1})

    def test_incomplete_source_does_not_mark_old_findings_resolved(self):
        fields=c.REVIEW_RECORD_FIELDS
        rows=c.build_record_detail_rows([item('批准：张三')],fields)
        self.assertEqual(c.unmatched_f2_historical_rows(rows,[],fields,payload('<table><tr><td>批准：张三')),set())

    def test_valid_month_and_signing_date_roles(self):
        body='本次通报2026年9月合成事项。\n2026年10月12日'
        self.assertEqual(q.validate_summary('2026年10月12日发布9月合成事项通报',TITLE,body,body),[])
        self.assertEqual(q.validate_summary('2026年10月合成事项通报',TITLE,body,body),['subject_period_missing'])

    def test_summary_empty_invalid_and_unsupported_dates(self):
        for summary in ('','2026年71月合成事项','2026年7月合成事项','2026年9月31日合成事项'):
            with self.subTest(summary=summary): self.assertTrue(q.validate_summary(summary,TITLE,'2026年9月合成事项'))

    def test_source_conflict_is_not_silently_corrected(self):
        self.assertEqual(q.validate_summary('2026年9月合成事项',TITLE,'2026年7月合成事项','2026年7月合成事项'),['source_period_conflict'])

    def test_next_month_deadline_does_not_change_subject_period(self):
        body='请于2026年10月12日前提交材料。'
        self.assertEqual(q.validate_summary('2026年9月合成事项，请于10月12日前提交材料。',TITLE,body,body),[])

    def test_new_summary_replaces_old_summary(self):
        p=payload('现将2026年9月合成事项通报如下。');p['summary']='2026年7月旧摘要'
        r={'documentSummary':'2026年9月合成事项通报'};c.apply_generated_document_summary(p,r)
        self.assertEqual(p['summary'],r['documentSummary']);self.assertEqual(p['_summaryStatus'],'current')

    def test_empty_summary_is_retried_then_written_consistently(self):
        p=payload('现将2026年9月合成事项通报如下。');p['_sourceGeneratedSummary']='2026年7月旧摘要'
        r={'documentSummary':''}
        with patch.object(c,'call_dingtalk_ai',return_value=json.dumps({'documentSummary':'2026年9月合成事项通报'},ensure_ascii=False)) as call:
            c.ensure_document_summary(p,r)
            self.assertEqual(call.call_count,1);self.assertNotIn('7月',call.call_args.args[0])
        c.apply_generated_document_summary(p,r);self.assertEqual(p['summary'],r['documentSummary'])
        self.assertEqual(p['_summaryStatus'],'current')

    def test_failed_retry_invalidates_stale_source_summary(self):
        p=payload('2026年9月合成事项。');p['summary']='2026年7月旧摘要';r={'documentSummary':''}
        with patch.object(c,'call_dingtalk_ai',side_effect=RuntimeError('synthetic failure')):
            c.ensure_document_summary(p,r)
        c.apply_generated_document_summary(p,r)
        self.assertEqual(p['summary'],q.FAILED_SUMMARY);self.assertEqual(r['documentSummary'],q.FAILED_SUMMARY)
        self.assertTrue(p['_summaryGeneratedByAi']);self.assertEqual(p['_summaryStatus'],'failed')

    def test_no_retry_when_summary_is_valid(self):
        with patch.object(c,'call_dingtalk_ai',side_effect=AssertionError('Unexpected AI retry')):
            c.ensure_document_summary(payload('2026年9月合成事项。'),{'documentSummary':TITLE})

    def test_summary_json_fence_does_not_require_review_details(self):
        raw='```json\n'+json.dumps({'documentSummary':TITLE},ensure_ascii=False)+'\n```'
        self.assertEqual(q.extract_summary(raw),TITLE)
        p=payload('2026年9月合成事项。');r={'documentSummary':''}
        with patch.object(c,'call_dingtalk_ai',return_value=raw):c.ensure_document_summary(p,r)
        self.assertEqual(r['documentSummary'],TITLE)

    def test_summary_streaming_snapshots_and_trailing_explanation(self):
        first=json.dumps({'documentSummary':'2026年7月旧事项'},ensure_ascii=False)
        latest=json.dumps({'documentSummary':TITLE},ensure_ascii=False)
        self.assertEqual(q.extract_summary(first+'\n'+latest+'\n说明：依据本轮原文。'),TITLE)

    def test_summary_invalid_or_truncated_envelopes_rejected(self):
        valid=json.dumps({'documentSummary':TITLE},ensure_ascii=False)
        for raw in ['[]','{"documentSummary":3}','{"other":"value"}',valid+'\n{"documentSummary":',valid+'\n[]','plain '+TITLE]:
            with self.subTest(raw=raw):self.assertEqual(q.extract_summary(raw),'')

    def test_summary_envelope_still_requires_date_validation(self):
        p=payload('2026年9月合成事项。');r={'documentSummary':''}
        raw='```json\n{"documentSummary":"2026年71月合成事项"}\n```'
        with patch.object(c,'call_dingtalk_ai',return_value=raw):c.ensure_document_summary(p,r)
        c.apply_generated_document_summary(p,r)
        self.assertEqual(r['documentSummary'],q.FAILED_SUMMARY)
        self.assertEqual(p['_sourceDiagnostics']['summaryRetry']['retryValidationReasons'],['invalid_summary_date'])

    def test_refresh_requires_preconditions(self):
        with self.assertRaises(c.ReviewError):c.refresh_result_only({'requestId':'synthetic'})

    def test_quality_health_checks_real_detection_and_projection(self):
        self.assertTrue(c.document_quality_health()['selfTestPassed'])

    def test_refresh_error_never_enters_formal_failure_recovery(self):
        ctx=SimpleNamespace(req=SimpleNamespace(body={'mode':'refresh_result','requestId':'synthetic'}),res=SimpleNamespace(json=lambda x:x),log=lambda *a:None,error=lambda *a:None)
        with patch.object(c,'handle_failure',side_effect=AssertionError('No formal recovery')):
            result=c.main(ctx)
        self.assertFalse(result['success']);self.assertEqual(result['flowActionStatus'],'not_attempted')

    def test_refresh_current_record_changed_aborts_before_ai(self):
        request={'requestId':'synthetic','expectedRecordId':'old','expectedSourceSnapshotSha256':'hash'}
        with patch.object(c.source_recovery,'verify',side_effect=lambda _,p:p.update(sourceFormInstId='source')),patch.object(c,'require_formal_runtime_ready'),patch.object(c,'hydrate_formal_payload',side_effect=lambda p:p.update(_reviewSourceHash='hash',_sourceFormData={'record':'old'})),patch.object(c,'get_form_config',return_value={'recordId':'record'}),patch.object(c,'get_source_field_config',return_value={}),patch.object(c,'fetch_source_instance',return_value={}),patch.object(c,'extract_source_form_data',return_value={'record':'new'}),patch.object(c,'run_ai_review_pipeline',side_effect=AssertionError('AI forbidden')):
            with self.assertRaises(c.ReviewError) as e:c.refresh_result_only(request)
            self.assertEqual(e.exception.code,'REFRESH_RECORD_CHANGED')

    def test_refresh_never_enqueues_executes_or_notifies(self):
        request={'requestId':'synthetic','expectedRecordId':'old','expectedSourceSnapshotSha256':'same','sourceFormUuid':'form'}
        fields={'recordId':'record'}
        def hydrate(p):p.update(payload('2026年9月合成事项。'));p.update(mode='formal',_reviewSourceHash='same',reviewCount=2,returnModifyCount=1,_sourceFormData={'record':'old'})
        with patch.object(c.source_recovery,'verify',side_effect=lambda _,p:p.update(sourceFormInstId='source')),patch.object(c,'require_formal_runtime_ready'),patch.object(c,'hydrate_formal_payload',side_effect=hydrate),\
             patch.object(c,'get_form_config',return_value=fields),patch.object(c,'get_source_field_config',return_value={}),\
             patch.object(c,'fetch_source_instance',return_value={}),patch.object(c,'extract_source_form_data',return_value={'record':'old'}),\
             patch.object(c,'assert_live_review_source_unchanged'),patch.object(c,'run_ai_review_pipeline',return_value={'details':[],'documentSummary':TITLE}),\
             patch.object(c,'apply_deterministic_reviews'),patch.object(c,'apply_final_source_boundary'),\
             patch.object(c,'create_review_record',return_value='new'),patch.object(c,'safe_reconcile_review_detail_resolution',return_value=''),\
             patch.object(c,'update_formal_success',return_value={}) as write,patch.object(c,'build_result',return_value={}),\
             patch.object(c,'save_source_sync_task'),patch.object(c,'synchronize_source_result'),\
             patch.object(c,'prepare_flow_compensation_task',side_effect=AssertionError('Flow forbidden')),\
             patch.object(c,'notify_formal_review_result',side_effect=AssertionError('Notify forbidden')):
            result=c.refresh_result_only(request)
            self.assertEqual(result['flowActionStatus'],'not_attempted');self.assertEqual(result['reviewCount'],3)
            self.assertEqual(write.call_args.args[5],1)

if __name__=='__main__': unittest.main()
