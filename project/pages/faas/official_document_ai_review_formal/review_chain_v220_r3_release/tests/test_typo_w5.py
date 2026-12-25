import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal',YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'),
                  YIDA_WRITE_ENABLED='false',DINGTALK_NOTIFY_ENABLED='false',YIDA_RULE_CATALOG_ENFORCEMENT='strict')
import review_core as c
import typo_review as w
import detail_quality as q

def payload(text='现调整为特定比列，具体佣金金额双方通过邮件确定后执行。'):
    return dict(mode='trial',documentTitle='事项说明',documentType='通报',bodyText=text,attachmentTitles=[])

def reply(prompt, typo=True):
    windows=json.loads(prompt.splitlines()[-1])['document_windows']
    body=next((x for x in windows if '比列' in x['text']),None)
    entries=[]
    if typo and body:
        entries=[dict(windowId=body['id'],originalSnippet=body['text'],occurrence=1,typo='比列',replacement='比例',
                      riskLevel='黄色预警',description='“比列”应为“比例”，未改变核心事项含义。')]
    return json.dumps(dict(checkedWindowIds=[x['id'] for x in windows],details=entries),ensure_ascii=False)

def quality(prompt, code='defect_confirmed', decision='confirmed'):
    batch=json.loads(prompt.splitlines()[-1])['candidates']
    return json.dumps(dict(verdicts=[dict(id=x['id'],decision=decision,reasonCode=code,reason='原文直接证明。',
        textCheck=dict(kind='ordinary_word',basis='lexical_norm',originalAcceptable=False,
            options=[dict(correctedSnippet=x['detail']['originalSnippet'].replace('比列','比例'),meaningPreserved=True,contextSupported=True,reason='合成测试中的词形修复。')]),
        detail={k:x['detail'][k] for k in ('issueTitle','description','suggestion')}) for x in batch]),ensure_ascii=False)

