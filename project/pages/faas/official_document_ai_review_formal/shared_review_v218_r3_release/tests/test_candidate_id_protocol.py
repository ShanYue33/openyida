import copy,json,unittest
from unittest.mock import patch
from test_detail_quality import c,q,payload

class CandidateIdProtocolTests(unittest.TestCase):
    def fixture(self,count=1):
        p=payload('本次资料已经核对。');_,state=c.detail_quality_state(p)
        for i in range(count):
            d=dict(rule='L4',issueTitle='事项不一致',description='需核实事项。',suggestion='核对事项。',
                   riskLevel='黄色预警',handleType='人工确认',location='正文第'+str(i+1)+'行',originalSnippet=p['bodyText'])
            key=q.identity(d);state['pending'][key]=dict(id=key,detail=d,sourceContexts=[])
        return p,state,dict(parseSuccess=True,details=[])

    def verdict(self,key):
        return dict(id=key,decision='not_applicable',reasonCode='candidate_disproved',reason='原文事项一致。')

    def test_truncated_id_retried_by_exact_short_id(self):
        p,state,r=self.fixture();original=copy.deepcopy(p);calls=[];keys=list(state['pending'])
        def answer(prompt,**kw):
            batch=json.loads(prompt.splitlines()[-1])['candidates'];calls.append(batch)
            key=batch[0]['id'];return json.dumps(dict(verdicts=[self.verdict(key[:-4] if len(calls)==1 else key)]))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
        self.assertEqual(len(calls),2);self.assertEqual(calls[1][0]['id'],'B1R1')
        self.assertEqual(state['checked'],keys);self.assertFalse(state['pending'])
        self.assertEqual(p['bodyText'],original['bodyText'])

    def test_never_accepts_truncated_short_id_or_old_internal_id(self):
        for bad in ('B1R','B1R10','b1r1','B1R1 ','unknown','internal'):
            with self.subTest(bad=bad):
                p,state,r=self.fixture();key=next(iter(state['pending']));calls=[]
                def answer(prompt,**kw):
                    calls.append(prompt);return json.dumps(dict(verdicts=[self.verdict(key[:-2] if len(calls)==1 else key if bad=='internal' else bad)]))
                with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
                self.assertEqual(len(calls),2);self.assertEqual(len(state['pending']),1);self.assertFalse(r['details'])

    def test_duplicate_exact_id_stays_pending(self):
        p,state,r=self.fixture();calls=[]
        def answer(prompt,**kw):
            calls.append(prompt);key=json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            return json.dumps(dict(verdicts=[self.verdict(key)]*3))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
        self.assertEqual(len(calls),2);self.assertEqual(len(state['pending']),1)

    def test_only_unfinished_candidates_retried(self):
        p,state,r=self.fixture(2);keys=list(state['pending']);calls=[]
        def answer(prompt,**kw):
            batch=json.loads(prompt.splitlines()[-1])['candidates'];calls.append(batch)
            return json.dumps(dict(verdicts=[self.verdict(batch[0]['id'])]))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
        self.assertEqual([len(x) for x in calls],[2,1]);self.assertFalse(state['pending']);self.assertEqual(set(state['checked']),set(keys))
        self.assertEqual(calls[1][0]['detail']['location'],'正文第2行')

    def test_transport_failure_preserves_pending(self):
        p,state,r=self.fixture()
        with patch.object(c,'call_dingtalk_ai',side_effect=RuntimeError('offline')):c.repair_detail_quality_candidates(p,r)
        self.assertEqual(len(state['pending']),1);self.assertFalse(r['details'])

    def test_source_drift_is_rejected_even_after_protocol_success(self):
        p,state,r=self.fixture()
        def answer(prompt,**kw):
            key=json.loads(prompt.splitlines()[-1])['candidates'][0]['id'];p['bodyText']='不同原文'
            return json.dumps(dict(verdicts=[self.verdict(key)]))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer),self.assertRaises(c.ReviewError):c.repair_detail_quality_candidates(p,r)

    def test_mapping_does_not_mutate_candidates_and_is_batch_scoped(self):
        p,state,r=self.fixture(2);batch=list(state['pending'].values());old=copy.deepcopy(batch)
        a,am=q.retry_batch(batch,'B1');b,bm=q.retry_batch(batch,'B2')
        self.assertEqual(batch,old);self.assertFalse(set(am)&set(bm));self.assertEqual(set(am.values()),set(state['pending']))

    def test_budget_remains_four_batches_with_one_retry_each(self):
        p,state,r=self.fixture(45);calls=[]
        with patch.object(c,'call_dingtalk_ai',side_effect=lambda *a,**k:(calls.append(a[0]) or '{}')):c.repair_detail_quality_candidates(p,r)
        self.assertEqual(len(calls),8);self.assertEqual(len(state['pending']),45)

    def test_mixed_name_and_punctuation_not_dropped_as_punctuation_only(self):
        for rule in ('W5 错别字与文字准确性','K4 外部单位名称'):
            p=payload('登记号A001，注册名称为甲乙科技。A001甲己科技提交资料，，请核对。')
            d=dict(rule=rule,issueTitle='名称和标点错误',description='名称与注册名称不一致，且存在连续逗号。',
                   suggestion='核对名称并修正连续逗号。',originalSnippet='A001甲己科技提交资料，，请核对。',
                   location='正文',riskLevel='黄色预警',handleType='人工确认')
            r=dict(parseSuccess=True,details=[d]);c.apply_detail_quality_gate(p,r)
            state=p['_detailQualityState'];self.assertEqual(len(state['pending']),1)
            self.assertTrue(next(iter(state['pending'].values()))['atomicTextClaims'])

    def test_unrelated_repeated_join_in_quote_does_not_reclassify_typo_claim(self):
        p=payload('现调整为特定比列，具体佣金金额双方确定。');cs,_=c.repeated_text_candidates(p)
        self.assertTrue(cs)
        d=dict(rule='W5',issueTitle='错别字',description='比例误写。',originalSnippet=p['bodyText'])
        self.assertFalse(c.needs_atomic_text_claims(d,cs,[]))

    def test_exact_sentence_context_is_projected_to_original_quote(self):
        src=[dict(sourceId='body',complete=True,parts=['登记名称为甲乙科技。A001甲己科技提交资料，，请核对。'])]
        self.assertEqual(q.text_evidence.project_to_quote('A001甲己科技','A001甲乙科技提交资料，，请核对。',src),'A001甲乙科技')

    def test_changed_context_is_never_silently_projected(self):
        src=[dict(sourceId='body',complete=True,parts=['登记名称为甲乙科技。A001甲己科技提交资料。'])]
        changed='A001甲乙科技批准付款。'
        self.assertEqual(q.text_evidence.project_to_quote('A001甲己科技',changed,src),changed)

if __name__=='__main__':unittest.main()
