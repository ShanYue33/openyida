import copy
import json
import unittest
import text_evidence as t
import detail_quality as q
from unittest.mock import patch
import review_core as c


def sources(body='该合作方长期提供技术支持。'):
    return [dict(sourceId='title',source='title',complete=True,parts=['关于与OMEGAQ合作的说明']),
            dict(sourceId='body',source='body',complete=True,parts=[body])]


def candidate():
    return dict(rule='W5 错别字与文字准确性',originalSnippet='关于与OMEGAQ合作的说明')


def verdict():
    return dict(id='a',decision='uncertain',reasonCode='insufficient_evidence',reason='缺少名称标准依据',
                textCheck=dict(kind='proper_name',basis='insufficient_evidence',originalAcceptable=False,
                    options=[],nameReference=dict(sourceId='',quote=''),sameEntityEvidence=dict(sourceId='',quote='')))


class NameBoundaryTests(unittest.TestCase):
    def test_explicit_empty_evidence_and_complete_sources_reject_only_candidate(self):
        s=sources();v=verdict();before=copy.deepcopy((v,s))
        self.assertEqual(t.check(v,candidate(),s)['reasonCode'],'unsupported_name_inference')
        self.assertEqual((v,s),before)

    def test_both_w5_and_k4_use_the_same_boundary(self):
        for rule in ['W5 错别字与文字准确性','K4 外部单位名称规范','W5 / K4 外部单位名称规范']:
            result=q.decisions(json.dumps({'verdicts':[verdict()]}),[dict(id='a',detail=dict(candidate(),rule=rule))],sources())['a']
            self.assertEqual(result['decision'],'not_applicable')

    def test_source_completeness_is_required(self):
        for s in [None,[],[sources()[0]], [dict(sources()[1],complete=False)], [dict(sources()[1],complete=None)],
                  [dict(sources()[1],parts=[])], [dict(sources()[1],parts=[None])]]:
            self.assertEqual(t.check(verdict(),candidate(),s)['decision'],'uncertain')

    def test_omitted_malformed_or_partial_references_do_not_mean_absence(self):
        for ref in [None,{},dict(sourceId=''),dict(sourceId='',quote=None),dict(sourceId='body',quote=''),
                    dict(sourceId='',quote='来源中未定位的名称标准'),dict(sourceId='body',quote='来源中不存在的标准名称')]:
            v=verdict();v['textCheck']['nameReference']=ref
            self.assertEqual(t.check(v,candidate(),sources())['decision'],'uncertain')

    def test_ordinary_mention_is_not_name_standard_evidence(self):
        v=verdict();v['textCheck']['sameEntityEvidence']=dict(sourceId='body',quote='该合作方长期提供技术支持')
        self.assertEqual(t.check(v,candidate(),sources())['decision'],'not_applicable')

    def test_actual_partial_standard_keeps_uncertainty(self):
        body='本次供应商注册名称为星河科技公司，但标题对象关系尚不明确。'
        v=verdict();v['textCheck']['nameReference']=dict(sourceId='body',quote='本次供应商注册名称为星河科技公司')
        self.assertEqual(t.check(v,candidate(),sources(body))['decision'],'uncertain')

    def test_grounded_ordinary_mentions_in_both_refs_do_not_prove_error(self):
        v=verdict()
        for key in ('nameReference','sameEntityEvidence'):
            v['textCheck'][key]=dict(sourceId='body',quote='该合作方长期提供技术支持')
        self.assertEqual(t.check(v,candidate(),sources())['decision'],'not_applicable')

    def test_one_unverifiable_ref_cannot_hide_behind_one_valid_mention(self):
        v=verdict()
        v['textCheck']['sameEntityEvidence']=dict(sourceId='body',quote='该合作方长期提供技术支持')
        v['textCheck']['nameReference']=dict(sourceId='body',quote='不在原文中的注册名称为星河科技公司')
        self.assertEqual(t.check(v,candidate(),sources())['decision'],'uncertain')

    def test_standard_in_source_cannot_be_silently_omitted(self):
        for label in ['注册名称为','法定全称：','标准公司名称是']:
            s=sources('供应商A002的'+label+'甲乙科技公司。标题A002对应同一供应商。')
            self.assertEqual(t.check(verdict(),candidate(),s)['decision'],'uncertain')

    def test_similarity_label_cannot_hide_a_real_standard(self):
        v=verdict();v['textCheck']['basis']='similarity_only'
        r=t.check(v,candidate(),sources('供应商注册名称为甲乙科技公司。'))
        self.assertEqual(r['reasonCode'],'name_basis_conflict')

    def test_valid_rejection_is_not_promoted_to_pending_by_a_standard(self):
        v=verdict();v.update(decision='not_applicable',reasonCode='candidate_disproved')
        v['textCheck'].update(basis='similarity_only',originalAcceptable=True)
        s=sources('本次供应商注册名称为星河科技公司。')
        self.assertEqual(t.check(v,candidate(),s)['decision'],'not_applicable')

    def test_invalid_rejection_code_cannot_bypass_standard_protection(self):
        v=verdict();v.update(decision='not_applicable',reasonCode='insufficient_evidence')
        v['textCheck'].update(basis='similarity_only',originalAcceptable=True)
        r=q.decisions(json.dumps({'verdicts':[v]}),[dict(id='a',detail=candidate())],sources('注册名称为星河科技公司。'))['a']
        self.assertEqual(r['decision'],'uncertain')

    def test_invalid_base_protocol_is_not_suppressed(self):
        for change in [dict(reasonCode=None),dict(reasonCode='rule_mapping_conflict'),dict(decision='confirmed',reasonCode='insufficient_evidence')]:
            v=verdict();v.update(change)
            r=q.decisions(json.dumps({'verdicts':[v]}),[dict(id='a',detail=candidate())],sources())['a']
            self.assertEqual(r['decision'],'uncertain')

    def test_unsupported_edit_with_uncertain_is_not_absence(self):
        v=verdict();v['textCheck']['options']=[dict(correctedSnippet='改写的名称')]
        self.assertEqual(t.check(v,candidate(),sources())['decision'],'uncertain')

    def test_ordinary_word_insufficient_evidence_not_silently_removed(self):
        v=verdict();v['textCheck']['kind']='ordinary_word'
        self.assertEqual(t.check(v,candidate(),sources())['decision'],'uncertain')

    def test_grounded_name_correction_remains_confirmed(self):
        body='供应商B002的注册名称为星河科技公司。标题和正文的B002对应同一供应商。'
        v=verdict();v.update(decision='confirmed',reasonCode='defect_confirmed')
        v['textCheck'].update(basis='explicit_name_standard',
            nameReference=dict(sourceId='body',quote='供应商B002的注册名称为星河科技公司'),
            sameEntityEvidence=dict(sourceId='body',quote='标题和正文的B002对应同一供应商'),
            options=[dict(correctedSnippet='关于B002星河科技公司的说明',meaningPreserved=True,contextSupported=True,reason='同一登记号及标准名称')])
        self.assertEqual(t.check(v,dict(candidate(),originalSnippet='关于B002星何科技公司的说明'),sources(body))['decision'],'confirmed')

    def test_grounded_but_ambiguous_evidence_keeps_uncertainty(self):
        s=sources('注册名称为星河科技公司。另一供应商注册名称为星海科技公司。')
        v=verdict();v['textCheck']['nameReference']=dict(sourceId='body',quote=s[1]['parts'][0])
        self.assertEqual(t.check(v,candidate(),s)['decision'],'uncertain')

    def test_reason_prose_does_not_change_decision(self):
        for reason in ['缺少证据','这是明显错误，请立即退回修改','标准名称已核验，无需修改']:
            v=verdict();v['reason']=reason
            self.assertEqual(t.check(v,candidate(),sources())['decision'],'not_applicable')

    def test_name_substitution_does_not_change_boundary(self):
        for name in ['ABCDQ','远山科技','ALPHA-7','云帆公司']:
            self.assertEqual(t.check(verdict(),dict(candidate(),originalSnippet='关于与'+name+'合作的说明'),sources())['decision'],'not_applicable')

    def test_w5_name_claim_cannot_be_retyped_as_ordinary_word(self):
        v=verdict();v.update(decision='confirmed',reasonCode='defect_confirmed')
        v['textCheck'].update(kind='ordinary_word',basis='lexical_norm',options=[dict(correctedSnippet='关于与OMEGA合作的说明',meaningPreserved=True,contextSupported=True,reason='猜测多字')])
        d=dict(candidate(),suggestion='确保单位名称书写规范。')
        self.assertEqual(t.check(v,d,sources())['decision'],'not_applicable')

    def test_retyped_name_with_real_standard_stays_pending_not_discarded(self):
        v=verdict();v.update(decision='confirmed',reasonCode='defect_confirmed');v['textCheck'].update(kind='ordinary_word',basis='lexical_norm')
        d=dict(candidate(),description='合作方名称疑似错误。')
        self.assertEqual(t.check(v,d,sources('注册名称为OMEGA科技公司。'))['decision'],'uncertain')

    def test_name_requirement_is_structured_in_independent_prompt(self):
        d=dict(candidate(),issueTitle='名称待核验',description='候选解释不是真相',suggestion='候选改法不是真相')
        prompt=q.prompt('通报',[dict(id='a',detail=d)],sources())
        data=json.loads(prompt.splitlines()[-1])['candidates'][0]
        self.assertTrue(data['nameContextNeedsScope'])
        self.assertNotIn('requiresNameEvidence',data)
        self.assertEqual(data['detail']['suggestion'],'')
        self.assertEqual(data['detail']['description'],'')

    def test_business_prose_about_a_company_is_not_a_name_claim(self):
        self.assertFalse(t.requires_name_evidence(dict(candidate(),description='公司需要提供资料，此处动词存在错别字。')))

    def test_alleged_name_type_does_not_confirm_a_defect(self):
        v=verdict();v.update(decision='not_applicable',reasonCode='candidate_disproved');v['textCheck'].update(kind='ordinary_word',basis='no_error')
        self.assertEqual(t.check(v,dict(candidate(),issueTitle='名称待核验'),sources())['decision'],'not_applicable')

    def test_counterparty_edit_cannot_bypass_with_an_untyped_claim(self):
        v=verdict();v.update(decision='confirmed',reasonCode='defect_confirmed')
        v['textCheck'].update(kind='ordinary_word',basis='lexical_norm',options=[dict(correctedSnippet='关于与OMEGA签署协议的说明',meaningPreserved=True,contextSupported=True,reason='猜测多字')])
        d=dict(candidate(),originalSnippet='关于与OMEGAQ签署协议的说明')
        self.assertEqual(t.check(v,d,sources())['decision'],'not_applicable')

    def test_chinese_prose_next_to_identifier_is_not_a_name_edit(self):
        d=dict(originalSnippet='与OMEGA合作，须提拱资料。')
        a=dict(options=[dict(correctedSnippet='与OMEGA合作，须提供资料。')])
        self.assertFalse(t.edits_counterparty_identifier(d,a))

    def test_plain_english_typo_is_not_automatically_a_name(self):
        self.assertFalse(t.edits_counterparty_identifier(dict(originalSnippet='PLEASE READ TEH FILE'),dict(options=[dict(correctedSnippet='PLEASE READ THE FILE')])))

    def test_ignored_standard_cannot_silently_disprove_a_name_error(self):
        v=verdict();v.update(decision='not_applicable',reasonCode='candidate_disproved')
        self.assertEqual(t.check(v,candidate(),sources('注册名称为星河科技公司。'))['reasonCode'],'name_standard_ignored')

    def test_standard_highlights_are_exact_source_sentences(self):
        s=sources('普通提及并非标准。供应商注册名称为星河科技公司。下一句。')
        self.assertEqual(t.standard_declarations(s),[dict(sourceId='body',quote='供应商注册名称为星河科技公司。')])

    def retry_fixture(self, resolve):
        title='关于供应商B104衡州科技公司的说明'
        body='本次供应商登记号B104，注册名称为衡川科技公司。标题中的B104与正文中的B104为同一供应商。'
        payload=dict(mode='trial',documentType='通报',documentTitle=title,bodyText=body,attachmentTitles=[])
        d=dict(rule='W5 错别字与文字准确性',originalSnippet=title,issueTitle='名称待核验',riskLevel='黄色预警',
               location='公文标题',description='供应商名称疑似不一致。',suggestion='核对供应商名称。',handleType='人工确认')
        _,state=c.detail_quality_state(payload);key=q.identity(d)
        state['pending']={key:dict(id=key,detail=d,sourceContexts=[])}
        result=dict(parseSuccess=True,details=[]);prompts=[]
        def answer(prompt,**kw):
            prompts.append(prompt);request=json.loads(prompt.splitlines()[-1]);self.assertTrue(request['sourceNameStandards'])
            v=verdict();v.update(id=request['candidates'][0]['id'],decision='not_applicable',reasonCode='candidate_disproved')
            if len(prompts)>1:
                self.assertTrue(request['candidates'][0]['evidenceRecheck'])
            if resolve and len(prompts)>1:
                v.update(decision='confirmed',reasonCode='defect_confirmed',detail=dict(issueTitle='名称文字错误',description='标准名称不同。',suggestion='修正名称。'))
                v['textCheck'].update(basis='explicit_name_standard',
                    nameReference=dict(sourceId='body',quote='本次供应商登记号B104，注册名称为衡川科技公司'),
                    sameEntityEvidence=dict(sourceId='body',quote='标题中的B104与正文中的B104为同一供应商'),
                    options=[dict(correctedSnippet=title.replace('衡州','衡川'),meaningPreserved=True,contextSupported=True,reason='同一编号标准名称')])
            return json.dumps(dict(verdicts=[v]),ensure_ascii=False)
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(payload,result,'local-boundary-test')
        self.assertEqual(len(prompts),2);self.assertEqual(payload['bodyText'],body);self.assertEqual(payload['documentTitle'],title)
        return result,state

    def test_single_evidence_recheck_recovers_true_name_error(self):
        result,state=self.retry_fixture(True)
        self.assertEqual(len(result['details']),1);self.assertEqual(len(state['pending']),0)
        self.assertIn('衡川',next(iter(state['verdicts'].values()))['correctedSnippet'])

    def test_unresolved_evidence_is_not_looped_or_silently_cleared(self):
        result,state=self.retry_fixture(False)
        self.assertEqual(len(result['details']),0);self.assertEqual(len(state['pending']),1)

    def word_verdict(self,correction):
        v=verdict();v.update(decision='confirmed',reasonCode='defect_confirmed')
        v['textCheck'].update(kind='ordinary_word',basis='lexical_norm',options=[dict(correctedSnippet=correction,meaningPreserved=True,contextSupported=True,reason='上下文判断')])
        return v

    def test_unassessed_dictionary_variant_does_not_veto_independent_defect(self):
        original='系统通过验收后转入正试运行。'
        v=self.word_verdict('系统通过验收后转入正式试运行。')
        result=t.check(v,dict(originalSnippet=original),phonetic_alternatives=['系统通过验收后转入正式运行。'])
        self.assertEqual(result['decision'],'confirmed')
        self.assertTrue(result['alternativeUnassessed'])
        self.assertIn('具体用字',result['suggestion'])

    def test_explicitly_unsupported_smaller_edit_does_not_automatically_win(self):
        original='系统通过验收后转入正试运行。';v=self.word_verdict('系统通过验收后转入正式试运行。')
        v['textCheck']['options'].append(dict(correctedSnippet='系统通过验收后转入正式运行。',meaningPreserved=False,contextSupported=False,reason='本测试假设上下文明确否定该阶段'))
        self.assertEqual(t.check(v,dict(originalSnippet=original),phonetic_alternatives=['系统通过验收后转入正式运行。'])['decision'],'confirmed')

    def test_smaller_edit_elsewhere_does_not_override_selected_location(self):
        v=self.word_verdict('本次提供完整资料。')
        self.assertEqual(t.check(v,dict(originalSnippet='本次提完整资料。'),phonetic_alternatives=['本次提完整资科。'])['decision'],'confirmed')

    def test_two_independent_typos_in_one_quote_are_scoped_per_candidate(self):
        original='请核对资料中的比列，办里完成后归还原件。'
        combined='请核对资料中的比例，办理完成后归还原件。'
        model_reason='原文“比列”“办里”分别应为“比例”“办理”，上下文支持。'
        cases=[('比列','比例','请核对资料中的比例，办里完成后归还原件。'),
               ('办里','办理','请核对资料中的比列，办理完成后归还原件。')]
        for wrong,right,expected in cases:
            with self.subTest(wrong=wrong):
                detail=dict(originalSnippet=original,issueTitle='正文错别字“'+wrong+'”',
                            description='原文“'+wrong+'”误写',suggestion='将“'+wrong+'”改为“'+right+'”')
                v=self.word_verdict(combined);v['reason']=model_reason
                v['textCheck']['options'][0]['reason']=model_reason
                result=t.check(v,detail,phonetic_alternatives=[x[2] for x in cases])
                self.assertEqual(result['decision'],'confirmed')
                self.assertEqual(result['correctedSnippet'],expected)
                self.assertIn('“'+wrong+'”应为“'+right+'”',result['description'])
                self.assertIn('将“'+wrong+'”改为“'+right+'”',result['suggestion'])

    def test_compound_edit_without_unique_target_remains_unconfirmed(self):
        original='请核对资料中的比列，办里完成后归还原件。'
        combined='请核对资料中的比例，办理完成后归还原件。'
        v=self.word_verdict(combined)
        v['reason']='原文“比列”“办里”分别应为“比例”“办理”。'
        v['textCheck']['options'][0]['reason']=v['reason']
        for detail in [dict(originalSnippet=original,issueTitle='正文存在错别字',description='需核对',suggestion='请修改'),
                       dict(originalSnippet=original,issueTitle='正文存在错别字“比列”“办里”',
                            description='原文“比列”“办里”有误',suggestion='改为“比例”“办理”')]:
            result=t.check(v,detail,phonetic_alternatives=[
                '请核对资料中的比例，办里完成后归还原件。',
                '请核对资料中的比列，办理完成后归还原件。'])
            self.assertEqual(result['reasonCode'],'minimal_edit_comparison_missing')

    def test_compound_edit_needs_independent_model_evidence(self):
        original='请核对资料中的比列，办里完成后归还原件。'
        v=self.word_verdict('请核对资料中的比例，办理完成后归还原件。')
        v['reason']='原文应修改。'
        detail=dict(originalSnippet=original,issueTitle='正文错别字“比列”',
                    description='原文“比列”误写',suggestion='将“比列”改为“比例”')
        result=t.check(v,detail,phonetic_alternatives=['请核对资料中的比例，办里完成后归还原件。'])
        self.assertEqual(result['reasonCode'],'minimal_edit_comparison_missing')

    def test_quality_batch_keeps_two_distinct_edits_in_the_same_sentence(self):
        original='请核对资料中的比列，办里完成后归还原件。'
        corrected='请核对资料中的比例，办理完成后归还原件。'
        reason='原文“比列”“办里”分别应为“比例”“办理”，上下文支持。'
        batch=[];verdicts=[]
        for index,(wrong,right) in enumerate([('比列','比例'),('办里','办理')],1):
            detail=dict(issueTitle='正文错别字“'+wrong+'”',riskLevel='黄色预警',
                rule='W5 错别字与文字准确性',location='正文第2行',originalSnippet=original,
                description='原文“'+wrong+'”误写',suggestion='将“'+wrong+'”改为“'+right+'”',handleType='人工确认')
            key='edit'+str(index)
            batch.append(dict(id=key,detail=detail))
            v=self.word_verdict(corrected);v.update(id=key,reason=reason,
                detail=dict(issueTitle='正文错别字',description=reason,suggestion='请修正文字'))
            v['textCheck']['options'][0]['reason']=reason
            verdicts.append(v)
        result=q.decisions(json.dumps(dict(verdicts=verdicts),ensure_ascii=False),batch,
            sources(original))
        self.assertEqual([result[x['id']]['decision'] for x in batch],['confirmed','confirmed'])
        self.assertEqual([result[x['id']]['correctedSnippet'] for x in batch],[
            '请核对资料中的比例，办里完成后归还原件。',
            '请核对资料中的比列，办理完成后归还原件。'])
        self.assertNotEqual(result['edit1']['detail']['suggestion'],result['edit2']['detail']['suggestion'])
        kept,dropped=c.deduplicate_review_details([result[x['id']]['detail'] for x in batch])
        self.assertEqual((len(kept),dropped),(2,0))

    def test_quality_batch_does_not_count_same_edit_twice(self):
        original='请核对资料中的比列。';corrected='请核对资料中的比例。'
        batch=[];verdicts=[]
        for index in (1,2):
            detail=dict(issueTitle='正文错别字“比列”'+str(index),riskLevel='黄色预警',
                rule='W5 错别字与文字准确性',location='正文第2行',originalSnippet=original,
                description='原文“比列”误写',suggestion='将“比列”改为“比例”',handleType='人工确认')
            key='duplicate'+str(index);batch.append(dict(id=key,detail=detail))
            v=self.word_verdict(corrected);v.update(id=key,reason='原文“比列”应为“比例”。',
                detail=dict(issueTitle='正文错别字',description='原文有误',suggestion='请修正文字'))
            verdicts.append(v)
        result=q.decisions(json.dumps(dict(verdicts=verdicts),ensure_ascii=False),batch,sources(original))
        self.assertEqual(result['duplicate1']['decision'],'confirmed')
        self.assertEqual(result['duplicate2']['reasonCode'],'duplicate_confirmed_text_edit')

    def spacing_fixture(self,original_name):
        body='注册名称为ALPHA TECHNOLOGY。标题中的C001与正文中的C001为同一单位。'
        original='关于C001'+original_name+'的说明';v=self.word_verdict('关于C001 '+original_name+'的说明')
        v['textCheck'].update(kind='proper_name',basis='explicit_name_standard',
            nameReference=dict(sourceId='body',quote='注册名称为ALPHA TECHNOLOGY'),
            sameEntityEvidence=dict(sourceId='body',quote='标题中的C001与正文中的C001为同一单位'))
        return t.check(v,dict(originalSnippet=original),sources(body))

    def test_matching_standard_and_spacing_only_is_not_name_error(self):
        self.assertEqual(self.spacing_fixture('ALPHA TECHNOLOGY')['decision'],'not_applicable')

    def test_spacing_only_cannot_disprove_actual_mismatched_name(self):
        self.assertEqual(self.spacing_fixture('ALPHQ TECHNOLOGY')['decision'],'uncertain')

    def test_supported_edit_does_not_trigger_dictionary_comparison_retry(self):
        original='系统通过验收后转入正试运行。'
        payload=dict(mode='trial',documentType='通报',documentTitle='事项说明',bodyText=original,attachmentTitles=[])
        d=dict(rule='W5 错别字与文字准确性',originalSnippet=original,issueTitle='文字待核验',riskLevel='黄色预警',location='正文第1行',description='文字误写',suggestion='核对文字',handleType='人工确认')
        _,state=c.detail_quality_state(payload);key=q.identity(d);state['pending']={key:dict(id=key,detail=d,sourceContexts=[])}
        parsed=dict(parseSuccess=True,details=[]);calls=[]
        def answer(prompt,**kw):
            calls.append(prompt)
            correction='系统通过验收后转入正式试运行。'
            v=self.word_verdict(correction);v.update(id=json.loads(prompt.splitlines()[-1])['candidates'][0]['id'],detail=dict(issueTitle='文字错误',description='上下文确认',suggestion='修正文字'))
            return json.dumps(dict(verdicts=[v]),ensure_ascii=False)
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(payload,parsed,'local-edit-test')
        self.assertEqual(len(calls),1);self.assertEqual(len(state['pending']),0)
        self.assertEqual(state['verdicts'][key]['correctedSnippet'],'系统通过验收后转入正式试运行。')
        self.assertIn('具体用字',parsed['details'][0]['suggestion'])

if __name__=='__main__':unittest.main()