class W5Tests(unittest.TestCase):
    def setUp(self):
        # Existing W5 tests retain their original transport and call assertions.
        omission=patch.object(c.omission_review,'judge',return_value=dict(
            complete=True,details=[],failures=[],checkedSentenceIds=[],sentenceCount=0))
        omission.start();self.addCleanup(omission.stop)
    def test_long_source_quote_keeps_unique_edit_position(self):
        text='根据项目编号及收款安排，'+'本次办理开户需核对资料与授权信息，'*3+'现将比列调整为百分之三十。'
        snap=c.review_source_snapshot(payload(text));batch=w.windows(snap)
        body=next(x for x in batch if x['sourceId']=='body')
        entry=dict(windowId=body['id'],originalSnippet=body['text'],occurrence=1,
                   typo='比列',replacement='比例',riskLevel='黄色预警',description='用字错误。')
        raw=json.dumps(dict(checkedWindowIds=[x['id'] for x in batch],details=[entry]),ensure_ascii=False)
        findings=w.parse(raw,batch,snap)
        self.assertGreater(len(findings[0]['originalSnippet']),60)
        self.assertEqual(findings[0]['_w5Edit']['start'],text.index('比列'))
        projected=c.sanitize_details(findings)[0]
        self.assertEqual(projected['originalSnippet'],findings[0]['originalSnippet'])
        self.assertNotIn('overlong_originalSnippet',q.reasons(findings[0]))
        entry['originalSnippet']=entry['originalSnippet'].replace('比列','比例')
        with self.assertRaises(ValueError):w.parse(raw.replace(body['text'],entry['originalSnippet']),batch,snap)

    def test_explicit_deletion_is_candidate_not_missing_replacement(self):
        snapshot=c.review_source_snapshot(payload('请按时将报表表提交。'))
        batch=w.windows(snapshot)
        body=next(x for x in batch if x['sourceId']=='body')
        entry=dict(windowId=body['id'],originalSnippet=body['text'],occurrence=1,typo='表表',replacement='',
                   riskLevel='黄色预警',description='待独立判断的删除方案。')
        raw=dict(checkedWindowIds=[x['id'] for x in batch],details=[entry])
        result=w.parse(json.dumps(raw),batch,snapshot)
        self.assertEqual(result[0]['_w5Edit']['replacement'],'')
        self.assertIn('删除',result[0]['suggestion'])
        entry['replacement']=None
        with self.assertRaises(ValueError):w.parse(json.dumps(raw),batch,snapshot)

    def test_overlong_explanation_remains_neutral_candidate_for_quality_gate(self):
        snapshot=c.review_source_snapshot(payload());batch=w.windows(snapshot)
        raw=json.loads(reply(w.prompt(batch,*w.rule_context())))
        raw['details'][0]['description']='仅为解释，不是来源证据。'*20
        result=w.parse(json.dumps(raw),batch,snapshot)
        self.assertEqual(result[0]['description'],'原文存在待核验文字候选，需结合全文独立校对。')

    def test_complete_rule_is_pinned_and_exceptions_in_prompt(self):
        rule,digest=w.rule_context();self.assertEqual(len(digest),64)
        for heading in ('【审查内容】','【风险等级判断】','【审查要求】','【无风险通过情形】'):
            self.assertIn(heading,rule)
        text=w.prompt(w.windows(c.review_source_snapshot(payload())),rule,digest)
        self.assertIn(rule,text);self.assertLess(len(text),9000)
        self.assertNotIn('比列',w.POLICY)

    def test_pinned_rule_missing_does_not_silently_pass(self):
        with patch.object(w,'rule_context',side_effect=FileNotFoundError):
            result=w.judge(c.review_source_snapshot(payload()),lambda *a:'',9000)
        self.assertFalse(result['complete']);self.assertEqual(result['calls'],0)

    def test_raw_candidates_do_not_bypass_independent_quality(self):
        p=payload();parsed=dict(parseSuccess=True,details=[])
        with patch.object(c,'call_dingtalk_ai',side_effect=lambda text,**kw:reply(text)):
            c.run_typo_review(p,parsed)
        self.assertEqual(len(parsed['details']),1)
        _,state=c.detail_quality_state(p);state['semanticAuditRequired']=True
        c.apply_detail_quality_gate(p,parsed)
        self.assertEqual(parsed['details'],[]);self.assertEqual(parsed['detailQualityPendingCount'],1)
        with patch.object(c,'call_dingtalk_ai',side_effect=lambda text,**kw:quality(text)):
            c.repair_detail_quality_candidates(p,parsed)
        c.record_rule_catalog_diagnostics(p,parsed);c.refresh_parsed_review_counts(parsed)
        self.assertEqual(parsed['yellowCount'],1);self.assertEqual(parsed['redCount'],0)

    def test_unknown_rule_still_filtered_w5_kept(self):
        p=payload();snap=c.review_source_snapshot(p)
        item=w.parse(reply(w.prompt(w.windows(snap),*w.rule_context())),w.windows(snap),snap)[0]
        parsed=dict(details=[item,dict(item,rule='W99 不存在的规则')])
        c.record_rule_catalog_diagnostics(p,parsed)
        self.assertEqual(len(parsed['details']),1);self.assertEqual(parsed['details'][0]['rule'],w.RULE)
        self.assertEqual(p['_sourceDiagnostics']['ruleCatalog']['unknownRuleIds'],['W99'])

    def test_correct_text_empty_is_complete(self):
        for text in ('现调整为特定比例，具体佣金金额双方通过邮件确定。','由工程技术部部长负责审核。','生产线完成总装装配后交付。'):
            state=w.judge(c.review_source_snapshot(payload(text)),lambda p,s:reply(p,False),9000)
            self.assertTrue(state['complete']);self.assertEqual(state['details'],[])

    def test_bad_json_or_incomplete_coverage_never_clean(self):
        for raw in ('{}','{"checkedWindowIds":[],"details":[]}','not JSON'):
            state=w.judge(c.review_source_snapshot(payload()),lambda *args:raw,9000)
            self.assertFalse(state['complete']);self.assertEqual(state['details'],[])

    def test_unchecked_budget_stays_visible_after_projection(self):
        p=payload();r=dict(parseSuccess=True,details=[])
        with patch.object(c,'configured_deap_ai_max_input_chars',return_value=10),patch.object(c,'call_dingtalk_ai') as call:
            c.run_typo_review(p,r)
        call.assert_not_called();c.refresh_parsed_review_counts(r);c.apply_issue_group_presentation(r)
        self.assertEqual(r['reviewConclusion'],'待确认');self.assertIn('文字审查未完成',r['riskSummary'])

    def test_source_drift_rejected(self):
        p=payload();r=dict(details=[])
        def changed(prompt,**kw):
            raw=reply(prompt);p['bodyText']='已改变的原文。';return raw
        with patch.object(c,'call_dingtalk_ai',side_effect=changed),self.assertRaises(c.ReviewError):
            c.run_typo_review(p,r)

    def test_non_authored_text_never_enters_prompt(self):
        p=payload();p.update(summary='摘要比列',companyName='系统抬头比列',history='历史比列')
        prompts=[]
        def answer(text,suffix):prompts.append(text);return reply(text)
        w.judge(c.review_source_snapshot(p),answer,9000)
        for excluded in ('摘要比列','系统抬头比列','历史比列'):self.assertNotIn(excluded,prompts[0])

    def test_original_source_unchanged(self):
        p=payload();before=copy.deepcopy(p)
        with patch.object(c,'call_dingtalk_ai',side_effect=lambda text,**kw:reply(text)):
            c.run_typo_review(p,dict(details=[]))
        self.assertTrue(all(p[k]==v for k,v in before.items()))

    def test_invented_snippet_correction_or_occurrence_rejected(self):
        snap=c.review_source_snapshot(payload());batch=w.windows(snap);data=json.loads(reply(w.prompt(batch,*w.rule_context())))
        for change in ({'originalSnippet':'不存在于原文中的句子。'},{'occurrence':2},{'occurrence':True},
                       {'typo':'不存在'},{'replacement':'比列'},{'riskLevel':'蓝色提示'},{'windowId':'999'}):
            bad=copy.deepcopy(data);bad['details'][0].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):w.parse(json.dumps(bad),batch,snap)

    def test_window_coverage_and_overlap(self):
        snap=c.review_source_snapshot(payload('甲乙丙丁。'*3000));windows=w.windows(snap)
        body=[x for x in windows if x['sourceId']=='body'];covered=set()
        for item in body:covered.update(range(item['start'],item['start']+len(item['text'])))
        self.assertEqual(covered,set(range(len(snap['records'][1]['text']))))

    def test_numeric_window_ids_without_coercing_bool_or_float(self):
        snap=c.review_source_snapshot(payload());batch=w.windows(snap)
        data=json.loads(reply(w.prompt(batch,*w.rule_context())))
        data['checkedWindowIds']=[int(x) for x in data['checkedWindowIds']]
        data['details'][0]['windowId']=2
        self.assertEqual(len(w.parse(json.dumps(data),batch,snap)),1)
        for value in (True,1.0,{},None):
            bad=copy.deepcopy(data);bad['checkedWindowIds'][0]=value
            with self.subTest(value=value),self.assertRaises(ValueError):w.parse(json.dumps(bad),batch,snap)

    def test_w5_name_canonicalized_before_quality_identity(self):
        row=dict(rule='W5 文字校对规范',issueTitle='文字错误',description='同一规则名称变体')
        self.assertEqual(c.normalizeReviewDetails([row])[0]['rule'],w.RULE)

    def test_same_main_and_specialist_finding_deduplicated(self):
        p=payload();snap=c.review_source_snapshot(p);batch=w.windows(snap)
        item=w.parse(reply(w.prompt(batch,*w.rule_context())),batch,snap)[0];r=dict(details=[item])
        with patch.object(c,'call_dingtalk_ai',side_effect=lambda text,**kw:reply(text)):
            c.run_typo_review(p,r)
        self.assertEqual(len(r['details']),1)

    def test_structured_rejection_ignores_quoted_uncertainty_words(self):
        batch=[dict(id='a',detail={})]
        reason='规则要求出现具体金额且无法判断税务属性；原文无具体金额，不满足触发条件。'
        raw=json.dumps(dict(verdicts=[dict(id='a',decision='not_applicable',reasonCode='candidate_disproved',reason=reason)]))
        self.assertEqual(q.decisions(raw,batch)['a']['decision'],'not_applicable')

    def test_missing_or_conflicting_reason_code_fail_closed(self):
        for code in (None,'insufficient_evidence','rule_mapping_conflict','defect_confirmed','unknown'):
            raw=json.dumps(dict(verdicts=[dict(id='a',decision='not_applicable',reasonCode=code,reason='说明。')]))
            self.assertEqual(q.decisions(raw,[dict(id='a',detail={})])['a']['decision'],'uncertain')

    def test_confirmed_with_uncertainty_code_stays_pending(self):
        raw=json.dumps(dict(verdicts=[dict(id='a',decision='confirmed',reasonCode='insufficient_evidence',reason='缺上下文。')]))
        self.assertEqual(q.decisions(raw,[dict(id='a',detail={})])['a']['decision'],'uncertain')

    def test_raw_historical_response_not_retroactively_reinterpreted(self):
        root=BASE.parents[4]
        evidence=json.loads((root/'project/.cache/openyida/qs2105-first-review-diagnosis-2026-10-21/platform-model-excerpts.json').read_text(encoding='utf-8'))
        batch=[evidence['candidate']]
        raw=json.dumps(dict(verdicts=[dict(id=batch[0]['id'],decision='not_applicable',reason='无具体金额，规则中无法判断税务属性的触发条件不成立。')]))
        self.assertEqual(q.decisions(raw,batch)[batch[0]['id']]['decision'],'uncertain')

    def test_invalid_repeated_ids_fail_closed(self):
        entry=dict(id='a',decision='not_applicable',reasonCode='candidate_disproved',reason='说明')
        self.assertEqual(q.decisions(json.dumps(dict(verdicts=[entry,entry])),[dict(id='a',detail={})]),{})

    def test_w5_consistency_prompt_carries_complete_rule(self):
        self.assertIn(w.rule_context()[0],q.prompt('通报',[dict(id='a',detail={'rule':w.RULE})]))

    def test_combined_pipeline_recovers_main_miss_without_writes(self):
        p=payload('现调整为特定比列，请按后续方案执行。')
        p['_typoReviewState']={'complete':True,'details':[]}
        def answer(text,**kw):
            return reply(text) if 'document_windows' in text else quality(text)
        with patch.object(c,'_run_ai_review_pipeline_base',return_value={'parseSuccess':True,'details':[]}),patch.object(c,'call_dingtalk_ai',side_effect=answer) as model:
            result=c.run_ai_review_pipeline(p)
        self.assertEqual(model.call_count,2)
        self.assertEqual(result['yellowCount'],1);self.assertEqual(result['redCount'],0)
        self.assertEqual(result['detailQualityPendingCount'],0)
        self.assertFalse(result['typoReviewIncomplete'])
        self.assertEqual(result['details'][0]['rule'],w.RULE)
        self.assertEqual(c.decide_route(result['redCount'],result['reviewConclusion']),'pass_to_review')

    def test_confirmed_missing_reason_code_does_not_pass(self):
        raw=json.dumps(dict(verdicts=[dict(id='a',decision='confirmed',reason='确有错误。',detail={})]))
        self.assertEqual(q.decisions(raw,[dict(id='a',detail={})])['a']['decision'],'uncertain')

if __name__=='__main__':unittest.main()
