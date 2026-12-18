import copy,json,os,unittest
from pathlib import Path
from unittest.mock import patch
import amount_semantics as a

BASE = Path(__file__).resolve().parents[1]
with patch.dict(os.environ, {'YIDA_ENV_PROFILE':'formal',
                              'YIDA_RUNTIME_CONFIG_PATH':str(BASE/'formal-runtime-config.json'),
                              'YIDA_WRITE_ENABLED':'false'}):
    import review_core as c


class AmountSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.payload={'mode':'trial','documentType':'请示','documentTitle':'关于支付设备款50万元的请示',
                      'bodyText':'公司领导：\n本次申请支付设备款人民币60万元。\n妥否，请批示。','attachmentTitles':[]}
        self.detail=dict(issueTitle='标题正文付款金额冲突',rule='L4 标题、正文一致性',riskLevel='红色风险',location='公文标题',
                         originalSnippet=self.payload['documentTitle'],description='标题付款50万元，正文同一笔本次付款60万元，不一致。',suggestion='请核实本次付款金额并统一标题和正文。',handleType='修改后再提交')
        self.candidate={'id':a.identity(self.detail),'detail':self.detail}
        self.records=a.sources(c.review_source_snapshot(self.payload))
    def result(self,decision='confirmed'):
        return {'id':self.candidate['id'],'decision':decision,'reason':'两处描述同一笔本次设备付款。','sameObject':True,'samePurpose':True,
                'evidence':[dict(sourceId=self.records[0]['sourceId'],quote=self.payload['documentTitle'],amountText='50万',unitQuote='万元',object='设备款',purpose='本次付款'),
                            dict(sourceId=next(x['sourceId'] for x in self.records if x['kind']=='body'),quote='本次申请支付设备款人民币60万元。',amountText='60万',unitQuote='人民币',object='设备款',purpose='本次付款')]}
    def test_cross_rule_candidate_routing(self):
        for rule in ('L4','K3','D1','W3','W5','K4'):
            with self.subTest(rule=rule):self.assertTrue(a.applies(dict(self.detail,rule=rule)))
    def test_no_call_without_conflict(self):
        for text in ('付款金额正确','日期冲突','支付手续待核实','付款审批流程不一致','费用归口存在差异'):
            self.assertFalse(a.applies(dict(issueTitle=text)))
        p=copy.deepcopy(self.payload);parsed={'details':[]}
        with patch.object(c,'call_dingtalk_ai',side_effect=AssertionError('no call')):c.run_amount_conflict_review(p,parsed)
        self.assertEqual(parsed['amountReviewPendingCount'],0)
    def test_valid_conflict(self):
        self.assertEqual(a.parse(json.dumps(self.result()),self.candidate,self.records)['decision'],'confirmed')
    def test_equal_unit_conversion_is_not_conflict(self):
        r=self.result();records=copy.deepcopy(self.records)
        for x in records:x['text']=x['text'].replace('60万元','500000元')
        r['evidence'][1].update(quote='本次申请支付设备款人民币500000元。',amountText='500000')
        with self.assertRaises(ValueError):a.parse(json.dumps(r),self.candidate,records)
    def test_object_and_purpose_required(self):
        for k in ('sameObject','samePurpose'):
            r=self.result();r[k]=False
            with self.subTest(k=k),self.assertRaises(ValueError):a.parse(json.dumps(r),self.candidate,self.records)
    def test_quotes_and_id_must_be_authentic(self):
        for mutation in ('id','quote','unitQuote','sourceId','amountText'):
            r=self.result()
            if mutation=='id':r['id']='unknown'
            else:r['evidence'][0][mutation]='invented'
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):a.parse(json.dumps(r),self.candidate,self.records)
    def test_no_partial_digit_match(self):
        e=self.result()['evidence'][0];e['amountText']='0万'
        with self.assertRaises(ValueError):a.numeric(e,self.records)
    def test_table_unit_and_negative_values(self):
        records=[{'sourceId':'B','text':'金额（万元） 人民币 -1,234.50'}]
        e=dict(sourceId='B',quote='-1,234.50',amountText='-1,234.50',unitQuote='金额（万元） 人民币',object='对象',purpose='用途')
        self.assertEqual(str(a.numeric(e,records)[0]),'-12345000.00')
    def test_unknown_currency_not_confirmed(self):
        r=self.result();r['evidence'][0].update(quote='50',amountText='50',unitQuote='');records=copy.deepcopy(self.records);records[0]['text']='50'
        with self.assertRaises(ValueError):a.parse(json.dumps(r),self.candidate,records)
    def test_failure_and_budget_are_pending(self):
        for call,budget in ((lambda _: 'bad json',100000),(lambda _: (_ for _ in ()).throw(RuntimeError()),100000),(lambda _:self.fail('over budget call'),1)):
            self.assertEqual(a.judge(self.candidate,self.records,{},call,budget)['decision'],'uncertain')
    def test_normal_claim_removed_from_final_summary(self):
        p=copy.deepcopy(self.payload);parsed={'details':[self.detail]}
        with patch.object(c,'call_dingtalk_ai',return_value=json.dumps(self.result('normal'))):c.run_amount_conflict_review(p,parsed)
        c.apply_final_source_boundary(p,parsed);c.apply_issue_group_presentation(parsed)
        self.assertEqual(parsed['details'],[]);self.assertEqual(parsed['redCount'],0)
        self.assertNotIn('冲突',parsed['riskSummary']);self.assertEqual(parsed['amountReviewPendingCount'],0)
    def test_uncertain_no_red_and_explicit_status(self):
        p=copy.deepcopy(self.payload);parsed={'details':[self.detail]}
        with patch.object(c,'call_dingtalk_ai',return_value=json.dumps(self.result('uncertain'))):c.run_amount_conflict_review(p,parsed)
        c.apply_final_source_boundary(p,parsed);c.apply_issue_group_presentation(parsed)
        self.assertEqual(parsed['redCount'],0);self.assertEqual(parsed['details'],[])
        self.assertEqual(parsed['amountReviewPendingCount'],1);self.assertIn('金额冲突候选语义复核未完成',parsed['riskSummary'])
        self.assertNotEqual(parsed['reviewConclusion'],'通过')
        self.assertNotEqual(c.decide_route(parsed['redCount'],parsed['reviewConclusion']),'return_to_drafter')
    def test_confirmed_final_detail_and_counts(self):
        p=copy.deepcopy(self.payload);p['bodyText']+='请核对，，';parsed={'details':[self.detail]}
        with patch.object(c,'call_dingtalk_ai',return_value=json.dumps(self.result())):c.run_amount_conflict_review(p,parsed)
        c.apply_final_source_boundary(p,parsed);c.apply_issue_group_presentation(parsed)
        self.assertEqual(len(parsed['details']),2);self.assertEqual(parsed['redCount'],1);self.assertEqual(parsed['yellowCount'],1)
    def test_changed_source_stops_review(self):
        p=copy.deepcopy(self.payload);parsed={'details':[self.detail]}
        def change(*args,**kw):p['bodyText']+='原文变更';return json.dumps(self.result())
        with patch.object(c,'call_dingtalk_ai',side_effect=change),self.assertRaises(c.ReviewError):c.run_amount_conflict_review(p,parsed)
    def test_confirmed_reference_replaces_stale_location(self):
        p=copy.deepcopy(self.payload);d=dict(self.detail,location='正文表格',sourceRef={'kind':'body'});parsed={'details':[d]}
        with patch.object(c,'call_dingtalk_ai',return_value=json.dumps(self.result())):c.run_amount_conflict_review(p,parsed)
        c.apply_final_source_boundary(p,parsed)
        self.assertEqual(parsed['redCount'],1);self.assertEqual(parsed['details'][0]['location'],'公文标题')
    def test_prompt_preserves_all_context(self):
        self.payload['bodyText']='表头 金额（元）\n1000000\n备注：本次50万元，累计60万元，剩余40万元。'
        text=a.prompt(self.candidate,a.sources(c.review_source_snapshot(self.payload)),{'table':'表头 金额（元）'})
        for term in ('表头','本次50万元','累计60万元','剩余40万元'):self.assertIn(term,text)
        self.assertNotIn('旧摘要',text)

if __name__=='__main__':unittest.main()
