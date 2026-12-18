import json,unittest
from unittest.mock import patch
import review_core as c
import typo_review as w
import repetition_semantics as s
import detail_quality as q
import text_evidence as e
import semantic_fixture as sf

def payload(body):
    return dict(mode='trial',documentType='报告',documentTitle='验收报告',bodyText=body,attachmentTitles=[])

class RecoveryTests(unittest.TestCase):
    def test_error_then_normal_uses_same_source_reading_conflict_check(self):
        item=c.repeated_text_candidates(payload('产品交付付20%，后续验收付80%。'))[0][0]
        calls=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];calls.append(suffix)
            row=sf.model_row(data,'error' if suffix=='semantic-1' else 'valid')
            if suffix!='semantic-1':
                for use,phrase in zip(row['variantChecks'][0]['unitUses'],['交付','付']):use.update(phrase=phrase,meaning='独立语法功能')
            if suffix=='normal-confirm-1':
                self.assertEqual(data['semanticContext']['sourcePhrasesToParse'],['交付','付'])
                self.assertNotIn('独立语法功能',prompt)
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],model,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['verdicts'][item['id']],'valid')
        self.assertEqual(calls,['semantic-1','interpretation-1','normal-confirm-1'])

    def test_conflict_rechecks_source_words_without_previous_verdict_or_explanation(self):
        item=c.repeated_text_candidates(payload('产品交付付20%，后续验收付80%。'))[0][0]
        calls=[]
        def model(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1])[0];calls.append(suffix)
            row=sf.model_row(data,'error' if suffix=='interpretation-1' else 'valid')
            if suffix!='interpretation-1':
                for use,phrase in zip(row['variantChecks'][0]['unitUses'],['交付','付']):use.update(phrase=phrase,meaning='源语言功能'+phrase)
            if suffix=='source-conflict-1':
                self.assertEqual(data['semanticContext']['sourcePhrasesToParse'],['交付','付'])
                self.assertNotIn('源语言功能',prompt)
            return json.dumps({'repetitionChecks':[row]})
        state=s.judge([item],model,10000)
        self.assertTrue(state['complete']);self.assertEqual(state['verdicts'][item['id']],'valid')
        self.assertEqual(calls,['semantic-1','interpretation-1','source-conflict-1'])

    def test_name_candidate_uses_name_evidence_not_phonetic_dictionary(self):
        d=dict(issueTitle='文字存在错别字',rule='W5 错别字与文字准确性',riskLevel='黄色预警',description='人员姓名写法不一致。',suggestion='请核实。',originalSnippet='符合\n夏一峰',location='正文',handleType='人工确认')
        self.assertTrue(e.requires_name_evidence(d))
        p=payload('检查记录\n符合\n夏一峰\n'+'验收合格。'*700);snap=c.review_source_snapshot(p)
        full=q.document_context(snap,full=True);self.assertTrue(all(x['complete'] for x in full))
        with patch.object(q.phonetic_candidates,'alternatives',side_effect=AssertionError('Names do not use generic lexical alternatives')):
            prompt=q.prompt('报告',[dict(id='n',detail=d,sourceContexts=[])],full)
        self.assertEqual(json.loads(prompt.splitlines()[-1])['candidates'][0]['phoneticAlternatives'],[])
        self.assertLess(len(prompt),9000)

    def test_w5_recovers_incomplete_protocol_without_hiding_first_failure(self):
        snap=c.review_source_snapshot(payload('设备已完成调试。'))
        def call(text,suffix):
            if suffix=='1':return '{}'
            windows=json.loads(text.splitlines()[-1])['document_windows']
            return json.dumps(dict(checkedWindowIds=[x['id'] for x in windows],details=[]))
        r=w.judge(snap,call,12000)
        self.assertTrue(r['complete']);self.assertEqual(r['calls'],2)
        self.assertEqual(r['attempts'][0]['status'],'failed')
        self.assertEqual(r['checkedWindows'],r['windowCount'])

    def test_split_failed_batch_retains_other_windows_and_never_calls_it_complete(self):
        snap=c.review_source_snapshot(payload('设备已完成调试。'))
        def call(text,suffix):
            windows=json.loads(text.splitlines()[-1])['document_windows']
            if len(windows)>1 or windows[0]['sourceId']=='body':return '{}'
            return json.dumps(dict(checkedWindowIds=[x['id'] for x in windows],details=[]))
        r=w.judge(snap,call,12000)
        self.assertFalse(r['complete']);self.assertEqual(r['checkedWindows'],1)
        self.assertEqual(r['checkedWindowIds'],['1']);self.assertEqual(r['details'],[])
        self.assertIn('unresolved_window:2',r['failures'])

    def test_transport_failure_is_not_multiplied_by_window_split(self):
        with patch.object(w,'rule_context',wraps=w.rule_context):
            call=lambda *a:(_ for _ in ()).throw(PermissionError())
            r=w.judge(c.review_source_snapshot(payload('正常文字。')),call,12000)
        self.assertFalse(r['complete']);self.assertEqual(r['calls'],1)

    def test_short_window_evidence_still_exactly_source_bound(self):
        snap=c.review_source_snapshot(payload('比列'));batch=w.windows(snap)
        raw=dict(checkedWindowIds=[x['id'] for x in batch],details=[dict(windowId='2',originalSnippet='比列',occurrence=1,typo='比列',replacement='比例',riskLevel='黄色预警',description='需核对词形。')])
        self.assertEqual(len(w.parse(json.dumps(raw),batch,snap)),1)
        raw['details'][0]['originalSnippet']='比例'
        with self.assertRaises(ValueError):w.parse(json.dumps(raw),batch,snap)

    def test_complete_json_with_lost_details_is_retried(self):
        bad=json.dumps(dict(details=[dict(issueTitle='问题',riskLevel='无效',description='说明')],yellowCount=1,reviewConclusion='待确认'))
        good=json.dumps(dict(details=[],yellowCount=0,reviewConclusion='通过'))
        with patch.object(c,'call_dingtalk_ai',side_effect=[bad,good]) as call,patch.object(c,'configured_deap_ai_parse_attempts',return_value=2):
            _,r=c.call_and_parse_ai_review('待审原文',payload=payload('正常'))
        self.assertEqual(call.call_count,2);self.assertFalse(r['allDetailsDroppedWithRiskSignal'])
        self.assertTrue(r['formatRecoveryAttempts'][0]['detailFormatIncomplete'])

    def test_duplicate_specialist_edits_delegate_all_positions_not_unrelated_typos(self):
        text='一供供方已完成核对，工作已经结结束，另一项已经结结束，，请复核比列。'
        snap=c.review_source_snapshot(payload(text));batch=w.windows(snap)
        def entry(quote,typo,repl,occ=1):return dict(windowId='2',originalSnippet=quote,occurrence=occ,typo=typo,replacement=repl,riskLevel='黄色预警',description='候选。')
        data=dict(checkedWindowIds=[x['id'] for x in batch],details=[entry(text,'供供','供'),entry(text,'结结束','结束'),entry(text,'，，','，',2),entry('请复核比列。','比列','比例')])
        delegated=[];findings=w.parse(json.dumps(data),batch,snap,delegated)
        self.assertEqual(len(delegated),3);self.assertEqual(len(findings),1)
        self.assertEqual(findings[0]['_w5Edit']['typo'],'比列')
        self.assertFalse(w.specialist_deletion('请依照','请按照'))
        self.assertFalse(w.specialist_deletion('100','10'))
        data['details']=[entry('不存在供供原文','供供','供')]
        with self.assertRaises(ValueError):w.parse(json.dumps(data),batch,snap,[])

    def test_short_table_quote_expands_only_after_occurrence_is_verified(self):
        snap=c.review_source_snapshot(payload('项目一\n符合\n夏一峰\n项目二\n符合\n夏一峰\n结束'))
        batch=w.windows(snap)
        entry=dict(windowId='2',originalSnippet='符合\n夏一峰',occurrence=2,typo='峰',replacement='锋',riskLevel='黄色预警',description='人名写法待独立核实。')
        raw=dict(checkedWindowIds=[x['id'] for x in batch],details=[entry])
        result=w.parse(json.dumps(raw),batch,snap)[0]
        self.assertEqual(result['_w5Edit']['start'],snap['records'][1]['text'].rindex('峰'))
        ref=result['sourceRef'];self.assertEqual(snap['records'][1]['text'][ref['start']:ref['end']],result['originalSnippet'])
        self.assertGreaterEqual(len(result['originalSnippet']),8)
        entry['occurrence']=3
        with self.assertRaises(ValueError):w.parse(json.dumps(raw),batch,snap)

    def test_exhausted_format_recovery_is_not_pass(self):
        raw=json.dumps(dict(details=[],yellowCount=1,reviewConclusion='待确认'))
        with patch.object(c,'call_dingtalk_ai',return_value=raw),patch.object(c,'configured_deap_ai_parse_attempts',return_value=2):
            _,r=c.call_and_parse_ai_review('待审原文',payload=payload('正常'))
        self.assertTrue(r['allDetailsDroppedWithRiskSignal']);self.assertEqual(r['reviewConclusion'],'待确认')
        self.assertEqual(r['redCount'],0)

    def test_event_condition_context_is_general_and_all_targets_preserved(self):
        body='签约付30%，文件交付付30%，取证付30%，首年监督审核后付10%。工作已经结结束。'
        items,complete=c.repeated_text_candidates(payload(body));self.assertTrue(complete)
        payment=next(x for x in items if x['token']=='付付')
        self.assertIn('签约付30%',payment['originalSentence'])
        self.assertIn('文件交付付30%',s.original_prompt([payment]))
        self.assertIn(s.EVENT_CONTEXT_POLICY,s.prompt([payment],audit=True))
        self.assertNotIn('文件交付',s.EVENT_CONTEXT_POLICY)
        self.assertIn('结结',[x['token'] for x in items])
        self.assertEqual(s.comparison_variants(s.model_input_item(payment))[0]['joinReading'],['文件交付','付30%，'])

    def test_same_sentence_and_table_multiline_are_independent(self):
        p=payload('');p['_bodyRichText']='<table><tr><td>付款方式</td><td>办理情况</td></tr><tr><td>\n 文件交付付30%，验收完成付70%。 </td><td>经经理层确认，一供供方工作已经结结束。</td></tr></table>'
        p['bodyText']=c.rich_text_to_plain_text(p['_bodyRichText'])
        items,complete=c.repeated_text_candidates(p)
        self.assertTrue(complete);self.assertEqual(len({x['id'] for x in items}),4)
        self.assertEqual({x['token'] for x in items},{'付付','经经','供供','结结'})
        payment=next(x for x in items if x['token']=='付付')
        self.assertEqual(payment['semanticContext']['columnFirstNonemptyText'],'付款方式')
