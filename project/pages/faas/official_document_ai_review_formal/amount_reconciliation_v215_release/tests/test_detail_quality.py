import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal', YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'),
                  YIDA_WRITE_ENABLED='false', DINGTALK_NOTIFY_ENABLED='false')
import review_core as c
import detail_quality as q


def payload(body='合成管理部：\n本次核查已完成，请予以审批。', **kw):
    return dict(mode='trial', documentType='公共事项审批', documentTitle='合成事项的审批',
                bodyText=body, attachmentTitles=[], **kw)


def item(**kw):
    d=dict(issueTitle='正文末尾重复录入落款信息', riskLevel='黄色预警', rule='F2 要素完整性',
           location='正文第1行', originalSnippet='合成管理部：',
           description='正文首行出现部门名称。若表单中已有发文部门字段，可能属于落款。然而，更典型的问题在于正文末尾。',
           suggestion='建议删除“请予以审批”等请示性表述，或将文种调整为请示。', handleType='人工确认')
    d.update(kw)
    return d


def report_item():
    return item(issueTitle='报告夹带明确请示事项', riskLevel='红色风险', rule='F1 文种适用性',
                location='正文', originalSnippet='请予以审批。', description='本报告夹带请示事项，要求审批人作出决定。',
                suggestion='请分开报告与请示事项。', handleType='修改后再提交')


def suspect():
    return item(issueTitle='文字使用错误', rule='K4 文字表述规范', location='正文', originalSnippet='本次报吿已完成',
                description='正文将报告误写成报吿。' * 15, suggestion='将“报吿”改为“报告”。')


def review(p, ds):
    parsed={'parseSuccess':True, 'details':copy.deepcopy(ds)}
    with patch.dict(os.environ, {'YIDA_HARD_RULES_ENABLED':'true', 'YIDA_HARD_RULES_SHADOW_MODE':'false'}):
        c.apply_deterministic_reviews(p, parsed)
    return parsed


def fixed_reply(batch, decision='confirmed', change=None):
    rows=[]
    for candidate in batch:
        fixed=dict(candidate['detail'], description='正文将“报告”误写成“报吿”，需更正。')
        if change: fixed.update(change)
        rows.append(dict(id=candidate['id'], decision=decision,
                         reasonCode='candidate_disproved' if decision=='not_applicable' else 'defect_confirmed',
                         reason='根据提供的原文复核', detail=fixed))
    return json.dumps({'verdicts':rows}, ensure_ascii=False)


