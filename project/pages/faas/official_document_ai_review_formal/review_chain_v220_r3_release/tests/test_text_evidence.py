import copy
import json
import unittest
import detail_quality as q
import text_evidence as t


def option(text, meaning=True, support=True):
    return dict(correctedSnippet=text,meaningPreserved=meaning,contextSupported=support,reason='测试上下文证据')


def entry(options=None, **kw):
    audit=dict(kind='ordinary_word',basis='lexical_norm',originalAcceptable=False,options=options or [])
    audit.update(kw)
    return dict(decision='confirmed',reasonCode='defect_confirmed',reason='测试理由',textCheck=audit)


class TextEvidenceTests(unittest.TestCase):
    def test_minimum_edit_prefers_substitution_to_added_stage(self):
        d={'originalSnippet':'设备验收后进入正试运行。'}
        result=t.check(entry([option('设备验收后进入正式试运行。'),option('设备验收后进入正式运行。')]),d)
        self.assertEqual(result['correctedSnippet'],'设备验收后进入正式运行。')
        self.assertEqual(result['suggestion'],'将“设备验收后进入正试运行”改为“设备验收后进入正式运行”。')

    def test_unsupported_smallest_edit_never_wins(self):
        d={'originalSnippet':'该资料已经归当。'}
        result=t.check(entry([option('该资料已经归档。',support=False),option('该资料已经归当。')]),d)
        self.assertEqual(result['decision'],'uncertain')

    def test_two_supported_choices_at_same_site_keep_defect_with_options(self):
        result=t.check(entry([option('相关文档已归档。'),option('相关文书已归档。')]),{'originalSnippet':'相关文当已归档。'})
        self.assertEqual(result['decision'],'confirmed')
        self.assertIn('相关文档',result['suggestion'])
        self.assertIn('相关文书',result['suggestion'])

    def test_source_scoped_missing_word_keeps_equivalent_alternatives(self):
        original='上费用入对应产品成本摊销'
        scope={'sourceRef':{'sourceId':'body','start':100,'end':100},'quoteStart':100}
        result=t.check(entry([option('以上费用计入对应产品成本摊销'),
                              option('上述费用计入对应产品成本摊销')]),
                       {'originalSnippet':original},edit_scope=scope)
        self.assertEqual(result['decision'],'confirmed')
        self.assertEqual(result['issueTitle'],'文字存在漏字')
        self.assertIn('以上费用入',result['suggestion'])
        self.assertIn('上述费用入',result['suggestion'])
        self.assertNotIn('计入',result['correctedSnippet'])

    def test_source_scoped_edit_does_not_accept_distant_change(self):
        original='上费用入对应产品成本摊销'
        scope={'sourceRef':{'sourceId':'body','start':100,'end':100},'quoteStart':100}
        result=t.check(entry([option('上费用计入对应产品成本摊销')]),
                       {'originalSnippet':original},edit_scope=scope)
        self.assertEqual(result['decision'],'uncertain')

    def test_correct_original_not_overruled_by_fluent_alternative(self):
        self.assertEqual(t.check(entry([option('请参阅附件。')],originalAcceptable=True),{'originalSnippet':'请参照附件。'})['decision'],'uncertain')

    def test_ordinary_word_cannot_change_numeric_fact(self):
        self.assertEqual(t.check(entry([option('计划2027年实施。')]),{'originalSnippet':'计划2026年实施。'})['decision'],'uncertain')

    def test_whitespace_only_edit_is_not_lexical_error(self):
        self.assertEqual(t.check(entry([option('项目 A 已完成。')]),{'originalSnippet':'项目A已完成。'})['decision'],'uncertain')

    def test_missing_text_audit_fails_closed(self):
        self.assertEqual(t.check({'decision':'confirmed'},{})['decision'],'uncertain')

    def test_similarity_only_does_not_become_name_alert(self):
        result=t.check(entry(kind='proper_name',basis='similarity_only'),{'originalSnippet':'ABCQ公司'})
        self.assertEqual(result['decision'],'not_applicable');self.assertEqual(result['reasonCode'],'unsupported_name_inference')

    def test_name_reference_must_be_in_readable_sources(self):
        audit=entry([option('甲乙科技公司')],kind='proper_name',basis='explicit_name_standard',
            nameReference={'sourceId':'attachment:1','quote':'合同正文记载甲乙科技公司'},
            sameEntityEvidence={'sourceId':'body','quote':'本次合同相对方名称'})
        result=t.check(audit,{'originalSnippet':'甲己科技公司'},[{'sourceId':'attachment:1','parts':['合同.docx']}])
        self.assertEqual(result['decision'],'uncertain')

    def test_grounded_name_error_not_blanket_suppressed(self):
        sources=[{'sourceId':'body','parts':['本次供应商标准名称为甲乙科技公司。供应商登记号A001在标题和正文对应同一单位。']}]
        e=entry([option('甲乙科技公司')],kind='proper_name',basis='explicit_name_standard',
            nameReference={'sourceId':'body','quote':'本次供应商标准名称为甲乙科技公司'},
            sameEntityEvidence={'sourceId':'body','quote':'供应商登记号A001在标题和正文对应同一单位'})
        self.assertEqual(t.check(e,{'originalSnippet':'甲己科技公司'},sources)['decision'],'confirmed')

    def test_boolean_strings_cannot_authorize_correction(self):
        e=entry([dict(option('普通词语已更正。'),meaningPreserved='true')])
        self.assertEqual(t.check(e,{'originalSnippet':'普通词雨已更正。'})['decision'],'uncertain')

    def test_quality_gate_uses_selected_edit_not_model_free_prose(self):
        d=dict(rule='W5 错别字与文字准确性',riskLevel='黄色预警',issueTitle='正文文字错误',location='正文',
            originalSnippet='设备验收后进入正试运行。',description='初审误认为漏字。',suggestion='改为正式试运行。',handleType='人工确认')
        e=entry([option('设备验收后进入正式试运行。'),option('设备验收后进入正式运行。')]);e['id']='a'
        e['detail']={k:d[k] for k in ('issueTitle','description','suggestion')}
        result=q.decisions(json.dumps({'verdicts':[e]}),[dict(id='a',detail=d)])['a']
        self.assertEqual(result['detail']['suggestion'],'将“设备验收后进入正试运行”改为“设备验收后进入正式运行”。')
        self.assertNotIn('漏字',result['detail']['description'])
        self.assertEqual(result['detail']['issueTitle'],'文字存在错别字')
        self.assertEqual(result['detail']['riskLevel'],'黄色预警')

    def test_new_evidence_cannot_upgrade_missing_reason_code(self):
        e=entry([option('常用词语已核对。')]);e.update(id='a',reasonCode=None)
        r=q.decisions(json.dumps({'verdicts':[e]}),[dict(id='a',detail={'rule':'W5','originalSnippet':'常用词雨已核对。'})])
        self.assertEqual(r['a']['decision'],'uncertain')

    def test_k4_name_rule_also_requires_evidence(self):
        self.assertTrue(t.applies({'rule':'K4 外部单位名称及简称规范性核验'}))
        self.assertTrue(t.applies({'rule':'W5 文字语言规范 / K4 外部单位名称及简称规范性核验'}))
        self.assertFalse(t.applies({'rule':'K3 金额币种规范'}))

    def test_combined_rule_cannot_bypass_structured_text_check(self):
        d=dict(rule='W5 文字语言规范 / K4 外部单位名称及简称规范性核验',originalSnippet='ABCQ公司')
        raw=json.dumps({'verdicts':[dict(id='a',decision='confirmed',reasonCode='defect_confirmed',reason='名称差异',detail={})]})
        self.assertEqual(q.decisions(raw,[dict(id='a',detail=d)])['a']['reasonCode'],'missing_text_evidence')
        e=entry([option('ABC公司')]);e['id']='a'
        self.assertEqual(q.decisions(json.dumps({'verdicts':[e]}),[dict(id='a',detail=d)])['a']['decision'],'uncertain')

    def test_ordinary_body_mention_is_not_a_name_standard(self):
        ref={'sourceId':'body','quote':'ABC COMPANY为公司长期合作代理'}
        e=entry([option('ABC COMPANY')],kind='proper_name',basis='explicit_name_standard',nameReference=ref,sameEntityEvidence=ref)
        self.assertEqual(t.check(e,{'originalSnippet':'ABCQ COMPANY'},[dict(sourceId='body',parts=[ref['quote']])])['reasonCode'],'unsupported_name_inference')

    def test_unicode_space_matching_never_changes_letters_or_source(self):
        sources=[dict(sourceId='body',parts=['ABC\u00a0COMPANY为公司长期合作代理'])]
        before=copy.deepcopy(sources)
        self.assertTrue(t.literal_evidence(dict(sourceId='body',quote='ABC COMPANY为公司长期合作代理'),sources))
        self.assertFalse(t.literal_evidence(dict(sourceId='body',quote='ABCQ COMPANY为公司长期合作代理'),sources))
        self.assertEqual(sources,before)

    def test_filename_cannot_be_standard_even_if_it_contains_declaration(self):
        ref=dict(sourceId='attachment:1',quote='注册名称为甲乙科技公司.docx')
        self.assertFalse(t.explicit_standard_declaration(ref,[dict(sourceId='attachment:1',parts=[ref['quote']])]))

    def test_context_is_not_inserted_into_a_short_quote(self):
        original='设备进入正试运行。'
        sources=[dict(sourceId='body',parts=['完成试运行并验收通过后，'+original])]
        result=t.check(entry([option('完成试运行并验收通过后，设备进入正式运行。')]),dict(originalSnippet=original),sources)
        self.assertEqual(result['correctedSnippet'],'设备进入正式运行。')
        self.assertEqual(result['suggestion'],'将“设备进入正试运行”改为“设备进入正式运行”。')

    def test_projection_preserves_unverified_context(self):
        self.assertEqual(t.project_to_quote('设备已完工。','陌生前缀设备已完工。',[]),'陌生前缀设备已完工。')

    def test_projection_requires_unique_quote_in_original_context(self):
        original='设备进入正试运行。'
        context=original+original
        corrected=context.replace('正试','正式',1)
        self.assertEqual(t.project_to_quote(original,corrected,[dict(parts=[context])]),corrected)

    def test_external_name_cannot_bypass_name_evidence_as_ordinary_word(self):
        result=t.check(entry([option('甲乙公司')]),dict(rule='K4 外部单位名称核验',originalSnippet='甲己公司'))
        self.assertEqual(result['decision'],'uncertain')

    def test_ambiguous_changed_character_uses_complete_sentence_suggestion(self):
        result=t.check(entry([option('表格第三列填写比例。')]),dict(originalSnippet='表格第三列填写比列。'))
        self.assertEqual(result['suggestion'],'将“表格第三列填写比列”改为“表格第三列填写比例”。')

    def test_issue_title_matches_actual_edit_operation(self):
        for original,corrected,title in [('请在审核后提资料。','请在审核后提供资料。','文字存在漏字'),
                                         ('请在审核后提供供资料。','请在审核后提供资料。','文字存在多字')]:
            self.assertEqual(t.check(entry([option(corrected)]),dict(originalSnippet=original))['issueTitle'],title)

    def test_no_target_words_in_production_policy_or_judgment(self):
        from pathlib import Path
        import typo_review
        root=Path(t.__file__).parent
        for name in ('text_evidence.py','typo_review.py','detail_quality.py'):
            source=(root/name).read_text(encoding='utf-8')
            for target in ('提拱','正试运行','SKY OPTICSQ','比列'):
                self.assertNotIn(target,source)

if __name__=='__main__':unittest.main()
