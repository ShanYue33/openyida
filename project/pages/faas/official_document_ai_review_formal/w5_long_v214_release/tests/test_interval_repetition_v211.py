"""Controlled adjudication only. No network, production state, or form writes."""
import copy
import json
import unittest
from unittest.mock import patch

import interval_repetition as ir
import omission_review
import review_core as c
import text_claims


def document(text, **kw):
    p = dict(mode='trial', documentTitle='测试安排', documentType='通报',
             bodyText=c.rich_text_to_plain_text(text), _bodyRichText=text, attachmentTitles=[])
    p.update(kw)
    return p


def batch(prompt):
    return json.loads(prompt.splitlines()[-1])


def row(item, vote='error', **extra):
    answer = dict(id=item['id'], decision=vote,
                  roles={'error':'same','valid':'distinct','uncertain':'unclear'}[vote],
                  dropFirst='preserves', dropSecond='preserves',
                  reason='两处承担同一次动作的修饰作用。' if vote=='error' else '分别指向不同的对象。')
    answer.update(extra)
    return answer


def response(prompt,*args,**kw):
    return json.dumps(dict(checks=[row(item) for item in batch(prompt)]),ensure_ascii=False)


def inspect(p,answer=response, budget=18000, hints=()):
    return ir.judge(c.review_source_snapshot(p),c.source_document_blocks(p),hints,answer,budget)


def report(text,answer=response,details=None,**kw):
    p = document(text,**kw)
    result = dict(parseSuccess=True,details=list(details or []))
    with patch.object(c,'call_dingtalk_ai',side_effect=answer):
        c.run_interval_review(p,result,'unit')
        c.apply_final_source_boundary(p,result)
    return p,result


def allegation(text,rule='W3',**kw):
    d=dict(issueTitle='用词重复',rule=rule,location='正文',originalSnippet=text,
           riskLevel='红色风险',description='“再次”重复使用。',suggestion='删去一处“再次”。',
           handleType='修改后再提交')
    return dict(d,**kw)