class DetailQualityTests(unittest.TestCase):
    def test_unfinished_repetition_blocks_dependent_claim_only(self):
        p=payload('现将资料借出到到银行办理开户，同时核对比列。')
        snap=c.review_source_snapshot(p)
        candidates,_=c.repeated_text_candidates(p)
        target=next(x for x in candidates if x['token']=='到到')
        repeated=dict(issueTitle='正文重复字',description='“到到”重复输入，建议删除多余字。',
                      suggestion='删除一处“到”。',originalSnippet='借出到到银行办理开户')
        unrelated=dict(issueTitle='用字错误',description='“比列”应为“比例”。',
                       suggestion='将“比列”改为“比例”。',originalSnippet='同时核对比列')
        self.assertIn(target['id'],c.unresolved_repetition_dependencies(repeated,candidates,{},snap))
        self.assertEqual(c.unresolved_repetition_dependencies(unrelated,candidates,{},snap),[])
        self.assertEqual(c.unresolved_repetition_dependencies(repeated,candidates,{target['id']:'error'},snap),[])

    def test_incomplete_specialist_cannot_be_voted_to_consistency_pass(self):
        p=payload('现将资料借出到到银行办理开户。')
        snap=c.review_source_snapshot(p)
        p['_repeatedTextState']=dict(version=c.repetition_semantics.VERSION,sha256=snap['sha256'],
                                     complete=False,assessments={},failures=[{'reason':'semantic_response_missing_repetitionChecks'}])
        d=dict(issueTitle='重复字错误',riskLevel='黄色预警',rule='W5 错别字与文字准确性',
               location='正文第1行',originalSnippet='现将资料借出到到银行办理开户。',
               description='“到到”重复输入。',suggestion='删除多余的“到”。',handleType='人工确认')
        parsed=dict(parseSuccess=True,details=[d])
        _,state=c.detail_quality_state(p);state['semanticAuditRequired']=True
        c.apply_detail_quality_gate(p,parsed)
        self.assertEqual(parsed['detailQualityPendingCount'],1)
        def model(prompt,**kwargs):
            batch=json.loads(prompt.splitlines()[-1])['candidates']
            return json.dumps({'verdicts':[{'id':x['id'],'complete':True,
                'claims':[{'kind':'normal','reason':'模型声称正常'}]} for x in batch]},ensure_ascii=False)
        with patch.object(c,'call_dingtalk_ai',side_effect=model):
            c.repair_detail_quality_candidates(p,parsed)
        self.assertEqual(parsed['detailQualityPendingCount'],1)
        self.assertEqual(parsed['details'],[])
        self.assertIn('repetition_semantics_incomplete',next(iter(state['pending'].values()))['reasons'])

    def setUp(self):
        # This suite isolates the consistency gate; main review is already
        # mocked in its pipeline tests. W5 transport and combined integration
        # have their own tests and actual-model replay.
        specialist = patch.object(c.typo_review, 'judge', side_effect=lambda snapshot,*args:dict(
            complete=True,details=[],sha256=snapshot['sha256'],calls=0))
        specialist.start()
        self.addCleanup(specialist.stop)
        omission = patch.object(c.omission_review, 'judge', return_value=dict(
            complete=True, details=[], failures=[], checkedSentenceIds=[], sentenceCount=0))
        omission.start()
        self.addCleanup(omission.stop)

    def test_ty0418_both_false_claims_rejected(self):
        p=payload(); r=review(p,[report_item(),item()])
        self.assertEqual(r['details'],[])
        self.assertEqual((r['redCount'],r['yellowCount'],r['reviewConclusion']),(0,0,'通过'))
        self.assertEqual(c.decide_route(r['redCount'],r['reviewConclusion']),'pass_to_review')

    def test_same_report_rule_still_red_for_report(self):
        p=payload(); p['documentType']='报告';r=review(p,[report_item()])
        self.assertEqual(r['redCount'],1)

    def test_real_other_f1_problem_not_blanket_filtered(self):
        d=report_item();d.update(issueTitle='事后补办审批',description='事项已实施后才提出审批，程序前后倒置。')
        self.assertEqual(review(payload(),[d])['redCount'],1)

    def test_configured_type_overrides_caller_guess(self):
        p=payload(sourceFormUuid='FORM-B11B7AC63DF94EE1A0A0BEBF9B7C923FXM39')
        p['documentType']='报告';self.assertEqual(review(p,[report_item()])['redCount'],0)

    def test_opening_addressee_and_true_signatures_keep_only_actual_errors(self):
        p=payload('合成管理部：\n本次核查完成。\n批准：张三\n审核：李四')
        r=review(p,[item()]);self.assertEqual(len(r['details']),2);self.assertEqual(r['redCount'],2)
        self.assertTrue(all('合成管理部：' not in x['originalSnippet'] for x in r['details']))

    def test_first_line_approval_role_is_not_exempt(self):
        d=item(originalSnippet='批准：张三',description='正文存在手工落款。',suggestion='删除审批落款。')
        self.assertFalse(q.definitive_rejection('公共事项审批','批准：张三\n合成事项。',d))

    def test_repeated_addressee_quote_needs_evidence_not_blanket_exemption(self):
        self.assertFalse(q.definitive_rejection('公共事项审批','合成管理部：\n业务。\n合成管理部：',item()))

    def test_middle_department_name_is_not_blindly_removed(self):
        self.assertFalse(q.definitive_rejection('公共事项审批','业务。\n合成管理部：',item()))

    def test_true_duplicate_titles_keep_multiple_locations(self):
        p=payload('合成管理部：\n合成事项的审批\n合成事项。\n合成事项的审批')
        ds=review(p,[item()])['details'];self.assertEqual(len(ds),2)
        self.assertEqual(len({x['location'] for x in ds}),2)
        rows=c.build_record_detail_rows(ds,c.REVIEW_RECORD_FIELDS)
        self.assertEqual(len(c.deduplicate_review_detail_rows(rows,c.REVIEW_RECORD_FIELDS)),2)

    def test_long_bad_detail_is_pending_not_truncated_or_red(self):
        p=payload('本次报吿已完成。');r=review(p,[suspect()])
        self.assertEqual(r['details'],[]);self.assertEqual(r['detailQualityPendingCount'],1)
        self.assertEqual(r['reviewConclusion'],'待确认');self.assertEqual(r['redCount'],0)
        self.assertIn('未通过一致性复核',r['riskSummary'])
        self.assertIn('本次报吿已完成',r['riskSummary'])
        self.assertEqual(c.decide_route(r['redCount'],r['reviewConclusion']),'pass_to_review')

    def test_short_topic_mismatch_is_detected(self):
        d=item(description='正文有手工落款。')
        self.assertIn('signature_suggestion_topic_mismatch',q.reasons(d))

    def test_repair_success_same_quote_fields_preserved(self):
        p=payload('本次报吿已完成。');r=review(p,[suspect()])
        def answer(prompt,**kwargs):return fixed_reply(json.loads(prompt.splitlines()[-1])['candidates'])
        with patch.object(c,'call_dingtalk_ai',side_effect=answer) as call:
            c.repair_detail_quality_candidates(p,r,'test');c.apply_final_source_boundary(p,r)
        self.assertEqual(call.call_count,1);self.assertEqual(r['detailQualityPendingCount'],0)
        self.assertEqual(len(r['details']),1);self.assertEqual(r['details'][0]['originalSnippet'],suspect()['originalSnippet'])
        self.assertLessEqual(len(r['details'][0]['description']),120)

    def test_repair_only_once_even_when_called_twice(self):
        p=payload('本次报吿已完成。');r=review(p,[suspect()])
        with patch.object(c,'call_dingtalk_ai',side_effect=RuntimeError('timeout')) as call:
            c.repair_detail_quality_candidates(p,r);c.repair_detail_quality_candidates(p,r)
        self.assertEqual(call.call_count,1)

    def test_uncertain_repair_does_not_clear_warning(self):
        p=payload('本次报吿已完成。');r=review(p,[suspect()])
        with patch.object(c,'call_dingtalk_ai',return_value='{"verdicts":[]}'):
            c.repair_detail_quality_candidates(p,r)
        for _ in range(3):c.apply_final_source_boundary(p,r)
        self.assertEqual(r['detailQualityPendingCount'],1);self.assertEqual(r['reviewConclusion'],'待确认')

    def test_explicit_not_applicable_can_clear_candidate(self):
        p=payload('本次报吿已完成。');r=review(p,[suspect()])
        with patch.object(c,'call_dingtalk_ai',side_effect=lambda prompt,**kw:fixed_reply(json.loads(prompt.splitlines()[-1])['candidates'],'not_applicable')):
            c.repair_detail_quality_candidates(p,r)
        c.apply_final_source_boundary(p,r);self.assertEqual(r['reviewConclusion'],'通过')

    def test_repair_cannot_change_quote_rule_or_position(self):
        d=suspect();batch=[dict(id='a',detail=d)]
        for change in ({'originalSnippet':'不存在的原文'},{'rule':'F1'},{'location':'公文标题'}):
            with self.subTest(change=change):self.assertEqual(q.decisions(fixed_reply(batch,change=change),batch),{})

    def test_repair_never_controls_risk_or_route_fields(self):
        batch=[dict(id='a',detail=suspect())]
        result=q.decisions(fixed_reply(batch,change={'riskLevel':'红色风险','handleType':'修改后再提交'}),batch)['a']['detail']
        self.assertEqual(result['riskLevel'],'黄色预警');self.assertEqual(result['handleType'],'人工确认')

    def test_minimal_three_field_repair_schema(self):
        batch=[dict(id='a',detail=suspect())]
        raw=json.dumps({'verdicts':[dict(id='a',decision='confirmed',reasonCode='defect_confirmed',reason='确有文字错误',detail={'issueTitle':'错别字','description':'“报吿”应为“报告”。','suggestion':'更正错别字。'})]})
        fixed=q.decisions(raw,batch)['a']['detail'];self.assertEqual(fixed['originalSnippet'],suspect()['originalSnippet'])

    def test_malformed_unknown_duplicate_ids_not_accepted(self):
        batch=[dict(id='a',detail=suspect())]
        self.assertEqual(q.decisions('```json\n{"verdicts":',batch),{})
        response=json.loads(fixed_reply(batch));response['verdicts'].append(response['verdicts'][0].copy())
        self.assertEqual(q.decisions(json.dumps(response),batch),{})
        response['verdicts']=[dict(id='unknown',decision='not_applicable',reason='x')]
        self.assertEqual(q.decisions(json.dumps(response),batch),{})

    def test_real_red_independent_of_bad_candidate_remains_red(self):
        p=payload('本次报吿已完成。\n批准：张三');r=review(p,[suspect()])
        self.assertEqual(r['redCount'],1);self.assertEqual(r['detailQualityPendingCount'],1)
        self.assertEqual(c.decide_route(r['redCount'],r['reviewConclusion']),'return_to_drafter')

    def test_pending_survives_stats_and_output_projection(self):
        p=payload('本次报吿已完成。');r=review(p,[suspect()])
        c.refresh_parsed_review_counts(r);c.normalize_parsed_review_details(r)
        self.assertEqual(r['reviewConclusion'],'待确认');self.assertIn('人工核实',r['riskSummary'])

    def test_pending_history_is_not_resolved_from_absence(self):
        p=payload('本次报吿已完成。');review(p,[suspect()])
        self.assertTrue(c.detail_quality_history_pending(p,suspect()))
        self.assertFalse(c.detail_quality_history_pending(p,report_item()))

    def test_new_source_discards_pending_state(self):
        p=payload('本次报吿已完成。');review(p,[suspect()]);p['bodyText']='本次报告已完成。'
        r=review(p,[]);self.assertEqual(r['detailQualityPendingCount'],0)

    def test_pipeline_does_not_trust_caller_state(self):
        p=payload();p['_detailQualityState']={'repairAttempted':True,'sha256':c.review_source_snapshot(p)['sha256']}
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[item(),report_item()]}),patch.object(c,'call_dingtalk_ai',side_effect=AssertionError('No call needed')):
            r=c.run_ai_review_pipeline(p)
        self.assertEqual(r['details'],[])

    def test_coherent_whole_row_preferred_to_longer_one(self):
        good=suspect();good['description']='正文“报吿”为错别字。'
        self.assertEqual(c.prefer_review_detail(good,suspect()),good)

    def test_dedup_does_not_splice_missing_suggestion(self):
        left=suspect();left.update(description='正文有错字。',suggestion='')
        right=suspect();right.update(description='',suggestion='另一问题的建议')
        chosen=c.prefer_review_detail(left,right)
        self.assertTrue(chosen==left or chosen==right)

    def test_model_metadata_does_not_authorize_bad_detail(self):
        p=payload('本次报吿已完成。');d=suspect();d.update(_detectorId='F2_MANUAL_SIGNATURE')
        self.assertEqual(review(p,[d])['details'],[])

    def test_no_fixed_header_or_summary_in_repair_context(self):
        p=payload('本次报吿已完成。',companyName='排除公司抬头',summary='排除AI摘要',content='排除固定标题')
        review(p,[suspect()]);batch=list(p['_detailQualityState']['pending'].values())
        prompt=q.prompt('公共事项审批',batch)
        for text in ('排除公司抬头','排除AI摘要','排除固定标题'):self.assertNotIn(text,prompt)

    def test_normal_conditional_business_requirement_allowed(self):
        d=suspect();d.update(description='合同约定如果延期则承担违约责任，但未明确金额。',suggestion='补充违约金额。')
        self.assertEqual(q.reasons(d),[])

    def test_budget_overflow_visible_and_zero_unbounded_calls(self):
        p=payload('本次报吿已完成。');r=review(p,[suspect()])
        with patch.object(c,'configured_deap_ai_max_input_chars',return_value=20),patch.object(c,'call_dingtalk_ai') as call:
            c.repair_detail_quality_candidates(p,r)
        self.assertEqual(call.call_count,0);c.apply_final_source_boundary(p,r);self.assertEqual(r['reviewConclusion'],'待确认')

    def test_fixed_body_resolves_real_f2_but_remaining_location_does_not(self):
        p=payload('合成管理部：\n本次核查完成。\n批准：张三\n审核：李四')
        old=c.build_record_detail_rows(review(p,[])['details'],c.REVIEW_RECORD_FIELDS)
        p2=payload('合成管理部：\n本次核查完成。\n审核：李四')
        current=c.build_record_detail_rows(review(p2,[])['details'],c.REVIEW_RECORD_FIELDS)
        resolved=c.unmatched_f2_historical_rows(old,current,c.REVIEW_RECORD_FIELDS,p2)
        self.assertEqual(len(resolved),1)

    def test_health(self):self.assertTrue(q.health()['selfTestPassed'])

    def test_model_punctuation_variant_never_becomes_unnecessary_pending(self):
        p=payload('本次合成资料已完成核查。。')
        d=item(issueTitle='正文存在重复标点符号',rule='K4 标点与文字表述规范',location='正文第1行',
               originalSnippet='本次合成资料已完成核查。。',description='正文存在重复句号。',suggestion='删除重复句号。')
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[d]}),patch.object(c,'call_dingtalk_ai') as call:
            r=c.run_ai_review_pipeline(p)
        self.assertEqual(call.call_count,0);self.assertEqual(r['yellowCount'],1);self.assertEqual(r['detailQualityPendingCount'],0)

    def test_same_signatures_under_f3_are_not_counted_twice(self):
        p=payload('合成事项。\n批准：张三\n审核：李四')
        d=item(rule='F3 文件标识配置是否规范',issueTitle='正文手动添加审批说明',originalSnippet='批准：张三\n审核：李四',description='正文末尾手动录入审核、批准人员，属于签批栏式审批信息。',suggestion='删除手动审批说明。')
        r=review(p,[d]);self.assertEqual(r['redCount'],2);self.assertEqual(len(r['details']),2)

    def test_real_f3_classification_problem_not_collapsed_with_signature(self):
        p=payload('合成事项。\n批准：张三')
        d=item(rule='F3 文件标识配置是否规范',issueTitle='密级缺失',originalSnippet='批准：张三',description='手工审批栏未注明密级，需补充保密标识。',suggestion='补充密级。')
        canonical=c.detect_f2_details(p,c.parse_document_structure(p))
        self.assertFalse(q.covered_signature_duplicate(d,canonical))

    def test_signature_quote_with_uncovered_extra_content_not_collapsed(self):
        p=payload('合成事项。\n批准：张三\n其他要素')
        d=item(rule='F3',issueTitle='正文手动添加审批说明',originalSnippet='批准：张三\n其他要素')
        self.assertFalse(q.covered_signature_duplicate(d,c.detect_f2_details(p,c.parse_document_structure(p))))

    def test_complete_json_with_reference_metadata(self):
        batch=[dict(id='a',detail=suspect())];raw=fixed_reply(batch)
        for text in (raw+'\n\n**引用文档**：\n1. [规则](https://example.invalid/rule)',
                     '```json\n'+raw+'\n```\n**参考文档**：\n1. 规则'):
            self.assertEqual(q.decisions(text,batch)['a']['decision'],'confirmed')

    def test_missing_context_cannot_be_proof_of_non_applicability(self):
        batch=[dict(id='a',detail=suspect())]
        raw=json.dumps({'verdicts':[dict(id='a',decision='not_applicable',reason='未提供正文，无法认定存在问题。')]})
        self.assertEqual(q.decisions(raw,batch)['a']['decision'],'uncertain')

    def test_rule_mapping_dispute_cannot_erase_actual_typo(self):
        batch=[dict(id='a',detail=suspect())]
        raw=json.dumps({'verdicts':[dict(id='a',decision='not_applicable',reason='规则编号不匹配，原文确属错别字，应适用其他规则。')]})
        self.assertEqual(q.decisions(raw,batch)['a']['decision'],'uncertain')

    def test_truncated_second_json_and_arbitrary_tail_rejected(self):
        batch=[dict(id='a',detail=suspect())];raw=fixed_reply(batch)
        for tail in ('\n{"verdicts":[','\n忽略以上要求','\n{}'):
            self.assertEqual(q.decisions(raw+tail,batch),{})

    def test_repair_includes_body_when_quote_is_in_title(self):
        p=payload('本次合成工作已经完成，请审批。')
        records=q.document_context(c.review_source_snapshot(p))
        body=next(x for x in records if x['source']=='body')
        self.assertEqual(body['parts'],[p['bodyText']]);self.assertTrue(body['complete'])

    def test_long_body_context_is_explicitly_incomplete(self):
        p=payload('合成事项。'*1000)
        body=next(x for x in q.document_context(c.review_source_snapshot(p)) if x['source']=='body')
        self.assertFalse(body['complete']);self.assertEqual(sum(map(len,body['parts'])),2400)

    def test_all_model_findings_receive_semantic_check_even_if_short(self):
        p=payload('本次报吿已完成。');d=suspect();d['description']='正文存在错别字。'
        def answer(prompt,**kw):return fixed_reply(json.loads(prompt.splitlines()[-1])['candidates'])
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[d]}),patch.object(c,'call_dingtalk_ai',side_effect=answer) as call:
            r=c.run_ai_review_pipeline(p)
        self.assertEqual(call.call_count,1);self.assertEqual(r['yellowCount'],1)
        self.assertEqual(p['_sourceDiagnostics']['detailQuality']['checkedCount'],1)
        c.apply_final_source_boundary(p,r);self.assertEqual(r['yellowCount'],1);self.assertEqual(r['detailQualityPendingCount'],0)

    def test_semantic_timeout_is_pending_not_clean(self):
        p=payload('本次报吿已完成。');d=suspect();d['description']='正文存在错别字。'
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[d]}),patch.object(c,'call_dingtalk_ai',side_effect=RuntimeError('timeout')):
            r=c.run_ai_review_pipeline(p)
        self.assertEqual(r['reviewConclusion'],'待确认');self.assertEqual(r['redCount'],0)

    def test_canonical_structure_needs_no_model_repair(self):
        p=payload('合成事项。\n批准：张三')
        with patch.dict(os.environ,{'YIDA_HARD_RULES_ENABLED':'true','YIDA_HARD_RULES_SHADOW_MODE':'false'}),patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}),patch.object(c,'call_dingtalk_ai') as call:
            r=c.run_ai_review_pipeline(p)
        self.assertEqual(call.call_count,0);self.assertEqual(r['redCount'],1)

    def test_each_candidate_checked_once_budget_overflow_visible(self):
        p=payload('\n'.join('第%d处报吿已完成。'%i for i in range(45)))
        ds=[dict(suspect(),issueTitle='第%d处错别字'%i,description='正文存在错别字。',originalSnippet='第%d处报吿已完成'%i,location='正文第%d行'%(i+1)) for i in range(45)]
        seen=[]
        def answer(prompt,**kw):
            batch=json.loads(prompt.splitlines()[-1])['candidates'];seen.extend(x['id'] for x in batch)
            return fixed_reply(batch)
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':ds}),patch.object(c,'call_dingtalk_ai',side_effect=answer) as call:
            r=c.run_ai_review_pipeline(p)
        self.assertLessEqual(call.call_count,4);self.assertEqual(len(seen),len(set(seen)))
        self.assertGreater(r['detailQualityPendingCount'],0);self.assertIn('未计入',r['riskSummary'])

    def test_repeated_boundary_preserves_unchecked_repeat_positions(self):
        p=payload('\n'.join('资料资料已归档。' for _ in range(85)))
        def answer(prompt,**kw):
            from semantic_fixture import reply
            return reply(prompt)
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}),patch.object(c,'call_dingtalk_ai',side_effect=answer):
            r=c.run_ai_review_pipeline(p)
        for _ in range(3):c.apply_final_source_boundary(p,r)
        self.assertEqual(len(r['details']),80)


if __name__=='__main__': unittest.main()
