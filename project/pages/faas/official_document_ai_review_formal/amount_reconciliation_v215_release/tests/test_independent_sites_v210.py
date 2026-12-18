import json
import unittest
from unittest.mock import patch
import review_core as core
import omission_review as o
import text_claims


class IndependentSites(unittest.TestCase):
    def setUp(self):
        self.payload=dict(documentTitle='设备事项', bodyText='申请购卖仪器。验收通过。')
        self.snapshot=core.review_source_snapshot(self.payload)
        self.blocks=core.source_document_blocks(self.payload)
        self.items=o.sentences(self.snapshot,self.blocks)[0]
        self.target=next(s for s in self.items if '仪器' in s['text'])
        self.ids=[s['id'] for s in self.items]
        self.row=dict(sentenceId=self.target['id'],exactQuote=self.target['text'],occurrence=1,
            insertionIndex=3,leftText='申请购',rightText='仪器。',insertText='买',reason='动作词用字错误')

    def test_wrong_protocol_is_only_a_proposal(self):
        raw=json.dumps(dict(checkedSentenceIds=self.ids,candidates=[self.row]))
        state=o.judge(self.snapshot,self.blocks,lambda *a:raw,20000)
        self.assertTrue(state['complete'])
        self.assertEqual(state['details'],[])
        self.assertEqual(state['redirectedEdits'][0]['removed'],'卖')
        with patch.object(o,'judge',return_value=state),patch.object(core.typo_review,'judge',return_value=dict(complete=True,details=[])):
            parsed=dict(details=[])
            core.run_typo_review(self.payload,parsed)
            _,q=core.detail_quality_state(self.payload)
            q['semanticAuditRequired']=True
            core.apply_detail_quality_gate(self.payload,parsed)
            self.assertFalse(parsed['details'])
            self.assertEqual(len(q['pending']),1)

    def test_retry_only_invalid_sentence(self):
        calls=[]
        def answer(prompt,suffix):
            ids=[s['id'] for s in json.loads(prompt.splitlines()[-1])['sentences']]
            calls.append(ids)
            return json.dumps(dict(checkedSentenceIds=ids,candidates=[dict(self.row,exactQuote='引文不在原文中')]))
        result=o.judge(self.snapshot,self.blocks,answer,20000)
        self.assertEqual(calls,[self.ids,[self.target['id']]])
        self.assertEqual(result['uncheckedSentenceIds'],[self.target['id']])
        self.assertEqual(len(result['checkedSentenceIds']),len(self.ids)-1)
        self.assertFalse(result['complete'])

    def test_partial_coverage_recovery(self):
        def answer(prompt,suffix):
            ids=[s['id'] for s in json.loads(prompt.splitlines()[-1])['sentences']]
            return json.dumps(dict(checkedSentenceIds=ids[1:] if suffix=='1' else ids,candidates=[]))
        result=o.judge(self.snapshot,self.blocks,answer,20000)
        self.assertEqual(result['checkedSentenceIds'],self.ids)
        self.assertTrue(result['complete'])

    def test_punctuation_sites(self):
        keys=[text_claims.edit_key(s,i,i,'，') for s,i in [('body',3),('body',3),('body',6),('title',3)]]
        self.assertEqual(len(text_claims.deduplicate([dict(_textEditKey=k) for k in keys])),3)

    def test_summary_preserves_all_pending(self):
        parsed=dict(details=[],f5ReviewIncomplete='末段未定位',amountReviewPendingCount=1)
        core.refresh_parsed_review_counts(parsed)
        for label in ('F5','金额冲突'):self.assertIn(label,parsed['riskSummary'])

    def test_two_insertions_are_independent(self):
        payload=dict(documentTitle='核算',bodyText='该款项由财务门核并入账。')
        snap=core.review_source_snapshot(payload)
        record=next(x for x in snap['records'] if x['kind']=='body')
        q=record['text']
        ref=dict(sourceId=record['sourceId'],kind='body',fieldId=record['fieldId'],start=0,end=len(q),snapshotSha256=snap['sha256'])
        detail=dict(issueTitle='文字存在漏字',riskLevel='黄色预警',rule=o.typo_review.RULE,location='正文第1行',
                    originalSnippet=q,description='两个词语均不完整。',suggestion='建议核实补字。',sourceRef=ref,
                    _w5Edit=dict(sourceId=ref['sourceId'],start=q.index('财'),typo='财务门核',replacement='财务部门审核'))
        with patch.object(o,'judge',return_value=dict(complete=True,details=[])),patch.object(core.typo_review,'judge',return_value=dict(complete=True,details=[detail])):
            core.run_typo_review(payload,dict(details=[]))
            _,state=core.detail_quality_state(payload)
            self.assertEqual([x['editScope']['sourceRef']['start'] for x in state['pending'].values()],
                             [q.index('门'),q.index('核')])

    def test_multiple_supported_local_options(self):
        quote='材料已送主管部门。'
        options=[dict(correctedSnippet=word+quote,meaningPreserved=True,contextSupported=True,reason='同一指代')
                 for word in ('该','此')]
        result=core.detail_quality.text_evidence.check(
            dict(decision='confirmed',textCheck=dict(kind='ordinary_word',basis='lexical_norm',originalAcceptable=False,options=options)),
            dict(originalSnippet=quote),edit_scope=dict(sourceRef=dict(start=50,end=50),quoteStart=50))
        self.assertEqual(result['decision'],'confirmed')
        for opt in options:self.assertIn(opt['correctedSnippet'],result['suggestion'])

    def test_verified_insertions_survive_sentence_deduplication(self):
        def row(point,token):
            return dict(rule=o.typo_review.RULE,issueTitle='文字存在漏字',riskLevel='黄色预警',
                originalSnippet='请财务门核并入账。',location='正文第1行',handleType='人工确认',
                suggestion='补入“'+token+'”。',description='该处需补字以恢复原意。',
                sourceRef=dict(sourceId='body',snapshotSha256='snapshot',start=point,end=point),
                _textEditKey=text_claims.edit_key('body',point,point,token))
        result,_=core.deduplicate_review_details([row(3,'部'),row(4,'审'),row(3,'部')])
        self.assertEqual(len(result),2)

    def test_only_fully_reconstructed_proposal_clears(self):
        for include_second in (False,True):
            quote='设备须经安部门核后方可使用。'
            payload=dict(bodyText=quote,documentTitle='使用要求')
            snap,q=core.detail_quality_state(payload)
            record=next(x for x in snap['records'] if x['kind']=='body')
            detail=dict(issueTitle='文字存在漏字',rule=o.typo_review.RULE,originalSnippet=quote,
                location='正文第1行',description='两处缺漏',suggestion='建议改为“设备须经安全部门审核后方可使用”。')
            q['pending']['proposal']=dict(id='proposal',detail=detail,lastReasonCode='minimal_edit_comparison_missing')
            active=[]
            for at,token in [(quote.index('部'),'全'),(quote.index('核'),'审')][:1+int(include_second)]:
                d=dict(detail,suggestion='补入“'+token+'”。')
                active.append(d)
                q.setdefault('approvedEdits',{})[core.detail_quality.identity(d)]=dict(
                    sourceRef=dict(sourceId=record['sourceId'],snapshotSha256=snap['sha256'],start=at,end=at),
                    _textEditKey=text_claims.edit_key(record['sourceId'],at,at,token))
            parsed={}
            core.reconcile_verified_insertions(payload,parsed,snap,active)
            self.assertEqual('proposal' in q['pending'],not include_second)

    def test_missing_coverage_is_not_format_failure(self):
        parsed=dict(details=[],typoReviewIncomplete=True,omissionIncompleteReasons=['sentence_coverage_incomplete'])
        core.refresh_parsed_review_counts(parsed)
        self.assertNotIn('格式不完整',parsed['riskSummary'])
        self.assertIn('部分句子未核准',parsed['riskSummary'])
        self.assertEqual(parsed['reviewConclusion'],'待确认')


    def test_location_is_visible_but_not_proposed_word(self):
        item=dict(issueTitle='文字存在漏字',rule=o.typo_review.RULE,originalSnippet='请财务门签收。',
            location='正文第1行',description='建议补特定字',suggestion='补入“部”')
        row=core.detail_quality.candidate(item,[],self.snapshot)
        row['editScope']=dict(sourceRef=dict(start=13,end=13),quoteStart=10)
        data=json.loads(core.detail_quality.prompt('请示',[row]).splitlines()[-1])
        candidate=next(x for v in data.values() if isinstance(v,list) for x in v if x.get('id')==row['id'])
        self.assertEqual(candidate['insertionSite'],dict(leftText='请财务',rightText='门签收。'))
        self.assertFalse(candidate['detail']['suggestion'])

    def test_retry_option_is_not_a_verdict(self):
        quote='请财务门签收。'
        item=dict(issueTitle='文字存在漏字',rule=o.typo_review.RULE,originalSnippet=quote,
            location='正文第1行',description='疑似漏字',suggestion='补入“部”')
        row=core.detail_quality.candidate(item,[],self.snapshot)
        row['editScope']=dict(sourceRef=dict(start=13,end=13),quoteStart=10,insertOnly=True)
        row['_insertionProposal']='部'
        initial=core.detail_quality.prompt('请示',[row])
        self.assertNotIn('请财务部门签收。',initial)
        follow=core.detail_quality.prompt('请示',[dict(row,evidenceRecheck=True)])
        self.assertIn('请财务部门签收。',follow)
        opt=dict(correctedSnippet='请财务门先签收。',meaningPreserved=True,contextSupported=True,reason='另一处')
        result=core.detail_quality.text_evidence.check(dict(decision='confirmed',
            textCheck=dict(kind='ordinary_word',basis='lexical_norm',originalAcceptable=False,options=[opt])),
            item,edit_scope=row['editScope'])
        self.assertEqual(result['decision'],'uncertain')