class IntervalReview(unittest.TestCase):
    def test_copies_at_distinct_sites_and_idempotence(self):
        s='请再次按清单再次核实。'
        p,result=report(s+'\n'+s)
        self.assertEqual(result['yellowCount'],2,result)
        self.assertEqual(result['redCount'],0)
        self.assertFalse(result['repeatedTextIncomplete'])
        self.assertEqual(result['detailQualityPendingCount'],0)
        self.assertEqual([x['location'] for x in result['details']],['正文第1行第2、7字','正文第2行第2、7字'])
        before=copy.deepcopy(result['details'])
        c.apply_final_source_boundary(p,result)
        self.assertEqual(result['details'],before)
        self.assertEqual(len(c.apply_issue_group_presentation(result)),2)
        self.assertEqual(result['yellowCount'],1)
        self.assertIn('2处',result['details'][0]['issueTitle'])
        self.assertEqual(len(c.issue_grouping.atoms(result['details'])),2)

    def test_three_sources_only(self):
        p,r=report('正文正常。',documentTitle='请近期按制度近期上报',
                   attachmentTitles=['请及时按要求及时补件.pdf'],summary='先再次与人员再次核实',
                   companyName='先再次与人员再次核实',history='先再次与人员再次核实')
        rows=p['_sourceDiagnostics']['intervalRepetition']['positions']
        self.assertEqual([x['sourceId'] for x in rows],['title','attachment:1'])
        self.assertEqual(r['yellowCount'],2)

    def test_never_join_paragraphs_cells_or_clauses(self):
        s=('<p>负责检查</p><p>并负责记录</p><table><tr><td>计划完成</td><td>实际完成</td>'
           '<td>请马上按计划马上调度<table><tr><td>责任单位</td><td>实施单位</td></tr></table></td>'
           '</tr></table><p>先检查设备，再检查工装。</p>')
        p=document(s)
        state=inspect(p)
        self.assertTrue(state['mappingComplete'])
        self.assertEqual([x['token'] for x in state['candidates']],['马上'])
        self.assertIn('表格',state['candidates'][0]['location'])
        self.assertIn('第3列',state['candidates'][0]['location'])
        self.assertNotIn('单位',state['candidates'][0]['context'])

    def test_maximal_pair_has_no_nested_duplicate_or_adjacent_owner(self):
        s='请尽快完成本次尽快完成盘点'
        self.assertEqual(list(ir.pairs(s,16)),[(1,7,'尽快完成')])
        self.assertEqual(list(ir.pairs('材料材料材料',16)),[])
        self.assertEqual(inspect(document('工作已经结结束。'))['calls'],0)

    def test_no_hint_invents_a_span_and_wider_literal_hint_can_recall(self):
        s='请再次根据本次专题会审议通过的具体实施办法逐条再次核实。'
        p=document(s)
        self.assertEqual(inspect(p)['calls'],0)
        self.assertEqual(inspect(p,hints=[allegation(s+'改')])['calls'],0)
        state=inspect(p,hints=[allegation(s)])
        self.assertEqual([i['token'] for i in state['candidates']],['再次'])
        self.assertTrue(state['candidates'][0]['hinted'])

    def test_exact_server_variants_never_truncate_a_pair(self):
        text='前文'*83+'请随即按规程随即操作'+'后续'*90
        p=document(text)
        state=inspect(p)
        cand=next(x for x in state['candidates'] if x['token']=='随即')
        self.assertTrue(cand['clipped'])
        self.assertEqual(cand['context'].count('随即'),2)
        self.assertLessEqual(len(cand['context']),60)
        original=ir.variants(cand)
        self.assertIn('请按规程随即操作',original['withoutFirst'])
        self.assertIn('请随即按规程操作',original['withoutSecond'])
        self.assertIn(cand['context'],text)
        self.assertEqual(cand['starts'],[text.index('随即'),text.rindex('随即')])

    def test_different_fix_choices_same_defect_one_manual_warning(self):
        def answer(prompt,request_id='',**_):
            first='first-' in request_id
            return json.dumps(dict(checks=[row(batch(prompt)[0],
                dropFirst='preserves' if first else 'unclear',
                dropSecond='unclear' if first else 'preserves')]))
        p,r=report('请重新在面板上重新设置参数。',answer)
        self.assertEqual((r['yellowCount'],r['redCount']),(1,0))
        d=r['details'][0]
        self.assertEqual(d['handleType'],'人工确认')
        self.assertTrue(d['rule'].startswith('W5'))
        self.assertIn('核实',d['suggestion'])
        self.assertNotIn('删除',d['suggestion'])
        self.assertNotIn('重心',json.dumps(d,ensure_ascii=False))
        self.assertEqual(p['_sourceDiagnostics']['intervalRepetition']['calls'],2)

    def test_distinct_roles_and_both_corrections_available(self):
        def valid(prompt,**kw):
            return json.dumps(dict(checks=[row(x,'valid') for x in batch(prompt)]))
        p,r=report('实际完成工作量与计划完成工作量一致。',valid)
        self.assertEqual(r['details'],[])
        self.assertFalse(r['repeatedTextIncomplete'])
        self.assertEqual(p['_sourceDiagnostics']['intervalRepetition']['calls'],1)

    def test_disagree_not_pass_even_with_zero_details(self):
        def disagree(prompt,request_id='',**_):
            return json.dumps(dict(checks=[row(x,'valid' if 'verify' in request_id else 'error') for x in batch(prompt)]))
        p,r=report('请迅速按计划迅速执行。',disagree)
        self.assertEqual(r['reviewConclusion'],'待确认')
        self.assertEqual(r['details'],[])
        self.assertEqual(r['repeatedTextPendingCount'],1)
        self.assertIn('两次判断不一致',r['riskSummary'])
        status=c.durable_review_check_status(p,r)['intervalRepetition']
        self.assertEqual(status['positions'][0]['reasonCode'],'review_disagreement')
        self.assertNotIn('迅速',json.dumps(status,ensure_ascii=False))

    def test_cross_rule_alias_is_canonical_only_once(self):
        s='请再次按清单再次核实。'
        details=[allegation(s,rule) for rule in ('W3','W5','K4')]
        p,r=report(s,details=details)
        self.assertEqual((r['yellowCount'],r['redCount'],r['detailQualityPendingCount']),(1,0,0))
        self.assertEqual(r['details'][0]['issueTitle'],ir.ISSUE)
        self.assertEqual(len(p['_detailQualityState']['rejected']),3)

    def test_exact_delete_aliases_leave_an_independent_typo_between_copies(self):
        text='请再次按明细清单检杳后再次填报。'
        p=document(text)
        snap=c.review_source_snapshot(p)
        items,votes=ir.verified(inspect(p),snap)
        original=allegation(text,description='“再次”重复，另有错别字。')
        self.assertFalse(ir.pure_alias(original,items))
        claim=dict(kind='other',sourceId='body',exactQuote=text,occurrence=1,issueTitle='文字存在错别字',
                   description='“检杳”的动作用字错误。',suggestion='将“检杳”改为“检查”。')
        corrected=text.replace('杳','查')
        changes=[dict(claim,replacement=text.replace('再次','',1)),
                 dict(claim,replacement=text[:text.rindex('再次')]+text[text.rindex('再次')+2:])]
        self.assertTrue(all(text_claims.covered_changes(d,snap,items,votes,[]) for d in changes))
        self.assertFalse(text_claims.covered_changes(dict(claim,replacement=corrected),snap,items,votes,[]))
        raw=json.dumps({'verdicts':[dict(id='x',complete=True,claims=changes+[dict(claim,replacement=corrected)])]})
        out=text_claims.decisions(raw,[dict(id='x',detail=original)],snap,items,votes,[])
        self.assertEqual(len(out['x']),1)
        self.assertIn('检杳',out['x'][0]['description'])

    def test_unknown_duplicate_and_missing_ids_never_approve(self):
        state=inspect(document('请及时按要求及时提交。'))
        items=state['candidates']
        invalid=[{}, {'checks':[]}, {'checks':[row({'id':'x'})]}, {'checks':[row({'id':'P1'})]*2},
                 {'checks':[row({'id':'P1'},roles='distinct')]}, {'checks':[dict(id='P1',decision='error')]}]
        for d in invalid:
            with self.subTest(d=d):
                ok,errors=ir.parse(json.dumps(d),items)
                self.assertFalse(ok)
                self.assertEqual(len(errors),1)

    def test_only_invalid_pair_is_retried(self):
        calls=[]
        def answer(prompt,suffix):
            items=batch(prompt)
            calls.append([x['unit'] for x in items])
            if len(calls)==1:items=items[:1]
            return json.dumps({'checks':[row(x,'valid') for x in items]})
        state=inspect(document('请近期按规定近期核对。请再次按清单再次填报。'),answer)
        self.assertEqual(calls,[['近期','再次'],['再次']])
        self.assertTrue(state['complete'])

    def test_call_failure_is_limited_and_has_no_raw_exception(self):
        def boom(*a,**k):raise TimeoutError('private content')
        p,r=report('请及时按要求及时提交。',boom)
        self.assertIn('调用失败',r['riskSummary'])
        self.assertEqual(r['reviewConclusion'],'待确认')
        status=c.durable_review_check_status(p,r)
        self.assertEqual(status['intervalRepetition']['calls'],2)
        self.assertNotIn('private content',str(status))

    def test_source_tampering_and_mapping_failure(self):
        p=document('请尽快按要求尽快办理。')
        state=inspect(p)
        snap=c.review_source_snapshot(p)
        self.assertEqual(ir.findings(state,dict(snap,sha256='stale')),[])
        state['candidates'][0]['starts'][0]+=1
        self.assertEqual(ir.findings(state,snap),[])
        structure=dict(c.source_document_blocks(p),complete=False)
        state=ir.judge(snap,structure,[],response,20000)
        self.assertFalse(state['complete'])
        self.assertEqual(state['calls'],0)

    def test_fail_closed_at_budget_limit(self):
        p=document('请再次按计划再次巡检。')
        state=inspect(p,budget=10)
        self.assertEqual(state['calls'],0)
        self.assertFalse(state['complete'])
        with patch.object(ir,'MAX_PAIRS',1):
            state=inspect(document('请再次按计划再次巡检。\n请务必在今天务必到场。'))
        self.assertTrue(state['truncated'])
        self.assertFalse(state['complete'])
        self.assertEqual(len(state['candidates']),1)

    def test_omission_retry_one_by_one_has_no_phantom_coverage(self):
        p=document('第一段。第二段。第三段。')
        seen=[]
        def answer(prompt,suffix):
            ids=[s['id'] for s in batch(prompt)['sentences']]
            seen.append(ids)
            if len(ids)>1:
                ids=[i for i in ids if i not in ('2','3')]
            elif ids==['3']:
                raise TimeoutError()
            return json.dumps(dict(checkedSentenceIds=ids,candidates=[]))
        state=omission_review.judge(c.review_source_snapshot(p),c.source_document_blocks(p),answer,15000)
        self.assertEqual(seen,[['1','2','3','4'],['2','3'],['2'],['3']])
        self.assertEqual(state['checkedSentenceIds'],['1','2','4'])
        self.assertEqual(state['uncheckedSentenceIds'],['3'])
        self.assertEqual(state['uncheckedPositions'][0]['reasonCode'],'model_call_failed')
        self.assertIn('model_call_failed',state['incompleteReasons'])
        self.assertNotIn('model_response_invalid',state['incompleteReasons'])
        self.assertFalse(state['complete'])

    def test_durable_coverage_has_explicit_totals(self):
        omission=dict(complete=False,sentenceCount=241,checkedSentenceIds=list(map(str,range(1,240))),
                      uncheckedSentenceIds=['240','241'])
        p={'_sourceDiagnostics':{'omissionReview':omission}}
        r=c.durable_review_check_status(p,{'typoReviewIncomplete':True})['w5Omission']
        self.assertEqual((len(r['checkedSentenceIds']),r['checkedCount'],r['uncheckedCount']),(30,239,2))
        self.assertTrue(r['checkedListTruncated'])
        self.assertEqual(r['uncheckedSentenceIds'],['240','241'])

    def test_three_copies_are_one_defect_not_three_edges(self):
        text='请再次依规再次按计划再次检查。'
        p,result=report(text)
        self.assertEqual(result['yellowCount'],1)
        self.assertEqual(result['details'][0]['sourceRef']['starts'],[1,5,10])
        self.assertIn('第2、6、11字',result['details'][0]['location'])

    def test_competing_same_site_is_checked_but_other_spelling_survives(self):
        text='请重新按时重新设置。'
        p=document(text)
        snap=c.review_source_snapshot(p)
        for choice in ('repeat','spelling','uncertain','invalid'):
            with self.subTest(choice=choice):
                state=inspect(p)
                ref=state['candidates'][0]['sourceRef']
                edits={'same':dict(sourceRef=dict(ref,start=2,end=3),replacement='心'),
                       'other':dict(sourceRef=dict(ref,start=4,end=5),replacement='实')}
                calls=[]
                def choose(prompt,suffix):
                    data=json.loads(prompt.splitlines()[-1])
                    calls.append(data['spelling'])
                    return json.dumps(dict(choice=choice,reason='构造同一原文位置的竞争解释。'))
                suppressed=ir.compare_spelling(state,snap,edits,choose,18000)
                self.assertEqual(calls,['请重心按时重新设置。'])
                self.assertNotIn('other',suppressed)
                self.assertEqual('same' in suppressed,choice!='spelling')
                self.assertEqual(bool(ir.findings(state,snap)),choice=='repeat')
                self.assertEqual(state['complete'],choice in ('repeat','spelling'))

    def test_partial_pending_repetition_does_not_erase_independent_typo(self):
        text='请再次按清单再次检杳。'
        p=document(text)
        snap=c.review_source_snapshot(p)
        state=inspect(p,lambda *a:'{}')
        items,verdicts=ir.verified(state,snap)
        self.assertFalse(verdicts)
        claims=[dict(kind='repetition',candidateId=items[0]['id']),
                dict(kind='other',sourceId='body',occurrence=1,exactQuote=text,
                     replacement=text.replace('杳','查'),issueTitle='文字存在错别字',
                     description='“检杳”动作用字不准确。',suggestion='将“检杳”改为“检查”。')]
        original=allegation(text,rule='W5',description='重复用词和独立错字。')
        raw=json.dumps(dict(verdicts=[dict(id='x',complete=True,claims=claims)]))
        resolved=text_claims.decisions(raw,[dict(id='x',detail=original)],snap,items,verdicts,[])
        self.assertEqual(len(resolved['x']),1)
        self.assertIn('检杳',resolved['x'][0]['description'])
        self.assertEqual(c.unresolved_repetition_dependencies(original,items,verdicts,snap),[items[0]['id']])
        self.assertEqual(text_claims.decisions(raw,[dict(id='x',detail=allegation('另一个句子'))],snap,items,verdicts,[]),{})

    def test_unmapped_or_unchecked_old_warn_is_not_silently_closed(self):
        text='请再次按清单再次核对。'
        p,r=report(text)
        f=c.REVIEW_RECORD_FIELDS
        old=c.build_record_detail_rows(r['details'],f)
        self.assertEqual(c.unmatched_repeated_text_history(old,[],f,document('其他正文。')),set())
        p['_intervalRepeatState']=inspect(p,lambda *a:'{}')
        self.assertEqual(c.unmatched_repeated_text_history(old,[],f,p),set())
        p,r=report('请按清单核对。')
        self.assertEqual(c.unmatched_repeated_text_history(old,[],f,p),{0})

    def test_review_rejects_changed_source(self):
        p=document('请再次按清单再次核对。')
        parsed=dict(details=[])
        def mutate(prompt,**kw):
            p.update(bodyText='变更后的正文。',_bodyRichText='变更后的正文。')
            return response(prompt)
        with patch.object(c,'call_dingtalk_ai',mutate),self.assertRaises(c.ReviewError):
            c.run_interval_review(p,parsed)

    def test_structured_deletion_does_not_require_a_dictionary_substitution(self):
        text='请务必按规定务必检查。'
        p=document(text)
        snap=c.review_source_snapshot(p)
        state=inspect(p)
        ref=dict(state['candidates'][0]['sourceRef'],start=0,end=len(text))
        proposal=allegation(text,rule='W5',issueTitle='文字存在错别字',description='副词多写了一处。',
            suggestion='建议核对并删除“务必”。',sourceRef=ref,
            _w5Edit=dict(sourceId='body',start=1,typo='务必',replacement=''))
        p['_typoReviewState']=dict(details=[proposal])
        parsed={'details':[proposal]}
        with patch.object(c,'call_dingtalk_ai',side_effect=response):
            c.run_interval_review(p,parsed)
        c.apply_final_source_boundary(p,parsed)
        self.assertEqual((parsed['yellowCount'],parsed['detailQualityPendingCount']),(1,0))
        self.assertTrue(p['_intervalRepeatState']['scopedDeletes'])
        revised=dict(proposal,_w5Edit=dict(proposal['_w5Edit'],replacement='其他'))
        self.assertFalse(ir.scoped_deletions(state['candidates'],snap,[proposal,revised]))
        stale=dict(proposal,sourceRef=dict(ref,snapshotSha256='other'))
        self.assertFalse(ir.scoped_deletions(state['candidates'],snap,[stale]))

    def test_two_independent_literal_anchors_can_disprove_a_repeat(self):
        def compare(prompt,suffix):
            if suffix.startswith('roles-'):
                return json.dumps(dict(choice='distinct',firstPhrase='年度预算',secondPhrase='年度决算',
                                       reason='分别限定预算与决算，属于不同文件。'))
            return json.dumps(dict(checks=[row(batch(prompt)[0],'valid' if 'verify' in suffix else 'error')]))
        p=document('年度预算和年度决算都应报告。')
        state=inspect(p,compare)
        snap=c.review_source_snapshot(p)
        self.assertEqual(state['calls'],3)
        self.assertTrue(state['complete'])
        self.assertFalse(ir.findings(state,snap))
        self.assertEqual(ir.diagnostics(state,snap)['normalCount'],1)
        proof=next(iter(state['assessments'].values()))['distinctEvidence']
        for invalid in ['年度', '年度预算', '年度报告','年度预算和年度决算']:
            proof['secondPhrase']=invalid
            self.assertFalse(ir.diagnostics(state,snap)['complete'])

    def test_disagreement_cannot_be_upgraded_by_unanchored_vote(self):
        def compare(prompt,suffix):
            if suffix.startswith('roles-'):
                return json.dumps(dict(choice='error',firstPhrase='年度预算',secondPhrase='年度决算',
                                       reason='第三次判断未经共同确认。'))
            return json.dumps(dict(checks=[row(batch(prompt)[0],'valid' if 'verify' in suffix else 'error')]))
        p=document('年度预算和年度决算都应报告。')
        state=inspect(p,compare)
        self.assertFalse(state['complete'])
        self.assertFalse(ir.findings(state,c.review_source_snapshot(p)))

    def join_fixture(self,uncertain=False, token='应',at=2, also=False):
        p=document('一供供方负责检查设备。')
        snap=c.review_source_snapshot(p)
        candidates,mapped=c.repeated_text_candidates(p)
        self.assertTrue(mapped)
        it=next(x for x in candidates if x['token']=='供供')
        roles=[dict(role='meaningful',phrase=s,meaning='各自承担独立名词作用') for s in ('一供','供方')]
        check=dict(variantId='original',unitUses=roles,acceptable=True,meaningPreserved=True,reason='分别表示资格和主体。')
        proof=c.repetition_semantics.normalize_original(dict(variantChecks=[check]),it)
        p['_repeatedTextState']=dict(version=c.repetition_semantics.VERSION,sha256=snap['sha256'],complete=True,
            assessments={it['id']:dict(first=proof,decision='valid')})
        result=dict(details=[],parseSuccess=True)
        def answer(prompt,suffix):
            obj=batch(prompt)
            if 'sentences' in obj:
                ss=obj['sentences']
                s=next(s for s in ss if s['text'].startswith('一供'))
                points=[(at,token)]+([(7,'并')] if also else [])
                return json.dumps(dict(checkedSentenceIds=[x['id'] for x in ss],candidates=[
                    dict(sentenceId=s['id'],exactQuote=s['text'],occurrence=1,insertionIndex=i,
                         insertText=txt,reason='模拟原始模型提出的补字方案') for i,txt in points]))
            return json.dumps(dict(decision='uncertain' if uncertain else 'confirmed',reason='独立补字模拟，仅用于测试路由。'))
        with patch.object(c.typo_review,'judge',return_value=dict(complete=True,details=[])),\
              patch.object(c,'call_dingtalk_ai',side_effect=lambda prompt,**kw:answer(prompt,kw['request_id'])):
            c.run_typo_review(p,result,'mock')
        return p,result

    def join_compare(self,p,result,vote,**extra):
        def answer(prompt,**kw):
            obj=batch(prompt)
            self.assertIn('-w5-join-',kw['request_id'])
            if vote=='timeout':raise TimeoutError('sensitive failure')
            r=dict(choice=vote,originalSpan=obj['originalSpan'],revisedSpan=obj['revisedSpan'],
                   reason='两处原文独立成词，逐字核对补后表达。')
            return json.dumps(dict(r,**extra))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer) as model:
            c.resolve_join_insertions(p,result,'mock')
            c.resolve_join_insertions(p,result,'mock')
        return model.call_count

    def test_competing_insertion_resolved_at_the_exact_site_only(self):
        p,r=self.join_fixture(also=True)
        self.assertEqual(len(r['details']),2)
        self.assertEqual(self.join_compare(p,r,'intact'),1)
        self.assertEqual(len(r['details']),1)
        self.assertIn('并',r['details'][0]['suggestion'])
        self.assertFalse(r['typoReviewIncomplete'])
        d=c.durable_review_check_status(p,r)['w5Omission']
        self.assertEqual(d['joinChecks'][0]['status'],'intact')
        self.assertNotIn('一供',json.dumps(d,ensure_ascii=False))

    def test_uncertain_insert_can_be_disproved_but_never_promoted(self):
        for decision,inc in [('intact',False),('required',True),('uncertain',True)]:
            p,r=self.join_fixture(True,'级',1)
            self.assertTrue(r['typoReviewIncomplete'])
            self.assertEqual(self.join_compare(p,r,decision),1)
            self.assertEqual(r['typoReviewIncomplete'],inc)
            self.assertFalse(r['details'])

    def test_join_with_unresolved_evidence_or_invalid_text_cannot_pass(self):
        for vote,extra,code in [('timeout',{},'model_call_failed'),('required',{'revisedSpan':'篡改'},'model_response_invalid'),
                                ('uncertain',{},'evidence_insufficient')]:
            p,r=self.join_fixture()
            self.assertEqual(self.join_compare(p,r,vote,**extra),1)
            self.assertTrue(r['typoReviewIncomplete'])
            self.assertFalse(r['details'])
            self.assertIn(code,r['omissionIncompleteReasons'])

    def test_confirmed_join_insertion_retained_and_outside_site_untouched(self):
        p,r=self.join_fixture()
        self.assertEqual(self.join_compare(p,r,'required'),1)
        self.assertEqual(len(r['details']),1)
        self.assertFalse(r['typoReviewIncomplete'])
        p,r=self.join_fixture(at=4)
        self.assertEqual(self.join_compare(p,r,'intact'),0)
        self.assertEqual(len(r['details']),1)

    def test_join_cannot_consume_a_different_snapshot_or_unchecked_sentence(self):
        p,r=self.join_fixture()
        p['_repeatedTextState']['sha256']='old'
        self.assertEqual(self.join_compare(p,r,'intact'),0)
        self.assertEqual(len(r['details']),1)
        p,r=self.join_fixture(True)
        o=p['_sourceDiagnostics']['omissionReview']
        o['uncheckedSentenceIds']=['2']
        o['incompleteReasons'].append('sentence_coverage_incomplete')
        self.join_compare(p,r,'intact')
        self.assertTrue(r['typoReviewIncomplete'])
        self.assertEqual(r['omissionIncompleteReasons'],['sentence_coverage_incomplete'])

    def test_only_explicit_current_state_can_generate_results(self):
        p=document('请再次按计划再次核对。')
        p['_intervalRepeatState']=inspect(p)
        p['_intervalHints']=[allegation('伪造引文')]
        def first(payload,*args):
            self.assertNotIn('_intervalRepeatState',payload)
            self.assertNotIn('_intervalHints',payload)
            raise RuntimeError('before any model call')
        with patch.object(c,'_run_ai_review_pipeline_base',side_effect=first),self.assertRaises(RuntimeError):
            c.run_ai_review_pipeline(p,'no-model')


if __name__=='__main__':
    unittest.main()
