"""Frozen positive/negative contrasts for the simplified consistency gate."""
import json
import unittest
from unittest.mock import patch
import review_core as core
import text_evidence as te
import detail_quality as dq
import text_claims as tc


def detail(quote, issue='文字存在错别字', rule='W5 错别字与文字准确性'):
    return dict(issueTitle=issue,riskLevel='黄色预警',rule=rule,location='正文',
                originalSnippet=quote,description='文字用字疑似有误。',suggestion='核对并修改。',handleType='人工确认')


def response(corrected, *, grammar=False, kind='ordinary_word', acceptable=False):
    audit=dict(kind=kind,basis='lexical_norm',originalAcceptable=acceptable,
               options=[dict(correctedSnippet=corrected,meaningPreserved=True,contextSupported=True,
                             reason='保持主体及原有动作，根据语境确认局部文字写法。')])
    if grammar:audit['nameEditScope']='grammar_only'
    return dict(id='x',decision='confirmed',reasonCode='defect_confirmed',reason='独立核对原句及局部改动。',textCheck=audit)


def sources(text):
    return [dict(sourceId='body',source='body',complete=True,parts=[text])]


class Consistency219(unittest.TestCase):
    def test_named_connector_real_typo_without_registration_declaration(self):
        old='绵阳市人力资源何社会保障局工伤科';new='绵阳市人力资源和社会保障局工伤科'
        d=detail(old,'单位名称存在文字错误')
        v=response(new,grammar=True)
        self.assertEqual(te.check(v,d,sources(old))['correctedSnippet'],new)
        v['textCheck'].pop('nameEditScope')
        self.assertNotEqual(te.check(v,d,sources(old))['decision'],'confirmed')

    def test_other_unseen_grammatical_error_in_name(self):
        old='制造工艺于质量控制研究中心';new='制造工艺与质量控制研究中心'
        result=te.check(response(new,grammar=True,kind='proper_name'),detail(old,'单位名称文字错误'),sources(old))
        self.assertEqual(result['decision'],'confirmed')
        self.assertEqual(result['correctedSnippet'],new)

    def test_protected_name_identity_and_latin_identifier(self):
        for old,new in [('远山科技有限公司','远川科技有限公司'),('关于与ALPHQ签署协议','关于与ALPHA签署协议')]:
            self.assertNotEqual(te.check(response(new),detail(old,'单位名称文字错误'),sources(old))['decision'],'confirmed')
        old='关于与ALPHQ签署协议';new='关于与ALPHA签署协议'
        self.assertNotEqual(te.check(response(new,grammar=True),detail(old,'单位名称文字错误'),sources(old))['decision'],'confirmed')
        self.assertNotEqual(te.check(response('远川科技股份有限公司',grammar=True),detail('远山科技有限公司','单位名称错误'))['decision'],'confirmed')

    def test_normal_omission_or_correct_original_never_promoted(self):
        old='已完成相关工作';new='已经完成相关工作'
        self.assertNotEqual(te.check(response(new,acceptable=True),detail(old))['decision'],'confirmed')
        old='预计2026年完成';new='预计2027年完成'
        self.assertNotEqual(te.check(response(new),detail(old))['decision'],'confirmed')

    def test_missing_display_and_rule_label_do_not_veto_independent_edit(self):
        old='请核对相关资科。';d=detail(old)
        for code in (None,'rule_mapping_conflict','defect_confirmed'):
            v=response('请核对相关资料。');v['reasonCode']=code
            result=dq.decisions(json.dumps({'verdicts':[v]}),[dict(id='x',detail=d)],sources(old))['x']
            self.assertEqual(result['decision'],'confirmed')
            self.assertIn('资料',result['detail']['suggestion'])
            self.assertEqual(result['detail']['riskLevel'],'黄色预警')
        v=response('请核对相关资料。');v['reasonCode']='insufficient_evidence'
        self.assertEqual(dq.decisions(json.dumps({'verdicts':[v]}),[dict(id='x',detail=d)],sources(old))['x']['decision'],'uncertain')

    def test_long_quote_uses_actual_source_binding_not_length_limit(self):
        old='本项目计划详细列明建设内容、节点目标、人员分工及验收安排；'+('资料请由指定人员逐项汇总。'*6)+'最终归当。'
        new=old.replace('归当','归档')
        snap=core.review_source_snapshot(dict(mode='trial',documentType='通报',documentTitle='测试事项',bodyText=old,attachmentTitles=[]))
        d=detail(old);refs,reason=core.source_boundary.locate(snap,d)
        self.assertFalse(reason);self.assertEqual(len(refs),1)
        candidate=dq.candidate(d,refs,snap);candidate['id']='x'
        v=response(new);result=dq.decisions(json.dumps({'verdicts':[v]}),[candidate],sources(old))['x']
        self.assertEqual(result['decision'],'confirmed');self.assertEqual(result['detail']['originalSnippet'],old)
        self.assertLessEqual(len(result['detail']['suggestion']),120)
        self.assertEqual(result['detail']['sourceRef']['snapshotSha256'],snap['sha256'])

    def test_different_edit_sites_remain_unconfirmed(self):
        old='请完成资科办里。';v=response('请完成资料办里。')
        v['textCheck']['options']+=response('请完成资科办理。')['textCheck']['options']
        self.assertEqual(te.check(v,detail(old))['reasonCode'],'ambiguous_minimal_edit')

    def test_reuse_atomic_lexical_evidence_and_preserve_verified_part(self):
        body='请核对关联资科。另一处需核实。'
        payload=dict(mode='trial',documentType='通报',bodyText=body,documentTitle='测试事项',attachmentTitles=[])
        snap=core.review_source_snapshot(payload);d=detail('请核对关联资科。');v=response('请核对关联资料。')
        good=dict(kind='other',sourceId='body',exactQuote=d['originalSnippet'],occurrence=1,replacement='请核对关联资料。',
                  issueTitle='文字存在错别字',description='资科应为资料。',suggestion='更正为资料。',textCheck=v['textCheck'])
        bad=dict(kind='other',sourceId='body',exactQuote='未在原文出现',occurrence=1,replacement='不存在',
                  issueTitle='文字错误',description='无原文',suggestion='核对。')
        batch=[dict(id='x',detail=d)];partial={}
        raw=json.dumps({'verdicts':[dict(id='x',complete=True,claims=[bad,good])]})
        self.assertEqual(tc.decisions(raw,batch,snap,[],{},[],partial=partial),{})
        self.assertEqual(len(partial['x']),1)
        self.assertTrue(partial['x'][0]['_verifiedTextAudit'])
        raw=json.dumps({'verdicts':[dict(id='x',complete=True,claims=[good])]})
        self.assertTrue(tc.decisions(raw,batch,snap,[],{},[])['x'][0]['_verifiedTextAudit'])

    def run_agreement(self,scope,primary_replacement='和',typo='何',specialist_replacement='和',quote='本次走访绵阳市人力资源何社会保障局工伤科。', explanatory=False, name=True):
        payload=dict(mode='trial',documentType='通报',bodyText=quote,documentTitle='测试事项',attachmentTitles=[])
        snapshot=core.review_source_snapshot(payload)
        primary=detail(quote,'外部单位名称文字错误' if name else '普通错别字')
        primary['suggestion']=('可参考“语义提示”，' if explanatory else '')+'将“'+typo+'”修改为“'+primary_replacement+'”。'
        specialist=dict(primary,description='语法连接用字',suggestion='将“'+typo+'”改为“'+specialist_replacement+'”。',
            sourceRef=dict(sourceId='body',kind='body',fieldId='bodyText',start=0,end=len(quote),snapshotSha256=snapshot['sha256']),
            _w5Edit=dict(sourceId='body',start=quote.index(typo),typo=typo,replacement=specialist_replacement,scopeKind=scope))
        parsed=dict(parseSuccess=True,details=[primary])
        with patch.object(core.typo_review,'judge',return_value=dict(complete=True,details=[specialist],failures=[],sha256=snapshot['sha256'])),patch.object(core.omission_review,'judge',return_value=dict(complete=True,details=[])):
            core.run_typo_review(payload,parsed,'local-test')
        _,state=core.detail_quality_state(payload);state['semanticAuditRequired']=True
        core.apply_detail_quality_gate(payload,parsed)
        return payload,parsed,state

    def test_two_independent_grammatical_substitutions_skip_third_model(self):
        payload,parsed,state=self.run_agreement('grammar_only')
        self.assertEqual(len(parsed['details']),1)
        self.assertIn('和社会保障局',parsed['details'][0]['suggestion'])
        self.assertFalse(state['pending'])
        self.assertEqual(payload['_sourceDiagnostics']['typoReview']['independentAgreementCount'],1)
        core.apply_final_source_boundary(payload,parsed)
        self.assertEqual(len(parsed['details']),1)

    def test_agreement_matches_actual_edit_inside_word_and_ignores_explanatory_quote(self):
        payload,parsed,state=self.run_agreement('ordinary_word',primary_replacement='比例',typo='比列',
            specialist_replacement='比例',quote='请核对申请资料中的比列。',explanatory=True,name=False)
        self.assertEqual(len(parsed['details']),1)
        self.assertFalse(state['pending'])
        self.assertEqual(payload['_sourceDiagnostics']['typoReview']['independentAgreements'][0]['typo'],'列')
        self.assertEqual(payload['_sourceDiagnostics']['typoReview']['independentAgreements'][0]['replacement'],'例')

    def test_verified_grammar_routes_k4_to_w5(self):
        old='绵阳市人力资源何社会保障局';new='绵阳市人力资源和社会保障局'
        d=detail(old,'外部单位名称文字错误',rule='K4 外部单位名称及简称规范性核验')
        result=dq.decisions(json.dumps({'verdicts':[response(new,grammar=True)]}),[dict(id='x',detail=d)],sources(old))['x']
        self.assertEqual(result['decision'],'confirmed')
        self.assertEqual(dq.rule_ids(result['detail']),{'W5'})
        self.assertEqual(result['detail']['riskLevel'],'黄色预警')
        # A possible legal name change must not be recategorized as grammar.
        d=detail('远山科技有限公司','外部单位名称疑似错误',rule='K4 外部单位名称及简称规范性核验')
        result=dq.decisions(json.dumps({'verdicts':[response('远川科技有限公司')]}),[dict(id='x',detail=d)],sources(d['originalSnippet']))['x']
        self.assertNotEqual(result['decision'],'confirmed')

    def test_primary_k4_full_corrected_quote_reuses_w5_and_competing_same_site(self):
        quote='本次走访绵阳市人力资源何社会保障局工伤科。';corrected=quote.replace('何','和')
        payload=dict(mode='trial',documentType='通报',bodyText=quote,documentTitle='测试事项',attachmentTitles=[])
        snapshot=core.review_source_snapshot(payload)
        primary=detail(quote,'外部单位名称错字',rule='K4 外部单位名称及简称规范性核验')
        primary['suggestion']=f"建议改为'{corrected}'或'{corrected}'。"
        specialist=dict(primary,rule='W5 错别字与文字准确性',description='连接字误用',suggestion='将“何”改为“和”。',
            sourceRef=dict(sourceId='body',kind='body',fieldId='bodyText',start=0,end=len(quote),snapshotSha256=snapshot['sha256']),
            _w5Edit=dict(sourceId='body',start=quote.index('何'),typo='何',replacement='和',scopeKind='grammar_only'))
        alternate=dict(specialist,_w5Edit=dict(specialist['_w5Edit'],replacement='与',scopeKind='uncertain'))
        parsed=dict(parseSuccess=True,details=[primary])
        with patch.object(core.typo_review,'judge',return_value=dict(complete=True,details=[specialist,alternate],failures=[],sha256=snapshot['sha256'])),patch.object(core.omission_review,'judge',return_value=dict(complete=True,details=[])):
            core.run_typo_review(payload,parsed,'local-test')
        _,state=core.detail_quality_state(payload);state['semanticAuditRequired']=True
        core.apply_detail_quality_gate(payload,parsed)
        self.assertEqual(len(parsed['details']),1);self.assertFalse(state['pending'])
        self.assertEqual(dq.rule_ids(parsed['details'][0]),{'W5'})
        self.assertEqual(len(payload['_sourceDiagnostics']['typoReview']['sameSiteAlternatives']),1)

    def test_no_third_pass_bypass_for_identity_or_disagreement(self):
        for scope,other in [('identity_name','和'),('ordinary_word','和'),('grammar_only','与')]:
            with self.subTest(scope=scope,other=other):
                payload,parsed,state=self.run_agreement(scope,primary_replacement=other)
                self.assertFalse(parsed['details'])
                self.assertTrue(state['pending'])
                self.assertEqual(payload['_sourceDiagnostics']['typoReview']['independentAgreementCount'],0)

    def test_core_name_candidate_repair_without_second_call(self):
        quote='绵阳市人力资源何社会保障局工伤科'
        payload=dict(mode='trial',documentType='通报',bodyText=quote,documentTitle='测试事项',attachmentTitles=[])
        snap,state=core.detail_quality_state(payload);d=detail(quote,'单位名称文字错误');refs,reason=core.source_boundary.locate(snap,d);self.assertFalse(reason)
        key=dq.identity(d);state['pending'][key]=dq.candidate(d,refs,snap)
        parsed=dict(parseSuccess=True,details=[])
        def model(prompt,**kwargs):
            v=response(quote.replace('何','和'),grammar=True);v['id']=json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            return json.dumps(dict(verdicts=[v]),ensure_ascii=False)
        with patch.object(core,'call_dingtalk_ai',side_effect=model) as call:
            core.repair_detail_quality_candidates(payload,parsed,'v219-test')
        self.assertEqual(call.call_count,1);self.assertFalse(state['pending'])
        self.assertEqual(len(parsed['details']),1);self.assertIn('和社会保障局',parsed['details'][0]['suggestion'])
        self.assertEqual(payload['bodyText'],quote)


if __name__=='__main__':unittest.main()
